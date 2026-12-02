from __future__ import annotations

from fastapi.testclient import TestClient
from netauto_mocks import ise, nsx, servicenow
from netauto_mocks.__main__ import build

# ------------------------------------------------------------------ ISE


def test_ise_requires_basic_auth() -> None:
    c = TestClient(ise.create_app())
    assert c.get("/ers/config/networkdevice").status_code == 401
    assert c.get("/ers/config/networkdevice", auth=("admin", "bad")).status_code == 401
    assert (
        c.get("/ers/config/networkdevice", headers={"Authorization": "Basic !!!"}).status_code
        == 401
    )


def test_ise_list_filter_paging(ise_client: TestClient) -> None:
    r = ise_client.get("/ers/config/networkdevice").json()["SearchResult"]
    assert r["total"] == 2 and r["resources"][0]["link"]["href"].endswith(r["resources"][0]["id"])
    r = ise_client.get("/ers/config/endpointgroup", params={"filter": "name.EQ.workstation"}).json()
    assert r["SearchResult"]["total"] == 1
    r = ise_client.get(
        "/ers/config/endpointgroup", params={"filter": "description.CONTAINS.mab"}
    ).json()
    assert r["SearchResult"]["resources"][0]["name"] == "IOT-Cameras"
    r = ise_client.get("/ers/config/endpointgroup", params={"filter": "name.STARTSW.Blo"}).json()
    assert r["SearchResult"]["total"] == 1
    r = ise_client.get("/ers/config/endpointgroup", params={"filter": "garbage"}).json()
    assert r["SearchResult"]["total"] == 0
    r = ise_client.get("/ers/config/endpointgroup", params={"filter": "name.NEQ.x"}).json()
    assert r["SearchResult"]["total"] == 0
    page1 = ise_client.get("/ers/config/endpointgroup", params={"size": 2}).json()["SearchResult"]
    assert len(page1["resources"]) == 2 and "page=2" in page1["nextPage"]["href"]
    assert ise_client.get("/ers/config/nope").status_code == 404


def test_ise_crud(ise_client: TestClient) -> None:
    body = {
        "NetworkDevice": {
            "name": "sw-new",
            "NetworkDeviceIPList": [{"ipaddress": "10.20.0.99", "mask": 32}],
        }
    }
    r = ise_client.post("/ers/config/networkdevice", json=body)
    assert r.status_code == 201 and r.content == b""
    rid = r.headers["location"].rsplit("/", 1)[-1]
    dup = ise_client.post("/ers/config/networkdevice", json=body)
    assert (
        dup.status_code == 400
        and "already exists" in dup.json()["ERSResponse"]["messages"][0]["title"]
    )
    assert ise_client.post("/ers/config/networkdevice", json={"wrong": {}}).status_code == 400
    assert ise_client.post("/ers/config/nope", json={}).status_code == 404

    got = ise_client.get(f"/ers/config/networkdevice/{rid}").json()["NetworkDevice"]
    assert got["name"] == "sw-new"
    assert (
        ise_client.get("/ers/config/networkdevice/name/sw-new").json()["NetworkDevice"]["id"] == rid
    )
    assert ise_client.get("/ers/config/networkdevice/name/zzz").status_code == 404
    assert ise_client.get("/ers/config/nope/name/zzz").status_code == 404
    assert ise_client.get("/ers/config/networkdevice/bad-id").status_code == 404

    upd = ise_client.put(
        f"/ers/config/networkdevice/{rid}", json={"NetworkDevice": {"description": "x"}}
    )
    assert upd.json()["UpdatedFieldsList"]["updatedField"][0]["field"] == "description"
    assert ise_client.put(f"/ers/config/networkdevice/{rid}", json={"x": 1}).status_code == 400
    assert ise_client.put("/ers/config/networkdevice/bad", json={}).status_code == 404
    assert ise_client.delete(f"/ers/config/networkdevice/{rid}").status_code == 204
    assert ise_client.delete(f"/ers/config/networkdevice/{rid}").status_code == 404


def _anc(mac: str, policy: str | None = None) -> dict[str, object]:
    data = [{"name": "macAddress", "value": mac}]
    if policy:
        data.append({"name": "policyName", "value": policy})
    return {"OperationAdditionalData": {"additionalData": data}}


def test_ise_anc_apply_and_clear(ise_client: TestClient) -> None:
    assert (
        ise_client.put(
            "/ers/config/ancendpoint/apply", json=_anc("00:50:56:aa:bb:01", "QUARANTINE")
        ).status_code
        == 204
    )
    eps = ise_client.get("/ers/config/ancendpoint").json()["SearchResult"]
    assert eps["total"] == 1 and eps["resources"][0]["name"] == "00:50:56:AA:BB:01"
    assert (
        ise_client.put(
            "/ers/config/ancendpoint/apply", json=_anc("00:50:56:AA:BB:01", "NOPE")
        ).status_code
        == 400
    )
    assert ise_client.put("/ers/config/ancendpoint/apply", json=_anc("")).status_code == 400
    assert (
        ise_client.put("/ers/config/ancendpoint/clear", json=_anc("00:50:56:AA:BB:01")).status_code
        == 204
    )
    assert (
        ise_client.put("/ers/config/ancendpoint/clear", json=_anc("00:50:56:AA:BB:01")).status_code
        == 404
    )
    # non-action ids fall through to normal update
    assert ise_client.put("/ers/config/ancendpoint/some-id", json={}).status_code == 404


