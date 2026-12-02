from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from netauto_common.inventory import Device, Inventory
from p06_topology import cli
from p06_topology.crawl import crawl
from p06_topology.export import dot, mermaid, report, to_json
from p06_topology.graph import build, diff_expected, norm_intf
from p06_topology.neighbors import (
    CliSource,
    LldpctlSource,
    NapalmSource,
    Neighbor,
    from_lldpctl_json,
    from_napalm_lldp,
    from_ntc_rows,
    short_name,
)

HERE = Path(__file__).resolve().parent
FX = HERE / "fixtures"


@pytest.fixture(autouse=True)
def creds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAB_USER", "admin")
    monkeypatch.setenv("LAB_PASSWORD", "lab-only")


def dev(name: str, host: str, platform: str, **kw: Any) -> Device:
    return Device(name=name, host=host, platform=platform, site="lab", **kw)  # type: ignore[arg-type]


# ------------------------------------------------------------------ parsing
def test_interface_normalisation() -> None:
    assert norm_intf("Gi1/0/1") == norm_intf("GigabitEthernet1/0/1") == "GigabitEthernet1/0/1"
    assert norm_intf("Eth1") == norm_intf("Et1") == norm_intf("ethernet1") == "Ethernet1"
    assert norm_intf("Te1/1/1") == norm_intf("TenGigabitEthernet1/1/1") == "TenGigabitEthernet1/1/1"
    assert norm_intf("FastEthernet0/1") == norm_intf("Fa0/1") == "FastEthernet0/1"
    assert norm_intf("Po10") == "Port-channel10" and norm_intf("Ma1") == "Management1"
    assert norm_intf("eth1") == "Ethernet1" and norm_intf("ethernet-1/1") == "ethernet-1/1"
    assert short_name("dist1.lab.example") == "dist1" and short_name("SW1(FOC123ABC)") == "SW1"
    assert short_name("10.0.0.1") == "10.0.0.1"


def test_cdp_with_real_ntc_template() -> None:
    from ntc_templates.parse import parse_output

    rows = parse_output(
        platform="cisco_ios",
        command="show cdp neighbors detail",
        data=(FX / "ios_cdp_neighbors_detail.txt").read_text(encoding="utf-8"),
    )
    ns = from_ntc_rows("core1", "cdp", rows)
    assert [(n.remote_device, n.local_intf, n.remote_intf, n.remote_mgmt_ip) for n in ns] == [
        ("dist1", "GigabitEthernet1/0/1", "GigabitEthernet1/0/48", "172.20.20.52"),
        ("ap-floor3-07", "GigabitEthernet1/0/17", "GigabitEthernet0", "10.30.3.107"),
    ]
    assert from_ntc_rows("x", "lldp", [{"neighbor": "y"}]) == []  # incomplete rows dropped


def test_napalm_and_lldpctl_mapping() -> None:
    napalm = {
        "Ethernet1": [
            {
                "remote_system_name": "spine1.lab",
                "remote_port": "ethernet-1/1",
                "remote_system_description": "SRLinux",
            }
        ],
        "Ethernet9": [{"remote_chassis_id": "", "remote_port": "x"}],
    }
    assert from_napalm_lldp("leaf1", napalm) == [
        Neighbor("leaf1", "Ethernet1", "spine1", "ethernet-1/1", "", "SRLinux", "lldp")
    ]
    one = json.loads((FX / "lldpctl_one.json").read_text(encoding="utf-8"))
    assert from_lldpctl_json("sw-a", one) == [
        Neighbor(
            "sw-a", "eth1", "sw-b", "eth1", "10.99.1.3", "Alpine Linux v3.20 Linux 6.6", "lldp"
        )
    ]
    many = {
        "lldp": {
            "interface": [
                {"eth1": one["lldp"]["interface"]["eth1"]},
                {
                    "eth2": {
                        "chassis": {"sw-c": {"mgmt-ip": "10.99.3.4"}},
                        "port": {"id": {"value": "aa:bb"}},
                    }
                },
            ]
        }
    }
    got = from_lldpctl_json("sw-a", many)
    assert [(n.remote_device, n.remote_intf, n.remote_mgmt_ip) for n in got] == [
        ("sw-b", "eth1", "10.99.1.3"),
        ("sw-c", "aa:bb", "10.99.3.4"),
    ]
    assert from_lldpctl_json("x", {}) == []


