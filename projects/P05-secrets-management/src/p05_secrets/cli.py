"""P05 command line.

    python -m p05_secrets get PANOS_API_KEY            # where does it come from? (never printed)
    python -m p05_secrets rotate --device pa-lab-01    # dry-run (default)
    python -m p05_secrets rotate --device pa-lab-01 --apply --change-id CHG0001
    python -m p05_secrets audit ../..                  # report-only repo audit

Vault: VAULT_ADDR + (VAULT_TOKEN | VAULT_ROLE_ID/VAULT_SECRET_ID). Map: data/secret-map.yml.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable

from netauto_common.exit_codes import ExitCode
from netauto_common.inventory import InventoryError, load_inventory
from netauto_common.logging import setup_logging
from netauto_common.safety import ChangePolicy, ChangeRunner
from netauto_common.secrets import env_file_provider, env_provider, keyring_provider

from .audit import audit
from .rotate import ClientFactory, PanosKeyRotation
from .vault import KV2, HvacKV2, VaultProvider, load_secret_map

KVFactory = Callable[[], KV2]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="p05_secrets")
    p.add_argument("--log-json", action="store_true")
    p.add_argument("--map", default="data/secret-map.yml")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("get", help="resolve a secret and say where it came from (never prints it)")
    g.add_argument("name")
    r = sub.add_parser("rotate", help="rotate a PAN-OS API key stored in Vault")
    r.add_argument("--device", required=True)
    r.add_argument("--inventory", "-i", default="inventory/lab.yml")
    r.add_argument("--apply", action="store_true")
    r.add_argument("--change-id", default="CHG-LAB-0000")
    a = sub.add_parser("audit", help="report-only scan for secret-handling mistakes")
    a.add_argument("path", nargs="?", default=".")
    return p


def main(
    argv: list[str] | None = None,
    kv_factory: KVFactory = HvacKV2.from_env,
    client_factory: ClientFactory | None = None,
) -> int:
    args = parser().parse_args(argv)
    setup_logging(json_output=args.log_json)

    if args.cmd == "audit":
        findings = audit(args.path)
        for f in findings:
            print(f"{f.severity.upper():6} {f.rule:18} {f.path}:{f.line}  {f.detail}")
        print(f"{len(findings)} finding(s) (report only; nothing was changed)")
        return 1 if any(f.severity == "high" for f in findings) else ExitCode.OK

    secret_map = load_secret_map(args.map)

    if args.cmd == "get":
        sources: list[tuple[str, Callable[[str], str | None]]] = [
            ("env", env_provider),
            ("env-file", env_file_provider),
        ]
        try:
            sources.append(("vault", VaultProvider(kv_factory(), secret_map)))
        except Exception as exc:
            print(f"(vault unavailable: {type(exc).__name__})", file=sys.stderr)
        sources.append(("keyring", keyring_provider))
        for label, provider in sources:
            value = provider(args.name)
            if value:
                print(f"{args.name}: Secret('***') length={len(value)} source={label}")
                return ExitCode.OK
        print(f"{args.name}: not found in env, env-file, vault or keyring", file=sys.stderr)
        return ExitCode.CONFIG_ERROR

    try:
        device = load_inventory(args.inventory).get(args.device)
    except (InventoryError, ValueError, OSError, KeyError) as exc:
        print(f"inventory: {exc}", file=sys.stderr)
        return ExitCode.CONFIG_ERROR
    ref = secret_map.get("PANOS_API_KEY")
    path = str(device.data.get("vault_path") or (ref.path if ref else ""))
    target = PanosKeyRotation(device, kv_factory(), path, client_factory)
    report = ChangeRunner(
        ChangePolicy(change_id=args.change_id, apply=args.apply, max_devices=1)
    ).run([target])
    for res in report.results:
        print(f"[{res.status.value}] {res.device}: {res.message}\n{res.diff}")
    print(report.message)
    return int(report.exit_code)
