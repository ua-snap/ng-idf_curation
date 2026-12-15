# NG-IDF curves from the coverages on Zeus

_Generated 2026-12-15 by [`scripts/reports/coverage_report.py`](../../scripts/reports/coverage_report.py)
from the coverages on SNAP's Rasdaman server (zeus.snap.uaf.edu). Run it again to refresh the report; it needs only network access._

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
| [`ngidf_places_fit_all_landcover`](https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=DescribeCoverage&COVERAGEID=ngidf_places_fit_all_landcover&outputType=GeneralGridCoverage) | location 565 × land_cover 10 × dataset 24 × variable 2 × duration 7 | 2026-12-14 | `0a06b0f` | 19.0 MB |
| [`ngidf_places_fit`](https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=DescribeCoverage&COVERAGEID=ngidf_places_fit&outputType=GeneralGridCoverage) | location 565 × dataset 24 × variable 2 × duration 7 | 2026-11-24 | `214e001` | 1.9 MB |

- `ngidf_places_fit_all_landcover` is the current release. It holds each place at its default land cover (given by the attribute
  `current_land_cover`) and the same place run with each other land cover of the app's Point Mode, where those
  runs exist. Every section below reads it.
- `ngidf_places_fit` is an older release, kept on the server: every place at its default land cover, without the
  `land_cover` axis. Only the comparison at the end of section 6 reads it.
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
| Fairbanks (AK124) | 46.0 / 44.7 (+3%) | 59.8 / 55.8 (+7%) | 64.5 / 58.8 (+10%) | 74.1 / 68.7 (+8%) | 68.1 / 67.8 (+0%) | 81.4 / 79.5 (+2%) |
| Chena Hot Springs (AK62) | 44.2 / 48.7 (-9%) | 70.0 / 73.4 (-5%) | 66.6 / 69.4 (-4%) | 73.8 / 76.5 (-4%) | 63.5 / 73.9 (-14%) | 76.3 / 83.9 (-9%) |
| Anchorage (AK15) | 60.1 / 49.3 (+22%) | 90.6 / 87.8 (+3%) | 103.6 / 93.8 (+10%) | 101.2 / 92.4 (+9%) | 97.6 / 83.5 (+17%) | 101.3 / 98.1 (+3%) |
| Juneau (AK172) | 126.6 / 96.7 (+31%) | 210.4 / 214.5 (-2%) | 234.3 / 231.2 (+1%) | 247.5 / 250.8 (-1%) | 270.5 / 261.7 (+3%) | 259.8 / 258.2 (+1%) |
| Gustavus (AK142) | 113.5 / 117.8 (-4%) | 122.8 / 126.5 (-3%) | 150.3 / 154.8 (-3%) | 130.5 / 135.7 (-4%) | 122.7 / 126.1 (-3%) | 135.6 / 139.1 (-3%) |
| Bethel (AK36) | 50.5 / 38.1 (+32%) | 64.4 / 58.7 (+10%) | 64.5 / 56.2 (+15%) | 70.5 / 62.1 (+13%) | 66.0 / 62.7 (+5%) | 68.4 / 66.5 (+3%) |
| Utqiaġvik (AK418) | 19.6 / 20.6 (-5%) | 69.4 / 29.2 (+138%) | 64.1 / 29.6 (+117%) | 53.0 / 30.4 (+75%) | 48.0 / 32.5 (+48%) | 52.3 / 48.8 (+7%) |
| Arctic Village (AK22) | 29.3 / 34.7 (-15%) | 63.7 / 47.8 (+33%) | 60.4 / 61.3 (-1%) | 64.4 / 62.8 (+2%) | 62.5 / 55.1 (+13%) | 62.8 / 55.3 (+14%) |

_Daymet is daily, so it has curves for 24, 48 and 72 h only. The CESM2-LE columns are the mean of the 4
members (LE2, LE4, LE7, LE9), as in the app. Historical periods are water years 1991–2021; WRF PGW and the
CESM2-LE future runs are water years 2035–2065. Numbers: [`ng_vs_p.csv`](./ngidf_coverage_report_files/ng_vs_p.csv)._

