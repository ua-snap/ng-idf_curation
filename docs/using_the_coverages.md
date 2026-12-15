# Using the coverages

For anyone who reads or serves the NG-IDF coverages: the SNAP API endpoint, a notebook, a check script. It
covers what is on SNAP's Rasdaman server (Zeus), how the axes and metadata are laid out, the WCS requests, and
how to turn the stored fit into a curve and its confidence band, with a tested Python example.

## What is on the server

| Coverage ID on Zeus | Axes | Size | Made by |
|---|---|---:|---|
| `ngidf_places_fit_all_landcover` | `location` 565 × `land_cover` 10 × `dataset` 24 × `variable` 2 × `duration` 7 | 19 MB | Flow run `epsilon5-lerishi` (2026-12-14, curation commit `0a06b0f`): **the current release** |
| `ngidf_places_fit` | `location` 565 × `dataset` 24 × `variable` 2 × `duration` 7 | 1.9 MB | Flow run `omega-sakurai-r` (2026-11-24, curation commit `214e001`): an older release, before the land-cover axis, each place at its default land cover |

Both hold the Gumbel fit behind each curve (ξ, α, n_fit), not the curves themselves. Every flow run also
delivers two larger coverages that are **not** ingested: `ngidf_places` (the curves at 51 return periods, with
the app's own bootstrap band) and `ngidf_places_am` (the annual maxima behind each curve). All of them, with
their `wcst_import` recipes, are in the run's package folder, `rasdaman/` (see the [README](../README.md)).

The coverage ID is set at ingestion. The repo's recipes name the fit coverage `ngidf_places_fit`; the current
release was ingested as `ngidf_places_fit_all_landcover`, and the older `ngidf_places_fit` is kept next to it.
Read current values from `ngidf_places_fit_all_landcover`. `ngidf_places_fit` predates H. Yan's answers of
8 Dec 2026 (humidity fix, canopy heights, Daymet inputs): its precipitation curves are identical, its NG curves
differ by a median of −0.07% and up to 20%, and it has 11 fewer places with NG curves (compared in the
[coverage report](reports/ngidf_coverage_report.md#6-checks-on-the-coverages)).

## Axes

All axes are integer indices (0, 1, 2, …). The labels are in each axis's `encoding` metadata, a Python-literal
dict from index to label that `ast.literal_eval` reads.

| Axis | Size | Labels |
|---|---:|---|
| `location` | 565 | SNAP API place IDs, in the order of the place list: 0 `AK1`, 1 `AK2`, …, 117 `AK124` (Fairbanks), … 564 `AK586` |
| `land_cover` | 10 | The app's Point Mode land covers: 0 `open`, 1 `evergreen`, 2 `deciduous`, 3 `mixed`, 4 `crop`, 5 `grass`, 6 `shrub`, 7 `pasture`, 8 `wetland`, 9 `moss` |
| `dataset` | 24 | 0 `Daymet_historical`; 1–3 `WRF_historical`, `WRF_medium`, `WRF_high`; 4–11 `CESM_{hist,futu}_LE{2,4,7,9}` (full period); 12–19 the same 8 with `_nearterm`; 20–23 `CESM_hist_ensemble_mean`, `CESM_futu_ensemble_mean` and the same two with `_nearterm` |
| `variable` | 2 | 0 `P` (precipitation IDF), 1 `W_veg` (NG-IDF: rain plus snowmelt reaching the ground) |
| `duration` | 7 | 0–6 = 1, 3, 6, 12, 24, 48, 72 hours |

The datasets and their periods (from the `dataset_descriptions` metadata):

| Dataset | What | Water years fitted |
|---|---|---|
| `Daymet_historical` | Daymet 1 km daily, made 3-hourly with MetSim; 24, 48 and 72 h only | 1991–2021 |
| `WRF_historical` | WRF 4 km hourly, driven by ERA5 | 1991–2021 |
| `WRF_medium`, `WRF_high` | WRF 4 km hourly, pseudo-global-warming medium and high | 2035–2065 |
| `CESM_hist_LE*`, `CESM_futu_LE*` | WRF 4 km hourly driven by CESM2-LE members 2, 4, 7 and 9 | 1991–2021 and 2035–2065 |
| `*_nearterm` | The same members over the app's near-term window (15 years fitted) | 2007–2021 and 2035–2049 |
| `*_ensemble_mean*` | The mean of the 4 members, as the app computes it; no band | as their members |

Each period's first annual maximum is dropped before fitting, as the app does, so full periods fit 31 years.

## Bands

| Band | Type | Meaning |
|---|---|---|
| `xi` | float32, mm | Gumbel location ξ (L-moment fit) |
| `alpha` | float32, mm | Gumbel scale α |
| `n_fit` | int16 | Number of annual maxima fitted: 31 (full period) or 15 (near-term). Selects the k-table column. Nodata for the ensemble-mean rows |

Nodata is −9999 in every band. In JSON output it appears as `null`.

## Global metadata

Read these from the coverage instead of copying them into code, so the server's formulas can't drift from the
data. In a `DescribeCoverage` response they are elements of `<ras:covMetadata>`; in netCDF output they are
global attributes.

| Attribute | Contents |
|---|---|
| `current_land_cover` | Python-literal dict, location index → land-cover index: each place's default land cover |
| `ci_k_table` | JSON: the 51 probabilities and `k_lower` / `k_upper` for n_fit 15 and 31, with the CI level |
| `curve_formula`, `ci_formula`, `ensemble_rows` | The formulas below, in words |
| `agreement_with_ngidf_places` | JSON: how closely curves rebuilt from the fit match the 51-point curves (measured at build time) |
| `dataset_descriptions`, `variable_descriptions`, `land_cover_descriptions` | JSON labels for display |
| `land_cover_axis` | What the land-cover axis holds and which places have the other covers |
| `nodata_locations` | Every nodata place or entry, with the reason |
| `method`, `batch_adaptations`, `reproduced_app_behaviours`, `fit_method` | The method statement |
| `app_source`, `processing_code`, `places_source`, `creator`, `date_created`, `units` | Provenance |

## Requests

The endpoint is `https://zeus.snap.uaf.edu/rasdaman/ows` (WCS 2.1.0). `SUBSET` takes the integer index.

```
# structure and metadata
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=DescribeCoverage&COVERAGEID=ngidf_places_fit_all_landcover

# one place: every land cover, dataset, variable and duration (about 80 kB of JSON)
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit_all_landcover&SUBSET=location(117)&FORMAT=application/json

# one curve: Fairbanks, open, WRF historical, NG, 24 h  ->  "24.84805 7.615909 31"
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit_all_landcover&SUBSET=location(117)&SUBSET=land_cover(0)&SUBSET=dataset(1)&SUBSET=variable(1)&SUBSET=duration(4)&FORMAT=application/json

# the whole coverage as netCDF, metadata included (19 MB)
https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0&REQUEST=GetCoverage&COVERAGEID=ngidf_places_fit_all_landcover&FORMAT=application/netcdf
```

In JSON, the result is nested lists in axis order (`[land_cover][dataset][variable][duration]` for one place),
and each cell is one string holding the three bands, `"xi alpha n_fit"`; a nodata cell is `"null null null"`,
and an ensemble-mean cell has `null` for n_fit.

## Which land cover to read

`current_land_cover[location]` is the index of the place's **default land cover**, the one the pipeline's
`defaults` stage gives it (H. Yan's table, or the most common NLCD 2016 class in its 1 km cell). That entry is
the place as it is, with its own LAI and canopy height, and it is what `ngidf_places_fit` holds (in its older release). Every other index is the same place
run with a different cover (to show the effect of fire, clearing or development). For now those exist only for 5
test places (Central, Chena Hot Springs, Fairbanks, Salcha, Murphy Dome); everywhere else they are nodata. Their
LAI and canopy height are a provisional stand-in until H. Yan gives a rule, so don't publish them yet.

Precipitation (`P`) is forcing, so it is the same for every cover; only NG changes. Five places have no default
land cover (no entry in `current_land_cover`) and are nodata everywhere (listed in `nodata_locations`).

## From three numbers to a curve

At a return period of T years (non-exceedance probability p = 1 − 1/T):

```
depth(T)    = ξ − α · ln(−ln p)
ci_lower(T) = ξ + α · k_lower[n_fit](p)        k from ci_k_table, at its 51 probabilities
ci_upper(T) = ξ + α · k_upper[n_fit](p)
```

Ensemble-mean rows store the mean ξ and α of the 4 members, which gives the app's ensemble-mean curve exactly
(a mean of Gumbel curves with the same p is a Gumbel curve). They have no band; the app shades the range of the
4 member curves instead: at each p, the lowest and highest of the 4 member depths. Why the k table works, and
how it relates to the app's own bootstrap, is explained in [the Gumbel and k-table guide](gumbel_and_k_table.md).

A complete example with only the standard library and numpy (tested against the server's responses):

```python
import ast, json, urllib.request
import xml.etree.ElementTree as ET
import numpy as np

OWS = 'https://zeus.snap.uaf.edu/rasdaman/ows?SERVICE=WCS&VERSION=2.1.0'
COV = 'ngidf_places_fit_all_landcover'
RAS = '{http://www.rasdaman.org}'


def get(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


# Once (cache it): axis labels, each place's default land cover, the k table
md = ET.fromstring(get(f'{OWS}&REQUEST=DescribeCoverage&COVERAGEID={COV}')).find(f'.//{RAS}covMetadata')
axis = {a.tag[len(RAS):]: {label: int(i) for i, label in ast.literal_eval(a.find(f'{RAS}encoding').text).items()}
        for a in md.find(f'{RAS}axes')}
current = ast.literal_eval(md.find(f'{RAS}current_land_cover').text)    # location index -> land_cover index
k = json.loads(md.find(f'{RAS}ci_k_table').text)
p = np.array(k['probabilities'])                                        # return period T = 1 / (1 - p)


def curve(cell):
    """One cell of the JSON ("xi alpha n_fit", "null null null" for nodata) -> depth and band at the 51 p."""
    xi, alpha, n = (None if v == 'null' else float(v) for v in cell.split())
    if xi is None:
        return None
    out = {'T': 1 / (1 - p), 'depth': xi - alpha * np.log(-np.log(p))}
    if n is not None:                                     # ensemble-mean rows have no band
        out['ci_lower'] = xi + alpha * np.array(k['k_lower'][str(int(n))])
        out['ci_upper'] = xi + alpha * np.array(k['k_upper'][str(int(n))])
    return out


# Per request: one place, every land cover, dataset, variable and duration
loc = axis['location']['AK124']                                         # Fairbanks: 117
cells = json.loads(get(f'{OWS}&REQUEST=GetCoverage&COVERAGEID={COV}&SUBSET=location({loc})'
                       '&FORMAT=application/json'))                     # [land_cover][dataset][variable][duration]
lc = current[loc]                                                       # the place as it is: 0, open
ds, var, dur = axis['dataset'], axis['variable'], axis['duration']
c = curve(cells[lc][ds['WRF_historical']][var['W_veg']][dur[24]])
i = np.isclose(p, 0.99)                                                 # T = 100 years
print(f"100-year 24-hour NG: {c['depth'][i][0]:.1f} mm, band {c['ci_lower'][i][0]:.1f} to {c['ci_upper'][i][0]:.1f} mm")

# Ensemble mean: the curve of the stored mean xi and alpha, shaded by the range of the 4 member curves
mean = curve(cells[lc][ds['CESM_futu_ensemble_mean']][var['W_veg']][dur[24]])
members = [curve(cells[lc][ds[f'CESM_futu_LE{m}']][var['W_veg']][dur[24]])['depth'] for m in (2, 4, 7, 9)]
lo, hi = np.min(members, axis=0), np.max(members, axis=0)
print(f"CESM2-LE future mean: {mean['depth'][i][0]:.1f} mm, members {lo[i][0]:.1f} to {hi[i][0]:.1f} mm")
```

Output:

```
100-year 24-hour NG: 59.9 mm, band 50.4 to 70.7 mm
CESM2-LE future mean: 81.5 mm, members 76.0 to 86.7 mm
```

For `ngidf_places_fit` (no land-cover axis) drop the `[lc]` index: one place's JSON is
`[dataset][variable][duration]`.

## Nodata: where and why

| Entries | Why |
|---|---|
| Everything for AK357, AK441, AK466, AK472, AK479 | No Daymet land cell within 1.5 km, or no NLCD land cover in the cell: the app would not run there |
| WRF and CESM2-LE for AK160 Hyder | The place lies outside the 4 km grid |
| Everything for 14 places, and Salcha's default land cover | DHSVM stops on short wetland canopies ("Wind profile error"); the app would stop the same way. Reported to H. Yan |
| Daymet at 1, 3, 6 and 12 h | Daymet is daily; the app reports 24, 48 and 72 h only |
| `n_fit` on ensemble-mean rows | The app gives the ensemble no band |
| Land covers other than a place's default, outside the 5 test places | Not run yet |

The exact list, with the reason for each place, is the `nodata_locations` attribute.

## Units, rounding and checks

- Depths are mm over the duration; inches = mm / 25.4.
- The app rounds its curves to 0.01 mm. Curves rebuilt from the fit match the 51-point curves in `ngidf_places`
  to within 0.0051 mm (`agreement_with_ngidf_places`); the coverage stage fails above 0.01 mm.
- The band from the k table differs from the app's own band only by the app's bootstrap noise, a few tenths of
  a millimetre at 100 years.
- To check an implementation, compare with the [coverage report](reports/ngidf_coverage_report.md) and its
  `curves.csv`, which are computed from the server the same way.
