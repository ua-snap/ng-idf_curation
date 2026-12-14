"""max_LAI for arbitrary Daymet 1 km cells from GLASS LAI 2016 (V60, MODIS, 500 m, 8-day).

H. Yan's method (emails of 18 Nov and 8 Dec 2026):
  1. the MODIS tile is the one that holds the 1 km cell centre. The centre's latitude and longitude
     are projected to the tile's sinusoidal projection and offset by (x +- 250 m, y +- 250 m); each of
     the four points takes the 500 m pixel it falls in. A point that falls outside the centre's tile
     is clamped to the tile's edge pixel, not read from the neighbouring tile;
  2. raw values above 100 (LAI above 10, including the 255 fill value) are missing;
  3. for each 8-day composite, the mean of the four pixels (missing ones skipped);
  4. for each calendar month, the mean of the composites whose filename date (their first day,
     .AYYYYDDD.) is in that month (missing ones skipped);
  5. x 0.1, and max_LAI = the largest of the 12 monthly means (his table rounds to 2 dp).
Offsets in the Daymet projection instead of the sinusoidal one agree with his table at only 9% of
cells, because points 250 m from the centre lie near pixel edges.

Two other month readings are written for comparison:
  lai_mid    composite in the month of its middle day (first day + 3.5 days)
  lai_days   each composite weighted by its days in each month
The per-composite cell means are saved too (<out_csv>.composites.npz) for checking.

Usage: cell_lai.py <glass_dir> <cells_csv (latitude, longitude)> <out_csv>
"""
import datetime as dt
import glob
import re
import sys
from collections import defaultdict

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer

YEAR = 2016
SUBDATASET = 'HDF4_EOS:EOS_GRID:"{}":GLASS01E01:LAI_500M'

glass_dir, cells_csv, out_csv = sys.argv[1:4]
cells = pd.read_csv(cells_csv)
n = len(cells)
OFFSET_X = np.array([-250, 250, -250, 250])
OFFSET_Y = np.array([-250, -250, 250, 250])

files = sorted(glob.glob(f"{glass_dir}/GLASS01E01.V60.A{YEAR}*.hdf"))
by_tile = defaultdict(list)
for f in files:
    m = re.search(rf"\.A{YEAR}(\d{{3}})\.(h\d\dv\d\d)\.", f)
    by_tile[m[2]].append((int(m[1]), f))
doys = sorted({d for v in by_tile.values() for d, _ in v})
S = np.zeros((len(doys), n))
C = np.zeros((len(doys), n))
assigned = np.zeros(n, bool)  # each cell is read from one tile: the one holding its centre
found = np.zeros((n, 4), bool)
for tile, items in sorted(by_tile.items()):
    items.sort()
    with rasterio.open(SUBDATASET.format(items[0][1])) as src:
        tr, crs, H, W = src.transform, src.crs, src.height, src.width
    # cell centres (the cells' latitude, longitude) in the tile's projection
    sx, sy = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(cells.longitude.values,
                                                                              cells.latitude.values)
    ccol, crow = ~tr * (sx, sy)
    mine = np.isfinite(sx) & ~assigned
    with np.errstate(invalid="ignore"):
        mine &= (np.floor(ccol) >= 0) & (np.floor(ccol) < W) & (np.floor(crow) >= 0) & (np.floor(crow) < H)
    if not mine.any():
        continue
    assigned |= mine
    cid = np.repeat(np.flatnonzero(mine), 4)
    px = (sx[mine][:, None] + OFFSET_X).ravel()
    py = (sy[mine][:, None] + OFFSET_Y).ravel()
    col, row = ~tr * (px, py)
    # a point beyond the centre's tile takes the tile's edge pixel
    col = np.clip(np.floor(col).astype(np.int64), 0, W - 1)
    row = np.clip(np.floor(row).astype(np.int64), 0, H - 1)
    found[mine] = True
    flat = row * W + col
    print(tile, "cells:", int(mine.sum()), flush=True)
    for doy, f in items:
        with rasterio.open(SUBDATASET.format(f)) as src:
            a = src.read(1).ravel()[flat].astype(np.float64)
        good = a <= 100  # above 100 (LAI 10) is missing, including the 255 fill value
        t = doys.index(doy)
        S[t] += np.bincount(cid[good], a[good], minlength=n)  # raw values; x 0.1 after the averaging
        C[t] += np.bincount(cid[good], minlength=n)
with np.errstate(invalid="ignore", divide="ignore"):
    comp = np.where(C > 0, S / C, np.nan)  # (composite, cell), raw GLASS units (LAI x 10)

# month membership of each composite, (composite, 12) weights
start = [dt.date(YEAR, 1, 1) + dt.timedelta(days=d - 1) for d in doys]
end_of_year = dt.date(YEAR, 12, 31)
w_start = np.zeros((len(doys), 12))
w_mid = np.zeros((len(doys), 12))
w_days = np.zeros((len(doys), 12))
for t, s in enumerate(start):
    w_start[t, s.month - 1] = 1
    w_mid[t, (s + dt.timedelta(days=3.5)).month - 1] = 1  # 3.5 days on: the middle of 8 days
    for k in range(8):
        day = s + dt.timedelta(days=k)
        if day <= end_of_year:
            w_days[t, day.month - 1] += 1


def max_monthly(w):
    ok = np.isfinite(comp)
    num = w.T @ np.where(ok, comp, 0.0)  # (12, cell)
    den = w.T @ ok.astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        monthly = np.where(den > 0, num / den, np.nan)
    out = np.full(n, np.nan)
    has = np.isfinite(monthly).any(axis=0)
    out[has] = np.nanmax(monthly[:, has] * 0.1, axis=0)  # x 0.1 per month, then the largest month
    return out


out = cells[["latitude", "longitude"]].copy()
out["lai_start"] = max_monthly(w_start)
out["lai_mid"] = max_monthly(w_mid)
out["lai_days"] = max_monthly(w_days)
out["lai"] = out.lai_start
out["sample_points_found"] = found.sum(axis=1)
out["composites_with_data"] = np.isfinite(comp).sum(axis=0)
out.to_csv(out_csv, index=False)
np.savez_compressed(f"{out_csv}.composites.npz", doy=np.array(doys), lai=(comp * 0.1).astype(np.float32),
                    lat=cells.latitude.values, lon=cells.longitude.values)
print("cells with LAI:", int(np.isfinite(out.lai).sum()), "of", n)
