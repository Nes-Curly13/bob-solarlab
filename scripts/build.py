"""Rebuild every Bob-SolarLab result. Bob does the modelling, checks, renders and exports;
Python passes site values, predicts shading analytically and writes tables.

    python scripts/build.py [site] [models] [shade] [energy] [renders] [pages]     (no stage: all)
"""
import csv
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARK, CONTEXT = ROOT / "src/solar_park.pipe", ROOT / "src/context.pipe"
MODELS, RENDERS, RESULTS, GIS, DOCS = (ROOT / d for d in
                                       ("models", "renders", "results", "gis", "docs"))
SCENARIOS = {"compact": 3.0, "medium": 4.0, "wide": 5.5}
TILT, MOD_L, MOD_W, MOD_T, GAP, PER_TABLE = 15.0, 2.28, 1.13, 0.035, 0.02, 19
ROAD, TABLE_GAP, PLOT = 4.0, 0.3, 100.0
SUN_PX = 4000                 # image side for the view from the sun
TIMING_RUNS = 5
installed = Path.home() / ".local/bin" / ("bob.exe" if os.name == "nt" else "bob")
BOB = os.environ.get("BOB") or shutil.which("bob.exe") or shutil.which("bob") or str(installed)


def bob(script, *args, sets=None):
    cmd = [BOB, "eval", "--json", *map(str, args)]
    for k, v in (sets or {}).items():
        cmd += ["--set", f"{k}={v}"]
    r = subprocess.run(cmd + [str(script)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    try:
        d = json.loads(r.stdout)
    except ValueError:
        raise SystemExit(f"bob gave no JSON: {r.stdout[-500:]} {r.stderr[-500:]}")
    if not d["ok"]:
        raise SystemExit(f"{script}: {d['error']}")
    return d


def site():
    return json.loads((ROOT / "data/site.json").read_text())


def ground(s):
    return dict(slope_e=s["slope_east"], slope_n=s["slope_north"])


def sun(vec):
    return dict(zip(("sun_x", "sun_y", "sun_z"), vec))


def layout(pitch):
    """Table centres; same rules as solar_park.pipe, used for prediction and GeoJSON."""
    length = PER_TABLE * (MOD_W + GAP) - GAP
    rows = math.floor((PLOT - 2 * ROAD - MOD_L * math.cos(math.radians(TILT))) / pitch + 1e-6) + 1
    x1 = ROAD / 2 + 0.02 + length / 2
    x2 = x1 + length + TABLE_GAP
    return length, [-x2, -x1, x1, x2], [(j - (rows - 1) / 2) * pitch for j in range(rows)]


def predict(pitch, vec, s):
    """(shaded fraction of an inner row's module depth, shaded fraction of the whole park).

    Section across the rows, with the ray first slid along the sloping row direction.
    The park value drops the unshaded first row and the row ends the shadow slides past.
    """
    gx, gy = s["slope_east"], s["slope_north"]
    sx, sy, sz = vec
    south, rise = -sy, sz - gx * sx
    c, k = math.cos(math.radians(TILT)), math.sin(math.radians(TILT))
    if south <= 0:
        return 0.0, 0.0
    e = rise / south                                   # height lost per metre north
    # top edge of the southern row, seen from this row's lower edge
    y0, z0 = -pitch + MOD_L * c, MOD_L * k - gy * pitch
    t = (z0 + e * y0) / (k + e * c)                    # distance up the module
    depth = min(max(t / MOD_L, 0.0), 1.0)
    if depth == 0:
        return 0.0, 0.0
    length, xs, ys = layout(pitch)
    slide = -sx / south * (t / 2 * c - y0)             # sideways travel of the shadow
    spans = [(x - length / 2, x + length / 2) for x in xs]
    lit = sum(max(0, min(b, d + slide) - max(a, q + slide)) for a, b in spans for q, d in spans)
    return depth, depth * (len(ys) - 1) / len(ys) * lit / (4 * length)


def stage_site():
    subprocess.run([sys.executable, ROOT / "scripts/site_data.py"], check=True, stdout=subprocess.DEVNULL)


def stage_energy():
    subprocess.run([sys.executable, ROOT / "scripts/energy.py"], check=True)


def stage_models():
    MODELS.mkdir(exist_ok=True), RESULTS.mkdir(exist_ok=True), GIS.mkdir(exist_ok=True)
    s, table = site(), []
    for name, pitch in SCENARIOS.items():
        sets = dict(pitch=pitch, **ground(s))
        out = MODELS / f"{name}.glb"
        # one after another, on an otherwise idle machine
        times = [bob(PARK, "--scene", "--out", out, sets=sets)["elapsed_ms"] for _ in range(TIMING_RUNS)]
        quick = [bob(PARK, "--scene", "--out", out, sets=dict(checks=0, **sets))["elapsed_ms"]
                 for _ in range(TIMING_RUNS)]
        d = bob(PARK, "--scene", "--out", out, sets=sets)
        leaks = [n for n, p in d["parts"].items() if not p["watertight"]]
        if leaks or d.get("warnings"):
            raise SystemExit(f"{name}: leaks {leaks}, warnings {d.get('warnings')}")
        m = next(l for l in d["log"] if l.startswith("METRICS")).split()[1:]
        rows, tables, modules = map(int, m[:3])
        if tables != sum(n.startswith("glass_") for n in d["parts"]) or rows != len(layout(pitch)[2]):
            raise SystemExit(f"{name}: counts disagree")
        area = modules * MOD_L * MOD_W
        table.append(dict(
            scenario=name, pitch_m=pitch, gcr=round(MOD_L / pitch, 3), rows=rows, tables=tables,
            modules=modules, module_area_m2=round(area, 1),
            ground_covered_m2=round(area * math.cos(math.radians(TILT)), 1),
            ground_covered_pct=round(100 * area * math.cos(math.radians(TILT)) / PLOT ** 2, 1),
            clear_between_rows_m=round(float(m[3]), 3), clear_between_tables_m=round(float(m[4]), 3),
            clear_to_ground_m=round(float(m[5]), 3), clear_to_road_m=round(float(m[6]), 3),
            all_watertight=True, build_ms=round(statistics.median(quick)),
            build_with_checks_ms=round(statistics.median(times)), glb_kb=round(out.stat().st_size / 1024)))
        print(table[-1])
    write_csv("scenarios.csv", table)
    bob(CONTEXT, "--scene", "--out", MODELS / "context.glb", sets=context_sets(s))
    write_gis()


def context_sets(s):
    return dict(lift=round(s["plot_residual_m"][1] + 0.1, 2), **ground(s))


def write_gis():
    sys.path.insert(0, str(ROOT / "scripts"))
    from site_data import to_wgs84
    tr = to_wgs84()

    def feature(x0, x1, y0, y1, **props):
        ring = [tr.transform(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]
        return dict(type="Feature", properties=props, geometry=dict(
            type="Polygon", coordinates=[[[round(a, 8), round(b, 8)] for a, b in ring]]))

    def save(name, feats):
        (GIS / f"{name}.geojson").write_text(json.dumps(dict(type="FeatureCollection", features=feats)) + "\n")

    h, i, r = PLOT / 2, PLOT / 2 - ROAD, ROAD / 2
    save("plot", [feature(-h, h, -h, h, name="plot", area_m2=PLOT ** 2)])
    save("roads", [feature(-h, h, -h, -i, road="south"), feature(-h, h, i, h, road="north"),
                   feature(-h, -i, -i, i, road="west"), feature(i, h, -i, i, road="east"),
                   feature(-r, r, -i, i, road="central")])
    d = MOD_L * math.cos(math.radians(TILT)) / 2
    for name, pitch in SCENARIOS.items():
        length, xs, ys = layout(pitch)
        save(f"tables_{name}", [feature(x - length / 2, x + length / 2, y - d, y + d, row=j + 1, table=t + 1,
                                        modules=PER_TABLE, tilt_deg=TILT)
                                for j, y in enumerate(ys) for t, x in enumerate(xs)])


def write_csv(name, rows):
    with open(RESULTS / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def measure(job):
    """Shaded glass fraction, from the pixels of the glass that the sun can see."""
    name, pitch, when, info, s = job
    vec = info["vector"]
    d = bob(PARK, "--visibility", "--size", f"{SUN_PX}x{SUN_PX}",
            sets=dict(pitch=pitch, view=2, checks=0, **ground(s), **sun(vec)))
    seen = sum(p["visible_pixels"] for n, p in d["visibility"]["parts"].items() if n.startswith("glass_"))
    lo = [min(p["bbox_min"][i] for p in d["parts"].values()) for i in range(3)]
    hi = [max(p["bbox_max"][i] for p in d["parts"].values()) for i in range(3)]
    # Bob 1.4 frames an orthographic view by the scene's bounding sphere times 1.1 (found by test).
    px = 2 * 1.1 * math.dist(lo, hi) / 2 / SUN_PX
    a, g = math.radians(TILT), math.atan(s["slope_east"])
    normal = (-math.cos(a) * math.sin(g), -math.sin(a), math.cos(a) * math.cos(g))
    facing = sum(p * q for p, q in zip(normal, vec))
    # the glass stands 2 mm proud of its frame, and a low sun also sees those edges
    along = (math.cos(g), 0.0, math.sin(g))
    up = (-math.sin(a) * math.sin(g), math.cos(a), math.sin(a) * math.cos(g))
    w, l = MOD_W - 0.02, MOD_L - 0.02
    edges = 0.002 * (l * abs(sum(p * q for p, q in zip(along, vec))) + w * abs(sum(p * q for p, q in zip(up, vec))))
    expected = len(layout(pitch)[2]) * 4 * PER_TABLE * (l * w * facing + edges)
    row, park = predict(pitch, vec, s)
    return dict(scenario=name, pitch_m=pitch, solar_time=when, sun_elevation_deg=info["elevation_deg"],
                sun_azimuth_deg=info["azimuth_deg"], predicted_inner_row_pct=round(100 * row, 1),
                predicted_park_pct=round(100 * park, 1),
                measured_park_pct=round(100 * (1 - seen * px * px / expected), 1) + 0.0)


def stage_shade():
    RESULTS.mkdir(exist_ok=True)
    s = site()
    jobs = [(n, p, w, i, s) for n, p in SCENARIOS.items() for w, i in s["suns"].items()]
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(measure, jobs))
    write_csv("shading.csv", rows)
    shade_window(s)
    for r in rows:
        print(r)


def shade_window(s):
    """Minutes on 21 December when inner rows are partly shaded, for a flat horizon."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from site_data import sun_vector
    clock = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    rows = []
    for name, pitch in SCENARIOS.items():
        day = [m for m in range(300, 1140) if sun_vector(m / 60)[2] > 0]
        hit = [m for m in day if predict(pitch, sun_vector(m / 60), s)[0] > 0]
        rows.append(dict(scenario=name, pitch_m=pitch, clear_from=clock(max(m for m in hit if m < 720) + 1),
                         clear_until=clock(min(m for m in hit if m > 720) - 1),
                         shaded_minutes=len(hit), daylight_minutes=len(day)))
    write_csv("shade_window.csv", rows)


def stage_renders():
    RENDERS.mkdir(exist_ok=True)
    s = site()
    for name, pitch in SCENARIOS.items():
        for when, info in s["suns"].items():
            bob(PARK, "--render", RENDERS / f"shadow_{name}_{when}.png",
                "--spp", 32, sets=dict(pitch=pitch, view=1, study=1, checks=0, **ground(s), **sun(info["vector"])))
    afternoon = sun((-0.75, -0.5, 0.35))
    bob(PARK, "--render", RENDERS / "hero.png", "--size", "1920x1080", "--spp", 96,
        sets=dict(pitch=4.0, view=3, checks=0, **ground(s), **afternoon))
    bob(CONTEXT, "--render", RENDERS / "context.png", sets=context_sets(s))
    day_gif(s)
    subprocess.run([sys.executable, ROOT / "scripts/energy.py", "gif"], check=True)


def day_gif(s):
    from PIL import Image, ImageDraw, ImageFont
    sys.path.insert(0, str(ROOT / "scripts"))
    from site_data import sun_vector
    frames = []
    with tempfile.TemporaryDirectory() as tmp:
        for k in range(34):
            hour = 6.75 + k / 3
            f = Path(tmp) / f"{k}.png"
            bob(PARK, "--fast", "--render", f, "--size", "800x450",
                sets=dict(pitch=3.0, view=1, study=1, checks=0, **ground(s),
                          **sun([round(c, 6) for c in sun_vector(hour)])))
            im = Image.open(f).convert("RGB")
            m = round(hour * 60)
            d = ImageDraw.Draw(im)
            d.rectangle((0, 0, 330, 34), fill=(20, 28, 40))
            d.text((10, 7), f"21 Dec, solar time {m // 60:02d}:{m % 60:02d}, pitch 3.0 m",
                   font=ImageFont.load_default(16), fill="white")
            frames.append(im.quantize(128))
    frames[0].save(RENDERS / "day_compact.gif", save_all=True, append_images=frames[1:],
                   duration=160, loop=0, optimize=True)


def stage_pages():
    """Self-contained 3D pages, written by Bob's own viewer (bob-live --page)."""
    live = Path(os.environ.get("BOB_LIVE") or Path(BOB).parent / "bob-live.py")
    s = site()
    (DOCS / "view").mkdir(parents=True, exist_ok=True)
    (DOCS / ".nojekyll").touch()          # GitHub Pages: serve the files as they are
    jobs = [(n, PARK, dict(pitch=p, **ground(s))) for n, p in SCENARIOS.items()]
    jobs.append(("context", CONTEXT, context_sets(s)))
    with tempfile.TemporaryDirectory() as tmp:
        for name, src, sets in jobs:
            text = src.read_text(encoding="utf-8").split("\n")
            for k, v in sets.items():
                i = next(i for i, l in enumerate(text) if l.startswith(f"{k} = "))
                text[i] = f"{k} = {v}"
            script = Path(tmp) / f"{name}.pipe"
            script.write_text("\n".join(text), encoding="utf-8")
            subprocess.run([sys.executable, live, script, "--page", DOCS / "view" / f"{name}.html",
                            "--no-picture", "--cwd", ROOT], check=True, env={**os.environ, "BOB": BOB})
    (DOCS / "img").mkdir(exist_ok=True)
    for f in RENDERS.iterdir():
        shutil.copy2(f, DOCS / "img" / f.name)
    write_index()


def write_index():
    """Fill both landing pages, English and Spanish, with the numbers of this build."""
    read = lambda f: list(csv.DictReader(open(RESULTS / f, encoding="utf-8")))
    names = dict(compact="[[Compact||Compacto]]", medium="[[Medium||Medio]]", wide="[[Wide||Amplio]]")
    cases = dict(reference="[[Reference||Referencia]]", low="[[Low||Bajo]]")
    row = lambda *c: "<tr><th scope=row>" + c[0] + "</th>" + "".join(f"<td>{x}</td>" for x in c[1:]) + "</tr>"
    num = lambda x, d=0: f"§{float(x):,.{d}f}§"            # localised below
    window = {r["scenario"]: r for r in read("shade_window.csv")}
    fill = dict(
        park="\n".join(row(names[r["scenario"]], num(r["pitch_m"], 1) + " m", num(r["gcr"], 2), num(r["modules"]),
                           num(r["module_area_m2"]) + " m²", num(r["ground_covered_pct"], 1) + " %",
                           "{clear_from} – {clear_until}".format(**window[r["scenario"]])) for r in read("scenarios.csv")),
        shade="\n".join(row(names[r["scenario"]], f'{r["solar_time"][:2]}:{r["solar_time"][2:]}',
                            num(r["predicted_park_pct"], 1) + " %", num(r["measured_park_pct"], 1) + " %")
                        for r in read("shading.csv")),
        energy="\n".join(row(names[r["scenario"]], cases[r["weather"]], num(r["dc_kwp"]) + " kWp",
                             num(r["energy_mwh_year"]) + " MWh", num(r["yield_kwh_per_kwp"]) + " kWh/kWp",
                             num(r["row_shade_loss_pct"], 2) + " %", num(r["sky_masking_loss_pct"], 2) + " %")
                         for r in read("energy.csv")))
    page = (ROOT / "src/index.template.html").read_text(encoding="utf-8")
    for k, v in fill.items():
        page = page.replace("{{" + k + "}}", v)
    swap = str.maketrans(",.", ".,")
    for pick, root, out in ((1, "", DOCS / "index.html"), (2, "../", DOCS / "es/index.html")):
        text = re.sub(r"\[\[(.*?)\|\|(.*?)\]\]", lambda m: m[pick], page, flags=re.S)
        text = re.sub(r"§(.*?)§", lambda m: m[1].translate(swap) if pick == 2 else m[1], text)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text.replace("{{root}}", root), encoding="utf-8")


if __name__ == "__main__":
    stages = dict(site=stage_site, models=stage_models, shade=stage_shade, energy=stage_energy,
                  renders=stage_renders, pages=stage_pages)
    for stage in sys.argv[1:] or stages:
        print(f"== {stage}", flush=True)
        stages[stage]()
