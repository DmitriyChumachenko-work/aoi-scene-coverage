import json
import zipfile
from datetime import datetime, timezone

import pytest
from shapely.geometry import box

from aoi_coverage import Scene, daily_coverage, read_aoi, scene_coverage, utm_crs_for
from aoi_coverage import cli

KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>field</name>
<Polygon><outerBoundaryIs><LinearRing><coordinates>
71.0,51.0,0 71.2,51.0,0 71.2,51.1,0 71.0,51.1,0 71.0,51.0,0
</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>"""

AOI = box(71.0, 51.0, 71.2, 51.1)


def dt(day):
    return datetime(2025, 7, day, 6, 0, tzinfo=timezone.utc)


def test_read_kml_kmz_geojson(tmp_path):
    (tmp_path / "a.kml").write_text(KML)
    with zipfile.ZipFile(tmp_path / "a.kmz", "w") as z:
        z.writestr("doc.kml", KML)
    (tmp_path / "a.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
         "geometry": {"type": "Polygon", "coordinates": [list(AOI.exterior.coords)]}}]}))
    for name in ("a.kml", "a.kmz", "a.geojson"):
        assert read_aoi(tmp_path / name).equals(AOI)


def test_read_aoi_without_polygons(tmp_path):
    (tmp_path / "e.geojson").write_text('{"type": "FeatureCollection", "features": []}')
    with pytest.raises(ValueError):
        read_aoi(tmp_path / "e.geojson")


def test_utm_zone():
    assert utm_crs_for(AOI).to_epsg() == 32642  # Astana region


def test_scene_coverage():
    scenes = [Scene("full", dt(1), box(70, 50, 72, 52), 3.0),
              Scene("half", dt(2), box(71.1, 50, 72, 52), 50.0)]
    rows = {r["id"]: r for r in scene_coverage(AOI, scenes)}
    assert rows["full"]["coverage_pct"] == pytest.approx(100)
    assert rows["half"]["coverage_pct"] == pytest.approx(50, abs=0.5)
    assert 150 < rows["full"]["covered_km2"] < 170  # ~0.2° x 0.1° at 51°N


def test_daily_union_cloud_filter_and_cumulative():
    scenes = [Scene("west", dt(1), box(70, 50, 71.1, 52), 5.0),
              Scene("east", dt(1), box(71.1, 50, 72, 52), 5.0),
              Scene("cloudy", dt(3), box(70, 50, 72, 52), 90.0),
              Scene("west2", dt(5), box(70, 50, 71.1, 52), 1.0)]
    rows = daily_coverage(AOI, scenes, max_cloud=20)
    assert [r["date"] for r in rows] == ["2025-07-01", "2025-07-05"]
    assert rows[0]["coverage_pct"] == pytest.approx(100, abs=0.01)
    assert rows[1]["cumulative_pct"] == pytest.approx(100, abs=0.01)


def test_cli_offline(tmp_path, monkeypatch):
    (tmp_path / "a.kml").write_text(KML)
    fake = [Scene("s1", dt(1), box(70, 50, 72, 52), 2.0, "sentinel-2a")]
    monkeypatch.setattr(cli, "search_scenes", lambda *a, **k: fake)
    out = tmp_path / "rep"
    assert cli.main([str(tmp_path / "a.kml"), "--start", "2025-07-01", "--end", "2025-07-31",
                     "-o", str(out)]) == 0
    for f in ("scenes.csv", "daily.csv", "coverage.xlsx", "footprints.geojson"):
        assert (out / f).exists()


def test_self_crossing_footprint_does_not_stop_the_run():
    from datetime import datetime
    from shapely.geometry import Polygon, box
    day = datetime(2025, 6, 1)
    bow = Polygon([(60, 50), (61, 51), (61, 50), (60, 51)])
    scenes = [Scene("a", day, bow), Scene("b", day, box(60, 50, 60.5, 51))]
    aoi = box(60, 50, 61, 51)
    assert 60 < daily_coverage(aoi, scenes)[0]["coverage_pct"] < 90
    assert len(scene_coverage(aoi, scenes)) == 2


def test_search_warns_when_scenes_are_left_out(monkeypatch):
    import pystac_client
    import pytest
    from types import SimpleNamespace
    from shapely.geometry import box, mapping
    from aoi_coverage.search import search_scenes

    class Catalogue:
        def search(self, max_items, **_):
            items = [SimpleNamespace(id=str(i), properties={"datetime": "2025-06-01T06:00:00Z"}, assets={},
                                     geometry=mapping(box(60, 50, 61, 51))) for i in range(min(5, max_items))]
            return SimpleNamespace(items=lambda: iter(items))

    monkeypatch.setattr(pystac_client.Client, "open", lambda url: Catalogue())
    with pytest.warns(UserWarning, match="more than 3"):
        assert len(search_scenes(box(60, 50, 61, 51), "2025-06-01", "2025-06-02", limit=3)) == 3
    assert len(search_scenes(box(60, 50, 61, 51), "2025-06-01", "2025-06-02", limit=5)) == 5


def test_kml_with_spaces_and_geometry_collection(tmp_path):
    import json
    from shapely.geometry import box, mapping
    from aoi_coverage import read_aoi
    (tmp_path / "a.kml").write_text(
        "<kml><Polygon><outerBoundaryIs><LinearRing><coordinates>60, 50, 0 61, 50, 0 61, 51, 0 60, 51, 0 60, 50, 0"
        "</coordinates></LinearRing></outerBoundaryIs></Polygon></kml>")
    assert read_aoi(tmp_path / "a.kml").equals(box(60, 50, 61, 51))
    (tmp_path / "a.geojson").write_text(json.dumps(
        {"type": "GeometryCollection", "geometries": [mapping(box(60, 50, 61, 51))]}))
    assert read_aoi(tmp_path / "a.geojson").equals(box(60, 50, 61, 51))


def test_unknown_cloud_cover_is_not_counted_as_clear():
    from aoi_coverage.coverage import Scene, daily_coverage
    aoi = box(71, 51, 71.5, 51.3)
    scenes = [Scene("x", datetime(2024, 7, 1), box(70, 50, 72, 52), cloud_cover=None)]
    assert daily_coverage(aoi, scenes, max_cloud=20) == []
    assert daily_coverage(aoi, scenes)[0]["coverage_pct"] == 100


def s2(id, version, tile="MGRS-42UXB", scl="x"):
    return Scene(id, dt(1), box(70, 50, 72, 52), 5.0, "sentinel-2a",
                 {"tile": tile, "baseline": version, "scl": scl})


def test_reprocessed_copy_replaces_the_original():
    from aoi_coverage.search import drop_reprocessed
    scenes = [s2("old", "03.00"), s2("new", "05.00"), s2("part", "05.00"),
              s2("other tile", "03.00", "MGRS-42UYB"), Scene("landsat", dt(1), AOI, 5.0, "landsat-9")]
    assert [s.id for s in drop_reprocessed(scenes)] == ["new", "part", "other tile", "landsat"]


def test_aoi_cloud_counts_pixels_inside_the_aoi():
    import numpy as np
    from aoi_coverage.cloud import add_aoi_cloud

    def reader(url, grid):
        scl = np.full((grid["height"], grid["width"]), 4)
        half = grid["width"] // 2
        if url == "west cloudy":
            scl[:, :half] = 9
        elif url == "east missing":
            scl[:, half:] = 0
        elif url == "broken":
            raise OSError("timeout")
        return scl

    scenes = [Scene("a", dt(1), box(70, 50, 72, 52), extra={"scl": "west cloudy"}),
              Scene("b", dt(1), box(70, 50, 72, 52), extra={"scl": "east missing"}),
              Scene("c", dt(2), box(70, 50, 72, 52), extra={"scl": "west cloudy"}),
              Scene("d", dt(3), box(70, 50, 72, 52), extra={"scl": "broken"})]
    per_scene, per_day = scene_coverage(AOI, scenes), daily_coverage(AOI, scenes)
    with pytest.warns(UserWarning, match="timeout"):
        add_aoi_cloud(AOI, scenes, per_scene, per_day, reader)
    rows = {r["id"]: r for r in per_scene}
    assert rows["a"]["aoi_cloud_pct"] == pytest.approx(50, abs=1)
    assert (rows["b"]["aoi_cloud_pct"], rows["d"]["aoi_cloud_pct"]) == (0, None)
    assert rows["b"]["aoi_clear_pct"] == pytest.approx(50, abs=1)
    assert [r["clear_pct"] for r in per_day] == [100, pytest.approx(50, abs=1), None]
    assert per_day[-1]["cumulative_clear_pct"] == 100


def test_aoi_cloud_needs_sentinel2():
    from aoi_coverage.cloud import add_aoi_cloud
    with pytest.raises(ValueError, match="Sentinel-2"):
        add_aoi_cloud(AOI, [Scene("ls", dt(1), AOI)], [], [])


def test_read_scl_on_the_aoi_grid(tmp_path):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from aoi_coverage.cloud import aoi_grid, read_scl

    grid, inside = aoi_grid(AOI)
    left, top = grid["transform"].c, grid["transform"].f
    data = np.full((1, 800, 400), 5, "uint8")  # only the western 8 km
    with rasterio.open(tmp_path / "scl.tif", "w", driver="GTiff", height=800, width=400, count=1, dtype="uint8",
                       crs="EPSG:32642", transform=from_origin(left, top, 20, 20), nodata=0) as dst:
        dst.write(data)
    scl = read_scl(str(tmp_path / "scl.tif"), grid)
    assert scl.shape == inside.shape
    assert (scl[:, 0] == 5).all() and (scl[:, -1] == 0).all()
