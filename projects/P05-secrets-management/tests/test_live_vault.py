"""Against the REAL lab Vault (shared/lab/compose/vault.yml) and the dockerized PAN-OS mock.

Skipped unless VAULT_ADDR, VAULT_ROLE_ID and VAULT_SECRET_ID are set (see lab/README.md).
Uses the AppRole, i.e. the least-privilege machine identity, never the root token.
"""

from __future__ import annotations

import os

import pytest
from netauto_common.exit_codes import ExitCode
from netauto_common.inventory import Device
from netauto_common.safety import ChangePolicy, ChangeRunner
from p05_secrets.rotate import PanosKeyRotation
from p05_secrets.vault import HvacKV2

pytestmark = [
    pytest.mark.lab,
    pytest.mark.skipif(
        not all(os.environ.get(v) for v in ("VAULT_ADDR", "VAULT_ROLE_ID", "VAULT_SECRET_ID")),
        reason="needs the lab Vault + AppRole env",
    ),
]
PATH = "netauto/panos/pa-lab-01"


def test_approle_read_and_policy_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VAULT_TOKEN", raising=False)
    kv = HvacKV2.from_env()
    data, version = kv.read(PATH)
    assert {"username", "password", "api_key"} <= set(data) and version >= 1
    import hvac.exceptions

    with pytest.raises(hvac.exceptions.Forbidden):  # policy only allows secret/data/netauto/*
        kv.write("other-team/db", {"x": "y"})


def test_rotation_against_real_vault_and_mock_firewall(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VAULT_TOKEN", raising=False)
    kv = HvacKV2.from_env()
    before, v0 = kv.read(PATH)
    dev = Device(
        name="pa-lab-01", host="127.0.0.1", port=8443, platform="panos", data={"scheme": "http"}
    )
    rep = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run(
        [PanosKeyRotation(dev, kv, PATH)]
    )
    assert rep.exit_code == ExitCode.OK, rep.results[0].message
    after, v1 = kv.read(PATH)
    assert v1 == v0 + 1 and after["api_key"] != before["api_key"]
