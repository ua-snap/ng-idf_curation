"""NG-IDF coverage report, read straight from the coverages on SNAP's Rasdaman server.

Fetches two coverages with WCS GetCoverage (netCDF, which carries the coverage metadata) and writes a
Markdown report with figures and CSV tables. Nothing is read from Chinook, so anyone with network access
can rebuild it.

  ngidf_places_fit_all_landcover  location x land_cover x dataset x variable x duration: the current release
                                  (each place's default land cover, given by the attribute current_land_cover, plus the
                                  land-cover scenarios where they were run). Every section reads it.
  ngidf_places_fit                location x dataset x variable x duration: an older release (each place at its
                                  default land cover), kept on the server. Only the comparison in section 6 reads it.

Every curve is rebuilt from its Gumbel fit (xi, alpha, n_fit) with the formulas and the k table stored in the
coverage metadata, the same way the SNAP API computes it (docs/gumbel_and_k_table.md). Place names and
coordinates come from the SNAP API place list.

Writes:
  <out-dir>/ngidf_coverage_report.md
  <out-dir>/ngidf_coverage_report_files/*.png   figures
  <out-dir>/ngidf_coverage_report_files/*.csv   the numbers behind the tables, and the curves of the places shown

Usage (any Python 3.9+ with numpy, netCDF4 and matplotlib, for example the pipeline's report environment):
  python -I scripts/reports/coverage_report.py [--out-dir docs/reports] [--ids AK124 AK62 ...]
      [--return-period 100] [--duration 24]
"""
import argparse
import ast
import csv
import datetime as dt
import json
from pathlib import Path
import re
import urllib.parse
import urllib.request

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from netCDF4 import Dataset  # noqa: E402

SERVER = 'https://zeus.snap.uaf.edu/rasdaman/ows'
PLACES_URL = 'https://earthmaps.io/places/communities'
FIT, ALL = 'ngidf_places_fit', 'ngidf_places_fit_all_landcover'
# Fairbanks, Chena Hot Springs, Anchorage, Juneau, Gustavus, Bethel, Utqiagvik, Arctic Village
DEFAULT_IDS = ['AK124', 'AK62', 'AK15', 'AK172', 'AK142', 'AK36', 'AK418', 'AK22']
RPS = [2, 5, 10, 25, 50, 100, 500]
MEMBERS = (2, 4, 7, 9)
LABELS = {
    'Daymet_historical': 'Daymet, historical',
    'WRF_historical': 'WRF (ERA5), historical',
    'WRF_medium': 'WRF, PGW medium',
    'WRF_high': 'WRF, PGW high',
    'CESM_hist_ensemble_mean': 'CESM2-LE historical, mean of 4',
    'CESM_futu_ensemble_mean': 'CESM2-LE future, mean of 4',
    'CESM_hist_ensemble_mean_nearterm': 'CESM2-LE historical near-term, mean of 4',
    'CESM_futu_ensemble_mean_nearterm': 'CESM2-LE future near-term, mean of 4',
}
NG, P_INK, GREY, FUT = '#e8431a', '#121212', '#8a8a8a', '#7a1c06'
FILES = 'ngidf_coverage_report_files'


# --------------------------------------------------------------------------------------------- fetching
def wcs_url(server, **params):
    q = dict(SERVICE='WCS', VERSION='2.1.0', **params)
    return server + '?' + urllib.parse.urlencode(q, safe='(),/')