# ------------------------------------------------------------------ NSX
G = "/policy/api/v1/infra/domains/default/groups"


def test_nsx_auth_and_list(nsx_client: TestClient) -> None:
    assert TestClient(nsx.create_app()).get(G).status_code == 403
    r = nsx_client.get(G).json()
    assert r["result_count"] == 3 and r["results"][0]["id"] == "app-tier"
    assert nsx_client.get(f"{G}/web-tier").json()["resource_type"] == "Group"
    assert nsx_client.get(f"{G}/ghost").status_code == 404
    assert nsx_client.get("/policy/api/v1/infra/nothing-here").status_code == 404
    svc = nsx_client.get("/policy/api/v1/infra/services").json()
    assert svc["results"][0]["id"] == "HTTPS"


def test_nsx_patch_put_revision_and_delete_protection(nsx_client: TestClient) -> None:
    body = {"display_name": "db-tier", "expression": []}
    assert nsx_client.patch(f"{G}/db-tier", json=body).status_code == 200
    obj = nsx_client.get(f"{G}/db-tier").json()
    assert obj["_revision"] == 0 and obj["path"].endswith("/db-tier")
    nsx_client.patch(f"{G}/db-tier", json={"description": "merged"})
    obj = nsx_client.get(f"{G}/db-tier").json()
    assert (
        obj["_revision"] == 1
        and obj["display_name"] == "db-tier"
        and obj["description"] == "merged"
    )

    stale = nsx_client.put(f"{G}/db-tier", json={"display_name": "x", "_revision": 0})
    assert stale.status_code == 412 and stale.json()["error_code"] == 604
    ok = nsx_client.put(f"{G}/db-tier", json={"display_name": "x", "_revision": 1})
    assert ok.status_code == 200 and ok.json()["_revision"] == 2 and "description" not in ok.json()

    ref = nsx_client.delete(f"{G}/web-tier")
    assert ref.status_code == 400 and ref.json()["error_code"] == 500030
    assert nsx_client.delete(f"{G}/orphan-group").status_code == 200
    assert nsx_client.delete(f"{G}/orphan-group").status_code == 200  # idempotent
    assert nsx_client.patch(G, json={}).status_code == 400

    pol = "/policy/api/v1/infra/domains/default/security-policies/app-3tier"
    rules = nsx_client.get(f"{pol}/rules").json()
    assert rules["results"][0]["action"] == "ALLOW"
    assert nsx_client.delete(pol).status_code == 200  # cascades to rules
    assert nsx_client.get(f"{pol}/rules").json()["result_count"] == 0
    assert nsx_client.delete(f"{G}/web-tier").status_code == 200  # no longer referenced

    st = nsx_client.get(
        "/policy/api/v1/infra/realized-state/status",
        params={"intent_path": "/infra/domains/default/groups/db-tier"},
    )
    assert st.json()["consolidated_status"]["consolidated_status"] == "SUCCESS"
    assert (
        nsx_client.get(
            "/policy/api/v1/infra/realized-state/status", params={"intent_path": "/x"}
        ).status_code
        == 404
    )


# ------------------------------------------------------------------ ServiceNow
T = "/api/now/table/change_request"


def test_snow_query_create_update(snow: TestClient) -> None:
    assert TestClient(servicenow.create_app()).get(T).status_code == 401
    r = snow.get(T, params={"sysparm_query": "assignment_group=netsec^state=-2"})
    assert [x["number"] for x in r.json()["result"]] == ["CHG0001001"]
    r = snow.get(T, params={"sysparm_query": "state!=-2^short_descriptionLIKEtemp"})
    assert [x["number"] for x in r.json()["result"]] == ["CHG0001002"]
    r = snow.get(T, params={"sysparm_query": "ORDERBYDESCnumber", "sysparm_limit": 1})
    assert r.json()["result"][0]["number"] == "CHG0001002" and r.headers["x-total-count"] == "2"
    r = snow.get(T, params={"sysparm_query": "ORDERBYnumber"})
    assert r.json()["result"][0]["number"] == "CHG0001001"

    new = snow.post(T, json={"short_description": "new rule"})
    assert new.status_code == 201
    rec = new.json()["result"]
    assert rec["number"].startswith("CHG") and rec["state"] == "-5"
    upd = snow.patch(f"{T}/{rec['sys_id']}", json={"state": "3", "number": "HACK"})
    assert upd.json()["result"]["state"] == "3" and upd.json()["result"]["number"] == rec["number"]
    assert snow.get(f"{T}/{rec['sys_id']}").json()["result"]["state"] == "3"
    assert snow.get(f"{T}/nope").status_code == 404
    assert snow.patch(f"{T}/nope", json={}).status_code == 404
    assert snow.post(T, json=[1, 2]).status_code == 400
    inc = snow.post("/api/now/table/incident", json={"short_description": "x"}).json()["result"]
    assert inc["number"].startswith("INC") and inc["state"] == "1"
    other = snow.post("/api/now/table/u_custom", json={}).json()["result"]
    assert other["number"].startswith("REC")


def test_build_all_mocks() -> None:
    for name in ("panos", "panorama", "ise", "nsx", "servicenow"):
        assert TestClient(build(name)).get("/_mock/health").json()["status"] == "ok"
