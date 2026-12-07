"""Offline tests for netlab: catalog, lab validation, budget, topology and inventory."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml
from netlab import cli, host, images, kvmcheck
from netlab.models import Endpoint, Lab, builtin_labs_dir, load_catalog, load_lab, resolve_lab
from netlab.plan import (
    PlanError,
    assign_mgmt_ips,
    make_plan,
    render_ansible_inventory,
    render_nornir_hosts,
    render_topology,
)

CAT = load_catalog()


def lab(**kw: object) -> Lab:
    base: dict[str, object] = {"name": "t", "nodes": {"r1": {"device": "frr"}}}
    base.update(kw)
    return Lab.model_validate(base)


# ------------------------------------------------------------------ catalog + profiles


def test_catalog_loads_and_has_core_vendors() -> None:
    for dev in ("paloalto-pavm", "cisco-n9kv", "cisco-iol-l2", "cisco-iol-router", "cisco-c8000v"):
        assert dev in CAT.devices
    assert CAT.devices["cisco-n9kv"].uses_kvm
    assert not CAT.devices["cisco-iol-l2"].uses_kvm


def test_planned_device_gives_reason() -> None:
    with pytest.raises(KeyError, match="planned"):
        CAT.get("paloalto-panorama")


@pytest.mark.parametrize("path", sorted(builtin_labs_dir().glob("*.yml")), ids=lambda p: p.stem)
def test_builtin_profiles_plan_within_11gb_wsl(path: Path) -> None:
    plan = make_plan(load_lab(path), CAT, available_mb=11 * 1024)
    assert plan.budget.fits, plan.budget.warnings
    topo = render_topology(plan, Path("."))
    assert set(topo["topology"]["nodes"]) == set(plan.lab.nodes)


def test_builtin_profiles_use_distinct_mgmt_subnets() -> None:
    subnets = [load_lab(p).mgmt_subnet for p in builtin_labs_dir().glob("*.yml")]
    assert len(subnets) == len(set(subnets))


def test_resolve_lab_by_name_and_unknown() -> None:
    assert resolve_lab("campus").name == "campus"
    with pytest.raises(FileNotFoundError, match="Built-in labs"):
        resolve_lab("nope")


# ------------------------------------------------------------------ lab validation


def test_endpoint_parse() -> None:
    assert str(Endpoint.parse("core1:eth12")) == "core1:eth12"
    with pytest.raises(ValueError, match="bad endpoint"):
        Endpoint.parse("core1:Ethernet0/1")


@pytest.mark.parametrize(
    ("links", "msg"),
    [
        ([("r1:eth1", "zz:eth1")], "unknown node"),
        ([("r1:eth0", "r2:eth1")], "eth1"),
        ([("r1:eth1", "r2:eth1"), ("r1:eth1", "r2:eth2")], "more than one link"),
        ([("r1:eth1", "r1:eth2")], "same node"),
    ],
)
def test_bad_links(links: list[tuple[str, str]], msg: str) -> None:
    with pytest.raises(ValueError, match=msg):
        lab(nodes={"r1": {"device": "frr"}, "r2": {"device": "frr"}}, links=links)


def test_bad_names_and_subnet() -> None:
    with pytest.raises(ValueError):
        lab(name="Bad_Name")
    with pytest.raises(ValueError, match="private"):
        lab(mgmt_subnet="8.8.8.0/24")
    with pytest.raises(ValueError):
        lab(nodes={})


def test_port_limit_and_unknown_device() -> None:
    lb = lab(
        nodes={"h1": {"device": "linux-host"}, "r1": {"device": "frr"}},
        links=[("h1:eth9", "r1:eth1")],
    )
    with pytest.raises(PlanError, match="4 data ports"):
        make_plan(lb, CAT)
    with pytest.raises(PlanError, match="unknown device"):
        make_plan(lab(nodes={"x": {"device": "juniper-mx"}}), CAT)


def test_ip_only_on_hosts() -> None:
    with pytest.raises(PlanError, match="only for linux-host"):
        make_plan(lab(nodes={"r1": {"device": "frr", "ip": "10.0.0.1/24"}}), CAT)


# ------------------------------------------------------------------ budget + ips


def test_budget_refuses_two_heavy_vms_on_16gb_host() -> None:
    lb = lab(nodes={"fw1": {"device": "paloalto-pavm"}, "n1": {"device": "cisco-n9kv"}})
    plan = make_plan(lb, CAT, available_mb=11 * 1024)
    assert not plan.budget.fits
    assert plan.budget.kvm_nodes == 2
    text = " ".join(plan.budget.warnings)
    assert "n1 (8192 MB)" in text
    assert "boots for 5-15 min" in text


def test_budget_unknown_memory_does_not_block() -> None:
    lb = lab(nodes={"n1": {"device": "cisco-n9kv"}})
    assert make_plan(lb, CAT, available_mb=None).budget.fits


def test_mgmt_ips_start_at_11_and_respect_overrides() -> None:
    lb = lab(
        mgmt_subnet="172.30.9.0/24",
        nodes={"a": {"device": "frr", "mgmt_ip": "172.30.9.11"}, "b": {"device": "frr"}},
    )
    assert assign_mgmt_ips(lb) == {"a": "172.30.9.11", "b": "172.30.9.12"}
    bad = lab(nodes={"a": {"device": "frr", "mgmt_ip": "10.9.9.9"}})
    with pytest.raises(PlanError, match="outside"):
        assign_mgmt_ips(bad)


# ------------------------------------------------------------------ rendering


def test_topology_maps_ports_types_and_hosts() -> None:
    plan = make_plan(resolve_lab("starter"), CAT)
    topo = render_topology(plan, Path("."))
    nodes = topo["topology"]["nodes"]
    assert topo["mgmt"] == {"network": "netlab-starter", "ipv4-subnet": "172.30.0.0/24"}
    assert nodes["r1"]["binds"] == ["frr-daemons:/etc/frr/daemons"]
    assert nodes["h1"]["exec"][0] == "ip addr add 10.0.1.10/24 dev eth1"
    eps = [link["endpoints"] for link in topo["topology"]["links"]]
    assert ["r1:eth2", "sw1:e1-1"] in eps  # SR Linux native naming

    campus = render_topology(make_plan(resolve_lab("campus"), CAT), Path("."))
    assert campus["topology"]["nodes"]["core1"]["type"] == "L2"
    assert campus["topology"]["nodes"]["core1"]["kind"] == "cisco_iol"


def test_panorama_mock_node_runs_mock_command() -> None:
    plan = make_plan(resolve_lab("security-edge"), CAT)
    pano = render_topology(plan, Path("."))["topology"]["nodes"]["pano"]
    assert pano["cmd"].startswith("panorama")
    assert "--port 443 --tls-cert /tls/cert.pem" in pano["cmd"]
    assert pano["binds"] == ["tls:/tls:ro"]
    assert pano["image"] == "netauto-mocks:0.1.0"
    inv = render_ansible_inventory(plan)["all"]["children"]["paloalto_panorama_mock"]["vars"]
    assert inv["ansible_connection"] == "local"  # PAN-OS API from the controller, like PA-VM
    assert "MOCK_PASSWORD" in inv["ansible_password"]


def test_lab_cert_made_once_for_mock_labs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from netlab import lifecycle

    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_: object) -> host.Result:
        calls.append(list(cmd))
        if cmd[0] == "openssl":
            Path(cmd[cmd.index("-out") + 1]).write_text("cert")
            Path(cmd[cmd.index("-keyout") + 1]).write_text("key")
        return host.Result(0, "", "")

    monkeypatch.setattr(host, "run", fake_run)
    monkeypatch.setattr(host, "to_linux_path", lambda p: str(p))
    plan = make_plan(resolve_lab("security-edge"), CAT)
    lifecycle.ensure_lab_cert(plan, tmp_path)
    ossl = next(c for c in calls if c[0] == "openssl")
    assert "subjectAltName=DNS:pano,IP:172.30.2.12" in ossl
    calls.clear()
    lifecycle.ensure_lab_cert(plan, tmp_path)  # reused, not regenerated
    assert calls == []
    lifecycle.ensure_lab_cert(make_plan(resolve_lab("starter"), CAT), tmp_path / "x")
    assert calls == []  # no mock nodes, no certificate


def test_ansible_inventory_groups_and_no_plain_passwords() -> None:
    inv = render_ansible_inventory(make_plan(resolve_lab("security-edge"), CAT))
    ch = inv["all"]["children"]
    assert ch["paloalto_pavm"]["hosts"]["fw1"]["ansible_host"] == "172.30.2.11"
    assert ch["paloalto_pavm"]["vars"]["ansible_connection"] == "local"
    assert ch["cisco_iol_l2"]["vars"]["ansible_network_os"] == "cisco.ios.ios"
    assert "paloalto_pavm" in ch["role_firewall"]["children"]
    assert "cisco_iol_router" in ch["vendor_cisco"]["children"]
    assert (
        "lookup('env', 'NETLAB_PANOS_PASSWORD')" in ch["paloalto_pavm"]["vars"]["ansible_password"]
    )


def test_nornir_hosts_skip_linux_hosts() -> None:
    hosts = render_nornir_hosts(make_plan(resolve_lab("campus"), CAT))
    assert "pc1" not in hosts
    assert hosts["core1"]["platform"] == "cisco_ios"
    assert hosts["core1"]["data"]["password_env"] == "NETLAB_CISCO_PASSWORD"


# ------------------------------------------------------------------ images


def test_image_resolution_order(tmp_path: Path) -> None:
    dev = CAT.devices["cisco-iol-l2"]
    local = {
        "vrnetlab/cisco_iol:17.12.01",
        "vrnetlab/cisco_iol:L2-17.9.1",
        "vrnetlab/cisco_iol:L2-17.12.01",
    }
    assert images.resolve("cisco-iol-l2", dev, local, {}) == "vrnetlab/cisco_iol:L2-17.12.01"
    router = CAT.devices["cisco-iol-router"]
    assert images.resolve("cisco-iol-router", router, local, {}) == "vrnetlab/cisco_iol:17.12.01"
    assert images.resolve("cisco-iol-l2", dev, set(), {}) == dev.default_image
    images.save_override(tmp_path, "cisco-iol-l2", "my/iol:x")
    assert images.resolve("cisco-iol-l2", dev, local, images.load_overrides(tmp_path)) == "my/iol:x"


def test_is_present() -> None:
    assert images.is_present("anything", CAT.devices["frr"], set())
    assert not images.is_present("vrnetlab/cisco_n9kv:1", CAT.devices["cisco-n9kv"], set())


def test_ceos_tag() -> None:
    assert images._ceos_tag("cEOS64-lab-4.33.1F.tar.xz") == "4.33.1F"


# ------------------------------------------------------------------ host helpers


def test_to_linux_path(monkeypatch: pytest.MonkeyPatch) -> None:
    assert (
        host.to_linux_path(r"D:\Network_Automation_LABS\x.yml")
        == "/mnt/d/Network_Automation_LABS/x.yml"
    )
    assert host.to_linux_path("C:/") == "/mnt/c"
    assert host.to_linux_path("/opt/x") == "/opt/x"


def test_parse_meminfo() -> None:
    assert host.parse_meminfo("MemTotal: 100 kB\nMemAvailable:    2097152 kB\n") == 2048
    assert host.parse_meminfo("nothing") is None


def test_prefix_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host, "on_windows", lambda: True)
    monkeypatch.setenv(host.DISTRO_ENV, "Ubuntu-22.04")
    assert host._prefix(root=True) == ["wsl", "-d", "Ubuntu-22.04", "-u", "root", "--"]


# ------------------------------------------------------------------ CLI (host mocked)


@pytest.fixture
def fake_host(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[list[str]]:
    calls: list[list[str]] = []
    monkeypatch.setenv(cli.HOME_ENV, str(tmp_path))
    monkeypatch.setattr(host, "local_images", lambda: {"netauto-mocks:0.1.0"})
    monkeypatch.setattr(host, "available_memory_mb", lambda: 11 * 1024)

    def fake_run(cmd: list[str], **_: object) -> host.Result:
        calls.append(list(cmd))
        return host.Result(0, "", "")

    monkeypatch.setattr(host, "run", fake_run)
    return calls


def test_cli_plan_writes_files(fake_host: list[list[str]], tmp_path: Path) -> None:
    assert cli.main(["plan", "starter"]) == 0
    d = tmp_path / "labs" / "starter"
    topo = yaml.safe_load((d / "starter.clab.yml").read_text())
    assert topo["name"] == "starter"
    assert (d / "frr-daemons").read_text().startswith("zebra=yes")
    assert yaml.safe_load((d / "inventory" / "ansible.yml").read_text())["all"]
    assert "r1" in yaml.safe_load((d / "inventory" / "nornir-hosts.yml").read_text())


def test_cli_deploy_free_lab_runs_containerlab(fake_host: list[list[str]]) -> None:
    assert cli.main(["deploy", "starter"]) == 0
    deploy = [c for c in fake_host if c[2:4] == ["containerlab", "deploy"]]
    assert deploy[0][1] == "CLAB_LABDIR_BASE=/var/lib/netlab"
    assert deploy and deploy[0][5].endswith("starter.clab.yml")


def test_cli_deploy_blocks_missing_vendor_image(
    fake_host: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["deploy", "campus"]) == 10
    assert "CML" in capsys.readouterr().out
    assert not any(c[2:4] == ["containerlab", "deploy"] for c in fake_host)


def test_cli_deploy_blocks_over_budget(
    fake_host: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(host, "available_memory_mb", lambda: 2048)
    monkeypatch.setattr(host, "local_images", lambda: {"netauto-mocks:0.1.0"})
    assert cli.main(["deploy", "starter", "--budget-mb", "1200"]) == 10
    assert cli.main(["deploy", "starter", "--budget-mb", "1200", "--force"]) == 0


def test_cli_status_needs_prior_deploy(fake_host: list[list[str]]) -> None:
    assert cli.main(["status", "starter"]) == 50
    cli.main(["plan", "starter"])
    assert cli.main(["destroy", "starter"]) == 0
    assert fake_host[-1][-1] == "--cleanup"


def test_cli_catalog_labs_images(
    fake_host: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["catalog"]) == 0
    assert cli.main(["labs"]) == 0
    assert cli.main(["images"]) == 0
    out = capsys.readouterr().out
    assert "paloalto-pavm" in out and "security-edge" in out and "MISSING" in out


def test_cli_unknown_device_is_config_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["image-build", "nope", "x.qcow2"]) == 50


# ------------------------------------------------------------------ kvm check


def test_kvmcheck_refuses_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    assert kvmcheck.main() == 1


@pytest.mark.lab
@pytest.mark.skipif(not Path("/dev/kvm").exists(), reason="needs /dev/kvm")
def test_kvm_guest_runs() -> None:
    assert kvmcheck.run_guest().strip() == "4"
