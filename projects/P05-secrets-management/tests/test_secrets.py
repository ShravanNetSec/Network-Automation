from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from netauto_common.exit_codes import ExitCode
from netauto_common.inventory import Device
from netauto_common.safety import ChangePolicy, ChangeRunner, Status
from netauto_common.secrets import env_provider, get_secret
from netauto_mocks.panos import create_app
from p05_secrets import cli
from p05_secrets.audit import audit
from p05_secrets.rotate import PanosKeyRotation
from p05_secrets.vault import HvacKV2, MemoryKV2, SecretRef, VaultProvider, load_secret_map

PROJECT = Path(__file__).resolve().parents[1]
PATH = "netauto/panos/pa-lab-01"


# ------------------------------------------------------------------ fixtures
@pytest.fixture
def fw() -> tuple[Any, str]:
    """In-process PAN-OS mock + a valid key for its admin account."""
    app = create_app("firewall")
    key = (
        TestClient(app)
        .post("/api/", data={"type": "keygen", "user": "admin", "password": "admin"})
        .text
    )
    return app, re.search(r"<key>(.*)</key>", key).group(1)  # type: ignore[union-attr]


def device() -> Device:
    return Device(
        name="pa-lab-01", host="127.0.0.1", port=8443, platform="panos", data={"scheme": "http"}
    )


def kv_with(key: str, password: str = "admin") -> MemoryKV2:
    return MemoryKV2({PATH: {"username": "admin", "password": password, "api_key": key}})


def factory(app: Any) -> Any:
    return lambda base: TestClient(app, base_url=base)


# ------------------------------------------------------------------ vault provider
def test_memory_kv2_versions() -> None:
    kv = MemoryKV2()
    assert kv.write("a", {"x": 1}) == 1 and kv.write("a", {"x": 2}) == 2
    assert kv.read("a") == ({"x": 2}, 2) and kv.read("a", version=1) == ({"x": 1}, 1)
    with pytest.raises(KeyError):
        kv.read("missing")


def test_vault_provider_in_get_secret_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    smap = load_secret_map(PROJECT / "data" / "secret-map.yml")
    assert smap["PANOS_API_KEY"] == SecretRef(PATH, "api_key")
    vp = VaultProvider(kv_with("KEY-FROM-VAULT"), smap)
    monkeypatch.delenv("PANOS_API_KEY", raising=False)
    assert get_secret("PANOS_API_KEY", providers=[env_provider, vp]).reveal() == "KEY-FROM-VAULT"
    monkeypatch.setenv("PANOS_API_KEY", "from-env-wins")
    assert get_secret("PANOS_API_KEY", providers=[env_provider, vp]).reveal() == "from-env-wins"
    assert vp("NOT_MAPPED") is None
    assert vp("NETBOX_TOKEN") is None  # mapped, but path absent
    assert VaultProvider(MemoryKV2({PATH: {"username": "u"}}), smap)("PANOS_API_KEY") is None


