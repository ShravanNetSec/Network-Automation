"""P06 command line.

    python -m p06_topology discover -i inventory/lab.yml --seed sw-a --out out
    python -m p06_topology discover ... --expected data/expected-links.yml
    python -m p06_topology discover ... --max-depth 2 --max-devices 20

Writes topology.json / topology.mmd / topology.dot / report.md.
Exit: 0 clean, 2 issues found (unknown neighbours, one-sided/mismatched or missing links),
1 some devices failed, 50 bad input.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml
from netauto_common.exit_codes import ExitCode
from netauto_common.inventory import InventoryError, load_inventory
from netauto_common.logging import setup_logging

from .crawl import crawl
from .export import dot, mermaid, report, to_json
from .graph import build, diff_expected
from .neighbors import CliSource, LldpctlSource, NeighborSource


def default_sources() -> dict[str, NeighborSource]:
    cli = CliSource()
    return {"ios": cli, "iosxe": cli, "nxos": cli, "eos": cli, "linux": LldpctlSource()}


def load_expected(path: str) -> list[tuple[str, str, str, str]]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    out = []
    for item in raw.get("links", []):
        a, b = item["a"].split(":", 1), item["b"].split(":", 1)
        out.append((a[0], a[1], b[0], b[1]))
    return out


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="p06_topology")
    p.add_argument("--log-json", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover")
    d.add_argument("--inventory", "-i", default="inventory/lab.yml")
    d.add_argument(
        "--seed", action="append", help="start device (repeatable); default: all devices"
    )
    d.add_argument("--max-depth", type=int, default=3)
    d.add_argument("--max-devices", type=int, default=50)
    d.add_argument(
        "--expected", help="YAML with intended links (links: [{a: dev:intf, b: dev:intf}])"
    )
    d.add_argument("--out", default="out")
    return p


def main(argv: list[str] | None = None, sources: dict[str, NeighborSource] | None = None) -> int:
    args = parser().parse_args(argv)
    setup_logging(json_output=args.log_json)
    try:
        inv = load_inventory(args.inventory)
        expected = load_expected(args.expected) if args.expected else None
    except (InventoryError, ValueError, OSError, KeyError) as exc:
        print(exc, file=sys.stderr)
        return ExitCode.CONFIG_ERROR
    seeds = args.seed or [d.name for d in inv]
    res = crawl(inv, sources or default_sources(), seeds, args.max_depth, args.max_devices)
    topo = build(res.neighbors, {d.name for d in inv})
    delta = diff_expected(topo, expected) if expected is not None else None

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "topology.json").write_text(to_json(topo), encoding="utf-8")
    (out / "topology.mmd").write_text(mermaid(topo), encoding="utf-8")
    (out / "topology.dot").write_text(dot(topo), encoding="utf-8")
    (out / "report.md").write_text(report(topo, delta), encoding="utf-8")

    print(
        f"visited {len(res.visited)}: {', '.join(res.visited)}"
        + (f" (stopped: {res.stopped_reason})" if res.stopped_reason else "")
    )
    for name, err in sorted(res.failed.items()):
        print(f"FAILED {name}: {err}")
    for lk in topo.links:
        print(f"{lk.status:9} {lk.a}:{lk.a_intf} <-> {lk.b}:{lk.b_intf}")
    for issue in topo.issues:
        print(issue)
    if delta:
        for m in delta.missing:
            print(f"MISSING    {m}")
        for u in delta.unexpected:
            print(f"UNEXPECTED {u}")
    print(f"wrote {out}/topology.{{json,mmd,dot}} and report.md")
    if res.failed:
        return 1
    has_delta = bool(delta and (delta.missing or delta.unexpected))
    return 2 if topo.issues or has_delta else ExitCode.OK
