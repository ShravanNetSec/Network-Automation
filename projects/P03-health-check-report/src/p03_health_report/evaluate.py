"""Turn facts into checks with OK / WARN / CRIT / UNKNOWN.

Thresholds live in YAML (``data/thresholds.yml``), so operations teams tune them
without touching code. Each check explains *why* it got its status, because a report
that says WARN without a reason gets ignored.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .facts import HealthFacts


class Status(IntEnum):  # ordered: max() gives the worst; values = Nagios exit codes
    OK = 0
    WARN = 1
    CRIT = 2
    UNKNOWN = 3


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    warn: float
    crit: float


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cpu_pct: Limits = Limits(warn=70, crit=90)
    mem_used_pct: Limits = Limits(warn=80, crit=90)
    min_uptime_hours: float = Field(default=24, ge=0)  # below: "recently rebooted" WARN
    interface_errors: Limits = Limits(warn=1, crit=1000)
    approved_versions: dict[str, list[str]] = Field(default_factory=dict)
    ha_healthy_states: list[str] = ["active", "passive", "standalone", "disabled"]
    ignore_down_interfaces: list[str] = Field(default_factory=list)  # regex-free exact names


def load_thresholds(path: str | Path | None) -> Thresholds:
    if path is None:
        return Thresholds()
    return Thresholds(**(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}))


@dataclass(frozen=True)
class Check:
    name: str
    status: Status
    detail: str


@dataclass
class DeviceHealth:
    facts: HealthFacts | None
    device: str
    checks: list[Check]
    error: str | None = None

    @property
    def status(self) -> Status:
        if self.error:
            return Status.CRIT
        return max((c.status for c in self.checks), default=Status.UNKNOWN)


def _level(value: float | None, lim: Limits, label: str, unit: str = "%") -> Check:
    if value is None:
        return Check(label, Status.UNKNOWN, "not provided by this platform/role")
    if value >= lim.crit:
        return Check(label, Status.CRIT, f"{value}{unit} ≥ {lim.crit}{unit}")
    if value >= lim.warn:
        return Check(label, Status.WARN, f"{value}{unit} ≥ {lim.warn}{unit}")
    return Check(label, Status.OK, f"{value}{unit}")


def evaluate(f: HealthFacts, t: Thresholds) -> DeviceHealth:
    checks = [_level(f.cpu_pct, t.cpu_pct, "cpu"), _level(f.mem_used_pct, t.mem_used_pct, "memory")]

    if f.uptime_s is None:
        checks.append(Check("uptime", Status.UNKNOWN, "unknown"))
    else:
        hours = f.uptime_s / 3600
        days = f"{hours / 24:.1f} days"
        checks.append(
            Check("uptime", Status.WARN, f"{days}: rebooted recently?")
            if hours < t.min_uptime_hours
            else Check("uptime", Status.OK, days)
        )

    approved = t.approved_versions.get(f.platform)
    if approved is not None:
        ok = f.os_version in approved
        checks.append(
            Check(
                "os_version",
                Status.OK if ok else Status.WARN,
                f"{f.os_version}" + ("" if ok else f" not in approved {approved}"),
            )
        )

    hw = [
        *(f"temp:{x}" for x in f.temperature_alerts),
        *(f"psu:{x}" for x in f.psu_failed),
        *(f"fan:{x}" for x in f.fans_failed),
    ]
    checks.append(Check("hardware", Status.CRIT if hw else Status.OK, ", ".join(hw) or "no alarms"))

    if f.interfaces:
        down = [
            i.name
            for i in f.interfaces
            if i.is_enabled and not i.is_up and i.name not in t.ignore_down_interfaces
        ]
        checks.append(
            Check(
                "interfaces_down",
                Status.WARN if down else Status.OK,
                f"admin-up but oper-down: {', '.join(down)}" if down else "all enabled up",
            )
        )
        worst = max(f.interfaces, key=lambda i: i.rx_errors + i.tx_errors)
        errs = worst.rx_errors + worst.tx_errors
        lvl = _level(float(errs), t.interface_errors, "interface_errors", unit="")
        checks.append(
            Check(
                lvl.name, lvl.status, f"worst {worst.name}: {errs} errors" if errs else "no errors"
            )
        )

    if f.ha_state is not None:
        healthy = f.ha_state in t.ha_healthy_states
        checks.append(Check("ha_state", Status.OK if healthy else Status.CRIT, f.ha_state))
    return DeviceHealth(f, f.device, checks)
