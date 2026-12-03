# Digital Twins: Dubai

A 3D digital twin of Dubai, built on open data. It runs in an ordinary web browser and plays a guided tour of nine scenes:

1. Overview: 161,000 buildings in 3D on the real coastline and road network
2. Downtown skyline
3. Dubai Marina and JLT
4. Road network by class
5. Rapid-transit catchment: what sits within 800 m of the 53 metro stations and 11 tram stops
6. Walking reach: 5, 10 and 15 minutes on foot from a station
7. What the Blue Line (under construction) adds
8. Close to the sea: buildings by distance from the shoreline
9. Night

![Downtown skyline](docs/img/downtown.png)
![Rapid-transit catchment](docs/img/catchment.png)

## Key figures

| Measure | Value |
|---|---:|
| Buildings in the model | 160,843 |
| Floor area within 800 m of a metro or tram station | 23.3% |
| Same, once the Blue Line opens | 25.1% |
| Buildings gaining a station within 800 m from the Blue Line | 2,295 |
| Floor area within 250 m of the shoreline | 13.1% |
| Floor area within 1 km of the shoreline | 31.3% |

Floor area is estimated from building height (one floor per 3.3 m). Distances are straight-line.

## Run it

The app is a static, installable web app (PWA). Serve the repository folder with any web server:

```bash
python3 -m http.server 8000
# open http://localhost:8000
```

Controls: play, pause, previous and next in the tour bar; arrow keys and space bar; click a building or station for details; H hides the panels. Dragging the map pauses the tour.

Live at https://rgiq2024.github.io/Digital_Twins/ (GitHub Pages, deployed from the `main` branch root). On a phone, open it and choose Add to Home Screen to install it; after the first visit it works offline.

## Rebuild the data

`scripts/prep.py` turns open data into `base.json` (land, roads, rail, stations, area and tower labels) and `tiles.txt` (building vector tiles, gzipped and base64-encoded so any host serves them as text).

```bash
pip install mapbox-vector-tile shapely numpy scipy
python3 scripts/prep.py <osm-raw-dir> <buildings-dir> <out-dir> <skyscrapers.geojson>
base64 -w0 <out-dir>/tiles.bin.gz > tiles.txt
```

Inputs: OpenStreetMap extracts of rail, roads, coastline and admin areas; OpenStreetMap building footprints with heights; a list of tall buildings with names and heights.

## What open data cannot show yet

- **Population.** Catchments count buildings and floor area, not residents. A population grid (WorldPop, GHSL or official census data) would replace them.
- **Elevation.** The coastal scene uses distance from the shoreline, not height above sea level. A DEM such as Copernicus GLO-30 would turn it into true low-lying-land bands.
- **Live feeds.** Weather, traffic and energy use need operator data.
- **Street-network walking.** Walking bands are straight-line; a full pedestrian network would trim them.

## Data and licences

- Buildings, roads, coastline, metro, tram and Blue Line: © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright). The extracts came from the public repositories `noumanmkhan/layers.city` (OSM-derived raw files only) and `sbgoud/dubai-3d` (OSM building footprints).
- Tower names and heights: Wikipedia, "List of tallest buildings in Dubai", CC BY-SA 4.0.
- Map engine: [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js) 5.24.0, BSD-3-Clause (`maplibre-LICENSE.txt`).
- Derived data (`base.json`, `tiles.txt`) stays under ODbL (and CC BY-SA for the tower list).
