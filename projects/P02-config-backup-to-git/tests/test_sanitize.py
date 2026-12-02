"""Every fake secret in every fixture must be masked; everything else must survive."""

from __future__ import annotations

import re

import pytest
from p02_config_backup.sanitize import MASK, sanitize

from .conftest import fixture

CASES = [
    (
        "ios",
        "ios.cfg",
        11,
        [
            "hostname edge-rtr-01",
            "description uplink to core1",
            "neighbor 10.0.12.2 remote-as 65002",
            "transport input ssh",
        ],
    ),
    ("asa", "asa.cfg", 7, ["hostname asa-dc-01", "access-list OUTSIDE_IN extended permit tcp any"]),
    ("junos", "junos.set", 5, ["set interfaces ge-0/0/1 unit 0 family inet address 10.0.12.1/30"]),
    (
        "panos",
        "panos.xml",
        5,
        ["<ip-netmask>10.10.10.11/32</ip-netmask>", "<superuser>yes</superuser>"],
    ),
    ("eos", "eos.cfg", 4, ["hostname leaf1", "   name USERS", "neighbor 10.1.0.0 remote-as 65100"]),
]


@pytest.mark.parametrize(("platform", "name", "expected_masked", "kept"), CASES)
def test_all_fake_secrets_removed(
    platform: str, name: str, expected_masked: int, kept: list[str]
) -> None:
    raw = fixture(name)
    out = sanitize(platform, raw)
    leaked = re.findall(r"FAKE-[A-Z0-9-]+", out.text)
    assert leaked == [], f"{platform}: secrets left: {leaked}"
    assert out.secrets_masked >= expected_masked
    assert out.text.count(MASK) == out.secrets_masked
    for line in kept:
        assert line in out.text, f"{platform}: lost non-secret line {line!r}"


def test_structure_is_preserved_so_diffs_stay_meaningful() -> None:
    raw = fixture("ios.cfg")
    out = sanitize("ios", raw).text
    assert "enable secret 9 [removed]" in out
    assert "snmp-server community [removed] RO" in out
    assert " key 7 [removed]" in out


def test_volatile_lines_dropped() -> None:
    out = sanitize("ios", fixture("ios.cfg")).text
    assert "Last configuration change" not in out and "ntp clock-period" not in out
    assert "Building configuration" not in out
    asa = sanitize("asa", fixture("asa.cfg")).text
    assert "Cryptochecksum" not in asa and "Written by" not in asa


def test_sanitize_is_idempotent() -> None:
    once = sanitize("ios", fixture("ios.cfg")).text
    assert sanitize("ios", once).text == once


def test_panos_output_is_still_valid_xml() -> None:
    from defusedxml.ElementTree import fromstring

    root = fromstring(sanitize("panos", fixture("panos.xml")).text)
    assert root.find(".//phash").text == MASK


def test_panos_pretty_print_gives_one_line_diffs() -> None:
    from netauto_common.diff import config_diff

    compact = "<config><address><entry name='a'><ip-netmask>10.0.0.1/32</ip-netmask></entry></address></config>"
    changed = compact.replace("10.0.0.1", "10.0.0.2")
    a, b = sanitize("panos", compact).text, sanitize("panos", changed).text
    d = config_diff(a, b)
    assert (d.added, d.removed) == (1, 1)
    assert "+      <ip-netmask>10.0.0.2/32</ip-netmask>" in d.diff
    assert sanitize("panos", a).text == a  # stable when re-applied


def test_unknown_platform_falls_back_to_cli_rules() -> None:
    assert "[removed]" in sanitize("weird-os", "snmp-server community FAKE-X RO\n").text
