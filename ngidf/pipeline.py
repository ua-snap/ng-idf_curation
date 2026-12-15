"""Stage runner for the NG-IDF pipeline: fingerprints, stage directories, reports, releases.

Every stage writes into  $DATA_ROOT/stages/<stage>/<fingerprint>/  where the fingerprint is a hash
of exactly what the stage reads: the content of its code files, the content (or identity, for the
read-only 86 TB archive) of its inputs, its parameters and the fingerprints of the environments it
runs in. A stage whose directory already holds a passing report.json is skipped, so

  * a new model version (config/model_versions/<label>.env) reruns only the stages that read the
    app: app checkout -> DHSVM build -> reference runs -> production runs -> coverage -> QA;
  * nothing is ever overwritten: a changed stage gets a new directory.

The Prefect flow (ua-snap/prefect, ng_idf/) drives it over SSH: `plan`, then `submit` for every
stage that is ready, waits for the Slurm jobs, then `finalize`. Each command prints one JSON document
on stdout (progress goes to stderr), which the flow parses.

  python -I ngidf/pipeline.py info       [--model-version L]          # JSON: model, commit, paths
  python -I ngidf/pipeline.py plan       [--model-version L]          # JSON: all stages, status
  python -I ngidf/pipeline.py prepare    --stage S                    # create dir, job.env; JSON jobs
  python -I ngidf/pipeline.py finalize   --stage S                    # checks -> report.json
  python -I ngidf/pipeline.py submit     --stage S [--wait]           # prepare + sbatch (+ finalize)
  python -I ngidf/pipeline.py retire     --stage S                    # move a failed attempt aside
  python -I ngidf/pipeline.py adopt      --stage S --source DIR       # register outputs made before
  python -I ngidf/pipeline.py release    --name N                     # collect reports of all stages
  python -I ngidf/pipeline.py package    [--flow-run F] [--out-dir D] # the QC package (PDF) of the current state
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'ngidf'))
import appinfo  # noqa: E402
import landcover  # noqa: E402

# Bump when the meaning of a stage's outputs changes without a change in the files it hashes.
SCHEMA = 1
WRF_CESM = ['WRF_historical', 'WRF_medium', 'WRF_high'] + [
    f'CESM_{p}_LE{m}' for p in ('hist', 'futu') for m in (2, 4, 7, 9)]
FORCING_DATASETS = WRF_CESM + ['Daymet']
# Reference points: one per land cover, inside the author's Interior table and
# forcing domain, so his own defaults and forcing apply directly.
REFERENCE_PLACES = ['AK62', 'AK54', 'AK571', 'AK344', 'AK124']
REFERENCE_DATASETS = ['Daymet', 'WRF_historical', 'CESM_hist_LE2']


# ----------------------------------------------------------------------------------------- helpers
def load_kv(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    return appinfo.sha256_file(path)


def hash_obj(obj):
    return sha256_bytes(json.dumps(obj, sort_keys=True, default=str).encode())


def listing_hash(directory, pattern='*'):
    """Hash of (name, size) of the files in a directory: identity of a large read-only input."""
    d = Path(directory)
    if not d.exists():
        return None
    items = sorted((str(p.relative_to(d)), p.stat().st_size) for p in d.glob(pattern) if p.is_file())
    return hash_obj(items)


def csv_columns_hash(path, columns, dropna=None):
    import pandas as pd
    df = pd.read_csv(path, dtype=str)
    if dropna:
        df = df.dropna(subset=[dropna])
    return hash_obj(df[columns].sort_values(columns).values.tolist())


def now():
    return dt.datetime.now().astimezone().isoformat(timespec='seconds')


def git(*args, cwd=REPO):
    r = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def audit_commit(path):
    """Commit of the rasdaman-audit clone, marked dirty if it has local changes; 'missing' if not a clone."""
    c = git('rev-parse', 'HEAD', cwd=path)
    if not c:
        return 'missing'
    return c + ('-dirty' if git('status', '--porcelain', '--untracked-files=no', cwd=path) else '')


def uncommitted(files):
    """The files whose content differs from the committed version at HEAD (or that are not committed)."""
    out = []
    for f in files:
        if git('rev-parse', '--verify', '-q', f'HEAD:{f}') != git('hash-object', str(REPO / f)):
            out.append(f)
    return out


class NotReady(Exception):
    """An upstream stage has no passing report yet, so this stage's fingerprint is unknown."""


# ----------------------------------------------------------------------------------------- context
class Context:
    def __init__(self, model_version=None, data_root=None):
        paths = load_kv(REPO / 'config/paths.env')
        for k in list(paths):
            paths[k] = os.environ.get(k, paths[k])
        if data_root:
            paths['DATA_ROOT'] = data_root
        self.paths = paths
        self.data_root = Path(paths['DATA_ROOT'])
        label = model_version or os.environ.get('MODEL_VERSION') or \
            (REPO / 'config/model_versions/CURRENT').read_text().strip()
        self.model_file = REPO / f'config/model_versions/{label}.env'
        if not self.model_file.exists():
            raise SystemExit(f'unknown model version {label!r}: {self.model_file} not found')
        self.model = load_kv(self.model_file)
        self.commit = git('rev-parse', 'HEAD')
        self.dirty = bool(git('status', '--porcelain', '--untracked-files=no'))
        self._fp = {}

    def raw(self, rel):
        return self.data_root / rel

    def author_table(self):
        """H. Yan's Interior defaults table: the version from his email of 8 Dec 2026 (paths.env AUTHOR_TABLE),
        which his app repo does not have yet."""
        return self.raw(self.paths['AUTHOR_TABLE'])

    def stage_dir(self, name):
        return self.data_root / 'stages' / name / self.fingerprint(name)[:16]

    def out(self, name):
        return self.stage_dir(name) / 'out'

    def require(self, name):
        """Output dir of an upstream stage that must already have passed."""
        d = self.stage_dir(name)
        rep = d / 'report.json'
        if not rep.exists() or json.loads(rep.read_text()).get('status') not in ('pass', 'warn'):
            raise NotReady(f'{name} has not passed yet ({d})')
        return d / 'out'

    def fingerprint(self, name):
        if name not in self._fp:
            st = STAGES[name]
            comp = dict(stage=name, schema=SCHEMA, code=code_hashes(st.code), inputs=st.inputs(self))
            self._fp[name] = hash_obj(comp)
            self._fp[name + ':components'] = comp
        return self._fp[name]

    def components(self, name):
        self.fingerprint(name)
        return self._fp[name + ':components']


def code_hashes(patterns):
    out = {}
    for pat in patterns + ['config/env.sh']:
        for p in sorted(REPO.glob(pat)):
            if p.is_file():
                out[str(p.relative_to(REPO))] = sha256_file(p)
    return out


# ------------------------------------------------------------------------------------------ stages
class Job:
    def __init__(self, name, script, args=(), kind='sbatch', array=None, after=()):
        self.name, self.script, self.args, self.kind = name, script, list(args), kind
        self.array, self.after = array, list(after)

    def as_dict(self):
        return dict(name=self.name, kind=self.kind, script=self.script, args=self.args, array=self.array,
                    after=self.after)


class Stage:
    """A stage. Subclasses define code, inputs(ctx), env(ctx), jobs(ctx) and checks(ctx, out)."""
    name = None
    code = []
    needs = []
    title = ''
    explain = ''        # one paragraph, plain language, for the SNAP-facing summary

    def inputs(self, ctx):
        return {}

    def env(self, ctx):
        return {}

    def jobs(self, ctx):
        return []

    def adopted_jobs(self, ctx):
        """Jobs to run when the outputs were adopted (checks only)."""
        return []

    def prepare(self, ctx, d):
        pass

    def checks(self, ctx, out):
        """Return (checks, metrics, tables, summary_md)."""
        return [], {}, {}, ''


def num(x):
    """A measured difference for a check detail: 3 significant digits (0.0001, 7.6, 2.04), not 0.000100000000003."""
    return 'n/a' if x is None else f'{x:.3g}'


def check(name, ok, detail='', warn=False):
    status = 'pass' if ok else ('warn' if warn else 'fail')
    return dict(name=name, status=status, detail=detail)


def lock_inputs(ctx, lock, extra=()):
    return dict(lock=sha256_file(REPO / lock), extra=[sha256_file(REPO / e) for e in extra])


class EnvStage(Stage):
    lock, pip_lock = None, None
    needs = []

    def __init__(self, name, lock, pip_lock=None, title=''):
        self.name, self.lock, self.pip_lock, self.title = name, lock, pip_lock, title
        self.code = [lock, 'scripts/setup/create_env.sh'] + ([pip_lock] if pip_lock else [])
        self.explain = (f'Builds the software environment from the exact package list in {lock}, so every '
                        'job runs with the same versions of Python, R and libraries.')

    def inputs(self, ctx):
        return {}

    def jobs(self, ctx):
        args = ['$OUT/env', f'$REPO/{self.lock}'] + ([f'$REPO/{self.pip_lock}'] if self.pip_lock else [])
        return [Job('create', 'scripts/setup/create_env.sh', args, kind='login')]

    def checks(self, ctx, out):
        env = out / 'env'
        py = env / 'bin/python'
        c = [check('environment exists', py.exists(), str(env))]
        metrics = {}
        if py.exists():
            r = subprocess.run(['conda', 'list', '-p', str(env), '--explicit'], capture_output=True, text=True)
            if r.returncode == 0:
                have = sorted(l for l in r.stdout.splitlines() if l.startswith('http'))
                want = sorted(l for l in (REPO / self.lock).read_text().splitlines() if l.startswith('http'))
                missing, extra = sorted(set(want) - set(have)), sorted(set(have) - set(want))
                c.append(check('packages match the lock file', not missing and not extra,
                               f'{len(want)} packages; missing {missing[:3]}; extra {extra[:3]}'))
                metrics['packages'] = len(have)
            else:
                c.append(check('packages match the lock file', False, 'conda list failed: ' + r.stderr[-300:],
                               warn=True))
            if self.pip_lock:
                pins = [l.strip() for l in (REPO / self.pip_lock).read_text().splitlines()
                        if l.strip() and not l.startswith('#')]
                r = subprocess.run([str(py), '-m', 'pip', 'list', '--format=freeze'], capture_output=True, text=True)
                have = {l.split('==')[0].lower(): l for l in r.stdout.splitlines()}
                bad = [x for x in pins if have.get(x.split('==')[0].lower()) != x]
                c.append(check('pip packages match the pins', not bad, f'{pins}; mismatched {bad}'))
            v = subprocess.run([str(py), '-c', 'import sys; print(sys.version.split()[0])'], capture_output=True,
                               text=True)
            metrics['python'] = v.stdout.strip()
        return c, metrics, {}, ''


