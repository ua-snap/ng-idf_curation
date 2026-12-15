"""Raw WRF/CESM extraction for the Phase 1 forcing cells (pipeline stages extract_<dataset>).

One Slurm array task per (dataset, calendar year of files). Reads each daily file of the 4 km
archive once (each variable is stored as one full-grid chunk per hour, so the whole slab is
decompressed anyway) and keeps only the selected cells. Writes the raw values, float32 as stored,
to <out_dir>/<dataset>/block_<year>.npz. No unit conversion happens here: that is forcing.py
(stages forcing_<dataset>), so a change to the conversion does not read the ~30 TB archive again.

  block    --dataset D --index I --places P --out-dir O   one year (Slurm array id = year index)
  nblocks  --dataset D                                     number of years (array size)
  check    --dataset D --places P --block-dir B            blocks complete and for the current cells (JSON)
"""
import argparse
import datetime as dt
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import re
import zipfile

import numpy as np

RAW_ROOT = Path(os.environ.get('RAW_FORCING_ROOT',
                               '/import/beegfs/CMIP6/arctic-cmip6/NG-IDL-Full-Forcing/whole_AK_forcing'))
DATASETS = {
    'WRF_historical': 'WRF/historical/hsf',
    'WRF_medium': 'WRF/pgw_medium/hsf',
    'WRF_high': 'WRF/pgw_high/hsf',
    **{f'CESM_{period}_LE{m}': f'CESM2-LE/cesm2le/{p}C2LE{m}/hsf'
       for period, p in [('hist', 'h'), ('futu', 'f')] for m in (2, 4, 7, 9)},
}
VARS = ['T2', 'U10', 'V10', 'Q2', 'PSFC', 'SWDNB', 'GLW', 'RAINC', 'RAINNC', 'I_RAINC', 'I_RAINNC']


def daily_files(dataset):
    d = RAW_ROOT / DATASETS[dataset]
    out = []
    for name in os.listdir(d):
        m = re.search(r'(\d{4})-(\d{2})-(\d{2})\.nc$', name)
        if m:
            out.append((dt.date(*map(int, m.groups())), d / name))
    out.sort()
    return out


def years(dataset):
    return sorted({d.year for d, _ in daily_files(dataset)})


def forcing_cells(places_csv):
    """The forcing cells in block order: one row per forcing_cell_index, sorted."""
    import pandas as pd
    places = pd.read_csv(places_csv)
    return (places.dropna(subset=['forcing_cell_index'])
            .drop_duplicates('forcing_cell_index').sort_values('forcing_cell_index'))


def read_file(args):
    path, ys, xs = args
    from netCDF4 import Dataset, chartostring
    with Dataset(path) as ds:
        times = [str(t) for t in chartostring(ds['Times'][:])]
        vals = np.empty((len(VARS), len(times), len(ys)), dtype=np.float32)
        for i, v in enumerate(VARS):
            a = ds[v][:]
            if np.ma.isMaskedArray(a):
                a = a.filled(np.nan)
            vals[i] = a[:, ys, xs]
    return times, vals


def cmd_block(args):
    cells = forcing_cells(args.places)
    ys, xs = cells.wrf_y.to_numpy(int), cells.wrf_x.to_numpy(int)
    files = daily_files(args.dataset)
    year = years(args.dataset)[args.index]
    sel = [p for d, p in files if d.year == year]
    # The last file of the previous year supplies the accumulated precip before this block.
    prev = [p for d, p in files if d.year == year - 1][-1:]
    jobs = [(p, ys, xs) for p in prev + sel]
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        res = list(ex.map(read_file, jobs, chunksize=1))
    times = [t for r in res for t in r[0]]
    vals = np.concatenate([r[1] for r in res], axis=1)
    out = Path(args.out_dir) / args.dataset
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / f'block_{year}.tmp.npz'
    # Source variables are float32; the int32 bucket counters are small (<2**24), so float32 holds them exactly.
    np.savez(tmp, times=np.array(times), vals=vals, n_prev=len(res[0][0]) if prev else 0,
             cell_index=cells.forcing_cell_index.to_numpy(int), ys=ys, xs=xs)
    os.replace(tmp, out / f'block_{year}.npz')
    print(f'{args.dataset} {year}: {len(sel)} files, {len(times)} hours, {len(ys)} cells')


def npz_shape(path, member):
    """Shape of one array in an .npz without reading it (the blocks are ~200 MB each)."""
    with zipfile.ZipFile(path) as z, z.open(f'{member}.npy') as f:
        version = np.lib.format.read_magic(f)
        read = np.lib.format.read_array_header_1_0 if version == (1, 0) else np.lib.format.read_array_header_2_0
        shape, _, _ = read(f)
    return shape


def check_blocks(dataset, places_csv, block_dir):
    """Whether block_dir/<dataset> holds one block per year of the archive, made for the current forcing
    cells (same cell index, row and column, in the same order) with the variables of VARS."""
    cells = forcing_cells(places_csv)
    want = dict(cell_index=cells.forcing_cell_index.to_numpy(int), ys=cells.wrf_y.to_numpy(int),
                xs=cells.wrf_x.to_numpy(int))
    d = Path(block_dir) / dataset
    expected = years(dataset)
    have = sorted(int(p.stem.split('_')[1]) for p in d.glob('block_*.npz')) if d.is_dir() else []
    problems = []
    if have != expected:
        problems.append(f'years: {len(have)} blocks for {len(expected)} archive years; missing '
                        f'{sorted(set(expected) - set(have))[:5]}, extra {sorted(set(have) - set(expected))[:5]}')
    hours = 0
    for y in sorted(set(have) & set(expected)):
        f = d / f'block_{y}.npz'
        with np.load(f) as z:
            for k, v in want.items():
                if not np.array_equal(z[k], v):
                    problems.append(f'{f.name}: {k} differs from the place table')
            n_prev = int(z['n_prev'])
        shape = npz_shape(f, 'vals')
        if shape[0] != len(VARS) or shape[2] != len(want['ys']):
            problems.append(f'{f.name}: vals shape {shape}, expected ({len(VARS)}, hours, {len(want["ys"])})')
        hours += shape[1] - n_prev
    return dict(dataset=dataset, years=len(have), archive_years=len(expected), cells=len(want['ys']),
                hours=hours, problems=problems)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('block')
    b.add_argument('--dataset', required=True, choices=list(DATASETS))
    b.add_argument('--index', type=int, required=True, help='0-based year index (Slurm array id)')
    b.add_argument('--places', required=True)
    b.add_argument('--out-dir', required=True)
    b.add_argument('--workers', type=int, default=8)
    b.set_defaults(func=cmd_block)
    n = sub.add_parser('nblocks')
    n.add_argument('--dataset', required=True, choices=list(DATASETS))
    n.set_defaults(func=lambda a: print(len(years(a.dataset))))
    c = sub.add_parser('check')
    c.add_argument('--dataset', required=True, choices=list(DATASETS))
    c.add_argument('--places', required=True)
    c.add_argument('--block-dir', required=True)
    c.set_defaults(func=lambda a: print(json.dumps(check_blocks(a.dataset, a.places, a.block_dir))))
    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
