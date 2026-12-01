# NG-IDF curation: handoff

_Started 2026-11-23. Living document: update it as the work moves on. Covers the work from 2026-11-16 on._

## 1. What this project does

We precompute **NG-IDF curves** (next-generation intensity-duration-frequency: rain plus snowmelt reaching the ground) and precipitation-IDF curves for the **565 Alaska places** in the SNAP API (`https://earthmaps.io/places/communities`, `region == "Alaska"`). The results are Rasdaman coverages, so the SNAP data API can return a place's curves as numbers.

- **Phase 1 (now):** the 565 places, 12 climate datasets each (Daymet historical, WRF historical/medium/high, CESM2-LE historical and future members LE2/4/7/9), plus CESM near-term windows and ensemble means.
- **Phase 2 (later):** a wall-to-wall 4 km grid.

**Guiding rule: we copy the author's method exactly.** Every scientific choice follows H. Yan's NG-IDF app (PNNL; `hydro-yan/NG_IDF_AWS`, branch `feature/add_spatial_map`, pinned commit `a582a5c`). We call the app's own code (DHSVM, `extract_AM.py`, `get_IDF.R`) and change only what batch running needs. Each change is listed in the README and in the coverage metadata.

## 2. Where everything is

| What | Where |
|---|---|
| Curation code (all science, the pipeline, the QC package) | `github.com/ua-snap/ng-idf_curation`, branch **`main`**. New work is done on a feature branch and merged with a pull request after a flow run passes |
| Prefect flow (thin driver) | `github.com/ua-snap/prefect`, branch **`ng-idf-pipeline`**, folder `ng_idf/` (not merged to `main` yet). Served from a tmux session (`ngidf`) on `chinook04` as `jdpaul3`, from `~/prefect` (section 6) |
| The author's app, SNAP mirror | `github.com/ua-snap/NG_IDF` (private), tag `app-a582a5c` |
| Data root (all inputs and outputs) | `/import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/` |
| The code each flow run uses | A fresh download of the curation repo and `rasdaman-audit`, made by the flow at the start of every run in `~/ngidf_flow_runs/ngidf_flow_run_<time>_<run name>/` of the account the flow logs in as (parameter `working_directory`). Folders older than 30 days are deleted |
| Results of each flow run | `$DATA_ROOT/packages/<time>_<model>_<flow run>/`: the QC package (PDF and HTML) and `rasdaman/` (coverage files, inputs table, `wcst_import` recipes) |
| Stage outputs | `$DATA_ROOT/stages/<stage>/<fingerprint>/` |
| Prefect server | `https://prefect.earthmaps.io` (SNAP's production server, Prefect 2.14.13) |
| Raw forcing archive (read-only, 86 TB) | `/import/beegfs/CMIP6/arctic-cmip6/NG-IDL-Full-Forcing/whole_AK_forcing/` |
| The author's own forcing files (read-only; our validation reference) | `/import/beegfs/CMIP6/arctic-cmip6/NG-IDL/` |
| Rasdaman metadata check | `github.com/ua-snap/rasdaman-audit`. The flow downloads it with the curation repo; manual runs use the clone set in `config/paths.env` |
| Earlier batch work by B. Torgerson | `/beegfs/SNAP/rltorgerson/Oct-NG-IDF/` (`HANDOFF_2026-11-16.md`); forcing extraction ideas reused, fitting not used |

## 3. Work so far (2026-11-16 to 2026-11-24)

- **Phase 1 built end to end:** place table with the app's own cell rules, forcing for all 12 datasets (WRF/CESM extracted from the 86 TB archive and matching the author's files to the last printed digit; Daymet rebuilt with MetSim), defaults, ~6,700 model runs with the app's code, coverage files and Rasdaman recipes.
- **Defaults follow H. Yan's rules** (his answers of 18 Nov 2026). LAI reproduces his table exactly at 98% of cells; land cover agrees at 97.8%; heights use his new rule and are provisional until he republishes his table.
- **Pipeline with a Prefect flow:** every stage is fingerprinted, so unchanged stages are reused and nothing is overwritten. Each run ends with a QC package (PDF) for H. Yan and colleagues and a `rasdaman/` delivery folder.
- **Findings raised with the author:** short wetland canopies stop DHSVM (15 of our 34 wetland places; 3,253 of the 4,509 wetland cells in his own table under his new height rule); his WRF/CESM script zeroes very wet hours on rain-bucket resets.
- **Pilots (not in production):** running all land within 5 km of a town, and anchoring NG to an observed baseline. Both open.
- **Curves stored as their fit (2026-11-24):** every curve is a 2-parameter Gumbel, so it is fully set by ξ, α and the number of years fitted. A third coverage, `ngidf_places_fit`, stores those, with the formulas and CI table in its metadata (section 5).
- **Flow robustness (2026-11-24):** the flow now stops after 15 failed Slurm queue checks in a row (about 30 minutes) instead of waiting forever; a rerun picks up the running jobs.
- Earlier batch work by B. Torgerson (2026-11-16) supplied the forcing-extraction approach; its fitting step differs from the app's and is not used.

