"""Read-only config collectors, one per transport.

* :class:`NetmikoCollector`: SSH CLI for IOS/EOS/NX-OS/ASA/Junos/FRR/SR Linux.
* :class:`PanosCollector`: PAN-OS/Panorama XML API ``type=export&category=configuration``.

Both take their connection factory as a parameter, so tests inject fakes (no SSH, no
network) and the real factories are only used at runtime.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from typing import Any, Protocol

import httpx
from defusedxml.ElementTree import fromstring
from netauto_common.inventory import Device
from netauto_common.labguard import assert_lab_target
from netauto_common.retry import TransientError, retry
from netauto_common.secrets import get_secret

# platform -> (netmiko device_type, command). Every command is read-only.
NETMIKO_PLATFORMS: dict[str, tuple[str, str]] = {
    "ios": ("cisco_ios", "show running-config"),
    "iosxe": ("cisco_xe", "show running-config"),
    "nxos": ("cisco_nxos", "show running-config"),
    "eos": ("arista_eos", "show running-config"),
    "asa": ("cisco_asa", "show running-config"),
    "junos": ("juniper_junos", "show configuration | display set"),
    "srlinux": ("nokia_srl", "info flat"),
    "frr": ("linux", "vtysh -c 'show running-config'"),
}


class CollectError(RuntimeError):
    pass


class Collector(Protocol):
    def collect(self, device: Device) -> str: ...


def _default_connect(**kwargs: Any) -> Any:
    from netmiko import ConnectHandler  # lazy: optional dependency

    return ConnectHandler(**kwargs)


class NetmikoCollector:
    def __init__(
        self, connect: Callable[..., Any] = _default_connect, read_timeout: int = 120
    ) -> None:
        self.connect = connect
        self.read_timeout = read_timeout

    def collect(self, device: Device) -> str:
        if device.platform not in NETMIKO_PLATFORMS:
            raise CollectError(f"{device.name}: no CLI collector for platform {device.platform!r}")
        assert_lab_target(device.host)
        device_type, command = NETMIKO_PLATFORMS[device.platform]
        params: dict[str, Any] = {
            "device_type": device_type,
            "host": device.host,
            "username": get_secret(device.username_env).reveal(),
            "password": get_secret(device.password_env).reveal(),
            "fast_cli": False,
        }
        if device.port:
            params["port"] = device.port
        with self.connect(**params) as conn:
            if device_type in ("cisco_ios", "cisco_xe", "cisco_asa", "cisco_nxos", "arista_eos"):
                conn.enable()
            output = conn.send_command(command, read_timeout=self.read_timeout)
        text = str(output)
        if not text.strip():
            raise CollectError(f"{device.name}: empty output for {command!r}")
        return text


class PanosCollector:
    """Exports the running config via the XML API. The API key comes from ``PANOS_API_KEY``
    (or ``device.data['api_key_env']``)."""

    def __init__(
        self,
        client_factory: Callable[[str, bool | str], httpx.Client] | None = None,
        verify: bool | str = True,
    ) -> None:
        self.client_factory = client_factory or (
            lambda base, v: httpx.Client(base_url=base, verify=v, timeout=60)
        )
        self.verify = verify

    @retry(attempts=3, base=1.0, retry_on=(TransientError,))
    def collect(self, device: Device) -> str:
        assert_lab_target(device.host)
        scheme = device.data.get("scheme", "https")
        port = f":{device.port}" if device.port else ""
        key = get_secret(device.data.get("api_key_env", "PANOS_API_KEY")).reveal()
        with self.client_factory(f"{scheme}://{device.host}{port}", self.verify) as client:
            r = client.post(
                "/api/",
                data={"type": "export", "category": "configuration"},
                headers={"X-PAN-KEY": key},
            )
        if r.status_code in (429, 502, 503, 504):
            raise TransientError(f"{device.name}: HTTP {r.status_code}")
        if r.status_code != 200:
            raise CollectError(f"{device.name}: HTTP {r.status_code}")
        root = fromstring(r.text)  # also proves it is well-formed XML
        if root.tag == "response" and root.get("status") == "error":
            raise CollectError(f"{device.name}: PAN-OS error {root.get('code')}")
        if root.tag != "config":
            raise CollectError(f"{device.name}: unexpected export root <{root.tag}>")
        return r.text


def _docker_exec(container: str, argv: list[str]) -> str:
    docker = shutil.which("docker")
    if docker is None:
        raise CollectError("docker CLI not found")
    proc = subprocess.run(  # noqa: S603 - fixed argv, container name validated below
        [docker, "exec", container, *argv], capture_output=True, text=True, timeout=60, check=False
    )
    if proc.returncode != 0:
        raise CollectError(f"docker exec {container}: {proc.stderr.strip()[:200]}")
    return proc.stdout


class FrrCollector:
    """FRR containers (containerlab) usually have no sshd. If the inventory sets
    ``data.container`` (e.g. ``clab-core-r1``), read the config with
    ``docker exec <container> vtysh -c 'show running-config'``. Otherwise fall back to SSH."""

    _NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")

    def __init__(
        self, ssh: Collector | None = None, run: Callable[[str, list[str]], str] = _docker_exec
    ) -> None:
        self.ssh = ssh or NetmikoCollector()
        self.run = run

    def collect(self, device: Device) -> str:
        container = device.data.get("container")
        if not container:
            return self.ssh.collect(device)
        if not self._NAME.match(str(container)):
            raise CollectError(f"{device.name}: invalid container name {container!r}")
        text = self.run(str(container), ["vtysh", "-c", "show running-config"])
        if not text.strip():
            raise CollectError(f"{device.name}: empty output from vtysh")
        return text


def default_collectors() -> dict[str, Collector]:
    cli = NetmikoCollector()
    collectors: dict[str, Collector] = {p: cli for p in NETMIKO_PLATFORMS}
    collectors["frr"] = FrrCollector(ssh=cli)
    collectors["panos"] = collectors["panorama"] = PanosCollector()
    return collectors
