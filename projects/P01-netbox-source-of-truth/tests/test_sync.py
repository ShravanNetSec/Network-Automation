"""Sync engine behaviour against the in-memory NetBox: plan, apply, idempotency,
drift, orphans, rollback, and the ChangeRunner integration."""

from __future__ import annotations

import copy

from netauto_common.exit_codes import ExitCode
from netauto_common.safety import ChangePolicy, ChangeRunner, Status
from p01_netbox_sot.backend import ENDPOINTS, MemoryBackend
from p01_netbox_sot.model import Seed
from p01_netbox_sot.sync import NetBoxSyncTarget, Ref, build_plan, read_current


def applied(seed: Seed) -> MemoryBackend:
    nb = MemoryBackend()
    report = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([NetBoxSyncTarget(nb, seed)])
    assert report.exit_code == ExitCode.OK, report.results
    return nb


def test_plan_from_empty_creates_everything_in_dependency_order(seed: Seed) -> None:
    plan = build_plan(seed, read_current(MemoryBackend()))
    assert all(c.op == "create" for c in plan.changes)
    order = [ENDPOINTS.index(c.endpoint) for c in plan.changes]
    assert order == sorted(order)
    # 2 tags + 1 site + 4 mfr + 4 roles + 4 platforms + 4 types + 3 vlans + 4 prefixes
    # + 6 devices + 14 interfaces + 8 IPs
    assert plan.summary() == "54 create, 0 update, 0 orphan(s)"
    assert "+ dcim.devices leaf1" in plan.text()


def test_dry_run_writes_nothing(seed: Seed) -> None:
    nb = MemoryBackend()
    report = ChangeRunner(ChangePolicy(max_devices=1)).run([NetBoxSyncTarget(nb, seed)])
    assert report.exit_code == ExitCode.CHANGES_PENDING
    assert nb.writes() == 0


def test_apply_then_idempotent(seed: Seed) -> None:
    nb = applied(seed)
    leaf1 = next(d for d in nb.data["dcim.devices"].values() if d["name"] == "leaf1")
    ip = nb.data["ipam.ip_addresses"][leaf1["primary_ip4"]]
    assert ip["address"] == "172.20.20.11/24"
    iface = nb.data["dcim.interfaces"][ip["assigned_object_id"]]
    assert iface["name"] == "Management0" and iface["device"] == leaf1["id"]

    writes = nb.writes()
    report = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([NetBoxSyncTarget(nb, seed)])
    assert report.results[0].status == Status.NO_CHANGE
    assert nb.writes() == writes  # second run: zero writes


def test_drift_in_netbox_is_planned_back_to_intent(seed: Seed) -> None:
    nb = applied(seed)
    site = next(iter(nb.data["dcim.sites"].values()))
    site["description"] = "edited by hand in the UI"
    plan = build_plan(seed, read_current(nb))
    assert [c.line() for c in plan.changes] == [
        "~ dcim.sites lab-dc1: description: 'edited by hand in the UI' -> 'containerlab + mock lab'"
    ]


def test_seed_change_updates_only_changed_fields(seed: Seed) -> None:
    nb = applied(seed)
    data = seed.model_dump()
    data["vlans"][0]["name"] = "staff"
    data["devices"][1]["interfaces"][0]["primary"] = False
    data["devices"][1]["interfaces"][2]["ip"] = "10.10.10.50/24"
    data["devices"][1]["interfaces"][2]["primary"] = True
    new = Seed(**data)
    target = NetBoxSyncTarget(nb, new)
    plan = target.sync_plan
    lines = plan.text().splitlines()
    assert "~ ipam.vlans lab-dc1/10: name: 'users' -> 'staff'" in lines
    assert "+ ipam.ip_addresses 10.10.10.50/24" in lines
    assert any(ln.startswith("~ dcim.devices leaf1: primary_ip4") for ln in lines)
    report = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([target])
    assert report.exit_code == ExitCode.OK
    leaf1 = next(d for d in nb.data["dcim.devices"].values() if d["name"] == "leaf1")
    assert nb.data["ipam.ip_addresses"][leaf1["primary_ip4"]]["address"] == "10.10.10.50/24"


