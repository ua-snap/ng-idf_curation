"""Download the Copernicus GLO-90 DEM tiles that the Daymet cells of the place table touch.

H. Yan's MetSim Daymet forcing uses the mean elevation of each 1 km cell from a 90 m DEM
(daymet_1km_mean_elevation.csv, Interior Alaska only). North of 60 N the only global 90 m DEM on
OpenTopography is Copernicus GLO-90; cell means from it reproduce his file without bias (median
difference 0.2 m, 2026-12-14). cell_elevation.py uses these tiles for the cells outside his file.

Tiles are 1 x 1 degree COG GeoTIFFs from the public AWS bucket (no account needed). Tiles that do not
exist (all ocean) are listed in missing_tiles.txt. Writes SHA256SUMS and README.txt in the output dir.

Usage: fetch_glo90.py <places_csv> <out_dir>
"""
import datetime as dt
import hashlib
import math
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

BUCKET = 'https://copernicus-dem-90m.s3.amazonaws.com'
HALF_KM = 0.5 + 0.2   # the cell's half-width plus a margin, so tiles under the edge of the box are fetched


def tile_name(lat0, lon0):
    ns = f"{'N' if lat0 >= 0 else 'S'}{abs(lat0):02d}"
    ew = f"{'E' if lon0 >= 0 else 'W'}{abs(lon0):03d}"
    return f'Copernicus_DSM_COG_30_{ns}_00_{ew}_00_DEM'


def tiles_for(lat, lon):
    dlat = HALF_KM / 111.32
    dlon = dlat / math.cos(math.radians(lat))
    out = set()
    for a in (lat - dlat, lat + dlat):
        for b in (lon - dlon, lon + dlon):
            b = (b + 180) % 360 - 180
            out.add((math.floor(a), math.floor(b)))
    return out


def main():
    places_csv, out_dir = sys.argv[1:3]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = pd.read_csv(places_csv, dtype={'daymet_key': str})
    keys = sorted(p.loc[p.daymet_status == 'ok', 'daymet_key'].unique())
    tiles = set()
    for k in keys:
        la, lo = map(float, k.split('_'))
        tiles |= tiles_for(la, lo)
    missing = []
    for lat0, lon0 in sorted(tiles):
        name = tile_name(lat0, lon0)
        dst = out / f'{name}.tif'
        if dst.exists():
            continue
        tmp = dst.with_suffix('.tmp')
        try:
            with urllib.request.urlopen(f'{BUCKET}/{name}/{name}.tif', timeout=120) as r, open(tmp, 'wb') as f:
                f.write(r.read())
            tmp.replace(dst)
            print('got', name, flush=True)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                missing.append(name)
                print('no tile (ocean)', name, flush=True)
            else:
                raise
    (out / 'missing_tiles.txt').write_text(''.join(f'{m}\n' for m in sorted(missing)))
    (out / 'README.txt').write_text(
        'Copernicus DEM GLO-90 (DGED, 90 m), 1x1 degree COG GeoTIFF tiles from ' + BUCKET + '\n'
        f'(Copernicus_DSM_COG_30_<lat>_00_<lon>_00_DEM.tif), downloaded {dt.date.today()} by\n'
        'scripts/daymet/fetch_glo90.py for the Daymet cells of the place table. Tiles that do not exist\n'
        '(all ocean) are listed in missing_tiles.txt. Licence: Copernicus DEM licence (free use with attribution:\n'
        '"produced using Copernicus WorldDEM-90 (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH\n'
        '2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved").\n')
    lines = []
    for f in sorted(out.glob('*.tif')) + [out / 'README.txt', out / 'missing_tiles.txt']:
        lines.append(f'{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n')
    (out / 'SHA256SUMS').write_text(''.join(lines))
    print(len(keys), 'cells;', len(tiles), 'tiles;', len(missing), 'missing (ocean)')


if __name__ == '__main__':
    main()
