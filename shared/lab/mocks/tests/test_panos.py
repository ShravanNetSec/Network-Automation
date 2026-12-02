from __future__ import annotations

from xml.etree.ElementTree import Element

import pytest
from defusedxml.ElementTree import fromstring
from fastapi.testclient import TestClient
from netauto_mocks.panos import xpath as xp

VSYS = "/config/devices/entry[@name='localhost.localdomain']/vsys/entry[@name='vsys1']"
DG = "/config/devices/entry[@name='localhost.localdomain']/device-group/entry[@name='DG-DC']"


def key(c: TestClient) -> str:
    r = c.post("/api/", data={"type": "keygen", "user": "admin", "password": "admin"})
    assert r.status_code == 200
    k = fromstring(r.text).findtext("result/key")
    assert k
    return k


def api(c: TestClient, k: str, **params: str) -> Element:
    r = c.post("/api/", data={"key": k, **params})
    return fromstring(r.text)


def poll(c: TestClient, k: str, job: str) -> Element:
    for _ in range(5):
        j = api(c, k, type="op", cmd=f"<show><jobs><id>{job}</id></jobs></show>").find("result/job")
        assert j is not None
        if j.findtext("status") == "FIN":
            return j
    raise AssertionError("job never finished")


# ------------------------------------------------------------------ auth
def test_keygen_rejects_bad_creds_and_requires_key(fw: TestClient) -> None:
    r = fw.get("/api/", params={"type": "keygen", "user": "admin", "password": "wrong"})
    assert r.status_code == 403 and 'status="error"' in r.text
    r = fw.get("/api/", params={"type": "op", "cmd": "<show><system><info/></system></show>"})
    assert r.status_code == 403
    k = key(fw)
    r = fw.get("/api/", params={"type": "version"}, headers={"X-PAN-KEY": k})
    assert fromstring(r.text).findtext("result/model") == "PA-VM"


def test_unknown_type_and_bad_xpath(fw: TestClient) -> None:
    k = key(fw)
    assert api(fw, k, type="nope").get("code") == "17"
    assert api(fw, k, type="config", action="get", xpath="relative/path").get("status") == "error"
    assert api(fw, k, type="config", action="frobnicate", xpath=VSYS).get("code") == "12"


# ------------------------------------------------------------------ config + commit
def test_set_commit_poll_is_async_and_idempotent(fw: TestClient) -> None:
    k = key(fw)
    xpath = f"{VSYS}/address"
    el = "<entry name='db-srv-01'><ip-netmask>10.10.40.31/32</ip-netmask></entry>"
    assert (
        api(fw, k, type="config", action="set", xpath=xpath, element=el).get("status") == "success"
    )

    # candidate has it, running does not yet
    got = api(fw, k, type="config", action="get", xpath=f"{xpath}/entry[@name='db-srv-01']")
    assert got.findtext("result/entry/ip-netmask") == "10.10.40.31/32"
    shown = api(fw, k, type="config", action="show", xpath=f"{xpath}/entry[@name='db-srv-01']")
    assert shown.get("code") == "7"

    commit = api(fw, k, type="commit", cmd="<commit></commit>")
    job = commit.findtext("result/job")
    assert job
    first = api(fw, k, type="op", cmd=f"<show><jobs><id>{job}</id></jobs></show>")
    assert first.findtext("result/job/status") == "ACT"
    final = poll(fw, k, job)
    assert final.findtext("result") == "OK"
    shown = api(fw, k, type="config", action="show", xpath=f"{xpath}/entry[@name='db-srv-01']")
    assert shown.findtext("result/entry/ip-netmask") == "10.10.40.31/32"

    # second commit with no changes -> no job (idempotent path)
    again = api(fw, k, type="commit", cmd="<commit></commit>")
    assert again.find("result/job") is None
    assert "no changes" in (again.findtext("msg/line") or "")

    jobs = api(fw, k, type="op", cmd="<show><jobs><all/></jobs></show>")
    assert len(jobs.findall("result/job")) == 1
    assert api(fw, k, type="op", cmd="<show><jobs><id>999</id></jobs></show>").get("code") == "7"


