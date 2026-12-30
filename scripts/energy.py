"""Theoretical hourly production of the three scenarios (the "twin" layer).

Weather: NASA POWER, hourly, 2021-2025. Its 1 degree solar cell mixes the valley with cloudy
mountains and gives far less sun than the Global Solar Atlas, so there are two cases:
  reference  the hourly pattern of POWER, bent to the yearly totals of the atlas
  low        POWER as it is
PV chain: pvlib. Row shade: the geometry in build.py, which is checked against Bob's own model.
Nothing here is calibrated on a real plant.
"""
import json
import math
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pvlib

from build import MOD_L, PER_TABLE, PLOT, ROOT, SCENARIOS, TILT, layout, predict, site, write_csv
from site_data import LAT, LON, sampler

YEARS = range(2021, 2026)
TWIN_YEAR = 2025
MODULE_WP = 550.0        # assumed: typical for a 2.28 x 1.13 m half-cut module
GAMMA = -0.0035          # power per kelvin
DC_AC = 1.2
INVERTER_EFF = 0.98
ALBEDO = 0.2
LOSSES = dict(soiling=2, shading=0, snow=0, mismatch=2, wiring=2, connections=0.5,
              lid=1.5, nameplate_rating=1, age=0, availability=1)      # percent
FIELDS = dict(ALLSKY_SFC_SW_DWN="ghi", ALLSKY_SFC_SW_DNI="dni", ALLSKY_SFC_SW_DIFF="dhi",
              T2M="temp", WS10M="wind")
WEATHER = ROOT / "data/weather_2021_2025.csv.gz"
ATLAS = ROOT / "data/global_solar_atlas.json"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "generic-client"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def weather():
    """Hourly means, indexed by the UTC start of the hour. Cached in data/."""
    if not WEATHER.exists():
        def year(y):
            return fetch("https://power.larc.nasa.gov/api/temporal/hourly/point?parameters=" + ",".join(FIELDS)
                         + f"&community=RE&longitude={LON}&latitude={LAT}&start={y}0101&end={y}1231"
                         "&format=JSON&time-standard=UTC")
        with ThreadPoolExecutor(3) as pool:
            years = list(pool.map(year, YEARS))
        df = pd.concat(pd.DataFrame(d["properties"]["parameter"]) for d in years).rename(columns=FIELDS)
        if (df <= -900).any().any():
            raise SystemExit("NASA POWER has gaps in this period")
        # air temperature from the height of the weather cell to the height of the site
        df["temp"] += 0.0065 * (years[0]["geometry"]["coordinates"][2] - site()["elevation_m"])
        df.round(2).to_csv(WEATHER, index_label="utc")
    df = pd.read_csv(WEATHER, dtype={"utc": str}, index_col="utc")
    df.index = pd.to_datetime(df.index, format="%Y%m%d%H", utc=True)
    return df


def atlas():
    """Long-term yearly values of the Global Solar Atlas, an independent source."""
    if not ATLAS.exists():
        data = fetch(f"https://api.globalsolaratlas.info/data/lta?loc={LAT},{LON}")
        ATLAS.write_text(json.dumps(data["annual"]["data"], indent=2) + "\n")
    return json.loads(ATLAS.read_text())


def to_atlas(df, s):
    """Bend hourly weather to the yearly totals of the atlas.

    Beam: clear-sky share k becomes k**p, with one p for all hours, so no hour exceeds a clear sky.
    Diffuse: one factor. Global follows from the two.
    """
    goal, n, out = atlas(), len(YEARS), df.copy()
    mid = df.index + pd.Timedelta("30min")
    clear = pvlib.location.Location(LAT, LON, altitude=s["elevation_m"]).get_clearsky(mid)["dni"].to_numpy()
    cosz = np.sin(np.radians(pvlib.solarposition.get_solarposition(mid, LAT, LON)["elevation"])).clip(0).to_numpy()
    k = np.divide(df["dni"].to_numpy(), clear, out=np.zeros(len(df)), where=clear > 1).clip(0, 1)
    lo, hi = 0.05, 3.0
    for _ in range(40):
        p = (lo + hi) / 2
        lo, hi = (p, hi) if (clear * k ** p * (k > 0)).sum() / 1000 / n > goal["DNI"] else (lo, p)
    out["dni"] = clear * k ** p * (k > 0)
    out["dhi"] = df["dhi"] * goal["DIF"] / (df["dhi"].sum() / 1000 / n)
    out["ghi"] = out["dhi"] + out["dni"] * cosz
    return out