def test_orphans_reported_never_deleted(seed: Seed) -> None:
    nb = applied(seed)
    data = seed.model_dump()
    data["vlans"] = [v for v in data["vlans"] if v["vid"] != 99]
    target = NetBoxSyncTarget(nb, Seed(**data))
    assert target.sync_plan.orphans == ["ipam.vlans lab-dc1/99"]
    assert target.sync_plan.empty
    before = len(nb.data["ipam.vlans"])
    ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([target])
    assert len(nb.data["ipam.vlans"]) == before  # still there


def test_unmanaged_existing_objects_are_adopted_not_duplicated(seed: Seed) -> None:
    nb = MemoryBackend(
        records={"dcim.manufacturers": [{"id": 500, "name": "Arista", "slug": "arista"}]}
    )
    plan = build_plan(seed, read_current(nb))
    assert not any(c.endpoint == "dcim.manufacturers" and c.key == "arista" for c in plan.changes)
    applied_nb = nb
    ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([NetBoxSyncTarget(applied_nb, seed)])
    assert sum(m["slug"] == "arista" for m in nb.data["dcim.manufacturers"].values()) == 1


def test_failure_mid_apply_rolls_back_everything(seed: Seed) -> None:
    nb = MemoryBackend(
        records={
            "dcim.sites": [
                {
                    "id": 900,
                    "name": "LAB-DC1",
                    "slug": "lab-dc1",
                    "status": "planned",
                    "description": "",
                    "tags": [],
                }
            ]
        }
    )
    before = copy.deepcopy(nb.data)
    nb.fail_on = ("dcim.interfaces", 5)  # fail halfway through interfaces
    report = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([NetBoxSyncTarget(nb, seed)])
    assert report.exit_code == ExitCode.CHANGE_FAILED_ROLLED_BACK
    assert nb.data == before  # created objects deleted, the updated site restored


def test_rollback_sweeps_objects_created_server_side_but_not_seen_by_client(seed: Seed) -> None:
    """The POST succeeds but the client errors afterwards (timeout, bad parse): the object
    exists in NetBox without being journalled. Found against the real API; see README §15."""

    class GhostCreate(MemoryBackend):
        def create(self, endpoint, data):  # type: ignore[no-untyped-def]
            rec = super().create(endpoint, data)
            if endpoint == "dcim.devices" and data["name"] == "leaf2":
                raise TimeoutError("response lost after the server committed")
            return rec

    nb = GhostCreate()
    report = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([NetBoxSyncTarget(nb, seed)])
    assert report.exit_code == ExitCode.CHANGE_FAILED_ROLLED_BACK
    assert all(not recs for recs in nb.data.values()), {k: len(v) for k, v in nb.data.items() if v}


def test_postcheck_failure_rolls_back(seed: Seed) -> None:
    class Lossy(MemoryBackend):
        """Silently drops the description on update, like a misbehaving API."""

        def create(self, endpoint, data):  # type: ignore[no-untyped-def]
            if endpoint == "dcim.sites":
                data = {**data, "description": ""}
            return super().create(endpoint, data)

    nb = Lossy()
    report = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([NetBoxSyncTarget(nb, seed)])
    assert report.exit_code == ExitCode.POSTCHECK_FAILED_ROLLED_BACK
    assert all(not recs for recs in nb.data.values())


def test_precheck_rejects_old_or_unreachable_netbox(seed: Seed) -> None:
    assert not NetBoxSyncTarget(MemoryBackend(version="3.7.8"), seed).precheck().ok

    class Down(MemoryBackend):
        def status(self):  # type: ignore[no-untyped-def]
            raise ConnectionError("refused")

    res = NetBoxSyncTarget(Down(), seed).precheck()
    assert not res.ok and "unreachable" in res.message


def test_backup_is_json_of_current_state(seed: Seed) -> None:
    import json

    nb = applied(seed)
    t = NetBoxSyncTarget(nb, seed)
    t.plan()
    data = json.loads(t.backup())
    assert len(data["dcim.devices"]) == 6


def test_ref_repr() -> None:
    assert repr(Ref("dcim.sites", "lab-dc1")) == "<lab-dc1>"