def test_set_merges_members(fw: TestClient) -> None:
    k = key(fw)
    rule = f"{VSYS}/rulebase/security/rules/entry[@name='allow-web']"
    api(
        fw,
        k,
        type="config",
        action="set",
        xpath=f"{rule}/application",
        element="<member>ssh</member>",
    )
    api(
        fw,
        k,
        type="config",
        action="set",
        xpath=f"{rule}/application",
        element="<member>ssh</member>",
    )
    apps = api(fw, k, type="config", action="get", xpath=f"{rule}/application").findall(
        "result/application/member"
    )
    assert [m.text for m in apps] == ["ssl", "web-browsing", "ssh"]
    api(fw, k, type="config", action="set", xpath=rule, element="<action>deny</action>")
    assert (
        api(fw, k, type="config", action="get", xpath=f"{rule}/action").findtext("result/action")
        == "deny"
    )


def test_edit_delete_rename_move(fw: TestClient) -> None:
    k = key(fw)
    obj = f"{VSYS}/address/entry[@name='app-srv-01']"
    new = "<entry name='app-srv-01'><ip-netmask>10.10.30.99/32</ip-netmask><description>x</description></entry>"
    assert (
        api(fw, k, type="config", action="edit", xpath=obj, element=new).get("status") == "success"
    )
    assert (
        api(fw, k, type="config", action="get", xpath=obj).findtext("result/entry/ip-netmask")
        == "10.10.30.99/32"
    )
    bad = "<entry name='other'/>"
    assert api(fw, k, type="config", action="edit", xpath=obj, element=bad).get("status") == "error"

    assert (
        api(fw, k, type="config", action="rename", xpath=obj, newname="app-srv-1").get("status")
        == "success"
    )
    assert api(fw, k, type="config", action="rename", xpath=obj, newname="z").get("code") == "7"

    old = f"{VSYS}/address/entry[@name='old-jump-host']"
    assert api(fw, k, type="config", action="delete", xpath=old).get("code") == "20"
    assert api(fw, k, type="config", action="delete", xpath=old).get("code") == "7"

    rules = f"{VSYS}/rulebase/security/rules"
    api(fw, k, type="config", action="move", xpath=f"{rules}/entry[@name='allow-app']", where="top")
    api(
        fw,
        k,
        type="config",
        action="move",
        xpath=f"{rules}/entry[@name='block-threat-edl']",
        where="before",
        dst="allow-app",
    )
    api(
        fw,
        k,
        type="config",
        action="move",
        xpath=f"{rules}/entry[@name='allow-web']",
        where="bottom",
    )
    api(
        fw,
        k,
        type="config",
        action="move",
        xpath=f"{rules}/entry[@name='allow-web']",
        where="after",
        dst="block-threat-edl",
    )
    names = [
        e.get("name")
        for e in api(fw, k, type="config", action="get", xpath=rules).findall("result/rules/entry")
    ]
    assert names == ["block-threat-edl", "allow-web", "allow-app"]
    assert (
        api(
            fw,
            k,
            type="config",
            action="move",
            xpath=f"{rules}/entry[@name='allow-web']",
            where="before",
            dst="nope",
        ).get("code")
        == "7"
    )
    assert (
        api(
            fw,
            k,
            type="config",
            action="move",
            xpath=f"{rules}/entry[@name='allow-web']",
            where="sideways",
        ).get("code")
        == "12"
    )
    assert (
        api(
            fw, k, type="config", action="move", xpath=f"{rules}/entry[@name='ghost']", where="top"
        ).get("code")
        == "7"
    )
    # order unchanged after failed moves
    names = [
        e.get("name")
        for e in api(fw, k, type="config", action="get", xpath=rules).findall("result/rules/entry")
    ]
    assert names == ["block-threat-edl", "allow-web", "allow-app"]


def test_commit_fail_fault_keeps_running_config(fw: TestClient) -> None:
    k = key(fw)
    fw.post("/_mock/faults", json={"name": "commit_fail", "count": 1})
    api(
        fw,
        k,
        type="config",
        action="set",
        xpath=f"{VSYS}/address",
        element="<entry name='x'><ip-netmask>10.9.9.9/32</ip-netmask></entry>",
    )
    job = api(fw, k, type="commit", cmd="<commit/>").findtext("result/job")
    final = poll(fw, k, job or "")
    assert final.findtext("result") == "FAIL"
    assert "Validation Error" in "".join(x.text or "" for x in final.iter("line"))
    shown = api(fw, k, type="config", action="show", xpath=f"{VSYS}/address/entry[@name='x']")
    assert shown.get("code") == "7"


