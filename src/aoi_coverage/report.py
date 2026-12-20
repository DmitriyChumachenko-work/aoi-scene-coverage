"""Write coverage results to CSV, XLSX and GeoJSON."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from shapely.geometry import mapping


def write_csv(rows: list[dict], path: Path) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def write_xlsx(sheets: dict[str, list[dict]], path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name[:31])
        if not rows:
            continue
        ws.append(list(rows[0]))
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for r in rows:
            ws.append(list(r.values()))
        for col in ws.columns:
            width = max(len(str(c.value or "")) for c in col)
            ws.column_dimensions[col[0].column_letter].width = min(width + 2, 60)
        ws.freeze_panes = "A2"
    wb.save(path)


def write_footprints(aoi, scenes, rows: list[dict], path: Path) -> None:
    by_id = {r["id"]: r for r in rows}
    feats = [{"type": "Feature", "properties": {"role": "aoi"}, "geometry": mapping(aoi)}]
    for s in scenes:
        props = {"role": "scene", **by_id.get(s.id, {"id": s.id})}
        feats.append({"type": "Feature", "properties": props, "geometry": mapping(s.geometry)})
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