class AppStage(Stage):
    name = 'app'
    title = "Author's NG-IDF app (model code)"
    code = ['scripts/setup/fetch_app.sh', 'ngidf/appinfo.py']
    explain = ("Downloads H. Yan's NG-IDF app (DHSVM source, the annual-maximum and fitting scripts) at the exact "
               "commit named in the model version file, checks the commit hash, and reads the method settings "
               "(distribution, confidence interval, bootstrap size, model output columns) straight from his code.")

    def inputs(self, ctx):
        m = ctx.model
        return dict(commit=m['APP_COMMIT'])

    def env(self, ctx):
        m = ctx.model
        return dict(APP_REPO=m['APP_REPO'], APP_REF=m['APP_REF'], APP_COMMIT=m['APP_COMMIT'],
                    UPSTREAM_REPO=m.get('UPSTREAM_REPO', ''))

    def jobs(self, ctx):
        return [Job('fetch', 'scripts/setup/fetch_app.sh', ['$OUT/app'], kind='login')]

    def checks(self, ctx, out):
        app = out / 'app'
        info = appinfo.app_info(app)
        (out / 'appinfo.json').write_text(json.dumps(info, indent=1) + '\n')
        probs = appinfo.compatibility_problems(info)
        g = info['get_idf']
        c = [check('commit matches the model version file', info['commit'] == ctx.model['APP_COMMIT'],
                   f"checked out {info['commit']}, expected {ctx.model['APP_COMMIT']}"),
             check('checkout has no local modifications', not info['dirty']),
             check('compatible with the batch wrapper', not probs, '; '.join(probs) or 'all wrapper assumptions hold')]
        method = [dict(setting='distribution', value=g['distribution']),
                  dict(setting='parameter estimation', value='L-moments (lmom samlmu)' if g['lmoments'] else '?'),
                  dict(setting='first annual maximum dropped', value=g['drops_first_am']),
                  dict(setting='bootstrap samples', value=g['bootstrap_samples']),
                  dict(setting='CI quantiles', value=g['ci_quantiles']),
                  dict(setting='CI level (%)', value=g['ci_level_percent']),
                  dict(setting='probabilities', value=g['probabilities_expr'])]
        cols = [dict(field=k, column=v, expected_header=appinfo.EXPECTED_PIXEL_FIELDS.get(k))
                for k, v in info['extract_am']['pixel_columns'].items()]
        base = ctx.model.get('BASELINE_MODEL')
        if base:
            sys.path.insert(0, str(REPO / 'ngidf/qa'))
            import model_change
            try:
                old_app = Context(base, str(ctx.data_root)).require('app') / 'app'
                mc = model_change.compare(old_app, app)
                (out / 'model_change.json').write_text(json.dumps(mc, indent=1, default=str) + '\n')
                (out / 'model_change.md').write_text(model_change.render_md(mc))
                c.append(check(f'method settings unchanged since {base}', not mc['method_changed'],
                               'changed: ' + '; '.join(mc['method_changed']) + ' (review the model-change report)',
                               warn=True))
            except NotReady as e:
                c.append(check(f'compared with baseline model {base}', False, str(e), warn=True))
        md = (f"App `{ctx.model['APP_REPO']}` ref `{ctx.model['APP_REF']}` = commit `{info['commit']}`.\n\n"
              f"Method read from the code: {g['distribution']}, {g['bootstrap_samples']} bootstrap samples, "
              f"{g['ci_level_percent']}% CI ({g['ci_quantiles']}), first annual maximum dropped: {g['drops_first_am']}.")
        return c, dict(ci_level_percent=g['ci_level_percent']), dict(method=method, pixel_columns=cols), md


class InputsStage(Stage):
    name = 'inputs'
    title = 'Source data checksums'
    needs = ['env_ngidf']
    code = ['slurm/stages/inputs.sbatch', 'ngidf/inputs_audit.py']
    explain = ('Checks that every downloaded source dataset (place list, land cover, LAI, canopy height, elevation, '
               "the author's data files, Daymet pixels) is byte-for-byte what was downloaded, using the SHA-256 "
               'checksums recorded at download, and lists the read-only forcing archive.')
    RAW = ['raw/earthmaps_places', 'raw/nlcd_2016_ak', 'raw/landfire_evh_2016_ak', 'raw/glass_lai_2016_500m',
           'raw/hyan_20261208', 'raw/glo90_dem']

    def inputs(self, ctx):
        sums = {r: sha256_file(ctx.raw(r) / 'SHA256SUMS') for r in self.RAW}
        return dict(sums=sums, daymet_pixels=listing_hash(ctx.raw('raw/daymet_v4_pixels')),
                    land_cache=sha256_file(ctx.raw(ctx.paths['DAYMET_LAND_CACHE'])),
                    raw_forcing=ctx.paths['RAW_FORCING_ROOT'], author_forcing=ctx.paths['AUTHOR_FORCING_ROOT'],
                    env=ctx.fingerprint('env_ngidf'))

    def env(self, ctx):
        return dict(NGIDF_ENV=str(ctx.require('env_ngidf') / 'env'))

    def jobs(self, ctx):
        return [Job('audit', 'slurm/stages/inputs.sbatch', [' '.join(self.RAW)])]

    def checks(self, ctx, out):
        a = json.loads((out / 'inputs.json').read_text())
        c = [check(f"checksums {r['dir']}", r['failed'] == 0, f"{r['ok']} files OK, {r['failed']} failed")
             for r in a['checksums']]
        c.append(check('raw forcing archive readable', all(d['files'] > 0 for d in a['raw_forcing']),
                       f"{len(a['raw_forcing'])} datasets listed"))
        return c, {}, dict(checksums=a['checksums'], raw_forcing=a['raw_forcing'], daymet_pixels=[a['daymet_pixels']]), ''


class PlacesStage(Stage):
    name = 'places'
    title = 'Place table and model cells'
    needs = ['inputs', 'app', 'env_ngidf']
    code = ['scripts/places/build_place_table.py', 'ngidf/daymet_land.py', 'slurm/stages/places.sbatch']
    explain = ("For each of the 565 Alaska places, picks the 1 km defaults cell and the forcing cells with the "
               "app's own nearest-cell rules.")

    def inputs(self, ctx):
        app = ctx.require('app') / 'app'
        return dict(env=ctx.fingerprint('env_ngidf'), inputs=ctx.fingerprint('inputs'),
                    communities=sha256_file(ctx.raw(ctx.paths['PLACES_SNAPSHOT'])),
                    author_table=sha256_file(app / 'static/gridcell_current_lulc.csv'),
                    land_cache=sha256_file(ctx.raw(ctx.paths['DAYMET_LAND_CACHE'])),
                    daymet_pixels=listing_hash(ctx.raw('raw/daymet_v4_pixels')),
                    wrf_grid=ctx.paths['WRF_GRID_FILE'], cesm_grid=ctx.paths['CESM_GRID_FILE'])

    def env(self, ctx):
        return dict(NGIDF_ENV=str(ctx.require('env_ngidf') / 'env'), APP_DIR=str(ctx.require('app') / 'app'),
                    PLACES_SNAPSHOT=str(ctx.raw(ctx.paths['PLACES_SNAPSHOT'])),
                    DAYMET_LAND_CACHE=str(ctx.raw(ctx.paths['DAYMET_LAND_CACHE'])),
                    WRF_GRID_FILE=f"{ctx.paths['RAW_FORCING_ROOT']}/{ctx.paths['WRF_GRID_FILE']}",
                    CESM_GRID_FILE=f"{ctx.paths['RAW_FORCING_ROOT']}/{ctx.paths['CESM_GRID_FILE']}")

    def jobs(self, ctx):
        return [Job('build', 'slurm/stages/places.sbatch')]

    def checks(self, ctx, out):
        import pandas as pd
        p = pd.read_csv(out / 'places_ak.csv')
        n = len(p)
        c = [check('all Alaska places from the SNAP API present', n == 565, f'{n} places'),
             check('place ids unique', p.id.is_unique)]
        st = []
        for col in ('defaults_status', 'wrf_cesm_status', 'daymet_status'):
            for k, v in p[col].value_counts().items():
                st.append(dict(column=col, status=k, places=int(v)))
        nod = p[(p.defaults_status != 'ok') | (p.wrf_cesm_status != 'ok') | (p.daymet_status != 'ok')]
        tables = dict(status_counts=st,
                      places_with_nodata=nod[['id', 'name', 'defaults_status', 'wrf_cesm_status', 'daymet_status']]
                      .to_dict('records'))
        metrics = dict(places=n, forcing_cells=int(p.forcing_cell_index.nunique()),
                       daymet_cells=int(p.daymet_key.nunique()),
                       app_rule_differs_from_nearest=int(p.wrf_geo_nearest_differs.sum()))
        return c, metrics, tables, ''


