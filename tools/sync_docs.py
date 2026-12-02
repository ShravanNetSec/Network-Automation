"""Copy project READMEs and docs into docs/projects/ so MkDocs can render them.

docs/projects/ is generated (and gitignored). ``make docs`` runs this first.
Relative links inside a project README keep working because the folder
layout is mirrored: docs/projects/<ID-slug>/README.md and docs/...
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

from .build_index import render_table
from .catalog import ROOT, load_catalog


def rewrite_links(markdown: str) -> str:
    """In the repo a project README links to ../../docs/x.md. Copied into docs/projects/<id>/
    the same target is ../../x.md. Links to other repo paths (shared/, other projects' code)
    don't exist in the site, so they become plain text."""
    text = re.sub(r"\]\(\.\./\.\./docs/", "](../../", markdown)
    return re.sub(
        r"\[([^\]]+)\]\(\.\./\.\./(?!docs/)(?:shared|tools|projects)/[^)]*\)", r"`\1`", text
    )


def sync(root: Path = ROOT) -> list[Path]:
    out_root = root / "docs" / "projects"
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True)
    cat = load_catalog(root)
    written = []
    for p in cat.projects:
        src = root / "projects" / p.folder
        if not (src / "README.md").exists():
            continue
        dst = out_root / p.folder
        dst.mkdir(parents=True)
        (dst / "README.md").write_text(
            rewrite_links((src / "README.md").read_text(encoding="utf-8")), encoding="utf-8"
        )
        written.append(dst / "README.md")
        if (src / "docs").is_dir():
            shutil.copytree(src / "docs", dst / "docs")
            written.extend(sorted((dst / "docs").rglob("*.md")))
        if (src / "lab" / "README.md").exists():
            (dst / "lab").mkdir()
            shutil.copy2(src / "lab" / "README.md", dst / "lab" / "README.md")
    index = out_root / "index.md"
    index.write_text(
        "# Project catalogue\n\n" + render_table(cat, link_prefix="") + "\n", encoding="utf-8"
    )
    written.append(index)
    return written


def main() -> int:
    files = sync()
    print(f"synced {len(files)} file(s) into docs/projects/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
