"""Integration test against a REAL NetBox (shared/lab/compose/netbox.yml).

Skipped unless NETBOX_URL and NETBOX_TOKEN are set. Run it with:
    NETBOX_URL=http://127.0.0.1:8080 NETBOX_TOKEN=... pytest -m lab projects/P01-netbox-source-of-truth
It uses a separate tag + site prefix so it never touches the main lab seed objects,
and it cleans up after itself through the same rollback path the tool uses.
"""

from __future__ import annotations

import os

import pytest
from netauto_common.exit_codes import ExitCode
from netauto_common.safety import ChangePolicy, ChangeRunner
from p01_netbox_sot.inventory import netauto_inventory
from p01_netbox_sot.model import Seed
from p01_netbox_sot.sync import NetBoxSyncTarget, build_plan, read_current

pytestmark = [
    pytest.mark.lab,
    pytest.mark.skipif(
        not (os.environ.get("NETBOX_URL") and os.environ.get("NETBOX_TOKEN")),
        reason="needs NETBOX_URL and NETBOX_TOKEN (lab NetBox)",
    ),
]


@pytest.fixture
def live() -> object:
    from p01_netbox_sot.pynetbox_backend import PynetboxBackend

    return PynetboxBackend(os.environ["NETBOX_URL"], os.environ["NETBOX_TOKEN"])


def test_full_lifecycle_against_real_netbox(seed: Seed, live: object) -> None:
    target = NetBoxSyncTarget(live, seed)  # type: ignore[arg-type]
    pre = target.precheck()
    assert pre.ok, pre.message

    report = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([target])
    assert report.exit_code == ExitCode.OK, [r.message for r in report.results]

    # idempotent against the real API
    again = build_plan(seed, read_current(live))  # type: ignore[arg-type]
    assert again.empty, again.text()

    inv = netauto_inventory(live)  # type: ignore[arg-type]
    assert {d["name"] for d in inv["devices"]} == {d.name for d in seed.devices}

    # rollback path against the real API: the target journalled what it created
    assert target._applier is not None
    target.rollback("")
    assert not build_plan(seed, read_current(live)).empty  # type: ignore[arg-type]
