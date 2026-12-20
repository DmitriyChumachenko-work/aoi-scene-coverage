"""Find scenes over an AOI in a public STAC API (no account needed)."""
from __future__ import annotations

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
    from pystac_client import Client

    query = {"eo:cloud_cover": {"lte": max_cloud}} if max_cloud is not None else None
    search = Client.open(url).search(
        collections=[PRESETS.get(collection, collection)],
        intersects=mapping(aoi),
        datetime=f"{start}/{end}",
        query=query,
        max_items=limit,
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
    return scenes
