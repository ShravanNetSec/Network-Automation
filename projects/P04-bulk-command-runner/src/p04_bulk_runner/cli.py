"""P04 command line.

    python -m p04_bulk_runner check "show ip int brief | include up"     # is this allowed?
    python -m p04_bulk_runner run -i inventory/lab.yml --commands data/commands.yml --out out
    python -m p04_bulk_runner run -i inventory/lab.yml --command "show version" --parser textfsm

Exit: 0 all commands succeeded, 1 some failed (results still saved), 40 refused by the guard,
50 bad input.
"""

from __future__ import annotations

import argparse
import sys

from netauto_common.exit_codes import ExitCode
from netauto_common.inventory import InventoryError, load_inventory
from netauto_common.logging import setup_logging

from .guard import CommandRefusedError, check, enforce
from .runner import CommandSet, CommandSpec, load_commands, run, write
from .transport import NETMIKO_TYPES, NetmikoTransport, Transport, VtyshTransport


def default_transports() -> dict[str, Transport]:
    ssh = NetmikoTransport()
    t: dict[str, Transport] = {p: ssh for p in NETMIKO_TYPES}
    t["frr"] = VtyshTransport()  # containerlab FRR nodes have no sshd
    return t


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="p04_bulk_runner")
    p.add_argument("--log-json", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="explain whether a command passes the read-only guard")
    c.add_argument("command")
    r = sub.add_parser("run")
    r.add_argument("--inventory", "-i", default="inventory/lab.yml")
    r.add_argument("--limit")
    src = r.add_mutually_exclusive_group(required=True)
    src.add_argument("--commands", help="YAML command set per platform")
    src.add_argument("--command", help="one ad-hoc command for every device")
    r.add_argument("--parser", default="raw", choices=["raw", "json", "textfsm", "ttp", "genie"])
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--out", default="out")
    return p


def main(argv: list[str] | None = None, transports: dict[str, Transport] | None = None) -> int:
    args = parser().parse_args(argv)
    setup_logging(json_output=args.log_json)
    if args.cmd == "check":
        v = check(args.command)
        print(f"{'ALLOWED' if v.allowed else 'REFUSED'}: {v.reason}")
        return ExitCode.OK if v.allowed else ExitCode.APPROVAL_DENIED

    try:
        inv = load_inventory(args.inventory)
        if args.commands:
            commands = load_commands(args.commands)
        else:
            spec = CommandSpec(command=enforce(args.command), parser=args.parser)
            commands = CommandSet(platforms={d.platform: [spec] for d in inv})
    except CommandRefusedError as exc:
        print(exc, file=sys.stderr)
        return ExitCode.APPROVAL_DENIED
    except (InventoryError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return ExitCode.CONFIG_ERROR
    if args.limit:
        inv = inv.filter(names=args.limit.split(","))

    result = run(inv, commands, transports or default_transports(), args.workers)
    for x in result.results:
        rows = (
            len(x.parsed)
            if isinstance(x.parsed, list)
            else ("dict" if isinstance(x.parsed, dict) else "raw")
        )
        print(f"{'ok ' if x.ok else 'ERR'} {x.device:10} {x.command:45} {x.error or rows}")
    print(f"output: {write(result, args.out)}")
    return 1 if result.failed else ExitCode.OK
