# Bob-SolarLab

[English](README.md) · [Página en vivo](https://nes-curly13.github.io/bob-solarlab/es/index.html)

Desarrollado por Nestor Giraldo ([GitHub](https://github.com/Nes-Curly13), [LinkedIn](https://www.linkedin.com/in/nestorgiraldo/)) con ayuda de
[Claude Code](https://claude.com/claude-code), el agente de programación con IA de Anthropic, que escribió el código y ejecutó las
comprobaciones.

Un experimento para probar los alcances de modelado de [Bob](https://github.com/Bndrwe/bob), un motor 3D nuevo que
funciona con guiones cortos. El caso de prueba es un parque solar sobre terreno real en La Victoria, Valle del Cauca,
Colombia: desde los datos de elevación hasta un modelo paramétrico comprobado, sombras medidas y un **gemelo digital
teórico** de su producción.

![Escenario medio](renders/hero.png)

## Resultados

| Escenario | Distancia entre filas | Módulos | Suelo cubierto | Sin sombra entre filas el 21 dic (hora solar) | Energía al año (teórica) | Pérdida por sombra de filas |
|---|---|---|---|---|---|---|
| Compacto | 3,0 m | 2.280 | 56,7 % | 07:47 a 16:37 | 1.981 MWh | 0,22 % |
| Medio | 4,0 m | 1.748 | 43,5 % | 06:57 a 17:26 | 1.526 MWh | 0,02 % |
| Amplio | 5,5 m | 1.292 | 32,2 % | 06:40 a 17:43 | 1.129 MWh | 0,00 % |

En esta latitud, el diseño compacto produce más energía en el mismo lote. Las filas separadas dan espacio para trabajar.

La energía depende mucho de la fuente de clima. Con NASA POWER sin ajustar (el caso bajo), los tres escenarios dan
1.322, 1.019 y 754 MWh. El orden y la conclusión sobre la sombra se mantienen en ambos casos.

![El parque compacto durante un día, con los módulos coloreados según su potencia](renders/twin_day.gif)

Tablas: [escenarios](results/scenarios.csv), [sombras](results/shading.csv),
[horario sin sombra](results/shade_window.csv), [validación de sombras](results/shade_validation.csv),
[energía](results/energy.csv), [energía por mes](results/energy_monthly.csv),
[contraste con el Global Solar Atlas](results/energy_check.csv).

## Qué hizo bien Bob y dónde se queda corto

- El parque se genera en centésimas de segundo y se exporta a un GLB de unos 100 KB.
- Las reglas de diseño viven en el guion: una fila que choca o una mesa en un camino detienen la construcción y explican
  por qué.
- Su conteo de visibilidad sirve como instrumento para medir sombras.
- No tiene SIG ni física de energía. Python cubre ambas partes.
- Es joven, y su versión para Windows figura como experimental. Bob 1.4 encuadra las vistas ortográficas según la esfera
  que contiene la escena. No está documentado, lo descubrí con pruebas y puede cambiar en otras versiones.

## Cómo ejecutarlo

En Windows, con Python 3.12 y Bob 1.4 (`bob.exe` y `bob-live.py`, que deja listos el
[instalador de Bob](https://github.com/Bndrwe/bob#how-to-use-it)):

```powershell
.\run.ps1                 # todo, de 3 a 10 minutos en un portátil de 12 hilos, casi todo en renders
.\run.ps1 models shade    # solo algunas etapas: site models shade energy renders pages
```

Un escenario directamente desde Bob, cambiando cualquier parámetro:

```powershell
bob eval --scene --out parque.glb --set pitch=3.5 --set tilt=10 src/solar_park.pipe
```

Cambiar así `tilt` o el tamaño del módulo afecta solo a ese modelo. Los cálculos de sombra y energía tienen su propia copia
de esas constantes en `scripts/build.py`.

| Ruta | Contenido |
|---|---|
| `src/solar_park.pipe`, `src/context.pipe` | El parque, y el lote en 1 × 1 km de relieve, en el lenguaje de Bob |
| `scripts/site_data.py` | Recorte del DEM, plano ajustado, vectores solares, coordenadas EPSG:9377 |
| `scripts/build.py` | Ejecuta Bob, predice y mide sombras, escribe tablas, GeoJSON y páginas |
| `scripts/energy.py` | Producción horaria, validación de sombras, animación coloreada por potencia |
| `models/`, `renders/`, `results/`, `gis/` | Modelos GLB, PNG y GIF, tablas CSV, capas GeoJSON (WGS 84) |
| `docs/` | Sitio estático en español e inglés, con visores 3D y el gemelo interactivo, listo para GitHub Pages |

## Método

- **Sitio.** 4,5200° N, 76,0340° O, 923,6 m. Un plano ajustado a una ventana de 200 m de Copernicus GLO-30 da una
  pendiente de 5,05 %, que sube sobre todo hacia el este (residuo RMS de 1,62 m).
- **Parque.** 100 × 100 m, módulos de 2,28 × 1,13 m en vertical a 15°, orientados al sur, en mesas de 19, con camino
  perimetral y central de 4 m. El guion comprueba tamaños, holguras y empotramiento de los postes.
- **Sombra.** Se predice con un corte 2D por dos filas sobre la pendiente. Se mide con una cámara ortográfica en Bob que mira
  desde el sol: el vidrio que no ve está en sombra. En otras 24 posiciones del sol durante el año, 23 difieren un punto o
  menos de vidrio en sombra. La otra difiere 4,9 puntos con 89° de incidencia, cuando apenas entra luz directa.
- **Clima.** NASA POWER, por hora, de 2021 a 2025. Su celda solar de 1° mezcla el valle con montañas nubladas y da 26 %
  menos irradiación global que el Global Solar Atlas en este punto. El caso de referencia ajusta el patrón horario a los
  totales anuales del atlas, sin superar nunca un cielo despejado. El caso bajo es POWER sin ajustes.
- **Producción.** pvlib: transposición Hay-Davies, reflexión de Fresnel, temperatura de celda de Faiman, y PVWatts para DC
  e inversor. Supuestos: módulos de 550 W, -0,35 %/K, relación DC/AC de 1,2 y cerca de 10 % de pérdidas del sistema. La
  sombra de filas se cuenta por medio módulo, un criterio más estricto que el área en sombra. Los cerros a menos de 950 m
  tapan el sol bajo.
- **Contraste.** El rendimiento sin sombra del caso de referencia es 1.590 kWh/kWp, 3,7 % por debajo de los 1.651 que estima
  el atlas. No son del todo independientes, porque el caso de referencia toma del atlas su irradiación anual.

## Límites

- Un gemelo digital real se alimenta de una planta en funcionamiento. Este no tiene una planta detrás: reproduce el clima de
  2025 con un modelo físico. Las cifras de producción **no están validadas** ni sirven de base para una inversión.
- La ubicación es un punto de demostración. No se estudiaron propiedad, uso del suelo, inundación ni conexión eléctrica. El
  proyecto no tiene relación con ningún parque solar existente.
- GLO-30 es un modelo de *superficie* de 30 m que incluye vegetación y edificios. El lote se trata como nivelado: el DEM se
  aparta del plano entre -1,8 y +2,5 m dentro de él.
- El horario sin sombra del 21 de diciembre supone un horizonte plano. El modelo de energía sí incluye los cerros cercanos.
- La estructura es ilustrativa y no tiene cálculo de ingeniería.

## Créditos

Clima horario: NASA Langley Research Center, proyecto POWER. Recurso solar anual: Global Solar Atlas, Grupo Banco Mundial y
Solargis, CC BY 4.0. Modelo de energía basado en pvlib.

Terreno: produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018
provided under COPERNICUS by the European Union and ESA; all rights reserved. The organisations in charge of the
Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30.

## Licencia

Este proyecto tiene [licencia MIT](LICENSE). Los datos de terceros en `data/`, y lo que se deriva de ellos, conservan las
condiciones de sus fuentes, indicadas arriba. Bob es un proyecto aparte, también con licencia MIT.
