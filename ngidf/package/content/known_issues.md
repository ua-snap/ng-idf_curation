<!-- Section 4 of the QC package. One "## " per issue. Checks named as `stage` / `check name` (exactly as in
     ngidf/pipeline.py) are shown with their result in this run. -->
Each issue says what it is, how it affects the results, and what is open or planned. Where a pipeline check detects the issue, the result of that check in this run is shown with it.

## Wetland canopies below DHSVM's 0.775 m limit

**What it is.** The app runs the Wetland cover as a tree overstory over an understory. For the Alaska vegetation cluster the understory is 0.51 m tall and the trunk space is 0.5 of the overstory height. DHSVM's wind-profile code then needs an overstory at least (0.13 + 0.63) × 0.51 m / 0.5 = 0.775 m tall. Below that, DHSVM stops with error 48 ("Trunk space height below 'center' of lower boundary") and no curve is produced. The author's app behaves the same way: 54 of the 4,509 wetland cells in his defaults table (version of 8 Dec 2026) are below 0.775 m.

**Impact.** Under the author's final height rule (8 Dec 2026), a wetland cell takes the mean height of its LANDFIRE tree pixels, so only wetland places without any tree pixel stay below the limit. They have no curves for any dataset and are named in the check results below. The coverage holds nodata for them, and the file metadata names them with the reason. A single tree pixel is enough to give a wetland cell a tree-height canopy (several metres), so the rule is sensitive to a few pixels at the cell edge.

**Open.** The author calls this a class-definition problem: a wetland cell with only a low canopy should run without an overstory (like grassland, with the wetland understory and LAI). He will add that to the app; until then these places stay nodata. He has not said which height counts as too short for an overstory.

**Detected by.**
- `defaults` / `wetland canopies tall enough for DHSVM (0.775 m or more)`
- `runs` / `runs completed`
- `runs` / `every failure has a known cause`: this check fails if any run stops for another reason.

## Defaults: the author's final rules

**What it is.** Land cover, LAI and canopy height follow the rules the author gave (H. Yan, 18 Nov and 8 Dec 2026); Appendix A.2 to A.4 give them in full. Places inside the author's Interior table take his land cover, LAI and height from the version of his table he sent on 8 Dec 2026 (his app repository does not have it yet). All others are rebuilt with the same rules (`defaults_source = rebuilt_provisional`). Over all cells of his table:

| Input | Agreement with the author's table |
|---|---|
| Land cover | 97.8% of his 72,406 cells (from the same NLCD pixels counted per cell) |
| LAI | Exact at every one of his vegetated cells, with his tile-edge and order-of-steps details (check below) |
| Height | His final rule (evergreen, deciduous, mixed and wetland: tree pixels; other vegetated covers: shrub and herb pixels; the other life form when a cell has none). Median difference a few centimetres; it comes from which 30 m pixels count as inside a 1 km cell (check below) |
| Moss (NLCD 73, 74) | A class of its own. Run as DHSVM code 6 (grass), the code the app's Moss card sends; the author says moss runs like any understory-only class and will add it to the app. No place is moss-dominated |

**Impact.**
- **Precipitation curves:** none. Land-cover parameters do not enter them.
- **NG curves:** rebuilt places can differ from what the author's table would give by the small height and LAI differences above; a wetland cell with a few tree pixels at its edge can come out short in one and tall in the other.
- **Land cover:** places whose top two classes differ by less than 5% of the cell (`nlcd_margin`) could change class under a small change in method.

**Detected by.**
- `defaults` / `LAI rule reproduces the author's table (max_LAI, all vegetated cells)`
- `defaults` / `height rule reproduces the author's table (mean_height_m, all vegetated cells)`
- `defaults` / `rebuilt land cover matches the author's table at his places`
- `defaults` / `moss places run with the DHSVM class the app's Moss card sends (6, grass)`: shown only when a place is moss-dominated.
- `defaults` / `every vegetated place has a canopy height`: shown only when a vegetated place has no EVH vegetation pixel at all, so that the app runs it as Open.

