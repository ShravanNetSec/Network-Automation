"""ChangeRunner: the one safe-change pipeline every project reuses.

```
            +-------------------- phase 1: read-only ---------------------+
targets --> | blast-radius check -> per device: precheck + plan (diff)     |
            +-------------------------------------------------------------+
                 | dry-run (default) -> report "would change", exit 0/2
                 v --apply
            approval gate (destructive or require_approval)
                 v
            +---------------- phase 2: change, in batches ----------------+
            | canary batch (1 device) first, then batches of batch_size   |
            | per device: backup -> apply -> postcheck                     |
            |   apply error or postcheck fail -> rollback(backup)          |
            |   rollback error -> HALT everything (ROLLBACK_FAILED)        |
            +-------------------------------------------------------------+
```

A project only implements :class:`ChangeTarget` for its platform. The
runner owns the ordering, dry-run default, blast radius, approval, batching
and rollback, so none of those can be forgotten in a single project.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from .backup import BackupStore
from .exit_codes import ExitCode

log = logging.getLogger(__name__)


# ----------------------------------------------------------------- contracts
@dataclass(frozen=True)
class CheckResult:
    ok: bool
    details: dict[str, object] = field(default_factory=dict)
    message: str = ""


@dataclass(frozen=True)
class Plan:
    """What would change on one device. ``diff`` empty == already compliant."""

    diff: str = ""
    destructive: bool = False  # deletes rules/objects/VLANs, reloads, upgrades...
    summary: str = ""

    @property
    def empty(self) -> bool:
        return not self.diff.strip()


class ChangeTarget(Protocol):
    """Implement this once per platform/project. All methods except apply/rollback
    must be read-only."""

    name: str

    def precheck(self) -> CheckResult: ...
    def plan(self) -> Plan: ...
    def backup(self) -> str: ...
    def apply(self, plan: Plan) -> None: ...
    def postcheck(self) -> CheckResult: ...
    def rollback(self, backup: str) -> None: ...


# ----------------------------------------------------------------- approval
Approver = Callable[[str, str], bool]  # (change_id, summary) -> approved?

APPROVAL_ENV = "NETAUTO_APPROVED_CHANGE"


def env_or_prompt_approver(change_id: str, summary: str) -> bool:
    """Approve when ``NETAUTO_APPROVED_CHANGE`` equals *change_id* (set by a CI
    job after PR approval), or when a human at a TTY types ``APPROVE <id>``.
    Non-interactive with no env token means denied, so it fails safe."""
    if os.environ.get(APPROVAL_ENV) == change_id:
        log.info("approved via environment token", extra={"change_id": change_id})
        return True
    if not sys.stdin.isatty():
        log.error("approval required but no TTY and no token", extra={"change_id": change_id})
        return False
    print(summary, file=sys.stderr)
    answer = input(f"Type 'APPROVE {change_id}' to proceed: ")
    return answer.strip() == f"APPROVE {change_id}"


def deny_all(change_id: str, summary: str) -> bool:
    return False


# ----------------------------------------------------------------- policy/results
@dataclass(frozen=True)
class ChangePolicy:
    change_id: str = "CHG-UNSET"
    apply: bool = False  # dry-run unless explicitly told otherwise
    max_devices: int = 10  # blast radius
    batch_size: int = 1
    canary: bool = True  # first device alone; failure there stops the run
    stop_on_failure: bool = True
    require_approval: bool = False  # force approval even for non-destructive changes


class Status(StrEnum):
    NO_CHANGE = "no_change"
    WOULD_CHANGE = "would_change"
    APPLIED = "applied"
    PRECHECK_FAILED = "precheck_failed"
    CHANGE_FAILED_ROLLED_BACK = "change_failed_rolled_back"
    POSTCHECK_FAILED_ROLLED_BACK = "postcheck_failed_rolled_back"
    ROLLBACK_FAILED = "rollback_failed"
    SKIPPED = "skipped"
    APPROVAL_DENIED = "approval_denied"


_FAILURES = {
    Status.PRECHECK_FAILED,
    Status.CHANGE_FAILED_ROLLED_BACK,
    Status.POSTCHECK_FAILED_ROLLED_BACK,
    Status.ROLLBACK_FAILED,
}


@dataclass
class DeviceResult:
    device: str
    status: Status
    diff: str = ""
    message: str = ""


@dataclass
class RunReport:
    change_id: str
    applied_mode: bool
    results: list[DeviceResult] = field(default_factory=list)
    exit_code: ExitCode = ExitCode.OK
    message: str = ""

    def by_status(self, status: Status) -> list[str]:
        return [r.device for r in self.results if r.status == status]

    @property
    def changed(self) -> int:
        return len(self.by_status(Status.APPLIED))


# ----------------------------------------------------------------- runner
class ChangeRunner:
    def __init__(
        self,
        policy: ChangePolicy,
        backups: BackupStore | None = None,
        approver: Approver = env_or_prompt_approver,
    ) -> None:
        if policy.batch_size < 1 or policy.max_devices < 1:
            raise ValueError("batch_size and max_devices must be >= 1")
        self.policy = policy
        self.backups = backups
        self.approver = approver

    def _batches(self, items: Sequence[ChangeTarget]) -> list[list[ChangeTarget]]:
        rest = list(items)
        out: list[list[ChangeTarget]] = []
        if self.policy.canary and rest:
            out.append([rest.pop(0)])
        size = self.policy.batch_size
        out.extend(rest[i : i + size] for i in range(0, len(rest), size))
        return out

    def run(self, targets: Sequence[ChangeTarget]) -> RunReport:
        p = self.policy
        report = RunReport(change_id=p.change_id, applied_mode=p.apply)

        # 0. blast radius, checked before we even talk to a device
        if len(targets) > p.max_devices:
            return self._finish(
                report,
                ExitCode.BLAST_RADIUS_EXCEEDED,
                f"{len(targets)} targets exceeds max_devices={p.max_devices}; "
                "narrow the scope or raise the limit deliberately",
            )

        # 1. read-only phase: precheck + plan on every device
        planned = self._plan_phase(targets, report)
        precheck_failed = bool(report.by_status(Status.PRECHECK_FAILED))

        if not p.apply:
            self._mark(report, planned, Status.WOULD_CHANGE)
            code = ExitCode.OK
            if precheck_failed:
                code = ExitCode.PRECHECK_FAILED
            elif planned:
                code = ExitCode.CHANGES_PENDING
            return self._finish(report, code, "dry-run: nothing was changed (use --apply)")

        if precheck_failed and p.stop_on_failure:
            self._mark(report, planned, Status.SKIPPED, "precheck failed elsewhere")
            return self._finish(
                report, ExitCode.PRECHECK_FAILED, "precheck failed; no device was changed"
            )

        # 2. approval gate
        destructive = any(plan.destructive for _, plan in planned)
        if planned and (destructive or p.require_approval):
            summary = self._approval_summary(planned, destructive)
            if not self.approver(p.change_id, summary):
                self._mark(report, planned, Status.APPROVAL_DENIED)
                return self._finish(
                    report, ExitCode.APPROVAL_DENIED, "approval denied; nothing was changed"
                )

        # 3. change phase: canary first, then batches; any stop-worthy failure
        #    skips every device that has not started yet
        self._change_phase(planned, report)
        return self._finish(report, self._exit_code(report), f"{report.changed} device(s) changed")

    # -- phases
    @staticmethod
    def _plan_phase(
        targets: Sequence[ChangeTarget], report: RunReport
    ) -> list[tuple[ChangeTarget, Plan]]:
        planned: list[tuple[ChangeTarget, Plan]] = []
        for t in targets:
            pre = t.precheck()
            if not pre.ok:
                report.results.append(DeviceResult(t.name, Status.PRECHECK_FAILED, "", pre.message))
                continue
            plan = t.plan()
            if plan.empty:
                report.results.append(DeviceResult(t.name, Status.NO_CHANGE))
            else:
                planned.append((t, plan))
        return planned

    def _change_phase(self, planned: list[tuple[ChangeTarget, Plan]], report: RunReport) -> None:
        plans = {t.name: plan for t, plan in planned}
        halted = False
        for batch in self._batches([t for t, _ in planned]):
            for t in batch:
                if halted:
                    report.results.append(
                        DeviceResult(t.name, Status.SKIPPED, plans[t.name].diff, "run halted")
                    )
                    continue
                res = self._change_one(t, plans[t.name])
                report.results.append(res)
                if res.status == Status.ROLLBACK_FAILED or (
                    res.status in _FAILURES and self.policy.stop_on_failure
                ):
                    halted = True

    @staticmethod
    def _mark(
        report: RunReport,
        planned: list[tuple[ChangeTarget, Plan]],
        status: Status,
        message: str = "",
    ) -> None:
        for t, plan in planned:
            report.results.append(DeviceResult(t.name, status, plan.diff, message or plan.summary))

    def _finish(self, report: RunReport, code: ExitCode, message: str) -> RunReport:
        report.exit_code = code
        report.message = message
        level = logging.INFO if code in (ExitCode.OK, ExitCode.CHANGES_PENDING) else logging.ERROR
        log.log(level, message, extra={"change_id": self.policy.change_id, "exit": int(code)})
        return report

    # -- helpers
    def _change_one(self, t: ChangeTarget, plan: Plan) -> DeviceResult:
        try:
            backup = t.backup()
        except Exception as exc:
            return DeviceResult(t.name, Status.PRECHECK_FAILED, plan.diff, f"backup failed: {exc}")
        if self.backups is not None:
            self.backups.save(t.name, backup)

        failure: Status | None = None
        reason = ""
        try:
            t.apply(plan)
        except Exception as exc:
            failure, reason = Status.CHANGE_FAILED_ROLLED_BACK, f"apply failed: {exc}"
        else:
            post = t.postcheck()
            if not post.ok:
                failure = Status.POSTCHECK_FAILED_ROLLED_BACK
                reason = f"postcheck failed: {post.message}"

        if failure is None:
            log.info("applied", extra={"device": t.name, "change_id": self.policy.change_id})
            return DeviceResult(t.name, Status.APPLIED, plan.diff)

        log.warning("rolling back", extra={"device": t.name, "reason": reason})
        try:
            t.rollback(backup)
        except Exception as exc:
            log.critical("ROLLBACK FAILED", extra={"device": t.name, "error": str(exc)})
            return DeviceResult(
                t.name, Status.ROLLBACK_FAILED, plan.diff, f"{reason}; rollback failed: {exc}"
            )
        return DeviceResult(t.name, failure, plan.diff, reason)

    def _approval_summary(self, planned: list[tuple[ChangeTarget, Plan]], destructive: bool) -> str:
        lines = [
            f"Change {self.policy.change_id}: {len(planned)} device(s)"
            + (" - CONTAINS DESTRUCTIVE ACTIONS" if destructive else ""),
        ]
        for t, plan in planned:
            flag = " [DESTRUCTIVE]" if plan.destructive else ""
            lines.append(f"--- {t.name}{flag}: {plan.summary or 'see diff'}")
            lines.append(plan.diff)
        return "\n".join(lines)

    @staticmethod
    def _exit_code(report: RunReport) -> ExitCode:
        statuses = {r.status for r in report.results}
        if Status.ROLLBACK_FAILED in statuses:
            return ExitCode.ROLLBACK_FAILED
        if Status.POSTCHECK_FAILED_ROLLED_BACK in statuses:
            return ExitCode.POSTCHECK_FAILED_ROLLED_BACK
        if Status.CHANGE_FAILED_ROLLED_BACK in statuses:
            return ExitCode.CHANGE_FAILED_ROLLED_BACK
        if Status.PRECHECK_FAILED in statuses:
            return ExitCode.PRECHECK_FAILED
        return ExitCode.OK
