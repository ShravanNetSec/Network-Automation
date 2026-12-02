"""P03 command line.

    python -m p03_health_report run --inventory inventory/lab.yml --out reports/out
    python -m p03_health_report run ... --format html,xlsx,json --thresholds data/thresholds.yml

Exit codes follow the Nagios convention, so monitoring systems can run this directly:
0 = all OK, 1 = at least one WARN, 2 = at least one CRIT or unreachable device, 3 = only UNKNOWN.
"""

from __future__ import annotations

import argparse
import logging
import sys
from concurrent.futures import ThreadPoolExecutor

from netauto_common.exit_codes import ExitCode
from netauto_common.inventory import Device, InventoryError, load_inventory
from netauto_common.logging import setup_logging

from .evaluate import DeviceHealth, Status, Thresholds, evaluate, load_thresholds
from .facts import FactsSource, NapalmSource, PanosSource
from .report import write_all

log = logging.getLogger(__name__)


def default_sources() -> dict[str, FactsSource]:
    napalm = NapalmSource()
    panos = PanosSource()
    return {
        "eos": napalm,
        "ios": napalm,
        "iosxe": napalm,
        "nxos": napalm,
        "junos": napalm,
        "panos": panos,
        "panorama": panos,
    }


def check_device(device: Device, sources: dict[str, FactsSource], t: Thresholds) -> DeviceHealth:
    src = sources.get(device.platform)
    if src is None:
        return DeviceHealth(None, device.name, [], f"no facts source for {device.platform!r}")
    try:
        return evaluate(src.collect(device), t)
    except Exception as exc:  # per-device isolation
        log.warning("health collect failed", extra={"device": device.name, "error": str(exc)})
        first = next((ln for ln in str(exc).splitlines() if ln.strip()), "")
        return DeviceHealth(None, device.name, [], f"unreachable: {type(exc).__name__}: {first}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="p03_health_report")
    p.add_argument("--log-json", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--inventory", "-i", default="inventory/lab.yml")
    r.add_argument("--limit")
    r.add_argument("--thresholds", default="data/thresholds.yml")
    r.add_argument("--out", default="reports/out")
    r.add_argument("--format", default="html,xlsx,json")
    r.add_argument("--workers", type=int, default=10)
    return p


def main(argv: list[str] | None = None, sources: dict[str, FactsSource] | None = None) -> int:
    args = parser().parse_args(argv)
    setup_logging(json_output=args.log_json)
    try:
        inv = load_inventory(args.inventory)
        thresholds = load_thresholds(args.thresholds)
    except (InventoryError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return ExitCode.CONFIG_ERROR
    if args.limit:
        inv = inv.filter(names=args.limit.split(","))
    srcs = sources or default_sources()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        results = list(pool.map(lambda d: check_device(d, srcs, thresholds), inv))

    for r in sorted(results, key=lambda x: (-x.status, x.device)):
        issues = [
            f"{c.name}={c.status.name}({c.detail})" for c in r.checks if c.status != Status.OK
        ]
        print(f"{r.status.name:8} {r.device:12} {r.error or '; '.join(issues) or 'all checks OK'}")
    files = write_all(results, args.out, set(args.format.split(",")))
    for kind, path in files.items():
        print(f"{kind}: {path}")
    worst = max((r.status for r in results), default=Status.UNKNOWN)
    return int(worst)
