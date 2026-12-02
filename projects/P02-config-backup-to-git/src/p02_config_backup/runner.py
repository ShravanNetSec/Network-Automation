"""Orchestrates one backup run.

Collection is parallel (bounded by ``workers``) and every device is isolated: one
unreachable switch never stops the others from being backed up. Writing to Git is
serial (one commit per run).

Exit codes: 0 = nothing changed, 2 = config changes were committed (a "drift" signal for
schedulers), 1 = at least one device failed (the others were still saved).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from netauto_common.inventory import Device, Inventory
from netauto_common.reporting import write_report

from .collectors import Collector
from .gitrepo import BackupRepo, CommitResult
from .sanitize import sanitize

log = logging.getLogger(__name__)


@dataclass
class RunResult:
    run_id: str
    commit: CommitResult
    failures: dict[str, str] = field(default_factory=dict)
    masked: dict[str, int] = field(default_factory=dict)

    @property
    def exit_code(self) -> int:
        if self.failures:
            return 1
        return 2 if self.commit.changed else 0

    def summary(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "commit": self.commit.sha,
            "devices_ok": len(self.commit.changes),
            "devices_failed": len(self.failures),
            "devices_changed": len(self.commit.changed),
        }


def _collect_one(
    device: Device, collectors: dict[str, Collector]
) -> tuple[str, str | None, str | None]:
    collector = collectors.get(device.platform)
    if collector is None:
        return device.name, None, f"no collector for platform {device.platform!r}"
    try:
        return device.name, collector.collect(device), None
    except Exception as exc:  # isolate per device; logged and reported, never raised
        log.warning("collect failed", extra={"device": device.name, "error": str(exc)})
        first_line = next((ln for ln in str(exc).splitlines() if ln.strip()), "")
        return device.name, None, f"{type(exc).__name__}: {first_line}"


def run_backup(
    inventory: Inventory,
    repo: BackupRepo,
    collectors: dict[str, Collector],
    workers: int = 5,
    run_id: str | None = None,
) -> RunResult:
    run_id = run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    devices = {d.name: d for d in inventory}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(lambda d: _collect_one(d, collectors), devices.values()))

    failures: dict[str, str] = {}
    masked: dict[str, int] = {}
    staged = []
    for name, text, error in sorted(results):
        if error is not None or text is None:
            failures[name] = error or "no output"
            continue
        dev = devices[name]
        clean = sanitize(dev.platform, text)
        masked[name] = clean.secrets_masked
        staged.append(repo.stage(dev.site, dev.name, dev.platform, clean.text))
    commit = repo.commit(staged, run_id)
    result = RunResult(run_id, commit, failures, masked)
    log.info("backup run finished", extra=result.summary())
    return result


def write_run_report(result: RunResult, out_dir: str | Path) -> dict[str, Path]:
    rows = [
        {
            "device": c.device,
            "file": c.path,
            "status": c.status,
            "diff": c.diff.summary() if c.diff else "",
            "secrets masked": result.masked.get(c.device, 0),
        }
        for c in result.commit.changes
    ]
    rows += [
        {"device": d, "file": "", "status": "FAILED", "diff": err, "secrets masked": 0}
        for d, err in sorted(result.failures.items())
    ]
    ctx = {"title": f"Config backup {result.run_id}", "summary": result.summary(), "rows": rows}
    return write_report(out_dir, f"backup-{result.run_id}", ctx)


def alert_text(result: RunResult) -> str | None:
    """Short chat message, or None when there is nothing worth telling anyone."""
    if not result.commit.changed and not result.failures:
        return None
    parts = [f"Config backup {result.run_id}:"]
    for c in result.commit.changed:
        parts.append(f"• {c.device}: {c.status} ({c.diff.summary() if c.diff else ''})")
    for d, err in sorted(result.failures.items()):
        parts.append(f"• {d}: FAILED: {err[:120]}")
    if result.commit.sha:
        parts.append(f"commit {result.commit.sha[:8]}")
    return "\n".join(parts)


def send_alert(text: str, webhook_url: str, client: httpx.Client | None = None) -> int:
    """Slack/Teams-compatible incoming webhook (``{"text": ...}``). Returns the HTTP status."""
    http = client or httpx.Client(timeout=10)
    try:
        return http.post(webhook_url, json={"text": text}).status_code
    finally:
        if client is None:
            http.close()
