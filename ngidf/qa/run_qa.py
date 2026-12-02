"""Science QA of a set of production runs and their coverage (pipeline stage `qa`).

Writes <out>/qa.json and <out>/figures/*.png:

  fidelity    Every run's adaptations.diff (what our per-run copy changes in the app) is reduced to a
              signature (seed, coordinates and dataset names masked). All runs should share one or two
              signatures (Daymet vs WRF/CESM coordinate file); each is checked line by line.
              config_vs_template.diff: which DHSVM config keys the app filled in, and how many values.
  fits        From each run's result.npz: annual maxima per fit (the app drops the first), quantiles
              non-decreasing in probability, CI brackets the fitted value, no missing values.
  science     From the coverage (each place's own land cover): 100-yr 24-h depths, NG/P ratio by land cover,
              rain/snowmelt/rain-on-snow mix of the W_veg annual maxima, CESM future change; maps and community
              curves. Land-cover scenarios: 100-yr 24-h NG per land cover at the places that have them, and
              whether precipitation (P) stays the same across land covers, as it must (it is forcing).

Runs are those of the runs stage (<place>/<dataset>) and, when given, of the runs_landcover stage
(the manifest's run_dir, <place>/<land cover>/<dataset>).
"""
import argparse
import ast
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from netCDF4 import Dataset  # noqa: E402

# reference palette (dataviz skill, references/palette.md), light mode
SERIES = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100']
TEXT, TEXT2, GRID, SURFACE = '#0b0b0b', '#52514e', '#e4e3df', '#fcfcfb'
SEQ = LinearSegmentedColormap.from_list('seq', ['#cde2fb', '#86b6ef', '#3987e5', '#1c5cab', '#0d366b'])
DIV = LinearSegmentedColormap.from_list('div', ['#1c5cab', '#86b6ef', '#f0efec', '#f1a3a2', '#b02a2a'])
COMMUNITIES = ['AK124', 'AK62', 'AK15', 'AK172', 'AK142', 'AK36', 'AK418', 'AK22']  # as in the PDF report
CURVE_SETS = [('Daymet_historical', 'Daymet historical'), ('WRF_historical', 'WRF historical'),
              ('CESM_hist_ensemble_mean', 'CESM historical (ens. mean)'),
              ('CESM_futu_ensemble_mean', 'CESM future (ens. mean)')]
I100 = 49  # p = 0.99 -> 100-year
ARI = [1 / (1 - p) for p in [round(0.50 + 0.01 * i, 2) for i in range(50)] + [0.998]]

plt.rcParams.update({'font.size': 9, 'axes.edgecolor': GRID, 'axes.labelcolor': TEXT2, 'xtick.color': TEXT2,
                     'ytick.color': TEXT2, 'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': 0.6,
                     'axes.spines.top': False, 'axes.spines.right': False, 'figure.facecolor': SURFACE,
                     'axes.facecolor': SURFACE, 'savefig.facecolor': SURFACE, 'axes.titlecolor': TEXT,
                     'axes.titlesize': 9, 'legend.frameon': False, 'lines.linewidth': 2})


# ---------------------------------------------------------------------------------------- fidelity
def diff_signature(text):
    t = re.sub(r'set\.seed\(\d+\)', 'set.seed(<seed>)', text)
    t = re.sub(r'-?\d+\.\d{5}', '<coord>', t)
    t = re.sub(r'met/[A-Za-z0-9_]+/', 'met/<dataset>/', t)
    t = re.sub(r' -> \S+', ' -> <path>', t)
    t = re.sub(r'@@[^@]*@@', '@@', t)
    return t


def check_adaptation(text):
    """The changes we allow, and nothing else."""
    problems = []
    blocks = re.split(r'(?m)^--- ', text)
    for b in blocks[1:]:
        name = b.split('\n', 1)[0].strip()
        added = [l[1:] for l in b.splitlines() if l.startswith('+') and not l.startswith('+++')]
        removed = [l[1:] for l in b.splitlines() if l.startswith('-') and not l.startswith('---')]
        if name == 'app/get_IDF.R':
            ok_add = all(re.fullmatch(r'set\.seed\(\d+\)  # ngidf batch adaptation', l) or l == 'library(lmom)'
                         for l in added)
            ok_rm = removed == ["library(lmom, lib.loc='/hongxiang/app/Rlibrary')"]
            if not (ok_add and ok_rm and len(added) == 2):
                problems.append('get_IDF.R: unexpected change')
        elif name.startswith('app/example_config/param_5cluster'):
            if removed or len(added) != 1:
                problems.append('snow parameter table: expected exactly one added row')
        elif name.startswith('app/static/'):
            if len(added) != 1:
                problems.append(f'{name}: expected one coordinate line')
    return problems