def horizon(s):
    """Height angle of the terrain within 950 m of the plot centre, for every degree of azimuth."""
    h, d, out = sampler(), np.arange(60, 951, 10.0), []
    for az in np.radians(np.arange(361)):
        z = h(d * np.sin(az), d * np.cos(az)) - s["elevation_m"] - 1
        out.append(max(0.0, float(np.degrees(np.arctan2(z, d)).max())))
    return np.array(out)


def orientation(s):
    """Tilt and azimuth of the module plane once the table follows the ground eastwards."""
    a, g = math.radians(TILT), math.atan(s["slope_east"])
    n = (-math.cos(a) * math.sin(g), -math.sin(a), math.cos(a) * math.cos(g))
    return math.degrees(math.acos(n[2])), math.degrees(math.atan2(n[0], n[1])) % 360


def conditions(df, s, hills):
    """Sun position at mid-hour and irradiance on an unshaded module plane."""
    sun = pvlib.solarposition.get_solarposition(df.index + pd.Timedelta("30min"), LAT, LON, s["elevation_m"])
    sun.index = df.index
    tilt, az = orientation(s)
    el, sa = np.radians(sun["elevation"]), np.radians(sun["azimuth"])
    c = pd.DataFrame(dict(elevation=sun["elevation"], azimuth=sun["azimuth"], sx=np.cos(el) * np.sin(sa),
                          sy=np.cos(el) * np.cos(sa), sz=np.sin(el)), index=df.index)
    dni = df["dni"].where(sun["elevation"] > np.interp(sun["azimuth"], np.arange(361), hills), 0.0)
    extra = pvlib.irradiance.get_extra_radiation(df.index)
    poa = pvlib.irradiance.get_total_irradiance(tilt, az, sun["apparent_zenith"], sun["azimuth"], dni, df["ghi"],
                                                df["dhi"], dni_extra=extra, albedo=ALBEDO, model="haydavies").fillna(0.0)
    aoi = pvlib.irradiance.aoi(tilt, az, sun["apparent_zenith"], sun["azimuth"])
    diffuse = pvlib.iam.marion_diffuse("physical", tilt)
    c["poa"] = poa["poa_global"]
    c["beam"] = poa["poa_direct"] * pvlib.iam.physical(aoi).fillna(0.0)
    c["sky"] = poa["poa_sky_diffuse"] * diffuse["sky"]
    c["ground"] = poa["poa_ground_diffuse"] * diffuse["ground"]
    return c


def row_shade(c, pitch, s):
    """Shaded glass share, and the share of beam power lost if each half of a half-cut module
    drops out as soon as shade touches it (modules in portrait: shade rises from the low edge)."""
    area, step = np.zeros(len(c)), np.zeros(len(c))
    for i, vec in zip(np.flatnonzero(c["beam"] > 0), c.loc[c["beam"] > 0, ["sx", "sy", "sz"]].to_numpy()):
        if vec[2] <= s["slope_east"] * vec[0] + s["slope_north"] * vec[1]:
            area[i] = step[i] = 1.0          # the sun is below the plane of the plot
            continue
        depth, park = predict(pitch, vec, s)
        if depth > 0:
            area[i], step[i] = park, math.ceil(2 * depth) / 2 * park / depth
    return area, step


