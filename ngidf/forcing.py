"""WRF/CESM hourly DHSVM station files for the Phase 1 forcing cells (pipeline stages forcing_<dataset>).

Reads the raw blocks of forcing_extract.py (stages extract_<dataset>) and

  assemble  per dataset: concatenates the blocks, converts to DHSVM units the way H. Yan does in his
            scripts for NG-IDL/dhsvm_{wrf,cesm}_1hour, and writes one station file per cell in his format
            ("MM/DD/YYYY-HH T wind RH SW LW P", AK local time);
  validate  compares the station files with H. Yan's files for the cells both have.

Conversions (H. Yan's scripts of 8 Dec 2026):
  T   = T2 - 273.15                                   (C)
  W   = hypot(U10, V10)                               (m/s)
  RH  = min(100 e/es, 99.99), e = Q2*PSFC/(0.622 + Q2), es = 611.2 exp(17.67 T/(T+243.5))  (%)
        (Q2 is a mixing ratio. His scripts before 8 Dec 2026 used the specific-humidity form
        0.622 + 0.378*Q2, which gives RH up to about 1.3 points higher; `legacy_rh`)
  SW  = SWDNB, LW = GLW                               (W/m2)
  P   = hourly diff of RAINC + RAINNC + 100*(I_RAINC + I_RAINNC), negative steps set to 0, mm -> m
  time = UTC - 9 h. CESM (no-leap): Feb 29 UTC is inserted before the shift (details in assemble).
"""
import argparse
import datetime as dt
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from forcing_extract import DATASETS, VARS  # noqa: E402

UTC_OFFSET_H = -9
BUCKET_MM = 100.0


# ----------------------------------------------------------------------------- assemble

def load_blocks(block_dir, years=None, columns=None):
    """Concatenate block files in time order. Drops each block's look-back hours
    (they duplicate the previous block), so the series is continuous. `columns`: keep only
    these cell columns (positions in the block), to save memory."""
    files = sorted(Path(block_dir).glob('block_*.npz'), key=lambda p: int(p.stem.split('_')[1]))
    if years is not None:
        files = [f for f in files if int(f.stem.split('_')[1]) in years]
    times, vals, meta = [], [], None
    for i, f in enumerate(files):
        z = np.load(f)
        k = int(z['n_prev']) if i > 0 else 0
        times.append(z['times'][k:])
        v = z['vals'][:, k:, :]
        vals.append(v if columns is None else v[:, :, columns])
        if meta is None:
            meta = dict(cell_index=z['cell_index'], ys=z['ys'], xs=z['xs'])
    times = np.concatenate(times)
    vals = np.concatenate(vals, axis=1)
    return times, vals, meta


def convert(vals, legacy_rh=False):
    """Raw float32 values [var, hour, cell] -> DHSVM fields [hour, cell, 6], float32
    arithmetic as in H. Yan's files, rounded to 4 dp (T, W, RH, SW, LW).
    Precipitation (m) is returned unrounded; the first hour has P = 0.
    legacy_rh: RH with the specific-humidity form his scripts used before 8 Dec 2026 (validation only)."""
    v = {name: vals[i] for i, name in enumerate(VARS)}
    f32 = np.float32
    t = v['T2'] - f32(273.15)
    w = np.hypot(v['U10'], v['V10'])
    q, ps = v['Q2'], v['PSFC']
    e = q * ps / (f32(0.622) + (f32(0.378) * q if legacy_rh else q))  # Q2 is a mixing ratio
    es = f32(611.2) * np.exp(f32(17.67) * t / (t + f32(243.5)))
    rh = np.minimum(f32(100.0) * e / es, f32(99.99))  # H. Yan's files cap RH at 99.99
    acc = (v['RAINC'].astype(np.float64) + v['RAINNC'] + BUCKET_MM * (v['I_RAINC'] + v['I_RAINNC']))
    # the bucket counters keep the sum non-decreasing; float32 rounding can leave a tiny negative step,
    # which H. Yan's scripts set to 0 too
    p = np.clip(np.diff(acc, axis=0, prepend=acc[:1]), 0.0, None) / 1000.0
    out = np.empty(t.shape + (6,), dtype=np.float64)
    for j, a in enumerate([t, w, rh, v['SWDNB'], v['GLW']]):
        out[..., j] = np.round(a.astype(np.float64), 4)
    out[..., 5] = p
    return out