class DefaultsStage(Stage):
    name = 'defaults'
    title = 'Default land cover, LAI and canopy height'
    needs = ['places', 'env_geo']
    code = ['scripts/defaults/cell_counts.py', 'scripts/defaults/cell_lai.py',
            'scripts/defaults/build_place_defaults.py', 'slurm/stages/defaults.sbatch']
    explain = ("Gives each place the land cover, leaf area index and canopy height the app would fill in: the "
               "author's own table (his version of 8 Dec 2026) where the place is inside it, otherwise a rebuild "
               "from the same source maps with his rules.")

    def inputs(self, ctx):
        places = ctx.require('places') / 'places_ak.csv'
        return dict(env=ctx.fingerprint('env_geo'),
                    cells=csv_columns_hash(places, ['id', 'defaults_lat', 'defaults_lon', 'defaults_status']),
                    author_table=sha256_file(ctx.author_table()),
                    raw={r: sha256_file(ctx.raw(r) / 'SHA256SUMS') for r in
                         ['raw/nlcd_2016_ak', 'raw/landfire_evh_2016_ak', 'raw/glass_lai_2016_500m']})

    def env(self, ctx):
        return dict(GEO_ENV=str(ctx.require('env_geo') / 'env'), AUTHOR_TABLE=str(ctx.author_table()),
                    PLACES_CSV=str(ctx.require('places') / 'places_ak.csv'),
                    NLCD_RASTER=str(ctx.raw(ctx.paths['NLCD_RASTER'])), EVH_RASTER=str(ctx.raw(ctx.paths['EVH_RASTER'])),
                    GLASS_DIR=str(ctx.raw(ctx.paths['GLASS_DIR'])))

    def jobs(self, ctx):
        return [Job('build', 'slurm/stages/defaults.sbatch')]

    def checks(self, ctx, out):
        import pandas as pd
        d = pd.read_csv(out / 'place_defaults.csv')
        c = [check('one row per place', len(d) == 565 and d.id.is_unique, f'{len(d)} rows')]
        cover = d.groupby(['defaults_source', 'land_cover']).size().reset_index(name='places')
        metrics = dict(d.defaults_source.value_counts().to_dict())
        tables = dict(cover_by_source=cover.to_dict('records'))
        # wetland canopies below the DHSVM aerodynamic limit: DHSVM stops there, in the author's app too
        wl = d[(d.land_cover == 'wetland') & (d.height_m < 0.775)]
        names = pd.read_csv(ctx.require('places') / 'places_ak.csv').set_index('id')['name']
        short = ', '.join(f"{names.get(r.id, r.id)} ({r.id}, {r.height_m:g} m)" for r in wl.itertuples())
        c.append(check('wetland canopies tall enough for DHSVM (0.775 m or more)', wl.empty,
                       'all wetland places are 0.775 m or taller' if wl.empty else
                       f'{len(wl)} wetland places are shorter: {short}. DHSVM cannot compute the wind profile for a '
                       "canopy this short and stops, as the author's app does at these points, so these places get no "
                       'curves', warn=True))
        forced_open = d[(d.land_cover == 'open') & ~d.source_land_cover.isin(['open', 'unavailable'])]
        moss = d[d.land_cover == 'moss']
        metrics.update(moss_places=len(moss), run_as_open_for_missing_height=len(forced_open),
                       wetland_below_0775=len(wl))
        if len(moss):
            c.append(check('moss places run with the DHSVM class the app\'s Moss card sends (6, grass)', False,
                           f"{len(moss)} places are moss-dominated: {', '.join(moss.id)}. The author says moss "
                           'runs like any understory-only class, but the app has no moss class yet', warn=True))
        if len(forced_open):
            c.append(check('every vegetated place has a canopy height', False,
                           f"{len(forced_open)} places have no EVH pixels of the lifeform their cover uses, so the "
                           f"app's rule runs them as open: {', '.join(forced_open.id)}", warn=True))
        a = d[d.defaults_source == 'author_table']
        if len(a):
            agree = float((a.rebuilt_land_cover == a.source_land_cover).mean())
            metrics.update(rebuild_cover_agreement=round(agree, 3), rebuild_compared=len(a))
            c.append(check("rebuilt land cover matches the author's table at his places", agree >= 0.95,
                           f'agrees at {agree:.0%} of {len(a)} places', warn=True))
        # LAI rule checked over every vegetated cell of the author's table (his open cells have LAI 0)
        t = pd.read_csv(ctx.author_table())
        veg = (t.dominant_LULC.str.strip().str.lower() != 'open').to_numpy()
        ours = pd.read_csv(out / 'table_lai.csv', float_precision='round_trip')   # exact: halfway values round right
        diff = (ours.lai.round(2) - t.max_LAI).abs()[veg]
        exact, close = float((diff < 0.006).mean()), float((diff < 0.0151).mean())
        metrics.update(table_lai_exact=round(exact, 4), table_lai_within_001=round(close, 4),
                       table_lai_max_diff=round(float(diff.max()), 2))
        c.append(check("LAI rule reproduces the author's table (max_LAI, all vegetated cells)",
                       exact >= 0.999 and close >= 0.9999,
                       f'equal at {exact:.1%} of {int(veg.sum()):,} cells, within 0.01 at {close:.2%}; largest '
                       f'difference {diff.max():.2f}'))
        # Height rule over every cell of his table, with his land cover and our EVH pixel counts. Our pixel
        # footprint of a 1 km cell differs slightly from his, so heights agree to a few cm, not exactly; a
        # wetland cell with a few tree pixels near the cell edge can come out short in one and tall in the other
        h = pd.read_csv(out / 'table_heights.csv')
        hv = h[h.land_cover != 'open']
        dh = (hv.rule_height_m - hv.table_height_m).abs()
        by_class = dh.groupby(hv.land_cover).median().round(3)
        w = h[h.land_cover == 'wetland']
        agree = float(((w.rule_height_m < 2) == (w.table_height_m < 2)).mean()) if len(w) else 1.0
        metrics.update(table_height_median_abs_diff_m=round(float(dh.median()), 3),
                       table_height_within_01m=round(float((dh < 0.1).mean()), 4), table_wetland_tall_agree=round(agree, 4))
        c.append(check("height rule reproduces the author's table (mean_height_m, all vegetated cells)",
                       dh.median() <= 0.05 and by_class.max() <= 0.2 and agree >= 0.99,
                       f'median |difference| {dh.median():.2f} m over {len(hv):,} cells, within 0.1 m at '
                       f'{(dh < 0.1).mean():.0%}; median by class '
                       + ', '.join(f'{k} {v:.2f}' for k, v in by_class.items())
                       + f' m; wetland cells short (< 2 m) or tall in both at {agree:.1%}. Limits: median 0.05 m, '
                       'each class 0.2 m, wetland 99%. Differences come from which 30 m pixels count as inside a '
                       '1 km cell'))
        tables['height_by_class'] = [dict(land_cover=k, cells=int((hv.land_cover == k).sum()), median_abs_diff_m=v)
                                     for k, v in by_class.items()]
        return c, metrics, tables, ''


class ExtractStage(Stage):
    """Raw WRF/CESM values of the forcing cells, one block per year (ngidf/forcing_extract.py). The slow part:
    it reads the ~30 TB archive. Kept apart from the unit conversion (forcing_<dataset>), so a conversion change
    does not read the archive again.

    Seeding: if paths.env FORCING_BLOCKS_SEED names a directory that already holds every block of this dataset
    for the current forcing cells (checked: years, cell index, rows, columns, variables), prepare links it
    instead of reading the archive, and the stage is marked adopted."""
    needs = ['places', 'env_ngidf']

    def __init__(self, ds):
        self.ds, self.name = ds, f'extract_{ds}'
        self.title = f'Raw forcing extraction: {ds}'
        self.code = ['ngidf/forcing_extract.py', 'slurm/stages/forcing_block.sbatch']
        self.explain = (f'Reads the {ds} hourly 4 km archive (read-only, about 3 TB per dataset) once and keeps the raw '
                        'values of the forcing cells of the places, one file per year. No unit conversion here.')

    def inputs(self, ctx):
        places = ctx.require('places') / 'places_ak.csv'
        return dict(dataset=self.ds, env=ctx.fingerprint('env_ngidf'),
                    cells=csv_columns_hash(places, ['forcing_cell_index', 'wrf_y', 'wrf_x', 'wrf_key'],
                                           dropna='forcing_cell_index'),
                    raw=ctx.paths['RAW_FORCING_ROOT'])

    def env(self, ctx):
        return dict(NGIDF_ENV=str(ctx.require('env_ngidf') / 'env'), DATASET=self.ds,
                    PLACES_CSV=str(ctx.require('places') / 'places_ak.csv'))

    def _extract(self, ctx, *args):
        env = dict(os.environ, RAW_FORCING_ROOT=ctx.paths['RAW_FORCING_ROOT'])
        r = subprocess.run([sys.executable, '-I', str(REPO / 'ngidf/forcing_extract.py'), *args],
                           capture_output=True, text=True, env=env, check=True)
        return r.stdout.strip()

    def prepare(self, ctx, d):
        nb = d / 'nblocks'
        if not nb.exists():
            nb.write_text(self._extract(ctx, 'nblocks', '--dataset', self.ds) + '\n')
        seed = ctx.paths.get('FORCING_BLOCKS_SEED')
        link = d / 'out' / self.ds
        if seed and not (d / 'adopted.json').exists() and not link.exists() and not link.is_symlink():
            src = ctx.raw(seed)
            res = json.loads(self._extract(ctx, 'check', '--dataset', self.ds, '--block-dir', str(src),
                                           '--places', str(ctx.require('places') / 'places_ak.csv')))
            if not res['problems']:
                link.symlink_to((src / self.ds).resolve())
                (d / 'adopted.json').write_text(json.dumps(dict(
                    source=str((src / self.ds).resolve()), adopted=now(), curation_commit=ctx.commit,
                    note=f"blocks already extracted for these {res['cells']} cells (FORCING_BLOCKS_SEED); "
                         f"{res['years']} years checked"), indent=1) + '\n')

    def jobs(self, ctx):
        n = int((ctx.stage_dir(self.name) / 'nblocks').read_text())
        return [Job('blocks', 'slurm/stages/forcing_block.sbatch', array=f'0-{n - 1}%2')]

    def adopted_jobs(self, ctx):
        return []       # the checks verify the linked blocks

    def checks(self, ctx, out):
        res = json.loads(self._extract(ctx, 'check', '--dataset', self.ds, '--block-dir', str(out),
                                       '--places', str(ctx.require('places') / 'places_ak.csv')))
        c = [check('one block per archive year', res['years'] == res['archive_years'],
                   f"{res['years']} blocks, {res['archive_years']} years in the archive"),
             check('blocks hold the forcing cells of the place table, all variables', not res['problems'],
                   '; '.join(res['problems'][:5]) or f"{res['cells']} cells, {res['hours']:,} hours")]
        return c, dict(cells=res['cells'], hours=res['hours'], years=res['years']), {}, ''