## 3. Future change in NG

![NG-IDF curves, WRF historical and PGW high, 24 h](./ngidf_coverage_report_files/ng_future_curves.png)

100-year 24-hour NG depth now (mm), and its change in the future runs:

| Place | WRF historical (mm) | WRF PGW medium | WRF PGW high | CESM2-LE hist. mean (mm) | CESM2-LE future mean | CESM2-LE members | CESM2-LE near-term |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fairbanks (AK124) | 59.8 | +8% | +24% | 68.1 | +20% | +10% to +27% | +10% |
| Chena Hot Springs (AK62) | 70.0 | -5% | +5% | 63.5 | +20% | +2% to +36% | +13% |
| Anchorage (AK15) | 90.6 | +14% | +12% | 97.6 | +4% | -20% to +21% | +7% |
| Juneau (AK172) | 210.4 | +11% | +18% | 270.5 | -4% | -16% to +12% | -4% |
| Gustavus (AK142) | 122.8 | +22% | +6% | 122.7 | +11% | -9% to +29% | +4% |
| Bethel (AK36) | 64.4 | +0% | +10% | 66.0 | +4% | -0% to +10% | +6% |
| Utqiaġvik (AK418) | 69.4 | -8% | -24% | 48.0 | +9% | -13% to +35% | +9% |
| Arctic Village (AK22) | 63.7 | -5% | +1% | 62.5 | +0% | -6% to +6% | -6% |

_WRF PGW medium and high: pseudo-global-warming runs of WY2035–2065 compared with WRF historical.
CESM2-LE future mean: the mean curve of the 4 members, WY2035–2065 against WY1991–2021. Members: the range
of the 4 members' own changes. Near-term: the 15-year windows WY2035–2049 against WY2007–2021. Numbers:
[`future_change.csv`](./ngidf_coverage_report_files/future_change.csv)._

## 4. Across durations

100-year NG depth (mm) for each duration, WRF (ERA5), historical; in brackets NG / P.

| Place | 1 h | 3 h | 6 h | 12 h | 24 h | 48 h | 72 h |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fairbanks (AK124) | 17.9 (1.02) | 29.7 (0.99) | 36.1 (1.07) | 47.5 (1.10) | 59.8 (1.07) | 83.0 (1.26) | 102.1 (1.44) |
| Chena Hot Springs (AK62) | 17.0 (0.93) | 29.2 (0.97) | 38.0 (0.98) | 53.2 (1.00) | 70.0 (0.95) | 83.1 (0.93) | 92.2 (0.92) |
| Anchorage (AK15) | 10.6 (0.99) | 24.9 (1.02) | 41.1 (0.98) | 64.7 (0.97) | 90.6 (1.03) | 104.4 (1.09) | 109.7 (1.08) |
| Juneau (AK172) | 19.8 (1.01) | 53.3 (0.96) | 93.6 (0.95) | 151.0 (0.95) | 210.4 (0.98) | 279.4 (1.06) | 339.4 (1.18) |
| Gustavus (AK142) | 14.0 (0.99) | 35.9 (1.00) | 60.2 (0.99) | 86.6 (0.98) | 122.8 (0.97) | 133.9 (0.95) | 143.9 (0.96) |
| Bethel (AK36) | 19.0 (1.01) | 30.2 (1.00) | 36.3 (1.05) | 47.0 (1.08) | 64.4 (1.10) | 86.3 (1.24) | 102.0 (1.35) |
| Utqiaġvik (AK418) | 6.5 (0.97) | 15.2 (1.17) | 23.9 (1.37) | 39.4 (1.77) | 69.4 (2.38) | 110.1 (3.17) | 127.7 (3.31) |
| Arctic Village (AK22) | 17.0 (0.99) | 28.5 (1.02) | 38.8 (1.08) | 54.0 (1.28) | 63.7 (1.33) | 84.5 (1.50) | 102.2 (1.56) |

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
| Central (AK54) | 60.9 | 55.3 | **53.2** | 54.0 | 58.3 | 58.7 | 58.4 | 58.5 | 53.1 | 58.7 | 60.2 |
| Chena Hot Springs (AK62) | 78.8 | **70.0** | 67.8 | 68.8 | 76.2 | 76.6 | 76.3 | 76.5 | 68.2 | 76.6 | 73.4 |
| Fairbanks (AK124) | **59.8** | 49.9 | 47.7 | 48.8 | 57.0 | 57.4 | 57.2 | 57.4 | 48.7 | 57.4 | 55.8 |
| Salcha (AK344) | 77.0 | 73.8 | 71.6 | 72.9 | 73.7 | 74.2 | 73.7 | 73.9 | **72.3** | 74.2 | 77.5 |
| Murphy Dome Long Range Radar Site (AK571) | 89.4 | 85.0 | 83.9 | 84.5 | 88.5 | 88.7 | **88.4** | 88.7 | 84.1 | 88.7 | 85.4 |

