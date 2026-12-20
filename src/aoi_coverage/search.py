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
            extra={"thumbnail": item.assets["thumbnail"].href if "thumbnail" in item.assets else ""},
        ))
    if len(scenes) > limit:
        warnings.warn(f"more than {limit} scenes found; the rest is left out and coverage is too low. "
                      "Use a shorter period or a higher limit (--limit)", stacklevel=2)
    return scenes[:limit]
