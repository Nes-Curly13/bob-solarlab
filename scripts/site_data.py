"""Site data for Bob-SolarLab: DEM window, fitted plot plane, sun vectors, context mesh.

Local frame: metres, x = true east, y = true north, z = up, origin at the site centre
(azimuthal equidistant projection). Heights are EGM2008, from Copernicus GLO-30.
GLO-30 is a *surface* model: vegetation and buildings are included.
"""
import json
import math
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parent.parent
LAT, LON = 4.5200, -76.0340
PLOT = 100.0          # plot side, m
FIT = 200.0           # side of the window used to fit the plot plane, m
CONTEXT = 1000.0      # side of the context terrain, m
DEM_URL = ("https://copernicus-dem-30m.s3.amazonaws.com/"
           "Copernicus_DSM_COG_10_N04_00_W077_00_DEM/"
           "Copernicus_DSM_COG_10_N04_00_W077_00_DEM.tif")
LOCAL = f"+proj=aeqd +lat_0={LAT} +lon_0={LON} +datum=WGS84 +units=m"
SOLAR_TIMES = {"0700": 7.0, "1200": 12.0, "1730": 17.5}
DAY = "12-21"
DECLINATION = -23.44  # degrees, December solstice


def to_wgs84():
    return Transformer.from_crs(LOCAL, "EPSG:4326", always_xy=True)


def dem_window():
    """Read (and cache) only the part of the tile that is needed."""
    path = ROOT / "data" / "dem_window.tif"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
            with rasterio.open("/vsicurl/" + DEM_URL) as src:
                w = from_bounds(LON - 0.01, LAT - 0.01, LON + 0.01, LAT + 0.01,
                                src.transform).round_offsets().round_lengths()
                data = src.read(1, window=w)
                prof = dict(driver="GTiff", height=data.shape[0], width=data.shape[1],
                            count=1, dtype=data.dtype, crs=src.crs,
                            transform=src.window_transform(w), compress="deflate")
        with rasterio.open(path, "w", **prof) as dst:
            dst.write(data, 1)
    with rasterio.open(path) as src:
        return src.read(1).astype(float), src.transform


def sampler():
    """Bilinear height at local (x, y)."""
    z, tr = dem_window()
    inv, back = ~tr, to_wgs84()

    def height(x, y):
        lon, lat = back.transform(np.asarray(x, float), np.asarray(y, float))
        c, r = inv * (np.asarray(lon), np.asarray(lat))
        c, r = c - 0.5, r - 0.5      # pixel centres
        c0, r0 = np.floor(c).astype(int), np.floor(r).astype(int)
        fc, fr = c - c0, r - r0
        return ((z[r0, c0] * (1 - fc) + z[r0, c0 + 1] * fc) * (1 - fr)
                + (z[r0 + 1, c0] * (1 - fc) + z[r0 + 1, c0 + 1] * fc) * fr)
    return height


def sun_vector(hour, lat=LAT, dec=DECLINATION):
    """Unit vector towards the sun (east, north, up) for local solar time."""
    h, p, d = math.radians(15 * (hour - 12)), math.radians(lat), math.radians(dec)
    return (-math.cos(d) * math.sin(h),
            math.cos(p) * math.sin(d) - math.sin(p) * math.cos(d) * math.cos(h),
            math.sin(p) * math.sin(d) + math.cos(p) * math.cos(d) * math.cos(h))


def write_context(height, z0):
    """Closed OBJ of the terrain around the plot, on a 25 m grid."""
    n = int(CONTEXT / 25) + 1
    ax = np.linspace(-CONTEXT / 2, CONTEXT / 2, n)
    gx, gy = np.meshgrid(ax, ax)
    top = height(gx, gy) - z0
    base = float(top.min()) - 15.0
    out = [f"v {x:.3f} {y:.3f} {z:.3f}" for x, y, z in zip(gx.flat, gy.flat, top.flat)]
    out += [f"v {x:.3f} {y:.3f} {base:.3f}" for x, y in zip(gx.flat, gy.flat)]
    t = lambda i, j: j * n + i + 1
    b = lambda i, j: t(i, j) + n * n
    for j in range(n - 1):
        for i in range(n - 1):
            p, q, r, s = (i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)
            out += [f"f {t(*p)} {t(*q)} {t(*r)}", f"f {t(*p)} {t(*r)} {t(*s)}",
                    f"f {b(*p)} {b(*r)} {b(*q)}", f"f {b(*p)} {b(*s)} {b(*r)}"]
    ring = ([(i, 0) for i in range(n - 1)] + [(n - 1, j) for j in range(n - 1)]
            + [(i, n - 1) for i in range(n - 1, 0, -1)] + [(0, j) for j in range(n - 1, 0, -1)])
    for k, p in enumerate(ring):
        q = ring[(k + 1) % len(ring)]
        out += [f"f {b(*p)} {b(*q)} {t(*q)}", f"f {b(*p)} {t(*q)} {t(*p)}"]
    (ROOT / "data" / "context.obj").write_text("\n".join(out) + "\n")
    return float(top.min()), float(top.max())


def main():
    height = sampler()
    g = np.linspace(-FIT / 2, FIT / 2, 21)
    x, y = (a.ravel() for a in np.meshgrid(g, g))
    z = height(x, y)
    (gx, gy, z0), *_ = np.linalg.lstsq(np.c_[x, y, np.ones_like(x)], z, rcond=None)
    res = z - (gx * x + gy * y + z0)
    inside = (abs(x) <= PLOT / 2) & (abs(y) <= PLOT / 2)
    lo, hi = write_context(height, z0)
    e, n = Transformer.from_crs("EPSG:4326", "EPSG:9377", always_xy=True).transform(LON, LAT)
    suns = {}
    for name, hour in SOLAR_TIMES.items():
        v = sun_vector(hour)
        suns[name] = dict(solar_hour=hour, vector=[round(c, 6) for c in v],
                          elevation_deg=round(math.degrees(math.asin(v[2])), 2),
                          azimuth_deg=round(math.degrees(math.atan2(v[0], v[1])) % 360, 2))
    site = dict(
        name="La Victoria, Valle del Cauca, Colombia (demonstration point)",
        lat=LAT, lon=LON, epsg9377=[round(e, 2), round(n, 2)], elevation_m=round(z0, 2),
        slope_east=round(gx, 5), slope_north=round(gy, 5),
        slope_percent=round(100 * math.hypot(gx, gy), 2),
        fit_window_m=FIT, fit_rms_m=round(float(res.std()), 3),
        plot_residual_m=[round(float(res[inside].min()), 2), round(float(res[inside].max()), 2)],
        context_relief_m=[round(lo, 2), round(hi, 2)], day=DAY, suns=suns, dem=DEM_URL)
    (ROOT / "data" / "site.json").write_text(json.dumps(site, indent=2) + "\n")
    print(json.dumps(site, indent=2))


if __name__ == "__main__":
    main()
