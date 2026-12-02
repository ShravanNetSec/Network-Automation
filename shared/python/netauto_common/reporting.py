"""Render reports (HTML/Markdown via Jinja2, plus JSON) from plain data.

Templates are looked up in project template dirs first, then in the shared
``netauto_common/templates`` dir, so projects can override ``base.html.j2``.
Autoescaping is on for HTML: device output can contain ``<`` and must never
be injected as markup.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

SHARED_TEMPLATES = Path(__file__).parent / "templates"


def make_env(extra_dirs: Iterable[str | Path] = ()) -> Environment:
    dirs = [str(p) for p in extra_dirs] + [str(SHARED_TEMPLATES)]
    env = Environment(
        loader=FileSystemLoader(dirs),
        autoescape=select_autoescape(["html", "html.j2", "xml"]),
        undefined=StrictUndefined,  # a typo in a template is an error, not a blank
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.globals["now_utc"] = lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return env


def render(template: str, context: dict[str, Any], extra_dirs: Iterable[str | Path] = ()) -> str:
    return make_env(extra_dirs).get_template(template).render(**context)


def write_report(
    out_dir: str | Path,
    name: str,
    context: dict[str, Any],
    template: str = "report.html.j2",
    extra_dirs: Iterable[str | Path] = (),
) -> dict[str, Path]:
    """Write ``<name>.html`` (rendered) and ``<name>.json`` (raw data)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    html_path = out / f"{name}.html"
    json_path = out / f"{name}.json"
    html_path.write_text(render(template, context, extra_dirs), encoding="utf-8")
    json_path.write_text(json.dumps(context, indent=2, default=str), encoding="utf-8")
    return {"html": html_path, "json": json_path}