## 4. State right now

- Code:
  - Curation: Phase 1A is on `main`, merged from the branch `prefect-flow` (pull request #2).
  - Phase 1B (the land-cover axis, section 5) is on the feature branch `add_landcovers` until a flow run of it passes; then it is merged into `main`.
  - Prefect: `ng-idf-pipeline`, pushed. It is merged into `main` once someone other than its author has run the whole flow.
- Serving: from a tmux session as `jdpaul3` on chinook04 (section 6). PM2 as `snapdata`, the way SNAP's other flows run, was considered on 2026-12-01 but needs a login as `snapdata`; the PM2 config is in prefect commit `8c131d7` if that becomes possible.
- **Latest release: flow run `omega-sakurai-r`** (2026-11-24, curation commit `214e001`): all stages pass, with the known warnings in section 4 of its PDF. Package and Rasdaman delivery folder (three coverages, three recipes): `/import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/packages/20261124_1405_a582a5c_omega-sakurai-r/`. Its `ngidf_places_fit` is ingested into Rasdaman and works; the other two are not ingested.
- Previous release: the first draft (`nu5-lhun-expanse`, 2026-11-23, two coverages); its package is still in `packages/`.
- The data root is shared with the `snap` group (set 2026-11-24): it is group-writable. Since 2026-12-01 the flow downloads its own copies of the code at the start of each run, so the old shared clone `/import/beegfs/SNAP/jdpaul3/ng-idf_curation` is no longer used.
- All results are **provisional** until H. Yan's soil-temperature DHSVM is out and run.
- The follow-up email to H. Yan was sent on 2026-11-24 (it includes a request for reference runs from his app at 5 points). Waiting for his reply.

## 5. Coverage structure

The product is a set of Rasdaman coverages that the SNAP API serves to the web page. Every curve in them is the result of the NG-IDF app's method (DHSVM, annual maxima, Gumbel fit), run once per release on Chinook. Nothing runs when a user asks for a curve: Rasdaman returns stored numbers, and the SNAP API at most applies one formula.

### Phase 1 (in development): places, by land cover

Each of the 565 SNAP API places is run with the land cover, LAI and canopy height of its own 1 km cell (Phase 1A). The same place can also be run with each of the other land covers of the app's Point Mode, to show how the curves change after fire, clearing or development (Phase 1B). Three coverages, all indexed by place and land cover:

| Coverage | Holds | Per curve | Used for |
|---|---|---|---|
| `ngidf_places_fit` | Gumbel fit: `xi`, `alpha`, `n_fit` | 3 values | Plot and CSV: the SNAP API computes the curve and its band |
| `ngidf_places` | depth, CI and ensemble range at 51 return periods (2 to 100, and 500 years) | 255 values | Direct lookup; the reference the fit is checked against |
| `ngidf_places_am` | annual maxima: depth, water year, peak date, mechanism, used in fit | 33 years × 5 values | Bar chart of the yearly maxima behind each full-period curve |

`ngidf_places_fit` as xarray shows it (test build of 2026-11-30, with the land-cover axis):

```
>>> xr.open_dataset("ngidf_places_fit.nc", mask_and_scale=False)
<xarray.Dataset> Size: 19MB
Dimensions:     (location: 565, land_cover: 10, dataset: 24, variable: 2, duration: 7)
Coordinates:
  * location    (location) int32 2kB 0 1 2 3 4 5 6 ... 559 560 561 562 563 564
  * land_cover  (land_cover) int32 40B 0 1 2 3 4 5 6 7 8 9
  * dataset     (dataset) int32 96B 0 1 2 3 4 5 6 7 ... 16 17 18 19 20 21 22 23
  * variable    (variable) int32 8B 0 1
  * duration    (duration) int32 28B 0 1 2 3 4 5 6
Data variables:
    xi          (location, land_cover, dataset, variable, duration) float32 8MB ...
    alpha       (location, land_cover, dataset, variable, duration) float32 8MB ...
    n_fit       (location, land_cover, dataset, variable, duration) int16 4MB ...
Attributes: (12/22)
    title:                        Gumbel fits behind the NG-IDF and precipitation IDF curves for ...
    fit_method:                   xi and alpha are the L-moment Gumbel fit (lmom samlmu and pelgu...
    curve_formula:                depth_mm(p) = xi - alpha * ln(-ln(p)), where p = 1 - 1/T is the...
    ci_formula:                   ci_lower(p) = xi + alpha * k_lower[n_fit](p) and ci_upper(p) = ...
    ensemble_rows:                Rows named *_ensemble_mean*: xi and alpha are the means of the ...
    ci_k_table:                   {"ci_level_percent": 9, "quantiles": [0.05, 0.95], "probabiliti...
    ...                           ...
    processing_code:              github.com/ua-snap ng-idf_curation commit 7880d60e7d39d59e104a1...
    places_source:                SNAP API, https://earthmaps.io/places/communities, region Alask...
    nodata_locations:             All entries are nodata for AK357 Shemya Station, AK441 Eareckso...
    units:                        mm (depth over the duration); inches = mm / 25.4
    creator:                      Scenarios Network for Alaska and Arctic Planning (SNAP), Univer...
    date_created:                 2026-11-30
```

Index labels are in each axis's `encoding` attribute: `land_cover` 0 open, 1 evergreen, 2 deciduous, 3 mixed, 4 crop, 5 grass, 6 shrub, 7 pasture, 8 wetland, 9 moss; `dataset` 0 Daymet_historical, 1–3 WRF historical / medium / high, 4–11 the 8 CESM members (full period), 12–19 the same 8 near-term, 20–23 CESM ensemble means; `variable` 0 P (precipitation), 1 W_veg (NG); `duration` 1, 3, 6, 12, 24, 48, 72 h. Daymet is daily, so its 1 to 12 h entries are nodata.

**From 3 numbers to a curve.** The app fits a 2-parameter Gumbel distribution to each series of annual maxima. That fit is ξ (location, mm) and α (scale, mm), and the whole curve follows from them:

- depth(T) = ξ − α · ln(−ln(1 − 1/T)), for a return period of T years
- 90% band = ξ + α · k(T, n_fit), with k from the table in the `ci_k_table` attribute

The app gets its band by drawing 500 samples from the fitted curve and refitting each one, so the band depends only on ξ, α and the number of years fitted (n_fit: 31 full period, 15 near-term). The k table is that band computed once from a million draws. Ensemble rows hold the mean ξ and α of the 4 members, which gives the app's ensemble mean curve exactly; they have no band, and the member range is the min and max of the 4 member curves. The formulas, the k table and the measured agreement with `ngidf_places` are in the file's attributes, so the SNAP API reads them from the coverage instead of keeping its own copy. The coverage stage fails if any depth or ensemble range rebuilt this way is more than 0.01 mm from `ngidf_places` (the release: 0.0051 mm at most, over 178,438 curves).

**Which land-cover index to read.** The global attribute `current_land_cover` (a Python-literal dict, location index → land-cover index) gives each place's own cover: that entry is the place as it is, with its own LAI and canopy height, and it is what the earlier releases held. Any other index is the same place with its land cover changed. Entries that weren't run are nodata. Precipitation (`P`) is the same for every cover; only NG changes. The inputs of every entry (DHSVM class, LAI, height, `site` or `stand-in`, and whether it has curves) are in `ngidf_places_landcover_inputs.csv`.

**Provisional, and only 5 places so far.** H. Yan hasn't yet said which LAI and canopy height go with a changed cover. Until he does, the other covers use a stand-in (`ngidf/landcover.py`): the median LAI and height of that class in his Interior table, LAI and height 0 for Open, and the Grass values for Moss, which runs as DHSVM class 6 as the app's Moss card does. The live app keeps the cell's own LAI and height when you pick another cover, which can't serve here: half the places are Open (LAI 0, height 0). While the rule is a stand-in, the other covers are run only for the 5 reference places (`SCOPE = 'reference'` in `ngidf/landcover.py`; 540 runs). Switching to `'all'` runs about 60,000.

**The layout changed on 2026-11-30.** Releases up to `omega-sakurai-r` have no `land_cover` axis. A coverage ingested from them must be deleted and ingested again from a newer release, and an API reading it must add the `land_cover` index: `current_land_cover[location]` gives what the old layout held.

![Fairbanks, Daymet, NG-IDF 24 h: curve and 90% band computed from xi, alpha and n_fit](docs/images/coverage_fit_curve.png)

The image is drawn from the coverage by `scripts/reports/coverage_fit_figure.py`, the same way the SNAP API would compute it.

### Later phases (to be decided)

| Phase | What | Fit coverage dimensions |
|---|---|---|
| 1B | The same places, run once per land cover. The coverages already have this axis; it waits on H. Yan's LAI and height rule, then `SCOPE = 'all'`. Unrealistic combinations are nodata | `location: 565, land_cover: 10, dataset: 24, variable: 2, duration: 7` |
| 2A | Every 1 km cell in Alaska, with its own land cover (Alaska Albers grid) | `y: 2035, x: 3727, dataset: 24, variable: 2, duration: 7` |
| 2B | Every 1 km cell, run once per land cover | `y: 2035, x: 3727, land_cover: 10, dataset: 24, variable: 2, duration: 7` |

The 10 land covers are the app's classes: Open, Evergreen, Deciduous, Mixed, Crop, Grass, Shrub, Pasture, Wetland, Moss. The 1 km grid is the extent of NLCD 2016 Alaska, 3,727 × 2,035 cells.

### Sizes on disk (uncompressed)

Rasdaman coverages are rectangular, and nodata cells (ocean, places without a curve, unrealistic land covers) take the same space as data.

| Phase | Shape | Fit coverage | 51-point coverage | Annual maxima |
|---|---|---|---|---|
| 1A | 565 places | 1.9 MB | 194 MB | 44 MB |
| 1B | 565 places × 10 land covers | 19 MB | 1.9 GB | 0.44 GB |
| 2A | 7.6 M grid cells | 25 GB | 2.6 TB | 0.59 TB |
| 2B | 7.6 M grid cells × 10 land covers | 255 GB | 26 TB | 5.9 TB |

Per place or cell: 3.4 kB (fit), 343 kB (51-point), 78 kB (annual maxima). Precipitation (P) doesn't depend on land cover, so the land-cover coverages could store P once and repeat only NG.

A one-page version of this section: https://claude.ai/artifact/CfjChJghKaQ3F4aRMgNwzG (ask Josh for access).

## 6. How to run the pipeline

The flow is served from a tmux session on `chinook04`, as `jdpaul3`. The Prefect server, `https://prefect.earthmaps.io`, only records deployments, runs and artifacts; the flow itself runs inside the serving process, so that process must be up whenever you start a run. tmux keeps it going after you log out and close the laptop. Details are in the prefect repo's `ng_idf/README.md`, section "Serve from tmux".

### One-time setup

1. **SSH key the flow can use.** The flow logs in to `chinook04` over SSH, even though it already runs there. It needs an RSA private key without a passphrase whose public key is in your `~/.ssh/authorized_keys`. Josh's is `~/.ssh/id_rsa_new` (the flow's default); his `~/.ssh/id_rsa` is **not** authorized.
2. **Prefect environment** matching the server (Prefect 2.14.13). The two pins are required: newer `griffe` and `pydantic` break Prefect 2.14.
   ```
   conda create -y -n prefect2 -c conda-forge python=3.11 prefect=2.14.13 paramiko "griffe<1.0" "pydantic<2.11"
   ```