_Bold: the place's default land cover. Numbers, with the band: [`landcover.csv`](./ngidf_coverage_report_files/landcover.csv)._

## 6. Checks on the coverages

| Check | Result |
|---|---|
| Both coverages list the same 565 places in the same order | yes |
| P is the same for every land cover | largest spread of P's ξ across covers at the 5 land-cover places: 0 mm |
| Places with no curve at all | 9: AK199, AK209, AK257, AK271, AK357, AK441, AK466, AK472, AK479 |
| Curves rebuilt from the fit vs the 51-point curves (from the coverage metadata, measured when it was built) | 196,806 curves; largest difference in depth 0.0051 mm, in ensemble range 0.0051 mm |

**Compared with the older release.** The default-land-cover slice of `ngidf_places_fit_all_landcover` against `ngidf_places_fit`, over every
dataset and duration, at the 100-year depth:

| | Result |
|---|---|
| Places with NG curves | 545 in `ngidf_places_fit`, 556 in `ngidf_places_fit_all_landcover` |
| Curves | 178,438 in both; 3,608 only in `ngidf_places_fit_all_landcover`, 0 only in `ngidf_places_fit`; same number of years fitted: yes |
| Precipitation (`P`) | 89,219 of 89,219 identical |
| NG (`W_veg`) | 89,219 curves; median change -0.07%, 5th to 95th percentile -0.7% to +0.4%, largest -20% |

What changed between the releases is in the [README history](../../README.md#history).

<details><summary>Why those places, and other nodata entries (the coverage's <code>nodata_locations</code> attribute)</summary>

All entries are nodata for AK357 Shemya Station, AK441 Eareckson Air Station, AK472 Hazen Bay Refuge, AK479 Nunivak Island Refuge: no Daymet land cell lies within 1.5 km (the app boundary rule), so the app would not run there. All entries are nodata for AK466 Bogoslof Island Refuge: the 1 km cell has no NLCD land cover, so the app has no default inputs. WRF and CESM entries are nodata for AK160 Hyder: the place lies outside the 4 km grid. AK199 Kiwalik: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK209 Kongiganak: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK257 Nakeen: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. AK271 Newtok: DHSVM stopped for 12 dataset(s) with the message: Wind profile error: Trunk space height below 'center' of lower boundary. The app would stop the same way for these inputs, so those entries are nodata. Daymet entries are nodata wherever Daymet forcing is unavailable, and for 1 to 12 hour durations.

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

Example: Fairbanks, WRF (ERA5), historical, NG, 24 h: ξ = 24.83 mm, α = 7.60 mm,
n_fit = 31. The 100-year depth is 24.83 + 7.60 × 4.600 =
59.8 mm, with a 90% band of 50.3 to 70.5 mm.

**Requests.** The report fetches each whole coverage as netCDF (the metadata comes with it):

```
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit&FORMAT=application/netcdf
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit_all_landcover&FORMAT=application/netcdf
```

One place as JSON (each cell is the string `"xi alpha n_fit"`, `null` for nodata):

```
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit_all_landcover&SUBSET=land_cover(0)&SUBSET=location(117)&FORMAT=application/json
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
