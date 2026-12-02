"""Common CLI flags, so every project's command line looks the same.

    parser = base_parser("P17 panorama policy-as-code")
    args = parser.parse_args()
    policy = policy_from_args(args)

Dry-run is the default. You have to pass ``--apply`` to change anything.
"""

from __future__ import annotations

import argparse

from .logging import setup_logging
from .safety import ChangePolicy


def base_parser(description: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--inventory", "-i", default="inventory/lab.yml", help="inventory YAML")
    p.add_argument("--limit", help="comma-separated device names to target")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True, help="(default) plan only")
    mode.add_argument("--apply", action="store_true", help="actually make changes")
    p.add_argument("--change-id", default="CHG-LAB-0000", help="change/ticket reference")
    p.add_argument("--max-devices", type=int, default=10, help="blast-radius limit")
    p.add_argument("--batch-size", type=int, default=1)
    p.add_argument("--no-canary", action="store_true", help="skip the single-device canary")
    p.add_argument("--require-approval", action="store_true")
    p.add_argument("--log-json", action="store_true", help="JSON log lines on stderr")
    p.add_argument("--log-level", default="INFO")
    return p


def policy_from_args(args: argparse.Namespace) -> ChangePolicy:
    setup_logging(args.log_level, json_output=args.log_json)
    return ChangePolicy(
        change_id=args.change_id,
        apply=bool(args.apply),
        max_devices=args.max_devices,
        batch_size=args.batch_size,
        canary=not args.no_canary,
        require_approval=args.require_approval,
    )
