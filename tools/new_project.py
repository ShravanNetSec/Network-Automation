"""Scaffold a project folder from projects/_template using catalog.yml metadata.

    python -m tools.new_project P17

The README it creates has all 20 mandatory sections, each marked 🚧, plus
skeleton Mermaid diagrams that already use the library's colour classes.
Existing files are never overwritten.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .catalog import LEVEL_ICON, ROOT, load_catalog

TEMPLATE = ROOT / "projects" / "_template"


def scaffold(pid: str, root: Path = ROOT) -> list[Path]:
    cat = load_catalog(root)
    p = cat.get(pid)
    dest = root / "projects" / p.folder
    env = Environment(
        loader=FileSystemLoader(str(root / "projects" / "_template")),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        autoescape=False,  # noqa: S701 - renders Markdown/YAML, not HTML
    )
    ctx = {"p": p, "level_icon": LEVEL_ICON[p.level], "tier_name": cat.tiers[p.tier]}
    created = []
    tpl_root = root / "projects" / "_template"
    for src in sorted(tpl_root.rglob("*")):
        if src.is_dir():
            continue
        rel = src.relative_to(tpl_root)
        out = dest / (str(rel)[:-3] if rel.suffix == ".j2" else str(rel))
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        if rel.suffix == ".j2":
            out.write_text(env.get_template(rel.as_posix()).render(**ctx), encoding="utf-8")
        else:
            out.write_bytes(src.read_bytes())
        created.append(out)
    return created


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("project_id")
    args = ap.parse_args(argv)
    for path in scaffold(args.project_id):
        print(f"created {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