def test_commit_lock_and_revert_and_save_load(fw: TestClient) -> None:
    k = key(fw)
    fw.post("/_mock/faults", json={"name": "commit_lock"})
    api(
        fw,
        k,
        type="config",
        action="set",
        xpath=f"{VSYS}/address",
        element="<entry name='y'><ip-netmask>10.8.8.8/32</ip-netmask></entry>",
    )
    locked = api(fw, k, type="commit", cmd="<commit/>")
    assert locked.get("status") == "error" and "lock" in (locked.findtext("msg/line") or "")

    api(fw, k, type="op", cmd="<save><config><to>pre-change.xml</to></config></save>")
    api(fw, k, type="op", cmd="<revert><config></config></revert>")
    assert (
        api(fw, k, type="config", action="get", xpath=f"{VSYS}/address/entry[@name='y']").get(
            "code"
        )
        == "7"
    )
    api(fw, k, type="op", cmd="<load><config><from>pre-change.xml</from></config></load>")
    assert (
        api(fw, k, type="config", action="get", xpath=f"{VSYS}/address/entry[@name='y']").get(
            "code"
        )
        == "19"
    )
    assert (
        api(fw, k, type="op", cmd="<load><config><from>nope.xml</from></config></load>").get("code")
        == "7"
    )


def test_op_commands(fw: TestClient) -> None:
    k = key(fw)
    info = api(fw, k, type="op", cmd="<show><system><info></info></system></show>")
    assert info.findtext("result/system/sw-version") == "11.1.4"
    res = api(fw, k, type="op", cmd="<show><system><resources/></system></show>")
    assert "%Cpu(s):" in (res.findtext("result") or "")
    ha = api(fw, k, type="op", cmd="<show><high-availability><state/></high-availability></show>")
    assert ha.findtext("result/group/local-info/state") == "active"
    edl = api(
        fw,
        k,
        type="op",
        cmd=(
            "<request><system><external-list><refresh><type><ip><name>edl-threat-ips</name>"
            "</ip></type></refresh></external-list></system></request>"
        ),
    )
    assert edl.findtext("result/job")
    assert api(fw, k, type="op", cmd="<debug><nope/></debug>").get("code") == "17"


def test_hit_counts_firewall_and_panorama(fw: TestClient, panorama: TestClient) -> None:
    k = key(fw)
    cmd = (
        "<show><rule-hit-count><vsys><vsys-name><entry name='vsys1'><rule-base><entry name='security'>"
        "<rules><all/></rules></entry></rule-base></entry></vsys-name></vsys></rule-hit-count></show>"
    )
    res = api(fw, k, type="op", cmd=cmd)
    hits = {
        e.get("name"): int(e.findtext("hit-count") or -1)
        for e in res.iter("entry")
        if e.find("hit-count") is not None
    }
    assert hits["allow-web"] == 302114

    pk = key(panorama)
    cmd = (
        "<show><rule-hit-count><device-group><entry name='DG-DC'><pre-rulebase><entry name='security'>"
        "<rules><list><member>allow-partner-8443</member><member>TEMP-any-any</member></list></rules>"
        "</entry></pre-rulebase></entry></device-group></rule-hit-count></show>"
    )
    res = api(panorama, pk, type="op", cmd=cmd)
    hits = {
        e.get("name"): int(e.findtext("hit-count") or -1)
        for e in res.iter("entry")
        if e.find("hit-count") is not None
    }
    assert hits == {"TEMP-any-any": 37, "allow-partner-8443": 0}


def test_panorama_commit_all_and_devices(panorama: TestClient, fw: TestClient) -> None:
    k = key(panorama)
    devs = api(panorama, k, type="op", cmd="<show><devices><connected/></devices></show>")
    assert len(devs.findall("result/devices/entry")) == 3
    cmd = "<commit-all><shared-policy><device-group><entry name='DG-DC'/></device-group></shared-policy></commit-all>"
    job = api(panorama, k, type="commit", action="all", cmd=cmd).findtext("result/job")
    final = poll(panorama, k, job or "")
    assert final.findtext("result") == "OK" and "DG-DC" in (final.findtext("details/line") or "")
    fk = key(fw)
    assert api(fw, fk, type="commit", action="all", cmd=cmd).get("code") == "12"


def test_export_running_config(fw: TestClient) -> None:
    k = key(fw)
    r = fw.get("/api/", params={"type": "export", "category": "configuration", "key": k})
    assert r.text.startswith("<config") and "pa-lab-01" in r.text
    assert api(fw, k, type="export", category="device-state").get("code") == "12"


