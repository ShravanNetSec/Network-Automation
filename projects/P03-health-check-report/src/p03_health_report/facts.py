"""Vendor-neutral health facts plus the sources that fill them.

Every source returns :class:`HealthFacts`. The evaluator and the reports never see a
vendor format. A value a platform can't provide stays ``None`` and is reported as
UNKNOWN, never guessed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from defusedxml.ElementTree import fromstring
from netauto_common.inventory import Device
from netauto_common.labguard import assert_lab_target
from netauto_common.retry import TransientError, retry
from netauto_common.secrets import get_secret


@dataclass
class Interface:
    name: str
    is_enabled: bool
    is_up: bool
    rx_errors: int = 0
    tx_errors: int = 0
    description: str = ""


@dataclass
class HealthFacts:
    device: str
    platform: str
    hostname: str = ""
    vendor: str = ""
    model: str = ""
    serial: str = ""
    os_version: str = ""
    uptime_s: float | None = None
    cpu_pct: float | None = None
    mem_used_pct: float | None = None
    temperature_alerts: list[str] = field(default_factory=list)
    psu_failed: list[str] = field(default_factory=list)
    fans_failed: list[str] = field(default_factory=list)
    interfaces: list[Interface] = field(default_factory=list)
    ha_state: str | None = None  # firewalls: active / passive / standalone / ...
    extra: dict[str, Any] = field(default_factory=dict)


class FactsSource(Protocol):
    def collect(self, device: Device) -> HealthFacts: ...


# --------------------------------------------------------------------- NAPALM
NAPALM_DRIVERS = {"eos": "eos", "ios": "ios", "iosxe": "ios", "nxos": "nxos_ssh", "junos": "junos"}


def from_napalm(
    device: Device,
    facts: dict[str, Any],
    env: dict[str, Any],
    intfs: dict[str, Any],
    counters: dict[str, Any],
) -> HealthFacts:
    """Map raw NAPALM getter output to HealthFacts (pure function, easy to test)."""
    cpus = [c.get("%usage") for c in (env.get("cpu") or {}).values() if c.get("%usage") is not None]
    mem = env.get("memory") or {}
    # NAPALM model: available_ram = total installed RAM, used_ram = in use
    used, total = mem.get("used_ram"), mem.get("available_ram")
    mem_pct = round(100.0 * used / total, 1) if used is not None and total else None
    return HealthFacts(
        device=device.name,
        platform=device.platform,
        hostname=facts.get("hostname", ""),
        vendor=facts.get("vendor", ""),
        model=facts.get("model", ""),
        serial=facts.get("serial_number", ""),
        os_version=facts.get("os_version", ""),
        uptime_s=facts.get("uptime"),
        cpu_pct=round(max(cpus), 1) if cpus else None,
        mem_used_pct=mem_pct,
        temperature_alerts=sorted(
            n
            for n, t in (env.get("temperature") or {}).items()
            if t.get("is_alert") or t.get("is_critical")
        ),
        psu_failed=sorted(
            n for n, p in (env.get("power") or {}).items() if not p.get("status", True)
        ),
        fans_failed=sorted(
            n for n, f in (env.get("fans") or {}).items() if not f.get("status", True)
        ),
        interfaces=[
            Interface(
                name,
                bool(i.get("is_enabled")),
                bool(i.get("is_up")),
                int(counters.get(name, {}).get("rx_errors", 0) or 0),
                int(counters.get(name, {}).get("tx_errors", 0) or 0),
                i.get("description", ""),
            )
            for name, i in sorted(intfs.items())
        ],
    )


def _default_driver(name: str) -> Any:
    from napalm import get_network_driver  # lazy: heavy optional dependency

    return get_network_driver(name)


class NapalmSource:
    def __init__(
        self, driver_factory: Callable[[str], Any] = _default_driver, timeout: int = 60
    ) -> None:
        self.driver_factory = driver_factory
        self.timeout = timeout

    def collect(self, device: Device) -> HealthFacts:
        if device.platform not in NAPALM_DRIVERS:
            raise ValueError(f"{device.name}: no NAPALM driver for {device.platform!r}")
        assert_lab_target(device.host)
        driver = self.driver_factory(NAPALM_DRIVERS[device.platform])
        optional = {"port": device.port} if device.port else {}
        with driver(
            device.host,
            get_secret(device.username_env).reveal(),
            get_secret(device.password_env).reveal(),
            timeout=self.timeout,
            optional_args=optional,
        ) as conn:
            return from_napalm(
                device,
                conn.get_facts(),
                conn.get_environment(),
                conn.get_interfaces(),
                conn.get_interfaces_counters(),
            )


# --------------------------------------------------------------------- PAN-OS
_UPTIME = re.compile(r"(?:(\d+) days?, )?(\d+):(\d+):(\d+)")
_CPU_NEW = re.compile(r"%Cpu\(s\):.*?([\d.]+)\s+id")
_CPU_OLD = re.compile(r"Cpu\(s\):.*?([\d.]+)%id")
_MEM_NEW = re.compile(r"MiB Mem\s*:\s*([\d.]+) total,\s*([\d.]+) free,\s*([\d.]+) used")
_MEM_OLD = re.compile(r"(?:KiB )?Mem:\s*(\d+)k total,\s*(\d+)k used")


def parse_uptime(text: str) -> float | None:
    """'12 days, 4:10:33' -> seconds."""
    m = _UPTIME.search(text or "")
    if not m:
        return None
    days, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return float(days * 86400 + h * 3600 + mi * 60 + s)


def parse_top(text: str) -> tuple[float | None, float | None]:
    """CPU% and memory-used% from `show system resources` (top output, old or new format).
    Memory is used/total. On PAN-OS, buff/cache isn't pressure, so it doesn't count."""
    cpu = mem = None
    if m := (_CPU_NEW.search(text) or _CPU_OLD.search(text)):
        cpu = round(100.0 - float(m.group(1)), 1)
    if m := _MEM_NEW.search(text):
        total, used = float(m.group(1)), float(m.group(3))
        mem = round(100.0 * used / total, 1) if total else None
    elif m := _MEM_OLD.search(text):
        total, used = float(m.group(1)), float(m.group(2))
        mem = round(100.0 * used / total, 1) if total else None
    return cpu, mem


class PanosSource:
    def __init__(
        self, client_factory: Callable[[str], httpx.Client] | None = None, verify: bool | str = True
    ) -> None:
        self.client_factory = client_factory or (
            lambda base: httpx.Client(base_url=base, verify=verify, timeout=30)
        )

    @retry(attempts=3, base=1.0, retry_on=(TransientError,))
    def _op(self, client: httpx.Client, key: str, cmd: str) -> Any:
        r = client.post("/api/", data={"type": "op", "cmd": cmd}, headers={"X-PAN-KEY": key})
        if r.status_code in (429, 502, 503, 504):
            raise TransientError(f"HTTP {r.status_code}")
        root = fromstring(r.text)
        if root.get("status") != "success":
            raise RuntimeError(f"PAN-OS error {root.get('code')} for {cmd}")
        return root

    def collect(self, device: Device) -> HealthFacts:
        assert_lab_target(device.host)
        scheme = device.data.get("scheme", "https")
        port = f":{device.port}" if device.port else ""
        key = get_secret(device.data.get("api_key_env", "PANOS_API_KEY")).reveal()
        with self.client_factory(f"{scheme}://{device.host}{port}") as c:
            info = self._op(c, key, "<show><system><info/></system></show>").find("result/system")
            try:
                top = (
                    self._op(c, key, "<show><system><resources/></system></show>").findtext(
                        "result"
                    )
                    or ""
                )
            except RuntimeError:
                top = ""  # older roles may lack this op permission → UNKNOWN, not failure
            try:
                ha = self._op(
                    c, key, "<show><high-availability><state/></high-availability></show>"
                )
                ha_state = ha.findtext("result/group/local-info/state") or (
                    "disabled" if ha.findtext("result/enabled") == "no" else None
                )
            except RuntimeError:
                ha_state = None
        cpu, mem = parse_top(top)
        g = info.findtext if info is not None else (lambda _k: None)
        return HealthFacts(
            device=device.name,
            platform=device.platform,
            hostname=g("hostname") or "",
            vendor="Palo Alto Networks",
            model=g("model") or "",
            serial=g("serial") or "",
            os_version=g("sw-version") or "",
            uptime_s=parse_uptime(g("uptime") or ""),
            cpu_pct=cpu,
            mem_used_pct=mem,
            ha_state=ha_state,
            extra={"app-version": g("app-version"), "threat-version": g("threat-version")},
        )