## Daymet: wind cell and elevation from the author's scripts

**What it is.** Daymet has no wind or radiation, so the author builds the 3-hourly series with MetSim and daily WRF wind. Two details now follow his scripts (they replace this pipeline's earlier choices):
- **Wind cell:** the WRF_historical 4 km cell nearest to the Daymet cell by great-circle distance on the full WRF grid. The app's forcing-cell rule (unscaled degrees), used before, picks a different cell for 48 of our 561 Daymet cells.
- **Elevation:** MetSim computes radiation and humidity from elevation. The author uses the mean elevation of each 1 km cell from a 90 m DEM (`daymet_1km_mean_elevation.csv`, sent on 8 Dec 2026; Interior Alaska only). We use his value where his file has the cell. Elsewhere we use the mean of the Copernicus GLO-90 DEM pixels within 0.5 km of the cell centre: GLO-90 is the only 90 m DEM on OpenTopography north of 60° N, and over his cells this mean matches his values without bias (median difference about 0.1–0.2 m). The Daymet pixel elevation, used before, differed from his by −60 to +90 m.

**Impact.** Wind, radiation and humidity of the Daymet series; precipitation and temperature are not affected. At the cells shared with the author's files, the checks below compare every variable.

**Detected by.**
- `forcing_Daymet` / `cell-mean elevation for every Daymet cell`
- `forcing_Daymet` / `wind matches the author's files`
- `forcing_Daymet` / `SW/LW/RH match the author's files where T matches`

## Daymet: temperature residual and the tmax/tmin swap

**What it is.**
- On days when Daymet's maximum temperature is below its minimum, the author's script swaps the two before MetSim. Our pipeline does not.
- None of the 561 Daymet series we use has such a day between 3 March 1989 and 30 September 2021, so the swap would not change our inputs.
- Separately, temperature differs from the author's files at 3 of the 50 shared cells, by at most 0.026 °C. Its cause has not been identified.

**Impact.** Negligible. At most 0.026 °C at 3 Interior cells; the other 47 shared cells match to 0.0001 °C. MetSim computes longwave and humidity from temperature, so at those 3 cells LW differs by up to 0.07 W/m² and RH by up to 0.14 points; every variable of the other 47 cells matches the author's files to the last printed digit.

**Planned.** Add the swap so the code matches the author's script.

**Detected by.** `forcing_Daymet` / `T matches the author's files (within 0.03 C)`. The check warns above 0.03 °C.

## Daymet: the author's validation files predate his patch

**What it is.** The author has patched about 120 Interior cells of his Daymet station files that had missing forcing. Our local copy of his files, which we use only to validate our own Daymet files, is from before the patch.

**Impact.** None on our results: our Daymet files are built from Daymet itself. If any of the 50 shared cells were among the patched cells, the validation would compare against the old version.

**Detected by.** None.

## Land-cover scenarios: provisional LAI and canopy height

**What it is.** The coverages have a `land_cover` axis with the ten land covers of the app's Point Mode, so that a curve can be shown for a place as it is and as it would be with another cover (after a fire, clearing or development). Each place's default land cover is its usual run, with the LAI and canopy height of its cell. The other covers are the same place run again with that cover.

The author's answer (8 Dec 2026): one regional set of values per class, with tables for Interior Alaska: overstory and understory height, the maximum LAI of each layer, and monthly LAI ratios for each layer. The app cannot take those yet: it uses one set of monthly ratios for both layers and takes the understory from its class table, which is still the CONUS one. Until that is settled the other covers use a stand-in:

| Cover | LAI and canopy height |
|---|---|
| Open | 0 and 0 m, as the app sets them |
| Evergreen, deciduous, mixed, crop, grass, shrub, pasture, wetland | The median over the cells of that class in the author's Interior table (`gridcell_current_lulc.csv`, version of 8 Dec 2026) |
| Moss | Run as DHSVM class 6 (grass), the code the app's Moss card sends, with the grass medians: the table has no moss cells |

The live app keeps a cell's own LAI and height when the user picks another cover (Open sets both to 0). That can't serve here: about half the places are Open, with LAI 0 and height 0, so a changed forest cover would have no leaves and no height. The stand-in values are in the check results below and in `ngidf_places_landcover_inputs.csv`. Every land cover counts as plausible at every place: the author leaves plausibility to the users, and notes that the understory-only covers give very similar NG curves.

**Impact.**
- **Precipitation curves:** none. They don't depend on land cover; a QA check confirms that they are the same for every cover.
- **NG curves of the changed covers:** provisional, and they will change with the final values. The curves of each place's default land cover are not affected.
- **Scope:** the other covers are run only for the places named in the `runs_landcover` checks (a test of the land-cover axis). For the other places, only their default land cover has values.

**Planned.** Use the author's regional values once the app takes them (or decide to apply them in this pipeline), and decide on values for regions outside the Interior. Then run the other covers at every place.

**Detected by.**
- `runs_landcover` / `LAI and canopy height of the changed covers`
- `qa` / `precipitation curves are the same for every land cover`

## The author's WRF/CESM rain on bucket-reset hours

**What it is.** WRF stores accumulated rain and empties its 100 mm "bucket" when it fills, counting each reset in `I_RAINC` and `I_RAINNC`.
- **The author's scripts** compute hourly rain separately for each rain component. Where the hourly difference is below −50 mm they add 100 mm, and they set any remaining negative value to 0. On a reset hour the difference is (rain − 100 mm). So on an hour with 50 mm or more of rain in one component, the reset is not detected and the hour is set to 0.
- **Example:** cell `65.05018_-145.92638`, CESM future LE2, 19 Jul 2038 03:00 local. The author's file has P = 0. The archive gives 54.26 mm: `RAINNC` falls from 73.79 to 28.05 mm while `I_RAINNC` goes from 36 to 37.
- **Our extraction** uses the bucket counters, P = hourly difference of RAINC + RAINNC + 100 · (I_RAINC + I_RAINNC). This gives the true amount.

**Impact.**
- Our results are not affected; our rain is correct.
- The author's own station files, and so his live app, lose the rain of such hours. These hours are rare but among the largest, which matters most for IDF curves.
- For places in his domain, our curves can therefore be higher than his app's where his files contain such hours.
- The cell in the example is not one of our places' cells. None of the 49 cells we share with his files has such an hour in any of the 11 datasets.
- The number of affected hours across all our 546 cells has not been counted.

**Update (H. Yan, 30 Nov 2026).** The author confirmed the problem. In these WRF files the bucket is checked only every 6 hours (00, 06, 12 and 18 UTC), so between checks the accumulated rain can pass 100 mm and a check can count more than one reset. His updated scripts now use the same formula as ours. Once he regenerates his station files, his app's rain and curves will agree with ours on these hours.

**Update (H. Yan, 8 Dec 2026).** He has regenerated his WRF and CESM station files with the fix (on NERSC). Our local copy of his files, used only for validation, is from before.

**Planned.** Compare our forcing with his regenerated station files once we have a copy.

**Detected by.** `forcing_<dataset>` / `P matches the author to the printed precision`, for each of the 11 WRF/CESM datasets. Hours where the author's file has 0 and ours has 50 mm or more are counted separately (`P_known_bucket_reset`), and they turn the check into a warning with an explanation. Only cells shared with the author's files are checked.

## WRF humidity formula (fixed by the author, 8 Dec 2026)

**What it is.** The archive labels `Q2` "QV at 2 M" (kg/kg), a water-vapour mixing ratio. The author's scripts used e = Q2 · PSFC / (0.622 + 0.378 · Q2), the form for specific humidity. He confirmed this was a bug and fixed it on 8 Dec 2026: e = Q2 · PSFC / (0.622 + Q2). This pipeline uses the fixed formula. His station files on our side are from before the fix, so the RH check recomputes RH from the same raw values with his earlier formula to compare exactly, and reports the size of the change.

**Impact.** RH is lower than with the earlier formula, by about 0.2–0.3 percentage points on average and at most about 1.3 (tested at 6 cells of WRF historical and CESM historical LE2), in all WRF and CESM datasets. Precipitation is not affected.

**Detected by.**
- `forcing_<dataset>` / `RH matches the author's files with his earlier humidity formula`
- `forcing_<dataset>` / `RH change from the humidity fix`

## The coming soil-temperature version of DHSVM

**What it is.** The author is releasing a DHSVM version with soil temperature and updated snow parameters, planned for the end of 2026. It needs a 30-year spin-up, done by putting 30 repeated years in front of each forcing series and keeping only the last 30 years of a 60-year run (for WRF historical: 1989–1999 three times). It is developed on the `add_Tsoil` branch of his repository. Compared with the pinned commit `a582a5c`, that branch also changes:
- `get_IDF.R`: the confidence interval goes from **90% (5th–95th percentiles) to 95% (2.5th–97.5th percentiles)**;
- the DHSVM configuration template: new keys `SOIL TEMPERATURE MODEL = TRUE` and `Surface Emissivity`;
- `extract_AM.py`: adds active-layer depth for Daymet.

**Impact.**
- All current results are provisional. The author expects them to shift with the new version.
- The meaning of `ci_lower` and `ci_upper` changes from a 90% to a 95% interval. The coverage metadata reads the level from `get_IDF.R`, so it will state the new level.

**Planned.** Rerun every place and dataset on the new version as a new model version (`config/model_versions/`), with a comparison against this release.

**Detected by.**
- `app` / `method settings unchanged since <baseline model>`, together with the model-change report (CI level, output columns, configuration keys, DHSVM source files). This check appears once a baseline model is set.
- `reference` / `model output columns are the ones extract_AM.py expects`
- `qa` / `identical to the baseline release`. This check appears once a previous release is set.

## Coverage delivered for Rasdaman, not yet ingested

**What it is.** Each run delivers the coverage ready for SNAP's Rasdaman server, in a `rasdaman/` folder next to this document: the three coverage files (`ngidf_places.nc`, `ngidf_places_am.nc`, `ngidf_places_fit.nc`), the per-place inputs table (`ngidf_places_inputs.csv`), the inputs of each land-cover entry (`ngidf_places_landcover_inputs.csv`) and the three `wcst_import` recipes that load them. All three coverages have a `land_cover` axis after `location`; the attribute `current_land_cover` gives each place's default land cover. Coverages ingested from releases made before this axis existed have a different shape and must be ingested again. Loading them into the server (ingestion) is a separate step on that server; the pipeline does not do it. Before delivery, the coverage stage runs SNAP's Rasdaman metadata check (`rasdaman_metadata_check.py` from `ua-snap/rasdaman-audit`) on all three files. It looks for the word "into" in the metadata, which makes Rasdaman return empty responses for encoded requests.

**Impact.** None on the values. The data API serves these curves only once the coverage is ingested.

**Planned.** Ingest the delivered files with the recipes on SNAP's Rasdaman server.

**Detected by.** `coverage` / `rasdaman metadata check`

## Outputs adopted from before the pipeline

**What it is.** Some stage outputs were made on 17–19 November 2026, before the pipeline existed. The pipeline registered (adopted) them instead of producing them again, then re-ran each stage's checks on them.

| Stage(s) | Adopted output | Made | Re-checked |
|---|---|---|---|
| `app` | App checkout, from `hydro-yan/NG_IDF_AWS` | 17 Nov 2026, before the `ua-snap/NG_IDF` mirror existed | Commit equals `a582a5c`; no local changes; wrapper assumptions hold |
| `env_ngidf`, `env_msim` | Run and MetSim environments | 17 Nov 2026 | Package lists equal the lock files |
| `env_geo`, `env_report` | Raster and report environments | 19 Nov 2026 | Package lists equal the lock files |
| `extract_<dataset>` (11) | Raw WRF and CESM values of the forcing cells, one file per year | 17 Nov 2026, curation commit `6822576`; the extraction code is unchanged since | Every year present; cell index, grid rows and columns and the variables equal the current place table |

The station files themselves (`forcing_<dataset>`) are produced by this pipeline from these raw values.

**Impact.** No known effect on values. The adopted outputs pass the same checks as new ones. What is missing is that this pipeline did not itself produce them.

**Open.** Whether to regenerate them. Regenerating the raw WRF/CESM values means reading about 30 TB from the archive.

**Detected by.** `<stage>` / `outputs produced by this pipeline (not adopted)`, on each stage listed above.

## Places without curves

**What it is.** Some places lack an input, so some or all of their datasets are nodata in the coverage. The file metadata lists them.

| Place | Datasets without curves | Reason |
|---|---|---|
| Shemya Station (AK357), Eareckson Air Station (AK441) | All | About 583 km west of the WRF and Daymet grids |
| Hazen Bay Refuge (AK472), Nunivak Island Refuge (AK479) | All | No Daymet land cell within 1.5 km, so the app has no defaults for them |
| Bogoslof Island Refuge (AK466) | All | Its land cell lies outside NLCD coverage, so it has no land cover |
| Wetland places named by the check `wetland canopies tall enough for DHSVM` | All | Wetland canopy below 0.775 m (above) |
| Hyder (AK160) | WRF and CESM (Daymet available) | Just east of the WRF grid's last column (4.0 km to the edge cell) |

**Impact.** All other places have curves for every dataset; Hyder has Daymet curves only.

**Detected by.** No check. The `places` stage report lists them in the `places_with_nodata` table, and the `defaults` stage counts places without defaults.

## App behaviours reproduced, not corrected

We reproduce the following behaviours of the app because the curves must be the app's. None is flagged by a check; they are listed so they are not mistaken for errors.

- **Forcing cell by unscaled degrees.** The app picks the nearest cell by (Δlat)² + (Δlon)². For 53 of the 562 places in the WRF/CESM domain this is not the closest cell on the ground. All are within 3.6 km. The great-circle nearest cell is recorded in the place table.
- **Different rules for defaults and Daymet forcing.** The defaults cell is chosen by distance in km, the Daymet cell by degrees. For 107 places they are different 1 km cells.
- **First annual maximum dropped.** `get_IDF.R` drops the first annual maximum. Full-period fits therefore use 31 water years. CESM near-term fits use 15: `extract_AM.py` returns 16 annual maxima for that window, and R drops the first.
- **Template location settings.** The DHSVM basin centre (37.97° N, 119.48° W) and time-zone meridian (−120°) keep the app's template values for every place. So do the 3 × 3 point domain and its soils.
- **Daymet durations.** Daymet curves exist for 24, 48 and 72 h only.
- **One snow parameter set for Alaska.** All Alaska rows of the app's snow-parameter table are identical, so every place uses the same values.
- **No CI for the CESM ensemble mean.** The ensemble mean is the mean of the 4 members' fitted depths, with the member range, and has no confidence interval, as in the app.

## Forest canopy and snowmelt

**What it is.** In a separate test of the land around Juneau (not part of the delivered results; Juneau itself is Open), the 100-year, 24-hour NG depth from Daymet was:
- under evergreen forest: 88–98 mm at every elevation;
- on open and shrub ground: from about 130 mm at low elevation to 270–310 mm higher up.

**Impact.** The author (8 Dec 2026) attributes this to land cover, not elevation: evergreen forest intercepts more snow, which lowers NG, and DHSVM itself has no elevation parameter (elevation effects come from the forcing). Shrub and open ground behave alike because the understory has little effect. It bears on the 96 places whose land cover is evergreen.

**Open.** Not yet checked: the annual maxima of W under evergreen at different cells and elevations, as the author suggests.

**Detected by.** None.