def to_gregorian_local(times, fields, noleap):
    """UTC strings + fields -> (local datetimes, fields). For CESM (no-leap), insert
    Feb 29 00..23 UTC as the mean of the rounded Feb 28 and Mar 1 values at the same
    hour, with zero precipitation, then shift to AK local time (UTC-9)."""
    utc = [dt.datetime.strptime(s, '%Y-%m-%d_%H:%M:%S') for s in times]
    if noleap:
        pieces, stamps = [], []
        idx = {s: i for i, s in enumerate(utc)}
        start = 0
        for year in sorted({u.year for u in utc}):
            if not (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)):
                continue
            f28 = [idx.get(dt.datetime(year, 2, 28, h)) for h in range(24)]
            m01 = [idx.get(dt.datetime(year, 3, 1, h)) for h in range(24)]
            if None in f28 or None in m01:
                continue
            cut = f28[-1] + 1  # first record after Feb 28 23 UTC
            pieces.append(fields[start:cut]); stamps.extend(utc[start:cut])
            ins = (fields[f28] + fields[m01]) / 2.0
            ins[..., 5] = 0.0
            pieces.append(ins); stamps.extend(dt.datetime(year, 2, 29, h) for h in range(24))
            start = cut
        pieces.append(fields[start:]); stamps.extend(utc[start:])
        fields = np.concatenate(pieces, axis=0)
        utc = stamps
    local = [u + dt.timedelta(hours=UTC_OFFSET_H) for u in utc]
    steps = np.diff(np.array(local, dtype='datetime64[h]')).astype(int)
    if not (steps == 1).all():
        bad = np.nonzero(steps != 1)[0][:5]
        raise ValueError(f'non-hourly series after calendar handling at {[local[i] for i in bad]}')
    return local, fields


def write_station(path, local, fields):
    stamps = [t.strftime('%m/%d/%Y-%H') for t in local]
    tmp = Path(str(path) + '.tmp')
    with open(tmp, 'w') as f:
        for s, row in zip(stamps, fields):
            f.write(f'{s} {row[0]:.6f} {row[1]:.6f} {row[2]:.6f} {row[3]:.6f} {row[4]:.6f} {row[5]:.6f}\n')
    os.replace(tmp, path)


def _write_one(args):
    path, local, fields = args
    write_station(path, local, fields)
    return str(path)