def power(c, df, beam_kept, sky_kept, kwp):
    """AC power in kW."""
    light = c["beam"] * beam_kept + c["sky"] * sky_kept + c["ground"]
    cell = pvlib.temperature.faiman(light, df["temp"], df["wind"])
    dc = pvlib.pvsystem.pvwatts_dc(light, cell, kwp, GAMMA) * (1 - pvlib.pvsystem.pvwatts_losses(**LOSSES) / 100)
    ac = pvlib.inverter.pvwatts(dc, kwp / DC_AC / INVERTER_EFF, INVERTER_EFF)
    return ac.fillna(0.0).clip(lower=0.0), cell


def sky_kept(pitch):
    """Sky light left between long rows (Passias and Källbäck)."""
    angle = pvlib.shading.masking_angle_passias(TILT, MOD_L / pitch)
    return 1 - float(pvlib.shading.sky_diffuse_passias(angle))


def main():
    s, low = site(), weather()
    hills, local, n = horizon(s), low.index.tz_convert("Etc/GMT+5"), len(YEARS)
    table, monthly, check, twin = [], [], [], {}
    for case, df in (("reference", to_atlas(low, s)), ("low", low)):
        c = conditions(df, s, hills)
        yearly_poa = c["poa"].sum() / 1000 / n
        free, _ = power(c, df, 1.0, 1.0, 1.0)
        for name, pitch in SCENARIOS.items():
            modules = len(layout(pitch)[2]) * 4 * PER_TABLE
            kwp = modules * MODULE_WP / 1000
            area, step = row_shade(c, pitch, s)
            kept = sky_kept(pitch)
            ac, _ = power(c, df, 1 - step, kept, kwp)
            gentle, _ = power(c, df, 1 - area, kept, kwp)
            unshaded, _ = power(c, df, 1.0, kept, kwp)
            per_year = ac.groupby(local.year).sum().loc[list(YEARS)] / 1000
            energy = ac.sum() / 1000 / n
            loss = lambda a, b: round(float(100 * (1 - a.sum() / b.sum())), 2)
            table.append(dict(
                weather=case, scenario=name, pitch_m=pitch, modules=modules, dc_kwp=round(kwp, 1),
                ac_kw=round(kwp / DC_AC, 1), energy_mwh_year=round(float(energy), 1),
                lowest_year_mwh=round(float(per_year.min()), 1), highest_year_mwh=round(float(per_year.max()), 1),
                yield_kwh_per_kwp=round(1000 * energy / kwp),
                performance_ratio=round(float(1000 * energy / kwp / yearly_poa), 3),
                row_shade_loss_pct=loss(ac, unshaded), row_shade_loss_if_linear_pct=loss(gentle, unshaded),
                sky_masking_loss_pct=loss(unshaded, free * kwp),
                capacity_factor_ac_pct=round(float(100 * energy * 1000 / (kwp / DC_AC * 8766)), 1)))
            if case == "reference":
                by_month = ac.groupby(local.month).sum() / 1000 / n
                monthly += [dict(scenario=name, month=m, energy_mwh=round(float(v), 2)) for m, v in by_month.items()]
                twin[name] = dict(ac=ac, area=area, kwp=kwp)
        if case == "reference":
            export_twin(df, c, twin, monthly, local, s)
        gsa = atlas()
        check += [dict(weather=case, quantity=q, unit=u, this_model=round(float(a), 1),
                       global_solar_atlas=round(gsa[k], 1), difference_pct=round(float(100 * (a / gsa[k] - 1)), 1))
                  for q, u, a, k in (
                      ("GHI", "kWh/m2/year", df["ghi"].sum() / 1000 / n, "GHI"),
                      ("DNI", "kWh/m2/year", df["dni"].sum() / 1000 / n, "DNI"),
                      ("DHI", "kWh/m2/year", df["dhi"].sum() / 1000 / n, "DIF"),
                      ("Yield without row shade", "kWh/kWp/year", free.sum() / n, "PVOUT_csi"))]
    write_csv("energy.csv", table)
    write_csv("energy_monthly.csv", monthly)
    write_csv("energy_check.csv", check)
    for r in table + check:
        print(*r.values(), sep="  ")