3. **Prefect repo** on the `ng-idf-pipeline` branch, and SNAP's server address (stored in `~/.prefect/profiles.toml`):
   ```
   git clone --branch ng-idf-pipeline https://github.com/ua-snap/prefect.git ~/prefect
   conda activate prefect2
   prefect config set PREFECT_API_URL=https://prefect.earthmaps.io/api
   ```

No git settings are needed: every flow run downloads fresh copies of the code into `~/ngidf_flow_runs/` of the account it logs in as.

**If you are not `jdpaul3`.** The data root belongs to `jdpaul3` and is shared with the `snap` group: it is group-writable, and the pipeline keeps new files that way. Any member of `snap` can serve and run the flow with the setup above. Set `ssh_username` and `ssh_private_key_path` to yours when you start a run. Only if the app stage reruns (a new model version) do you also need a GitHub credential that can read the private `ua-snap/NG_IDF`.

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

When it says the flow `ng-idf-pipeline` is being served, **detach with Ctrl-b, then d**, log out, and close the laptop. Only one process may serve the deployment at a time.

### Each run

On the web page, go to **Deployments → ng-idf-pipeline → Run → Custom run**. Name the run (the name appears on the PDF cover) and set:

| Parameter | Value |
|---|---|
| `branch_name` | `main` (the default), or a feature branch to test it, such as `add_landcovers`. It names a branch of the **curation** repo, not the prefect repo |

