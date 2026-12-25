"""aoi-coverage field.kml --start 2025-05-01 --end 2025-09-30 --max-cloud 20 -o report/"""
from __future__ import annotations

import argparse
from pathlib import Path

from .aoi import read_aoi
from .coverage import daily_coverage, scene_coverage
from .report import write_csv, write_footprints, write_xlsx
from .search import EARTH_SEARCH, PRESETS, search_scenes


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Coverage of an AOI by satellite scenes from a STAC API.")
    p.add_argument("aoi", type=Path, help="AOI file: GeoJSON, KML or KMZ")
    p.add_argument("--start", required=True, help="YYYY-MM-DD")
    p.add_argument("--end", required=True, help="YYYY-MM-DD")
    p.add_argument("-c", "--collection", default="sentinel-2",
                   help=f"preset ({', '.join(PRESETS)}) or STAC collection id")
    p.add_argument("--max-cloud", type=float, help="ignore scenes with more cloud (percent)")
    p.add_argument("--aoi-cloud", action="store_true",
                   help="read the cloud mask inside the AOI (Sentinel-2 only, needs rasterio)")
    p.add_argument("--limit", type=int, default=1000, help="most scenes to load (default 1000)")
    p.add_argument("--stac-url", default=EARTH_SEARCH)
    p.add_argument("-o", "--out-dir", type=Path, default=Path("coverage_report"))
    a = p.parse_args(argv)

    aoi = read_aoi(a.aoi)
    scenes = search_scenes(aoi, a.start, a.end, a.collection, a.max_cloud, a.stac_url, a.limit)
    print(f"found {len(scenes)} scenes")
    per_scene = scene_coverage(aoi, scenes)
    per_day = daily_coverage(aoi, scenes, a.max_cloud)
    if a.aoi_cloud:
        from .cloud import add_aoi_cloud
        add_aoi_cloud(aoi, scenes, per_scene, per_day)

    a.out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(per_scene, a.out_dir / "scenes.csv")
    write_csv(per_day, a.out_dir / "daily.csv")
    write_xlsx({"scenes": per_scene, "daily": per_day}, a.out_dir / "coverage.xlsx")
    write_footprints(aoi, scenes, per_scene, a.out_dir / "footprints.geojson")
    if per_day:
        best = max(per_day, key=lambda r: r["coverage_pct"])
        print(f"best day: {best['date']} ({best['coverage_pct']}%), "
              f"cumulative: {per_day[-1]['cumulative_pct']}%")
        if a.aoi_cloud:
            best = max(per_day, key=lambda r: r["clear_pct"] or 0)
            print(f"clearest day: {best['date']} ({best['clear_pct']}% of the AOI clear), "
                  f"seen clear at least once: {per_day[-1]['cumulative_clear_pct']}%")
    print(f"report written to {a.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