def run_list(runs_root, manifest):
    """[(run dir, label, dataset)] for a manifest; run_dir column if present, else <place>/<dataset>."""
    out = []
    for r in manifest.itertuples(index=False):
        rd = getattr(r, 'run_dir', None)
        rd = rd if isinstance(rd, str) and rd else f'{r.place_id}/{r.dataset}'
        out.append((Path(runs_root) / rd, rd, r.dataset))
    return out


def fidelity(runs, runs_root):
    sigs, examples, problems, n = Counter(), {}, [], 0
    keys = defaultdict(set)
    key_runs = Counter()
    for d, label, _ in runs:
        f = d / 'adaptations.diff'
        if not f.exists():
            continue
        n += 1
        t = f.read_text()
        s = diff_signature(t)
        sigs[s] += 1
        examples.setdefault(s, dict(run=label, diff=t))
        p = check_adaptation(t)
        if p:
            problems.append(dict(run=label, problems=p))
        c = d / 'config_vs_template.diff'
        if c.exists():
            for line in c.read_text().splitlines():
                if line.startswith('+') and not line.startswith('+++') and '=' in line:
                    k, v = line[1:].split('=', 1)
                    k = re.sub(r'\s+', ' ', k.strip())
                    keys[k].add(v.split('#')[0].strip())
                    key_runs[k] += 1
    cfg = sorted([dict(key=k, runs=key_runs[k], distinct_values=len(v),
                       example=sorted(v)[0][:60] if len(v) == 1 else f'{len(v)} values') for k, v in keys.items()],
                 key=lambda x: x['key'])
    ex_cfg = None
    for pid, ds in (('AK124', 'WRF_historical'), ('AK124', 'Daymet')):
        c = runs_root / pid / ds / 'config_vs_template.diff'
        if c.exists():
            ex_cfg = dict(run=f'{pid}/{ds}', diff=c.read_text())
            break
    return dict(runs_with_diff=n, signatures=[dict(count=c, **examples[s]) for s, c in sigs.most_common()],
                runs_with_unexpected_changes=len(problems), unexpected=problems[:20], config_keys=cfg,
                config_example=ex_cfg)


# -------------------------------------------------------------------------------------------- fits
def fits(runs):
    rows = []
    for d, _, dataset in runs:
        rj = d / 'run.json'
        if not rj.exists() or json.loads(rj.read_text()).get('status') != 'ok':
            continue
        z = np.load(d / 'result.npz')
        for k in z.files:
            m = re.fullmatch(r'(full|near)/IDF_(\d+h)_(P|W_veg)', k)
            if not m:
                continue
            win, dur, var = m.groups()
            a = z[k]
            am = z[f'{win}/am_{dur}_{var}']
            mag, lo, hi = a
            rows.append(dict(dataset=dataset, window=win, var=var, dur=dur, am=len(am),
                             finite=bool(np.isfinite(a).all()),
                             monotonic=bool(np.all(np.diff(mag) >= -0.01)),
                             ci_brackets=bool(np.all((lo <= mag + 0.01) & (mag <= hi + 0.01)))))
    df = pd.DataFrame(rows)
    if df.empty:
        return dict(fits=0), df
    am = df.groupby(['dataset', 'window']).am.agg(lambda s: dict(Counter(s))).reset_index()
    am['used_in_fit'] = am.am.map(lambda c: {int(k) - 1: v for k, v in c.items()})
    out = dict(fits=len(df), all_finite=int(df.finite.sum()), monotonic=int(df.monotonic.sum()),
               ci_brackets=int(df.ci_brackets.sum()),
               am_counts=[dict(dataset=r.dataset, window=r.window, used_in_fit=r.used_in_fit) for r in am.itertuples()])
    return out, df


# ----------------------------------------------------------------------------------------- science
def enc(nc, name):
    return ast.literal_eval(nc[name].encoding)


