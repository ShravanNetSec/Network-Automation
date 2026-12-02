from __future__ import annotations

from pathlib import Path

from defusedxml.ElementTree import fromstring
from jinja2 import Environment, FileSystemLoader, StrictUndefined

MACROS = Path(__file__).resolve().parents[2] / "templates"


def _m() -> object:
    env = Environment(
        loader=FileSystemLoader(str(MACROS)), undefined=StrictUndefined, autoescape=False
    )
    return env.get_template("macros.j2").module


def test_banner_and_description() -> None:
    m = _m()
    banner = m.managed_banner("intent/site.yml")  # type: ignore[attr-defined]
    assert "MANAGED BY AUTOMATION" in banner and banner.startswith("! ")
    assert m.intf_description("core1", "Eth1", "uplink") == "description core1 | Eth1 | uplink"  # type: ignore[attr-defined]
    assert m.intf_description("core1") == "description core1"  # type: ignore[attr-defined]


def test_acl_entry() -> None:
    m = _m()
    r = {
        "seq": 10,
        "action": "permit",
        "proto": "tcp",
        "src": "10.0.0.0 0.0.0.255",
        "dst": "any",
        "port": 443,
        "log": True,
    }
    assert m.acl_entry(r) == "10 permit tcp 10.0.0.0 0.0.0.255 any eq 443 log"  # type: ignore[attr-defined]
    assert m.acl_entry({"seq": 20, "action": "deny"}) == "20 deny ip any any"  # type: ignore[attr-defined]


def test_panos_address_is_valid_escaped_xml() -> None:
    m = _m()
    xml = m.panos_address("web<1>", "10.0.0.1/32", description="a&b", tags=["prod", "pci"])  # type: ignore[attr-defined]
    el = fromstring(xml)
    assert el.get("name") == "web<1>"
    assert el.findtext("ip-netmask") == "10.0.0.1/32"
    assert el.findtext("description") == "a&b"
    assert [x.text for x in el.findall("tag/member")] == ["prod", "pci"]
    assert fromstring(f"<t>{m.members('one')}</t>").findtext("member") == "one"  # type: ignore[attr-defined]
