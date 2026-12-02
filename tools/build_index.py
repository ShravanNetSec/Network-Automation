"""Regenerate the project index tables in README.md, PROGRESS.md and docs.

    python -m tools.build_index           # rewrite in place
    python -m tools.build_index --check   # CI: exit 1 if any file is stale

Content between ``<!-- BEGIN:project-index -->`` and ``<!-- END:project-index -->``
is generated. Edit projects/catalog.yml or a project's project.yml instead.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .catalog import LEVEL_ICON, ROOT, STATUS_ICON, Catalog, load_catalog

BEGIN = "<!-- BEGIN:project-index -->"
END = "<!-- END:project-index -->"
TARGETS = ("README.md", "PROGRESS.md", "docs/index.md")


def render_table(cat: Catalog, link_prefix: str = "projects/") -> str:
    lines = []
    for tier, name in sorted(cat.tiers.items()):
        projects = [p for p in cat.projects if p.tier == tier]
        if not projects:
            continue
        lines += [
            f"**Tier {tier}: {name}**",
            "",
            "| ID | Project | Level | Key tools | Status | Validation |",
            "|----|---------|-------|-----------|--------|------------|",
        ]
        for p in projects:
            title = f"[{p.title}]({link_prefix}{p.folder}/README.md)" if p.meta else p.title
            lines.append(
                f"| {p.id} | {title} | {LEVEL_ICON[p.level]} | {', '.join(p.tools)} "
                f"| {STATUS_ICON[p.status]} | {p.validation_badge()} |"
            )
        lines.append("")
    lines.append(
        "Legend: 🟢 beginner · 🟡 intermediate · 🔴 advanced · ⚫ capstone · "
        "✅ tested here · 🧪 written for the real platform, not executed · ➖ n/a"
    )
    return "\n".join(lines)


def replace_block(text: str, block: str) -> str:
    if BEGIN not in text or END not in text:
        raise ValueError("index markers not found")
    head, rest = text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{BEGIN}\n{block}\n{END}{tail}"


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    cat = load_catalog(root)
    stale = []
    for rel in TARGETS:
        path = root / rel
        if not path.exists():
            continue
        # README/PROGRESS link to projects/..., and docs/index.md links to docs/projects/...
        # (mirrored by tools.sync_docs), so the relative prefix is the same for both.
        old = path.read_text(encoding="utf-8")
        new = replace_block(old, render_table(cat, "projects/"))
        if new != old:
            stale.append(rel)
            if not args.check:
                path.write_text(new, encoding="utf-8")
    if args.check and stale:
        print(f"stale project index in: {', '.join(stale)} (run: python -m tools.build_index)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
