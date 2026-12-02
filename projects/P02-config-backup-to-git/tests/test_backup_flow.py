"""Collectors, Git repo and the end-to-end run (fake SSH, in-process mock PAN-OS)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from netauto_common.inventory import Device, Inventory
from netauto_mocks.panos import create_app
from p02_config_backup import cli
from p02_config_backup.collectors import CollectError, NetmikoCollector, PanosCollector
from p02_config_backup.gitrepo import BackupRepo
from p02_config_backup.runner import alert_text, run_backup, send_alert, write_run_report

from .conftest import fixture


# ------------------------------------------------------------------ fakes
class FakeConn:
    def __init__(self, outputs: dict[str, str], seen: list[dict[str, Any]], **params: Any) -> None:
        self.outputs, self.params = outputs, params
        seen.append(params)
        self.enabled = False

    def __enter__(self) -> FakeConn:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def enable(self) -> None:
        self.enabled = True

    def send_command(self, cmd: str, read_timeout: int = 0) -> str:
        if self.params["host"] == "10.9.9.9":
            raise TimeoutError("ssh timed out")
        return self.outputs.get(self.params["host"], "")


def fake_cli(outputs: dict[str, str], seen: list[dict[str, Any]]) -> NetmikoCollector:
    return NetmikoCollector(connect=lambda **p: FakeConn(outputs, seen, **p))


@pytest.fixture
def mock_fw(monkeypatch: pytest.MonkeyPatch) -> PanosCollector:
    """PanosCollector wired to the in-process PAN-OS mock (same HTTP calls as a real FW)."""
    app = create_app("firewall")
    tc = TestClient(app)
    key = tc.post("/api/", data={"type": "keygen", "user": "admin", "password": "admin"}).text
    monkeypatch.setenv("PANOS_API_KEY", key.split("<key>")[1].split("</key>")[0])
    return PanosCollector(client_factory=lambda base, verify: TestClient(app, base_url=base))


def dev(name: str, host: str, platform: str, **kw: Any) -> Device:
    return Device(name=name, host=host, platform=platform, site="lab-dc1", **kw)  # type: ignore[arg-type]


# ------------------------------------------------------------------ collectors
def test_netmiko_collector_uses_right_driver_and_secrets() -> None:
    seen: list[dict[str, Any]] = []
    c = fake_cli({"172.20.20.11": fixture("eos.cfg")}, seen)
    out = c.collect(dev("leaf1", "172.20.20.11", "eos", port=2222))
    assert "hostname leaf1" in out
    assert seen[0]["device_type"] == "arista_eos" and seen[0]["port"] == 2222
    assert seen[0]["password"] == "lab-only"


def test_netmiko_collector_rejects_unknown_platform_and_empty_output() -> None:
    c = fake_cli({}, [])
    with pytest.raises(CollectError, match="no CLI collector"):
        c.collect(dev("fw", "10.0.0.1", "panos"))
    with pytest.raises(CollectError, match="empty output"):
        c.collect(dev("r1", "172.20.20.21", "frr"))


def test_panos_collector_exports_from_mock(mock_fw: PanosCollector) -> None:
    out = mock_fw.collect(
        dev("pa-lab-01", "127.0.0.1", "panos", port=8443, data={"scheme": "http"})
    )
    assert out.startswith("<config") and "pa-lab-01" in out


def test_panos_collector_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PANOS_API_KEY", "bad")

    def make(status: int, body: str) -> PanosCollector:
        transport = httpx.MockTransport(lambda req: httpx.Response(status, text=body))
        return PanosCollector(
            client_factory=lambda base, v: httpx.Client(base_url=base, transport=transport)
        )

    d = dev("fw", "127.0.0.1", "panos")
    with pytest.raises(CollectError, match="HTTP 403"):
        make(403, "<response status='error' code='403'/>").collect(d)
    with pytest.raises(CollectError, match="PAN-OS error 12"):
        make(200, "<response status='error' code='12'/>").collect(d)
    with pytest.raises(CollectError, match="unexpected export root"):
        make(200, "<html/>").collect(d)
    retried = make(503, "busy")
    retried.collect.__wrapped__  # the retry decorator wraps collect  # noqa: B018
    with pytest.raises(Exception, match="HTTP 503"):
        retried.collect(d)


def test_frr_collector_docker_exec_and_ssh_fallback() -> None:
    from p02_config_backup.collectors import FrrCollector

    calls: list[tuple[str, list[str]]] = []

    def run(container: str, argv: list[str]) -> str:
        calls.append((container, argv))
        return "frr version 10.2\nhostname r1\n" if container == "clab-core-r1" else ""

    seen: list[dict[str, Any]] = []
    c = FrrCollector(ssh=fake_cli({"172.20.20.22": "hostname r2\n"}, seen), run=run)
    assert "hostname r1" in c.collect(
        dev("r1", "172.20.20.21", "frr", data={"container": "clab-core-r1"})
    )
    assert calls == [("clab-core-r1", ["vtysh", "-c", "show running-config"])]
    assert "hostname r2" in c.collect(dev("r2", "172.20.20.22", "frr"))  # no container -> SSH
    with pytest.raises(CollectError, match="invalid container name"):
        c.collect(dev("x", "172.20.20.23", "frr", data={"container": "bad name; rm -rf /"}))
    with pytest.raises(CollectError, match="empty output"):
        c.collect(dev("y", "172.20.20.24", "frr", data={"container": "clab-core-r9"}))


def test_docker_exec_helper_reports_missing_container() -> None:
    import shutil as _sh

    from p02_config_backup.collectors import _docker_exec

    if _sh.which("docker") is None:
        pytest.skip("docker CLI not installed")
    with pytest.raises(CollectError, match="docker exec"):
        _docker_exec("netauto-no-such-container", ["true"])


# ------------------------------------------------------------------ git repo
def test_repo_commits_only_real_changes(tmp_path: Path) -> None:
    repo = BackupRepo(tmp_path / "bk")
    c1 = repo.stage("lab-dc1", "leaf1", "eos", "hostname leaf1\n")
    first = repo.commit([c1], "run1")
    assert c1.status == "new" and first.sha
    again = repo.commit([repo.stage("lab-dc1", "leaf1", "eos", "hostname leaf1\n")], "run2")
    assert again.sha is None and again.changes[0].status == "unchanged"
    c3 = repo.stage("lab-dc1", "leaf1", "eos", "hostname leaf1\nvlan 10\n")
    third = repo.commit([c3], "run3")
    assert c3.status == "changed" and c3.diff and c3.diff.summary() == "+1 -0"
    log = repo.history("lab-dc1/leaf1.cfg")
    assert len(log) == 2 and "run3" in log[0]
    commit = repo.repo.head.commit
    assert commit.author.email == "netauto-backup@example.invalid"
    assert "leaf1 (changed) +1 -0" in commit.message
    assert BackupRepo(tmp_path / "bk").repo.head.commit.hexsha == third.sha  # reopen existing


def test_repo_author_validation(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Name <email>"):
        BackupRepo(tmp_path / "x", author="no-email")


# ------------------------------------------------------------------ end to end
def test_run_backup_end_to_end(tmp_path: Path, mock_fw: PanosCollector) -> None:
    seen: list[dict[str, Any]] = []
    cli_c = fake_cli({"172.20.20.11": fixture("eos.cfg"), "172.20.20.21": fixture("ios.cfg")}, seen)
    collectors = {"eos": cli_c, "frr": cli_c, "panos": mock_fw}
    inv = Inventory(
        devices=[
            dev("leaf1", "172.20.20.11", "eos"),
            dev("r1", "172.20.20.21", "frr"),
            dev("pa-lab-01", "127.0.0.1", "panos", port=8443, data={"scheme": "http"}),
            dev("dead-sw", "10.9.9.9", "eos"),
            dev("odd", "10.9.9.10", "junos"),
        ]
    )
    repo = BackupRepo(tmp_path / "bk")
    result = run_backup(inv, repo, collectors, workers=3, run_id="R1")
    assert result.exit_code == 1  # two failures, three saved
    assert set(result.failures) == {"dead-sw", "odd"}
    assert "TimeoutError" in result.failures["dead-sw"] and "no collector" in result.failures["odd"]
    saved = {c.device: c.status for c in result.commit.changes}
    assert saved == {"leaf1": "new", "pa-lab-01": "new", "r1": "new"}
    text = (tmp_path / "bk" / "lab-dc1" / "leaf1.cfg").read_text(encoding="utf-8")
    assert "FAKE-" not in text and "[removed]" in text
    assert (tmp_path / "bk" / "lab-dc1" / "pa-lab-01.xml").exists()

    good = inv.filter(names=["leaf1", "r1", "pa-lab-01"])
    second = run_backup(good, repo, collectors, run_id="R2")
    assert second.exit_code == 0 and second.commit.sha is None  # idempotent: no new commit
    assert alert_text(second) is None

    paths = write_run_report(result, tmp_path / "rep")
    assert json.loads(paths["json"].read_text())["summary"]["devices_failed"] == 2
    msg = alert_text(result)
    assert msg and "dead-sw: FAILED" in msg and "leaf1: new" in msg


def test_send_alert_posts_text() -> None:
    got: list[httpx.Request] = []
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: got.append(r) or httpx.Response(200))
    )
    assert send_alert("hello", "https://hooks.example.invalid/x", client) == 200
    assert json.loads(got[0].content) == {"text": "hello"}


def test_cli_run_and_history(
    tmp_path: Path,
    mock_fw: PanosCollector,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inv = tmp_path / "inv.yml"
    inv.write_text(
        "devices:\n"
        "  - {name: pa-lab-01, host: 127.0.0.1, port: 8443, platform: panos, site: lab-dc1, data: {scheme: http}}\n"
        "  - {name: leaf1, host: 172.20.20.11, platform: eos, site: lab-dc1}\n",
        encoding="utf-8",
    )
    collectors = {"panos": mock_fw}
    repo = str(tmp_path / "bk")
    monkeypatch.setenv("NETAUTO_WEBHOOK_URL", "")
    code = cli.main(
        [
            "run",
            "-i",
            str(inv),
            "--repo",
            repo,
            "--limit",
            "pa-lab-01",
            "--report",
            str(tmp_path / "rep"),
            "--alert",
        ],
        collectors=collectors,
    )
    out = capsys.readouterr().out
    assert code == 2 and "[new      ] pa-lab-01" in out and "message would be" in out
    assert (
        cli.main(
            ["run", "-i", str(inv), "--repo", repo, "--limit", "pa-lab-01"], collectors=collectors
        )
        == 0
    )
    assert (
        cli.main(["history", "--repo", repo, "--device", "pa-lab-01", "--platform", "panos"]) == 0
    )
    assert "backup" in capsys.readouterr().out
    assert cli.main(["run", "-i", str(tmp_path / "missing.yml"), "--repo", repo]) == 50
