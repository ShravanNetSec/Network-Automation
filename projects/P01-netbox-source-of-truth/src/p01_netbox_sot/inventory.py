"""NetBox → inventories.

* :func:`ansible_inventory`: a static YAML inventory with groups ``site_*``, ``role_*``
  and ``platform_*`` plus connection vars per platform. Use it when you can't run the
  ``netbox.netbox.nb_inventory`` plugin (see ``inventory/netbox_inventory.yml``).
* :func:`netauto_inventory`: the YAML format ``netauto_common.inventory.load_inventory``
  reads, so every Python project in the library can consume NetBox.

Only devices tagged with the managed tag *and* having a primary IP get exported.
Lab ``overrides`` can redirect a device to a mock (e.g. 127.0.0.1:8443) without
polluting NetBox with lab-only data.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from .backend import Backend
from .sync import read_current

# NetBox platform slug -> how automation connects to it
PLATFORMS: dict[str, dict[str, str]] = {
    "eos": {
        "netauto": "eos",
        "ansible_network_os": "arista.eos.eos",
        "ansible_connection": "ansible.netcommon.network_cli",
    },
    "ios": {
        "netauto": "ios",
        "ansible_network_os": "cisco.ios.ios",
        "ansible_connection": "ansible.netcommon.network_cli",
    },
    "nxos": {
        "netauto": "nxos",
        "ansible_network_os": "cisco.nxos.nxos",
        "ansible_connection": "ansible.netcommon.network_cli",
    },
    "srlinux": {"netauto": "srlinux", "ansible_connection": "ansible.builtin.ssh"},
    "frr": {"netauto": "frr", "ansible_connection": "ansible.builtin.ssh"},
    "panos": {"netauto": "panos", "ansible_connection": "ansible.builtin.local"},
}


def _devices(backend: Backend, managed_tag: str) -> list[dict[str, Any]]:
    cur = read_current(backend)
    k2i = cur.key_to_id()
    tag_id = k2i["extras.tags"].get(managed_tag)
    idk = cur.id_to_key
    out = []
    for rec in cur.flat["dcim.devices"].values():
        if tag_id not in (rec.get("tags") or []) or not rec.get("primary_ip4"):
            continue
        ip = cur.flat["ipam.ip_addresses"].get(rec["primary_ip4"], {}).get("address")
        if not ip:
            continue
        out.append(
            {
                "name": rec["name"],
                "host": str(ipaddress.ip_interface(ip).ip),
                "platform": idk["dcim.platforms"].get(rec.get("platform") or -1, "unknown"),
                "role": idk["dcim.device_roles"].get(rec.get("role") or -1, "unknown"),
                "site": idk["dcim.sites"].get(rec.get("site") or -1, "unknown"),
                "tags": sorted(idk["extras.tags"][t] for t in rec.get("tags") or [] if t != tag_id),
            }
        )
    return sorted(out, key=lambda d: d["name"])


def ansible_inventory(
    backend: Backend,
    managed_tag: str = "netauto-managed",
    overrides: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    overrides = overrides or {}
    hosts: dict[str, dict[str, Any]] = {}
    groups: dict[str, dict[str, Any]] = {}
    for d in _devices(backend, managed_tag):
        hv: dict[str, Any] = {"ansible_host": d["host"]}
        hv.update(overrides.get(d["name"], {}))
        hosts[d["name"]] = hv
        for g in (
            f"site_{d['site']}",
            f"role_{d['role']}",
            f"platform_{d['platform']}",
            *(f"tag_{t}" for t in d["tags"]),
        ):
            groups.setdefault(g.replace("-", "_"), {"hosts": {}})["hosts"][d["name"]] = None
    for name, grp in groups.items():
        if name.startswith("platform_"):
            conn = PLATFORMS.get(name.removeprefix("platform_"), {})
            gvars = {k: v for k, v in conn.items() if k != "netauto"}
            if gvars:
                grp["vars"] = gvars
    return {"all": {"hosts": hosts, "children": dict(sorted(groups.items()))}}


def netauto_inventory(
    backend: Backend,
    managed_tag: str = "netauto-managed",
    overrides: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    overrides = overrides or {}
    devices = []
    for d in _devices(backend, managed_tag):
        entry: dict[str, Any] = {
            "name": d["name"],
            "host": d["host"],
            "platform": PLATFORMS.get(d["platform"], {}).get("netauto", "mock"),
            "role": d["role"],
            "site": d["site"],
            "tags": d["tags"],
        }
        entry.update(overrides.get(d["name"], {}))
        devices.append(entry)
    return {
        "defaults": {"username_env": "LAB_USER", "password_env": "LAB_PASSWORD"},
        "devices": devices,
    }
