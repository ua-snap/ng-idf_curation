# How the NG-IDF curves and their confidence band work

Every NG-IDF and precipitation-IDF curve in the coverages is a **Gumbel curve** fitted to a series of annual
maxima, with a **90% confidence band** from a parametric bootstrap. The fit coverage (`ngidf_places_fit`) stores
only three numbers per curve (ξ, α and n_fit) plus one small table, the **k table**, and those are enough to
rebuild every curve and its band. This guide explains why, in four steps:

1. [The curve: a Gumbel fit to the annual maxima](#1-the-curve-a-gumbel-fit-to-the-annual-maxima)
2. [Bootstrapped curves: how much could the fit be off?](#2-bootstrapped-curves-how-much-could-the-fit-be-off)
3. [One synthetic record, step by step](#3-one-synthetic-record-step-by-step)
4. [The k table: the band computed once, for every curve](#4-the-k-table-the-band-computed-once-for-every-curve)

[Where this lives in the code and the coverage](#where-this-lives-in-the-code-and-the-coverage) is at the end.
The figures are drawn by [`scripts/reports/gumbel_guide_figures.py`](../scripts/reports/gumbel_guide_figures.py)
with the same arithmetic as the pipeline and the k table of the coverage.

---

## 1. The curve: a Gumbel fit to the annual maxima

For every place, dataset, variable and duration, the model output gives one number per water year: the largest
depth over that duration (rain plus snowmelt reaching the ground for NG-IDF, precipitation for the precipitation
IDF). The app drops the first annual maximum, so a full-period fit uses **31 water years** (near-term windows
use 15). A Gumbel curve is fitted to those values, and that curve is what the coverage stores as **ξ** (xi) and
**α** (alpha).

The examples in this guide use an illustrative record of 31 values, made so that its fit comes out exactly to
ξ = 20 mm and α = 5 mm.

![31 annual maxima, one bar per year](images/gumbel/annual_maxima.png)

### Checking the fit by eye: a Gumbel probability plot

The fit itself uses only the 31 depths. To *see* whether the curve suits the data, the data have to go on the
same axes as the curve, and that needs a return period for each year. An observed year doesn't come with one, so
it is estimated from its rank: sort the values largest first and give rank *r* the **Weibull plotting position**
T = (n + 1) / r. The largest of 31 goes at 32 years, the 2nd at 16, the 3rd at about 10.7, and so on.

Why this formula: if you sort n random values from any distribution, the r-th largest has, on average, an
exceedance probability of exactly r / (n + 1). So it is a fair middle estimate, and it never puts a point at an
infinite return period. Other plotting positions exist (Gringorten, Hazen, Cunnane); they move the points
slightly. None of them affects ξ or α.

![Annual maxima at their plotting positions with the fitted Gumbel curve](images/gumbel/probability_plot.png)

Neither the app nor the pipeline draws this plot (the app shows the annual maxima as a time series); it is here
because section 3 uses the same idea. The coverages report return periods from 2 to 500 years (non-exceedance
probability p = 0.50 to 0.99, plus 0.998). The curves are drawn below 2 years only so the smaller years have
something to sit against.

### The Gumbel curve and its parts

| Term | Meaning |
|---|---|
| Annual maximum, x | The largest depth in one water year for a given duration, in mm |
| Return period, T | The average number of years between events at least this big. A 100-year depth has a 1% chance of being exceeded in any year |
| Non-exceedance probability, p (or F) | The chance that a year's maximum is smaller than x: p = 1 − 1/T, so a 10-year event has p = 0.90 |
| Location, ξ (xi) | Where the curve sits, in mm. It is the most likely annual maximum (the mode) |
| Scale, α (alpha) | How spread out the maxima are, in mm. Larger α means a steeper climb to rare events |
| Reduced variate, y | The depth of the *standard* curve (ξ = 0, α = 1) at return period T. It depends only on T |

```
F(x) = exp( −exp( −(x − ξ) / α ) )           the Gumbel distribution
y(T) = −ln( −ln( 1 − 1/T ) )                  the standard curve
x(T) = ξ + α · y(T)                           depth for return period T
```

![What ξ and α do to the curve](images/gumbel/xi_alpha.png)

### How ξ and α are estimated: L-moments

The fit uses two summary numbers of the 31 values, with no return periods or plotting positions involved:

- **λ₁, the mean:** 22.89 mm for the example record.
- **λ₂, the L-scale:** a measure of spread computed from the values in sorted order, each weighted by its
  position: 3.466 mm.

The Gumbel's parameters follow directly: **α = λ₂ / ln 2** = 5.00 mm and **ξ = λ₁ − 0.5772 · α** = 20.00 mm
(0.5772 is Euler's constant). In the app this is `get_IDF.R`: `samlmu` computes the L-moments and `pelgum` turns
them into ξ and α (R package `lmom`). The pipeline's `gumbel_fit()` (in `ngidf/build_coverage.py`) repeats the
same arithmetic in Python.

---

## 2. Bootstrapped curves: how much could the fit be off?

The curve was fitted to only 31 years. A different 31 years from the same climate would have given a somewhat
different curve. A **parametric bootstrap** estimates how different: treat the fitted curve as the truth (the
**parent distribution**), generate many **synthetic records** from it, refit each one, and measure the spread.

1. **Take the fitted curve as the parent distribution.** Here ξ = 20 mm and α = 5 mm. Within the simulation it
   is exactly right by definition.
2. **Draw a non-exceedance probability F at random**, uniform between 0 and 1. It decides how rare this
   synthetic year is: F = 0.90 means bigger than 90% of years.
3. **Convert F into a depth on the parent curve:** x = ξ − α · ln(−ln F), at the true return period
   T = 1 / (1 − F). In the app this is `quagum(runif(n))`: uniform random numbers pushed through the Gumbel
   quantile function.
4. **Repeat 31 times to make one synthetic record.** On average it has the right mix of ordinary and rare years,
   but any single record can be luckier or unluckier than average, the same as a real 31-year record.
5. **Set aside the true return periods.** A real record doesn't come with them, so only the 31 depths go
   forward. Ranked and placed at plotting positions, they show what the record looks like to someone who has
   only the depths: a 200-year year in the record still ranks 1st and lands at 32 years, above the true curve.
6. **Fit a Gumbel to the 31 synthetic depths with L-moments** (`samlmu`, then `pelgum`, exactly as for the real
   data). This gives one bootstrapped curve with its own ξ\* and α\*. A record with unusually big years has a
   bigger λ₂, so its curve is steeper.
7. **Repeat many times and take percentiles.** At each of the 51 probabilities, the 5th and 95th percentiles
   of the bootstrapped depths are the edges of the 90% confidence band. The app (`get_IDF.R`) bootstraps each
   curve 500 times. The k table uses 1,000,000 draws, computed once (section 4).

![200 bootstrapped curves around the true curve, with their 5th and 95th percentiles](images/gumbel/bootstrap_fan.png)

---

## 3. One synthetic record, step by step

![One synthetic record: drawn on the parent, ranked, refitted; then many records give the band](images/gumbel/bootstrap_steps.png)

Panel 2 is the step to watch. Each dot keeps its depth but trades its true return period for its plotting
position, so it can only move sideways. This doesn't feed into the fit, which uses only the depths; it shows how
the record looks to anyone who has only the depths, and so why the fitted curve tilts the way it does. This
record happens to contain a rare year, so its curve (panel 3) climbs more steeply than the parent.

The five largest years of this record:

| Rank | Depth | True return period | Plotting position |
|---:|---:|---:|---:|
| 1 | 45.3 mm | 158 years | 32 years |
| 2 | 38.6 mm | 41 years | 16 years |
| 3 | 34.5 mm | 19 years | 10.7 years |
| 4 | 32.4 mm | 12 years | 8 years |
| 5 | 30.6 mm | 9 years | 6.4 years |

Its fit is ξ\* = 20.16 mm and α\* = 5.37 mm, so its 100-year depth is 44.9 mm against the parent's 43.0 mm.

---

## 4. The k table: the band computed once, for every curve

> The k table follows the classic frequency-factor approach in hydrology, where a quantile is written as a
> location plus a factor times a scale. Here the location and scale are the Gumbel ξ and α, and the factors
> k_lower and k_upper give the edges of the 90% confidence band. The method rests on a standard statistical
> property: for a location-scale distribution fitted by L-moments, the bootstrapped quantile in standardized
> form, (depth − ξ) / α, is a *pivotal quantity*. Its distribution depends only on the return period and the
> number of years fitted, not on the curve. The pipeline computes that distribution once from 1,000,000 bootstrap
> samples, with the same procedure as the app. Every curve's band is then ξ + α · k, with the k values taken from
> its record length's column. There are two columns because that is how the app does it: full-period curves are
> fitted to 31 water years and near-term windows to 15, after the app drops each record's first annual maximum.

The coverage holds one k table, yet it serves every place, dataset, variable and duration.

### Why one table works for every curve

All the randomness in the bootstrap comes from the random F values, and the F values don't know which curve they
belong to.

1. **Every curve uses the same dice.** Each synthetic year starts as a random F between 0 and 1, whether the
   curve is a 72-hour NG-IDF curve on the coast or a 1-hour precipitation curve inland.
2. **The curve only converts F into millimetres.** Depth = ξ + α · z, where z = −ln(−ln F) is the standard
   Gumbel value. So the F values really produce one standard record (the z values), and each curve turns it into
   millimetres the same way: multiply by α, then add ξ.
3. **The fit slides and stretches the same way.** Multiply a record by α and add ξ, and its mean and L-scale
   move with it, so the fitted ξ\* and α\* do too. Convert any fitted depth back with (depth − ξ) / α and every
   curve gives exactly the same number.
4. **The k table collects those numbers.** Each of the 1,000,000 draws produces one such number for each return
   period, the same for every curve that could have used those F values. Their 5th and 95th percentiles are
   k_lower and k_upper.

**The same 31 random F values fed to three curves:**

| | Standard (ξ = 0, α = 1) | Curve A (ξ = 20, α = 5) | Curve B (ξ = 6, α = 1.5) |
|---|---|---|---|
| First three F values | 0.903, 0.068, 0.673 | 0.903, 0.068, 0.673 | 0.903, 0.068, 0.673 |
| Synthetic depths | 2.28, −0.99, 0.93 … | 31.42, 15.05, 24.63 … mm | 9.43, 4.51, 7.39 … mm |
| Refit ξ\*, α\* | 0.033, 1.222 | 20.17, 6.11 mm | 6.05, 1.83 mm |
| Refit 100-year depth | 5.66 | 48.28 mm | 14.49 mm |
| **(depth − ξ) / α** | **5.6567** | **5.6567** | **5.6567** |

The millimetres differ completely; the last row doesn't, because the 31 F values alone decide it.

**Now with 300 bootstraps per curve**, each from its own independent random draws. In millimetres (top row) the
bands look unrelated. In standard units (bottom row) they fall onto one shape, within the noise of 300 draws, and
each matches the same k-table bars.

![Three curves bootstrapped separately: in millimetres, then in standard units](images/gumbel/k_collapse.png)

The only thing that changes the table is **how many years go into each record**, 31 or 15, which is why it has
one column per record length. The return period sets the row. A place, dataset, variable or duration only
supplies the ξ and α used to convert k back into millimetres.

This works because the Gumbel has only a location and a scale, and the L-moment fit converts with units. A
distribution with a shape parameter (the GEV, which `get_IDF.R` has commented out) would need a different table
for each shape value.

### How the table is built

1. **Use the standard curve**, ξ = 0 and α = 1, so its depth at T is just y(T).
2. **Bootstrap it 1,000,000 times** with the steps of section 2, n_fit years per synthetic record. In the
   pipeline this is `k_table()` in `ngidf/build_coverage.py`, seeded (`K_SEED = 20261124`, separately for each
   n) so the table is reproducible.
3. **Read off the percentiles.** At each of the 51 probabilities, the 5th percentile is k_lower and the 95th is
   k_upper.
4. **Shift and stretch for any curve** with the formula below.

![The standard curve, its bootstrap fan and the k_lower to k_upper range at seven return periods](images/gumbel/k_table.png)

```
lower(T) = ξ + α · k_lower[n_fit](T)
upper(T) = ξ + α · k_upper[n_fit](T)
```

**Example** (ξ = 20 mm, α = 5 mm, full period, 100 years): lower = 20 + 5 × 3.350 = 36.7 mm and
upper = 20 + 5 × 6.015 = 50.1 mm, around the curve's 20 + 5 × 4.600 = 43.0 mm.

**The app's band and the k-table band.** The app's stored `ci_lower` and `ci_upper` come from 500 draws per
curve, so they carry a little simulation noise; the k-table band is the long-run value those estimates scatter
around. For the example above, a 500-draw band lands within about ±0.3 mm (lower edge) and ±0.46 mm (upper
edge) of the k-table band (one standard deviation over 2,000 repeats). Bands computed from the k table, as the
SNAP API does, can therefore differ by a few tenths of a millimetre from what the app shows for the same curve.
That is expected, not a bug. The coverage records the measured difference over all curves in its
`agreement_with_ngidf_places` attribute.

**Which column applies?** Full-period curves are fitted to 31 years and use the 31 columns; near-term window
curves are fitted to 15 years and use the 15 columns. Each curve's `n_fit` band says which. Fewer years means
less information, so the 15-year band is wider. The ensemble-mean rows (the mean of the 4 CESM2-LE members) have
no band: they aren't fitted to a single record, so there is nothing to bootstrap, and `n_fit` is nodata. The app
shows the members' range instead (the lowest and highest of the 4 member curves).

### The k table at selected return periods

From the coverage's `ci_k_table` attribute, which holds all 51 probabilities (0.50 to 0.99 by 0.01, and 0.998).

| Return period | y (on the curve) | k_lower, 31 yr | k_upper, 31 yr | k_lower, 15 yr | k_upper, 15 yr |
|---:|---:|---:|---:|---:|---:|
| 2 | 0.367 | 0.030 | 0.726 | −0.109 | 0.889 |
| 5 | 1.500 | 0.966 | 2.087 | 0.751 | 2.362 |
| 10 | 2.250 | 1.554 | 3.027 | 1.274 | 3.395 |
| 25 | 3.199 | 2.283 | 4.228 | 1.915 | 4.722 |
| 50 | 3.902 | 2.819 | 5.124 | 2.384 | 5.714 |
| **100** | **4.600** | **3.350** | **6.015** | **2.845** | **6.699** |
| 500 | 6.214 | 4.569 | 8.079 | 3.906 | 8.983 |

---

## Where this lives in the code and the coverage

| What | Where |
|---|---|
| The fit and the bootstrap in the app (500 draws per curve) | `get_IDF.R` in the app repository (R package `lmom`: `samlmu`, `pelgum`, `quagum`) |
| The same fit in Python | `gumbel_fit()` and `gumbel_depth()` in [`ngidf/build_coverage.py`](../ngidf/build_coverage.py) |
| The k table (1,000,000 draws, seeded) | `k_table()`, `K_DRAWS`, `K_SEED` in [`ngidf/build_coverage.py`](../ngidf/build_coverage.py) |
| The check that the fit reproduces the stored curves | `fit_check()` in `ngidf/build_coverage.py`. The coverage stage fails if a depth or an ensemble range rebuilt from the fit is more than 0.01 mm from the 51-point curves |
| The formulas and the table, for whoever serves the data | Global attributes of the fit coverage: `curve_formula`, `ci_formula`, `ensemble_rows`, `ci_k_table`, `agreement_with_ngidf_places` |
| Reading them from the server | [Using the coverages](using_the_coverages.md) |
| These figures and numbers | [`scripts/reports/gumbel_guide_figures.py`](../scripts/reports/gumbel_guide_figures.py) |

An interactive version of this guide, with animated steps and sliders for ξ and α, is at
https://claude.ai/artifact/6nxbWrTC3nesns6WNZRwLG (private; ask Josh Paul for access).
