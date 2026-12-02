"""Neighbour sources. Each returns a list of :class:`Neighbor` for one device.

* :class:`CliSource`: Netmiko + ntc-templates: ``show cdp neighbors detail`` (IOS/NX-OS)
  and ``show lldp neighbors detail`` (IOS/NX-OS/EOS).
* :class:`NapalmSource`: ``get_lldp_neighbors_detail()`` (any NAPALM driver).
* :class:`LldpctlSource`: ``lldpcli -f json show neighbors details`` on Linux hosts and
  containers running lldpd (via ``docker exec``).

Only fixed, read-only commands are sent.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar, Protocol

from netauto_common.inventory import Device
from netauto_common.labguard import assert_lab_target
from netauto_common.secrets import get_secret


@dataclass(frozen=True)
class Neighbor:
    local_device: str
    local_intf: str
    remote_device: str
    remote_intf: str
    remote_mgmt_ip: str = ""
    remote_platform: str = ""
    protocol: str = "lldp"


class NeighborSource(Protocol):
    def neighbors(self, device: Device) -> list[Neighbor]: ...


def short_name(system_name: str) -> str:
    """'leaf1.lab.example' -> 'leaf1'; 'SW1(FOC123)' (NX-OS CDP) -> 'SW1'."""
    name = re.sub(r"\(.*\)$", "", system_name.strip())
    return name.split(".")[0] if not re.match(r"^\d+\.\d+\.\d+\.\d+$", name) else name


# --------------------------------------------------------------------- CLI (ntc-templates)
CLI_COMMANDS = {
    "ios": [("cdp", "show cdp neighbors detail"), ("lldp", "show lldp neighbors detail")],
    "iosxe": [("cdp", "show cdp neighbors detail"), ("lldp", "show lldp neighbors detail")],
    "nxos": [("cdp", "show cdp neighbors detail"), ("lldp", "show lldp neighbors detail")],
    "eos": [("lldp", "show lldp neighbors detail")],
}
NETMIKO = {"ios": "cisco_ios", "iosxe": "cisco_xe", "nxos": "cisco_nxos", "eos": "arista_eos"}


def from_ntc_rows(local: str, protocol: str, rows: list[dict[str, Any]]) -> list[Neighbor]:
    """Map ntc-templates rows (field names differ per template/version) to Neighbors."""
    out = []
    for r in rows:
        remote = r.get("neighbor_name") or r.get("neighbor") or r.get("destination_host") or ""
        rintf = (
            r.get("neighbor_interface") or r.get("neighbor_port_id") or r.get("remote_port") or ""
        )
        lintf = r.get("local_interface") or r.get("local_port") or ""
        if not (remote and lintf):
            continue
        out.append(
            Neighbor(
                local,
                lintf,
                short_name(remote),
                rintf,
                r.get("mgmt_address") or r.get("management_ip") or "",
                (r.get("platform") or "").strip(),
                protocol,
            )
        )
    return out


def _connect(**kw: Any) -> Any:
    from netmiko import ConnectHandler

    return ConnectHandler(**kw)


class CliSource:
    def __init__(self, connect: Callable[..., Any] = _connect) -> None:
        self.connect = connect

    def neighbors(self, device: Device) -> list[Neighbor]:
        cmds = CLI_COMMANDS.get(device.platform)
        if not cmds:
            raise ValueError(f"{device.name}: no CLI neighbour commands for {device.platform!r}")
        assert_lab_target(device.host)
        params: dict[str, Any] = {
            "device_type": NETMIKO[device.platform],
            "host": device.host,
            "username": get_secret(device.username_env).reveal(),
            "password": get_secret(device.password_env).reveal(),
        }
        if device.port:
            params["port"] = device.port
        found: list[Neighbor] = []
        with self.connect(**params) as conn:
            for proto, cmd in cmds:
                rows = conn.send_command(cmd, use_textfsm=True)
                if isinstance(
                    rows, list
                ):  # Netmiko returns the raw string when no template matched
                    found += from_ntc_rows(device.name, proto, rows)
        return found


# --------------------------------------------------------------------- NAPALM
def from_napalm_lldp(local: str, detail: dict[str, list[dict[str, Any]]]) -> list[Neighbor]:
    out = []
    for lintf, entries in detail.items():
        for e in entries:
            remote = e.get("remote_system_name") or e.get("remote_chassis_id") or ""
            if remote:
                out.append(
                    Neighbor(
                        local,
                        lintf,
                        short_name(remote),
                        e.get("remote_port", ""),
                        "",
                        (e.get("remote_system_description") or "")[:60],
                        "lldp",
                    )
                )
    return out


class NapalmSource:
    DRIVERS: ClassVar[dict[str, str]] = {
        "eos": "eos",
        "ios": "ios",
        "iosxe": "ios",
        "nxos": "nxos_ssh",
        "junos": "junos",
    }

    def __init__(self, driver_factory: Callable[[str], Any] | None = None) -> None:
        if driver_factory is None:
            from napalm import get_network_driver

            driver_factory = get_network_driver
        self.driver_factory = driver_factory

    def neighbors(self, device: Device) -> list[Neighbor]:
        assert_lab_target(device.host)
        drv = self.driver_factory(self.DRIVERS[device.platform])
        with drv(
            device.host,
            get_secret(device.username_env).reveal(),
            get_secret(device.password_env).reveal(),
        ) as conn:
            return from_napalm_lldp(device.name, conn.get_lldp_neighbors_detail())


# --------------------------------------------------------------------- lldpd (Linux)
def from_lldpctl_json(local: str, data: dict[str, Any]) -> list[Neighbor]:
    """`lldpcli -f json show neighbors details`. lldpd returns a dict for one interface and a
    list of single-key dicts for several, so both shapes are handled."""
    ifaces = (data.get("lldp") or {}).get("interface") or []
    if isinstance(ifaces, dict):
        ifaces = [{k: v} for k, v in ifaces.items()]
    out = []
    for item in ifaces:
        for lintf, info in item.items():
            chassis = info.get("chassis") or {}  # {"<system name>": {...details...}}
            entry: tuple[str, dict[str, Any]] = next(iter(chassis.items()), ("", {}))
            remote, cinfo = entry
            port = info.get("port") or {}
            rintf = port.get("descr") or (port.get("id") or {}).get("value", "")
            mgmt = cinfo.get("mgmt-ip", "")
            mgmt = mgmt[0] if isinstance(mgmt, list) else mgmt
            if remote:
                out.append(
                    Neighbor(
                        local,
                        lintf,
                        short_name(remote),
                        rintf,
                        mgmt,
                        str(cinfo.get("descr", ""))[:60],
                        "lldp",
                    )
                )
    return out


_CONTAINER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _docker_exec(container: str, argv: list[str]) -> str:
    docker = shutil.which("docker")
    if docker is None:
        raise RuntimeError("docker CLI not found")
    p = subprocess.run(  # noqa: S603 - fixed argv, container name validated by the caller
        [docker, "exec", container, *argv],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if p.returncode != 0:
        raise RuntimeError(f"docker exec {container}: {p.stderr.strip()[:200]}")
    return p.stdout


class LldpctlSource:
    def __init__(self, run: Callable[[str, list[str]], str] = _docker_exec) -> None:
        self.run = run

    def neighbors(self, device: Device) -> list[Neighbor]:
        container = str(device.data.get("container", ""))
        if not _CONTAINER.match(container):
            raise ValueError(f"{device.name}: data.container missing or invalid")
        raw = self.run(container, ["lldpcli", "-f", "json", "show", "neighbors", "details"])
        return from_lldpctl_json(device.name, json.loads(raw or "{}"))
