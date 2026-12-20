"""Read an area of interest from GeoJSON, KML or KMZ (WGS 84)."""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from shapely.geometry import Polygon, shape
from shapely.ops import unary_union


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _ring(el) -> list[tuple[float, float]]:
    for c in el.iter():
        if _local(c.tag) == "coordinates" and c.text:
            pts = []
            for tok in re.sub(r"\s*,\s*", ",", c.text).split():  # some files have spaces after commas
                lon, lat, *_ = (float(v) for v in tok.split(","))
                pts.append((lon, lat))
            return pts
    return []


def _kml_polygons(root) -> list[Polygon]:
    polys = []
    for el in root.iter():
        if _local(el.tag) != "Polygon":
            continue
        outer, holes = None, []
        for child in el:
            name = _local(child.tag)
            if name == "outerBoundaryIs":
                outer = _ring(child)
            elif name == "innerBoundaryIs":
                holes.append(_ring(child))
        if outer and len(outer) >= 3:
            polys.append(Polygon(outer, [h for h in holes if len(h) >= 3]))
    return polys


def read_aoi(path: str | Path):
    """Return the union of all polygons in the file as one shapely geometry (lon/lat)."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".kmz":
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".kml"))
            root = ET.fromstring(z.read(name))
        polys = _kml_polygons(root)
    elif suffix == ".kml":
        polys = _kml_polygons(ET.parse(path).getroot())
    else:
        gj = json.loads(path.read_text(encoding="utf-8"))
        feats = gj["features"] if gj.get("type") == "FeatureCollection" else [gj]
        polys = [shape(f.get("geometry", f)) for f in feats]
        polys = [p for g in polys for p in (g.geoms if g.geom_type == "GeometryCollection" else [g])]
        polys = [p for p in polys if p.geom_type in ("Polygon", "MultiPolygon")]
    if not polys:
        raise ValueError(f"no polygons found in {path}")
    geom = unary_union([p.buffer(0) if not p.is_valid else p for p in polys])
    return geom