def test_hvac_kv2_adapter_with_fake_client(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeKV:
        def read_secret_version(self, **kw: Any) -> dict[str, Any]:
            assert kw["mount_point"] == "secret" and kw["raise_on_deleted_version"] is True
            return {"data": {"data": {"api_key": "k"}, "metadata": {"version": kw["version"] or 3}}}

        def create_or_update_secret(self, **kw: Any) -> dict[str, Any]:
            return {"data": {"version": 4}}

    client = type(
        "C", (), {"secrets": type("S", (), {"kv": type("K", (), {"v2": FakeKV()})()})()}
    )()
    kv = HvacKV2(client)
    assert kv.read("p") == ({"api_key": "k"}, 3) and kv.read("p", 2)[1] == 2
    assert kv.write("p", {"a": 1}) == 4
    for var in ("VAULT_TOKEN", "VAULT_ROLE_ID", "VAULT_SECRET_ID"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("VAULT_ADDR", "http://127.0.0.1:8200")
    with pytest.raises(PermissionError, match="VAULT_TOKEN"):
        HvacKV2.from_env()
    monkeypatch.setenv("VAULT_ADDR", "https://vault.corp.example.com")
    monkeypatch.delenv("NETAUTO_ALLOW_NONLAB", raising=False)
    with pytest.raises(ValueError, match="lab"):
        HvacKV2.from_env()


# ------------------------------------------------------------------ rotation
def test_rotation_dry_run_then_apply(fw: tuple[Any, str]) -> None:
    app, key = fw
    kv = kv_with(key)
    t = PanosKeyRotation(device(), kv, PATH, factory(app))
    dry = ChangeRunner(ChangePolicy(max_devices=1)).run([t])
    assert dry.exit_code == ExitCode.CHANGES_PENDING and "v1 -> v2" in dry.results[0].diff
    assert len(kv.versions[PATH]) == 1  # dry-run wrote nothing

    t = PanosKeyRotation(device(), kv, PATH, factory(app))
    rep = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run([t])
    assert rep.exit_code == ExitCode.OK and rep.results[0].status == Status.APPLIED
    new, version = kv.read(PATH)
    assert version == 2 and new["api_key"] != key and new["username"] == "admin"
    assert kv.read(PATH, 1)[0]["api_key"] == key  # history kept


def test_rotation_rolls_back_when_new_key_is_rejected(fw: tuple[Any, str]) -> None:
    app, key = fw

    def breaking_factory(base: str) -> httpx.Client:
        inner = TestClient(app, base_url=base)

        def handler(req: httpx.Request) -> httpx.Response:
            r = inner.request(
                req.method, req.url.path, content=req.content, headers=dict(req.headers)
            )
            body = r.text.replace("<key>", "<key>CORRUPTED") if b"keygen" in req.content else r.text
            return httpx.Response(r.status_code, text=body)

        return httpx.Client(base_url=base, transport=httpx.MockTransport(handler))

    kv = kv_with(key)
    rep = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run(
        [PanosKeyRotation(device(), kv, PATH, breaking_factory)]
    )
    assert rep.exit_code == ExitCode.POSTCHECK_FAILED_ROLLED_BACK
    current, version = kv.read(PATH)
    assert version == 3 and current["api_key"] == key  # v1 restored as v3


@pytest.mark.parametrize(
    ("kv", "message"),
    [
        (MemoryKV2(), "vault read failed"),
        (MemoryKV2({PATH: {"api_key": "x"}}), "lacks"),
        (
            MemoryKV2({PATH: {"username": "admin", "password": "admin", "api_key": "stale"}}),
            "already invalid",
        ),
    ],
)
def test_rotation_prechecks(fw: tuple[Any, str], kv: MemoryKV2, message: str) -> None:
    app, _ = fw
    pre = PanosKeyRotation(device(), kv, PATH, factory(app)).precheck()
    assert not pre.ok and message in pre.message


def test_keygen_failure_rolls_back(fw: tuple[Any, str]) -> None:
    app, key = fw
    kv = kv_with(key, password="wrong")  # keygen with a stale password fails
    rep = ChangeRunner(ChangePolicy(apply=True, max_devices=1)).run(
        [PanosKeyRotation(device(), kv, PATH, factory(app))]
    )
    assert (
        rep.exit_code == ExitCode.CHANGE_FAILED_ROLLED_BACK
        and "keygen failed" in rep.results[0].message
    )
    assert kv.read(PATH)[0]["api_key"] == key


def test_rollback_with_no_backup_is_noop(fw: tuple[Any, str]) -> None:
    app, key = fw
    kv = kv_with(key)
    PanosKeyRotation(device(), kv, PATH, factory(app)).rollback("0")
    assert len(kv.versions[PATH]) == 1


# ------------------------------------------------------------------ audit
def test_audit_finds_every_rule(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("X=1\n")
    (tmp_path / "ok.env.example").write_text("X=\n")
    # built at runtime so this test file itself doesn't contain a PEM header
    (tmp_path / "id_rsa").write_text("-----BEGIN " + "OPENSSH PRIVATE KEY-----\nAAAA\n")
    gv = tmp_path / "group_vars" / "panos"
    gv.mkdir(parents=True)
    (gv / "vault.yml").write_text("vault_api_key: plaintext\n")
    (gv / "vars.yml").write_text(
        "panos_api_key: '{{ vault_api_key }}'\nadmin_password: hunter2\nlab_password_env: LAB_PASSWORD\n"
        "radius_secret: !vault |\n  $ANSIBLE_VAULT;1.1;AES256\nempty_token: ''\n"
    )
    (gv / "vault_ok.yml").write_text("$ANSIBLE_VAULT;1.1;AES256\n6162\n")
    compose = tmp_path / "compose"
    compose.mkdir()
    (compose / "vault.yml").write_text(
        "services:\n  vault:\n    image: hashicorp/vault\n"
    )  # not Ansible
    (tmp_path / ".gitignore").write_text("*.pyc\n")
    found = {(f.rule, f.path) for f in audit(tmp_path)}
    assert found == {
        ("env-file", ".env"),
        ("private-key", "id_rsa"),
        ("unencrypted-vault", "group_vars/panos/vault.yml"),
        ("plaintext-var", "group_vars/panos/vars.yml"),
        ("gitignore-env", ".gitignore"),
    }
    plain = [f for f in audit(tmp_path) if f.rule == "plaintext-var"]
    assert len(plain) == 1 and plain[0].line == 2 and "hunter2" not in plain[0].detail


def test_audit_respects_gitignore_in_git_repos(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text(".env\n*.env\n")
    (tmp_path / "local.env").write_text("SECRET=1\n")  # ignored → fine
    assert audit(tmp_path) == []
    (tmp_path / "group_vars").mkdir()
    (tmp_path / "group_vars" / "all.yml").write_text(
        "db_password: oops\n"
    )  # untracked, not ignored
    assert [f.rule for f in audit(tmp_path)] == ["plaintext-var"]


def test_audit_of_this_repository_has_no_high_findings() -> None:
    root = PROJECT.parents[1]
    high = [f for f in audit(root) if f.severity == "high"]
    assert high == [], high


# ------------------------------------------------------------------ CLI
def test_cli_get_rotate_audit(
    fw: tuple[Any, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app, key = fw
    kv = kv_with(key)
    smap = str(PROJECT / "data" / "secret-map.yml")
    inv = str(PROJECT / "inventory" / "lab.yml")
    monkeypatch.delenv("PANOS_API_KEY", raising=False)
    monkeypatch.delenv("PANOS_API_KEY_FILE", raising=False)
    assert cli.main(["--map", smap, "get", "PANOS_API_KEY"], kv_factory=lambda: kv) == 0
    out = capsys.readouterr().out
    assert "source=vault" in out and key not in out
    monkeypatch.setenv("PANOS_API_KEY", "x" * 7)
    assert cli.main(["--map", smap, "get", "PANOS_API_KEY"], kv_factory=lambda: kv) == 0
    assert "length=7 source=env" in capsys.readouterr().out

    def no_vault() -> MemoryKV2:
        raise PermissionError("no creds")

    assert cli.main(["--map", smap, "get", "NOPE"], kv_factory=no_vault) == 50

    args = ["--map", smap, "rotate", "--device", "pa-lab-01", "-i", inv]
    assert cli.main(args, kv_factory=lambda: kv, client_factory=factory(app)) == 2
    assert cli.main([*args, "--apply"], kv_factory=lambda: kv, client_factory=factory(app)) == 0
    assert kv.read(PATH)[1] == 2
    assert (
        cli.main(["--map", smap, "rotate", "--device", "ghost", "-i", inv], kv_factory=lambda: kv)
        == 50
    )

    (tmp_path / ".env").write_text("A=1\n")
    assert cli.main(["audit", str(tmp_path)]) == 1
    assert cli.main(["audit", str(PROJECT)]) == 0
