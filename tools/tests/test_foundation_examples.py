"""Every foundations example must run and print what its chapter says it prints."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "00-foundations" / "examples"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses resolve string annotations via sys.modules
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "ex03_formats",
            [
                "yaml == json == xml: True",
                "mtu type from YAML: int",
                "openconfig description: uplink to core1",
            ],
        ),
        (
            "ex04_panos_api",
            ["PAN-OS 11.1.4", "first commit: job 1: OK", "second commit: no changes to commit"],
        ),
        (
            "ex06_jinja",
            [
                "vlan 10\n   name USERS",
                "vlan 99\n   name QUARANTINE\n   state suspend",
                "switchport trunk allowed vlan 10,20",
                "StrictUndefined caught: 'hostnmae' is undefined",
            ],
        ),
        (
            "ex07_textfsm",
            ["parsed 4 interfaces", "up/down (check cabling or the peer): ['GigabitEthernet3']"],
        ),
        (
            "ex08_idempotency",
            [
                "imperative, 2 runs: 2 commands sent",
                "declarative run 1: changed=True",
                "declarative run 2: changed=False plan=[]",
                "drift left behind (VLAN 30): True",
                "['no-vlan 30']",
            ],
        ),
        (
            "ex12_secrets",
            [
                "repr: Secret('***')",
                '"password": "***"',
                "missing secret -> fail fast: SecretNotFoundError",
            ],
        ),
        (
            "ex13_safe_change",
            [
                "dry-run: exit=2 [sw1=would_change, sw2=would_change]",
                "apply: exit=0 [sw1=applied, sw2=applied]",
                "re-apply: exit=0 [sw1=no_change, sw2=no_change]",
                "apply with a failure: exit=21 [sw3=applied, sw4=postcheck_failed_rolled_back, sw5=skipped]",
                "sw4 restored to backup: True",
            ],
        ),
        (
            "ex15_event_rules",
            [
                "bgp-down: collect diagnostics + notify r1:10.0.12.2",
                "bgp-down: duplicate of r1:10.0.12.2, suppressed",
                "intf-flap: shutdown + ticket sw1:Gi1/0/7 (queued for approval)",
                "bgp-down: rate limit hit -> page a human instead",
            ],
        ),
    ],
)
def test_example_output(name: str, expected: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LAB_PASSWORD", raising=False)
    out = load(name).main()
    for fragment in expected:
        assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    if name == "ex12_secrets":
        assert "example-only" not in out
