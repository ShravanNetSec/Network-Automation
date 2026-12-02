"""ChangeRunner behaviour: dry-run default, idempotency, blast radius,
approval, canary, rollback, and rollback failure."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from netauto_common.backup import BackupStore
from netauto_common.exit_codes import ExitCode
from netauto_common.safety import (
    ChangePolicy,
    ChangeRunner,
    CheckResult,
    Plan,
    Status,
    deny_all,
    env_or_prompt_approver,
)


@dataclass
class FakeDevice:
    """In-memory device: config is a set of lines; desired is the intent."""

    name: str
    config: set[str] = field(default_factory=lambda: {"hostname x"})
    desired: set[str] = field(default_factory=lambda: {"hostname x", "vlan 10"})
    precheck_ok: bool = True
    fail_apply: bool = False
    postcheck_ok: bool = True
    fail_rollback: bool = False
    destructive: bool = False
    calls: list[str] = field(default_factory=list)

    def precheck(self) -> CheckResult:
        self.calls.append("precheck")
        return CheckResult(self.precheck_ok, message="" if self.precheck_ok else "cpu 99%")

    def plan(self) -> Plan:
        self.calls.append("plan")
        add = sorted(self.desired - self.config)
        rem = sorted(self.config - self.desired)
        diff = "\n".join([f"+{x}" for x in add] + [f"-{x}" for x in rem])
        return Plan(diff=diff, destructive=self.destructive or bool(rem), summary=f"{len(add)} add")

    def backup(self) -> str:
        self.calls.append("backup")
        return "\n".join(sorted(self.config))

    def apply(self, plan: Plan) -> None:
        self.calls.append("apply")
        self.config = set(self.desired)
        if self.fail_apply:
            self.config.add("half-applied junk")
            raise RuntimeError("commit failed")

    def postcheck(self) -> CheckResult:
        self.calls.append("postcheck")
        return CheckResult(self.postcheck_ok, message="bgp down")

    def rollback(self, backup: str) -> None:
        self.calls.append("rollback")
        if self.fail_rollback:
            raise RuntimeError("device unreachable")
        self.config = set(backup.splitlines())


def run(devices: list[FakeDevice], **kw: object) -> tuple[ChangeRunner, object]:
    approver = kw.pop("approver", lambda cid, s: True)
    backups = kw.pop("backups", None)
    runner = ChangeRunner(ChangePolicy(**kw), backups=backups, approver=approver)  # type: ignore[arg-type]
    return runner, runner.run(devices)


def test_dry_run_is_default_and_changes_nothing() -> None:
    d = FakeDevice("sw1")
    _, report = run([d])
    assert report.exit_code == ExitCode.CHANGES_PENDING
    assert report.by_status(Status.WOULD_CHANGE) == ["sw1"]
    assert "apply" not in d.calls and d.config == {"hostname x"}


def test_apply_then_second_run_is_idempotent() -> None:
    d = FakeDevice("sw1")
    _, first = run([d], apply=True)
    assert first.exit_code == ExitCode.OK and first.changed == 1
    _, second = run([d], apply=True)
    assert second.changed == 0
    assert second.by_status(Status.NO_CHANGE) == ["sw1"]


def test_blast_radius_blocks_before_touching_devices() -> None:
    devs = [FakeDevice(f"sw{i}") for i in range(3)]
    _, report = run(devs, apply=True, max_devices=2)
    assert report.exit_code == ExitCode.BLAST_RADIUS_EXCEEDED
    assert all(d.calls == [] for d in devs)


def test_precheck_failure_dry_run() -> None:
    _, report = run([FakeDevice("sw1", precheck_ok=False)])
    assert report.exit_code == ExitCode.PRECHECK_FAILED


def test_precheck_failure_blocks_whole_apply() -> None:
    good, bad = FakeDevice("sw1"), FakeDevice("sw2", precheck_ok=False)
    _, report = run([good, bad], apply=True)
    assert report.exit_code == ExitCode.PRECHECK_FAILED
    assert "apply" not in good.calls
    assert report.by_status(Status.SKIPPED) == ["sw1"]


def test_apply_failure_rolls_back_to_backup(tmp_path: object) -> None:
    store = BackupStore(tmp_path)  # type: ignore[arg-type]
    d = FakeDevice("fw1", fail_apply=True)
    _, report = run([d], apply=True, backups=store)
    assert report.exit_code == ExitCode.CHANGE_FAILED_ROLLED_BACK
    assert d.config == {"hostname x"}  # junk removed, original restored
    assert d.calls[-1] == "rollback"
    assert store.latest("fw1").read() == "hostname x"


def test_postcheck_failure_rolls_back() -> None:
    d = FakeDevice("r1", postcheck_ok=False)
    _, report = run([d], apply=True)
    assert report.exit_code == ExitCode.POSTCHECK_FAILED_ROLLED_BACK
    assert d.config == {"hostname x"}


def test_rollback_failure_halts_everything() -> None:
    devs = [FakeDevice("r1", fail_apply=True, fail_rollback=True), FakeDevice("r2")]
    _, report = run(devs, apply=True)
    assert report.exit_code == ExitCode.ROLLBACK_FAILED
    assert report.by_status(Status.SKIPPED) == ["r2"]
    assert "apply" not in devs[1].calls


def test_canary_failure_stops_later_batches() -> None:
    devs = [FakeDevice("c1", postcheck_ok=False), FakeDevice("s2"), FakeDevice("s3")]
    _, report = run(devs, apply=True, batch_size=2)
    assert report.by_status(Status.SKIPPED) == ["s2", "s3"]


def test_failure_mid_batch_skips_rest_of_that_batch() -> None:
    devs = [FakeDevice("a"), FakeDevice("b", fail_apply=True, fail_rollback=True), FakeDevice("c")]
    _, report = run(devs, apply=True, canary=False, batch_size=3)
    assert report.by_status(Status.APPLIED) == ["a"]
    assert report.by_status(Status.SKIPPED) == ["c"]
    assert "precheck" in devs[2].calls and "apply" not in devs[2].calls


def test_dry_run_all_compliant_exits_ok() -> None:
    d = FakeDevice("sw1", config={"hostname x"}, desired={"hostname x"})
    _, report = run([d])
    assert report.exit_code == ExitCode.OK


def test_batches_without_canary_and_continue_on_failure() -> None:
    devs = [FakeDevice("a", postcheck_ok=False), FakeDevice("b"), FakeDevice("c")]
    _, report = run(devs, apply=True, canary=False, batch_size=2, stop_on_failure=False)
    assert report.by_status(Status.APPLIED) == ["b", "c"]
    assert report.exit_code == ExitCode.POSTCHECK_FAILED_ROLLED_BACK


def test_destructive_change_requires_approval() -> None:
    d = FakeDevice("sw1", config={"hostname x", "vlan 99"}, desired={"hostname x"})
    _, report = run([d], apply=True, approver=deny_all)
    assert report.exit_code == ExitCode.APPROVAL_DENIED
    assert d.config == {"hostname x", "vlan 99"}


def test_approval_summary_lists_destructive_items() -> None:
    seen: list[str] = []

    def approver(cid: str, summary: str) -> bool:
        seen.append(summary)
        return True

    d = FakeDevice("sw1", config={"hostname x", "vlan 99"}, desired={"hostname x"})
    _, report = run([d], apply=True, approver=approver, change_id="CHG1")
    assert report.exit_code == ExitCode.OK
    assert "DESTRUCTIVE" in seen[0] and "-vlan 99" in seen[0] and "CHG1" in seen[0]


def test_require_approval_flag_for_non_destructive() -> None:
    _, report = run([FakeDevice("sw1")], apply=True, require_approval=True, approver=deny_all)
    assert report.exit_code == ExitCode.APPROVAL_DENIED


def test_backup_failure_is_treated_as_precheck_failure() -> None:
    d = FakeDevice("sw1")
    d.backup = lambda: (_ for _ in ()).throw(OSError("disk full"))  # type: ignore[method-assign]
    _, report = run([d], apply=True)
    assert report.exit_code == ExitCode.PRECHECK_FAILED
    assert d.config == {"hostname x"}


def test_invalid_policy() -> None:
    with pytest.raises(ValueError):
        ChangeRunner(ChangePolicy(batch_size=0))


def test_env_approver_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NETAUTO_APPROVED_CHANGE", "CHG42")
    assert env_or_prompt_approver("CHG42", "x") is True


def test_env_approver_denies_without_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NETAUTO_APPROVED_CHANGE", raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert env_or_prompt_approver("CHG42", "x") is False


def test_prompt_approver_requires_exact_phrase(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NETAUTO_APPROVED_CHANGE", raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _p: "yes")
    assert env_or_prompt_approver("CHG42", "x") is False
    monkeypatch.setattr("builtins.input", lambda _p: "APPROVE CHG42")
    assert env_or_prompt_approver("CHG42", "x") is True
