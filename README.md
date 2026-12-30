# Bob-SolarLab

[Español](README.es.md) · [Live page](https://nes-curly13.github.io/bob-solarlab/)

Developed by Nestor Giraldo ([GitHub](https://github.com/Nes-Curly13), [LinkedIn](https://www.linkedin.com/in/nestorgiraldo/)) with the help of
[Claude Code](https://claude.com/claude-code), Anthropic's AI coding agent, which wrote the code and ran the checks.

An experiment to test the modelling reach of [Bob](https://github.com/Bndrwe/bob), a new 3D engine driven by short
scripts. The test case is a solar park on real terrain in La Victoria, Valle del Cauca, Colombia: from elevation data
to a checked parametric model, measured shadows and a **theoretical digital twin** of its production.

![Medium scenario](renders/hero.png)

## Results

| Scenario | Row pitch | Modules | Ground covered | No row shade on 21 Dec (solar time) | Energy per year (theoretical) | Lost to row shade |
|---|---|---|---|---|---|---|
| Compact | 3.0 m | 2,280 | 56.7 % | 07:47 to 16:37 | 1,981 MWh | 0.22 % |
| Medium | 4.0 m | 1,748 | 43.5 % | 06:57 to 17:26 | 1,526 MWh | 0.02 % |
| Wide | 5.5 m | 1,292 | 32.2 % | 06:40 to 17:43 | 1,129 MWh | 0.00 % |

At this latitude the tight layout wins on energy from the same plot. Wide rows buy room to work.

Energy depends strongly on the weather source. With NASA POWER unadjusted (the low case) the three scenarios give
1,322, 1,019 and 754 MWh. The ranking and the shade conclusion hold in both cases.

![The compact park through a day, modules coloured by power](renders/twin_day.gif)

Tables: [scenarios](results/scenarios.csv), [shading](results/shading.csv),
[shade window](results/shade_window.csv), [shade validation](results/shade_validation.csv),
[energy](results/energy.csv), [energy by month](results/energy_monthly.csv),
[check against the Global Solar Atlas](results/energy_check.csv).

## What Bob did well, and where it stops

- The park builds in hundredths of a second and exports to a GLB of about 100 KB.
- Design rules live in the script: a colliding row or a table in a road stops the build with a reason.
- Its visibility count works as a measuring instrument for shade.
- It has no GIS and no energy physics. Python covers both.
- It is young, and its Windows build is labelled experimental. Bob 1.4 frames orthographic views by the scene's
  bounding sphere. That is undocumented, was found by testing, and may change in other versions.

## Run it

Windows, with Python 3.12 and Bob 1.4 (`bob.exe` and `bob-live.py`, both placed by
[Bob's installer](https://github.com/Bndrwe/bob#how-to-use-it)):

```powershell
.\run.ps1                 # everything, about 3 to 10 minutes on a 12-thread laptop, mostly path tracing
.\run.ps1 models shade    # only some stages: site models shade energy renders pages
```

One scenario straight from Bob, with any parameter replaced:

```powershell
bob eval --scene --out park.glb --set pitch=3.5 --set tilt=10 src/solar_park.pipe
```

Changing `tilt` or the module size this way affects only that model. The shade and energy calculations have their own
copy of those constants in `scripts/build.py`.

| Path | Content |
|---|---|
| `src/solar_park.pipe`, `src/context.pipe` | The park, and the plot in 1 × 1 km of relief, in Bob's language |
| `scripts/site_data.py` | DEM window, fitted plane, sun vectors, EPSG:9377 coordinates |
| `scripts/build.py` | Runs Bob, predicts and measures shade, writes tables, GeoJSON and pages |
| `scripts/energy.py` | Hourly production, shade validation, power-coloured animation |
| `models/`, `renders/`, `results/`, `gis/` | GLB models, PNG and GIF, CSV tables, GeoJSON layers (WGS 84) |
| `docs/` | Static site in English and Spanish with 3D viewers and the interactive twin, ready for GitHub Pages |

## Method

- **Site.** 4.5200° N, 76.0340° W, 923.6 m. A plane fitted to a 200 m window of Copernicus GLO-30 gives a 5.05 %
  slope, rising mostly to the east (RMS residual 1.62 m).
- **Park.** 100 × 100 m, 2.28 × 1.13 m modules in portrait at 15°, facing south, in tables of 19, with a 4 m perimeter
  road and a 4 m central road. The script asserts sizes, clearances and post embedment.
- **Shade.** Predicted with a 2D section across two rows on the slope. Measured with an orthographic camera in Bob that
  looks from the sun: glass it cannot see is in shade. At 24 further sun positions through the year, 23 agree within one
  point of shaded glass. The other differs by 4.9 points at 89° incidence, where hardly any direct light enters.
- **Weather.** NASA POWER, hourly, 2021 to 2025. Its solar cell of 1° mixes the valley with cloudy mountains and gives
  26 % less global irradiation than the Global Solar Atlas here. The reference case bends the hourly pattern to the
  yearly totals of the atlas, never above a clear sky. The low case is POWER as it is.
- **Production.** pvlib: Hay-Davies transposition, Fresnel reflection, Faiman cell temperature, PVWatts DC and inverter.
  Assumed: 550 W modules, -0.35 %/K, DC/AC ratio 1.2, about 10 % system losses. Row shade is counted per module half,
  which is stricter than counting shaded area. Hills within 950 m block the low sun.
- **Cross-check.** The unshaded yield of the reference case is 1,590 kWh/kWp, 3.7 % below the atlas estimate of 1,651.
  The two are not fully independent, because the reference case takes its yearly irradiation from the atlas.

## Limits

- A real digital twin is fed by a working plant. This one has no plant behind it: it replays 2025 weather through a
  physical model. The production figures are **not validated** and are no basis for an investment.
- The location is a demonstration point. Ownership, land use, flooding and grid access were not studied. The project has
  no link to any existing solar park.
- GLO-30 is a 30 m *surface* model that includes vegetation and buildings. The plot is treated as graded: the DEM departs
  from the plane by -1.8 to +2.5 m inside it.
- The 21 December shade window assumes a flat horizon. The energy model does include the nearby hills.
- The structure is illustrative and was not engineered.

## Credits

Hourly weather: NASA Langley Research Center, POWER Project. Yearly solar resource: Global Solar Atlas, The World Bank
Group and Solargis, CC BY 4.0. Energy model built on pvlib.

Terrain: produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018
provided under COPERNICUS by the European Union and ESA; all rights reserved. The organisations in charge of the
Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30.

## License

This project is under the [MIT license](LICENSE). The third-party data in `data/`, and what is derived from it, keeps the
terms of its sources, listed above. Bob is a separate project, also MIT licensed.
