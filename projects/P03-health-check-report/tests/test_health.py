from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from netauto_common.inventory import Device
from netauto_mocks.panos import create_app
from p03_health_report import cli
from p03_health_report.evaluate import Status, Thresholds, evaluate, load_thresholds
from p03_health_report.facts import (
    HealthFacts,
    Interface,
    NapalmSource,
    PanosSource,
    parse_top,
    parse_uptime,
)
from p03_health_report.report import write_all

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FIX = json.loads((HERE / "fixtures" / "napalm_eos_leaf1.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def creds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAB_USER", "admin")
    monkeypatch.setenv("LAB_PASSWORD", "lab-only")


class FakeNapalm:
    """Context-manager driver returning recorded getter output."""

    seen: list[tuple[Any, ...]] = []

    def __init__(
        self, host: str, user: str, pw: str, timeout: int = 60, optional_args: Any = None
    ) -> None:
        FakeNapalm.seen.append((host, user, optional_args))

    def __enter__(self) -> FakeNapalm:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def get_facts(self) -> dict[str, Any]:
        return FIX["get_facts"]

    def get_environment(self) -> dict[str, Any]:
        return FIX["get_environment"]

    def get_interfaces(self) -> dict[str, Any]:
        return FIX["get_interfaces"]

    def get_interfaces_counters(self) -> dict[str, Any]:
        return FIX["get_interfaces_counters"]


@pytest.fixture
def panos_source(monkeypatch: pytest.MonkeyPatch) -> PanosSource:
    app = create_app("firewall")
    tc = TestClient(app)
    key = tc.post("/api/", data={"type": "keygen", "user": "admin", "password": "admin"}).text
    monkeypatch.setenv("PANOS_API_KEY", key.split("<key>")[1].split("</key>")[0])
    return PanosSource(client_factory=lambda base: TestClient(app, base_url=base))


def dev(name: str, host: str, platform: str, **kw: Any) -> Device:
    return Device(name=name, host=host, platform=platform, site="lab-dc1", **kw)  # type: ignore[arg-type]


def thresholds() -> Thresholds:
    return load_thresholds(PROJECT / "data" / "thresholds.yml")


# ------------------------------------------------------------------ parsing
def test_parse_uptime_and_top() -> None:
    assert parse_uptime("12 days, 4:10:33") == 12 * 86400 + 4 * 3600 + 10 * 60 + 33
    assert parse_uptime("0:05:00") == 300
    assert parse_uptime("garbage") is None
    new = "%Cpu(s):  6.3 us,  2.1 sy,  0.0 ni, 91.2 id\nMiB Mem :   6964.3 total,    512.4 free,   4890.1 used"
    assert parse_top(new) == (8.8, 70.2)
    old = "Cpu(s):  5.0%us,  1.0%sy,  0.0%ni, 94.0%id\nMem:   4000000k total,  3000000k used"
    assert parse_top(old) == (6.0, 75.0)
    assert parse_top("") == (None, None)


# ------------------------------------------------------------------ sources
def test_napalm_source_maps_getters() -> None:
    src = NapalmSource(driver_factory=lambda name: FakeNapalm)
    f = src.collect(dev("leaf1", "172.20.20.11", "eos", port=830))
    assert (f.hostname, f.model, f.cpu_pct, f.mem_used_pct) == ("leaf1", "cEOSLab", 12.4, 41.0)
    assert f.uptime_s == 1123200.0 and len(f.interfaces) == 4
    assert FakeNapalm.seen[-1] == ("172.20.20.11", "admin", {"port": 830})
    with pytest.raises(ValueError, match="no NAPALM driver"):
        src.collect(dev("x", "10.0.0.1", "frr"))


def test_panos_source_against_mock(panos_source: PanosSource) -> None:
    f = panos_source.collect(
        dev("pa-lab-01", "127.0.0.1", "panos", port=8443, data={"scheme": "http"})
    )
    assert f.model == "PA-VM" and f.os_version == "11.1.4" and f.ha_state == "active"
    assert f.cpu_pct == 8.8 and f.mem_used_pct == 70.2
    assert f.uptime_s == 12 * 86400 + 4 * 3600 + 10 * 60 + 33


# ------------------------------------------------------------------ evaluation
def test_evaluate_eos_fixture() -> None:
    f = NapalmSource(driver_factory=lambda n: FakeNapalm).collect(
        dev("leaf1", "172.20.20.11", "eos")
    )
    h = evaluate(f, thresholds())
    by = {c.name: c for c in h.checks}
    assert by["cpu"].status == Status.OK
    assert by["os_version"].status == Status.WARN  # full build string isn't in the approved list
    assert (
        by["interfaces_down"].status == Status.WARN and "Ethernet3" in by["interfaces_down"].detail
    )
    assert (
        by["interface_errors"].status == Status.WARN
        and "Ethernet2: 37" in by["interface_errors"].detail
    )
    assert h.status == Status.WARN


@pytest.mark.parametrize(
    ("change", "check", "status"),
    [
        ({"cpu_pct": 95.0}, "cpu", Status.CRIT),
        ({"cpu_pct": 75.0}, "cpu", Status.WARN),
        ({"mem_used_pct": None}, "memory", Status.UNKNOWN),
        ({"uptime_s": 3600.0}, "uptime", Status.WARN),
        ({"uptime_s": None}, "uptime", Status.UNKNOWN),
        ({"temperature_alerts": ["Inlet"]}, "hardware", Status.CRIT),
        ({"psu_failed": ["PSU2"]}, "hardware", Status.CRIT),
        ({"ha_state": "suspended"}, "ha_state", Status.CRIT),
        ({"ha_state": "passive"}, "ha_state", Status.OK),
        ({"os_version": "11.0.0"}, "os_version", Status.WARN),
        ({"interfaces": [Interface("e1", True, True, 5000, 1)]}, "interface_errors", Status.CRIT),
    ],
)
def test_threshold_matrix(change: dict[str, Any], check: str, status: Status) -> None:
    base = HealthFacts(
        device="fw",
        platform="panos",
        os_version="11.1.4",
        uptime_s=999999.0,
        cpu_pct=10.0,
        mem_used_pct=10.0,
    )
    for k, v in change.items():
        setattr(base, k, v)
    by = {c.name: c for c in evaluate(base, thresholds()).checks}
    assert by[check].status == status, by[check]


def test_ignored_down_interfaces_and_defaults() -> None:
    f = HealthFacts(device="x", platform="eos", interfaces=[Interface("Management1", True, False)])
    by = {c.name: c for c in evaluate(f, thresholds()).checks}
    assert by["interfaces_down"].status == Status.OK
    assert Thresholds().cpu_pct.crit == 90 and load_thresholds(None).min_uptime_hours == 24


# ------------------------------------------------------------------ reports + CLI
def test_reports_html_xlsx_json(tmp_path: Path, panos_source: PanosSource) -> None:
    from openpyxl import load_workbook
    from p03_health_report.cli import check_device

    srcs = {"panos": panos_source, "eos": NapalmSource(driver_factory=lambda n: FakeNapalm)}
    t = thresholds()
    results = [
        check_device(
            dev("pa-lab-01", "127.0.0.1", "panos", port=8443, data={"scheme": "http"}), srcs, t
        ),
        check_device(dev("leaf1", "172.20.20.11", "eos"), srcs, t),
        check_device(dev("r1", "172.20.20.21", "frr"), srcs, t),  # no source -> CRIT
    ]
    files = write_all(results, tmp_path, {"html", "xlsx", "json"})
    html = files["html"].read_text(encoding="utf-8")
    assert "pa-lab-01" in html and 'class="CRIT"' in html and "no facts source" in html
    ws = load_workbook(files["xlsx"])["Health"]
    status_col = [c.value for c in ws["B"]][2:]
    assert status_col[0] == "CRIT"  # worst first
    assert ws["B3"].fill.start_color.rgb.endswith("FFC7CE")
    data = json.loads(files["json"].read_text(encoding="utf-8"))
    assert {d["device"] for d in data} == {"pa-lab-01", "leaf1", "r1"}


def test_cli_exit_codes(
    tmp_path: Path, panos_source: PanosSource, capsys: pytest.CaptureFixture[str]
) -> None:
    inv = PROJECT / "inventory" / "lab.yml"
    th = PROJECT / "data" / "thresholds.yml"

    class Down:
        def collect(self, device: Device) -> HealthFacts:
            raise ConnectionError("Connection refused\nmore detail")

    srcs = {"panos": panos_source, "eos": Down()}
    out = str(tmp_path / "o")
    code = cli.main(
        ["run", "-i", str(inv), "--thresholds", str(th), "--out", out, "--limit", "pa-lab-01"],
        sources=srcs,
    )
    assert code == 0 and "all checks OK" in capsys.readouterr().out
    code = cli.main(
        ["run", "-i", str(inv), "--thresholds", str(th), "--out", out, "--format", "json"],
        sources=srcs,
    )
    text = capsys.readouterr().out
    assert (
        code == 2
        and "unreachable: ConnectionError: Connection refused" in text
        and "more detail" not in text
    )
    assert cli.main(["run", "-i", str(tmp_path / "nope.yml")]) == 50
    assert set(cli.default_sources()) >= {"eos", "panos"}
