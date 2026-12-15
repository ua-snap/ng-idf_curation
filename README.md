# ng-idf_curation

Precomputed **NG-IDF** (next-generation intensity–duration–frequency) and precipitation-IDF curves for the
**565 Alaska places** in the SNAP API place list, built with the NG-IDF app's own code and delivered as
Rasdaman coverages, so the SNAP API can return any place's curves as numbers for a plot or a CSV download.

This README describes what the project does, how the pipeline works and how to run it, and what
the coverages hold. Deeper material is in [`docs/`](#documentation).

![NG-IDF and precipitation IDF curves for eight Alaska communities](docs/reports/ngidf_coverage_report_files/ng_vs_p_curves.png)

_From the [coverage report](docs/reports/ngidf_coverage_report.md): 24-hour NG-IDF (rain plus snowmelt reaching
the ground) and precipitation IDF curves with their 90% bands, WRF historical, read from the coverages on the
Rasdaman server._

## Contents

- [What NG-IDF does](#what-ng-idf-does)
- [Where everything is](#where-everything-is)
- [Method: H. Yan's app, at a specific commit](#method-h-yans-app-at-a-specific-commit)
- [The pipeline](#the-pipeline)
- [Running it: the Prefect flow](#running-it-the-prefect-flow)
- [What a run delivers](#what-a-run-delivers)
- [The coverages](#the-coverages)
- [Common tasks](#common-tasks)
- [Repository layout](#repository-layout)
- [Status, history and open items](#status-history-and-open-items)
- [Glossary](#glossary)
- [Documentation](#documentation)

## What NG-IDF does

Engineers size culverts, ditches and storm drains for a design storm, such as "the most water expected in 24
hours once in 100 years". Those numbers usually come from IDF curves built from precipitation alone. In cold
regions the water that floods a culvert is not only rain: snowmelt adds to it, sometimes on the same day
(rain-on-snow). **NG-IDF curves** describe the water that actually reaches the ground surface, rain plus
snowmelt, and can be larger or smaller than precipitation IDF curves.

H. Yan and colleagues at Pacific Northwest National Laboratory (PNNL) built the **NG-IDF app**, which computes
these curves for one point at a time: it simulates the snowpack hour by hour with the DHSVM hydrology model,
takes the largest amount in each water year for each duration, and fits a Gumbel curve to those annual maxima.
This repo runs that same app for every Alaska place in the SNAP API using the same climate datasets as H. Yan, and 
packages the results for SNAP's Rasdaman server.

- **Places:** the 565 places of the SNAP API place list with `region == "Alaska"`
  (`https://earthmaps.io/places/communities`).
- **Datasets:** 12 forcing datasets (Daymet historical; WRF historical, PGW medium and PGW high; WRF driven by
  CESM2-LE members 2, 4, 7 and 9, historical and future), plus the app's near-term windows and ensemble means:
  24 rows per place. SNAP got this data directly from H. Yan (except Daymet). 
- **Variables and durations:** `W_veg` (NG-IDF) and `P` (precipitation IDF), for 1, 3, 6, 12, 24, 48 and 72 h,
  at return periods from 2 to 500 years.
- **Phase 1: Alaska places (complete; land-cover scenarios provisional):** every place at its default land cover.
  Each place can also be run with each of the ten land covers of the app's Point Mode, to show how NG changes
  after fire, clearing or development. Those runs wait on H. Yan's LAI and height rule and cover 5 test places so
  far.
- **Phase 2: Full coverage for Alaska (TBD):** wall to wall, every 1 km cell in Alaska. Not yet developed in this repo.

Nothing runs when a user asks for a curve. Everything is computed once per release on Chinook and stored in a Rasdaman coverage; Rasdaman returns
stored Gumbel distribution parameters and k-tables, and the SNAP API at most applies one formula (the Gumbel quantile function).

> [!IMPORTANT]
> **No Docker.** H. Yan deploys the NG-IDF app as a Docker web app, and SNAP's earlier batch work ran it in a
> container (an Apptainer image). This pipeline uses no container at all: it fetches the app's code (Python and R)
> at a pinned commit, compiles DHSVM from the app's source, and calls the app's functions directly in conda
> environments built from lock files ([Method](#method-h-yans-app-at-a-specific-commit)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/ngidf_overview_dark.svg">
  <img alt="From the NG-IDF app code to the web page: computed once per release on Chinook, served on request" src="docs/images/ngidf_overview_light.svg">
</picture>

## Where everything is

| What | Where |
|---|---|
| Curation code (all science, the pipeline, the QC package) | `github.com/ua-snap/ng-idf_curation`, branch **`main`**. New work should go on a feature branch, tested with a prefect flow run of that branch, and then merged with a pull request |
| Prefect flow (a thin driver) | `github.com/ua-snap/prefect`, branch **`ng-idf-pipeline`**, folder `ng_idf/` (not merged into `main` yet). Served from Chinook via `~/prefect` ([Running it](#running-it-the-prefect-flow)) |
| Prefect server | `https://prefect.earthmaps.io` (SNAP's production server, Prefect 2.14.13) |
| H. Yan's app | `github.com/hydro-yan/NG_IDF_AWS`, branch `feature/add_spatial_map`; SNAP's mirror `github.com/ua-snap/NG_IDF` (private), tag `app-a582a5c` |
| Data root (all inputs and outputs) | `/import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/` (`DATA_ROOT` in [`config/paths.env`](config/paths.env)), group `snap`, group-writable |
| Stage outputs | `$DATA_ROOT/stages/<stage>/<fingerprint>/` |
| Results of each flow run | `$DATA_ROOT/packages/<time>_<model>_<run name>/`: the QC package (PDF and HTML) and `rasdaman/` (coverage files, inputs tables, `wcst_import` recipes) |
| The code each flow run uses | A fresh download of this repo and of `rasdaman-audit`, made at the start of every run in `~/ngidf_flow_runs/ngidf_flow_run_<time>_<run name>/` of the SSH account. Folders older than 30 days are deleted |
| Rasdaman server | `https://zeus.snap.uaf.edu/rasdaman/ows`: coverages `ngidf_places_fit` and `ngidf_places_fit_all_landcover` ([The coverages](#the-coverages)) |
| Raw forcing archive (from H. Yan; read-only, 86 TB) | `/import/beegfs/CMIP6/arctic-cmip6/NG-IDL-Full-Forcing/whole_AK_forcing/` |
| H. Yan's own forcing files (read-only; our validation reference) | `/import/beegfs/CMIP6/arctic-cmip6/NG-IDL/` |
| Rasdaman metadata check | `github.com/ua-snap/rasdaman-audit`. The flow downloads it with this repo; manual runs use the clone set in `config/paths.env` |
| Earlier batch work by B. Torgerson | `/beegfs/SNAP/rltorgerson/Oct-NG-IDF/` (`HANDOFF_2026-11-16.md`). It ran the app in an Apptainer container (`ng-idf-wrf-cesm.sif`); this pipeline uses no container. Its forcing extraction was reused, its fitting was not |

> [!NOTE]
> **The data root is in a personal folder.** `/import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/` belongs to
> `jdpaul3`, but its group is `snap` and it is group-writable, so anyone in `snap` can run the pipeline with it.
> Moving it somewhere shared needs a group-writable folder made by `snapdata` or RCS, and more than a `mv`:
> - the 11 `extract_<dataset>` stages, the `app` stage and three environment stages link by absolute path to
>   `work/forcing_blocks/`, `app/` and `envs/` (made before the pipeline existed);
> - the conda environments and the DHSVM binary contain absolute paths, so they have to be rebuilt;
> - the `runs` and `runs_landcover` manifests list forcing files by absolute path, so a new data root reruns all
>   the model runs (about two hours of cluster time; the 30 TB forcing extraction is reused if
>   `work/forcing_blocks/` moves with it).
>
> The pipeline uses `raw/`, `stages/`, `packages/`, `work/forcing_blocks/` (71 GB), `envs/`, `app/` and
> `work/daymet_land_cache.json`; the rest is earlier work and pilots.

## Method: H. Yan's app, at a specific commit

**Every scientific choice follows H. Yan's NG-IDF app**: [`hydro-yan/NG_IDF_AWS`](https://github.com/hydro-yan/NG_IDF_AWS),
branch `feature/add_spatial_map`, commit `a582a5c` (pinned in [`config/model_versions/a582a5c.env`](config/model_versions/a582a5c.env)).
For each place and forcing dataset we run the app's own code, **without Docker or any other container**: the
`app` stage fetches the code at the pinned commit, the `dhsvm` stage compiles DHSVM from the app's source, and
each run calls the app's Python and R functions directly in the `env_ngidf` conda environment (built from
`config/environment.lock.txt`). The steps of one run:

1. `dhsvm_idf.generate_ng_idf` writes the DHSVM 3.2 configuration for the app's 3×3 point domain.
2. DHSVM 3.2, built from the app's source, simulates the full period.
3. `extract_AM.extract_AM_data` computes water-year annual maxima of 1, 3, 6, 12, 24, 48 and 72 h moving sums,
   for precipitation (`P`) and for water reaching the ground (`W_veg`, the "NG" variable).
4. `get_IDF.R` (R `lmom`) drops the first annual maximum and fits a Gumbel distribution by L-moments. It reports
   quantiles at 51 non-exceedance probabilities (0.50–0.99 by 0.01, plus 0.998), with a confidence interval
   from a 500-sample parametric bootstrap (90% at `a582a5c`; the level is read from `get_IDF.R`, but note that
   H. Yan's newer version uses 95%).
5. Values are rounded to 0.01 mm, as in the app. They are depths in mm over the duration.

How the Gumbel fit and its band work, and why three stored numbers per curve are enough, is explained in
[docs/gumbel_and_k_table.md](docs/gumbel_and_k_table.md).

Batch adaptations listed below do not change the method (these are also listed in the coverage metadata):

| Adaptation | Why |
|---|---|
| `ngidf/run_point.py` calls the app functions directly, the same path as `app.py:get_NG_IDF`, and reproduces the web form's rounding of inputs | Batch execution |
| Land cover, LAI and height come from H. Yan's Interior table where it covers the place, in the version he sent on 8 Dec 2026 (made with his final height rule; the app repository doesn't have it yet). Elsewhere they are rebuilt statewide with H. Yan's rules from the same sources (NLCD 2016, GLASS LAI 2016 V60 500 m, LANDFIRE 2016 EVH) on the same Daymet 1 km grid. Over his table the rebuild reproduces LAI exactly at every cell and heights to a median of 0.03 m. Moss (NLCD 73, 74) runs as DHSVM code 6, the code the app's Moss card sends | The shipped table covers Interior Alaska only |
| WRF/CESM station files are extracted from the NNA 4 km archive with H. Yan's conversions, including his fixes of 30 Nov (rain-bucket resets) and 8 Dec 2026 (RH from `Q2` as a mixing ratio) | The app ships forcing for one cell. **Validated against H. Yan's own station files to text precision.** Our copy of his files predates both fixes, so the check recomputes RH with his earlier formula and counts the bucket-reset hours separately |
| Daymet station files are rebuilt with H. Yan's recipe: Daymet v4 daily P/Tmax/Tmin, MetSim (MTCLIM, 3-hourly, uniform precipitation) with the 1 km cell-mean elevation, daily wind from the great-circle nearest WRF cell, Bolton RH from MetSim's specific humidity and pressure. The elevation is H. Yan's (`daymet_1km_mean_elevation.csv`) where he has the cell, elsewhere the mean of Copernicus GLO-90, the 90 m DEM he used | H. Yan's Daymet files cover Interior Alaska only. **Validated against them:** every variable to text precision at 47 of the 50 shared cells; at the other 3, T differs by up to 0.026 °C (cause unknown), and LW and RH, which MetSim computes from T, differ with it |
| The forcing cell is chosen with the app's own nearest-cell rule, applied over the full 4 km grid | Statewide coverage |
| Snow parameters: the single Alaska row of the app's table | It is the only Alaska parameter set |
| `set.seed()` per run before `get_IDF.R` | Reproducible bootstrap CI |
| `get_IDF.R`'s hard-coded `lib.loc` is dropped | Our R library location |

Questionable app behaviours we reproduce rather than correct:

- **First annual maximum dropped,** even though the series already starts on 1 October. Full-period fits
  therefore use 31 water years, and near-term fits 15.
- **Template location settings.** The DHSVM basin centre and time-zone meridian keep the app's template values.
- **Nearest-cell rule.** The forcing cell is the nearest by unscaled degrees of latitude and longitude.
- **Daymet durations.** Daymet runs report only the 24, 48 and 72 h durations.

## The pipeline

[`ngidf/pipeline.py`](ngidf/pipeline.py) runs the work as 37 **stages**. Each stage writes into
`$DATA_ROOT/stages/<stage>/<fingerprint>/` (its `out/`, `logs/`, `job.env`, `stage.json` and `report.json`). The
**fingerprint** is a hash of exactly what the stage reads: its code files, the content of its inputs, its
parameters and its environment. A stage whose fingerprint already has a passing report is reused, not run
again, and nothing is ever overwritten: a change makes a new directory.

The chart shows the stages in the order they run: on the left what each reads, from outside the pipeline (paths)
and from the stages above it ("from above"), and on the right what it writes. `raw/` is `$DATA_ROOT/raw/` (each
raw folder has a `SHA256SUMS`), and `out/` is the stage's own `$DATA_ROOT/stages/<stage>/<fingerprint>/out/`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/ngidf_pipeline_dark.svg">
  <img alt="The pipeline stages in the order they run, with what each reads and writes" src="docs/images/ngidf_pipeline_light.svg">
</picture>

| Stage | What it does | Job script |
|---|---|---|
| `env_ngidf`, `env_msim`, `env_geo`, `env_report` | Build the conda environments (runs, MetSim, rasters, report) from the exact package lists in `config/*.lock.txt` | `scripts/setup/create_env.sh` |
| `app` | Download H. Yan's app code (Python and R, no Docker) at the pinned commit, check the hash, and read the method settings (distribution, CI level, bootstrap size, model output columns) from the code | `scripts/setup/fetch_app.sh`, `ngidf/appinfo.py` |
| `inputs` | Check every downloaded source file against the SHA-256 checksums recorded at download; list the read-only forcing archive | `slurm/stages/inputs.sbatch` |
| `places` | For each place, pick the 1 km defaults cell and the forcing cells with the app's own nearest-cell rules | `slurm/stages/places.sbatch` |
| `defaults` | Give each place the land cover, LAI and canopy height the app would fill in | `slurm/stages/defaults.sbatch` |
| `extract_<dataset>` (11) | Read the WRF/CESM 4 km archive (about 30 TB in all) once and keep the raw values of the forcing cells, one file per year. If `FORCING_BLOCKS_SEED` (`config/paths.env`) already holds them for the current cells, link them instead | `slurm/stages/forcing_block.sbatch` |
| `forcing_<dataset>` (11) | Convert the raw values to hourly station files with H. Yan's unit conversions; compare with H. Yan's files line by line. A conversion change reruns only these | `slurm/stages/forcing_assemble.sbatch` |
| `forcing_Daymet` | Rebuild H. Yan's 3-hourly Daymet station files (Daymet, MetSim with the cell-mean elevation, daily WRF wind); compare with H. Yan's files | `slurm/stages/daymet_elevation.sbatch`, `daymet_wind.sbatch`, `daymet_run.sbatch` |
| `dhsvm` | Compile DHSVM from H. Yan's source with H. Yan's makefile (the shipped binary is a Cray build that doesn't run on Chinook) | `slurm/stages/dhsvm.sbatch` |
| `reference` | Run 5 Interior places on H. Yan's own forcing and defaults, so only our wrapper and build differ from the app. Production runs start only if it passes | `slurm/stages/reference.sbatch` |
| `runs` | Run the app for every place and dataset: DHSVM, annual maxima, Gumbel fit and bootstrap CI | `slurm/stages/runs.sbatch` |
| `runs_landcover` | Run the places again with alternate land covers ([`ngidf/landcover.py`](ngidf/landcover.py)) | `slurm/stages/runs.sbatch` |
| `coverage` | Assemble the three netCDF coverages and their recipes; check that the fit reproduces the curves; run SNAP's Rasdaman metadata check | `slurm/stages/coverage.sbatch` |
| `qa` | Check every run against H. Yan's code and every fitted curve; compare with a baseline release if one is set; write the HTML report | `slurm/stages/qa.sbatch` |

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
$P adopt --stage extract_WRF_historical --source <dir> --note "..."   # reuse outputs made before the pipeline
$P package --out-dir <dir> --python <python with weasyprint>   # build a QC package (PDF and HTML)
$P release --name <name>                               # optional: record a release once every stage passed
```

Every command prints one JSON document on stdout, which the Prefect flow parses. Model version and data root
can be overridden with `--model-version` and `--data-root` (or `MODEL_VERSION` / `DATA_ROOT`).

## Running it: the Prefect flow

In production the pipeline is run by the Prefect flow (`ua-snap/prefect`, branch `ng-idf-pipeline`,
`ng_idf/`). The Prefect server only records deployments, runs and artifacts; the flow itself runs inside the
process that **serves** it, so that process must be up whenever you start a run. It is recommended that the flow 
is started in a tmux or screen session on Chinook, which keeps it going if SSH connection is dropped.
Each flow run downloads fresh copies of this repo (the branch you name) and of `rasdaman-audit`. 
The flow's own README (`ng_idf/README.md` in the prefect repo) lists every parameter and artifact.

### One-time setup

1. **An SSH key the flow can use.** The flow logs in to `chinook04` over SSH, even though it already runs
   there. It needs an RSA private key without a passphrase whose public key is in your `~/.ssh/authorized_keys`.
2. **A Prefect environment** matching the server (2.14.13). Two pins are required, since newer `griffe` and `pydantic` break Prefect 2.14:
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
ssh <username>@chinook04.rcs.alaska.edu
tmux new -s ngidf
conda activate prefect2
cd ~/prefect
git pull
export PYTHONPATH=$PWD
python ng_idf/ngidf_pipeline.py
```


### Each run

On `https://prefect.earthmaps.io`, go to **Deployments → ng-idf-pipeline → Run → Custom run**. Name the run (the
name goes on the PDF cover and into the package folder name) and set:

| Parameter | Value |
|---|---|
| `branch_name` | `main` (the default), or a feature branch to test it. It names a branch of **this** repo, not the prefect repo |
| `stop_before` | Optional: for example `runs`, to look at the reference runs before spending the ~6,700 production runs |
| `retry_failed` | Optional: run failed stages again (the failed attempt is moved aside, not deleted) |

The SSH account and key default to `jdpaul3` and `/home/jdpaul3/.ssh/id_rsa_new`. Leave the other parameters at
their defaults unless you need them. 

Don't switch the SSH account while a flow run still has jobs in the Slurm queue: the flow finds its jobs with
`squeue -u <account>`, so a run under another account would take the queued jobs for finished.

### What a run does and how long it takes

The flow downloads fresh copies of the code, asks the pipeline for its plan, submits every stage that is ready
to Slurm (independent stages, such as the forcing datasets, side by side), waits, runs each stage's checks,
and repeats until nothing more can run. Then it builds the QC package. Every stage gets a Prefect artifact with
its checks, whether it ran or was reused, so each flow run is a complete record.

- Unchanged stages are reused in seconds.
- A full rerun of the ~6,700 production runs takes about an hour on 8 nodes when the queue is quiet.
- `runs_landcover` takes about 20 minutes for the 5 test places (540 runs on one node). For all places
  (~60,000 runs) it would take about 550 CPU-hours, in array tasks of 800 runs.
- Places, coverage and QA take a few minutes each. The raw forcing extraction (`extract_<dataset>`) reads about
  30 TB and is almost never rerun; converting it to station files (`forcing_<dataset>`) takes minutes per dataset.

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
| `ngidf_qc_<model>_<time>.pdf` and `.html` | The **QC package**: what the run is, what ran, every check with its result, known issues, inputs, the method read from H. Yan's code, provenance. Written for H. Yan and colleagues |
| `rasdaman/ngidf_places.nc`, `ngidf_places_am.nc`, `ngidf_places_fit.nc` | The three coverages ([The coverages](#the-coverages)) |
| `rasdaman/ngidf_places_inputs.csv` | Per place: forcing cells, default land cover, LAI, height, and whether they came from H. Yan's table |
| `rasdaman/ngidf_places_landcover_inputs.csv` | Per place and land cover: DHSVM class, LAI, height, `site` (the place's default land cover) or `stand-in`, and whether it has curves |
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

Editing the Markdown files or `build.py` reruns nothing; changing a stage's checks reruns QA only. A stage that
is reused keeps the report it was finalized with: to apply a changed check to it, run
`pipeline.py finalize --stage <name>` once (no flow run in progress). A flow run uses the text only after it is
committed and pushed. To preview a PDF from your working tree:

```
python3 -I ngidf/pipeline.py package --out-dir ~/tmp/pkg --python /import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/envs/report_pdf/bin/python
```

**Ingestion into Rasdaman** is a separate, manual step on the Rasdaman server, with the recipes in `rasdaman/`.
The recipes expect each file under `/opt/rasdaman-storage/coverage_data/<coverage>/`. The coverage ID comes from
the recipe's `input.coverage_id`; the current release is served as `ngidf_places_fit_all_landcover`, next to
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
| `ngidf_places_fit_all_landcover` | Flow run `epsilon5-lerishi`, 2026-12-14 (ingested 2026-12-15) | `location × land_cover × dataset × variable × duration`: **the current release** |
| `ngidf_places_fit` | Flow run `omega-sakurai-r`, 2026-11-24 | `location × dataset × variable × duration` (before the land-cover axis): an older release, each place at its default land cover, kept for comparison |

The other two coverages are delivered with every run but not ingested. These are used for testing to ensure that 
the lightweight storage of Gumbel parameters and k-tables in the "fit" coverages match the heavier weight storage of all CI values in the
other coverages (see below).

How to request and use the coverages,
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
each place's **default land cover**: the cover the `defaults` stage gives the place (H. Yan's table where it
covers the place, otherwise the most common NLCD 2016 class in its 1 km cell). That entry is the place as it is,
with the LAI and canopy height of its cell, and it is what the
releases before the land-cover axis held. Any other index is the same place run with a different cover. Entries
that weren't run are nodata. Precipitation (`P`) is the same for every cover; only NG changes. The inputs of every
entry are in `ngidf_places_landcover_inputs.csv`. (A per-place lookup in the metadata is fine for 565 places;
Phase 2 will need its own design.)

**Provisional, and only 5 places so far.** H. Yan's answer (8 Dec 2026) is one regional set of values per class
(overstory and understory height, maximum LAI and monthly LAI ratios of each layer, with tables for Interior
Alaska), but the app can't take those yet. Until that is settled the other covers use a stand-in
([`ngidf/landcover.py`](ngidf/landcover.py)): the median LAI and height of that class in H. Yan's Interior table,
LAI and height 0 for Open, and the Grass values for Moss, which runs as DHSVM class 6 as the app's Moss card does. The live app keeps the cell's own LAI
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

### Later phases (TBD)

| Phase | What | Fit coverage dimensions |
|---|---|---|
| 1B | The same places, run once per land cover. The coverages already have this axis; it waits on the values for a changed cover (H. Yan's regional tables), then `SCOPE = 'all'`. Whether unrealistic combinations are nodata is still to decide (H. Yan leaves it to the users) | `location: 565, land_cover: 10, dataset: 24, variable: 2, duration: 7` |
| 2A | Every 1 km cell in Alaska, with its default land cover (Alaska Albers grid) | `y: 2035, x: 3727, dataset: 24, variable: 2, duration: 7` |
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

### Give the land-cover scenarios H. Yan's rule

When the values for a changed cover are settled (H. Yan's regional tables, once the app takes them): put the rule in
[`ngidf/landcover.py`](ngidf/landcover.py) (`scenario_values`, and `plausible` for combinations that make no
sense), set `SCOPE = 'all'`, update the land-cover entry in `known_issues.md`, and run the flow. Only
`runs_landcover`, `coverage` and `qa` rerun (about 550 CPU-hours for `runs_landcover`). Then re-ingest the fit
coverage.

### A new model version

When H. Yan updates the app (the soil-temperature DHSVM is expected by the end of 2026):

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
forcing (about 30 TB of reads) is reused. (The soil-temperature version needs 30 spin-up years in front of each
forcing series; if that is done in the forcing stages, only `forcing_<dataset>` reruns, not `extract_<dataset>`.) The app stage reports what changed in H. Yan's code, including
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
| The two diagrams in this README (light and dark SVG; edit the text lists at the top of the script) | `python3 -I scripts/reports/readme_diagrams.py` |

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
                    scripts used to reverse-engineer H. Yan's rules
scripts/daymet/     Daymet pixel download and MetSim probes
scripts/tests/      reference_runs.py (H. Yan's own inputs), sensitivity_defaults.py
scripts/reports/    coverage_report.py, gumbel_guide_figures.py, coverage_fit_figure.py, readme_diagrams.py
                    (documentation)
slurm/stages/       one job script per pipeline stage; slurm/*.sbatch are research jobs outside the pipeline
recipes/            wcst_import recipes for the three coverages
docs/               guides, the coverage report and their figures
```

Large data lives outside the repo, in `DATA_ROOT`:

| Directory | Contents |
|---|---|
| `raw/` | Downloaded inputs (place list, NLCD, GLASS LAI, LANDFIRE EVH, Copernicus GLO-90 DEM tiles, Daymet pixels) and H. Yan's data files of 8 Dec 2026 (`raw/hyan_20261208/`), each with `SHA256SUMS` |
| `stages/<stage>/<fingerprint>/` | Pipeline stage outputs: `out/`, `logs/`, `job.env`, `stage.json`, `report.json`. A retired attempt is moved aside next to it |
| `packages/<time>_<model>_<run name>/` | One per flow run: the QC package and `rasdaman/` |
| `releases/<name>/` | Only from `pipeline.py release` (flow parameter `release_name`); none so far |
| `envs/`, `app/`, `work/`, `runs/`, `output/`, `runs_pilot/` | From before the pipeline (2026-11-17) and the pilots; some were adopted by stages |

## Status, history and open items

_As of 2026-12-15._

### Where things stand

- **Phase 1A and 1B are on `main`** (pull requests #2, #3; documentation #4; H. Yan's 8 Dec answers #5). Flow
  run `epsilon5-lerishi` (2026-12-14; the `land_cover` axis, other covers at the 5 reference places) is on Zeus
  as `ngidf_places_fit_all_landcover`, the current release. The older release `omega-sakurai-r` (2026-11-24)
  stays on Zeus as `ngidf_places_fit` for comparison.
- **H. Yan's answers of 8 Dec 2026** (pull request #5) apply H. Yan's answers of 8 Dec 2026: his final height rule and his new
  defaults table; his LAI tile-edge rule; RH from `Q2` as a mixing ratio (his fix); Daymet with his cell-mean
  elevation (GLO-90 outside his file), his great-circle wind cell and his RH formula; and the raw WRF/CESM
  extraction split into its own `extract_<dataset>` stages, seeded from the existing blocks, so the fixes don't
  read the 30 TB archive again. Flow run `epsilon5-lerishi` (2026-12-14) passed: 6,661 of 6,709 runs (the 48
  failures are the 4 wetland places below 0.775 m, in all 12 datasets); precipitation curves identical to
  `theta-adib-y`; water-to-ground 100-year depths change by a median of −0.07% (most within ±1%, up to 20% at
  wetland places with the new tree height).
- **Prefect flow:** branch `ng-idf-pipeline`, pushed. It is merged into the prefect repo's `main` once someone
  other than its author has run the whole flow. Served from tmux as `jdpaul3` on chinook04.
- All results are **provisional** until H. Yan's soil-temperature DHSVM is out and run.

Effects of these changes on the inputs: 56 places change canopy height (wetland places now take the tree height;
places in H. Yan's table take his new heights) and no place changes land cover; wetland places below DHSVM's
0.775 m limit drop from 15 to 4 (the treeless ones: Kiwalik, Kongiganak, Nakeen, Newtok); WRF/CESM RH drops by
about 0.2–0.3 points on average (at most about 2).

Tests show that LAI ±0.1 and height ±2 m move the 100-year NG values by at most 1.5% and leave precipitation
curves unchanged.

### History

- **2026-11-16:** start, from B. Torgerson's batch work (its forcing extraction reused, its fitting not).
- **2026-11-16 to 11-24: Phase 1 built end to end.** Place table with the app's own cell rules; forcing for all
  12 datasets (WRF/CESM extracted from the 86 TB archive, matching H. Yan's files to the last printed digit;
  Daymet rebuilt with MetSim); defaults following H. Yan's rules (answers of 18 Nov 2026); ~6,700 model runs
  with the app's code; coverage files and Rasdaman recipes; the fingerprinted pipeline and the Prefect flow, with
  a QC package for H. Yan and colleagues.
- **Findings raised with H. Yan:** short wetland canopies stop DHSVM; H. Yan's WRF/CESM script zeroes very wet
  hours on rain-bucket resets (fixed by H. Yan on 2026-11-30, the same formula as ours); RH computed from `Q2`
  with the specific-humidity formula although `Q2` is a mixing ratio (fixed by H. Yan on 2026-12-08).
- **2026-11-23:** first draft release, `nu5-lhun-expanse` (two coverages).
- **2026-11-24:** curves stored as their fit (`ngidf_places_fit`), release `omega-sakurai-r`; the flow stops
  after 15 failed Slurm queue checks instead of waiting forever.
- **2026-11-30 to 12-01:** Phase 1B: the `land_cover` axis, the `runs_landcover` stage and a stand-in LAI and
  height rule, tested at the 5 reference places; the flow downloads fresh code at the start of every run and is
  served from tmux.
- **2026-12-08:** H. Yan answered the follow-up email: final height rule and new defaults table, LAI details,
  the humidity fix, the elevation file, Interior tables of values for changed land covers, the spin-up of the
  soil-temperature DHSVM, and his view on anchoring (apply the NG change to the Daymet NG-IDF, not to Atlas 14).
  Applied on branch `hyan-dec08-updates` (2026-12-14).
- **Pilots (not in production):** running all land within 5 km of a town, and anchoring NG to an observed
  baseline.

### Open items

**Waiting on H. Yan**

- Values for a changed land cover in the app (his regional tables need per-layer LAI and understory values the
  app doesn't take yet), and values for regions outside the Interior
  ([the task](#give-the-land-cover-scenarios-h-yans-rule)).
- Wetland canopies below 0.775 m: his fix (run them without an overstory) is to come; until then those places
  are nodata.
- Moss as a class of its own in the app.
- The soil-temperature DHSVM (end of 2026): add a model version, rerun everything, compare with the first draft.
  Not yet answered: whether the `Pixel.CENTER` columns or the Alaska snow parameters change.
- Reference outputs from H. Yan's app (after the model and parameters are final): the reference stage compares
  them value by value (only that stage reruns).

**Ours**

- The SNAP API endpoint for NG-IDF: read the fit coverage, compute depth and band with the formulas and k table in
  its metadata, and serve JSON for the web page's plotly charts and a CSV download
  ([docs/using_the_coverages.md](docs/using_the_coverages.md)).
- Decide whether to ingest `ngidf_places` and `ngidf_places_am` as well.
- Merge `ng-idf-pipeline` into the prefect repo's `main` once someone other than its author has run the whole
  flow.
- Compare our WRF/CESM station files with H. Yan's regenerated ones (on NERSC) once we have a copy.
- Open questions: running the land around each town (zones; H. Yan suggests showing the zone's range and land
  cover, and a regional mean along rivers), anchoring (H. Yan: apply the NG change to the Daymet NG-IDF, with
  his "exploratory, not for design" caveat), the Phase 2 wall-to-wall design (1 km; about 18 M DHSVM runs for 2A).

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
| Default land cover | The land cover a place is run with in `runs`, from the `defaults` stage; the `current_land_cover` attribute points to it. The other land covers are scenarios (`runs_landcover`) |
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
| The QC package of each flow run (`packages/`) | Every check of a run, known issues, inputs, method and provenance, for H. Yan and colleagues |
| `ng_idf/README.md` in `ua-snap/prefect` (branch `ng-idf-pipeline`) | The flow: parameters, artifacts, serving |