def own_cover(a, current, fill):
    """(location, land_cover, ...) -> (location, ...): each location's own land cover (fill where it has none)."""
    out = np.full(a.shape[:1] + a.shape[2:], fill, dtype=a.dtype)
    for li, ci in current.items():
        out[li] = a[li, ci]
    return out


def load_cov(cov_dir):
    """Read ngidf_places(.nc, _am.nc). mag/lo/hi and the AM arrays are each place's own land cover, so the
    science summary reads coverages with or without the land_cover axis alike; lc_mag keeps the axis."""
    with Dataset(Path(cov_dir) / 'ngidf_places.nc') as nc:
        loc, ds, var, dur = enc(nc, 'location'), enc(nc, 'dataset'), enc(nc, 'variable'), enc(nc, 'duration')
        has_lc = 'land_cover' in nc.dimensions
        lc = enc(nc, 'land_cover') if has_lc else None
        current = ast.literal_eval(nc.getncattr('current_land_cover')) if has_lc else None
        raw = {b: np.ma.filled(nc[b][:].astype(float), np.nan) for b in ('magnitude', 'ci_lower', 'ci_upper')}
        attrs = {k: nc.getncattr(k) for k in nc.ncattrs()}
    lc_mag = raw['magnitude'] if has_lc else None
    if has_lc:
        raw = {b: own_cover(a, current, np.nan) for b, a in raw.items()}
    mech = None
    am_path = Path(cov_dir) / 'ngidf_places_am.nc'
    if am_path.exists():
        with Dataset(am_path) as nc:
            m, u = np.ma.filled(nc['mechanism'][:], -9999), np.ma.filled(nc['used_in_fit'][:], -9999)
            if 'land_cover' in nc.dimensions:
                m, u = own_cover(m, current, -9999), own_cover(u, current, -9999)
            mech = dict(ds=enc(nc, 'dataset'), dur=enc(nc, 'duration'), mech=m, used=u)
    inv = lambda e: {v: k for k, v in e.items()}  # noqa: E731
    return dict(loc=[loc[i] for i in range(len(loc))], ds=inv(ds), var=inv(var), dur=inv(dur), mag=raw['magnitude'],
                lo=raw['ci_lower'], hi=raw['ci_upper'], attrs=attrs, am=mech, lc=lc, current=current, lc_mag=lc_mag)


def landcover_scenarios(cov, places):
    """100-yr 24-h NG and P per land cover at the places with curves for more than their own cover, and the
    largest difference in P between land covers (P is forcing: it must not depend on the cover)."""
    if cov['lc_mag'] is None:
        return None
    a, d24, I = cov['lc_mag'], cov['dur'][24], I100
    P, NG = cov['var']['P'], cov['var']['W_veg']
    names = places.set_index('id')['name']
    rows, pdiff, nplaces = [], [], 0
    for li, own in cov['current'].items():
        have = [ci for ci in cov['lc'] if np.isfinite(a[li, ci]).any()]
        if len(have) < 2:
            continue
        nplaces += 1
        pid = cov['loc'][li]
        for ci in have:
            pdiff.append(np.nanmax(np.abs(a[li, ci, :, P] - a[li, own, :, P])) if np.isfinite(a[li, own, :, P]).any()
                         else np.nan)
            row = dict(place=f'{pid} {names.get(pid, "")}', land_cover=cov['lc'][ci] + (' (own)' if ci == own else ''))
            for key, lab in (('WRF_historical', 'NG_WRF_hist'), ('Daymet_historical', 'NG_Daymet'),
                             ('CESM_futu_ensemble_mean', 'NG_CESM_futu')):
                v = a[li, ci, cov['ds'][key], NG, d24, I]
                row[lab] = round(float(v), 1) if np.isfinite(v) else None
            p = a[li, ci, cov['ds']['WRF_historical'], P, d24, I]
            ng = row['NG_WRF_hist']
            row['NG_over_P_WRF_hist'] = round(ng / float(p), 3) if ng is not None and np.isfinite(p) else None
            rows.append(row)
    pdiff = [x for x in pdiff if np.isfinite(x)]
    return dict(places=nplaces, rows=rows,
                p_max_abs_diff_mm=round(float(max(pdiff)), 4) if pdiff else None)