class ForcingStage(Stage):
    title_tmpl = 'Forcing: {ds}'

    def __init__(self, ds):
        self.ds, self.name = ds, f'forcing_{ds}'
        self.needs = ['places', 'env_ngidf', f'extract_{ds}']
        self.title = f'Meteorological forcing: {ds}'
        self.code = ['ngidf/forcing.py', 'ngidf/forcing_extract.py', 'slurm/stages/forcing_assemble.sbatch']
        self.explain = (f'Converts the raw {ds} values of every forcing cell to the hourly station files DHSVM reads, '
                        "with the author's unit conversions, then compares them line by line with the author's own "
                        'files for the cells both have.')

    def inputs(self, ctx):
        places = ctx.require('places') / 'places_ak.csv'
        return dict(dataset=self.ds, env=ctx.fingerprint('env_ngidf'), blocks=ctx.fingerprint(f'extract_{self.ds}'),
                    cells=csv_columns_hash(places, ['forcing_cell_index', 'wrf_y', 'wrf_x', 'wrf_key'],
                                           dropna='forcing_cell_index'),
                    ref=ctx.paths['AUTHOR_FORCING_ROOT'])

    def env(self, ctx):
        return dict(NGIDF_ENV=str(ctx.require('env_ngidf') / 'env'), DATASET=self.ds,
                    PLACES_CSV=str(ctx.require('places') / 'places_ak.csv'),
                    BLOCKS_DIR=str(ctx.require(f'extract_{self.ds}')))

    def jobs(self, ctx):
        return [Job('assemble', 'slurm/stages/forcing_assemble.sbatch', ['assemble'])]

    def adopted_jobs(self, ctx):
        return [Job('validate', 'slurm/stages/forcing_assemble.sbatch', ['validate'])]

    def checks(self, ctx, out):
        v = json.loads((out / 'validation.json').read_text())
        s = v['summary']
        files = list((out / self.ds).glob('data_*'))
        c = [check('one station file per forcing cell', len(files) == v['expected_cells'],
                   f"{len(files)} files, {v['expected_cells']} cells"),
             check("cells compared with the author's files", s['cells'] > 0, f"{s['cells']} shared cells", warn=True)]
        tol = dict(T=1.01e-4, W=1.01e-4, SW=1.01e-4, LW=1.01e-4, P=1.01e-6)
        for var, t in tol.items():
            m = s[f'{var}_max']
            known = s.get('P_known_bucket_reset', 0) if var == 'P' else 0
            c.append(check(f'{var} matches the author to the printed precision', m is not None and m <= t,
                           f'max |difference| {num(m)}' + (
                               f'. {known} hours differ only because of how rain is computed on the hours when '
                               "WRF empties its 100 mm rain bucket: the author's files here were made before he fixed "
                               'this (30 Nov 2026) and set such an hour to 0 when one rain component has 50 mm or '
                               'more in it, while this pipeline uses the bucket counters (I_RAINC, I_RAINNC) and keeps '
                               'the true amount, as his fixed scripts do' if known else ''),
                           warn=bool(known)))
        if s.get('RH_legacy_max') is not None:
            # his local files predate his humidity fix of 8 Dec 2026: compare with his earlier formula exactly,
            # and report the size of the fix
            c.append(check("RH matches the author's files with his earlier humidity formula",
                           s['RH_legacy_max'] <= 1.01e-4,
                           f"max |difference| {num(s['RH_legacy_max'])}. The author's files here were made before his "
                           'fix of 8 Dec 2026 (Q2 is a mixing ratio: e = Q2 p / (0.622 + Q2), was 0.622 + 0.378 Q2), so '
                           'RH is recomputed from the same raw values with his earlier formula for this comparison'))
            c.append(check('RH change from the humidity fix', True,
                           f"this pipeline's RH (fixed formula) minus the author's earlier files: mean "
                           f"{s['RH_fix_mean']:+.3f}, range {s['RH_fix_min']:+.3f} to {s['RH_fix_max']:+.3f} RH points"))
        else:
            m = s['RH_max']
            c.append(check('RH matches the author to the printed precision', m is not None and m <= 1.01e-4,
                           f'max |difference| {num(m)}'))
        return c, dict(shared_cells=s['cells']), dict(validation=v['cells']), ''


class DaymetForcingStage(ForcingStage):
    def __init__(self):
        super().__init__('Daymet')
        self.needs = ['places', 'env_msim', 'env_geo', 'inputs']
        self.code = ['ngidf/daymet_forcing.py', 'scripts/daymet/cell_elevation.py', 'slurm/stages/daymet_elevation.sbatch',
                     'slurm/stages/daymet_wind.sbatch', 'slurm/stages/daymet_run.sbatch']
        self.explain = ("Rebuilds the author's 3-hourly Daymet weather series (Daymet daily data, MetSim with the 1 km "
                        "cell-mean elevation, daily WRF wind) for each place's 1 km cell, then compares them with the "
                        "author's files where both exist.")

    def inputs(self, ctx):
        places = ctx.require('places') / 'places_ak.csv'
        return dict(env=ctx.fingerprint('env_msim'), env_geo=ctx.fingerprint('env_geo'),
                    cells=csv_columns_hash(places, ['daymet_key', 'daymet_status']),
                    pixels=listing_hash(ctx.raw('raw/daymet_v4_pixels')), raw=ctx.paths['RAW_FORCING_ROOT'],
                    ref=ctx.paths['AUTHOR_FORCING_ROOT'],
                    author_elevation=sha256_file(ctx.raw(ctx.paths['AUTHOR_ELEVATION'])),
                    dem=sha256_file(ctx.raw(ctx.paths['DEM_DIR']) / 'SHA256SUMS'))

    def env(self, ctx):
        return dict(MSIM_ENV=str(ctx.require('env_msim') / 'env'), GEO_ENV=str(ctx.require('env_geo') / 'env'),
                    DATASET='Daymet', PLACES_CSV=str(ctx.require('places') / 'places_ak.csv'),
                    PIXEL_DIR=str(ctx.raw('raw/daymet_v4_pixels')),
                    AUTHOR_ELEVATION=str(ctx.raw(ctx.paths['AUTHOR_ELEVATION'])),
                    DEM_DIR=str(ctx.raw(ctx.paths['DEM_DIR'])))

    def prepare(self, ctx, d):
        pass

    def jobs(self, ctx):
        return [Job('elevation', 'slurm/stages/daymet_elevation.sbatch'),
                Job('wind', 'slurm/stages/daymet_wind.sbatch', array='0-32%2'),
                Job('metsim', 'slurm/stages/daymet_run.sbatch', ['8'], array='0-7', after=['elevation', 'wind']),
                Job('validate', 'slurm/stages/daymet_run.sbatch', ['validate'], after=['metsim'])]

    def adopted_jobs(self, ctx):
        return [Job('validate', 'slurm/stages/daymet_run.sbatch', ['validate'])]

    def checks(self, ctx, out):
        import pandas as pd
        v = json.loads((out / 'validation.json').read_text())
        s = v['summary']
        files = list((out / 'Daymet').glob('data_*'))
        c = [check('one station file per Daymet cell', len(files) == v['expected_cells'],
                   f"{len(files)} files, {v['expected_cells']} cells")]
        metrics = dict(shared_cells=s['cells'])
        el = out / 'elevation.csv'
        if el.exists():
            e = pd.read_csv(el)
            a = e[e.source == 'author_file']
            dg = (a.glo90_m - a.author_m).abs()
            n_src = e.source.value_counts().to_dict()
            metrics.update(elevation_sources=n_src)
            c.append(check('cell-mean elevation for every Daymet cell', 'daymet_pixel' not in n_src,
                           f"{n_src.get('author_file', 0)} cells from the author's elevation file, "
                           f"{n_src.get('glo90', 0)} from Copernicus GLO-90 (the 90 m DEM he used; mean of the pixels "
                           f"within 0.5 km of the cell centre), {n_src.get('daymet_pixel', 0)} from the Daymet pixel "
                           + (f"elevation. GLO-90 minus the author's value at his {len(a)} cells: median "
                              f"|difference| {dg.median():.2f} m, largest {dg.max():.1f} m" if len(a) else 'elevation'),
                           warn=True))
        c += [check("P matches the author's files exactly", s['P_max'] is not None and s['P_max'] <= 1.01e-6,
                    f"max |difference| {num(s['P_max'])} m"),
              check("T matches the author's files (within 0.03 C)", s['T_max'] <= 0.03,
                    f"max |difference| {num(s['T_max'])} C, in {s['T_cells_differ']} of {s['cells']} cells. "
                    "Cause not identified. (The author's script swaps "
                    "maximum and minimum temperature on days when the maximum is lower; this pipeline does not, but "
                    "no day in the Daymet series used here has a maximum below the minimum, so that is not it)",
                    warn=True),
              check("wind matches the author's files", s['W_max'] <= 1.01e-4,
                    f"max |difference| {num(s['W_max'])} m/s in {s['W_cells_differ']} of {s['cells']} cells. The daily "
                    "wind comes from the WRF cell nearest by great-circle distance, as in the author's script", warn=True),
              ]
        # MetSim derives LW and RH from T, so cells whose T differs differ in LW and RH as well.
        tol = 1.01e-4
        t_cells = {r['cell'] for r in v['cells'] if r['T_max'] > tol}
        other = [r for r in v['cells'] if r['cell'] not in t_cells]
        o_max = {k: max([r[f'{k}_max'] for r in other], default=0.0) for k in ('SW', 'LW', 'RH')}
        c.append(check("SW/LW/RH match the author's files where T matches",
                       s['SW_max'] <= tol and max(o_max.values()) <= tol,
                       f"{len(other)} of {s['cells']} cells: max |difference| SW {num(o_max['SW'])}, "
                       f"LW {num(o_max['LW'])}, RH {num(o_max['RH'])}. In the {len(t_cells)} cells where T differs "
                       f"(check above), LW differs by up to {num(s['LW_max'])} and RH by up to {num(s['RH_max'])}, "
                       f"because MetSim computes both from T; SW there differs by up to {num(s['SW_max'])}. "
                       "MetSim gets the author's own cell-mean elevation at these cells", warn=True))
        return c, metrics, dict(validation=v['cells']), ''


class DhsvmStage(Stage):
    name = 'dhsvm'
    title = 'DHSVM build'
    needs = ['app', 'env_ngidf']
    code = ['scripts/setup/build_dhsvm.sh', 'slurm/stages/dhsvm.sbatch']
    explain = ("Compiles DHSVM from the author's source at the pinned commit with his makefile. The shipped binary "
               "is a Cray build that does not run on Chinook.")

    def inputs(self, ctx):
        return dict(app=ctx.model['APP_COMMIT'], env=ctx.fingerprint('env_ngidf'))

    def env(self, ctx):
        return dict(NGIDF_ENV=str(ctx.require('env_ngidf') / 'env'), APP_DIR=str(ctx.require('app') / 'app'))

    def jobs(self, ctx):
        return [Job('build', 'slurm/stages/dhsvm.sbatch')]

    def checks(self, ctx, out):
        b = json.loads((out / 'build.json').read_text())
        c = [check('DHSVM binary built', (out / 'DHSVM3.2').exists(), b.get('sha256', '')),
             check('no compiler errors', b['errors'] == 0, f"{b['warnings']} warnings, {b['errors']} errors")]
        return c, dict(sha256=b.get('sha256'), compiler=b.get('compiler')), dict(build=[b]), ''