def export_twin(df, c, twin, monthly, local, s):
    """Daylight hours of one year for the page. A script and not JSON, so the page also opens from disk."""
    use = (local.year == TWIN_YEAR) & (local.hour >= 6) & (local.hour < 18)
    ints = lambda v: [int(round(x)) for x in np.asarray(v)[use]]
    # profile = ground-relative height gained per metre south, the slope of the ray in the row section
    rise = c["sz"] - s["slope_east"] * c["sx"]
    data = dict(year=TWIN_YEAR, firstHour=6, hours=12, tilt=TILT, moduleLength=MOD_L, slopeNorth=s["slope_north"],
                ghi=ints(df["ghi"]), temp=[round(float(x), 1) for x in df["temp"][use]],
                elevation=[round(float(x), 1) for x in c["elevation"][use]],
                direct=[int(x > 0) for x in c["beam"][use]],
                south=[round(float(-x), 3) for x in c["sy"][use]], rise=[round(float(x), 3) for x in rise[use]],
                scenarios={n: dict(pitch=SCENARIOS[n], kwp=round(t["kwp"], 1), acMax=round(t["kwp"] / DC_AC, 1),
                                   ac=ints(t["ac"]), months=[r["energy_mwh"] for r in monthly if r["scenario"] == n],
                                   shade=[round(float(100 * x), 1) for x in t["area"][use]])
                           for n, t in twin.items()})
    out = ROOT / "docs/data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "twin.js").write_text("const TWIN = " + json.dumps(data, separators=(",", ":")) + ";\n")


def validate():
    """Compare the shade used in the energy model with Bob's view from the sun, at 24 hours of the
    twin year: per scenario 5 random hours with row shade and 3 without."""
    from build import measure
    s, df = site(), weather()
    c = conditions(to_atlas(df, s), s, horizon(s))
    c = c[(c.index.year == TWIN_YEAR) & (c["elevation"] > 4) & (c["elevation"] < 40)]
    rng, jobs = np.random.default_rng(7), []
    for name, pitch in SCENARIOS.items():
        depth = np.array([predict(pitch, v, s)[0] for v in c[["sx", "sy", "sz"]].to_numpy()])
        for pool, count in ((np.flatnonzero(depth > 0), 5), (np.flatnonzero(depth == 0), 3)):
            for i in sorted(rng.choice(pool, count, replace=False)):
                r = c.iloc[i]
                jobs.append((name, pitch, c.index[i].strftime("%Y-%m-%d %H:30"), dict(
                    vector=[round(float(r[k]), 6) for k in ("sx", "sy", "sz")],
                    elevation_deg=round(float(r["elevation"]), 2), azimuth_deg=round(float(r["azimuth"]), 2)), s))
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(measure, jobs))
    rows = [{("utc" if k == "solar_time" else k): v for k, v in r.items()} for r in rows]
    write_csv("shade_validation.csv", rows)
    gap = np.array([r["measured_park_pct"] - r["predicted_park_pct"] for r in rows])
    print(f"{len(rows)} sun positions: mean difference {gap.mean():.2f}, RMS {np.sqrt((gap ** 2).mean()):.2f}, "
          f"largest {abs(gap).max():.2f} points of shaded glass")


RAMP = ["#14244a", "#0e3d7e", "#1757ac", "#2370cd", "#338ced", "#6aabf1", "#9dc8f7", "#cce3fd"]


