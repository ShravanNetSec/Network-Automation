from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from netauto_common import labguard
from netauto_common.backup import BackupIntegrityError, BackupStore
from netauto_common.cli import base_parser, policy_from_args
from netauto_common.diff import config_diff
from netauto_common.inventory import InventoryError, load_inventory
from netauto_common.logging import HumanFormatter, JsonFormatter, setup_logging
from netauto_common.reporting import render, write_report
from netauto_common.retry import TransientError, backoff_delays, retry
from netauto_common.secrets import Secret, SecretNotFoundError, get_secret

# ------------------------------------------------------------------ labguard


@pytest.mark.parametrize(
    "target",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.20.20.2",
        "192.168.1.1",
        "100.64.0.1",
        "192.0.2.10",
        "localhost",
        "mock-panos",
        "fw1.lab",
        "https://127.0.0.1:8443/api",
        "10.0.0.1:22",
        "[::1]:443",
        "fd00::1",
        "2001:db8::5",
    ],
)
def test_lab_targets_allowed(target: str) -> None:
    assert labguard.is_lab_target(target)
    labguard.assert_lab_target(target)


@pytest.mark.parametrize(
    "target", ["8.8.8.8", "panorama.corp.com", "https://1.1.1.1", "", "2606::1"]
)
def test_non_lab_targets_blocked(target: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(labguard.OVERRIDE_ENV, raising=False)
    assert not labguard.is_lab_target(target)
    with pytest.raises(labguard.NonLabTargetError):
        labguard.assert_lab_target(target)


def test_override_requires_exact_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(labguard.OVERRIDE_ENV, "yes")
    with pytest.raises(labguard.NonLabTargetError):
        labguard.assert_lab_target("8.8.8.8")
    monkeypatch.setenv(labguard.OVERRIDE_ENV, labguard.OVERRIDE_VALUE)
    labguard.assert_lab_target("8.8.8.8")


# ------------------------------------------------------------------ inventory

INV = """
defaults:
  username_env: LAB_USER
devices:
  - {name: fw1, host: 127.0.0.1, port: 8443, platform: panos, role: firewall, site: dc1, tags: [canary]}
  - {name: sw1, host: 172.20.20.11, platform: eos, role: access, site: dc1}
  - {name: sw2, host: 172.20.20.12, platform: eos, role: access, site: dc2}
"""


def _write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "inv.yml"
    p.write_text(text, encoding="utf-8")
    return p


def test_inventory_load_and_filter(tmp_path: Path) -> None:
    inv = load_inventory(_write(tmp_path, INV))
    assert len(inv) == 3
    assert inv.get("fw1").port == 8443
    assert [d.name for d in inv.filter(platform="eos", site="dc1")] == ["sw1"]
    assert [d.name for d in inv.filter(tag="canary")] == ["fw1"]
    assert [d.name for d in inv.filter(names=["sw2"])] == ["sw2"]
    assert [d.name for d in inv.filter(role="access")] == ["sw1", "sw2"]
    with pytest.raises(KeyError):
        inv.get("nope")


def test_inventory_rejects_non_lab_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(labguard.OVERRIDE_ENV, raising=False)
    bad = "devices:\n  - {name: x, host: 8.8.8.8, platform: ios}\n"
    with pytest.raises(ValueError, match="lab"):
        load_inventory(_write(tmp_path, bad))


def test_inventory_rejects_duplicates_and_garbage(tmp_path: Path) -> None:
    dup = "devices:\n  - {name: a, host: 10.0.0.1, platform: ios}\n  - {name: a, host: 10.0.0.2, platform: ios}\n"
    with pytest.raises(InventoryError, match="duplicate"):
        load_inventory(_write(tmp_path, dup))
    with pytest.raises(InventoryError):
        load_inventory(_write(tmp_path, "- just a list\n"))


def test_inventory_rejects_unknown_fields(tmp_path: Path) -> None:
    bad = "devices:\n  - {name: a, host: 10.0.0.1, platform: ios, password: hunter2}\n"
    with pytest.raises(ValueError):
        load_inventory(_write(tmp_path, bad))


# ------------------------------------------------------------------ diff


def test_diff_ignores_volatile_lines() -> None:
    a = "! Last configuration change at 10:00\nhostname r1\ninterface Gi1\n"
    b = "! Last configuration change at 11:00\nhostname r1\ninterface Gi1\n description up\n"
    res = config_diff(a, b)
    assert res.changed and res.added == 1 and res.removed == 0
    assert res.summary() == "+1 -0"
    assert "+ description up" in res.diff
    same = config_diff(a, a.replace("10:00", "12:00"))
    assert not same.changed and same.summary() == "no changes"


# ------------------------------------------------------------------ backup


def test_backup_save_verify_prune(tmp_path: Path) -> None:
    store = BackupStore(tmp_path, keep=2)
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    for i in range(3):
        store.save("fw/1", f"cfg {i}", now=t0 + timedelta(minutes=i))
    backups = store.list("fw/1")
    assert len(backups) == 2
    latest = store.latest("fw/1")
    assert latest.read() == "cfg 2"
    store.verify(latest)
    latest.path.write_text("tampered", encoding="utf-8")
    with pytest.raises(BackupIntegrityError):
        store.verify(latest)


def test_backup_rejects_empty_and_missing(tmp_path: Path) -> None:
    store = BackupStore(tmp_path)
    with pytest.raises(BackupIntegrityError):
        store.save("x", "   ")
    with pytest.raises(FileNotFoundError):
        store.latest("x")
    with pytest.raises(ValueError):
        BackupStore(tmp_path, keep=0)


# ------------------------------------------------------------------ retry


def test_retry_succeeds_after_transient_errors() -> None:
    sleeps: list[float] = []
    calls = {"n": 0}

    @retry(attempts=4, base=1, sleep=sleeps.append, jitter=False)
    def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise TransientError("429")
        return "ok"

    assert flaky() == "ok"
    assert sleeps == [1, 2]


def test_retry_gives_up_and_does_not_retry_other_errors() -> None:
    @retry(attempts=2, sleep=lambda _s: None)
    def always() -> None:
        raise TransientError("still down")

    with pytest.raises(TransientError):
        always()

    calls = {"n": 0}

    @retry(attempts=5, sleep=lambda _s: None)
    def auth() -> None:
        calls["n"] += 1
        raise PermissionError("bad key")

    with pytest.raises(PermissionError):
        auth()
    assert calls["n"] == 1


def test_backoff_caps_and_validates() -> None:
    assert backoff_delays(5, base=1, max_delay=3, jitter=False) == [1, 2, 3, 3]
    assert all(0 <= d <= 3 for d in backoff_delays(5, base=1, max_delay=3))
    with pytest.raises(ValueError):
        retry(attempts=0)


# ------------------------------------------------------------------ secrets


def test_secret_masking_and_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LAB_PASSWORD", "s3cret")
    s = get_secret("LAB_PASSWORD")
    assert s.reveal() == "s3cret" and "s3cret" not in repr(s) and "s3cret" not in str(s)
    assert s == Secret("s3cret") and hash(s) == hash(Secret("s3cret")) and bool(s)
    assert s != "s3cret"

    f = tmp_path / "token"
    f.write_text("from-file\n", encoding="utf-8")
    monkeypatch.delenv("API_TOKEN", raising=False)
    monkeypatch.setenv("API_TOKEN_FILE", str(f))
    assert get_secret("API_TOKEN").reveal() == "from-file"


def test_secret_missing_and_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NOPE", raising=False)
    monkeypatch.delenv("NOPE_FILE", raising=False)
    assert get_secret("NOPE", default="lab").reveal() == "lab"
    with pytest.raises(SecretNotFoundError):
        get_secret("NOPE", providers=[lambda _n: None])


# ------------------------------------------------------------------ logging


def _record(**extra: object) -> logging.LogRecord:
    r = logging.LogRecord("t", logging.INFO, __file__, 1, "hello %s", ("world",), None)
    for k, v in extra.items():
        setattr(r, k, v)
    return r


def test_json_logging_masks_secrets() -> None:
    out = json.loads(JsonFormatter().format(_record(device="fw1", api_key="abc", password="p")))
    assert out["msg"] == "hello world" and out["device"] == "fw1"
    assert out["api_key"] == "***" and out["password"] == "***"


def test_human_logging_and_setup() -> None:
    line = HumanFormatter().format(_record(device="fw1"))
    assert "hello world" in line and "device=fw1" in line
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        rec = logging.LogRecord("t", logging.ERROR, __file__, 1, "x", (), sys.exc_info())
    assert "boom" in HumanFormatter().format(rec)
    assert "boom" in JsonFormatter().format(rec)
    setup_logging("DEBUG", json_output=True)
    assert isinstance(logging.getLogger().handlers[0].formatter, JsonFormatter)
    setup_logging()


# ------------------------------------------------------------------ reporting / cli


def test_report_autoescapes_device_output(tmp_path: Path) -> None:
    ctx = {"title": "Health", "summary": {"devices": 1}, "rows": [{"dev": "<script>x</script>"}]}
    paths = write_report(tmp_path, "health", ctx)
    html = paths["html"].read_text(encoding="utf-8")
    assert "&lt;script&gt;" in html and "<script>x" not in html
    assert json.loads(paths["json"].read_text(encoding="utf-8"))["summary"]["devices"] == 1


def test_render_strict_undefined() -> None:
    from jinja2 import UndefinedError

    with pytest.raises(UndefinedError):
        render("report.html.j2", {})


def test_cli_defaults_to_dry_run() -> None:
    args = base_parser("t").parse_args([])
    pol = policy_from_args(args)
    assert pol.apply is False and pol.canary is True and pol.max_devices == 10
    args = base_parser("t").parse_args(["--apply", "--no-canary", "--max-devices", "3"])
    pol = policy_from_args(args)
    assert pol.apply is True and pol.canary is False and pol.max_devices == 3
    with pytest.raises(SystemExit):
        base_parser("t").parse_args(["--apply", "--dry-run"])
