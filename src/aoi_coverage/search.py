"""Find scenes over an AOI in a public STAC API (no account needed)."""
from __future__ import annotations

import warnings
from datetime import datetime

from shapely.geometry import mapping, shape

from .coverage import Scene

EARTH_SEARCH = "https://earth-search.aws.element84.com/v1"
PRESETS = {
    "sentinel-2": "sentinel-2-l2a",
    "landsat": "landsat-c2-l2",
}


def drop_reprocessed(scenes: list[Scene]) -> list[Scene]:
    """Keep one copy of a Sentinel-2 image that the catalogue holds in several processing versions.

    The archive of 2018-2021 has many images twice, from the original processing and from ESA's
    reprocessing; the newest version stays. Two parts of one tile with the same version both stay.
    """
    newest: dict[tuple, str] = {}
    keys = []
    for s in scenes:
        tile, version = s.extra.get("tile"), s.extra.get("baseline")
        key = (s.platform, tile, s.datetime.date()) if tile and version else None
        keys.append(key)
        if key:
            newest[key] = max(newest.get(key, ""), version)
    return [s for s, key in zip(scenes, keys) if key is None or s.extra["baseline"] == newest[key]]


def search_scenes(aoi, start: str, end: str, collection: str = "sentinel-2",
                  max_cloud: float | None = None, url: str = EARTH_SEARCH,
                  limit: int = 1000) -> list[Scene]:
    """Scenes that touch the AOI. Warns when the catalogue holds more than ``limit`` of them."""
    from pystac_client import Client

    query = {"eo:cloud_cover": {"lte": max_cloud}} if max_cloud is not None else None
    search = Client.open(url).search(
        collections=[PRESETS.get(collection, collection)],
        intersects=mapping(aoi),
        datetime=f"{start}/{end}",
        query=query,
        max_items=limit + 1,
    )
    scenes = []
    for item in search.items():
        props = item.properties
        scenes.append(Scene(
            id=item.id,
            datetime=datetime.fromisoformat(props["datetime"].replace("Z", "+00:00")),
            geometry=shape(item.geometry),
            cloud_cover=props.get("eo:cloud_cover"),
            platform=props.get("platform", ""),
            extra={"thumbnail": item.assets["thumbnail"].href if "thumbnail" in item.assets else "",
                   "scl": item.assets["scl"].href if "scl" in item.assets else "",
                   "tile": props.get("grid:code", ""),
                   "baseline": props.get("s2:processing_baseline", "")},
        ))
    if len(scenes) > limit:
        warnings.warn(f"more than {limit} scenes found; the rest is left out and coverage is too low. "
                      "Use a shorter period or a higher limit (--limit)", stacklevel=2)
    return drop_reprocessed(scenes[:limit])
