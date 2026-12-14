"""Elevation of each Daymet 1 km forcing cell, for MetSim (pipeline stage forcing_Daymet).

H. Yan's Daymet forcing gives MetSim the mean elevation of the 1 km cell from a 90 m DEM
(daymet_1km_mean_elevation.csv, from his email of 8 Dec 2026; Interior Alaska cells only):
  * cells in his file (with a value): his elevation                          source 'author_file'
  * other cells: mean of the Copernicus GLO-90 pixels whose centres lie within 0.5 km north-south
    and east-west of the cell centre (111.32 km per degree of latitude, x cos(lat) for longitude)
                                                                             source 'glo90'
  * no GLO-90 pixel (should not happen): the Daymet pixel elevation          source 'daymet_pixel'
GLO-90 is the only global 90 m DEM on OpenTopography north of 60 N. Over his 72,406 cells this
box mean matches his file without bias (median |difference| 0.2 m, 2026-12-14); the GLO-90 value
is written for every cell (column glo90_m) so the stage can report that agreement.

Usage: cell_elevation.py <places_csv> <author_elevation_csv> <dem_dir> <daymet_pixel_dir> <out_csv>
"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import from_bounds

KM_PER_DEG = 111.32
HALF_KM = 0.5


def tile_path(dem_dir, lat0, lon0):
    ns = f"{'N' if lat0 >= 0 else 'S'}{abs(lat0):02d}"
    ew = f"{'E' if lon0 >= 0 else 'W'}{abs(lon0):03d}"
    return Path(dem_dir) / f'Copernicus_DSM_COG_30_{ns}_00_{ew}_00_DEM.tif'


def box_mean(dem_dir, lat, lon):
    """Mean GLO-90 elevation of the pixels centred within the cell's +-0.5 km box; (mean, pixels)."""
    dlat = HALF_KM / KM_PER_DEG
    dlon = dlat / math.cos(math.radians(lat))
    s, n = 0.0, 0
    for lat0 in range(math.floor(lat - dlat), math.floor(lat + dlat) + 1):
        for lon0 in range(math.floor(lon - dlon), math.floor(lon + dlon) + 1):
            f = tile_path(dem_dir, lat0, (lon0 + 180) % 360 - 180)
            if not f.exists():
                continue
            with rasterio.open(f) as src:
                w = from_bounds(lon - 2 * dlon, lat - 2 * dlat, lon + 2 * dlon, lat + 2 * dlat, src.transform)
                w = w.round_offsets().round_lengths().intersection(
                    rasterio.windows.Window(0, 0, src.width, src.height))
                z = src.read(1, window=w).astype(float)
                if src.nodata is not None:
                    z[z == src.nodata] = np.nan
                tr = src.window_transform(w)
            rows, cols = np.mgrid[0:z.shape[0], 0:z.shape[1]]
            plon, plat = tr * (cols + 0.5, rows + 0.5)
            m = (np.abs(plat - lat) <= dlat) & (np.abs(plon - lon) <= dlon) & np.isfinite(z)
            s += float(z[m].sum())
            n += int(m.sum())
    return (s / n if n else np.nan), n


def daymet_pixel_elevation(pixel_dir, key):
    lines = (Path(pixel_dir) / f'pix_{key}.csv').read_text().splitlines()
    return float([l for l in lines if l.startswith('Elevation')][0].split()[1])


def main():
    places_csv, author_csv, dem_dir, pixel_dir, out_csv = sys.argv[1:6]
    p = pd.read_csv(places_csv, dtype={'daymet_key': str})
    keys = sorted(p.loc[p.daymet_status == 'ok', 'daymet_key'].unique())
    a = pd.read_csv(author_csv).dropna(subset=['elevation_mean_m'])
    author = {f'{la:.5f}_{lo:.5f}': float(e) for la, lo, e in zip(a.latitude, a.longitude, a.elevation_mean_m)}
    rows = []
    for k in keys:
        lat, lon = map(float, k.split('_'))
        g, n = box_mean(dem_dir, lat, lon)
        pix = daymet_pixel_elevation(pixel_dir, k)
        if k in author:
            elev, src = author[k], 'author_file'
        elif np.isfinite(g):
            elev, src = round(g, 1), 'glo90'
        else:
            elev, src = pix, 'daymet_pixel'
        rows.append(dict(daymet_key=k, elevation_m=elev, source=src, glo90_m=round(g, 2) if np.isfinite(g) else np.nan,
                         glo90_pixels=n, author_m=author.get(k, np.nan), daymet_pixel_m=pix))
    df = pd.DataFrame(rows)
    df.to_csv(out_csv, index=False)
    print(df.source.value_counts().to_dict())


if __name__ == '__main__':
    main()
