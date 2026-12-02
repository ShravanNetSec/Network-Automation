"""Chapter 13: safe change design with the library's ChangeRunner.

Three runs against in-memory switches: a dry run, an apply, and an apply where the
second device fails its post-check and is rolled back automatically.
Run: python docs/00-foundations/examples/ex13_safe_change.py
"""

from __future__ import annotations

from dataclasses import dataclass, field

from netauto_common.safety import ChangePolicy, ChangeRunner, CheckResult, Plan


@dataclass
class LabSwitch:
    name: str
    lines: set[str] = field(default_factory=lambda: {"hostname x", "ntp server 10.0.0.1"})
    breaks_on_change: bool = False  # simulate a change that takes the uplink down

    desired = frozenset({"hostname x", "ntp server 10.0.0.1", "logging host 10.0.0.9"})

    def precheck(self) -> CheckResult:
        return CheckResult(ok=True)

    def plan(self) -> Plan:
        add = sorted(self.desired - self.lines)
        return Plan(diff="\n".join(f"+ {a}" for a in add), summary=f"{len(add)} line(s)")

    def backup(self) -> str:
        return "\n".join(sorted(self.lines))

    def apply(self, plan: Plan) -> None:
        self.lines |= self.desired

    def postcheck(self) -> CheckResult:
        return CheckResult(ok=not self.breaks_on_change, message="uplink down after change")

    def rollback(self, backup: str) -> None:
        self.lines = set(backup.splitlines())


def summarise(label: str, report: object) -> str:
    rows = ", ".join(f"{r.device}={r.status.value}" for r in report.results)  # type: ignore[attr-defined]
    return f"{label}: exit={int(report.exit_code)} [{rows}]"  # type: ignore[attr-defined]


def main() -> str:
    out = []
    devices = [LabSwitch("sw1"), LabSwitch("sw2")]
    out.append(summarise("dry-run", ChangeRunner(ChangePolicy()).run(devices)))
    out.append(summarise("apply", ChangeRunner(ChangePolicy(apply=True)).run(devices)))
    out.append(summarise("re-apply", ChangeRunner(ChangePolicy(apply=True)).run(devices)))

    devices = [LabSwitch("sw3"), LabSwitch("sw4", breaks_on_change=True), LabSwitch("sw5")]
    report = ChangeRunner(ChangePolicy(apply=True, canary=False, batch_size=3)).run(devices)
    out.append(summarise("apply with a failure", report))
    out.append(f"sw4 restored to backup: {'logging host 10.0.0.9' not in devices[1].lines}")
    return "\n".join(out)


if __name__ == "__main__":
    print(main())