The SSH account and key default to `jdpaul3` and `/home/jdpaul3/.ssh/id_rsa_new`. Leave the other parameters at their defaults unless you need them (see the table in `ng_idf/README.md`). Or start it from a second tmux window (Ctrl-b, then c):
```
conda activate prefect2
prefect deployment run 'ng-idf-pipeline/ng-idf-pipeline' --param branch_name=main
```

Don't switch the SSH account while a flow run still has jobs in the Slurm queue. The flow finds its jobs with `squeue -u <account>`, so a run under another account would take the queued jobs for finished.

### Coming back, and when the flow's code changes

```
ssh jdpaul3@chinook04.rcs.alaska.edu
tmux attach -t ngidf
```
The tmux session exists on `chinook04` only, so log in to that node by name.

After a push to the prefect repo's `ng-idf-pipeline` branch: Ctrl-c in the tmux session, then `git pull` and `python ng_idf/ngidf_pipeline.py` again. Do this only when no flow run is in progress. Stopping the serve process stops a running flow; its Slurm jobs keep going, and a new run with the same parameters picks them up. Changes to the curation repo need no restart.

### What a run does and how long it takes

The flow downloads fresh copies of the curation repo and `rasdaman-audit`, plans which stages need to run, submits them to Slurm, waits, checks each stage's results, and finally builds the QC package. Unchanged stages are reused in seconds. A full rerun of the ~6,700 model runs takes about an hour on 8 nodes when the queue is quiet. The land-cover scenario runs (`runs_landcover`) take about 20 minutes for the 5 reference places (540 runs on one node); for all places (~60,000 runs) they would take about 550 CPU-hours, split into array tasks of 800 runs. Places, coverage and QA take a few minutes each. Results land in `$DATA_ROOT/packages/<time>_a582a5c_<run name>/`.

