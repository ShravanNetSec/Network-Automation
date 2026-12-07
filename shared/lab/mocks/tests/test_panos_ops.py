"""PAN-OS behaviour derived from config: validation, policy match, interfaces, User-ID, Panorama."""

from __future__ import annotations

from xml.etree.ElementTree import Element

import pytest
from defusedxml.ElementTree import fromstring
from fastapi.testclient import TestClient
from netauto_mocks.common import load_text
from netauto_mocks.panos import ops

from .test_panos import VSYS, api, key, poll

SPM = "<test><security-policy-match>{}</security-policy-match></test>"


def match(c: TestClient, k: str, **fields: str) -> Element:
    body = "".join(f"<{t.replace('_', '-')}>{v}</{t.replace('_', '-')}>" for t, v in fields.items())
    r = api(c, k, type="op", cmd=SPM.format(body))
    assert r.get("status") == "success", r.findtext("msg/line")
    entry = r.find("result/rules/entry")
    assert entry is not None
    return entry


def commit(c: TestClient, k: str) -> Element:
    job = api(c, k, type="commit", cmd="<commit></commit>").findtext("result/job")
    assert job
    return poll(c, k, job)


# ------------------------------------------------------------------ commit validation
@pytest.mark.parametrize("fixture", ["firewall.xml", "panorama.xml"])
def test_shipped_fixtures_validate_clean(fixture: str) -> None:
    assert ops.validate(fromstring(load_text("panos", fixture))) == []


def test_commit_rejects_dangling_reference_and_keeps_running(fw: TestClient) -> None:
    k = key(fw)
    rule = (
        "<entry name='allow-db'><from><member>trust</member></from><to><member>dmz</member></to>"
        "<source><member>any</member></source><destination><member>db-srv-99</member></destination>"
        "<service><member>tcp-5432</member></service><application><member>any</member></application>"
        "<action>allow</action></entry>"
    )
    api(fw, k, type="config", action="set", xpath=f"{VSYS}/rulebase/security/rules", element=rule)
    job = commit(fw, k)
    assert job.findtext("result") == "FAIL"
    lines = [x.text or "" for x in job.findall("details/line")]
    assert (
        "rulebase -> security -> rules -> allow-db -> destination 'db-srv-99' is not a valid reference"
        in lines
    )
    assert any("service 'tcp-5432' is not a valid reference" in x for x in lines)
    shown = api(
        fw,
        k,
        type="config",
        action="show",
        xpath=f"{VSYS}/rulebase/security/rules/entry[@name='allow-db']",
    )
    assert shown.get("code") == "7"  # running config untouched

    # fix it: create the objects, then the same commit succeeds
    api(
        fw,
        k,
        type="config",
        action="set",
        xpath=f"{VSYS}/address",
        element="<entry name='db-srv-99'><ip-netmask>10.10.30.99/32</ip-netmask></entry>",
    )
    api(
        fw,
        k,
        type="config",
        action="set",
        xpath=f"{VSYS}/service",
        element="<entry name='tcp-5432'><protocol><tcp><port>5432</port></tcp></protocol></entry>",
    )
    assert commit(fw, k).findtext("result") == "OK"


def test_unknown_zone_fails_on_firewall_only(fw: TestClient) -> None:
    k = key(fw)
    rule = "<entry name='bad-zone'><from><member>guest</member></from><to><member>any</member></to></entry>"
    api(fw, k, type="config", action="set", xpath=f"{VSYS}/rulebase/security/rules", element=rule)
    job = api(fw, k, type="op", cmd="<validate><full/></validate>").findtext("result/job")
    assert job
    done = poll(fw, k, job)
    assert done.findtext("result") == "FAIL"
    assert any(
        "from 'guest' is not a valid reference" in (x.text or "")
        for x in done.findall("details/line")
    )


# ------------------------------------------------------------------ test security-policy-match
def test_policy_match_finds_first_rule(fw: TestClient) -> None:
    k = key(fw)
    web = match(
        fw,
        k,
        **{"from": "untrust"},
        to="dmz",
        source="198.51.100.7",
        destination="10.10.10.11",
        protocol="6",
        destination_port="443",
        application="ssl",
    )
    assert web.get("name") == "allow-web" and web.findtext("index") == "2"
    assert web.findtext("action") == "allow"

    app = match(
        fw,
        k,
        **{"from": "dmz"},
        to="trust",
        source="10.10.10.11",
        destination="10.10.30.21",
        protocol="6",
        destination_port="443",
    )
    assert app.get("name") == "allow-app"  # service-https is predefined: tcp/443

    wrong_port = match(
        fw,
        k,
        **{"from": "dmz"},
        to="trust",
        source="10.10.10.11",
        destination="10.10.30.21",
        protocol="6",
        destination_port="22",
    )
    assert wrong_port.get("name") == "interzone-default"
    assert wrong_port.findtext("action") == "deny"

    intra = match(
        fw, k, **{"from": "trust"}, to="trust", source="10.10.30.5", destination="10.10.30.21"
    )
    assert intra.get("name") == "intrazone-default" and intra.findtext("action") == "allow"


def test_policy_match_uses_running_config_and_validates_input(fw: TestClient) -> None:
    k = key(fw)
    rule = (
        "<entry name='allow-ssh'><from><member>trust</member></from><to><member>dmz</member></to>"
        "<source><member>any</member></source><destination><member>any</member></destination>"
        "<service><member>any</member></service><application><member>ssh</member></application>"
        "<action>allow</action></entry>"
    )
    api(fw, k, type="config", action="set", xpath=f"{VSYS}/rulebase/security/rules", element=rule)
    probe = {
        "from": "trust",
        "to": "dmz",
        "source": "10.10.30.5",
        "destination": "10.10.10.11",
        "application": "ssh",
    }
    assert match(fw, k, **probe).get("name") == "interzone-default"  # candidate only
    assert commit(fw, k).findtext("result") == "OK"
    assert match(fw, k, **probe).get("name") == "allow-ssh"
    bad = api(fw, k, type="op", cmd=SPM.format("<source>not-an-ip</source>"))
    assert bad.get("status") == "error"