def fetch(url, timeout=300):
    req = urllib.request.Request(url, headers={'User-Agent': 'ngidf-coverage-report'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


class Coverage:
    """One fit coverage as fetched: bands as float arrays (NaN = nodata), axis encodings, global metadata."""

    def __init__(self, server, cov_id, path=None):
        self.id = cov_id
        self.url = wcs_url(server, REQUEST='GetCoverage', COVERAGEID=cov_id, FORMAT='application/netcdf')
        self.describe_url = wcs_url(server, REQUEST='DescribeCoverage', COVERAGEID=cov_id,
                                    outputType='GeneralGridCoverage')
        self.source = str(path) if path else self.url
        raw = Path(path).read_bytes() if path else fetch(self.url)
        if not raw.startswith(b'\x89HDF'):
            raise SystemExit(f'{cov_id}: the server did not return netCDF:\n{raw[:800].decode(errors="replace")}')
        self.size_mb = len(raw) / 1e6
        with Dataset(f'{cov_id}.nc', memory=raw) as nc:
            self.attrs = {a: nc.getncattr(a) for a in nc.ncattrs()}
            self.axes = list(nc['xi'].dimensions)
            self.enc = {ax: ast.literal_eval(nc[ax].encoding) for ax in self.axes}
            for ax in self.axes:
                if not np.array_equal(np.asarray(nc[ax][:]), np.arange(len(self.enc[ax]))):
                    raise SystemExit(f'{cov_id}: axis {ax} is not 0..n-1')
            self.xi = np.ma.filled(nc['xi'][:].astype('f8'), np.nan)
            self.alpha = np.ma.filled(nc['alpha'][:].astype('f8'), np.nan)
            self.n_fit = np.ma.filled(nc['n_fit'][:].astype('f8'), np.nan)
        self.index = {ax: {str(v): int(i) for i, v in e.items()} for ax, e in self.enc.items()}
        self.shape = dict(zip(self.axes, self.xi.shape))


def place_info(ids, saved=None):
    """{id: (name, lat, lon)} from the SNAP API place list (or a saved copy of it); ids only if neither works."""
    try:
        rows = json.loads(Path(saved).read_text() if saved else fetch(PLACES_URL, timeout=120))
        info = {r['id']: (r['name'], r['latitude'], r['longitude']) for r in rows if r.get('region') == 'Alaska'}
    except Exception as e:  # noqa: BLE001 (names are a convenience; the report stands without them)
        print(f'SNAP API place list not available ({e}); using ids only')
        info = {}
    return {i: info.get(i, (i, None, None)) for i in ids}


# --------------------------------------------------------------------------------------------- curves
class Curves:
    """Curves rebuilt from (xi, alpha, n_fit) with the coverage's own formulas and k table."""

    def __init__(self, cov):
        k = json.loads(cov.attrs['ci_k_table'])
        self.level = k['ci_level_percent']
        self.p = np.array(k['probabilities'], 'f8')
        self.T = 1 / (1 - self.p)
        self.kl = {int(n): np.array(v, 'f8') for n, v in k['k_lower'].items()}
        self.ku = {int(n): np.array(v, 'f8') for n, v in k['k_upper'].items()}
        self.y = -np.log(-np.log(self.p))

    def col(self, T):
        i = int(np.argmin(np.abs(self.T - T)))
        if abs(self.T[i] - T) > 1e-6 * T:
            raise SystemExit(f'return period {T} is not one of the k table probabilities')
        return i

    def get(self, cov, idx, dataset):
        """dict(depth, lo, hi, mn, mx) over the k-table probabilities, or None where the coverage has no curve.
        idx is the full index with the dataset position set to dataset's index."""
        di = cov.axes.index('dataset')
        xi, a, n = cov.xi[idx], cov.alpha[idx], cov.n_fit[idx]
        if not (np.isfinite(xi) and np.isfinite(a)):
            return None
        out = dict(depth=xi + a * self.y, lo=None, hi=None, mn=None, mx=None, xi=xi, alpha=a, n_fit=n)
        if np.isfinite(n):
            out['lo'], out['hi'] = xi + a * self.kl[int(n)], xi + a * self.ku[int(n)]
        m = re.fullmatch(r'CESM_(hist|futu)_ensemble_mean(_nearterm)?', dataset)
        if m:
            mem = []
            for k in MEMBERS:
                j = list(idx)
                j[di] = cov.index['dataset'][f'CESM_{m[1]}_LE{k}{m[2] or ""}']
                j = tuple(j)
                if np.isfinite(cov.xi[j]):
                    mem.append(cov.xi[j] + cov.alpha[j] * self.y)
            if len(mem) == len(MEMBERS):
                out['mn'], out['mx'] = np.min(mem, axis=0), np.max(mem, axis=0)
        return out


def fit_idx(cov, loc, dataset, variable, duration, land_cover=None):
    ix = dict(location=loc, dataset=cov.index['dataset'][dataset], variable=cov.index['variable'][variable],
              duration=cov.index['duration'][str(duration)])
    if 'land_cover' in cov.axes:
        ix['land_cover'] = land_cover
    return tuple(ix[a] for a in cov.axes)


# --------------------------------------------------------------------------------------------- output
def f1(x):
    return '—' if x is None or not np.isfinite(x) else f'{x:.1f}'


def pct(a, b):
    return None if a is None or b is None or not (np.isfinite(a) and np.isfinite(b)) or b == 0 else 100 * (a / b - 1)


def fpct(x):
    return '—' if x is None else f'{x:+.0f}%'


def md_table(header, rows, align=None):
    align = align or ['---'] + ['---:'] * (len(header) - 1)
    out = ['| ' + ' | '.join(header) + ' |', '|' + '|'.join(align) + '|']
    out += ['| ' + ' | '.join(str(c) for c in r) + ' |' for r in rows]
    return '\n'.join(out)


def write_csv(path, header, rows):
    with open(path, 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def style(ax, T_ticks=True):
    ax.set_xscale('log')
    if T_ticks:
        ax.set_xticks(RPS)
        ax.set_xticklabels([str(t) for t in RPS])
        ax.set_xlim(2, 500)
    ax.grid(True, color='#e3e3e3', lw=0.8)
    ax.set_axisbelow(True)
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    ax.tick_params(labelsize=8, color='#bbbbbb')


def grid(n, ncols=4, w=3.3, h=2.7):
    ncols = min(ncols, n)
    nrows = -(-n // ncols)
    fig, axs = plt.subplots(nrows, ncols, figsize=(w * ncols, h * nrows + 0.6), dpi=150, squeeze=False)
    for ax in axs.flat[n:]:
        ax.set_visible(False)
    return fig, list(axs.flat[:n])


# --------------------------------------------------------------------------------------------- report
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--server', default=SERVER)
    ap.add_argument('--out-dir', type=Path, default=Path(__file__).resolve().parents[2] / 'docs/reports')
    ap.add_argument('--ids', nargs='+', default=DEFAULT_IDS, help='places for the community sections')
    ap.add_argument('--return-period', type=int, default=100, choices=RPS)
    ap.add_argument('--duration', type=int, default=24, choices=[1, 3, 6, 12, 24, 48, 72])
    ap.add_argument('--files', nargs=2, type=Path, metavar=('FIT_NC', 'ALL_LANDCOVER_NC'),
                    help='read local copies of the two coverages instead of the server (for example a '
                         "package's rasdaman/ folder); the report then says so")
    ap.add_argument('--places-json', type=Path, help=f'a saved copy of {PLACES_URL} (default: fetch it)')
    args = ap.parse_args()
    T, D = args.return_period, args.duration
    files = args.out_dir / FILES
    files.mkdir(parents=True, exist_ok=True)

    fit, alc = (Coverage(args.server, c, f) for c, f in zip((FIT, ALL), args.files or (None, None)))
    cv = Curves(alc)
    ti = cv.col(T)
    current = {int(k): int(v) for k, v in ast.literal_eval(alc.attrs['current_land_cover']).items()}
    lc_names = alc.enc['land_cover']
    missing = [i for i in args.ids if i not in alc.index['location']]
    if missing:
        raise SystemExit(f'not in {ALL}: {missing}')
    places = place_info(args.ids, args.places_json)
    loc = {i: alc.index['location'][i] for i in args.ids}
    own_lc = {i: current.get(alc.index['location'][i]) for i in args.ids}   # None: no land cover
    name = {i: places[i][0] for i in args.ids}
    label = {i: i if name[i] == i else f'{name[i]} ({i})' for i in args.ids}
    today = dt.date.today().isoformat()

    def own(i, dataset, variable, duration=D):
        """A place's curve at its default land cover, from ngidf_places_fit_all_landcover (None: no curve)."""
        if own_lc[i] is None:
            return None
        return cv.get(alc, fit_idx(alc, loc[i], dataset, variable, duration, own_lc[i]), dataset)

    def at(c, j=ti):
        return None if c is None else float(c['depth'][j])

    # ---------------------------------------------------------------- figure 1: NG vs P, WRF historical
    ds_main = 'WRF_historical'
    fig, axs = grid(len(args.ids))
    curve_rows = []
    for ax, i in zip(axs, args.ids):
        top = 0
        for var, color, lab in (('P', P_INK, 'Precipitation IDF (P)'), ('W_veg', NG, 'NG-IDF (W_veg)')):
            c = own(i, ds_main, var)
            if c is None:
                continue
            if c['lo'] is not None:
                ax.fill_between(cv.T, c['lo'], c['hi'], color=color, alpha=0.13, lw=0)
                top = max(top, np.nanmax(c['hi']))
            ax.plot(cv.T, c['depth'], color=color, lw=2 if var == 'W_veg' else 1.6, label=lab)
        style(ax)
        ax.set_ylim(0, top * 1.05 if top else None)
        lc = 'no land cover' if own_lc[i] is None else lc_names[own_lc[i]]
        ax.set_title(f'{label[i]}\n{lc}', fontsize=9, loc='left')
    axs[0].set_ylabel(f'{D}-hour depth (mm)', fontsize=8)
    for ax in axs[-4:]:
        ax.set_xlabel('return period (years)', fontsize=8)
    h, lab = axs[0].get_legend_handles_labels()
    h.append(plt.Rectangle((0, 0), 1, 1, color=GREY, alpha=0.3))
    lab.append(f'{cv.level:g}% confidence band')
    fig.legend(h, lab, loc='upper center', ncol=3, frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(files / 'ng_vs_p_curves.png', facecolor='white')
    plt.close(fig)

    # curves.csv: every dataset, variable and duration for the places shown, at the standard return periods
    for i in args.ids:
        for ds in [d for d in alc.enc['dataset'].values() if d in LABELS]:
            for var in alc.enc['variable'].values():
                for dur in alc.enc['duration'].values():
                    c = own(i, ds, var, dur)
                    if c is None:
                        continue
                    for rp in RPS:
                        j = cv.col(rp)
                        g = (lambda k: '' if c[k] is None else round(float(c[k][j]), 2))
                        curve_rows.append([i, name[i], ds, var, dur, rp, round(float(c['depth'][j]), 2),
                                           g('lo'), g('hi'), g('mn'), g('mx')])
    write_csv(files / 'curves.csv', ['id', 'name', 'dataset', 'variable', 'duration_h', 'return_period_yr',
                                     'depth_mm', 'ci_lower_mm', 'ci_upper_mm', 'member_min_mm', 'member_max_mm'],
              curve_rows)

    # ---------------------------------------------------------------- table 1: NG vs P across datasets
    t1_ds = ['Daymet_historical', 'WRF_historical', 'WRF_medium', 'WRF_high',
             'CESM_hist_ensemble_mean', 'CESM_futu_ensemble_mean']
    t1, t1csv, ng_higher = [], [], 0
    for i in args.ids:
        row = [label[i]]
        for ds in t1_ds:
            ng, p = at(own(i, ds, 'W_veg')), at(own(i, ds, 'P'))
            d = pct(ng, p)
            row.append(f'{f1(ng)} / {f1(p)} ({fpct(d)})' if ng is not None else '—')
            t1csv.append([i, name[i], ds, ng, p, None if d is None else round(d, 1)])
        if (lambda ng, p: ng is not None and p is not None and ng > p)(at(own(i, ds_main, 'W_veg')),
                                                                          at(own(i, ds_main, 'P'))):
            ng_higher += 1
        t1.append(row)
    write_csv(files / 'ng_vs_p.csv', ['id', 'name', 'dataset', f'ng_{T}yr_{D}h_mm', f'p_{T}yr_{D}h_mm',
                                      'ng_vs_p_pct'], t1csv)

    # ---------------------------------------------------------------- figure 2 + table 2: future change in NG
    fig, axs = grid(len(args.ids))
    for ax, i in zip(axs, args.ids):
        top = 0
        for ds, color, lab in (('WRF_historical', GREY, 'WRF historical (WY1991–2021)'),
                               ('WRF_high', NG, 'WRF PGW high (WY2035–2065)')):
            c = own(i, ds, 'W_veg')
            if c is None:
                continue
            ax.fill_between(cv.T, c['lo'], c['hi'], color=color, alpha=0.15, lw=0)
            ax.plot(cv.T, c['depth'], color=color, lw=2, label=lab)
            top = max(top, np.nanmax(c['hi']))
        style(ax)
        ax.set_ylim(0, top * 1.05 if top else None)
        ax.set_title(label[i], fontsize=9, loc='left')
    axs[0].set_ylabel(f'NG {D}-hour depth (mm)', fontsize=8)
    for ax in axs[-4:]:
        ax.set_xlabel('return period (years)', fontsize=8)
    h, lab = axs[0].get_legend_handles_labels()
    fig.legend(h, lab, loc='upper center', ncol=2, frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(files / 'ng_future_curves.png', facecolor='white')
    plt.close(fig)

    t2, t2csv = [], []
    for i in args.ids:
        wh, wm, wf = (at(own(i, d, 'W_veg')) for d in ('WRF_historical', 'WRF_medium', 'WRF_high'))
        ch, cf = (at(own(i, d, 'W_veg')) for d in ('CESM_hist_ensemble_mean', 'CESM_futu_ensemble_mean'))
        mem = [pct(at(own(i, f'CESM_futu_LE{k}', 'W_veg')), at(own(i, f'CESM_hist_LE{k}', 'W_veg'))) for k in MEMBERS]
        mem = [m for m in mem if m is not None]
        nh, nf = (at(own(i, d, 'W_veg')) for d in ('CESM_hist_ensemble_mean_nearterm', 'CESM_futu_ensemble_mean_nearterm'))
        r = [wh, pct(wm, wh), pct(wf, wh), ch, pct(cf, ch), (min(mem), max(mem)) if mem else None, pct(nf, nh)]
        t2.append([label[i], f1(r[0]), fpct(r[1]), fpct(r[2]), f1(r[3]), fpct(r[4]),
                   f'{r[5][0]:+.0f}% to {r[5][1]:+.0f}%' if r[5] else '—', fpct(r[6])])
        t2csv.append([i, name[i]] + [None if x is None else round(x, 2) for x in r[:5]]
                     + ([round(r[5][0], 1), round(r[5][1], 1)] if r[5] else [None, None])
                     + [None if r[6] is None else round(r[6], 1)])
    write_csv(files / 'future_change.csv',
              ['id', 'name', 'wrf_historical_mm', 'wrf_medium_pct', 'wrf_high_pct', 'cesm_hist_mean_mm',
               'cesm_futu_vs_hist_pct', 'cesm_members_min_pct', 'cesm_members_max_pct', 'cesm_nearterm_pct'], t2csv)

    # ---------------------------------------------------------------- table 3: durations
    durs = [int(d) for d in alc.enc['duration'].values()]
    t3, t3csv = [], []
    for i in args.ids:
        row = [label[i]]
        for d in durs:
            ng, p = at(own(i, ds_main, 'W_veg', d)), at(own(i, ds_main, 'P', d))
            row.append(f'{f1(ng)} ({ng / p:.2f})' if ng is not None and p else '—')
            t3csv.append([i, name[i], d, ng, p])
        t3.append(row)
    write_csv(files / 'durations.csv', ['id', 'name', 'duration_h', f'ng_{T}yr_mm', f'p_{T}yr_mm'], t3csv)

    # ---------------------------------------------------------------- land cover (ngidf_places_fit_all_landcover)
    L, C = alc.shape['location'], alc.shape['land_cover']
    wrf, wveg, pv = alc.index['dataset'][ds_main], alc.index['variable']['W_veg'], alc.index['variable']['P']
    dd = alc.index['duration'][str(D)]
    has = np.isfinite(alc.xi).any(axis=(2, 3, 4))            # location x land_cover
    lc_locs = [l for l in range(L) if has[l].sum() > 1]
    lc_ids = [alc.enc['location'][l] for l in lc_locs]
    lc_info = place_info(lc_ids, args.places_json)
    t4, t4csv = [], []
    fig, axs = grid(len(lc_locs), ncols=min(3, max(1, len(lc_locs))), w=4.4, h=3.0) if lc_locs else (None, [])
    for ax, l in zip(axs, lc_locs):
        pid = alc.enc['location'][l]
        vals, los, his = [], [], []
        for c in range(C):
            cur = cv.get(alc, (l, c, wrf, wveg, dd), ds_main)
            vals.append(at(cur))
            los.append(None if cur is None or cur['lo'] is None else float(cur['lo'][ti]))
            his.append(None if cur is None or cur['hi'] is None else float(cur['hi'][ti]))
        p100 = next((at(cv.get(alc, (l, c, wrf, pv, dd), ds_main)) for c in range(C)
                     if np.isfinite(alc.xi[l, c, wrf, pv, dd])), None)     # P is the same for every cover
        x = np.arange(C)
        v = np.array([np.nan if a is None else a for a in vals])
        colors = [NG if c == current.get(l) else '#c9c9c9' for c in range(C)]
        ax.bar(x, np.nan_to_num(v), color=colors, width=0.72)
        err = np.array([[0 if a is None or b is None else a - b for a, b in zip(vals, los)],
                        [0 if a is None or b is None else b - a for a, b in zip(vals, his)]])
        ax.errorbar(x, np.nan_to_num(v), yerr=err, fmt='none', ecolor='#555555', elinewidth=0.9, capsize=2)
        if p100 is not None:
            ax.axhline(p100, color=P_INK, lw=1.2, ls='--')
            ax.annotate('P', (C - 0.5, p100), xytext=(2, 2), textcoords='offset points', fontsize=8)
        ax.set_xticks(x)
        ax.set_xticklabels([lc_names[c] for c in range(C)], rotation=60, fontsize=7.5)
        ax.grid(True, axis='y', color='#e3e3e3', lw=0.8)
        ax.set_axisbelow(True)
        for s in ('top', 'right'):
            ax.spines[s].set_visible(False)
        ax.tick_params(labelsize=8, color='#bbbbbb')
        if vals[current[l]] is None:
            ax.annotate('no curve:\nmodel\nstopped', (current[l], 0), xytext=(0, 4), textcoords='offset points',
                        ha='center', va='bottom', fontsize=7, color=NG)
        plabel = pid if lc_info[pid][0] == pid else f'{lc_info[pid][0]} ({pid})'
        ax.set_title(f'{plabel}, default land cover: {lc_names[current[l]]}', fontsize=9, loc='left')
        t4.append([plabel]
                  + [(f'**{f1(vals[c])}**' if c == current.get(l) else f1(vals[c])) for c in range(C)] + [f1(p100)])
        t4csv += [[pid, lc_info[pid][0], lc_names[c], c == current.get(l), vals[c], los[c], his[c], p100]
                  for c in range(C)]
    if lc_locs:
        axs[0].set_ylabel(f'NG {T}-year {D}-hour depth (mm)', fontsize=8)
        fig.tight_layout()
        fig.savefig(files / 'landcover_ng.png', facecolor='white')
        plt.close(fig)
    write_csv(files / 'landcover.csv', ['id', 'name', 'land_cover', 'default_land_cover', f'ng_{T}yr_{D}h_mm',
                                        'ci_lower_mm', 'ci_upper_mm', f'p_{T}yr_{D}h_mm'], t4csv)

    # ---------------------------------------------------------------- consistency checks
    fl = fit.shape['location']
    same_loc = fl == L and all(fit.enc['location'][k] == alc.enc['location'][k] for k in range(L))
    own_xi = np.full(fit.xi.shape, np.nan)
    own_al, own_n = own_xi.copy(), own_xi.copy()
    for l, c in current.items():
        own_xi[l], own_al[l], own_n[l] = alc.xi[l, c], alc.alpha[l, c], alc.n_fit[l, c]
    # comparison with the older release: the default-land-cover slice of the current one against it
    both = np.isfinite(own_xi) & np.isfinite(fit.xi)
    n_new = int((np.isfinite(own_xi) & ~np.isfinite(fit.xi)).sum())
    n_gone = int((~np.isfinite(own_xi) & np.isfinite(fit.xi)).sum())
    fv = fit.axes.index('variable')
    other = tuple(a for a in range(fit.xi.ndim) if a not in (0, fv))

    def var(a, v):
        return np.take(a, fit.index['variable'][v], axis=fv)

    new_T, old_T = own_xi + own_al * cv.y[ti], fit.xi + fit.alpha * cv.y[ti]    # depth at T, every curve
    cmp = {}
    for v in ('P', 'W_veg'):
        b = var(both, v)
        d = 100 * (var(new_T, v)[b] / var(old_T, v)[b] - 1)
        cmp[v] = dict(n=int(b.sum()), same=int((np.abs(d) < 1e-9).sum()),
                      med=float(np.median(d)), p5=float(np.percentile(d, 5)), p95=float(np.percentile(d, 95)),
                      big=float(d[np.argmax(np.abs(d))]))
    nb = np.isfinite(own_n) & np.isfinite(fit.n_fit)
    n_same = bool(np.array_equal(own_n[nb], fit.n_fit[nb]))
    ng_places = [int(np.isfinite(var(a, 'W_veg')).any(axis=tuple(x if x < fv else x - 1 for x in other)).sum())
                 for a in (fit.xi, own_xi)]
    # P is forcing: it must not change with the land cover
    p_diff = 0.0
    for l in lc_locs:
        pp = alc.xi[l, :, :, pv, :]
        ok = np.isfinite(pp).sum(axis=0) >= 2
        if ok.any():
            p_diff = max(p_diff, float(np.max(np.nanmax(pp[:, ok], axis=0) - np.nanmin(pp[:, ok], axis=0))))
    no_curve = [alc.enc['location'][l] for l in range(L) if not has[l].any()]
    agreement = json.loads(alc.attrs.get('agreement_with_ngidf_places', '{}'))

    # ---------------------------------------------------------------- write the report
    k_rows = [[f'{rp}', f'{cv.y[cv.col(rp)]:.3f}', f'{cv.kl[31][cv.col(rp)]:.3f}', f'{cv.ku[31][cv.col(rp)]:.3f}',
               f'{cv.kl[15][cv.col(rp)]:.3f}', f'{cv.ku[15][cv.col(rp)]:.3f}'] for rp in RPS]
    ex = own(args.ids[0], ds_main, 'W_veg')
    fl1 = alc.index['location'][args.ids[0]]
    req_one = wcs_url(args.server, REQUEST='GetCoverage', COVERAGEID=ALL, SUBSET=f'location({fl1})',
                      FORMAT='application/json')
    req_one = req_one.replace('&SUBSET=', f'&SUBSET=land_cover({own_lc[args.ids[0]]})&SUBSET=', 1)
    places_tbl = [[f'{name[i]}', i, loc[i], f1(places[i][1]) if places[i][1] is None else f'{places[i][1]:.3f}',
                   '—' if places[i][2] is None else f'{places[i][2]:.3f}',
                   '—' if own_lc[i] is None else lc_names[own_lc[i]]] for i in args.ids]

    host = urllib.parse.urlparse(args.server).netloc
    origin = (f"from local copies of the coverages ({', '.join(f'`{Path(f).name}`' for f in args.files)}) "
              f"instead of the server {host}. Run it without `--files` to read the server"
              if args.files else f"from the coverages on SNAP's Rasdaman server ({host}). Run it again to "
              "refresh the report; it needs only network access")
    md = f"""# NG-IDF curves from the coverages on Zeus

_Generated {today} by [`scripts/reports/coverage_report.py`](../../scripts/reports/coverage_report.py)
{origin}._

This report reads the NG-IDF coverages the way the SNAP API will: it fetches the stored Gumbel fit of every
curve (ξ, α and the number of years fitted) and rebuilds the curves and their {cv.level:g}% confidence bands
with the formulas and k table stored in the coverage metadata. How that works is explained in
[the Gumbel and k-table guide](../gumbel_and_k_table.md); the coverages themselves in the
[README](../../README.md#the-coverages).

**NG-IDF** (next-generation IDF) describes water reaching the ground: rain plus snowmelt, the model variable
`W_veg`. A **precipitation IDF** describes what falls (`P`). Where NG is larger than P, a design based on
precipitation alone would be undersized. All depths are in mm over the duration (inches = mm / 25.4).

## Sources

| Coverage | Shape (axes) | Created | Processing code | Size |
|---|---|---|---|---:|
| [`{ALL}`]({alc.describe_url}) | {' × '.join(f'{a} {alc.shape[a]}' for a in alc.axes)} | {alc.attrs.get('date_created', '?')} | `{alc.attrs.get('processing_code', '?').split()[-1][:7]}` | {alc.size_mb:.1f} MB |
| [`{FIT}`]({fit.describe_url}) | {' × '.join(f'{a} {fit.shape[a]}' for a in fit.axes)} | {fit.attrs.get('date_created', '?')} | `{fit.attrs.get('processing_code', '?').split()[-1][:7]}` | {fit.size_mb:.1f} MB |

- `{ALL}` is the current release. It holds each place at its default land cover (given by the attribute
  `current_land_cover`) and the same place run with each other land cover of the app's Point Mode, where those
  runs exist. Every section below reads it.
- `{FIT}` is an older release, kept on the server: every place at its default land cover, without the
  `land_cover` axis. Only the comparison at the end of section 6 reads it.
- Model: {alc.attrs.get('app_source', '?').split(' (')[0]}.
- Unless a table says otherwise: dataset **{LABELS[ds_main]}**, duration **{D} h**, return period **{T} years**.

## 1. NG-IDF and precipitation IDF curves

![NG-IDF and precipitation IDF curves, {LABELS[ds_main]}, {D} h](./{FILES}/ng_vs_p_curves.png)

_{LABELS[ds_main]}, {D}-hour duration. Lines are the fitted Gumbel curves; shading is the {cv.level:g}% band
(ξ + α·k from the k table). The land cover under each name is the place's default land cover._

At the {T}-year {D}-hour depth, NG is larger than P at {ng_higher} of {len(args.ids)} places with {LABELS[ds_main]}.

## 2. NG compared with P, by dataset

{T}-year {D}-hour depth: **NG / P in mm (how much larger NG is than P)**. A positive percentage means a
precipitation-based design would be undersized at that return period.

{md_table(['Place'] + [LABELS[d] for d in t1_ds], t1)}

_Daymet is daily, so it has curves for 24, 48 and 72 h only. The CESM2-LE columns are the mean of the 4
members (LE2, LE4, LE7, LE9), as in the app. Historical periods are water years 1991–2021; WRF PGW and the
CESM2-LE future runs are water years 2035–2065. Numbers: [`ng_vs_p.csv`](./{FILES}/ng_vs_p.csv)._

## 3. Future change in NG

![NG-IDF curves, WRF historical and PGW high, {D} h](./{FILES}/ng_future_curves.png)

{T}-year {D}-hour NG depth now (mm), and its change in the future runs:

{md_table(['Place', 'WRF historical (mm)', 'WRF PGW medium', 'WRF PGW high', 'CESM2-LE hist. mean (mm)',
           'CESM2-LE future mean', 'CESM2-LE members', 'CESM2-LE near-term'], t2)}

_WRF PGW medium and high: pseudo-global-warming runs of WY2035–2065 compared with WRF historical.
CESM2-LE future mean: the mean curve of the 4 members, WY2035–2065 against WY1991–2021. Members: the range
of the 4 members' own changes. Near-term: the 15-year windows WY2035–2049 against WY2007–2021. Numbers:
[`future_change.csv`](./{FILES}/future_change.csv)._

## 4. Across durations

{T}-year NG depth (mm) for each duration, {LABELS[ds_main]}; in brackets NG / P.

{md_table(['Place'] + [f'{d} h' for d in durs], t3)}

_Numbers: [`durations.csv`](./{FILES}/durations.csv)._

## 5. Land cover

Read from `{ALL}`. Each panel shows the {T}-year {D}-hour NG depth ({LABELS[ds_main]}) for the same place run
with each of the ten land covers of the app's Point Mode. The place's default land cover is highlighted, the dashed
line is P (the same for every cover), and the whiskers are the {cv.level:g}% band.

**Provisional.** {len(lc_locs)} places have the other land covers so far. For a changed cover, the LAI and
canopy height are a stand-in until H. Yan gives a rule: the median of that class in H. Yan's
Interior table, LAI and height 0 for Open, and the Grass values for Moss.

{"![NG-IDF by land cover](./" + FILES + "/landcover_ng.png)" if lc_locs else "_No place has land-cover scenarios in this coverage._"}

{md_table(['Place'] + [lc_names[c] for c in range(C)] + ['P'], t4) if lc_locs else ''}

_Bold: the place's default land cover. Numbers, with the band: [`landcover.csv`](./{FILES}/landcover.csv)._

## 6. Checks on the coverages

| Check | Result |
|---|---|
| Both coverages list the same {L} places in the same order | {'yes' if same_loc else '**no**'} |
| P is the same for every land cover | largest spread of P's ξ across covers at the {len(lc_locs)} land-cover places: {p_diff:.4g} mm |
| Places with no curve at all | {len(no_curve)}: {', '.join(no_curve) or 'none'} |
| Curves rebuilt from the fit vs the 51-point curves (from the coverage metadata, measured when it was built) | {agreement.get('curves_fitted', '?'):,} curves; largest difference in depth {agreement.get('magnitude_max_abs_diff_mm', '?')} mm, in ensemble range {agreement.get('ensemble_range_max_abs_diff_mm', '?')} mm |

**Compared with the older release.** The default-land-cover slice of `{ALL}` against `{FIT}`, over every
dataset and duration, at the {T}-year depth:

| | Result |
|---|---|
| Places with NG curves | {ng_places[0]} in `{FIT}`, {ng_places[1]} in `{ALL}` |
| Curves | {int(both.sum()):,} in both; {n_new:,} only in `{ALL}`, {n_gone:,} only in `{FIT}`; same number of years fitted: {'yes' if n_same else 'no'} |
| Precipitation (`P`) | {cmp['P']['same']:,} of {cmp['P']['n']:,} identical{'' if cmp['P']['same'] == cmp['P']['n'] else '; largest change ' + fpct(cmp['P']['big'])} |
| NG (`W_veg`) | {cmp['W_veg']['n']:,} curves; median change {cmp['W_veg']['med']:+.2f}%, 5th to 95th percentile {cmp['W_veg']['p5']:+.1f}% to {cmp['W_veg']['p95']:+.1f}%, largest {cmp['W_veg']['big']:+.0f}% |

What changed between the releases is in the [README history](../../README.md#history).

<details><summary>Why those places, and other nodata entries (the coverage's <code>nodata_locations</code> attribute)</summary>

{alc.attrs.get('nodata_locations', '')}

</details>

## 7. How the numbers are computed

For a curve with location ξ, scale α and n_fit years fitted, at return period T (non-exceedance probability
p = 1 − 1/T):

```
depth(T)    = ξ − α · ln(−ln p)
ci_lower(T) = ξ + α · k_lower[n_fit](p)
ci_upper(T) = ξ + α · k_upper[n_fit](p)
```

The ensemble-mean rows store the mean ξ and α of the 4 CESM2-LE members, which gives the app's ensemble mean
curve exactly; they have no band, and the member range is the lowest and highest of the 4 member curves at
each return period. Part of the k table (`ci_k_table` in the metadata; y is the depth of the standard curve,
ξ = 0 and α = 1):

{md_table(['T (years)', 'y', 'k_lower, 31 yr', 'k_upper, 31 yr', 'k_lower, 15 yr', 'k_upper, 15 yr'], k_rows)}

Example: {name[args.ids[0]]}, {LABELS[ds_main]}, NG, {D} h: ξ = {ex['xi']:.2f} mm, α = {ex['alpha']:.2f} mm,
n_fit = {int(ex['n_fit'])}. The {T}-year depth is {ex['xi']:.2f} + {ex['alpha']:.2f} × {cv.y[ti]:.3f} =
{ex['depth'][ti]:.1f} mm, with a {cv.level:g}% band of {ex['lo'][ti]:.1f} to {ex['hi'][ti]:.1f} mm.

**Requests.** The report fetches each whole coverage as netCDF (the metadata comes with it):

```
{fit.url}
{alc.url}
```

One place as JSON (each cell is the string `"xi alpha n_fit"`, `null` for nodata):

```
{req_one}
```

## Appendix: the places shown

| Place | ID | `location` index | Latitude | Longitude | Default land cover |
|---|---|---:|---:|---:|---|
""" + '\n'.join('| ' + ' | '.join(str(c) for c in r) + ' |' for r in places_tbl) + f"""

Names and coordinates are from the SNAP API place list ({PLACES_URL}); the default land cover is from the
`current_land_cover` attribute of `{ALL}`. The curves of these places for every dataset, variable and
duration, at return periods {', '.join(map(str, RPS))} years, are in [`curves.csv`](./{FILES}/curves.csv) (the datasets
of the tables above; the single CESM2-LE members are in the coverage).
"""
    out = args.out_dir / 'ngidf_coverage_report.md'
    out.write_text(md)
    print(out)


if __name__ == '__main__':
    main()
