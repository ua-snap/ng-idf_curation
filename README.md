# ng-idf_curation

Precomputed **NG-IDF** (next-generation intensity–duration–frequency) and precipitation-IDF curves for the
**565 Alaska places** in the SNAP API place list, built with the NG-IDF app's own code and delivered as
Rasdaman coverages, so the SNAP API can return any place's curves as numbers for a plot or a CSV download.

This README is the one place to start: what the project does, how the pipeline works and how to run it, what
the coverages hold, and where things stand. Deeper material is in [`docs/`](#documentation).

![NG-IDF and precipitation IDF curves for eight Alaska communities](docs/reports/ngidf_coverage_report_files/ng_vs_p_curves.png)

_From the [coverage report](docs/reports/ngidf_coverage_report.md): 24-hour NG-IDF (rain plus snowmelt reaching
the ground) and precipitation IDF curves with their 90% bands, WRF historical, read from the coverages on the
Rasdaman server._

## Contents

- [What this project does](#what-this-project-does)
- [Where everything is](#where-everything-is)
- [Method: the author's app, 100%](#method-the-authors-app-100)
- [The pipeline](#the-pipeline)
- [Running it: the Prefect flow](#running-it-the-prefect-flow)
- [What a run delivers](#what-a-run-delivers)
- [The coverages](#the-coverages)
- [Common tasks](#common-tasks)
- [Repository layout](#repository-layout)
- [Status, history and open items](#status-history-and-open-items)
- [Glossary](#glossary)
- [Documentation](#documentation)

## What this project does

Engineers size culverts, ditches and storm drains for a design storm, such as "the most water expected in 24
hours once in 100 years". Those numbers usually come from IDF curves built from precipitation alone. In cold
regions the water that floods a culvert is not only rain: snowmelt adds to it, sometimes on the same day
(rain-on-snow). **NG-IDF curves** describe the water that actually reaches the ground surface, rain plus
snowmelt, and can be larger or smaller than precipitation IDF curves.

H. Yan and colleagues at Pacific Northwest National Laboratory (PNNL) built the **NG-IDF app**, which computes
these curves for one point at a time: it simulates the snowpack hour by hour with the DHSVM hydrology model,
takes the largest amount in each water year for each duration, and fits a Gumbel curve to those annual maxima.
This repo runs that app, unchanged, for every Alaska place in the SNAP API and every climate dataset, on
Chinook, and packages the results for SNAP's Rasdaman server.

- **Places:** the 565 places of the SNAP API place list with `region == "Alaska"`
  (`https://earthmaps.io/places/communities`).
- **Datasets:** 12 forcing datasets (Daymet historical; WRF historical, PGW medium and PGW high; WRF driven by
  CESM2-LE members 2, 4, 7 and 9, historical and future), plus the app's near-term windows and ensemble means:
  24 rows per place.
- **Variables and durations:** `W_veg` (NG-IDF) and `P` (precipitation IDF), for 1, 3, 6, 12, 24, 48 and 72 h,
  at return periods from 2 to 500 years.
- **Land cover (Phase 1B):** each place can also be run with each of the ten land covers of the app's Point
  Mode, to show how NG changes after fire, clearing or development.
- **Phase 2 (to be designed):** wall to wall, every 1 km cell in Alaska.

Nothing runs when a user asks for a curve. Everything is computed once per release on Chinook; Rasdaman returns
stored numbers, and the SNAP API at most applies one formula.

```mermaid
flowchart LR
  A["NG-IDF app<br/>(author's code, pinned commit)"] --> B["This pipeline on Chinook<br/>~7,000 model runs per release"]
  B --> C["QC package (PDF) and<br/>Rasdaman delivery folder"]
  C --> D["Rasdaman on Zeus<br/>(ingested by hand)"]
  D --> E["SNAP API"] --> F["Web page: plots and CSV"]
```

## Where everything is

| What | Where |
|---|---|
| Curation code (all science, the pipeline, the QC package) | `github.com/ua-snap/ng-idf_curation`, branch **`main`**. New work goes on a feature branch, is tested with a flow run of that branch, and is merged with a pull request |
| Prefect flow (a thin driver) | `github.com/ua-snap/prefect`, branch **`ng-idf-pipeline`**, folder `ng_idf/` (not merged into `main` yet). Served from a tmux session (`ngidf`) on `chinook04` as `jdpaul3`, from `~/prefect` ([Running it](#running-it-the-prefect-flow)) |
| Prefect server | `https://prefect.earthmaps.io` (SNAP's production server, Prefect 2.14.13) |
| The author's app | `github.com/hydro-yan/NG_IDF_AWS`, branch `feature/add_spatial_map`; SNAP's mirror `github.com/ua-snap/NG_IDF` (private), tag `app-a582a5c` |
| Data root (all inputs and outputs) | `/import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/` (`DATA_ROOT` in [`config/paths.env`](config/paths.env)), group `snap`, group-writable |
| Stage outputs | `$DATA_ROOT/stages/<stage>/<fingerprint>/` |
| Results of each flow run | `$DATA_ROOT/packages/<time>_<model>_<run name>/`: the QC package (PDF and HTML) and `rasdaman/` (coverage files, inputs tables, `wcst_import` recipes) |
| The code each flow run uses | A fresh download of this repo and of `rasdaman-audit`, made at the start of every run in `~/ngidf_flow_runs/ngidf_flow_run_<time>_<run name>/` of the SSH account. Folders older than 30 days are deleted |
| Rasdaman server | `https://zeus.snap.uaf.edu/rasdaman/ows`: coverages `ngidf_places_fit` and `ngidf_places_fit_all_landcover` ([The coverages](#the-coverages)) |
| Raw forcing archive (read-only, 86 TB) | `/import/beegfs/CMIP6/arctic-cmip6/NG-IDL-Full-Forcing/whole_AK_forcing/` |
| The author's own forcing files (read-only; our validation reference) | `/import/beegfs/CMIP6/arctic-cmip6/NG-IDL/` |
| Rasdaman metadata check | `github.com/ua-snap/rasdaman-audit`. The flow downloads it with this repo; manual runs use the clone set in `config/paths.env` |
| Earlier batch work by B. Torgerson | `/beegfs/SNAP/rltorgerson/Oct-NG-IDF/` (`HANDOFF_2026-11-16.md`); its forcing extraction was reused, its fitting was not |

## Method: the author's app, 100%

We are not hydrologists. **Every scientific choice follows H. Yan's NG-IDF app**: [`hydro-yan/NG_IDF_AWS`](https://github.com/hydro-yan/NG_IDF_AWS),
branch `feature/add_spatial_map`, commit `a582a5c` (pinned in [`config/model_versions/a582a5c.env`](config/model_versions/a582a5c.env)).
For each place and forcing dataset we run the app's own code:

1. `dhsvm_idf.generate_ng_idf` writes the DHSVM 3.2 configuration for the app's 3×3 point domain.
2. DHSVM 3.2, built from the app's source, simulates the full period.
3. `extract_AM.extract_AM_data` computes water-year annual maxima of 1, 3, 6, 12, 24, 48 and 72 h moving sums,
   for precipitation (`P`) and for water reaching the ground (`W_veg`, the "NG" variable).
4. `get_IDF.R` (R `lmom`) drops the first annual maximum and fits a Gumbel distribution by L-moments. It reports
   quantiles at 51 non-exceedance probabilities (0.50–0.99 by 0.01, plus 0.998), with a confidence interval
   from a 500-sample parametric bootstrap (90% at `a582a5c`; the level is read from `get_IDF.R`, and the
   author's next version uses 95%).
5. Values are rounded to 0.01 mm, as in the app. They are depths in mm over the duration.

How the Gumbel fit and its band work, and why three stored numbers per curve are enough, is explained in
[docs/gumbel_and_k_table.md](docs/gumbel_and_k_table.md).

Batch adaptations (none changes the method; each is also listed in the coverage metadata):

| Adaptation | Why |
|---|---|
| `ngidf/run_point.py` calls the app functions directly, the same path as `app.py:get_NG_IDF`, and reproduces the web form's rounding of inputs | Batch execution |
| Land cover and LAI come from the author's Interior table where it covers the place. Elsewhere they are rebuilt statewide with the author's rules from the same sources (NLCD 2016, GLASS LAI 2016 V60 500 m, LANDFIRE 2016 EVH) on the same Daymet 1 km grid. Height uses the author's new rule everywhere (forest: EVH tree pixels; other vegetated covers: shrub and herb pixels), because the author's table was made with an earlier rule. Moss (NLCD 73, 74) runs as DHSVM code 6, the code the app's Moss card sends | The shipped table covers Interior Alaska only |
| WRF/CESM station files are extracted from the NNA 4 km archive with the author's conversions | The app ships forcing for one cell. **Validated against the author's own station files to text precision** |
| Daymet station files are rebuilt with the author's recipe: Daymet v4 daily P/Tmax/Tmin, MetSim (MTCLIM, 3-hourly, uniform precipitation), daily WRF wind, Bolton RH | The author's Daymet files cover Interior Alaska only. **Validated against them:** P exact; T exact except at 3 of 50 cells (up to 0.026 °C, cause unknown); wind exact except where the author's great-circle wind-cell rule picks another cell. SW and RH are within 0.3%, because the author gave MetSim the 1 km cell-mean elevation and we use the Daymet pixel elevation |
| The forcing cell is chosen with the app's own nearest-cell rule, applied over the full 4 km grid | Statewide coverage |
| Snow parameters: the single Alaska row of the app's table | It is the only Alaska parameter set |
| `set.seed()` per run before `get_IDF.R` | Reproducible bootstrap CI |
| `get_IDF.R`'s hard-coded `lib.loc` is dropped | Our R library location |

App behaviours we reproduce rather than correct:

- **First annual maximum dropped,** even though the series already starts on 1 October. Full-period fits
  therefore use 31 water years, and near-term fits 15.
- **Template location settings.** The DHSVM basin centre and time-zone meridian keep the app's template values.
- **Nearest-cell rule.** The forcing cell is the nearest by unscaled degrees of latitude and longitude.
- **Daymet durations.** Daymet runs report only the 24, 48 and 72 h durations.

## The pipeline

[`ngidf/pipeline.py`](ngidf/pipeline.py) runs the work as 26 **stages**. Each stage writes into
`$DATA_ROOT/stages/<stage>/<fingerprint>/` (its `out/`, `logs/`, `job.env`, `stage.json` and `report.json`). The
**fingerprint** is a hash of exactly what the stage reads: its code files, the content of its inputs, its
parameters and its environment. A stage whose fingerprint already has a passing report is reused, not run
again, and nothing is ever overwritten: a change makes a new directory.

In the chart, paths under `stages/` are relative to `$DATA_ROOT/stages/<stage>/<fingerprint>/`, and `raw/` to
`$DATA_ROOT/raw/` (each raw folder has a `SHA256SUMS`).

```mermaid
flowchart TB
  subgraph SRC["Sources: read-only, or checked against their checksums"]
    direction LR
    S_APP["NG-IDF app at the pinned commit<br/>github.com/ua-snap/NG_IDF tag app-a582a5c"]
    S_PL["SNAP API place list<br/>raw/earthmaps_places/communities_20261117.json"]
    S_MAP["Land cover, LAI, canopy height<br/>raw/nlcd_2016_ak/<br/>raw/glass_lai_2016_500m/<br/>raw/landfire_evh_2016_ak/"]
    S_DM["Daymet v4 pixels<br/>raw/daymet_v4_pixels/"]
    S_ARC["WRF and CESM2-LE 4 km hourly archive, 86 TB<br/>/import/beegfs/CMIP6/arctic-cmip6/<br/>NG-IDL-Full-Forcing/whole_AK_forcing/"]
    S_AUT["The author's own forcing files<br/>/import/beegfs/CMIP6/arctic-cmip6/NG-IDL/"]
  end

  subgraph STG["Stages: $DATA_ROOT/stages/STAGE/FINGERPRINT/"]
    ENV["env_ngidf, env_msim, env_geo, env_report<br/>conda environments from config/*.lock.txt<br/>out/env/"]
    APP["app<br/>out/app/, out/appinfo.json"]
    INP["inputs<br/>source checksums: out/inputs.json"]
    PL["places<br/>model cells per place<br/>out/places_ak.csv"]
    DFT["defaults<br/>land cover, LAI, height<br/>out/place_defaults.csv"]
    FWC["forcing_WRF_* and forcing_CESM_*<br/>11 datasets<br/>out/DATASET/data_LAT_LON<br/>out/validation.json"]
    FDM["forcing_Daymet<br/>MetSim, 3-hourly<br/>out/Daymet/data_LAT_LON<br/>out/validation.json"]
    DH["dhsvm<br/>out/DHSVM3.2"]
    REF["reference<br/>5 places on the author's own inputs<br/>out/reference.json, out/runs/"]
    RUN["runs<br/>about 6,700 runs<br/>out/PLACE/DATASET/result.npz"]
    RLC["runs_landcover<br/>the other land covers<br/>out/PLACE/COVER/DATASET/result.npz<br/>out/landcover_table.csv"]
    COV["coverage<br/>out/ngidf_places.nc, ngidf_places_am.nc,<br/>ngidf_places_fit.nc and 2 inputs CSV"]
    QA["qa<br/>out/report.html, out/qa.json, out/figures/"]
  end

  PKG["QC package and delivery, one per flow run<br/>$DATA_ROOT/packages/TIME_MODEL_RUN/<br/>ngidf_qc_*.pdf, ngidf_qc_*.html, rasdaman/"]
  ZEUS["Rasdaman on Zeus, ingested by hand<br/>ngidf_places_fit<br/>ngidf_places_fit_all_landcover"]
  WEB["SNAP API, then the web page"]

  S_APP --> APP
  S_PL --> INP
  S_MAP --> INP
  S_DM --> INP
  INP --> PL
  APP --> PL
  S_ARC -- "grid files" --> PL
  PL --> DFT
  APP -- "author's Interior table" --> DFT
  S_MAP --> DFT
  PL --> FWC
  S_ARC --> FWC
  S_AUT -. "compared with" .-> FWC
  PL --> FDM
  S_DM --> FDM
  S_ARC -- "daily WRF wind" --> FDM
  S_AUT -. "compared with" .-> FDM
  APP --> DH
  DH --> REF
  S_AUT -- "forcing and defaults" --> REF
  REF --> RUN
  REF --> RLC
  DFT --> RUN
  DFT --> RLC
  FWC --> RUN
  FWC --> RLC
  FDM --> RUN
  FDM --> RLC
  RUN --> COV
  RLC --> COV
  COV --> QA
  COV --> PKG
  QA --> PKG
  PKG --> ZEUS
  ZEUS --> WEB
```

| Stage | What it does | Job script |
|---|---|---|
| `env_ngidf`, `env_msim`, `env_geo`, `env_report` | Build the conda environments (runs, MetSim, rasters, report) from the exact package lists in `config/*.lock.txt` | `scripts/setup/create_env.sh` |
| `app` | Download the author's app at the pinned commit, check the hash, and read the method settings (distribution, CI level, bootstrap size, model output columns) from the code | `scripts/setup/fetch_app.sh`, `ngidf/appinfo.py` |
| `inputs` | Check every downloaded source file against the SHA-256 checksums recorded at download; list the read-only forcing archive | `slurm/stages/inputs.sbatch` |
| `places` | For each place, pick the 1 km defaults cell and the forcing cells with the app's own nearest-cell rules | `slurm/stages/places.sbatch` |
| `defaults` | Give each place the land cover, LAI and canopy height the app would fill in | `slurm/stages/defaults.sbatch` |
| `forcing_<dataset>` (11) | Extract hourly WRF/CESM station files for every forcing cell, with the author's unit conversions; compare with the author's files line by line | `slurm/stages/forcing_block.sbatch`, `forcing_assemble.sbatch` |
| `forcing_Daymet` | Rebuild the author's 3-hourly Daymet station files (Daymet, MetSim, daily WRF wind); compare with the author's files | `slurm/stages/daymet_wind.sbatch`, `daymet_run.sbatch` |
| `dhsvm` | Compile DHSVM from the author's source with the author's makefile (the shipped binary is a Cray build that doesn't run on Chinook) | `slurm/stages/dhsvm.sbatch` |
| `reference` | Run 5 Interior places on the author's own forcing and defaults, so only our wrapper and build differ from the app. Production runs start only if it passes | `slurm/stages/reference.sbatch` |
| `runs` | Run the app for every place and dataset: DHSVM, annual maxima, Gumbel fit and bootstrap CI | `slurm/stages/runs.sbatch` |
| `runs_landcover` | Run the places in scope again with each other Point Mode land cover ([`ngidf/landcover.py`](ngidf/landcover.py)) | `slurm/stages/runs.sbatch` |
| `coverage` | Assemble the three netCDF coverages and their recipes; check that the fit reproduces the curves; run SNAP's Rasdaman metadata check | `slurm/stages/coverage.sbatch` |
| `qa` | Check every run against the author's code and every fitted curve; compare with a baseline release if one is set; write the HTML report | `slurm/stages/qa.sbatch` |

Every stage ends with **checks** (pass, warn or fail) written to its `report.json`. The QC package shows every
check of every stage. Some details worth knowing:

- A stage's checks can be run again at any time with `finalize`, which leaves its outputs untouched.
- The "curation code committed" check asks whether that stage's own code files, the ones in its fingerprint,
  are in `HEAD`. Edits elsewhere in the repo don't mark it.
- The `qa` fingerprint includes every stage's check results, because the report shows them. Re-finalizing a
  stage whose checks change therefore rebuilds the report.
- A new model version reruns only the stages that read the app ([A new model version](#a-new-model-version)).

### The command line

The Prefect flow drives these same commands. You rarely need them by hand, but they are the way to inspect or
repair a stage:

```bash
P="python3 -I ngidf/pipeline.py"                       # any Python >= 3.9; pipeline.py uses only the standard library
$P info                                                # model version, curation commit, data root
$P plan                                                # every stage: done / todo / waiting
$P submit --stage places --wait                        # prepare + sbatch + finalize (manual use)
$P submit --stage runs; $P finalize --stage runs       # what the Prefect flow calls, waiting in between
$P retire --stage runs                                 # move a failed attempt aside to run it again
$P adopt --stage forcing_WRF_historical --source <dir> --note "..."   # reuse outputs made before the pipeline
$P package --out-dir <dir> --python <python with weasyprint>   # build a QC package (PDF and HTML)
$P release --name <name>                               # optional: record a release once every stage passed
```

Every command prints one JSON document on stdout, which the Prefect flow parses. Model version and data root
can be overridden with `--model-version` and `--data-root` (or `MODEL_VERSION` / `DATA_ROOT`).

## Running it: the Prefect flow

In production the pipeline is run by the Prefect flow (`ua-snap/prefect`, branch `ng-idf-pipeline`,
`ng_idf/`). The Prefect server only records deployments, runs and artifacts; the flow itself runs inside the
process that **serves** it, so that process must be up whenever you start a run. It runs in a tmux session on
`chinook04` as `jdpaul3`, which keeps it going after you log out and close the laptop. Each flow run downloads
fresh copies of this repo (the branch you name) and of `rasdaman-audit`, so nobody needs any git settings. The
flow's own README (`ng_idf/README.md` in the prefect repo) lists every parameter and artifact.

### One-time setup

1. **An SSH key the flow can use.** The flow logs in to `chinook04` over SSH, even though it already runs
   there. It needs an RSA private key without a passphrase whose public key is in your
   `~/.ssh/authorized_keys`. For `jdpaul3` that is `~/.ssh/id_rsa_new` (the flow's default); `~/.ssh/id_rsa` on
   that account is **not** authorized.
2. **A Prefect environment** matching the server (Prefect 2.14.13). The two pins are required: newer `griffe`
   and `pydantic` break Prefect 2.14.
   ```
   conda create -y -n prefect2 -c conda-forge python=3.11 prefect=2.14.13 paramiko "griffe<1.0" "pydantic<2.11"
   ```
3. **The prefect repo** on the `ng-idf-pipeline` branch, and SNAP's server address (stored in
   `~/.prefect/profiles.toml`):
   ```
   git clone --branch ng-idf-pipeline https://github.com/ua-snap/prefect.git ~/prefect
   conda activate prefect2
   prefect config set PREFECT_API_URL=https://prefect.earthmaps.io/api
   ```

**If you are not `jdpaul3`.** The data root belongs to `jdpaul3` and is shared with the `snap` group: it is
group-writable, and the pipeline keeps new files that way (umask 007). Any member of `snap` can serve and run the
flow with the setup above; set `ssh_username` and `ssh_private_key_path` to yours when you start a run. Only if
the `app` stage reruns (a new model version) do you also need a GitHub credential that can read the private
`ua-snap/NG_IDF`.

### Start serving

```
ssh jdpaul3@chinook04.rcs.alaska.edu
tmux new -s ngidf
conda activate prefect2
cd ~/prefect
git pull
export PYTHONPATH=$PWD
python ng_idf/ngidf_pipeline.py
```

When it says the flow `ng-idf-pipeline` is being served, **detach with Ctrl-b, then d**, log out, and close the
laptop. Only one process may serve the deployment at a time.

### Each run

On `https://prefect.earthmaps.io`, go to **Deployments → ng-idf-pipeline → Run → Custom run**. Name the run (the
name goes on the PDF cover and into the package folder name) and set:

| Parameter | Value |
|---|---|
| `branch_name` | `main` (the default), or a feature branch to test it. It names a branch of **this** repo, not the prefect repo |
| `stop_before` | Optional: for example `runs`, to look at the reference runs before spending the ~6,700 production runs |
| `retry_failed` | Optional: run failed stages again (the failed attempt is moved aside, not deleted) |

The SSH account and key default to `jdpaul3` and `/home/jdpaul3/.ssh/id_rsa_new`. Leave the other parameters at
their defaults unless you need them. Or start a run from a second tmux window (Ctrl-b, then c):

```
conda activate prefect2
prefect deployment run 'ng-idf-pipeline/ng-idf-pipeline' --param branch_name=main
```

Don't switch the SSH account while a flow run still has jobs in the Slurm queue: the flow finds its jobs with
`squeue -u <account>`, so a run under another account would take the queued jobs for finished.

### Coming back, and when the flow's code changes

```
ssh jdpaul3@chinook04.rcs.alaska.edu
tmux attach -t ngidf
```

The tmux session exists on `chinook04` only, so log in to that node by name.

After a push to the prefect repo's `ng-idf-pipeline` branch: Ctrl-c in the tmux session, then `git pull` and
`python ng_idf/ngidf_pipeline.py` again. Do this only when no flow run is in progress. Stopping the serve process
stops a running flow; its Slurm jobs keep going, and a new run with the same parameters picks them up. Changes to
this repo need no restart, because every flow run downloads fresh code.

### What a run does and how long it takes

The flow downloads fresh copies of the code, asks the pipeline for its plan, submits every stage that is ready
to Slurm (independent stages, such as the 12 forcing datasets, side by side), waits, runs each stage's checks,
and repeats until nothing more can run. Then it builds the QC package. Every stage gets a Prefect artifact with
its checks, whether it ran or was reused, so each flow run is a complete record.

- Unchanged stages are reused in seconds.
- A full rerun of the ~6,700 production runs takes about an hour on 8 nodes when the queue is quiet.
- `runs_landcover` takes about 20 minutes for the 5 test places (540 runs on one node). For all places
  (~60,000 runs) it would take about 550 CPU-hours, in array tasks of 800 runs.
- Places, coverage and QA take a few minutes each. The forcing extraction reads about 30 TB and is almost never
  rerun.

### Problems we hit, and the fixes

| Symptom | Cause | Fix |
|---|---|---|
| Runs stay "Late" or "Scheduled" on the web page | Nothing is serving the flow (the tmux session or its process is gone, for example after a login-node reboot) | Start serving again, as above |
| `ModuleNotFoundError: No module named 'utils'` | `PYTHONPATH` set on its own line without `export` | `export PYTHONPATH=$HOME/prefect` before `python` |
| `422 Unprocessable Entity ... 'labels' ... extra fields not permitted` | Prefect 3 client talking to the Prefect 2.14 server | Use the `prefect2` environment (Prefect 2.14.13) |
| `No module named 'griffe.dataclasses'` | `griffe` 1.0 or later with Prefect 2.14 | Install `"griffe<1.0"` and `"pydantic<2.11"` |
| A run stops making progress after the laptop sleeps | The flow was served from a laptop | Serve it from tmux on chinook04, as above |
| Flow run failed with "Gave up after 15 failed Slurm queue checks in a row" | Slurm's controller or the SSH connection stopped answering for about 30 minutes (15 checks, `max_queue_failures`, at the 120 s `poll_seconds`) | The jobs were not cancelled. Start a new run with the same parameters: it waits for the jobs already submitted and reuses everything finished |
| A stage's Slurm jobs finished but the flow never moved on | The flow lost its connection and kept waiting | Cancel the flow run and start a new one with the same parameters. Nothing is lost |
| A stage fails its checks | Read the stage's artifact (or `report.json`) and `logs/` | Fix the cause, then run again with `retry_failed`, or `pipeline.py retire --stage <stage>` |

## What a run delivers

Every flow run ends in `$DATA_ROOT/packages/<time>_<model>_<run name>/`:

| File | What it is |
|---|---|
| `ngidf_qc_<model>_<time>.pdf` and `.html` | The **QC package**: what the run is, what ran, every check with its result, known issues, inputs, the method read from the author's code, provenance. Written for H. Yan and colleagues |
| `rasdaman/ngidf_places.nc`, `ngidf_places_am.nc`, `ngidf_places_fit.nc` | The three coverages ([The coverages](#the-coverages)) |
| `rasdaman/ngidf_places_inputs.csv` | Per place: forcing cells, own land cover, LAI, height, and whether they came from the author's table |
| `rasdaman/ngidf_places_landcover_inputs.csv` | Per place and land cover: DHSVM class, LAI, height, `site` (the place's own) or `stand-in`, and whether it has curves |
| `rasdaman/*.json` | The `wcst_import` recipes for the three coverages |
| `package_input.json` | Exactly which stage directories went into the package |

**The QC package text** lives in this repo, so it changes with a commit, not a code change:

| Section | Source |
|---|---|
| 1. Overview | [`ngidf/package/content/overview.md`](ngidf/package/content/overview.md) |
| 4. Known issues | [`ngidf/package/content/known_issues.md`](ngidf/package/content/known_issues.md) (one `## ` heading per issue; a line `` Check: `stage` / `check name` `` shows that check's result from the run) |
| Appendix A. Inputs | [`ngidf/package/content/appendix_inputs.md`](ngidf/package/content/appendix_inputs.md) |
| Appendix C. Fingerprints text | [`ngidf/package/content/fingerprints.md`](ngidf/package/content/fingerprints.md) |
| Step descriptions, tables, layout | [`ngidf/package/build.py`](ngidf/package/build.py) |
| Stage descriptions and check texts | [`ngidf/pipeline.py`](ngidf/pipeline.py) |

Editing the Markdown files or `build.py` reruns nothing; changing a stage's checks reruns QA only. A flow run
uses the text only after it is committed and pushed. To preview a PDF from your working tree:

```
python3 -I ngidf/pipeline.py package --out-dir ~/tmp/pkg --python /import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/envs/report_pdf/bin/python
```

**Ingestion into Rasdaman** is a separate, manual step on the Rasdaman server, with the recipes in `rasdaman/`.
The recipes expect each file under `/opt/rasdaman-storage/coverage_data/<coverage>/`. The coverage ID comes from
the recipe's `input.coverage_id`; the land-cover version is served as `ngidf_places_fit_all_landcover`, next to
the older `ngidf_places_fit`.

**Comparison with a previous release** is off for now (`BASELINE_MODEL` and `BASELINE_COVERAGE_DIR` are empty
in `config/model_versions/a582a5c.env`), so the PDF has no section 3.8. Set a baseline for later model versions
(for example the soil-temperature DHSVM) to get the comparison back.

## The coverages

The product is a set of Rasdaman coverages that the SNAP API serves to the web page. Every curve in them is the
result of the app's method, run once per release. Three coverages, all indexed by place and land cover:

| Coverage | Holds | Values per curve | Used for |
|---|---|---|---|
| `ngidf_places_fit` | The Gumbel fit: `xi`, `alpha`, `n_fit` | 3 | Plots and CSV: the SNAP API computes the curve and its band |
| `ngidf_places` | Depth, CI and ensemble range at 51 return periods (2 to 100, and 500 years) | 255 | Direct lookup; the reference the fit is checked against |
| `ngidf_places_am` | The annual maxima: depth, water year, peak date, mechanism, used in fit | 33 years × 5 | A bar chart of the yearly maxima behind each full-period curve |

**On the server now** (`https://zeus.snap.uaf.edu/rasdaman/ows`):

| Coverage ID | From | Layout |
|---|---|---|
| `ngidf_places_fit_all_landcover` | Flow run `theta-adib-y`, 2026-12-01 | `location × land_cover × dataset × variable × duration` (the current layout) |
| `ngidf_places_fit` | Flow run `omega-sakurai-r`, 2026-11-24 | `location × dataset × variable × duration` (before the land-cover axis): each place at its own cover |

The other two coverages are delivered with every run but not ingested. How to request and use the coverages,
with a tested Python example, is in [docs/using_the_coverages.md](docs/using_the_coverages.md); a report read
straight from the server is [docs/reports/ngidf_coverage_report.md](docs/reports/ngidf_coverage_report.md).

### Axes

All axes are integer indices with an `encoding` attribute, a Python-literal dict from index to label that
`ast.literal_eval` reads (the SNAP API convention).

| Axis | Size | Labels |
|---|---|---|
| `location` | 565 | SNAP API place id (`AK1` …) |
| `land_cover` | 10 | The app's Point Mode land covers: 0 `open`, 1 `evergreen`, 2 `deciduous`, 3 `mixed`, 4 `crop`, 5 `grass`, 6 `shrub`, 7 `pasture`, 8 `wetland`, 9 `moss` |
| `dataset` | 24 | 0 `Daymet_historical`; 1–3 `WRF_historical`, `WRF_medium`, `WRF_high`; 4–11 `CESM_{hist,futu}_LE{2,4,7,9}` (full period); 12–19 the same 8 with `_nearterm`; 20–23 `CESM_{hist,futu}_ensemble_mean[_nearterm]` (`ngidf_places_am`: the 12 full-period runs only) |
| `variable` | 2 | 0 `P` (precipitation IDF), 1 `W_veg` (NG-IDF) |
| `duration` | 7 | 1, 3, 6, 12, 24, 48, 72 h. Daymet is daily: its 1 to 12 h entries are nodata |
| `exceedance` (`ngidf_places` only) | 51 | Non-exceedance probability p; return period = 1/(1−p): 2 … 100, and 500 years |
| `am_index` (`ngidf_places_am` only) | 33 | One annual maximum per water year |

### Bands

| Coverage | Bands |
|---|---|
| `ngidf_places` | `magnitude` (fitted depth); `ci_lower`, `ci_upper` (CI; level in the band metadata, 90% at `a582a5c`; nodata for the ensemble rows, which the app gives no CI); `member_min`, `member_max` (ensemble rows only: the range of the 4 CESM2-LE members, which the app shades). Float32, mm, nodata −9999 |
| `ngidf_places_am` | `am_depth` (mm), `water_year`, `peak_date` (days since 1970-01-01), `mechanism` (W_veg: 1 rain, 2 snowmelt, 3 rain-on-snow), `used_in_fit` (0 for the dropped first year) |
| `ngidf_places_fit` | `xi`, `alpha` (float32, mm): the Gumbel location and scale from the app's L-moment fit; `n_fit` (int16): number of annual maxima fitted (31 full period, 15 near-term), nodata for ensemble rows |

The ensemble mean is the arithmetic mean of the 4 members' magnitudes, as in the app.

### Which land-cover index to read

The global attribute **`current_land_cover`** (a Python-literal dict, location index → land-cover index) gives
each place's own cover. That entry is the place as it is, with its own LAI and canopy height, and it is what the
releases before the land-cover axis held. Any other index is the same place run with a different cover. Entries
that weren't run are nodata. Precipitation (`P`) is the same for every cover; only NG changes. The inputs of every
entry are in `ngidf_places_landcover_inputs.csv`. (A per-place lookup in the metadata is fine for 565 places;
Phase 2 will need its own design.)

**Provisional, and only 5 places so far.** The app's author hasn't yet said which LAI and canopy height go with
a changed cover. Until then the other covers use a stand-in ([`ngidf/landcover.py`](ngidf/landcover.py)): the
median LAI and height of that class in the author's Interior table, LAI and height 0 for Open, and the Grass
values for Moss, which runs as DHSVM class 6 as the app's Moss card does. The live app keeps the cell's own LAI
and height when you pick another cover, which can't serve here: half the places are Open (LAI 0, height 0).
While the rule is a stand-in, the other covers are run only for the 5 reference places (Central, Chena Hot
Springs, Fairbanks, Salcha and Murphy Dome; `SCOPE = 'reference'`, 540 runs). Switching to `'all'` runs about
60,000.

**The layout changed on 2026-11-30.** Releases up to `omega-sakurai-r` have no `land_cover` axis. A coverage
ingested from them must be replaced by one from a newer run, and a reader must add the `land_cover` index:
`current_land_cover[location]` gives what the old layout held.

### From three numbers to a curve

Every curve is a 2-parameter Gumbel, so the fit coverage stores 3 numbers per curve instead of 255:

- depth(T) = ξ − α · ln(−ln(1 − 1/T)), for a return period of T years
- 90% band = ξ + α · k(T, n_fit), with k from the table in the `ci_k_table` attribute

The app gets its band by drawing 500 samples from the fitted curve and refitting each one, so the band depends
only on ξ, α and the number of years fitted. The k table is that band computed once from a million draws; it
differs from the app's own band only by the noise of the app's 500 draws. Ensemble rows hold the mean ξ and α of
the 4 members, which gives the app's ensemble-mean curve exactly; they have no band, and the member range is the
min and max of the 4 member curves. The formulas, the k table and the measured agreement with `ngidf_places`
are in the file's metadata (`curve_formula`, `ci_formula`, `ensemble_rows`, `ci_k_table`,
`agreement_with_ngidf_places`), so the SNAP API reads them from the coverage instead of keeping its own copy.
The coverage stage fails if any depth or ensemble range rebuilt this way is more than 0.01 mm from
`ngidf_places` (in practice 0.0051 mm at most). The full explanation is
[docs/gumbel_and_k_table.md](docs/gumbel_and_k_table.md).

![Fairbanks, Daymet, NG-IDF 24 h: curve and 90% band computed from xi, alpha and n_fit](docs/images/coverage_fit_curve.png)

_Drawn from the coverage by [`scripts/reports/coverage_fit_figure.py`](scripts/reports/coverage_fit_figure.py),
the same way the SNAP API computes it._

Global metadata in every coverage also carries the method statement, the batch adaptations, provenance (app
commit, curation commit, place list) and the list of nodata places with the reason for each.

### Later phases (to be decided)

| Phase | What | Fit coverage dimensions |
|---|---|---|
| 1B | The same places, run once per land cover. The coverages already have this axis; it waits on the author's LAI and height rule, then `SCOPE = 'all'`. Unrealistic combinations are nodata | `location: 565, land_cover: 10, dataset: 24, variable: 2, duration: 7` |
| 2A | Every 1 km cell in Alaska, with its own land cover (Alaska Albers grid) | `y: 2035, x: 3727, dataset: 24, variable: 2, duration: 7` |
| 2B | Every 1 km cell, run once per land cover | `y: 2035, x: 3727, land_cover: 10, dataset: 24, variable: 2, duration: 7` |

The 1 km grid is the extent of NLCD 2016 Alaska, 3,727 × 2,035 cells. Phase 2 will be a different enough dataset
(x/y axes, several coverages, new endpoints) that it gets its own coverage design.

Sizes on disk, uncompressed. Rasdaman coverages are rectangular, and nodata cells (ocean, places without a
curve, unrealistic land covers) take the same space as data:

| Phase | Shape | Fit coverage | 51-point coverage | Annual maxima |
|---|---|---|---|---|
| 1A | 565 places | 1.9 MB | 194 MB | 44 MB |
| 1B | 565 places × 10 land covers | 19 MB | 1.9 GB | 0.44 GB |
| 2A | 7.6 M grid cells | 25 GB | 2.6 TB | 0.59 TB |
| 2B | 7.6 M grid cells × 10 land covers | 255 GB | 26 TB | 5.9 TB |

Per place or cell: 3.4 kB (fit), 343 kB (51-point), 78 kB (annual maxima). Precipitation doesn't depend on land
cover, so the land-cover coverages could store P once and repeat only NG. A one-page version of this section:
https://claude.ai/artifact/CfjChJghKaQ3F4aRMgNwzG (private; ask Josh Paul for access).

## Common tasks

### Change something and test it

1. Make the change on a feature branch of this repo and push it.
2. Start a flow run with `branch_name` set to that branch. Only the stages whose fingerprint changed rerun.
3. Read the summary artifact and the QC package. When the run passes, open a pull request into `main`.

### Give the land-cover scenarios the author's rule

When the author says which LAI and canopy height go with a changed cover: put the rule in
[`ngidf/landcover.py`](ngidf/landcover.py) (`scenario_values`, and `plausible` for combinations that make no
sense), set `SCOPE = 'all'`, update the land-cover entry in `known_issues.md`, and run the flow. Only
`runs_landcover`, `coverage` and `qa` rerun (about 550 CPU-hours for `runs_landcover`). Then re-ingest the fit
coverage.

### A new model version

When the author updates the app (the soil-temperature DHSVM is expected by the end of 2026):

1. Mirror the upstream commit into `ua-snap/NG_IDF` as tag `app-<sha7>`:
   ```bash
   git fetch https://github.com/hydro-yan/NG_IDF_AWS.git <commit>
   git tag -a app-<sha7> <commit> -m "..."
   git push https://github.com/ua-snap/NG_IDF.git refs/tags/app-<sha7>
   ```
2. Copy `config/model_versions/a582a5c.env` to `<sha7>.env` and set the commit. Set `BASELINE_MODEL` to the
   previous label.
3. Write the label to `config/model_versions/CURRENT`, or pass `model_version` to the flow.
4. Run the flow.

Only the stages that read the app rerun: app, DHSVM build, reference, runs, runs_landcover, coverage and QA. The
forcing (about 30 TB of reads) is reused. The app stage reports what changed in the author's code, including
method settings such as the CI level and the `Pixel.CENTER` columns, and the QA report compares the new curves
with the baseline release.

### Add or update a known issue

Edit [`ngidf/package/content/known_issues.md`](ngidf/package/content/known_issues.md): one `## ` heading per
issue. A line `` Check: `stage` / `check name` `` shows that check's result from the run. Commit and push; the
next flow run's PDF has it.

### Rerun a failed stage

Start a flow run with `retry_failed` set: the failed attempt is moved aside (not deleted) and the stage runs
again. By hand: `python3 -I ngidf/pipeline.py retire --stage <stage>`, then submit it.

### Refresh the documentation figures

| What | Command |
|---|---|
| The coverage report (reads the Rasdaman server; any Python with numpy, netCDF4 and matplotlib) | `python -I scripts/reports/coverage_report.py` |
| The Gumbel and k-table guide's figures (needs a fit coverage file for its k table) | `python -I scripts/reports/gumbel_guide_figures.py <ngidf_places_fit.nc>` |
| The fit-curve figure in this README | `python -I scripts/reports/coverage_fit_figure.py <ngidf_places_fit.nc> docs/images/coverage_fit_curve.png` |

The pipeline's report environment has everything they need:
`$DATA_ROOT/stages/env_report/<fingerprint>/out/env/bin/python`.

## Repository layout

```
config/             model_versions/<label>.env (which app commit) and CURRENT; paths.env (site paths);
                    env.sh (job setup); environment / metsim / geo / report conda specs and lock files
ngidf/              pipeline.py (stage runner); appinfo.py (method settings read from the app's code);
                    forcing.py, daymet_forcing.py, daymet_land.py (forcing); run_point.py, run_batch.py (model runs);
                    landcover.py (land-cover scenarios); build_coverage.py (coverages, k table); inputs_audit.py;
                    neighbourhood.py (pilot: the land around each town)
ngidf/qa/           run_qa.py, model_change.py, compare_release.py, report.py (the qa stage's HTML report)
ngidf/package/      build.py and content/*.md: the QC package (PDF and HTML)
scripts/setup/      fetch_app.sh (pinned app), build_dhsvm.sh, create_env.sh
scripts/places/     build_place_table.py
scripts/defaults/   the defaults rebuild (cell_counts.py, cell_lai.py, build_place_defaults.py) and the
                    scripts used to reverse-engineer the author's rules
scripts/daymet/     Daymet pixel download and MetSim probes
scripts/tests/      reference_runs.py (the author's own inputs), sensitivity_defaults.py
scripts/reports/    coverage_report.py, gumbel_guide_figures.py, coverage_fit_figure.py (documentation)
slurm/stages/       one job script per pipeline stage; slurm/*.sbatch are research jobs outside the pipeline
recipes/            wcst_import recipes for the three coverages
docs/               guides, the coverage report and their figures
```

Large data lives outside the repo, in `DATA_ROOT`:

| Directory | Contents |
|---|---|
| `raw/` | Downloaded inputs (place list, NLCD, GLASS LAI, LANDFIRE EVH, Daymet pixels), each with `SHA256SUMS` |
| `stages/<stage>/<fingerprint>/` | Pipeline stage outputs: `out/`, `logs/`, `job.env`, `stage.json`, `report.json`. A retired attempt is moved aside next to it |
| `packages/<time>_<model>_<run name>/` | One per flow run: the QC package and `rasdaman/` |
| `releases/<name>/` | Only from `pipeline.py release` (flow parameter `release_name`); none so far |
| `envs/`, `app/`, `work/`, `runs/`, `output/`, `runs_pilot/` | From before the pipeline (2026-11-17) and the pilots; some were adopted by stages |

## Status, history and open items

_As of 2026-12-02._

### Where things stand

- **Phase 1A** (each place at its own land cover) is on `main` (pull request #2). Release `omega-sakurai-r`
  (2026-11-24, curation commit `214e001`): every stage passes, with the known warnings in its PDF. Its fit
  coverage is on Zeus as `ngidf_places_fit`.
- **Phase 1B** (the `land_cover` axis and the land-cover scenario runs) is pull request #3. Flow run
  `theta-adib-y` (2026-12-01, commit `a65d64e`) passed with warnings: the 180 runs that stop at 15
  short-canopy wetland places (as before), and the stand-in LAI and height. Each place's own-cover values are
  identical to `omega-sakurai-r`. Its fit coverage is on Zeus as `ngidf_places_fit_all_landcover`; package:
  `$DATA_ROOT/packages/20261201_1436_a582a5c_theta-adib-y/`.
- **Prefect flow:** branch `ng-idf-pipeline`, pushed. It is merged into the prefect repo's `main` once someone
  other than its author has run the whole flow. Served from tmux as `jdpaul3` on chinook04 (PM2 as `snapdata`,
  the way SNAP's other flows run, needs a login as `snapdata`; its config is in prefect commit `8c131d7`).
- All results are **provisional** until the author's soil-temperature DHSVM is out and run.

Not yet confirmed with the author:

- Canopy heights under the author's new rule, until the author republishes the defaults table
  (`defaults_source = rebuilt_provisional` marks rebuilt places). The LAI rule reproduces the table's `max_LAI`
  exactly at 98% of its 72,406 cells, and land cover agrees at 97.8%.
- The DHSVM class, LAI and height the author intends for moss.
- The elevation the author gave MetSim (the 1 km cell mean of an unknown DEM). This causes a ≤ 0.3% shortwave
  difference.

Tests show that LAI ±0.1 and height ±2 m move the 100-year NG values by at most 1.5% and leave precipitation
curves unchanged.

### History

- **2026-11-16:** start, from B. Torgerson's batch work (its forcing extraction reused, its fitting not).
- **2026-11-16 to 11-24: Phase 1 built end to end.** Place table with the app's own cell rules; forcing for all
  12 datasets (WRF/CESM extracted from the 86 TB archive, matching the author's files to the last printed digit;
  Daymet rebuilt with MetSim); defaults following the author's rules (answers of 18 Nov 2026); ~6,700 model runs
  with the app's code; coverage files and Rasdaman recipes; the fingerprinted pipeline and the Prefect flow, with
  a QC package for the author and colleagues.
- **Findings raised with the author:** short wetland canopies stop DHSVM (15 of our 34 wetland places; 3,253 of
  the 4,509 wetland cells in the author's own table under the new height rule); the author's WRF/CESM script
  zeroes very wet hours on rain-bucket resets (confirmed on 2026-11-30: the author's updated scripts now use the
  same formula as ours, so our forcing is unchanged; see the known issues).
- **2026-11-23:** first draft release, `nu5-lhun-expanse` (two coverages).
- **2026-11-24:** curves stored as their fit (`ngidf_places_fit`), release `omega-sakurai-r`; the flow stops
  after 15 failed Slurm queue checks instead of waiting forever.
- **2026-11-30 to 12-01:** Phase 1B: the `land_cover` axis, the `runs_landcover` stage and a stand-in LAI and
  height rule, tested at the 5 reference places; the flow downloads fresh code at the start of every run and is
  served from tmux.
- **Pilots (not in production):** running all land within 5 km of a town, and anchoring NG to an observed
  baseline. Both open.

### Open items

**Waiting on the author (H. Yan)**

- A reply to the follow-up email of 2026-11-24 (the wetland count, the bucket-reset bug, LAI and height for
  land-cover scenarios, the WRF humidity question, moss, the elevation file, and reference runs at 5 points).
- LAI and height to use when a place's land cover is changed (needed before curves for other land covers go
  public; [the task](#give-the-land-cover-scenarios-the-authors-rule)).
- Wetland canopies below 0.775 m: the author's choice of fix (floor the height at 0.78 m, run as open, or other).
- The republished defaults table: check our heights against it.
- Moss: DHSVM class, LAI and height.
- The soil-temperature DHSVM (end of 2026): add a model version, rerun everything, compare with the first draft.
- Reference outputs from the author's app: once they arrive, the reference stage compares them value by value
  (only that stage reruns).

**Ours**

- The SNAP API endpoint for NG-IDF: read the fit coverage, compute depth and band with the formulas and k table in
  its metadata, and serve JSON for the web page's plotly charts and a CSV download
  ([docs/using_the_coverages.md](docs/using_the_coverages.md)).
- Decide whether to ingest `ngidf_places` and `ngidf_places_am` as well.
- Optional: count the rain-bucket reset hours in our cells (a Slurm job, about 76 GB of reads), if the author
  asks how often it happens.
- Merge `ng-idf-pipeline` into the prefect repo's `main` once someone other than its author has run the whole
  flow.
- Open questions: running the land around each town (zones), forest damping of snowmelt at Juneau, anchoring to
  an observed baseline (delta method), the Phase 2 wall-to-wall design (1 km; about 18 M DHSVM runs for 2A).

## Glossary

| Term | Meaning |
|---|---|
| IDF curve | Intensity–duration–frequency: the depth expected over a duration (1 to 72 h) at a return period |
| NG-IDF, `W_veg` | Next-generation IDF: water reaching the ground (rain plus snowmelt), the DHSVM output the app uses |
| Precipitation IDF, `P` | The IDF curve of precipitation alone, from the same runs |
| Annual maximum | The largest depth over a duration in one water year (1 October to 30 September) |
| Return period T | The average number of years between events at least this big; non-exceedance probability p = 1 − 1/T |
| Gumbel, ξ, α, n_fit | The 2-parameter distribution the app fits; its location and scale; the number of years fitted |
| k table | The app's bootstrap band for a standard Gumbel, computed once; band = ξ + α · k ([guide](docs/gumbel_and_k_table.md)) |
| DHSVM | Distributed Hydrology Soil Vegetation Model (PNNL), the model inside the app |
| LAI | Leaf area index, a DHSVM vegetation input |
| Point Mode | The app's single-point mode, with ten land-cover cards |
| Daymet, WRF, CESM2-LE, PGW | The forcing datasets: gridded daily observations; the 4 km regional climate model; the large ensemble whose members drive WRF; pseudo-global-warming scenarios |
| Near-term window | The app's 15-year windows of the CESM2-LE runs |
| Stage, fingerprint | A step of the pipeline; the hash of everything it reads, which names its output directory |
| Flow run, package | One run of the Prefect flow; its output folder in `packages/` |
| Coverage | A Rasdaman dataset served over WCS (here: netCDF files ingested with `wcst_import`) |

## Documentation

| Document | For |
|---|---|
| This README | Everything needed to get up to speed |
| [docs/using_the_coverages.md](docs/using_the_coverages.md) | Reading the coverages from the Rasdaman server: axes, metadata, requests, and a tested Python example |
| [docs/gumbel_and_k_table.md](docs/gumbel_and_k_table.md) | How the Gumbel curves and their confidence band work, and why the k table serves every curve |
| [docs/reports/ngidf_coverage_report.md](docs/reports/ngidf_coverage_report.md) | NG-IDF results for eight communities and the land-cover test places, read from the server |
| The QC package of each flow run (`packages/`) | Every check of a run, known issues, inputs, method and provenance, for the author and colleagues |
| `ng_idf/README.md` in `ua-snap/prefect` (branch `ng-idf-pipeline`) | The flow: parameters, artifacts, serving |