class ReferenceStage(Stage):
    name = 'reference'
    title = "Reference runs on the author's own inputs"
    needs = ['app', 'dhsvm', 'places', 'env_ngidf']
    code = ['scripts/tests/reference_runs.py', 'ngidf/run_point.py', 'slurm/stages/reference.sbatch']
    explain = ("Runs five Interior places (one per land cover) on the author's own forcing files and his own "
               "defaults table, so that only the batch wrapper and the DHSVM build differ from his app. Where "
               "output of his app for the same points is supplied, the fitted curves are compared with it value "
               "by value. Production runs start only if this passes.")

    def ref_dir(self, ctx):
        return ctx.raw(f"raw/hy_reference/{ctx.model['APP_COMMIT'][:7]}")

    def inputs(self, ctx):
        return dict(app=ctx.model['APP_COMMIT'], dhsvm=ctx.fingerprint('dhsvm'), env=ctx.fingerprint('env_ngidf'),
                    places=sha256_file(ctx.require('places') / 'places_ak.csv'), points=REFERENCE_PLACES,
                    datasets=REFERENCE_DATASETS, author_forcing=ctx.paths['AUTHOR_FORCING_ROOT'],
                    hy_reference=listing_hash(self.ref_dir(ctx), '**/*'))

    def env(self, ctx):
        return dict(NGIDF_ENV=str(ctx.require('env_ngidf') / 'env'), APP_DIR=str(ctx.require('app') / 'app'),
                    DHSVM_BIN=str(ctx.require('dhsvm') / 'DHSVM3.2'),
                    PLACES_CSV=str(ctx.require('places') / 'places_ak.csv'),
                    HY_REFERENCE=str(self.ref_dir(ctx)), REFERENCE_PLACES=' '.join(REFERENCE_PLACES),
                    REFERENCE_DATASETS=' '.join(REFERENCE_DATASETS))

    def jobs(self, ctx):
        return [Job('run', 'slurm/stages/reference.sbatch')]

    def checks(self, ctx, out):
        r = json.loads((out / 'reference.json').read_text())
        ok = [x for x in r['runs'] if x['status'] == 'ok']
        c = [check('all reference runs completed', len(ok) == len(r['runs']), f"{len(ok)} of {len(r['runs'])}")]
        hdr = r.get('pixel_header_check') or []
        c.append(check('model output columns are the ones extract_AM.py expects', hdr and all(h['ok'] for h in hdr),
                       '; '.join(f"col {h['index']} {h['found']!r}" for h in hdr)))
        cmp_ = [x for x in r['runs'] if x.get('compare')]
        if cmp_:    # only when output of the author's app for these points is supplied
            worst = max(x['compare']['magnitude_max_abs_mm'] for x in cmp_)
            c.append(check("fitted values equal the author's app output (to 0.01 mm)", worst <= 0.0101,
                           f'{len(cmp_)} runs compared; largest difference {num(worst)} mm'))
        return c, dict(runs_compared_with_author_app=len(cmp_)), dict(runs=r['runs'], pixel_header=hdr), ''


class RunsStage(Stage):
    name = 'runs'
    title = 'Production model runs'
    needs = ['reference', 'places', 'defaults', 'dhsvm', 'app', 'env_ngidf'] + [f'forcing_{d}' for d in FORCING_DATASETS]
    code = ['ngidf/run_point.py', 'ngidf/run_batch.py', 'slurm/stages/runs.sbatch']
    explain = ('Runs the app for every place and every forcing dataset (about 6,700 runs): DHSVM, annual maxima, '
               'Gumbel fit and bootstrap confidence interval, exactly as the app does for one clicked point.')
    NTASKS = 8

    def manifest_rows(self, ctx):
        import pandas as pd
        places = pd.read_csv(ctx.require('places') / 'places_ak.csv', dtype={'wrf_key': str, 'daymet_key': str})
        defaults = pd.read_csv(ctx.require('defaults') / 'place_defaults.csv')
        df = places.merge(defaults[['id', 'cover_code', 'lai', 'height_m', 'defaults_source']], on='id', how='left')
        rows = []
        for p in df[df.cover_code >= 0].itertuples(index=False):
            for ds in FORCING_DATASETS:
                daymet = ds == 'Daymet'
                if (p.daymet_status if daymet else p.wrf_cesm_status) != 'ok':
                    continue
                key = p.daymet_key if daymet else p.wrf_key
                f = ctx.require(f'forcing_{ds}') / ds / f'data_{key}'
                rows.append(dict(place_id=p.id, dataset=ds, cell_key=key, forcing_file=str(f), lat=p.latitude,
                                 lon=p.longitude, cover=int(p.cover_code), lai=float(p.lai), height=float(p.height_m),
                                 defaults_source=p.defaults_source))
        return pd.DataFrame(rows)

    def inputs(self, ctx):
        m = self.manifest_rows(ctx)
        # forcing files are named by the forcing stage's fingerprint (its directory), so the manifest
        # text covers the forcing content. The reference stage is a gate (in `needs`), not an input:
        # adding the author's reference outputs re-runs the reference stage, not the production runs.
        return dict(manifest=sha256_bytes(m.to_csv(index=False).encode()), app=ctx.model['APP_COMMIT'],
                    dhsvm=ctx.fingerprint('dhsvm'), env=ctx.fingerprint('env_ngidf'))

    def env(self, ctx):
        return dict(NGIDF_ENV=str(ctx.require('env_ngidf') / 'env'), APP_DIR=str(ctx.require('app') / 'app'),
                    DHSVM_BIN=str(ctx.require('dhsvm') / 'DHSVM3.2'))

    def prepare(self, ctx, d):
        m = d / 'manifest.csv'
        if not m.exists():
            self.manifest_rows(ctx).to_csv(m, index=False)

    def jobs(self, ctx):
        return [Job('run', 'slurm/stages/runs.sbatch', [str(self.NTASKS)], array=f'0-{self.NTASKS - 1}')]

    def checks(self, ctx, out):
        import pandas as pd
        m = pd.read_csv(ctx.stage_dir(self.name) / 'manifest.csv')
        m['status'], errs = run_statuses(m, out)
        counts = m.groupby(['dataset', 'status']).size().unstack(fill_value=0).reset_index()
        n_ok, n = int((m.status == 'ok').sum()), len(m)
        unexplained = {k: v for k, v in errs.items() if 'Trunk space' not in k}
        c = [check('every run has a result', int((m.status == 'missing').sum()) == 0,
                   f"{int((m.status == 'missing').sum())} missing"),
             check('runs completed', n_ok == n, runs_detail(n_ok, n, errs, unexplained), warn=not unexplained),
             check('every failure has a known cause', not unexplained,
                   '; '.join(f'{len(v)}x {k}' for k, v in errs.items()) or 'no failures')]
        fails = [dict(message=k, runs=len(v), examples=', '.join(v[:5])) for k, v in errs.items()]
        return c, dict(runs=n, ok=n_ok), dict(status=counts.to_dict('records'), failures=fails), ''


def run_batch_dir(r):
    """A manifest row's output directory (as run_dir in ngidf/run_batch.py)."""
    d = getattr(r, 'run_dir', None)
    return d if isinstance(d, str) and d else f'{r.place_id}/{r.dataset}'


def run_statuses(m, out):
    """Status of each manifest row's run ('ok', 'failed' or 'missing'), and the failures grouped by the
    DHSVM error line: {message: [run dir, ...]}, run dir = <place>/<dataset> or <place>/<land cover>/<dataset>."""
    st, errs = [], {}
    for r in m.itertuples(index=False):
        rd = run_batch_dir(r)
        rj = out / rd / 'run.json'
        j = json.loads(rj.read_text()) if rj.exists() else {}
        s = j.get('status', 'missing')
        st.append(s)
        if s == 'failed':
            log = rj.parent / 'dhsvm.log'
            msg = next((l.strip() for l in log.read_text().splitlines() if 'error' in l.lower()), j.get('error', '?')) \
                if log.exists() else j.get('error', '?')
            errs.setdefault(msg[:200], []).append(rd)
    return st, errs