def science(cov, places, defaults, fig_dir):
    out, figs = {}, {}
    pl = places.set_index('id').loc[cov['loc']]
    lc = defaults.set_index('id').reindex(cov['loc']).land_cover.fillna('none').values
    d24 = cov['dur'][24]
    P, NG = cov['var']['P'], cov['var']['W_veg']
    v100 = lambda key, v: cov['mag'][:, cov['ds'][key], v, d24, I100]  # noqa: E731

    rows = []
    for key in ['Daymet_historical', 'WRF_historical', 'WRF_high', 'CESM_hist_ensemble_mean', 'CESM_futu_ensemble_mean']:
        p, g = v100(key, P), v100(key, NG)
        rows.append(dict(dataset=key, places=int(np.isfinite(g).sum()), P_median_mm=round(float(np.nanmedian(p)), 1),
                         NG_median_mm=round(float(np.nanmedian(g)), 1),
                         NG_over_P_median=round(float(np.nanmedian(g / p)), 3)))
    out['depth_100yr_24h'] = rows

    ratio = v100('WRF_historical', NG) / v100('WRF_historical', P)
    out['ng_over_p_by_cover'] = [dict(land_cover=c, places=int(np.isfinite(ratio[lc == c]).sum()),
                                      median=round(float(np.nanmedian(ratio[lc == c])), 3),
                                      p10=round(float(np.nanpercentile(ratio[lc == c], 10)), 3),
                                      p90=round(float(np.nanpercentile(ratio[lc == c], 90)), 3))
                                 for c in sorted(set(lc)) if np.isfinite(ratio[lc == c]).any()]

    if cov['am'] is not None:
        a = cov['am']
        inv = {v: k for k, v in a['ds'].items()}
        dd = {v: k for k, v in a['dur'].items()}[24]
        mix = []
        for name, i in inv.items():
            m = a['mech'][:, i, NG, dd, :]
            u = a['used'][:, i, NG, dd, :] == 1
            vals = m[u & (m > 0)]
            if vals.size:
                mix.append(dict(dataset=name, rain=round(float((vals == 1).mean()), 3),
                                snowmelt=round(float((vals == 2).mean()), 3),
                                rain_on_snow=round(float((vals == 3).mean()), 3), maxima=int(vals.size)))
        out['mechanism_24h'] = mix

    fut, hist = v100('CESM_futu_ensemble_mean', NG), v100('CESM_hist_ensemble_mean', NG)
    chg = 100 * (fut - hist) / hist
    out['cesm_change_ng_100yr_24h_pct'] = dict(median=round(float(np.nanmedian(chg)), 1),
                                               p10=round(float(np.nanpercentile(chg, 10)), 1),
                                               p90=round(float(np.nanpercentile(chg, 90)), 1))
    out['landcover'] = landcover_scenarios(cov, places)

    lon = pl.longitude.values.astype(float)
    lon = np.where(lon > 0, lon - 360, lon)
    lat = pl.latitude.values.astype(float)

    def amap(vals, title, cmap, norm, label, name):
        f, ax = plt.subplots(figsize=(6.4, 4.2))
        ok = np.isfinite(vals)
        ax.scatter(lon[~ok], lat[~ok], s=10, facecolor='none', edgecolor='#a9a8a2', linewidth=0.8, label='nodata')
        sc = ax.scatter(lon[ok], lat[ok], c=vals[ok], s=16, cmap=cmap, norm=norm, edgecolor=SURFACE, linewidth=0.4)
        cb = f.colorbar(sc, ax=ax, shrink=0.8)
        cb.set_label(label, color=TEXT2)
        cb.outline.set_visible(False)
        ax.set_title(title, loc='left')
        ax.set_xlabel('longitude')
        ax.set_ylabel('latitude')
        ax.set_aspect(1 / np.cos(np.radians(62)))
        ax.legend(loc='lower left', fontsize=8)
        f.tight_layout()
        f.savefig(fig_dir / f'{name}.png', dpi=130)
        plt.close(f)
        figs[name] = title

    g = v100('WRF_historical', NG)
    amap(g, '100-year 24-hour NG (W_veg), WRF historical', SEQ, plt.Normalize(np.nanpercentile(g, 2),
                                                                             np.nanpercentile(g, 98)), 'mm', 'map_ng_wrf_hist')
    amap(ratio, 'NG / precipitation, 100-year 24-hour, WRF historical', DIV, TwoSlopeNorm(1.0, np.nanmin(ratio),
                                                                                       max(np.nanmax(ratio), 1.01)),
         'ratio (1 = same as precipitation)', 'map_ng_over_p')
    lim = float(np.nanpercentile(np.abs(chg), 98)) or 1
    amap(chg, '100-year 24-hour NG: CESM future vs historical (ensemble means)', DIV, TwoSlopeNorm(0, -lim, lim),
         '% change', 'map_cesm_change')

    # community curves (small multiples: one row per community, P | NG), PER_FIGURE communities per figure so
    # that each figure fits on one page of the PDF
    ids = [i for i in COMMUNITIES if i in cov['loc']]
    PER_FIGURE = 4
    groups = [ids[k:k + PER_FIGURE] for k in range(0, len(ids), PER_FIGURE)]
    for g, group in enumerate(groups, 1):
        f, axes = plt.subplots(len(group), 2, figsize=(7.2, 2.0 * len(group) + 0.5), sharex=True, squeeze=False)
        for r, pid in enumerate(group):
            li = cov['loc'].index(pid)
            for c, (v, vname) in enumerate([(P, 'Precipitation (P)'), (NG, 'NG (W_veg)')]):
                ax = axes[r, c]
                for k, (key, lab) in enumerate(CURVE_SETS):
                    y = cov['mag'][li, cov['ds'][key], v, d24]
                    if np.isfinite(y).any():
                        ax.plot(ARI, y, color=SERIES[k], label=lab)
                        lo, hi = cov['lo'][li, cov['ds'][key], v, d24], cov['hi'][li, cov['ds'][key], v, d24]
                        if np.isfinite(lo).any():
                            ax.fill_between(ARI, lo, hi, color=SERIES[k], alpha=0.12, linewidth=0)
                ax.set_xscale('log')
                ax.set_xticks([2, 5, 10, 25, 50, 100, 500], ['2', '5', '10', '25', '50', '100', '500'])
                ax.set_title(f"{pid} {pl.loc[pid, 'name']}: {vname}", loc='left')
                if c == 0:
                    ax.set_ylabel('24-h depth (mm)')
        for ax in axes[-1]:
            ax.set_xlabel('return period (years)')
        h, l_ = axes[0, 0].get_legend_handles_labels()
        height = 2.0 * len(group) + 0.5
        f.legend(h, l_, loc='upper center', ncol=2, bbox_to_anchor=(0.5, 1.0))
        f.tight_layout(rect=(0, 0, 1, 1 - 0.5 / height))
        name = f'community_curves_{g}'
        f.savefig(fig_dir / f'{name}.png', dpi=120)
        plt.close(f)
        part = f' (part {g} of {len(groups)})' if len(groups) > 1 else ''
        figs[name] = (f'24-hour IDF curves for the communities in the PDF report{part}; shading = CI of single '
                      'runs (none for ensemble means, as in the app)')
    return out, figs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs-root', required=True)
    ap.add_argument('--manifest', required=True)
    ap.add_argument('--landcover-runs-root', help='runs of the runs_landcover stage')
    ap.add_argument('--landcover-manifest', help='manifest of the runs_landcover stage')
    ap.add_argument('--coverage-dir', required=True)
    ap.add_argument('--places', required=True)
    ap.add_argument('--defaults', required=True)
    ap.add_argument('--out-dir', required=True)
    a = ap.parse_args()
    out = Path(a.out_dir)
    (out / 'figures').mkdir(parents=True, exist_ok=True)
    runs_root = Path(a.runs_root)
    runs = run_list(runs_root, pd.read_csv(a.manifest))
    if a.landcover_manifest and Path(a.landcover_manifest).exists():
        runs += run_list(a.landcover_runs_root, pd.read_csv(a.landcover_manifest))
    fid = fidelity(runs, runs_root)
    fit, _ = fits(runs)
    cov = load_cov(a.coverage_dir)
    sci, figs = science(cov, pd.read_csv(a.places), pd.read_csv(a.defaults), out / 'figures')
    res = dict(fidelity=fid, fits=fit, science=sci, figures=figs, coverage_dir=a.coverage_dir)
    (out / 'qa.json').write_text(json.dumps(res, indent=1, default=str) + '\n')
    print(json.dumps(dict(fits=fit, signatures=[s['count'] for s in fid['signatures']],
                          unexpected=fid['runs_with_unexpected_changes']), indent=1, default=str))


if __name__ == '__main__':
    main()
