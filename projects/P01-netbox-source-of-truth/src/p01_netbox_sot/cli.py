"""P01 command line.

    python -m p01_netbox_sot validate --seed data/lab-seed.yml
    python -m p01_netbox_sot plan     --seed data/lab-seed.yml            # dry-run (default)
    python -m p01_netbox_sot apply    --seed data/lab-seed.yml --change-id CHG0001
    python -m p01_netbox_sot orphans  --seed data/lab-seed.yml
    python -m p01_netbox_sot inventory --format ansible --out inventory/from-netbox.yml

NetBox URL: --url or $NETBOX_URL. Token: $NETBOX_TOKEN (or NETBOX_TOKEN_FILE / keyring).
``--memory`` swaps in an empty in-memory NetBox for offline demos.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from pathlib import Path

import yaml
from netauto_common.exit_codes import ExitCode
from netauto_common.logging import setup_logging
from netauto_common.safety import ChangePolicy, ChangeRunner
from netauto_common.secrets import get_secret

from .backend import Backend, MemoryBackend
from .inventory import ansible_inventory, netauto_inventory
from .model import load_seed
from .sync import NetBoxSyncTarget

BackendFactory = Callable[[argparse.Namespace], Backend]


def default_backend(args: argparse.Namespace) -> Backend:
    if args.memory:
        return MemoryBackend()
    from .pynetbox_backend import PynetboxBackend  # imported lazily: optional dependency

    url = args.url or os.environ.get("NETBOX_URL", "http://127.0.0.1:8080")
    return PynetboxBackend(url, get_secret(args.token_env).reveal())


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="p01_netbox_sot", description=__doc__.splitlines()[0])
    p.add_argument("--url")
    p.add_argument("--token-env", default="NETBOX_TOKEN")
    p.add_argument("--memory", action="store_true", help="use an in-memory NetBox (offline demo)")
    p.add_argument("--log-json", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "plan", "apply", "orphans"):
        s = sub.add_parser(name)
        s.add_argument("--seed", default="data/lab-seed.yml")
        if name == "apply":
            s.add_argument("--change-id", required=True)
            s.add_argument("--require-approval", action="store_true")
    inv = sub.add_parser("inventory")
    inv.add_argument("--format", choices=["ansible", "netauto"], default="ansible")
    inv.add_argument("--managed-tag", default="netauto-managed")
    inv.add_argument("--overrides", help="YAML: {device: {host: ..., port: ...}} lab redirects")
    inv.add_argument("--out", help="file to write (default: stdout)")
    return p


def main(argv: list[str] | None = None, backend_factory: BackendFactory = default_backend) -> int:
    args = parser().parse_args(argv)
    setup_logging(json_output=args.log_json)

    if args.cmd == "inventory":
        overrides = yaml.safe_load(Path(args.overrides).read_text()) if args.overrides else {}
        fn = ansible_inventory if args.format == "ansible" else netauto_inventory
        text = yaml.safe_dump(
            fn(backend_factory(args), args.managed_tag, overrides), sort_keys=False
        )
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
        return ExitCode.OK

    try:
        seed = load_seed(args.seed)
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return ExitCode.CONFIG_ERROR
    if args.cmd == "validate":
        print(
            f"seed OK: {len(seed.devices)} devices, {len(seed.prefixes)} prefixes, "
            f"{len(seed.vlans)} vlans"
        )
        return ExitCode.OK

    target = NetBoxSyncTarget(backend_factory(args), seed)
    if args.cmd == "orphans":
        pre = target.precheck()
        if not pre.ok:
            print(pre.message, file=sys.stderr)
            return ExitCode.PRECHECK_FAILED
        orphans = target.sync_plan.orphans
        print("\n".join(orphans) if orphans else "no orphans")
        print("(report only: P01 never deletes; review and remove in NetBox if intended)")
        return ExitCode.OK

    policy = ChangePolicy(
        change_id=getattr(args, "change_id", "CHG-LAB-0000"),
        apply=args.cmd == "apply",
        max_devices=1,
        require_approval=getattr(args, "require_approval", False),
    )
    report = ChangeRunner(policy).run([target])
    for r in report.results:
        print(f"[{r.status.value}] {r.device}: {r.message}")
        if r.diff:
            print(r.diff)
    print(report.message)
    return int(report.exit_code)
