"""Area-correct coverage of an AOI by scene footprints (computed in UTM)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

import shapely
from pyproj import CRS, Transformer
from shapely.ops import unary_union


@dataclass
class Scene:
    id: str
    datetime: datetime
    geometry: object            # shapely geometry in lon/lat
    cloud_cover: float | None = None
    platform: str = ""
    extra: dict = field(default_factory=dict)


def utm_crs_for(geom) -> CRS:
    """UTM zone of the geometry's centroid (good enough for areas up to a few hundred km)."""
    c = geom.centroid
    zone = int((c.x + 180) // 6) + 1
    return CRS.from_epsg((32600 if c.y >= 0 else 32700) + zone)


def _projector(crs: CRS):
    t = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    import numpy as np

    def project(g):
        out = shapely.transform(g, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))
        return out if out.is_valid else shapely.make_valid(out)  # some catalogues hold self-crossing footprints
    return project


def scene_coverage(aoi, scenes: list[Scene], crs: CRS | None = None) -> list[dict]:
    """One row per scene: covered area (km²) and percent of the AOI."""
    crs = crs or utm_crs_for(aoi)
    proj = _projector(crs)
    aoi_m = proj(aoi)
    total = aoi_m.area
    rows = []
    for s in scenes:
        covered = aoi_m.intersection(proj(s.geometry)).area
        rows.append({
            "id": s.id,
            "date": s.datetime.date().isoformat(),
            "datetime": s.datetime.isoformat(),
            "platform": s.platform,
            "cloud_cover": s.cloud_cover,
            "covered_km2": round(covered / 1e6, 3),
            "coverage_pct": round(100 * covered / total, 2) if total else 0.0,
        })
    return sorted(rows, key=lambda r: (r["datetime"], r["id"]))


def daily_coverage(aoi, scenes: list[Scene], max_cloud: float | None = None,
                   crs: CRS | None = None) -> list[dict]:
    """One row per date: union of that day's footprints over the AOI.

    Scenes over max_cloud are ignored, so the result is "usable" coverage. With max_cloud set,
    scenes with unknown cloud cover are ignored too (the STAC search drops them the same way).
    """
    crs = crs or utm_crs_for(aoi)
    proj = _projector(crs)
    aoi_m = proj(aoi)
    by_day: dict[str, list[Scene]] = defaultdict(list)
    for s in scenes:
        if max_cloud is not None and (s.cloud_cover is None or s.cloud_cover > max_cloud):
            continue
        by_day[s.datetime.date().isoformat()].append(s)
    rows, cumulative = [], None
    for day in sorted(by_day):
        union = unary_union([proj(s.geometry) for s in by_day[day]]).intersection(aoi_m)
        cumulative = union if cumulative is None else cumulative.union(union)
        rows.append({
            "date": day,
            "scenes": len(by_day[day]),
            "coverage_pct": round(100 * union.area / aoi_m.area, 2),
            "cumulative_pct": round(100 * cumulative.area / aoi_m.area, 2),
        })
    return rows