class RunsLandcoverStage(RunsStage):
    name = 'runs_landcover'
    title = 'Land-cover scenario runs'
    code = ['ngidf/landcover.py', 'ngidf/run_point.py', 'ngidf/run_batch.py', 'slurm/stages/runs.sbatch']
    explain = ("Runs the app at each place once more for each of the other land covers of the app's Point Mode, "
               'so the curves show how NG changes when the cover changes (fire, clearing, development). The LAI '
               'and canopy height of a changed cover are a provisional stand-in until the author gives his rule. '
               'Which places get these runs is set in ngidf/landcover.py.')
    RUNS_PER_TASK = 800     # about 30 minutes per array task with 16 runs in parallel

    def scope(self, defaults):
        return REFERENCE_PLACES if landcover.SCOPE == 'reference' else list(defaults.id)

    def table(self, ctx):
        """landcover.scenario_table: one row per place with a land cover and per class."""
        import pandas as pd
        defaults = pd.read_csv(ctx.require('defaults') / 'place_defaults.csv')
        return landcover.scenario_table(defaults, ctx.author_table(),
                                        self.scope(defaults))

    def manifest_rows(self, ctx):
        base = super().manifest_rows(ctx)       # one row per place and dataset, with the place's default inputs
        t = self.table(ctx)
        t = t[t.run][['id', 'land_cover_index', 'land_cover', 'cover_code', 'lai', 'height_m', 'source']]
        m = (base.drop(columns=['cover', 'lai', 'height', 'defaults_source'])
             .merge(t.rename(columns={'id': 'place_id', 'cover_code': 'cover', 'height_m': 'height'}), on='place_id'))
        m = m.sort_values(['place_id', 'land_cover_index', 'dataset'], kind='stable').drop(columns='land_cover_index')
        m['run_dir'] = m.place_id + '/' + m.land_cover + '/' + m.dataset
        return m.reset_index(drop=True)

    def inputs(self, ctx):
        # the table also holds the inputs of the covers that are not run; it ships with the coverage
        return dict(super().inputs(ctx), table=sha256_bytes(self.table(ctx).to_csv(index=False).encode()),
                    scope=landcover.SCOPE)

    def prepare(self, ctx, d):
        super().prepare(ctx, d)
        t = d / 'out' / 'landcover_table.csv'
        if not t.exists():
            self.table(ctx).to_csv(t, index=False)

    def jobs(self, ctx):
        import pandas as pd
        m = ctx.stage_dir(self.name) / 'manifest.csv'
        n = len(pd.read_csv(m)) if m.exists() else len(self.manifest_rows(ctx))
        if not n:
            return []
        k = -(-n // self.RUNS_PER_TASK)
        return [Job('run', 'slurm/stages/runs.sbatch', [str(k)], array=f'0-{k - 1}')]

    def checks(self, ctx, out):
        import pandas as pd
        m = pd.read_csv(ctx.stage_dir(self.name) / 'manifest.csv')
        t = pd.read_csv(out / 'landcover_table.csv')
        c = [check('scenario table written', len(t) > 0, f'{len(t)} rows (place x land cover)')]
        if not len(m):
            c.append(check('scenario runs', True, f"none: no place in scope ('{landcover.SCOPE}')"))
            return c, dict(runs=0, ok=0, places=0, scope=landcover.SCOPE), {}, ''
        m['status'], errs = run_statuses(m, out)
        n_ok, n, missing = int((m.status == 'ok').sum()), len(m), int((m.status == 'missing').sum())
        unexplained = {k: v for k, v in errs.items() if 'Trunk space' not in k}
        failed = '; '.join(f'{len(v)}x {k}' for k, v in errs.items())
        places = m.place_id.nunique()
        c += [check('every run has a result', missing == 0, f'{missing} missing'),
              check('runs completed', n_ok == n, f'{n_ok} of {n} ok' + (f'; {failed}' if failed else ''),
                    warn=not unexplained),
              check('every failure has a known cause', not unexplained, failed or 'no failures'),
              check('LAI and canopy height of the changed covers', False,
                    f"provisional {landcover.RULE}, until the author gives his rule; {places} places in scope "
                    f"('{landcover.SCOPE}')", warn=True)]
        order = lambda df: df.sort_values('land_cover', key=lambda s: s.map(landcover.INDEX))  # noqa: E731
        counts = order(m.groupby(['land_cover', 'status']).size().unstack(fill_value=0).reset_index())
        inputs = order(t[t.source == 'stand-in'].drop_duplicates('land_cover')
                       [['land_cover', 'cover_code', 'lai', 'height_m']]).to_dict('records')
        fails = [dict(message=k, runs=len(v), examples=', '.join(v[:5])) for k, v in errs.items()]
        return c, dict(runs=n, ok=n_ok, places=places, scope=landcover.SCOPE), \
            dict(status=counts.to_dict('records'), stand_in_inputs=inputs, failures=fails), ''


def runs_detail(n_ok, n, errs, unexplained):
    if n_ok == n:
        return f'all {n} ok'
    known = sorted({x.split('/')[0] for k, v in errs.items() if k not in unexplained for x in v})
    datasets = {x.split('/')[1] for k, v in errs.items() if k not in unexplained for x in v}
    text = f'{n_ok} of {n} ok'
    if known:
        text += (f'. {n - n_ok - sum(map(len, unexplained.values()))} stopped in DHSVM at the {len(known)} wetland '
                 f'places whose canopy is too short for it ({", ".join(known)}; see the defaults stage), '
                 f'in all {len(datasets)} datasets. Those places have no curves')
    if unexplained:
        text += f'. {sum(map(len, unexplained.values()))} failed for other reasons (next check)'
    return text


COVERAGE_FILES = ('ngidf_places.nc', 'ngidf_places_am.nc', 'ngidf_places_fit.nc')
FIT_TOL_MM = 0.01            # stored depths are rounded to 0.01 mm
CI_BIAS_MAX_PCT = 1.0        # k table vs stored CI: median signed error, % of the CI half-width
CI_NOISE_MAX_PCT = 6.0       # median absolute error; the app's 500-draw bootstrap alone gives about 3-5%


def fit_checks(f):
    """ngidf_places_fit must give back ngidf_places: magnitudes and the ensemble range to the rounding,
    the CI within the noise of the app's bootstrap (the k table is that CI without the noise)."""
    if not f:
        return [check('fit coverage reproduces the curves', False, 'no fit_check in build_summary.json')]
    miss = f['stored_without_fit'] + f['fit_without_stored']
    dm, de = f['magnitude_max_abs_diff_mm'], f['ensemble_range_max_abs_diff_mm']
    ok = miss == 0 and dm is not None and dm <= FIT_TOL_MM and (de is None or de <= FIT_TOL_MM)
    out = [check('fit coverage reproduces the curves', ok,
                 f"{f['curves_fitted']} fits for {f['curves_stored']} stored curves ({miss} without a counterpart); "
                 f"max |depth from xi, alpha - stored magnitude| {dm} mm, ensemble member range {de} mm "
                 f"(limit {FIT_TOL_MM} mm)")]
    lo, hi = f['ci_lower'], f['ci_upper']
    ok = all(b['values'] and abs(b['median_error_pct_of_half_width']) <= CI_BIAS_MAX_PCT
             and b['median_abs_error_pct'] <= CI_NOISE_MAX_PCT for b in (lo, hi))
    out.append(check('fit coverage CI matches the stored CI within bootstrap noise', ok,
                     '; '.join(f"{n}: median error {b['median_error_pct_of_half_width']}%, median |error| "
                               f"{b['median_abs_error_pct']}%, 99th pct {b['p99_abs_error_pct']}% of the CI half-width"
                               for n, b in (('lower', lo), ('upper', hi)))
                     + f" (limits: bias {CI_BIAS_MAX_PCT}%, median |error| {CI_NOISE_MAX_PCT}%; n_fit {f['n_fit_values']})",
                     warn=True))
    return out


class CoverageStage(Stage):
    name = 'coverage'
    title = 'Coverage files (netCDF for Rasdaman)'
    needs = ['runs', 'runs_landcover', 'places', 'defaults', 'app', 'env_ngidf']
    code = ['ngidf/build_coverage.py', 'ngidf/appinfo.py', 'ngidf/landcover.py', 'slurm/stages/coverage.sbatch',
            'recipes/*.json']

    explain = ('Collects all runs into the three place-indexed netCDF files the data API will serve: the curves, the '
               'annual maxima behind them, and the Gumbel fit behind each curve (with the formulas to rebuild the '
               'curves from it), each with a land-cover axis: the place\'s default land cover and the other Point Mode '
               'covers. The method, versions and nodata places are written into the file metadata.')

    def inputs(self, ctx):
        meta_keys = ['MODEL_LABEL', 'MODEL_DESCRIPTION', 'UPSTREAM_REPO', 'UPSTREAM_BRANCH', 'APP_REPO', 'APP_REF',
                     'APP_COMMIT']  # the model-file values written into the coverage metadata
        audit = ctx.paths.get('RASDAMAN_AUDIT', '')
        return dict(runs=ctx.fingerprint('runs'), runs_landcover=ctx.fingerprint('runs_landcover'),
                    model={k: ctx.model.get(k) for k in meta_keys},
                    places=sha256_file(ctx.require('places') / 'places_ak.csv'),
                    defaults=sha256_file(ctx.require('defaults') / 'place_defaults.csv'),
                    # the metadata check's version: a new commit of the audit re-runs the stage
                    rasdaman_audit=audit_commit(audit) if audit else None)

    def env(self, ctx):
        return dict(NGIDF_ENV=str(ctx.require('env_ngidf') / 'env'), APP_DIR=str(ctx.require('app') / 'app'),
                    RUNS_ROOT=str(ctx.require('runs')), PLACES_CSV=str(ctx.require('places') / 'places_ak.csv'),
                    LC_RUNS_ROOT=str(ctx.require('runs_landcover')),
                    LC_TABLE=str(ctx.require('runs_landcover') / 'landcover_table.csv'),
                    DEFAULTS_CSV=str(ctx.require('defaults') / 'place_defaults.csv'),
                    MODEL_FILE=str(ctx.model_file), RASDAMAN_AUDIT=ctx.paths.get('RASDAMAN_AUDIT', ''))

    def jobs(self, ctx):
        return [Job('build', 'slurm/stages/coverage.sbatch')]

    def checks(self, ctx, out):
        s = json.loads((out / 'build_summary.json').read_text())
        c = [check('coverage files written', all((out / f).exists() for f in COVERAGE_FILES))]
        c += fit_checks(s.get('fit_check'))
        mc = out / 'metadata_check.txt'
        if mc.exists():
            # coverage.sbatch writes "== <file>", the script's output, and "exit <code>" for each file; the
            # script exits non-zero when the metadata contains the word "into" (it breaks encoded requests)
            files = re.findall(r'^== (\S+)\n(.*?)^exit (\d+)$', mc.read_text(), flags=re.M | re.S)
            ok = bool(files) and all(code == '0' for _, _, code in files)
            detail = '; '.join(f"{name}: {' '.join(text.split())[:200] or 'no output'}" for name, text, _ in files)
            c.append(check('rasdaman metadata check', ok, detail or mc.read_text().strip()[-300:]))
        else:
            c.append(check('rasdaman metadata check', False, 'RASDAMAN_AUDIT not set: not run', warn=True))
        counts = [dict(dataset=k, places=v) for k, v in s['counts'].items()]
        lc = [dict(land_cover=k, places=v) for k, v in s.get('landcover_counts', {}).items()]
        return c, dict(ci_level_percent=s.get('ci_level_percent')), \
            dict(places_per_dataset=counts, places_per_land_cover=lc), ''


def report_checks(ctx, name):
    rep = ctx.stage_dir(name) / 'report.json'
    if not rep.exists():
        return None
    r = json.loads(rep.read_text())
    return [r['status'], [[c['name'], c['status'], c['detail']] for c in r['checks']]]


class QaStage(Stage):
    name = 'qa'
    title = 'Quality checks and report'
    needs = ['coverage', 'runs', 'runs_landcover', 'env_report']
    code = ['ngidf/qa/*.py', 'slurm/stages/qa.sbatch']
    explain = ('Checks every run against the author\'s code (what our wrapper changed, run by run), checks every '
               'fitted curve, summarises the results with maps and community curves, compares them with the '
               'baseline release when the model version names one, and writes the self-contained HTML report.')

    def baseline_coverage(self, ctx):
        if ctx.model.get('BASELINE_MODEL'):
            return Context(ctx.model['BASELINE_MODEL'], str(ctx.data_root)).require('coverage')
        if ctx.model.get('BASELINE_COVERAGE_DIR'):
            return ctx.raw(ctx.model['BASELINE_COVERAGE_DIR'])
        return None

    def inputs(self, ctx):
        b = self.baseline_coverage(ctx)
        return dict(coverage=ctx.fingerprint('coverage'), env=ctx.fingerprint('env_report'),
                    baseline=str(b) if b else None,
                    baseline_hash=sha256_file(b / 'ngidf_places.nc') if b else None,
                    stages={s.name: ctx.fingerprint(s.name) for s in STAGE_LIST if s.name != self.name},
                    # the report shows every stage's checks, so it is rebuilt when they change
                    reports=hash_obj({s.name: report_checks(ctx, s.name) for s in STAGE_LIST if s.name != self.name}))

    def env(self, ctx):
        b = self.baseline_coverage(ctx)
        mc = ctx.require('app') / 'model_change.json'
        return dict(REPORT_ENV=str(ctx.require('env_report') / 'env'), RUNS_ROOT=str(ctx.require('runs')),
                    MANIFEST=str(ctx.stage_dir('runs') / 'manifest.csv'), COVERAGE_DIR=str(ctx.require('coverage')),
                    LC_RUNS_ROOT=str(ctx.require('runs_landcover')),
                    LC_MANIFEST=str(ctx.stage_dir('runs_landcover') / 'manifest.csv'),
                    PLACES_CSV=str(ctx.require('places') / 'places_ak.csv'),
                    DEFAULTS_CSV=str(ctx.require('defaults') / 'place_defaults.csv'),
                    BASELINE_COVERAGE=str(b) if b else '', BASELINE_LABEL=ctx.model.get('BASELINE_MODEL') or
                    (ctx.model.get('BASELINE_COVERAGE_DIR') or ''), MODEL_CHANGE_JSON=str(mc) if mc.exists() else '',
                    REPORT_TITLE=f"NG-IDF run report: model {ctx.model['MODEL_LABEL']}")

    def prepare(self, ctx, d):
        stages = [dict(stage=s.name, dir=str(ctx.stage_dir(s.name))) for s in STAGE_LIST if s.name != self.name]
        (d / 'stages.json').write_text(json.dumps(stages, indent=1) + '\n')

    def jobs(self, ctx):
        return [Job('report', 'slurm/stages/qa.sbatch')]

    def checks(self, ctx, out):
        q = json.loads((out / 'qa.json').read_text())
        fid, fit = q['fidelity'], q['fits']
        c = [check('report written', (out / 'report.html').exists()),
             check('every run changes the app only in the allowed ways', fid['runs_with_unexpected_changes'] == 0
                   and fid['runs_with_diff'] > 0,
                   f"{fid['runs_with_diff']} runs, {len(fid['signatures'])} patterns, "
                   f"{fid['runs_with_unexpected_changes']} unexpected"),
             check('no missing values in fitted curves', fit['all_finite'] == fit['fits'],
                   f"{fit['all_finite']} of {fit['fits']}"),
             check('depth never decreases with return period', fit['monotonic'] == fit['fits'],
                   f"{fit['monotonic']} of {fit['fits']}"),
             check('CI contains the fitted value', fit['ci_brackets'] == fit['fits'],
                   f"{fit['ci_brackets']} of {fit['fits']}")]
        lc = q['science'].get('landcover')
        if lc and lc['places']:
            d = lc['p_max_abs_diff_mm']
            c.append(check('precipitation curves are the same for every land cover', d is not None and d <= 0.01,
                           f"{lc['places']} places with land-cover scenarios; largest difference in P between land "
                           f"covers {num(d)} mm (P is forcing, so only NG may change with the cover)"))
        cmp_f = out / 'compare/compare.json'
        if cmp_f.exists():
            k = json.loads(cmp_f.read_text())
            c.append(check('identical to the baseline release', k['identical'] and not k['lost_values'],
                           f"{k['compared']} values; max |difference| {num(k['max_abs_diff_mm'])} mm; "
                           f"{k['new_values']} new, {k['lost_values']} no longer present (details in the comparison with the previous release)", warn=True))
        return c, dict(fits=fit['fits']), {}, ''


STAGE_LIST = [
    EnvStage('env_ngidf', 'config/environment.lock.txt', title='Software environment (runs)'),
    EnvStage('env_msim', 'config/metsim_environment.lock.txt', 'config/metsim_pip.lock.txt',
             title='Software environment (MetSim)'),
    EnvStage('env_geo', 'config/geo_environment.lock.txt', title='Software environment (raster processing)'),
    AppStage(), InputsStage(), PlacesStage(), DefaultsStage(),
    *[ExtractStage(d) for d in WRF_CESM], *[ForcingStage(d) for d in WRF_CESM], DaymetForcingStage(),
    EnvStage('env_report', 'config/report_environment.lock.txt', title='Software environment (report)'),
    DhsvmStage(), ReferenceStage(), RunsStage(), RunsLandcoverStage(), CoverageStage(), QaStage(),
]
STAGES = {s.name: s for s in STAGE_LIST}
for _s in STAGE_LIST:
    if isinstance(_s, EnvStage):
        _s.needs = []


# ----------------------------------------------------------------------------------- stage actions
def status(ctx, name):
    try:
        d = ctx.stage_dir(name)
    except NotReady as e:
        return dict(stage=name, status='waiting', reason=str(e))
    rep = d / 'report.json'
    st = json.loads(rep.read_text())['status'] if rep.exists() else ('prepared' if (d / 'stage.json').exists() else 'todo')
    if st == 'todo':
        # a stage's fingerprint can be known before the stages it needs have passed (it hashes their
        # fingerprints, not their results); it is still not ready to run
        blocked = [n for n in STAGES[name].needs if status(ctx, n)['status'] not in ('pass', 'warn')]
        if blocked:
            return dict(stage=name, status='waiting', reason=f"waiting for {', '.join(blocked)}",
                        fingerprint=ctx.fingerprint(name), dir=str(d), needs=list(STAGES[name].needs))
    res = dict(stage=name, status=st, fingerprint=ctx.fingerprint(name), dir=str(d),
               needs=list(STAGES[name].needs))
    if st == 'prepared':    # submitted by an earlier run that did not finalize; its jobs may still be running
        res['job_ids'] = json.loads((d / 'stage.json').read_text()).get('job_ids', [])
    return res


def job_env(ctx, st, d):
    env = dict(REPO=str(REPO), CURATION_COMMIT=ctx.commit or 'unknown', DATA_ROOT=str(ctx.data_root),
               STAGE_NAME=st.name, STAGE_DIR=str(d), OUT=str(d / 'out'), FINGERPRINT=ctx.fingerprint(st.name),
               MODEL_LABEL=ctx.model['MODEL_LABEL'], RAW_FORCING_ROOT=ctx.paths['RAW_FORCING_ROOT'],
               AUTHOR_FORCING_ROOT=ctx.paths['AUTHOR_FORCING_ROOT'])
    env.update(st.env(ctx))
    return env


def prepare(ctx, name):
    st = STAGES[name]
    d = ctx.stage_dir(name)
    (d / 'out').mkdir(parents=True, exist_ok=True)
    (d / 'logs').mkdir(exist_ok=True)
    env = job_env(ctx, st, d)
    (d / 'job.env').write_text(''.join(f'{k}={shlex.quote(str(v))}\n' for k, v in env.items()))
    st.prepare(ctx, d)
    adopted = (d / 'adopted.json').exists()
    jobs = st.adopted_jobs(ctx) if adopted else st.jobs(ctx)
    meta = dict(stage=name, title=st.title, fingerprint=ctx.fingerprint(name), components=ctx.components(name),
                curation_commit=ctx.commit, curation_dirty=ctx.dirty, model=ctx.model, prepared=now(),
                adopted=adopted, jobs=[j.as_dict() for j in jobs])
    (d / 'stage.json').write_text(json.dumps(meta, indent=1) + '\n')
    return dict(stage=name, dir=str(d), job_env=str(d / 'job.env'), logs=str(d / 'logs'), adopted=adopted,
                jobs=[j.as_dict() for j in jobs], partition=ctx.paths['SLURM_PARTITION'], qos=ctx.paths['SLURM_QOS'])


def finalize(ctx, name, job_ids=None):
    st = STAGES[name]
    d = ctx.stage_dir(name)
    meta = json.loads((d / 'stage.json').read_text())
    try:
        checks, metrics, tables, md = st.checks(ctx, d / 'out')
    except Exception as e:  # missing outputs etc.
        checks, metrics, tables, md = [check('stage outputs readable', False, repr(e))], {}, {}, ''
    if meta.get('adopted'):
        a = json.loads((d / 'adopted.json').read_text())
        checks.insert(0, check('outputs produced by this pipeline (not adopted)', False,
                               f"adopted from {a['source']} ({a['note']}); checked again now", warn=True))
    # The fingerprint pins the content of the stage's code files, so if HEAD holds that content the
    # outputs are reproducible from this commit, whatever else in the repo is being edited.
    loose = uncommitted(sorted(meta['components']['code']))
    checks.append(check('curation code committed', not loose,
                        f"the stage's code is in commit {(ctx.commit or '?')[:7]}" if not loose else
                        'not committed: ' + ', '.join(loose), warn=True))
    order = {'fail': 2, 'warn': 1, 'pass': 0}
    worst = max((order[c['status']] for c in checks), default=0)
    report = dict(stage=name, title=st.title, explain=st.explain, status={0: 'pass', 1: 'warn', 2: 'fail'}[worst],
                  fingerprint=ctx.fingerprint(name), components=meta['components'], dir=str(d),
                  curation_commit=meta['curation_commit'], model_label=ctx.model['MODEL_LABEL'],
                  app_commit=ctx.model['APP_COMMIT'], adopted=meta.get('adopted', False),
                  prepared=meta['prepared'], finalized=now(), job_ids=job_ids or meta.get('job_ids', []),
                  checks=checks, metrics=metrics, tables=tables, summary_md=md)
    (d / 'report.json').write_text(json.dumps(report, indent=1, default=str) + '\n')
    return report


def adopt(ctx, name, source, note):
    """Register outputs produced before this pipeline existed (e.g. the 2026-11-17 forcing extraction,
    ~30 TB of reads). The outputs are linked, not copied, and the stage's validation jobs still run."""
    st = STAGES[name]
    d = ctx.stage_dir(name)
    out = d / 'out'
    out.mkdir(parents=True, exist_ok=True)
    src = Path(source).resolve()
    if isinstance(st, (ForcingStage, ExtractStage)):
        link = out / st.ds
    elif isinstance(st, EnvStage):
        link = out / 'env'
    elif isinstance(st, AppStage):
        link = out / 'app'
    else:
        raise SystemExit(f'adopt is not supported for {name}')
    if link.exists() or link.is_symlink():
        raise SystemExit(f'{link} exists')
    link.symlink_to(src)
    (d / 'adopted.json').write_text(json.dumps(dict(source=str(src), note=note, adopted=now(),
                                                    curation_commit=ctx.commit), indent=1) + '\n')
    return str(link)


def sbatch(ctx, prep, job, deps):
    d = Path(prep['dir'])
    out = d / 'logs' / (f'{job["name"]}_%A_%a.out' if job['array'] else f'{job["name"]}_%j.out')
    cmd = ['sbatch', '--parsable', f'--job-name=ngidf-{prep["stage"]}-{job["name"]}', f'--output={out}',
           f'--partition={prep["partition"]}', f'--qos={prep["qos"]}', f'--chdir={REPO}']
    if job['array']:
        cmd.append(f'--array={job["array"]}')
    if deps:
        cmd.append('--dependency=afterok:' + ':'.join(deps))
    cmd += [str(REPO / job['script']), prep['job_env']] + job['args']
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f'sbatch failed: {r.stderr}')
    return r.stdout.strip().split(';')[0]


