"""P02 command line.

    python -m p02_config_backup run --inventory inventory/lab.yml --repo ../../backups-repo
    python -m p02_config_backup run ... --limit pa-lab-01 --workers 10 --report reports/out
    python -m p02_config_backup run ... --alert          # post to $NETAUTO_WEBHOOK_URL
    python -m p02_config_backup history --repo ../../backups-repo --device pa-lab-01

Read-only towards devices: there is no --apply, because nothing is ever pushed.
"""

from __future__ import annotations

import argparse
import os
import sys

from netauto_common.exit_codes import ExitCode
from netauto_common.inventory import InventoryError, load_inventory
from netauto_common.logging import setup_logging

from .collectors import Collector, default_collectors
from .gitrepo import BackupRepo
from .runner import alert_text, run_backup, send_alert, write_run_report


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="p02_config_backup")
    p.add_argument("--log-json", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--inventory", "-i", default="inventory/lab.yml")
    r.add_argument("--repo", required=True, help="path of the backup Git repository")
    r.add_argument("--limit", help="comma-separated device names")
    r.add_argument("--workers", type=int, default=5, help="parallel connections (blast radius)")
    r.add_argument("--report", help="directory for the HTML/JSON run report")
    r.add_argument("--alert", action="store_true", help="post a summary to $NETAUTO_WEBHOOK_URL")
    h = sub.add_parser("history")
    h.add_argument("--repo", required=True)
    h.add_argument("--device", required=True)
    h.add_argument("--site", default="lab-dc1")
    h.add_argument("--platform", default="eos")
    return p


def main(argv: list[str] | None = None, collectors: dict[str, Collector] | None = None) -> int:
    args = parser().parse_args(argv)
    setup_logging(json_output=args.log_json)

    if args.cmd == "history":
        repo = BackupRepo(args.repo)
        for line in repo.history(BackupRepo.relpath(args.site, args.device, args.platform)):
            print(line)
        return ExitCode.OK

    try:
        inv = load_inventory(args.inventory)
    except (InventoryError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return ExitCode.CONFIG_ERROR
    if args.limit:
        inv = inv.filter(names=args.limit.split(","))
    result = run_backup(
        inv, BackupRepo(args.repo), collectors or default_collectors(), args.workers
    )

    for c in result.commit.changes:
        print(f"[{c.status:9}] {c.device:12} {c.path} {c.diff.summary() if c.diff else ''}")
    for d, err in sorted(result.failures.items()):
        print(f"[FAILED   ] {d:12} {err}")
    print(f"commit: {result.commit.sha or 'none (no changes)'}")
    if args.report:
        paths = write_run_report(result, args.report)
        print(f"report: {paths['html']}")
    text = alert_text(result)
    if args.alert and text:
        url = os.environ.get("NETAUTO_WEBHOOK_URL", "")
        if url:
            print(f"alert sent: HTTP {send_alert(text, url)}")
        else:
            print("alert requested but NETAUTO_WEBHOOK_URL is empty; message would be:\n" + text)
    return result.exit_code
