"""The read-only guard. Every row here is a real way people (or scripts) get it wrong."""

from __future__ import annotations

import pytest
from p04_bulk_runner.guard import CommandRefusedError, check, enforce

ALLOWED = [
    "show version",
    "sh ip int br",
    "show running-config | section ^interface",
    "show ip bgp summary | json",
    "show interfaces | include (up|down)",
    "show ip route | exclude 10.0.0.0|172.16.0.0|192.168.0.0",
    "show run | i hostname|domain | count",
    "show configuration | display set",
    "show log | last 50",
    "display current-configuration",
    "get system status",
    "info flat",
    "show ip bgp summary json",
    "SHOW VERSION",
]

REFUSED = [
    ("", "empty"),
    ("configure terminal", "not a read command"),
    ("conf t", "not a read command"),
    ("write memory", "not a read command"),
    ("reload", "not a read command"),
    ("clear counters", "not a read command"),
    ("show version ; reload", "chaining"),
    ("show version\nreload in 1", "chaining"),
    ("show clock && reload", "chaining"),
    ("show $(reload)", "chaining"),
    ("show running-config | redirect flash:leak.txt", "not an output filter"),
    ("show running-config | tee bootflash:x", "not an output filter"),
    ("show running-config | append flash:x", "not an output filter"),
    ("show interfaces | copy ftp://x", "not an output filter"),
    ("show ip route | bash rm -rf /", "not an output filter"),
    ("show ip route | include x|bash", "not an output filter"),  # shell word disguised as regex
    ("show ip route | include x|redirect", "not an output filter"),
    ("show ip route | include x|y z", "not an output filter"),  # continuation with spaces
    ("show ip route | unknownfilter", "not an output filter"),
    ("show debug", "state-changing keyword"),
    ("show system rollback", "state-changing keyword"),
    ("show tech-support", "heavy command"),
]


@pytest.mark.parametrize("cmd", ALLOWED)
def test_allowed(cmd: str) -> None:
    v = check(cmd)
    assert v.allowed, v.reason
    assert enforce(f"  {cmd}  ") == cmd.strip() or not cmd


@pytest.mark.parametrize(("cmd", "reason"), REFUSED)
def test_refused(cmd: str, reason: str) -> None:
    v = check(cmd)
    assert not v.allowed
    assert reason in v.reason, v.reason
    with pytest.raises(CommandRefusedError):
        enforce(cmd)


def test_heavy_needs_explicit_opt_in() -> None:
    assert check("show tech-support", allow_heavy=True).allowed
