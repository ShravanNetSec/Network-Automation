"""Topology → Mermaid, Graphviz DOT, JSON, Markdown report."""

from __future__ import annotations

import json
import re
from dataclasses import asdict

from .graph import LinkDiff, Topology


def _id(name: str) -> str:
    return "n_" + re.sub(r"[^A-Za-z0-9_]", "_", name)


def _label(text: str) -> str:
    return text.replace('"', "'")


def mermaid(topo: Topology) -> str:
    """Mermaid flowchart. Unknown neighbours are red, one-sided links dashed."""
    unknown = {n.remote_device for n in topo.unknown}
    lines = ["flowchart LR"]
    for node in sorted(topo.nodes):
        cls = ":::unknown" if node in unknown else ":::dev"
        lines.append(f'    {_id(node)}["{_label(node)}"]{cls}')
    for lk in topo.links:
        arrow = "---" if lk.status == "confirmed" else "-.-"
        lines.append(
            f'    {_id(lk.a)} {arrow}|"{_label(lk.a_intf)} ↔ {_label(lk.b_intf)}"| {_id(lk.b)}'
        )
    lines += [
        "    classDef dev fill:#d6e6ff,stroke:#0969da,color:#0a2a5c",
        "    classDef unknown fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a",
    ]
    return "\n".join(lines) + "\n"


def dot(topo: Topology) -> str:
    unknown = {n.remote_device for n in topo.unknown}
    lines = [
        "graph topology {",
        "  graph [rankdir=LR, fontname=Helvetica];",
        '  node [shape=box, style="rounded,filled", fillcolor="#d6e6ff", fontname=Helvetica];',
    ]
    for node in sorted(topo.nodes):
        extra = ', fillcolor="#ffd6d6"' if node in unknown else ""
        lines.append(f'  "{_label(node)}" [label="{_label(node)}"{extra}];')
    for lk in topo.links:
        style = "" if lk.status == "confirmed" else ", style=dashed"
        lines.append(
            f'  "{_label(lk.a)}" -- "{_label(lk.b)}" '
            f'[taillabel="{_label(lk.a_intf)}", headlabel="{_label(lk.b_intf)}", '
            f"fontsize=9{style}];"
        )
    lines.append("}")
    return "\n".join(lines) + "\n"


def to_json(topo: Topology) -> str:
    return json.dumps(
        {
            "nodes": sorted(topo.nodes),
            "links": [asdict(lk) for lk in topo.links],
            "issues": topo.issues,
            "unknown_neighbors": [asdict(n) for n in topo.unknown],
        },
        indent=2,
    )


def report(topo: Topology, diff: LinkDiff | None = None) -> str:
    confirmed = sum(lk.status == "confirmed" for lk in topo.links)
    md = [
        "# Discovered topology",
        "",
        f"- devices: {len(topo.nodes)} · links: {len(topo.links)} ({confirmed} confirmed) · "
        f"issues: {len(topo.issues)}",
        "",
        "```mermaid",
        mermaid(topo).rstrip(),
        "```",
        "",
    ]
    if topo.issues:
        md += ["## Issues", "", *(f"- {i}" for i in topo.issues), ""]
    if diff is not None:
        md += ["## Intended vs discovered", ""]
        md += [f"- MISSING (intended, not seen): {m}" for m in diff.missing] or [
            "- no missing links"
        ]
        md += [f"- UNEXPECTED (seen, not intended): {u}" for u in diff.unexpected] or [
            "- no unexpected links"
        ]
        md.append("")
    return "\n".join(md)