def run_login(prep, job):
    env = load_kv(prep['job_env'])
    args = [os.path.expandvars(a.replace('$OUT', env['OUT']).replace('$REPO', env['REPO'])) for a in job['args']]
    log = Path(prep['logs']) / f"{job['name']}_login.out"
    with open(log, 'w') as f:
        # config/env.sh (fingerprinted, so not edited) prints $SLURM_JOB_ID under `set -u`; a login-node step
        # has none, so give it a placeholder
        r = subprocess.run(['bash', str(REPO / job['script']), prep['job_env'], *args], stdout=f, stderr=subprocess.STDOUT,
                           env=dict(os.environ, SLURM_JOB_ID=os.environ.get('SLURM_JOB_ID', 'login-node')))
    if r.returncode:
        raise SystemExit(f"{job['name']} failed; see {log}")


def wait(job_ids, poll=30):
    # List the user's own jobs rather than `squeue -j <ids>`: once a finished job has aged out of
    # Slurm's memory, -j fails with "Invalid job id" and the wait would never end.
    pending = set(job_ids)
    user = os.environ.get('USER') or subprocess.run(['whoami'], capture_output=True, text=True).stdout.strip()
    while pending:
        r = subprocess.run(['squeue', '-h', '-o', '%A', '-u', user], capture_output=True, text=True)
        if r.returncode == 0:   # a failed squeue (transient) keeps everything pending
            pending &= set(r.stdout.split())
        if pending:
            time.sleep(poll)


