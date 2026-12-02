from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest
from netauto_common.inventory import Device, Inventory
from p04_bulk_runner import cli
from p04_bulk_runner.guard import CommandRefusedError
from p04_bulk_runner.parsers import ParseError, ParserUnavailableError, parse
from p04_bulk_runner.runner import load_commands, run, slug, write
from p04_bulk_runner.transport import NetmikoTransport, VtyshTransport

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FX = HERE / "fixtures"


def fx(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def creds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAB_USER", "admin")
    monkeypatch.setenv("LAB_PASSWORD", "lab-only")


OUTPUTS = {
    "show version": fx("eos_show_version.txt"),
    "show interfaces status": "garbage that no template matches\n",
    "show ip bgp summary | json": '{"vrfs": {"default": {"peers": {}}}}',
    "show ip interface brief": fx("ios_show_ip_interface_brief.txt"),
    "show running-config | section ^interface": fx("ios_run_interfaces.txt"),
}


class FakeConn:
    sent: list[str] = []

    def __init__(self, **params: Any) -> None:
        self.params = params

    def __enter__(self) -> FakeConn:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def send_command(self, cmd: str, read_timeout: int = 0) -> str:
        FakeConn.sent.append(cmd)
        if self.params["host"] == "10.9.9.9":
            raise ConnectionError("Authentication failed.\nsecond line")
        return OUTPUTS.get(cmd, "")


def dev(name: str, host: str, platform: str, **kw: Any) -> Device:
    return Device(name=name, host=host, platform=platform, site="lab-dc1", **kw)  # type: ignore[arg-type]


# ------------------------------------------------------------------ parsers
def test_textfsm_with_real_ntc_templates() -> None:
    rows = parse(
        "textfsm",
        fx("ios_show_ip_interface_brief.txt"),
        netmiko_platform="cisco_ios",
        command="show ip interface brief",
    )
    assert isinstance(rows, list) and len(rows) == 4
    assert {r["interface"]: r["proto"] for r in rows}["GigabitEthernet3"] == "down"
    ver = parse(
        "textfsm", fx("eos_show_version.txt"), netmiko_platform="arista_eos", command="show version"
    )
    assert isinstance(ver, list) and ver[0]["serial_number"] == "FAKESN0001"
    with pytest.raises(ParseError, match="textfsm"):
        parse(
            "textfsm",
            "nothing here",
            netmiko_platform="arista_eos",
            command="show interfaces status",
        )


def test_ttp_json_raw_and_errors() -> None:
    tpl = (PROJECT / "data" / "templates" / "ios_interfaces.ttp").read_text(encoding="utf-8")
    rows = parse(
        "ttp", fx("ios_run_interfaces.txt"), netmiko_platform="cisco_ios", command="x", template=tpl
    )
    by = {r["name"]: r for r in rows}  # type: ignore[union-attr]
    assert by["GigabitEthernet1"]["ip"] == "10.0.0.1" and by["GigabitEthernet2"]["shutdown"] is True
    assert by["GigabitEthernet1"]["description"] == "uplink to core1"
    data = parse("json", fx("frr_bgp_summary.json"), netmiko_platform="linux", command="x")
    assert data["ipv4Unicast"]["peers"]["10.0.12.2"]["state"] == "Established"  # type: ignore[index]
    assert parse("raw", "abc", netmiko_platform="x", command="x") == "abc"
    for bad, msg in [("not json", "not JSON"), ("42", "not an object")]:
        with pytest.raises(ParseError, match=msg):
            parse("json", bad, netmiko_platform="x", command="x")
    with pytest.raises(ParseError, match="needs a template"):
        parse("ttp", "x", netmiko_platform="x", command="x")
    with pytest.raises(ParseError, match="matched nothing"):
        parse("ttp", "nothing", netmiko_platform="x", command="x", template="interface {{ name }}")
    with pytest.raises(ParseError, match="unknown parser"):
        parse("magic", "x", netmiko_platform="x", command="x")


def test_genie_reports_unavailable_on_windows() -> None:
    try:
        import genie  # noqa: F401
    except ImportError:
        with pytest.raises(ParserUnavailableError, match="Linux/macOS"):
            parse("genie", "x", netmiko_platform="cisco_ios", command="show version")
    else:  # pragma: no cover - only where pyATS is installed
        pytest.skip("genie installed; covered by its own tests")


# ------------------------------------------------------------------ commands + transports
def test_command_file_loads_and_unsafe_file_is_refused(tmp_path: Path) -> None:
    cs = load_commands(PROJECT / "data" / "commands.yml")
    ios = {s.command: s for s in cs.platforms["ios"]}
    assert "<group" in (ios["show running-config | section ^interface"].template or "")
    bad = tmp_path / "bad.yml"
    bad.write_text(
        "platforms:\n  eos:\n    - {command: show version}\n    - {command: reload}\n",
        encoding="utf-8",
    )
    with pytest.raises(CommandRefusedError, match="reload"):
        load_commands(bad)


def test_transports_enforce_guard_themselves() -> None:
    t = NetmikoTransport(connect=lambda **p: FakeConn(**p))
    with pytest.raises(CommandRefusedError):
        t.run(dev("leaf1", "172.20.20.11", "eos"), ["show version", "configure terminal"])
    calls: list[list[str]] = []
    v = VtyshTransport(run=lambda c, argv: calls.append(argv) or "ok")
    assert v.run(
        dev("r1", "172.20.20.21", "frr", data={"container": "clab-core-r1"}), ["show ip route"]
    ) == {"show ip route": "ok"}
    assert calls == [["vtysh", "-c", "show ip route"]]
    with pytest.raises(CommandRefusedError):
        v.run(
            dev("r1", "172.20.20.21", "frr", data={"container": "clab-core-r1"}), ["write memory"]
        )
    with pytest.raises(ValueError, match="container"):
        v.run(dev("r1", "172.20.20.21", "frr", data={"container": "x;y"}), ["show ip route"])


# ------------------------------------------------------------------ end to end
def test_run_and_write_outputs(tmp_path: Path) -> None:
    ssh = NetmikoTransport(connect=lambda **p: FakeConn(**p))
    frr = VtyshTransport(
        run=lambda c, argv: fx("frr_bgp_summary.json") if "json" in argv[-1] else "raw text"
    )
    inv = Inventory(
        devices=[
            dev("leaf1", "172.20.20.11", "eos"),
            dev("rtr1", "172.20.20.31", "ios"),
            dev("dead", "10.9.9.9", "ios"),
            dev("r1", "172.20.20.21", "frr", data={"container": "clab-core-r1"}),
            dev("fw", "127.0.0.1", "panos"),  # no commands for panos -> skipped
            dev("jx", "10.0.0.5", "junos"),
        ]
    )
    cs = load_commands(PROJECT / "data" / "commands.yml")
    cs.platforms["junos"] = cs.platforms["frr"][:1]
    r = run(inv, cs, {"eos": ssh, "ios": ssh, "frr": frr}, workers=4, run_id="T1")
    by = {(x.device, x.command): x for x in r.results}
    assert by[("leaf1", "show version")].ok
    assert not by[("leaf1", "show interfaces status")].ok  # template didn't match → reported
    assert by[("rtr1", "show ip interface brief")].ok
    assert by[("dead", "show version")].error == "ConnectionError: Authentication failed."
    assert by[("r1", "show ip bgp summary json")].ok
    assert by[("jx", "show ip bgp summary json")].error == "no transport for platform"
    assert not any(d == "fw" for d, _ in by)

    base = write(r, tmp_path)
    rows = list(
        csv.DictReader((base / f"{slug('show ip interface brief')}.csv").open(encoding="utf-8"))
    )
    assert {row["device"] for row in rows} == {"rtr1"} and len(rows) == 4
    assert (base / "r1" / "show-ip-bgp-summary-json.json").exists()
    assert json.loads((base / "summary.json").read_text())[0].keys() >= {"device", "command", "ok"}


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", "show run | redirect flash:x"]) == 40
    assert "REFUSED" in capsys.readouterr().out
    assert cli.main(["check", "show version"]) == 0

    inv = tmp_path / "inv.yml"
    inv.write_text(
        "devices:\n  - {name: rtr1, host: 172.20.20.31, platform: ios, site: s}\n", encoding="utf-8"
    )
    ssh = NetmikoTransport(connect=lambda **p: FakeConn(**p))
    code = cli.main(
        [
            "run",
            "-i",
            str(inv),
            "--command",
            "show ip interface brief",
            "--parser",
            "textfsm",
            "--out",
            str(tmp_path / "o"),
        ],
        transports={"ios": ssh},
    )
    assert code == 0 and "4" in capsys.readouterr().out
    assert cli.main(["run", "-i", str(inv), "--command", "reload"]) == 40
    assert cli.main(["run", "-i", str(tmp_path / "nope.yml"), "--command", "show version"]) == 50
    code = cli.main(
        [
            "run",
            "-i",
            str(inv),
            "--commands",
            str(PROJECT / "data" / "commands.yml"),
            "--out",
            str(tmp_path / "o"),
        ],
        transports={"ios": ssh},
    )
    assert code == 1  # 'show version' (IOS textfsm on EOS-shaped fixture) fails to parse → reported
    assert set(cli.default_transports()) >= {"eos", "frr"}
