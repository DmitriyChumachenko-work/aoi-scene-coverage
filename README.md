# aoi-scene-coverage

**How well do free satellite scenes cover my area?** Give it a field, licence block or
district (KML, KMZ or GeoJSON) and a date range. It searches the public
[Earth Search STAC API](https://earth-search.aws.element84.com/v1) for Sentinel-2 or
Landsat scenes and produces a coverage report:

- per scene: date, satellite, cloud cover, covered area (km²) and % of the AOI
- per day: combined coverage of all usable scenes, plus cumulative coverage
- an Excel workbook, CSV files and a GeoJSON of footprints to open in QGIS

Typical questions it answers: *"Which dates give a cloud-free view of all my fields?"*,
*"How many usable Sentinel-2 passes did this region get last season?"*,
*"Is the archive good enough before we pay for commercial tasking?"*

<!-- TODO: add a QGIS screenshot of footprints.geojson over the AOI and a crop of coverage.xlsx -->

## Install
```bash
pip install git+https://github.com/DmitriyChumachenko-work/aoi-scene-coverage
```

## Usage
```bash
aoi-coverage fields.kml --start 2025-05-01 --end 2025-09-30 --max-cloud 20 -o report/
# example of the console summary:
# found 64 scenes
# best day: 2025-07-14 (100.0%), cumulative: 100.0%
```
Landsat Collection 2 Level-2 instead of Sentinel-2:
```bash
aoi-coverage district.geojson --start 2025-01-01 --end 2025-12-31 -c landsat -o report_ls/
```

### Cloud over your area, not over the whole tile
The catalogue gives one cloud value per 110 x 110 km tile. `--aoi-cloud` reads the Sentinel-2
cloud mask inside your area instead (needs rasterio, no account):
```bash
pip install "aoi-scene-coverage[cloud] @ git+https://github.com/DmitriyChumachenko-work/aoi-scene-coverage"
aoi-coverage fields.kml --start 2026-07-01 --end 2026-08-31 --aoi-cloud -o report/
```
The difference is large. A 35 x 33 km area around Astana, summer 2026:

| Scene | Cloud in the tile | Cloud in the area |
|---|---|---|
| 11 Aug, S2B | 19.6% | 0.1% |
| 24 Aug, S2B | 43.5% | 77.7% |

The reports get the cloud share and the clear share of the area per scene, the clear share per day
and the share seen clear at least once. 33 scenes took about 6 seconds. Leave `--max-cloud` out or
set it high here: it still drops whole tiles before their masks are read.

From Python:
```python
from aoi_coverage import read_aoi, scene_coverage, daily_coverage
from aoi_coverage.search import search_scenes

aoi = read_aoi("fields.kml")
scenes = search_scenes(aoi, "2025-05-01", "2025-09-30", max_cloud=20)
for row in daily_coverage(aoi, scenes):
    print(row)
```

## How coverage is computed
Footprints and the AOI are projected to the AOI's UTM zone, so areas are in real square
metres rather than degrees. Per-day coverage is the union of all usable footprints of
that day clipped to the AOI. Scene-level cloud cover is a whole-tile value, so `--max-cloud` is a
filter, not a per-pixel cloud mask.

With `--aoi-cloud`, cloud means the Sen2Cor classes cloud shadow, medium and high probability cloud
and thin cirrus; snow counts as clear. Sen2Cor itself can confuse snow and bright roofs with cloud.
Areas wider than 10 km are read coarser than the 20 m of the mask.

The catalogue holds many images of 2018-2021 twice, from the original processing and from ESA's
reprocessing. Only the newest version is counted (June to August 2021 around Astana: 38 scenes, not 75).

At most 1000 scenes are loaded by default. When the search finds more, the tool warns, because
coverage would come out too low; use a shorter period or raise `--limit`.

## Tests
Tests run offline (the STAC search is mocked):
```bash
pip install -e .[test]
pytest
```

## License
MIT
