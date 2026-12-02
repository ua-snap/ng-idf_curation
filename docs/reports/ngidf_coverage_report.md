# NG-IDF curves from the coverages on Zeus

_Generated 2026-12-02 by [`scripts/reports/coverage_report.py`](../../scripts/reports/coverage_report.py)
from local copies of the coverages (`ngidf_places_fit.nc`, `all_landcover.nc`) instead of the server zeus.snap.uaf.edu. Run it without `--files` to read the server._

This report reads the NG-IDF coverages the way the SNAP API will: it fetches the stored Gumbel fit of every
curve (ξ, α and the number of years fitted) and rebuilds the curves and their 90% confidence bands
with the formulas and k table stored in the coverage metadata. How that works is explained in
[the Gumbel and k-table guide](../gumbel_and_k_table.md); the coverages themselves in the
[README](../../README.md#the-coverages).

**NG-IDF** (next-generation IDF) describes water reaching the ground: rain plus snowmelt, the model variable
`W_veg`. A **precipitation IDF** describes what falls (`P`). Where NG is larger than P, a design based on
precipitation alone would be undersized. All depths are in mm over the duration (inches = mm / 25.4).

## Sources

| Coverage | Shape (axes) | Created | Processing code | Size |
|---|---|---|---|---:|
| [`ngidf_places_fit`](https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=DescribeCoverage&COVERAGEID=ngidf_places_fit&outputType=GeneralGridCoverage) | location 565 × dataset 24 × variable 2 × duration 7 | 2026-11-24 | `214e001` | 1.2 MB |
| [`ngidf_places_fit_all_landcover`](https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=DescribeCoverage&COVERAGEID=ngidf_places_fit_all_landcover&outputType=GeneralGridCoverage) | location 565 × land_cover 10 × dataset 24 × variable 2 × duration 7 | 2026-12-01 | `a65d64e` | 19.0 MB |

- `ngidf_places_fit` holds every place at its default land cover. The community sections below read it.
- `ngidf_places_fit_all_landcover` adds the `land_cover` axis: each place's default land cover (given by the attribute `current_land_cover`) plus
  the same place run with each other land cover of the app's Point Mode, where those runs exist. The
  land-cover section reads it, and the checks compare the two coverages.
- Model: https://github.com/hydro-yan/NG_IDF_AWS.git branch feature/add_spatial_map commit a582a5cf22e2142740e2839abf3f89213c27dc56.
- Unless a table says otherwise: dataset **WRF (ERA5), historical**, duration **24 h**, return period **100 years**.

## 1. NG-IDF and precipitation IDF curves

![NG-IDF and precipitation IDF curves, WRF (ERA5), historical, 24 h](./ngidf_coverage_report_files/ng_vs_p_curves.png)

_WRF (ERA5), historical, 24-hour duration. Lines are the fitted Gumbel curves; shading is the 90% band
(ξ + α·k from the k table). The land cover under each name is the place's default land cover._

At the 100-year 24-hour depth, NG is larger than P at 5 of 8 places with WRF (ERA5), historical.

## 2. NG compared with P, by dataset

100-year 24-hour depth: **NG / P in mm (how much larger NG is than P)**. A positive percentage means a
precipitation-based design would be undersized at that return period.

| Place | Daymet, historical | WRF (ERA5), historical | WRF, PGW medium | WRF, PGW high | CESM2-LE historical, mean of 4 | CESM2-LE future, mean of 4 |
|---|---:|---:|---:|---:|---:|---:|
| Fairbanks (AK124) | 46.0 / 44.7 (+3%) | 59.9 / 55.8 (+7%) | 64.7 / 58.8 (+10%) | 74.2 / 68.7 (+8%) | 68.1 / 67.8 (+0%) | 81.5 / 79.5 (+3%) |
| Chena Hot Springs (AK62) | 44.3 / 48.7 (-9%) | 70.1 / 73.4 (-4%) | 66.9 / 69.4 (-4%) | 73.9 / 76.5 (-3%) | 63.7 / 73.9 (-14%) | 76.6 / 83.9 (-9%) |
| Anchorage (AK15) | 60.1 / 49.3 (+22%) | 90.5 / 87.8 (+3%) | 103.5 / 93.8 (+10%) | 101.1 / 92.4 (+9%) | 97.3 / 83.5 (+16%) | 101.3 / 98.1 (+3%) |
| Juneau (AK172) | 126.6 / 96.7 (+31%) | 210.2 / 214.5 (-2%) | 234.1 / 231.2 (+1%) | 247.4 / 250.8 (-1%) | 270.6 / 261.7 (+3%) | 259.7 / 258.2 (+1%) |
| Gustavus (AK142) | 113.7 / 117.8 (-3%) | 123.1 / 126.5 (-3%) | 150.7 / 154.8 (-3%) | 130.8 / 135.7 (-4%) | 122.9 / 126.1 (-3%) | 136.0 / 139.1 (-2%) |
| Bethel (AK36) | 50.5 / 38.1 (+32%) | 64.3 / 58.7 (+10%) | 62.5 / 56.2 (+11%) | 70.8 / 62.1 (+14%) | 65.9 / 62.7 (+5%) | 68.4 / 66.5 (+3%) |
| Utqiaġvik (AK418) | 19.6 / 20.6 (-5%) | 69.8 / 29.2 (+139%) | 64.3 / 29.6 (+118%) | 52.8 / 30.4 (+74%) | 48.2 / 32.5 (+48%) | 52.5 / 48.8 (+8%) |
| Arctic Village (AK22) | 29.4 / 34.7 (-15%) | 63.7 / 47.8 (+33%) | 60.6 / 61.3 (-1%) | 64.6 / 62.8 (+3%) | 62.5 / 55.1 (+13%) | 62.8 / 55.3 (+14%) |

_Daymet is daily, so it has curves for 24, 48 and 72 h only. The CESM2-LE columns are the mean of the 4
members (LE2, LE4, LE7, LE9), as in the app. Historical periods are water years 1991–2021; WRF PGW and the
CESM2-LE future runs are water years 2035–2065. Numbers: [`ng_vs_p.csv`](./ngidf_coverage_report_files/ng_vs_p.csv)._

## 3. Future change in NG

![NG-IDF curves, WRF historical and PGW high, 24 h](./ngidf_coverage_report_files/ng_future_curves.png)

100-year 24-hour NG depth now (mm), and its change in the future runs:

| Place | WRF historical (mm) | WRF PGW medium | WRF PGW high | CESM2-LE hist. mean (mm) | CESM2-LE future mean | CESM2-LE members | CESM2-LE near-term |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fairbanks (AK124) | 59.9 | +8% | +24% | 68.1 | +20% | +10% to +27% | +10% |
| Chena Hot Springs (AK62) | 70.1 | -5% | +5% | 63.7 | +20% | +2% to +36% | +13% |
| Anchorage (AK15) | 90.5 | +14% | +12% | 97.3 | +4% | -20% to +21% | +8% |
| Juneau (AK172) | 210.2 | +11% | +18% | 270.6 | -4% | -16% to +11% | -4% |
| Gustavus (AK142) | 123.1 | +22% | +6% | 122.9 | +11% | -8% to +29% | +4% |
| Bethel (AK36) | 64.3 | -3% | +10% | 65.9 | +4% | -1% to +10% | +6% |
| Utqiaġvik (AK418) | 69.8 | -8% | -24% | 48.2 | +9% | -12% to +35% | +10% |
| Arctic Village (AK22) | 63.7 | -5% | +1% | 62.5 | +0% | -5% to +5% | -7% |

_WRF PGW medium and high: pseudo-global-warming runs of WY2035–2065 compared with WRF historical.
CESM2-LE future mean: the mean curve of the 4 members, WY2035–2065 against WY1991–2021. Members: the range
of the 4 members' own changes. Near-term: the 15-year windows WY2035–2049 against WY2007–2021. Numbers:
[`future_change.csv`](./ngidf_coverage_report_files/future_change.csv)._

## 4. Across durations

100-year NG depth (mm) for each duration, WRF (ERA5), historical; in brackets NG / P.

| Place | 1 h | 3 h | 6 h | 12 h | 24 h | 48 h | 72 h |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fairbanks (AK124) | 17.9 (1.02) | 29.7 (0.99) | 36.1 (1.07) | 47.7 (1.10) | 59.9 (1.07) | 83.1 (1.26) | 102.2 (1.44) |
| Chena Hot Springs (AK62) | 17.0 (0.93) | 29.2 (0.97) | 38.0 (0.98) | 53.2 (1.00) | 70.1 (0.96) | 83.4 (0.94) | 92.5 (0.92) |
| Anchorage (AK15) | 10.6 (0.99) | 24.9 (1.02) | 41.0 (0.97) | 64.6 (0.97) | 90.5 (1.03) | 104.3 (1.09) | 109.8 (1.08) |
| Juneau (AK172) | 19.9 (1.01) | 53.4 (0.97) | 94.0 (0.95) | 151.3 (0.96) | 210.2 (0.98) | 279.4 (1.06) | 340.7 (1.19) |
| Gustavus (AK142) | 14.0 (0.99) | 35.9 (1.00) | 60.3 (0.99) | 86.7 (0.98) | 123.1 (0.97) | 134.2 (0.95) | 144.3 (0.97) |
| Bethel (AK36) | 19.1 (1.01) | 30.3 (1.00) | 35.9 (1.04) | 44.8 (1.03) | 64.3 (1.10) | 86.1 (1.24) | 102.0 (1.35) |
| Utqiaġvik (AK418) | 6.5 (0.97) | 15.1 (1.16) | 23.8 (1.36) | 39.5 (1.77) | 69.8 (2.39) | 110.6 (3.18) | 128.4 (3.33) |
| Arctic Village (AK22) | 17.0 (0.99) | 28.5 (1.02) | 38.8 (1.08) | 54.0 (1.28) | 63.7 (1.33) | 84.6 (1.50) | 102.6 (1.56) |

_Numbers: [`durations.csv`](./ngidf_coverage_report_files/durations.csv)._

## 5. Land cover

Read from `ngidf_places_fit_all_landcover`. Each panel shows the 100-year 24-hour NG depth (WRF (ERA5), historical) for the same place run
with each of the ten land covers of the app's Point Mode. The place's default land cover is highlighted, the dashed
line is P (the same for every cover), and the whiskers are the 90% band.

**Provisional.** 5 places have the other land covers so far. For a changed cover, the LAI and
canopy height are a stand-in until H. Yan gives a rule: the median of that class in H. Yan's
Interior table, LAI and height 0 for Open, and the Grass values for Moss.

![NG-IDF by land cover](./ngidf_coverage_report_files/landcover_ng.png)

| Place | open | evergreen | deciduous | mixed | crop | grass | shrub | pasture | wetland | moss | P |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Central (AK54) | 60.8 | 56.5 | **53.5** | 55.2 | 56.6 | 57.2 | 57.3 | 57.1 | 54.2 | 57.2 | 60.2 |
| Chena Hot Springs (AK62) | 78.9 | **70.1** | 68.7 | 69.5 | 74.5 | 75.1 | 75.3 | 75.1 | 68.7 | 75.1 | 73.4 |
| Fairbanks (AK124) | **59.9** | 51.0 | 49.3 | 50.1 | 55.3 | 55.6 | 55.9 | 55.8 | 49.8 | 55.6 | 55.8 |
| Salcha (AK344) | 77.0 | 74.5 | 72.9 | 73.7 | 70.9 | 71.7 | 72.0 | 71.7 | **—** | 71.7 | 77.5 |
| Murphy Dome Long Range Radar Site (AK571) | 89.5 | 85.7 | 85.0 | 85.2 | 87.4 | 87.7 | **88.6** | 87.8 | 84.8 | 87.7 | 85.4 |

_Bold: the place's default land cover. Numbers, with the band: [`landcover.csv`](./ngidf_coverage_report_files/landcover.csv)._

## 6. Checks on the coverages

| Check | Result |
|---|---|
| Both coverages list the same 565 places in the same order | yes |
| Default-land-cover slice of `ngidf_places_fit_all_landcover` (from `current_land_cover`) equals `ngidf_places_fit` | identical: 178,438 curves; largest difference in ξ 0 mm, in α 0 mm; same nodata pattern: yes; same n_fit: yes |
| P is the same for every land cover | largest spread of P's ξ across covers at the 5 land-cover places: 0 mm |
| Places with no curve at all | 19: AK10, AK46, AK72, AK98, AK156, AK167, AK199, AK209, AK222, AK257, AK271, AK356, AK357, AK441, AK466, AK471, AK472, AK479, AK537 |
| Curves rebuilt from the fit vs the 51-point curves (from the coverage metadata, measured when it was built) | 193,198 curves; largest difference in depth 0.0051 mm, in ensemble range 0.0051 mm |

<details><summary>Why those places, and other nodata entries (the coverage's <code>nodata_locations</code> attribute)</summary>

All entries are nodata for AK357 Shemya Station, AK441 Eareckson Air Station, AK472 Hazen Bay Refuge, AK479 Nunivak Island Refuge: no Daymet land cell lies within 1.5 km (the app boundary rule), so the app would not run there. All entries are nodata for AK466 Bogoslof Island Refuge: the 1 km cell has no NLCD land cover, so the app has no default inputs. WRF and CESM entries are nodata for AK160 Hyder: the place lies outside the 4 km grid. AK10 Alexander Creek: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK46 Boswell Bay: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK72 Chistochina: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK98 Dot Lake: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK156 Houston: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK167 Indian River: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK199 Kiwalik: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK209 Kongiganak: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK222 Last Tetlin Village: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK257 Nakeen: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK271 Newtok: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK344 Salcha: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK356 Shaktoolik: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK471 Fox River Flats Critical Habitat Area: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK537 Point Possession: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. Daymet entries are nodata wherever Daymet forcing is unavailable, and for 1 to 12 hour durations.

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

| T (years) | y | k_lower, 31 yr | k_upper, 31 yr | k_lower, 15 yr | k_upper, 15 yr |
|---|---:|---:|---:|---:|---:|
| 2 | 0.367 | 0.030 | 0.726 | -0.109 | 0.889 |
| 5 | 1.500 | 0.966 | 2.087 | 0.751 | 2.362 |
| 10 | 2.250 | 1.554 | 3.027 | 1.274 | 3.395 |
| 25 | 3.199 | 2.283 | 4.228 | 1.915 | 4.722 |
| 50 | 3.902 | 2.819 | 5.124 | 2.384 | 5.714 |
| 100 | 4.600 | 3.350 | 6.015 | 2.845 | 6.699 |
| 500 | 6.214 | 4.569 | 8.079 | 3.906 | 8.983 |

Example: Fairbanks, WRF (ERA5), historical, NG, 24 h: ξ = 24.85 mm, α = 7.62 mm,
n_fit = 31. The 100-year depth is 24.85 + 7.62 × 4.600 =
59.9 mm, with a 90% band of 50.4 to 70.7 mm.

**Requests.** The report fetches each whole coverage as netCDF (the metadata comes with it):

```
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit&FORMAT=application/netcdf
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit_all_landcover&FORMAT=application/netcdf
```

One place as JSON (each cell is the string `"xi alpha n_fit"`, `null` for nodata):

```
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit&SUBSET=location(117)&FORMAT=application/json
```

## Appendix: the places shown

| Place | ID | `location` index | Latitude | Longitude | Default land cover |
|---|---|---:|---:|---:|---|
| Fairbanks | AK124 | 117 | 64.838 | -147.716 | open |
| Chena Hot Springs | AK62 | 57 | 65.053 | -146.056 | evergreen |
| Anchorage | AK15 | 14 | 61.182 | -149.993 | open |
| Juneau | AK172 | 164 | 58.302 | -134.420 | open |
| Gustavus | AK142 | 135 | 58.413 | -135.738 | mixed |
| Bethel | AK36 | 32 | 60.792 | -161.756 | open |
| Utqiaġvik | AK418 | 399 | 71.290 | -156.789 | open |
| Arctic Village | AK22 | 20 | 68.127 | -145.538 | shrub |

Names and coordinates are from the SNAP API place list (https://earthmaps.io/places/communities); the default land cover is from the
`current_land_cover` attribute of `ngidf_places_fit_all_landcover`. The curves of these places for every dataset, variable and
duration, at return periods 2, 5, 10, 25, 50, 100, 500 years, are in [`curves.csv`](./ngidf_coverage_report_files/curves.csv) (the datasets
of the tables above; the single CESM2-LE members are in the coverage).
