from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from netauto_common.inventory import load_inventory
from netauto_common.safety import ChangePolicy, ChangeRunner
from p01_netbox_sot import cli
from p01_netbox_sot.backend import MemoryBackend
from p01_netbox_sot.inventory import ansible_inventory, netauto_inventory
from p01_netbox_sot.model import Seed
from p01_netbox_sot.pynetbox_backend import flatten
from p01_netbox_sot.sync import NetBoxSyncTarget

from .conftest import SEED


@pytest.fixture
def nb(seed: Seed) -> MemoryBackend:
    backend = MemoryBackend()
    ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([NetBoxSyncTarget(backend, seed)])
    return backend


def test_ansible_inventory_groups_and_vars(nb: MemoryBackend) -> None:
    inv = ansible_inventory(
        nb, overrides={"pa-lab-01": {"ansible_host": "127.0.0.1", "panos_port": 8443}}
    )
    hosts = inv["all"]["hosts"]
    assert hosts["leaf1"] == {"ansible_host": "172.20.20.11"}
    assert hosts["pa-lab-01"] == {"ansible_host": "127.0.0.1", "panos_port": 8443}
    groups = inv["all"]["children"]
    assert set(groups["platform_eos"]["hosts"]) == {"leaf1", "leaf2"}
    assert groups["platform_eos"]["vars"]["ansible_network_os"] == "arista.eos.eos"
    assert set(groups["role_router"]["hosts"]) == {"r1", "r2"}
    assert set(groups["tag_canary"]["hosts"]) == {"leaf1"}
    assert set(groups["site_lab_dc1"]["hosts"]) == set(hosts)


def test_netauto_inventory_loads_with_lab_guard(nb: MemoryBackend, tmp_path: Path) -> None:
    data = netauto_inventory(nb, overrides={"pa-lab-01": {"host": "127.0.0.1", "port": 8443}})
    path = tmp_path / "inv.yml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    inv = load_inventory(path)
    assert len(inv) == 6
    assert inv.get("pa-lab-01").port == 8443 and inv.get("pa-lab-01").platform == "panos"
    assert inv.get("leaf1").tags == ("canary",)


def test_untagged_or_ipless_devices_are_not_exported(nb: MemoryBackend) -> None:
    for d in nb.data["dcim.devices"].values():
        if d["name"] == "r1":
            d["tags"] = []
        if d["name"] == "r2":
            d["primary_ip4"] = None
    names = set(ansible_inventory(nb)["all"]["hosts"])
    assert "r1" not in names and "r2" not in names


def test_flatten_record_keeps_top_level_fields() -> None:
    """Regression (found against real NetBox): a record has id/url/display itself and
    must not collapse into its own ID."""
    from p01_netbox_sot.pynetbox_backend import flatten_record

    rec = {"id": 1, "url": "http://x/api/extras/tags/1/", "display": "t", "name": "t", "slug": "t"}
    assert flatten_record(rec) == rec


def test_flatten_pynetbox_shapes() -> None:
    rec: dict[str, Any] = {
        "id": 7,
        "status": {"value": "active", "label": "Active"},
        "site": {
            "id": 3,
            "url": "http://x/api/dcim/sites/3/",
            "display": "LAB-DC1",
            "slug": "lab-dc1",
        },
        "tags": [{"id": 1, "url": "u", "display": "netauto-managed"}],
        "custom_fields": {"owner": None},
        "primary_ip4": None,
    }
    assert flatten(rec) == {
        "id": 7,
        "status": "active",
        "site": 3,
        "tags": [1],
        "custom_fields": {"owner": None},
        "primary_ip4": None,
    }


# ------------------------------------------------------------------ CLI
def memory_factory(nb: MemoryBackend) -> Any:
    return lambda _args: nb


def test_cli_validate_and_bad_seed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate", "--seed", str(SEED)]) == 0
    assert "6 devices" in capsys.readouterr().out
    bad = tmp_path / "bad.yml"
    bad.write_text("devices: [{name: x}]\n", encoding="utf-8")
    assert cli.main(["validate", "--seed", str(bad)]) == 50


def test_cli_plan_apply_orphans_inventory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nb = MemoryBackend()
    f = memory_factory(nb)
    assert cli.main(["plan", "--seed", str(SEED)], backend_factory=f) == 2
    assert nb.writes() == 0
    assert cli.main(["apply", "--seed", str(SEED), "--change-id", "CHG1"], backend_factory=f) == 0
    assert cli.main(["plan", "--seed", str(SEED)], backend_factory=f) == 0
    assert cli.main(["orphans", "--seed", str(SEED)], backend_factory=f) == 0
    assert "no orphans" in capsys.readouterr().out

    out = tmp_path / "inv.yml"
    ovr = tmp_path / "ovr.yml"
    ovr.write_text("pa-lab-01: {host: 127.0.0.1, port: 8443}\n", encoding="utf-8")
    assert (
        cli.main(
            ["inventory", "--format", "netauto", "--overrides", str(ovr), "--out", str(out)],
            backend_factory=f,
        )
        == 0
    )
    assert load_inventory(out).get("pa-lab-01").port == 8443
    assert cli.main(["inventory"], backend_factory=f) == 0
    assert "platform_eos" in capsys.readouterr().out


def test_cli_memory_flag_and_precheck_failure(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--memory", "plan", "--seed", str(SEED)]) == 2
    old = memory_factory(MemoryBackend(version="3.6.0"))
    assert cli.main(["orphans", "--seed", str(SEED)], backend_factory=old) == 10
    assert cli.main(["plan", "--seed", str(SEED)], backend_factory=old) == 10