# ------------------------------------------------------------------ interfaces and routes
def test_show_interface_and_routes(fw: TestClient, panorama: TestClient) -> None:
    k = key(fw)
    ifs = api(fw, k, type="op", cmd="<show><interface>all</interface></show>")
    rows = {e.findtext("name"): e for e in ifs.findall("result/ifnet/entry")}
    assert rows["ethernet1/3"].findtext("zone") == "dmz"
    assert rows["ethernet1/1"].findtext("ip") == "203.0.113.2/24"
    assert rows["ethernet1/1"].findtext("fwd") == "vr:default"
    one = api(fw, k, type="op", cmd="<show><interface>ethernet1/2</interface></show>")
    assert [e.findtext("name") for e in one.findall("result/ifnet/entry")] == ["ethernet1/2"]

    rt = api(fw, k, type="op", cmd="<show><routing><route/></routing></show>")
    routes = {
        (e.findtext("destination"), e.findtext("flags")): e for e in rt.findall("result/entry")
    }
    assert routes[("0.0.0.0/0", "A S")].findtext("nexthop") == "203.0.113.1"
    assert ("10.10.10.0/24", "A C") in routes and ("10.10.10.1/32", "A H") in routes

    pk = key(panorama)
    assert (
        api(panorama, pk, type="op", cmd="<show><interface>all</interface></show>").get("status")
        == "error"
    )


# ------------------------------------------------------------------ User-ID and dynamic groups
def test_user_id_registers_tags_into_dynamic_groups(panorama: TestClient) -> None:
    k = key(panorama)
    uid = (
        "<uid-message><type>update</type><payload><register>"
        "<entry ip='10.10.30.66'><tag><member>quarantine</member></tag></entry>"
        "<entry ip='10.10.30.67'><tag><member>prod</member></tag></entry>"
        "</register></payload></uid-message>"
    )
    assert api(panorama, k, type="user-id", cmd=uid).get("status") == "success"
    reg = api(
        panorama,
        k,
        type="op",
        cmd="<show><object><registered-ip><all/></registered-ip></object></show>",
    )
    assert reg.findtext("result/count") == "2"
    dag = api(
        panorama,
        k,
        type="op",
        cmd="<show><object><dynamic-address-group><all/></dynamic-address-group></object></show>",
    )
    entry = next(
        e
        for e in dag.findall("result/dyn-addr-grp/entry")
        if e.findtext("group-name") == "dag-quarantine"
    )
    assert [m.get("name") for m in entry.findall("member-list/entry")] == ["10.10.30.66"]

    unreg = uid.replace("<register>", "<unregister>").replace("</register>", "</unregister>")
    api(panorama, k, type="user-id", cmd=unreg)
    reg = api(
        panorama,
        k,
        type="op",
        cmd="<show><object><registered-ip><all/></registered-ip></object></show>",
    )
    assert reg.findtext("result/count") == "0"
    assert api(panorama, k, type="user-id", cmd="<nope/>").get("status") == "error"


def test_dag_filter_and_policy_match_on_registered_ip() -> None:
    assert ops.dag_filter_matches("'a' and 'b'", {"a", "b"})
    assert not ops.dag_filter_matches("'a' and 'b'", {"a"})
    assert ops.dag_filter_matches("'a' or 'b'", {"b"})
    config = fromstring(load_text("panos", "firewall.xml"))
    vsys = ops.vsys_node(config)
    assert vsys is not None
    groups = vsys.find("address-group")
    if groups is None:
        groups = fromstring("<address-group/>")
        vsys.append(groups)
    groups.append(
        fromstring("<entry name='dag-bad'><dynamic><filter>'bad'</filter></dynamic></entry>")
    )
    rules = vsys.find("rulebase/security/rules")
    assert rules is not None
    rules.insert(
        0,
        fromstring(
            "<entry name='drop-bad'><from><member>any</member></from><to><member>any</member></to>"
            "<source><member>dag-bad</member></source><destination><member>any</member></destination>"
            "<action>drop</action></entry>"
        ),
    )
    reg = ops.Registry()
    flow = ops.Flow(source="10.10.30.66", destination="10.10.10.11")
    _, before = ops.policy_match(config, flow, reg)
    assert before is None or before.get("name") != "drop-bad"  # nothing registered yet
    reg.register("10.10.30.66", ["bad"])
    idx, after = ops.policy_match(config, flow, reg)
    assert after is not None and after.get("name") == "drop-bad" and idx == 1


# ------------------------------------------------------------------ Panorama views
def test_panorama_device_groups_and_templates(panorama: TestClient, fw: TestClient) -> None:
    k = key(panorama)
    dgs = api(panorama, k, type="op", cmd="<show><devicegroups/></show>")
    dc = dgs.find("result/devicegroups/entry[@name='DG-DC']")
    assert dc is not None
    assert {d.get("name") for d in dc.findall("devices/entry")} == {
        "007900000000001",
        "007900000000002",
    }
    tpl = api(panorama, k, type="op", cmd="<show><templates/></show>")
    stack = tpl.find("result/templates/entry[@name='TS-DC']")
    assert stack is not None and stack.findtext("templates/member") == "TPL-DC-NET"
    fk = key(fw)
    assert api(fw, fk, type="op", cmd="<show><devicegroups/></show>").get("status") == "error"