### Problems we hit, and the fixes

| Symptom | Cause | Fix |
|---|---|---|
| Runs stay "Late" or "Scheduled" on the web page | Nothing is serving the flow (the tmux session or its process is gone, for example after a login-node reboot) | Start serving again, as above |
| `ModuleNotFoundError: No module named 'utils'` | `PYTHONPATH` set on its own line without `export` | `export PYTHONPATH=$HOME/prefect` before `python` |
| `422 Unprocessable Entity ... 'labels' ... extra fields not permitted` | Prefect 3 client talking to the Prefect 2.14 server | Use the `prefect2` environment (Prefect 2.14.13) |
| `No module named 'griffe.dataclasses'` | `griffe` 1.0 or later with Prefect 2.14 | Install `"griffe<1.0"` and `"pydantic<2.11"` |
| Run stops making progress after the laptop sleeps | The flow was served from a laptop | Serve it from tmux on chinook04, as above |
| Flow run failed with "Gave up after 15 failed Slurm queue checks in a row" | Slurm's controller or the SSH connection stopped answering for about 30 minutes (15 checks, `max_queue_failures`, at the 120 s `poll_seconds`) | The jobs were not cancelled. Start a new run with the same parameters: it waits for the jobs already submitted instead of submitting new ones, and reuses everything finished |
| A stage's Slurm jobs finished but the flow never moved on | The flow lost its connection and kept waiting (before the flow gave up on failed queue checks) | Cancel the flow run and start a new one with the same parameters. It reuses everything finished and picks up the jobs already submitted; nothing is lost |