# ------------------------------------------------------------------ graph
N = Neighbor
SCENARIO = [
    N("core1", "Gi1/0/1", "dist1", "Gi1/0/48"),
    N("dist1", "GigabitEthernet1/0/48", "core1", "GigabitEthernet1/0/1"),  # same link, other side
    N("core1", "Gi1/0/2", "dist2", "Gi1/0/48"),  # dist2 says something else: mismatch
    N("dist2", "Gi1/0/48", "core1", "Gi1/0/3"),
    N("dist1", "Gi1/0/10", "dist2", "Gi1/0/10"),  # dist2 doesn't report it: one-sided
    N("core1", "Gi1/0/17", "rogue-ap", "Gi0", "10.30.3.200"),  # not in inventory
]
KNOWN = {"core1", "dist1", "dist2"}


def test_build_confirms_dedupes_and_flags() -> None:
    topo = build(SCENARIO, KNOWN)
    confirmed = [lk for lk in topo.links if lk.status == "confirmed"]
    assert len(confirmed) == 1
    assert (confirmed[0].a, confirmed[0].a_intf, confirmed[0].b, confirmed[0].b_intf) == (
        "core1",
        "GigabitEthernet1/0/1",
        "dist1",
        "GigabitEthernet1/0/48",
    )
    issues = "\n".join(topo.issues)
    assert "MISMATCH core1:GigabitEthernet1/0/2 sees dist2:GigabitEthernet1/0/48" in issues
    assert "but dist2:GigabitEthernet1/0/48 sees core1:GigabitEthernet1/0/3" in issues
    assert "ONE-SIDED dist1:GigabitEthernet1/0/10 -> dist2:GigabitEthernet1/0/10" in issues
    assert "UNKNOWN neighbour rogue-ap (10.30.3.200)" in issues
    assert "rogue-ap" in topo.nodes


def test_self_neighbour_is_an_issue_not_a_link() -> None:
    """Found in the live Docker LLDP lab: hairpin bridges reflect a node's own frames."""
    topo = build(
        [
            N("sw-b", "eth0", "sw-b", "eth0"),
            N("sw-b", "eth0", "sw-a", "eth0"),
            N("sw-a", "eth0", "sw-b", "eth0"),
        ],
        {"sw-a", "sw-b"},
    )
    assert [(lk.a, lk.b, lk.status) for lk in topo.links] == [("sw-a", "sw-b", "confirmed")]
    assert topo.issues == [
        "SELF-NEIGHBOUR sw-b:Ethernet0 hears sw-b:Ethernet0 (loop, or a reflecting segment)"
    ]


def test_diff_against_intended_links() -> None:
    topo = build(SCENARIO, KNOWN)
    d = diff_expected(
        topo, [("core1", "Gi1/0/1", "dist1", "Gi1/0/48"), ("core1", "Gi1/0/2", "dist2", "Gi1/0/48")]
    )
    assert d.missing == ["core1:GigabitEthernet1/0/2 <-> dist2:GigabitEthernet1/0/48"]
    assert d.unexpected == []
    d2 = diff_expected(topo, [])
    assert d2.unexpected == ["core1:GigabitEthernet1/0/1 <-> dist1:GigabitEthernet1/0/48"]


def test_exports_are_valid() -> None:
    from tools.check_mermaid import structural_errors

    topo = build(SCENARIO, KNOWN)
    mm = mermaid(topo)
    assert structural_errors(mm) == []
    assert 'n_rogue_ap["rogue-ap"]:::unknown' in mm and "-.-" in mm and "---" in mm
    g = dot(topo)
    assert g.startswith("graph topology {") and "style=dashed" in g and '"rogue-ap"' in g
    data = json.loads(to_json(topo))
    assert (
        len(data["links"]) == len(topo.links)
        and data["unknown_neighbors"][0]["remote_device"] == "rogue-ap"
    )
    md = report(topo, diff_expected(topo, []))
    assert "```mermaid" in md and "UNEXPECTED" in md


# ------------------------------------------------------------------ crawl
class StaticSource:
    def __init__(self, table: dict[str, list[Neighbor]], fail: set[str] | None = None) -> None:
        self.table, self.fail, self.calls = table, fail or set(), []  # type: ignore[var-annotated]

    def neighbors(self, device: Device) -> list[Neighbor]:
        self.calls.append(device.name)
        if device.name in self.fail:
            raise TimeoutError("ssh timeout\nmore")
        return self.table.get(device.name, [])


def chain_inventory() -> Inventory:
    return Inventory(devices=[dev(f"s{i}", f"10.0.0.{i}", "ios") for i in range(1, 6)])


def chain_table() -> dict[str, list[Neighbor]]:
    t: dict[str, list[Neighbor]] = {f"s{i}": [] for i in range(1, 6)}
    for i in range(1, 5):
        t[f"s{i}"].append(N(f"s{i}", "Gi1", f"s{i + 1}", "Gi2", f"10.0.0.{i + 1}"))
        t[f"s{i + 1}"].append(N(f"s{i + 1}", "Gi2", f"s{i}", "Gi1"))
    t["s1"].append(N("s1", "Gi9", "outsider", "Gi1", "8.8.8.8"))  # never crawled
    return t


