"""Portal API tests: offline, with the lab host faked like the CLI tests do."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from netlab import host, lifecycle
from netlab.portal.app import create_app, origin_allowed

INSPECT = {
    "two": [
        {
            "lab_name": "two",
            "name": "clab-two-r1",
            "state": "running",
            "status": "Up 2 minutes (healthy)",
            "ipv4_address": "172.30.9.11/24",
        },
        {
            "lab_name": "two",
            "name": "clab-two-r2",
            "state": "running",
            "status": "Up 5 seconds (health: starting)",
            "ipv4_address": "172.30.9.12/24",
        },
    ]
}

TWO = {
    "name": "two",
    "description": "two FRR routers",
    "mgmt_subnet": "172.30.9.0/24",
    "nodes": {
        "r1": {"device": "frr", "position": {"x": 10, "y": 20}},
        "r2": {"device": "frr", "position": {"x": 200, "y": 20}},
    },
    "links": [["r1:eth1", "r2:eth1"]],
}


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[list[str]]:
    calls: list[list[str]] = []
    monkeypatch.setenv(lifecycle.HOME_ENV, str(tmp_path))
    monkeypatch.setattr(host, "local_images", lambda: {"netauto-mocks:0.1.0"})
    monkeypatch.setattr(host, "available_memory_mb", lambda: 11 * 1024)

    def fake_run(cmd: list[str], **_: object) -> host.Result:
        calls.append(list(cmd))
        if "inspect" in cmd:
            return host.Result(0, json.dumps(INSPECT), "")
        return host.Result(0, "", "")

    def fake_stream(cmd: list[str], on_line: Any, **_: object) -> int:
        calls.append(list(cmd))
        on_line("INFO deploying")
        return 0

    monkeypatch.setattr(host, "run", fake_run)
    monkeypatch.setattr(host, "stream", fake_stream)
    return calls


@pytest.fixture
def client(fake: list[list[str]]) -> TestClient:
    return TestClient(create_app(allowed_hosts={"testserver"}))


def _wait(client: TestClient, job_id: str) -> dict[str, Any]:
    for _ in range(100):
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["done"]:
            return job
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_catalog_has_console_for_every_device(client: TestClient) -> None:
    devices = client.get("/api/catalog").json()["devices"]
    assert devices["frr"]["console"] == ["vtysh"]
    assert all(d["console"] for d in devices.values())


def test_labs_lists_builtin_profiles(client: TestClient) -> None:
    labs = {x["name"]: x for x in client.get("/api/labs").json()}
    assert labs["starter"]["builtin"] is True
    assert labs["security-edge"]["kvm"] == 1


def test_host_reports_ready_images(client: TestClient) -> None:
    h = client.get("/api/host").json()
    assert h["free_mb"] == 11 * 1024
    assert h["images"]["paloalto-panorama-mock"]["ready"] is True
    assert h["images"]["paloalto-pavm"]["ready"] is False
    assert h["images"]["frr"]["ready"] is True  # pulled on deploy


def test_save_design_round_trips(client: TestClient, tmp_path: Path) -> None:
    r = client.put("/api/designs/two", json=TWO)
    assert r.status_code == 200, r.text
    saved = yaml.safe_load((tmp_path / "designs" / "two.yml").read_text())
    assert saved["links"] == [["r1:eth1", "r2:eth1"]]
    assert saved["nodes"]["r1"]["position"] == {"x": 10, "y": 20}
    lab = client.get("/api/labs/two").json()
    assert lab["builtin"] is False and lab["nodes"]["r2"]["device"] == "frr"
    # the CLI deploys the saved file as-is
    assert lifecycle.find_lab("two")[0].name == "two"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"links": [["r1:eth1", "r1:eth2"]]}, "loops back"),
        ({"nodes": {"r1": {"device": "cisco-cat9kv"}, "r2": {"device": "frr"}}}, "planned"),
        ({"name": "Bad Name"}, "lab name"),
    ],
)
def test_save_design_rejects_bad_labs(
    client: TestClient, change: dict[str, Any], message: str
) -> None:
    body = {**TWO, **change}
    r = client.put(f"/api/designs/{body['name']}", json=body)
    assert r.status_code == 422
    assert message in r.json()["detail"]


def test_cannot_overwrite_builtin(client: TestClient) -> None:
    lab = client.get("/api/labs/starter").json()
    r = client.put("/api/designs/starter", json=lab)
    assert r.status_code == 409


def test_plan_reports_missing_vendor_images(client: TestClient) -> None:
    body = client.get("/api/labs/security-edge").json()
    p = client.post("/api/plan", json=body).json()
    assert p["budget"]["kvm_nodes"] == 1
    assert any(m["device"] == "paloalto-pavm" for m in p["missing_images"])


def test_deploy_runs_containerlab_job(client: TestClient, fake: list[list[str]]) -> None:
    client.put("/api/designs/two", json=TWO)
    r = client.post("/api/labs/two/deploy")
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["id"])
    assert job["ok"] is True and "INFO deploying" in job["log"]
    deploy = next(c for c in fake if c[2:4] == ["containerlab", "deploy"])
    assert deploy[1] == "CLAB_LABDIR_BASE=/var/lib/netlab"
    assert deploy[5].endswith("two.clab.yml")
    events = client.get(f"/api/jobs/{job['id']}/events").text
    assert "INFO deploying" in events and "event: done" in events


def test_deploy_blocks_missing_image(client: TestClient, fake: list[list[str]]) -> None:
    r = client.post("/api/labs/campus/deploy")
    assert r.status_code == 409 and "images not built" in r.json()["detail"]
    assert not any("deploy" in c for c in fake)


def test_status_parses_health(client: TestClient) -> None:
    client.put("/api/designs/two", json=TWO)
    client.post("/api/labs/two/deploy")
    time.sleep(0.1)
    nodes = client.get("/api/labs/two/status").json()["nodes"]
    assert nodes["r1"]["health"] == "healthy"
    assert nodes["r2"]["health"] == "starting"
    assert nodes["r1"]["mgmt_ip"] == "172.30.9.11"


def test_export_topology_and_inventory(client: TestClient) -> None:
    topo = yaml.safe_load(client.get("/api/labs/starter/export/topology").text)
    assert topo["name"] == "starter"
    inv = yaml.safe_load(client.get("/api/labs/starter/export/ansible").text)
    assert "all" in inv
    assert client.get("/api/labs/starter/export/passwords").status_code == 422


def test_foreign_origin_is_refused(fake: list[list[str]]) -> None:
    c = TestClient(create_app(allowed_hosts={"testserver"}))
    assert c.get("/api/catalog", headers={"Origin": "https://evil.example"}).status_code == 403
    other = TestClient(create_app(), base_url="http://rebind.example")
    assert other.get("/api/catalog").status_code == 403


@pytest.mark.parametrize(
    ("host_header", "origin", "ok"),
    [
        ("127.0.0.1:8080", None, True),
        ("localhost:8080", "http://localhost:8080", True),
        ("[::1]:8080", "http://[::1]:8080", True),
        ("127.0.0.1:8080", "http://evil.example", False),
        ("evil.example", None, False),
        ("127.0.0.1:8080", "null", False),
    ],
)
def test_origin_rules(host_header: str, origin: str | None, ok: bool) -> None:
    allowed = {"127.0.0.1", "localhost", "[::1]"}
    assert origin_allowed(host_header, origin, allowed) is ok


def test_console_argv_is_quoted_and_bounded() -> None:
    argv = host.console_argv("clab-two-r1", ["telnet", "127.0.0.1", "5000"], 9999, 1)
    inner = argv[argv.index("-qfec") + 1]
    assert inner == "stty rows 300 cols 20; exec docker exec -it clab-two-r1 telnet 127.0.0.1 5000"
    with pytest.raises(host.HostError):
        host.console_argv("clab-x; rm -rf /", ["sh"], 24, 80)


def test_parse_inspect_handles_bad_output() -> None:
    assert lifecycle.parse_inspect("x", "not json") == {}
    assert lifecycle.parse_inspect("x", "[]") == {}
    old = json.dumps({"containers": [{"name": "clab-x-a", "state": "exited", "status": "Exited"}]})
    assert lifecycle.parse_inspect("x", old)["a"].state == "exited"