def cmd_assemble(args):
    import pandas as pd
    places = pd.read_csv(args.places, dtype={'wrf_key': str})
    keys = (places.dropna(subset=['forcing_cell_index']).drop_duplicates('forcing_cell_index')
            .set_index('forcing_cell_index').wrf_key)
    times, vals, meta = load_blocks(Path(args.block_dir) / args.dataset)
    fields = convert(vals)
    del vals
    local, fields = to_gregorian_local(times, fields, args.dataset.startswith('CESM_'))
    out = Path(args.out_dir) / args.dataset
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(out / f'data_{keys[int(ci)]}', local, fields[:, j, :]) for j, ci in enumerate(meta['cell_index'])]
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for _ in ex.map(_write_one, jobs, chunksize=4):
            pass
    summary = dict(dataset=args.dataset, cells=len(jobs), hours=len(local),
                   first=local[0].strftime('%m/%d/%Y-%H'), last=local[-1].strftime('%m/%d/%Y-%H'))
    (out / 'SUCCESS.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(summary)


def legacy_rh_series(block_dir, dataset, keys, names):
    """{station file name: DataFrame(t, RH_legacy)} for the given cells: RH with H. Yan's formula before
    8 Dec 2026, on our time axis, to check our files against his older ones exactly."""
    import pandas as pd
    files = sorted((Path(block_dir) / dataset).glob('block_*.npz'))
    with np.load(files[0]) as z:
        order = list(z['cell_index'])
    cols = [order.index(k) for k in keys]
    times, vals, _ = load_blocks(Path(block_dir) / dataset, columns=cols)
    fields = convert(vals, legacy_rh=True)
    del vals
    local, fields = to_gregorian_local(times, fields, dataset.startswith('CESM_'))
    stamps = [t.strftime('%m/%d/%Y-%H') for t in local]
    return {n: pd.DataFrame(dict(t=stamps, RH_legacy=fields[:, j, 2])) for j, n in enumerate(names)}


def cmd_validate(args):
    """Compare our station files against H. Yan's NG-IDL files for shared cells.

    Tolerances are the printed precision of the files: 1e-4 for T, W, RH, SW, LW and 1e-6 m for P.
    P differences where his file has 0 and ours >= 0.05 m are counted separately: they are the
    bucket-reset hours his scripts before 30 Nov 2026 set to 0.
    With --block-dir and --dataset, RH is also recomputed from the raw blocks with his RH formula
    before 8 Dec 2026 (RH_legacy): his local NG-IDL files predate that fix, so RH_legacy must match
    them exactly, and RH (the current formula) differs by the effect of the fix only."""
    import pandas as pd
    ref_dir = Path(args.ref_dir)
    ours = sorted(Path(args.ours_dir).glob('data_*'))
    shared = [p for p in ours if (ref_dir / p.name).exists()][:args.max_cells]
    legacy = {}
    if args.block_dir and args.dataset and (Path(args.block_dir) / args.dataset).is_dir() and shared and args.places:
        pl = pd.read_csv(args.places, dtype={'wrf_key': str}).dropna(subset=['forcing_cell_index'])
        by_key = pl.drop_duplicates('wrf_key').set_index('wrf_key').forcing_cell_index.astype(int)
        names = [p.name for p in shared]
        legacy = legacy_rh_series(args.block_dir, args.dataset, [int(by_key[n[5:]]) for n in names], names)
    cols = ['t', 'T', 'W', 'RH', 'SW', 'LW', 'P']
    rows = []
    for p in shared:
        a = pd.read_csv(p, sep=' ', header=None, names=cols, dtype={'t': str})
        b = pd.read_csv(ref_dir / p.name, sep=r'\s+', header=None, names=cols, dtype={'t': str})
        m = a.merge(b, on='t', suffixes=('', '_ref'))
        r = dict(cell=p.name, n_ours=len(a), n_ref=len(b), n_shared=len(m))
        for c in cols[1:]:
            d = (m[c] - m[c + '_ref']).abs()
            r[f'{c}_max'] = float(d.max())
            r[f'{c}_n_gt_1e-4'] = int((d > 1.01e-4).sum()) if c != 'P' else int((d > 1.01e-6).sum())
        r['P_known_bucket_reset'] = int(((m.P_ref == 0) & (m.P >= 0.05)).sum())
        if p.name in legacy:
            g = m.merge(legacy[p.name], on='t')
            # convert() has rounded to 4 dp already; no second rounding: the CESM Feb 29 hours are means of
            # two rounded values (5th decimal 0 or 5), printed unrounded in his files as in ours.
            r['RH_legacy_max'] = float((g.RH_legacy - g.RH_ref).abs().max())
            r['RH_fix_mean'] = float((g.RH - g.RH_ref).mean())   # effect of his humidity fix, RH points
            r['RH_fix_max'] = float((g.RH - g.RH_ref).max())
            r['RH_fix_min'] = float((g.RH - g.RH_ref).min())
        rows.append(r)
    df = pd.DataFrame(rows)
    pd.set_option('display.width', 250)
    print(df.to_string())
    print(df.drop(columns='cell').agg(['max']).to_string())
    if args.json:
        expected = None
        if args.places:
            pl = pd.read_csv(args.places)
            expected = int(pl.dropna(subset=['forcing_cell_index']).forcing_cell_index.nunique())
        summ = dict(cells=len(df), rows_ours_min=int(df.n_ours.min()) if len(df) else None,
                    rows_unmatched=int((df.n_ours - df.n_shared).sum()) if len(df) else None,
                    P_known_bucket_reset=int(df.P_known_bucket_reset.sum()) if len(df) else 0)
        for c in cols[1:]:
            summ[f'{c}_max'] = float(df[f'{c}_max'].max()) if len(df) else None
            summ[f'{c}_cells_differ'] = int((df[f'{c}_n_gt_1e-4'] > 0).sum()) if len(df) else None
        if 'RH_legacy_max' in df:
            summ.update(RH_legacy_max=float(df.RH_legacy_max.max()), RH_fix_mean=float(df.RH_fix_mean.mean()),
                        RH_fix_max=float(df.RH_fix_max.max()), RH_fix_min=float(df.RH_fix_min.min()))
        Path(args.json).write_text(json.dumps(dict(ours_dir=str(args.ours_dir), ref_dir=str(ref_dir),
                                                   expected_cells=expected, summary=summ,
                                                   cells=df.to_dict('records')), indent=1) + '\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('assemble')
    s.add_argument('--dataset', required=True, choices=list(DATASETS))
    s.add_argument('--places', required=True)
    s.add_argument('--block-dir', required=True)
    s.add_argument('--out-dir', required=True)
    s.add_argument('--workers', type=int, default=8)
    s.set_defaults(func=cmd_assemble)
    v = sub.add_parser('validate')
    v.add_argument('--ours-dir', required=True)
    v.add_argument('--ref-dir', required=True)
    v.add_argument('--max-cells', type=int, default=1000)
    v.add_argument('--json', help='also write the comparison as JSON (pipeline report)')
    v.add_argument('--places', help='place table, to record the expected number of station files')
    v.add_argument('--block-dir', help='raw blocks (extract stage output), for the RH_legacy check')
    v.add_argument('--dataset', choices=list(DATASETS))
    v.set_defaults(func=cmd_validate)
    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