def test_crawl_bounds_and_scope() -> None:
    src = StaticSource(chain_table())
    res = crawl(chain_inventory(), {"ios": src}, ["s1"], max_depth=2)
    assert res.visited == ["s1", "s2", "s3"]  # depth 2 from s1
    assert "outsider" not in src.calls
    res = crawl(chain_inventory(), {"ios": StaticSource(chain_table())}, ["s1"], max_devices=2)
    assert res.visited == ["s1", "s2"] and "max_devices" in res.stopped_reason
    res = crawl(chain_inventory(), {"ios": StaticSource(chain_table(), fail={"s2"})}, ["s1"])
    assert res.failed == {"s2": "TimeoutError: ssh timeout"}
    res = crawl(Inventory(devices=[dev("x", "10.0.0.9", "junos")]), {}, ["x"])
    assert "no neighbour source" in res.failed["x"]


# ------------------------------------------------------------------ sources with fakes
def test_cli_napalm_lldpctl_sources() -> None:
    class Conn:
        def __init__(self, **p: Any) -> None:
            self.p = p

        def __enter__(self) -> Conn:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def send_command(self, cmd: str, use_textfsm: bool = False) -> Any:
            if "cdp" in cmd:
                return [
                    {
                        "neighbor_name": "dist1",
                        "local_interface": "Gi1/0/1",
                        "neighbor_interface": "Gi1/0/48",
                        "mgmt_address": "172.20.20.52",
                        "platform": "C9300",
                    }
                ]
            return "% LLDP is not enabled"  # no template match → raw string → ignored

    ns = CliSource(connect=lambda **p: Conn(**p)).neighbors(dev("core1", "172.20.20.51", "ios"))
    assert [n.protocol for n in ns] == ["cdp"]
    with pytest.raises(ValueError, match="no CLI neighbour"):
        CliSource(connect=lambda **p: Conn(**p)).neighbors(dev("j", "10.0.0.1", "junos"))

    class Drv:
        def __init__(self, *a: Any, **k: Any) -> None: ...
        def __enter__(self) -> Drv:
            return self

        def __exit__(self, *a: object) -> None: ...
        def get_lldp_neighbors_detail(self) -> dict[str, Any]:
            return {"Ethernet1": [{"remote_system_name": "spine1", "remote_port": "ethernet-1/1"}]}

    assert (
        NapalmSource(lambda n: Drv).neighbors(dev("leaf1", "172.20.20.11", "eos"))[0].remote_device
        == "spine1"
    )
    one = (FX / "lldpctl_one.json").read_text(encoding="utf-8")
    lsrc = LldpctlSource(run=lambda c, argv: one)
    assert (
        lsrc.neighbors(dev("sw-a", "10.99.1.2", "linux", data={"container": "lldp-sw-a"}))[
            0
        ].remote_device
        == "sw-b"
    )
    with pytest.raises(ValueError, match="container"):
        lsrc.neighbors(dev("sw-a", "10.99.1.2", "linux", data={"container": "a b"}))


def test_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    inv = tmp_path / "inv.yml"
    inv.write_text(
        "devices:\n"
        + "".join(
            f"  - {{name: s{i}, host: 10.0.0.{i}, platform: ios, site: lab}}\n" for i in range(1, 6)
        ),
        encoding="utf-8",
    )
    exp = tmp_path / "exp.yml"
    exp.write_text(
        "links:\n" + "".join(f"  - {{a: 's{i}:Gi1', b: 's{i + 1}:Gi2'}}\n" for i in range(1, 5)),
        encoding="utf-8",
    )
    table = chain_table()
    table["s1"] = table["s1"][:1]  # drop the outsider → clean run
    out = tmp_path / "o"
    code = cli.main(
        [
            "discover",
            "-i",
            str(inv),
            "--seed",
            "s1",
            "--max-depth",
            "5",
            "--expected",
            str(exp),
            "--out",
            str(out),
        ],
        sources={"ios": StaticSource(table)},
    )
    assert code == 0, capsys.readouterr().out
    assert (out / "topology.mmd").read_text().startswith("flowchart LR")
    code = cli.main(
        ["discover", "-i", str(inv), "--out", str(out)],
        sources={"ios": StaticSource(chain_table())},
    )
    assert code == 2 and "UNKNOWN neighbour outsider" in capsys.readouterr().out
    code = cli.main(
        ["discover", "-i", str(inv), "--out", str(out)],
        sources={"ios": StaticSource(table, fail={"s3"})},
    )
    assert code == 1
    assert cli.main(["discover", "-i", str(tmp_path / "missing.yml")]) == 50
    assert set(cli.default_sources()) >= {"ios", "linux"}
