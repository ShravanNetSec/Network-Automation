"""HTML, Excel and JSON outputs for one health run."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from netauto_common.reporting import render

from .evaluate import DeviceHealth, Status

TEMPLATES = Path(__file__).parent / "templates"
FILL = {Status.OK: "C6EFCE", Status.WARN: "FFEB9C", Status.CRIT: "FFC7CE", Status.UNKNOWN: "D9D9D9"}
CHECK_COLUMNS = [
    "cpu",
    "memory",
    "uptime",
    "os_version",
    "hardware",
    "interfaces_down",
    "interface_errors",
    "ha_state",
]


def _uptime(seconds: float | None) -> str:
    if seconds is None:
        return "?"
    d, rem = divmod(int(seconds), 86400)
    return f"{d}d {rem // 3600}h"


def rows(results: list[DeviceHealth]) -> list[dict[str, Any]]:
    out = []
    for r in sorted(results, key=lambda x: (-x.status, x.device)):
        f = r.facts
        row: dict[str, Any] = {
            "device": r.device,
            "status": r.status.name,
            "model": f.model if f else "",
            "version": f.os_version if f else "",
            "serial": f.serial if f else "",
            "uptime": _uptime(f.uptime_s) if f else "",
        }
        by_name = {c.name: c for c in r.checks}
        for col in CHECK_COLUMNS:
            c = by_name.get(col)
            row[col] = f"{c.status.name}: {c.detail}" if c else ""
        if r.error:
            row["cpu"] = f"CRIT: {r.error}"
        out.append(row)
    return out


def summary(results: list[DeviceHealth]) -> dict[str, int]:
    counts = {s.name: 0 for s in Status}
    for r in results:
        counts[r.status.name] += 1
    return counts


def write_html(results: list[DeviceHealth], path: Path, title: str) -> Path:
    html = render(
        "health.html.j2",
        {
            "title": title,
            "summary": summary(results),
            "rows": rows(results),
            "columns": CHECK_COLUMNS,
        },
        extra_dirs=[TEMPLATES],
    )
    path.write_text(html, encoding="utf-8")
    return path


def write_xlsx(results: list[DeviceHealth], path: Path, title: str) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Health"
    data = rows(results)
    headers = list(data[0]) if data else ["device", "status"]
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(headers)
    for cell in ws[2]:
        cell.font = Font(bold=True)
    for row in data:
        ws.append([row[h] for h in headers])
        for cell in ws[ws.max_row]:
            value = str(cell.value or "")
            for status, color in FILL.items():
                if value == status.name or value.startswith(f"{status.name}:"):
                    cell.fill = PatternFill("solid", start_color=color, end_color=color)
    ws.freeze_panes = "B3"
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col[1:]) if ws.max_row > 1 else 10
        ws.column_dimensions[col[0].column_letter].width = min(60, max(10, width + 2))
    s = wb.create_sheet("Summary")
    for k, v in summary(results).items():
        s.append([k, v])
    wb.save(path)
    return path


def write_json(results: list[DeviceHealth], path: Path) -> Path:
    payload = [
        {
            "device": r.device,
            "status": r.status.name,
            "error": r.error,
            "checks": [
                {"name": c.name, "status": c.status.name, "detail": c.detail} for c in r.checks
            ],
            "facts": asdict(r.facts) if r.facts else None,
        }
        for r in results
    ]
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return path


def write_all(
    results: list[DeviceHealth], out_dir: str | Path, formats: set[str]
) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    title = f"Network health {stamp}"
    written: dict[str, Path] = {}
    if "html" in formats:
        written["html"] = write_html(results, out / f"health-{stamp}.html", title)
    if "xlsx" in formats:
        written["xlsx"] = write_xlsx(results, out / f"health-{stamp}.xlsx", title)
    if "json" in formats:
        written["json"] = write_json(results, out / f"health-{stamp}.json")
    return written