def submit(ctx, name, do_wait):
    prep = prepare(ctx, name)
    ids = {}
    for job in prep['jobs']:
        if job['kind'] == 'login':
            run_login(prep, job)
            continue
        ids[job['name']] = sbatch(ctx, prep, job, [ids[a] for a in job['after'] if a in ids])
        print(f"submitted {name}/{job['name']} as job {ids[job['name']]}", file=sys.stderr, flush=True)
    meta_p = Path(prep['dir']) / 'stage.json'
    meta = json.loads(meta_p.read_text())
    meta['job_ids'] = list(ids.values())
    meta_p.write_text(json.dumps(meta, indent=1) + '\n')
    res = dict(stage=name, dir=prep['dir'], job_ids=list(ids.values()), finalized=False, status='submitted')
    if do_wait or not ids:      # login-only stages are finished when submit returns
        wait(list(ids.values()))
        rep = finalize(ctx, name, list(ids.values()))
        res.update(finalized=True, status=rep['status'],
                   checks=[f"{c['status']}: {c['name']} {c['detail']}" for c in rep['checks']])
    return res


def retire(ctx, name):
    """Move a failed or interrupted attempt to <dir>.retired-<time> so the stage can run again from an
    empty directory. The old attempt (logs, report) is kept for the record; passing stages are refused."""
    d = ctx.stage_dir(name)
    st = status(ctx, name)['status']
    if st in ('pass', 'warn'):
        raise SystemExit(f'{name} has passed ({d}); passing stages are never retired')
    if not d.exists():
        return dict(stage=name, retired=None)
    dest = d.with_name(d.name + '.retired-' + dt.datetime.now().strftime('%Y%m%dT%H%M%S'))
    d.rename(dest)
    return dict(stage=name, status_was=st, retired=str(dest))


def release(ctx, name):
    rel = ctx.data_root / 'releases' / name
    if rel.exists():
        raise SystemExit(f'{rel} exists: releases are never overwritten')
    stages = []
    for s in STAGE_LIST:
        st = status(ctx, s.name)
        if st['status'] not in ('pass', 'warn'):
            raise SystemExit(f"{s.name} is {st['status']}: cannot release")
        stages.append(dict(stage=s.name, fingerprint=st['fingerprint'], dir=st['dir'], status=st['status']))
    rel.mkdir(parents=True)
    (rel / 'reports').mkdir()
    for s in stages:
        shutil.copy2(Path(s['dir']) / 'report.json', rel / 'reports' / f"{s['stage']}.json")
    cov = ctx.require('coverage')
    (rel / 'coverage').symlink_to(cov)
    shutil.copy2(ctx.require('qa') / 'report.html', rel / 'report.html')
    info = dict(release=name, created=now(), model=ctx.model, curation_commit=ctx.commit, curation_dirty=ctx.dirty,
                stages=stages)
    (rel / 'release.json').write_text(json.dumps(info, indent=1) + '\n')
    return info


def run_info(ctx):
    return dict(model_file=str(ctx.model_file.relative_to(REPO)), model=ctx.model, curation_commit=ctx.commit,
                curation_dirty=ctx.dirty, curation_branch=git('rev-parse', '--abbrev-ref', 'HEAD'),
                curation_remote=git('remote', 'get-url', 'origin'), data_root=str(ctx.data_root),
                slurm=dict(partition=ctx.paths['SLURM_PARTITION'], qos=ctx.paths['SLURM_QOS']))


def package(ctx, flow_run=None, out_dir=None, python=None):
    """Build the QC package (ngidf/package/build.py) from the current state of every stage. Not a stage:
    it documents a run, so it is rebuilt at the end of every flow run and never reused. Light work
    (reads reports, renders a PDF), so it runs where it is called."""
    plan = [status(ctx, s.name) | dict(title=s.title) for s in STAGE_LIST]
    by = {p['stage']: p for p in plan}
    qa_out = Path(by['qa']['dir']) / 'out' if by['qa']['status'] in ('pass', 'warn') else None
    created = now()
    fr = json.loads(Path(flow_run).read_text()) if flow_run else None
    tag = created[:16].replace(':', '').replace('-', '').replace('T', '_')
    out = Path(out_dir) if out_dir else ctx.data_root / 'packages' / (
        f"{tag}_{ctx.model['MODEL_LABEL']}" + (f"_{fr['name']}" if fr and fr.get('name') else ''))
    out.mkdir(parents=True, exist_ok=True)
    inp = dict(info=run_info(ctx), plan=plan, created=created, flow_run=fr,
               stages=[dict(stage=p['stage'], dir=p['dir']) for p in plan if p.get('dir')],
               qa_out=str(qa_out) if qa_out else None,
               compare_dir=str(qa_out / 'compare') if qa_out and (qa_out / 'compare/compare.json').exists() else None)
    (out / 'package_input.json').write_text(json.dumps(inp, indent=1, default=str) + '\n')
    if not python:
        try:
            python = str(ctx.require('env_report') / 'env/bin/python')
        except NotReady:
            raise SystemExit("the QC package needs the report environment (stage env_report), which has not passed "
                             f"in this run; see its report in {ctx.stage_dir('env_report')}") from None
    r = subprocess.run([python, '-I', str(REPO / 'ngidf/package/build.py'), '--input', str(out / 'package_input.json'),
                        '--out-dir', str(out)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f'building the QC package failed:\n{r.stderr[-3000:]}')
    pdf = Path(r.stdout.strip().splitlines()[-1])
    res = dict(pdf=str(pdf), html=str(pdf.with_suffix('.html')), dir=str(out))
    # delivery folder for Rasdaman: the coverage files of this run and the recipes to ingest them with
    if by['coverage']['status'] in ('pass', 'warn'):
        dest = out / 'rasdaman'
        dest.mkdir(exist_ok=True)
        cov = Path(by['coverage']['dir']) / 'out'
        for f in (*COVERAGE_FILES, 'ngidf_places_inputs.csv', 'ngidf_places_landcover_inputs.csv'):
            shutil.copy2(cov / f, dest / f)
        # copyfile, not copy2: the flow's per-run clone is private (mode 600); the copy takes this driver's umask
        for f in sorted((REPO / 'recipes').glob('*.json')):
            shutil.copyfile(f, dest / f.name)
        res['rasdaman'] = str(dest)
    return res


# ---------------------------------------------------------------------------------------------- CLI
def main():
    # Group members share the data root: everything this driver creates, and every Slurm job it submits
    # (sbatch passes the umask on), is group-writable and private to others. The data root's directories
    # are setgid, so new files take its group.
    os.umask(0o007)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--model-version')
    ap.add_argument('--data-root')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('plan')
    sub.add_parser('info')
    for c in ('prepare', 'finalize', 'submit', 'adopt', 'fingerprint', 'retire'):
        p = sub.add_parser(c)
        p.add_argument('--stage', required=True, choices=list(STAGES))
        if c == 'submit':
            p.add_argument('--wait', action='store_true')
        if c == 'finalize':
            p.add_argument('--job-ids', nargs='*')
        if c == 'adopt':
            p.add_argument('--source', required=True)
            p.add_argument('--note', required=True)
    r = sub.add_parser('release')
    r.add_argument('--name', required=True)
    k = sub.add_parser('package')
    k.add_argument('--flow-run', help='JSON file describing the flow run (name, id, parameters, ran_now)')
    k.add_argument('--out-dir')
    k.add_argument('--python', help='Python with weasyprint and markdown (default: the env_report environment)')
    a = ap.parse_args()
    ctx = Context(a.model_version, a.data_root)
    if a.cmd == 'info':
        print(json.dumps(run_info(ctx), indent=1))
    elif a.cmd == 'plan':
        print(json.dumps([status(ctx, s.name) | dict(title=s.title) for s in STAGE_LIST], indent=1))
    elif a.cmd == 'fingerprint':
        print(json.dumps(dict(fingerprint=ctx.fingerprint(a.stage), components=ctx.components(a.stage)), indent=1))
    elif a.cmd == 'prepare':
        print(json.dumps(prepare(ctx, a.stage), indent=1))
    elif a.cmd == 'finalize':
        rep = finalize(ctx, a.stage, a.job_ids)
        print(json.dumps({k: rep[k] for k in ('stage', 'status', 'checks', 'metrics')}, indent=1, default=str))
        sys.exit(1 if rep['status'] == 'fail' else 0)
    elif a.cmd == 'submit':
        res = submit(ctx, a.stage, a.wait)
        print(json.dumps(res, indent=1))
        sys.exit(1 if res['status'] == 'fail' else 0)
    elif a.cmd == 'retire':
        print(json.dumps(retire(ctx, a.stage), indent=1))
    elif a.cmd == 'adopt':
        print(adopt(ctx, a.stage, a.source, a.note))
    elif a.cmd == 'release':
        print(json.dumps(release(ctx, a.name), indent=1))
    elif a.cmd == 'package':
        print(json.dumps(package(ctx, a.flow_run, a.out_dir, a.python), indent=1))


if __name__ == '__main__':
    main()