def twin_gif():
    """The compact park through its best December day, with the modules coloured by power in Bob."""
    import tempfile
    from PIL import Image, ImageDraw, ImageFont
    from build import PARK, RENDERS, bob, ground, sun
    s, pitch = site(), SCENARIOS["compact"]
    df = to_atlas(weather(), s)
    df = df[(df.index >= f"{TWIN_YEAR}-12-01 05:00") & (df.index < f"{TWIN_YEAR}-12-31 05:00")]
    c = conditions(df, s, horizon(s))
    kwp = len(layout(pitch)[2]) * 4 * PER_TABLE * MODULE_WP / 1000
    ac, _ = power(c, df, 1 - row_shade(c, pitch, s)[1], sky_kept(pitch), kwp)
    local = df.index.tz_convert("Etc/GMT+5")
    best = ac.groupby(local.date).sum().idxmax()
    use = (local.date == best) & (local.hour >= 6) & (local.hour < 18)
    times = np.arange(6.5, 17.51, 0.5)
    curve, top = np.interp(times, local.hour[use] + 0.5, ac[use].to_numpy()), kwp / DC_AC
    stamp = pd.DatetimeIndex([pd.Timestamp(best).tz_localize("Etc/GMT+5") + pd.Timedelta(minutes=round(60 * t))
                              for t in times])
    pos = pvlib.solarposition.get_solarposition(stamp, LAT, LON)
    text = lambda d, at, t, size, fill: d.text(at, t, font=ImageFont.load_default(size), fill=fill)
    W, H, P = 800, 450, 110
    px = lambda t: 70 + (t - 6.5) / 11 * (W - 100)
    py = lambda v: H + P - 24 - v / top * (P - 44)
    line, frames = [(px(a), py(b)) for a, b in zip(times, curve)], []
    with tempfile.TemporaryDirectory() as tmp:
        for k, t in enumerate(times):
            el, az = math.radians(pos["elevation"].iloc[k]), math.radians(pos["azimuth"].iloc[k])
            vec = math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el)
            tone = RAMP[min(len(RAMP) - 1, int(curve[k] / top * len(RAMP)))]
            f = Path(tmp) / f"{k}.png"
            bob(PARK, "--fast", "--render", f, "--size", f"{W}x{H}",
                sets=dict(pitch=pitch, checks=0, module_color=f'"{tone}"', **ground(s), **sun([round(x, 6) for x in vec])))
            im = Image.new("RGB", (W, H + P), "white")
            im.paste(Image.open(f).convert("RGB"), (0, 0))
            d = ImageDraw.Draw(im)
            d.line([(px(6.5), py(0)), (px(17.5), py(0))], fill="#c2c2c2")
            d.line(line, fill="#9dc8f7", width=2)
            if k:
                d.line(line[:k + 1], fill="#257de0", width=3)
            x, y = line[k]
            d.ellipse([x - 5, y - 5, x + 5, y + 5], fill="#257de0", outline="white")
            for a in (8, 10, 12, 14, 16):
                text(d, (px(a) - 16, H + P - 21), f"{a:02d}:00", 13, "#666666")
            d.rectangle((0, 0, 330, 36), fill=(20, 28, 40))
            text(d, (10, 7), f"{best}  {int(t):02d}:{int(t % 1 * 60):02d}   {curve[k]:,.0f} kW", 18, "white")
            for j, tone in enumerate(RAMP):
                d.rectangle((W - 230 + j * 18, 12, W - 213 + j * 18, 24), fill=tone)
            text(d, (W - 230, 27), "0", 13, "#191919")
            text(d, (W - 130, 27), f"{top:,.0f} kW", 13, "#191919")
            # keep the chart colours exact: a GIF frame has only 256
            inks = RAMP + ["#257de0", "#c2c2c2", "#666666", "#191919", "#ffffff", "#141c28"]
            table = im.quantize(256 - len(inks)).getpalette()[:3 * (256 - len(inks))]
            table += [v for ink in inks for v in bytes.fromhex(ink[1:])]
            palette = Image.new("P", (1, 1))
            palette.putpalette(table)
            frames.append(im.quantize(palette=palette, dither=Image.Dither.NONE))
    frames[0].save(RENDERS / "twin_day.gif", save_all=True, append_images=frames[1:], duration=300, loop=0)


if __name__ == "__main__":
    import sys
    for step in sys.argv[1:] or ["main", "validate"]:
        dict(main=main, validate=validate, gif=twin_gif)[step]()
