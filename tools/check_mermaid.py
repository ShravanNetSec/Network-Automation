"""Find every ```mermaid block in the repo's Markdown and validate it.

    python -m tools.check_mermaid            # fast structural checks (offline)
    python -m tools.check_mermaid --mmdc     # also render each block with mermaid-cli

The structural check catches the common breakages (unknown diagram type,
unbalanced brackets or quotes, tabs, an empty block). Only ``--mmdc``, which runs
the real Mermaid parser through ``npx @mermaid-js/mermaid-cli``, proves that a
diagram renders. CI runs both.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .catalog import ROOT

MMDC = "@mermaid-js/mermaid-cli@11.4.2"
SKIP_DIRS = {".venv", "site", "node_modules", ".git", "docs/projects", "collections"}
DIAGRAM_TYPES = (
    "flowchart",
    "graph",
    "sequenceDiagram",
    "stateDiagram-v2",
    "stateDiagram",
    "classDiagram",
    "erDiagram",
    "gantt",
    "journey",
    "mindmap",
    "timeline",
    "gitGraph",
    "pie",
    "quadrantChart",
    "block-beta",
    "architecture-beta",
)
FENCE = re.compile(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", re.S | re.M)
PAIRS = {"(": ")", "[": "]", "{": "}"}


@dataclass
class Block:
    path: Path
    line: int
    source: str


def find_blocks(root: Path = ROOT) -> list[Block]:
    blocks = []
    for md in sorted(root.rglob("*.md")):
        rel = md.relative_to(root)
        posix = rel.as_posix()
        if any(posix.startswith(d + "/") for d in SKIP_DIRS) or SKIP_DIRS & set(rel.parts):
            continue
        text = md.read_text(encoding="utf-8")
        for m in FENCE.finditer(text):
            blocks.append(Block(md, text[: m.start()].count("\n") + 1, m.group(1)))
    return blocks


def _header_error(body: list[str]) -> str | None:
    """Check the first real line names a known diagram type (skipping front-matter)."""
    first = body[0].strip()
    if first.startswith("---"):
        try:
            end = next(i for i, ln in enumerate(body[1:], 1) if ln.strip() == "---")
            first = body[end + 1].strip()
        except (StopIteration, IndexError):
            return "unterminated front-matter"
    if not first.startswith(DIAGRAM_TYPES):
        return f"unknown diagram type: {first.split()[0]!r}"
    return None


def _bracket_error(src: str) -> str | None:
    """Brackets must balance outside double-quoted labels.

    Limitation: flowchart's asymmetric node shape ``a>label]`` is reported as unbalanced.
    The library doesn't use that shape.
    """
    stack: list[str] = []
    in_quote = False
    for ch in src:
        if ch == '"':
            in_quote = not in_quote
        elif in_quote:
            continue
        elif ch in PAIRS:
            stack.append(PAIRS[ch])
        elif ch in PAIRS.values() and (not stack or stack.pop() != ch):
            return f"unbalanced {ch!r}"
    if in_quote:
        return "unbalanced double quote"
    if stack:
        return f"unclosed bracket(s): {''.join(reversed(stack))}"
    return None


def structural_errors(src: str) -> list[str]:
    body = [ln for ln in src.splitlines() if ln.strip() and not ln.strip().startswith("%%")]
    if not body:
        return ["empty mermaid block"]
    header = _header_error(body)
    if header == "unterminated front-matter":
        return [header]
    errs = [e for e in (header, _bracket_error(src)) if e]
    if "\t" in src:
        errs.append("tab character (use spaces)")
    return errs


def render_with_mmdc(block: Block, workdir: Path) -> str | None:
    npx = shutil.which("npx")
    if npx is None:
        return "npx not found (install Node.js to use --mmdc)"
    src = workdir / "in.mmd"
    src.write_text(block.source, encoding="utf-8")
    proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [npx, "-y", MMDC, "-q", "-i", str(src), "-o", str(workdir / "out.svg")],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    return None if proc.returncode == 0 else (proc.stderr or proc.stdout).strip()[-500:]


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mmdc", action="store_true", help="render each block with mermaid-cli")
    args = ap.parse_args(argv)
    blocks = find_blocks(root)
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for b in blocks:
            errs = structural_errors(b.source)
            if not errs and args.mmdc:
                err = render_with_mmdc(b, Path(tmp))
                errs = [err] if err else []
            for e in errs:
                failures += 1
                print(f"{b.path.relative_to(root)}:{b.line}: {e}")
    mode = "structural + mmdc" if args.mmdc else "structural"
    print(f"checked {len(blocks)} mermaid block(s) ({mode}): {failures} problem(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