## 7. The QC package (PDF)

Built at the end of every flow run. Its text lives in the curation repo:

| Section | Source |
|---|---|
| 1. Overview | `ngidf/package/content/overview.md` |
| 4. Known issues | `ngidf/package/content/known_issues.md` (one `## ` heading per issue; a check written as `` `stage` / `check name` `` shows its result from the run) |
| Appendix A. Inputs | `ngidf/package/content/appendix_inputs.md` |
| Appendix C. Fingerprints text | `ngidf/package/content/fingerprints.md` |
| Step descriptions, tables, layout | `ngidf/package/build.py` |
| Stage descriptions and check texts | `ngidf/pipeline.py` |

Editing the Markdown files or `build.py` re-runs nothing; changing a stage's checks re-runs QA only. To preview a PDF from your working tree:
```
python3 -I ngidf/pipeline.py package --out-dir ~/tmp/pkg --python /import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/envs/report_pdf/bin/python
```
A flow run uses the text only after it is committed and pushed.

**Comparison with a previous release.** Turned off for the first draft (`BASELINE_COVERAGE_DIR` is empty in `config/model_versions/a582a5c.env`); the PDF then has no section 3.8. Set a baseline for later model versions (for example the soil-temperature DHSVM) to get the comparison back.

## 8. Open items

**Waiting on H. Yan**
- Reply to the follow-up email (sent 2026-11-24: the wetland count, the bucket-reset bug, LAI and height for land-cover scenarios, the WRF humidity question, moss, the elevation file, and a request for reference runs at 5 points).
- LAI and height to use when a place's land cover is changed (needed before curves for other land covers can be added).
- Wetland canopies below 0.775 m: his choice of fix (floor the height at 0.78 m, or run as open, or other).
- His republished defaults table: check our heights against it.
- Moss: DHSVM class, LAI and height.
- The soil-temperature DHSVM (end of 2026): add a model version, rerun everything, compare with the first draft.
- Reference outputs from his app: once they arrive, the reference stage compares them value by value (only that stage reruns).

**Ours**
- Ingest the three coverages of the next release into SNAP's Rasdaman server (separate step on that server), with the recipes in its `rasdaman/` folder. The `ngidf_places_fit` ingested from `omega-sakurai-r` has the old shape (no land-cover axis), so it is replaced.
- SNAP API endpoint for NG-IDF: read `ngidf_places_fit`, compute depth and CI with the formulas and k table in its metadata, and serve JSON for the web page's plotly charts and a CSV download (section 5).
- Phase 1B: the plumbing is done (2026-11-30): the `land_cover` axis, the `runs_landcover` stage and a stand-in LAI and height rule, tested at the 5 reference places. When H. Yan answers: put his rule in `ngidf/landcover.py` (`scenario_values`, `plausible`), set `SCOPE = 'all'` and run the flow.
- Optional: count rain-bucket reset hours affected in our cells (Slurm job, about 76 GB of reads), if H. Yan asks how often it happens.
- Merge `add_landcovers` into the curation repo's `main` once its flow run passes. Merge `ng-idf-pipeline` into the prefect repo's `main` once someone other than its author has run the whole flow.
- Open questions: running the land around each town (zones), forest damping of snowmelt at Juneau, anchoring to an observed baseline (delta method), Phase 2 wall-to-wall design (1 km; compute is about 18 M DHSVM runs for 2A).