# ------------------------------------------------------------------ REST
def test_rest_crud(panorama: TestClient) -> None:
    k = key(panorama)
    h = {"X-PAN-KEY": k}
    base = "/restapi/v11.1/Objects/Addresses"
    loc = {"location": "device-group", "device-group": "DG-DC"}
    assert panorama.get(base, params=loc).status_code == 401  # no key at all
    assert panorama.get(base, params=loc, headers=h).json()["result"]["@count"] == "0"
    shared = panorama.get(base, params={"location": "shared", "key": k}).json()  # key as param
    names = [e["@name"] for e in shared["result"]["entry"]]
    assert "web-srv-01" in names

    body = {"entry": {"@name": "api-obj", "ip-netmask": "10.1.1.1/32", "tag": {"member": ["prod"]}}}
    r = panorama.post(base, params={**loc, "name": "api-obj"}, json=body, headers=h)
    assert r.json()["@code"] == "20"
    assert (
        panorama.post(base, params={**loc, "name": "api-obj"}, json=body, headers=h).status_code
        == 409
    )
    got = panorama.get(base, params={**loc, "name": "api-obj"}, headers=h).json()["result"][
        "entry"
    ][0]
    assert got["ip-netmask"] == "10.1.1.1/32" and got["tag"] == {"member": ["prod"]}
    assert got["@device-group"] == "DG-DC"

    body["entry"]["ip-netmask"] = "10.1.1.2/32"
    assert (
        panorama.put(base, params={**loc, "name": "api-obj"}, json=body, headers=h).status_code
        == 200
    )
    assert (
        panorama.put(
            base, params={**loc, "name": "zz"}, json={"entry": {"@name": "zz"}}, headers=h
        ).status_code
        == 404
    )
    assert (
        panorama.post(
            base, params={**loc, "name": "a"}, json={"entry": {"@name": "b"}}, headers=h
        ).status_code
        == 400
    )
    assert panorama.delete(base, params={**loc, "name": "api-obj"}, headers=h).status_code == 200
    assert panorama.delete(base, params={**loc, "name": "api-obj"}, headers=h).status_code == 404
    assert panorama.delete(base, params=loc, headers=h).status_code == 400
    assert panorama.get(base, params={**loc, "name": "nope"}, headers=h).status_code == 404

    rules = panorama.get("/restapi/v11.1/Policies/SecurityPreRules", params=loc, headers=h).json()
    assert rules["result"]["entry"][0]["@name"] == "allow-web"
    assert rules["result"]["entry"][0]["application"] == {"member": ["ssl", "web-browsing"]}
    assert panorama.get("/restapi/v11.1/Objects/Nope", params=loc, headers=h).status_code == 404
    assert panorama.get(base, params={"location": "mars"}, headers=h).status_code == 400
    vs = panorama.get(base, params={"location": "vsys", "vsys": "vsys1"}, headers=h)
    assert vs.json()["result"]["@count"] == "0"


def test_rate_limit_fault_and_reset(fw: TestClient) -> None:
    fw.post("/_mock/faults", json={"name": "rate_limit", "count": 1})
    assert fw.get("/_mock/health").json()["faults"] == {"rate_limit": 1}
    r = fw.get("/api/", params={"type": "version"})
    assert r.status_code == 429 and r.headers["retry-after"] == "1"
    fw.post("/_mock/faults", json={"name": "server_error"})
    assert fw.get("/api/", params={"type": "version"}).status_code == 503
    fw.post("/_mock/faults", json={"name": "x", "count": 3})
    fw.post("/_mock/faults", json={"name": "x", "count": 0})
    assert fw.post("/_mock/reset").json() == {"status": "reset"}
    assert fw.get("/_mock/health").json()["faults"] == {}


# ------------------------------------------------------------------ xpath unit
def test_xpath_helpers() -> None:
    segs = xp.split("/config/devices/entry[@name='a/b']/vsys")
    assert segs[1] == xp.Segment("entry", "a/b")
    with pytest.raises(xp.XPathError):
        xp.split("/notconfig/x")
    with pytest.raises(xp.XPathError):
        xp.split("/config/bad seg")
    root = Element("config")
    with pytest.raises(xp.XPathError):
        xp.edit(root, "/config", Element("config"))
    assert xp.find_parent(root, []) == (None, root)
    assert xp.find_parent(root, xp.split("/config/a/b")) == (None, None)
    rt = xp.from_json(
        "entry", {"@name": "n", "@location": "shared", "x": {"y": "1"}, "list": [{"@name": "i"}]}
    )
    assert xp.to_json(rt) == {"x": {"y": "1"}, "list": [{"@name": "i"}]}
