"""Transports that run one *already-guarded* command and return text.

The guard is applied again inside every transport (defence in depth): even if a
caller forgets ``guard.enforce``, a transport can't send a non-read command.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from typing import Any, Protocol

from netauto_common.inventory import Device
from netauto_common.labguard import assert_lab_target
from netauto_common.secrets import get_secret

from .guard import enforce

NETMIKO_TYPES = {
    "ios": "cisco_ios",
    "iosxe": "cisco_xe",
    "nxos": "cisco_nxos",
    "eos": "arista_eos",
    "asa": "cisco_asa",
    "junos": "juniper_junos",
    "srlinux": "nokia_srl",
    "frr": "linux",
}


class Transport(Protocol):
    def run(self, device: Device, commands: list[str]) -> dict[str, str]: ...


def _connect(**kw: Any) -> Any:
    from netmiko import ConnectHandler

    return ConnectHandler(**kw)


class NetmikoTransport:
    """One SSH session per device, all commands sent over it."""

    def __init__(self, connect: Callable[..., Any] = _connect, read_timeout: int = 60) -> None:
        self.connect = connect
        self.read_timeout = read_timeout

    def run(self, device: Device, commands: list[str]) -> dict[str, str]:
        safe = [enforce(c) for c in commands]
        assert_lab_target(device.host)
        params: dict[str, Any] = {
            "device_type": NETMIKO_TYPES[device.platform],
            "host": device.host,
            "username": get_secret(device.username_env).reveal(),
            "password": get_secret(device.password_env).reveal(),
        }
        if device.port:
            params["port"] = device.port
        out: dict[str, str] = {}
        with self.connect(**params) as conn:
            for cmd in safe:
                out[cmd] = str(conn.send_command(cmd, read_timeout=self.read_timeout))
        return out


_CONTAINER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _docker_exec(container: str, argv: list[str]) -> str:
    docker = shutil.which("docker")
    if docker is None:
        raise RuntimeError("docker CLI not found")
    proc = (
        subprocess.run(  # noqa: S603 - fixed argv; the command is guarded, the container validated
            [docker, "exec", container, *argv],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    )
    if proc.returncode != 0:
        raise RuntimeError(f"docker exec {container}: {proc.stderr.strip()[:200]}")
    return proc.stdout


class VtyshTransport:
    """FRR containers: ``docker exec <container> vtysh -c '<command>'``."""

    def __init__(self, run: Callable[[str, list[str]], str] = _docker_exec) -> None:
        self._run = run

    def run(self, device: Device, commands: list[str]) -> dict[str, str]:
        container = str(device.data.get("container", ""))
        if not _CONTAINER.match(container):
            raise ValueError(f"{device.name}: data.container missing or invalid")
        return {c: self._run(container, ["vtysh", "-c", enforce(c)]) for c in commands}
