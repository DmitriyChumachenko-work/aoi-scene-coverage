"""Clear share of the AOI itself, from the Sentinel-2 scene classification (SCL) of every scene.

The catalogue gives one cloud value per 110 x 110 km tile. A small AOI can be clear in a cloudy
tile and the other way round, so here the SCL pixels inside the AOI are read instead.
Needs rasterio: ``pip install "aoi-scene-coverage[cloud]"``.
"""
from __future__ import annotations

import math
import warnings
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import shapely

from .coverage import Scene, _projector, utm_crs_for

CLOUD = (3, 8, 9, 10)  # cloud shadow, cloud medium and high probability, thin cirrus
PIXEL = 20.0           # metres, the resolution of SCL
MAX_SIDE = 500         # pixels; larger areas are read coarser, from the overviews
GDAL_OPTIONS = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "3",
                "GDAL_HTTP_RETRY_DELAY": "1"}


def aoi_grid(aoi, crs=None):
    """Grid over the AOI in its UTM zone and the mask of the pixels inside the AOI."""
    from rasterio.features import geometry_mask
    from rasterio.transform import from_origin

    crs = crs or utm_crs_for(aoi)
    shape = _projector(crs)(aoi)
    west, south, east, north = shape.bounds
    pixel = max(PIXEL, max(east - west, north - south) / MAX_SIDE)
    width = max(1, math.ceil((east - west) / pixel))
    height = max(1, math.ceil((north - south) / pixel))
    grid = {"crs": crs.to_wkt(), "transform": from_origin(west, north, pixel, pixel),
            "width": width, "height": height}
    inside = geometry_mask([shapely.geometry.mapping(shape)], (height, width), grid["transform"], invert=True)
    if not inside.any():  # smaller than a pixel
        inside[:] = True
    return grid, inside


def read_scl(url: str, grid: dict) -> np.ndarray:
    """SCL on the AOI grid; 0 where the scene has no data."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT

    with rasterio.Env(**GDAL_OPTIONS), rasterio.open(url) as src, \
            WarpedVRT(src, resampling=Resampling.nearest, **grid) as vrt:
        return vrt.read(1)


def add_aoi_cloud(aoi, scenes: list[Scene], per_scene: list[dict], per_day: list[dict],
                  reader=read_scl, workers: int = 8) -> None:
    """Add clear-sky columns to the rows of ``scene_coverage`` and ``daily_coverage``.

    Per scene: ``aoi_cloud_pct`` is the cloud and cloud shadow share of the observed part of the
    AOI, ``aoi_clear_pct`` the observed and clear share of the whole AOI. Per day: the clear share
    from all scenes of that day together, and the share seen clear at least once so far.
    A scene that cannot be read gets empty values and a warning.
    """
    missing = [s.id for s in scenes if not s.extra.get("scl")]
    if missing:
        raise ValueError(f"no scene classification for {missing[0]}: AOI cloud works with Sentinel-2 L2A only")
    grid, inside = aoi_grid(aoi)
    total = int(inside.sum())

    def load(scene):
        try:
            scl = reader(scene.extra["scl"], grid)[inside]
        except Exception as exc:  # rasterio raises several types for a network failure
            return exc
        seen = scl > 0
        return seen, seen & ~np.isin(scl, CLOUD)

    with ThreadPoolExecutor(workers) as pool:
        results = dict(zip((s.id for s in scenes), pool.map(load, scenes)))

    clear_by_day: dict[str, np.ndarray] = {}
    for row in per_scene:
        result = results[row["id"]]
        row["aoi_cloud_pct"] = row["aoi_clear_pct"] = None
        if isinstance(result, Exception):
            warnings.warn(f"{row['id']}: cloud mask not read ({result})", stacklevel=2)
            continue
        seen, clear = result
        if seen.any():
            row["aoi_cloud_pct"] = round(100 * (1 - clear.sum() / seen.sum()), 1)
        row["aoi_clear_pct"] = round(100 * clear.sum() / total, 1)
        day = row["date"]
        clear_by_day[day] = clear_by_day[day] | clear if day in clear_by_day else clear
    so_far = np.zeros(total, bool)
    for row in per_day:
        clear = clear_by_day.get(row["date"])
        row["clear_pct"] = None if clear is None else round(100 * clear.sum() / total, 1)
        if clear is not None:
            so_far |= clear
        row["cumulative_clear_pct"] = round(100 * so_far.sum() / total, 1)
