"""Turn a lab file into a deployable plan: checks, RAM budget, containerlab YAML, inventory.

Everything here is pure (no Docker, no WSL), so it is unit-tested offline.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import Catalog, Device, Lab

# Kept free for the bridge gateway (.1) and anything you add by hand.
FIRST_HOST_OFFSET = 11
# Docker, containerlab and the WSL kernel need headroom beyond the nodes themselves.
DEFAULT_RESERVE_MB = 1024
# Lab certificate for nodes with lab_tls (cert.pem/key.pem), relative to the lab directory.
TLS_DIR = "tls"


class PlanError(ValueError):
    """The lab cannot be deployed as written."""


@dataclass
class PlannedNode:
    name: str
    device_id: str
    device: Device
    image: str
    mgmt_ip: str


@dataclass
class Budget:
    required_mb: int
    available_mb: int | None
    kvm_nodes: int
    warnings: list[str] = field(default_factory=list)

    @property
    def fits(self) -> bool:
        return self.available_mb is None or self.required_mb <= self.available_mb


@dataclass
class Plan:
    lab: Lab
    nodes: list[PlannedNode]
    budget: Budget

    @property
    def mgmt_network(self) -> str:
        return f"netlab-{self.lab.name}"


def check_against_catalog(lab: Lab, catalog: Catalog) -> None:
    errors: list[str] = []
    for name, node in lab.nodes.items():
        try:
            dev = catalog.get(node.device)
        except KeyError as exc:
            errors.append(f"{name}: {exc.args[0]}")
            continue
        if (node.ip or node.gateway) and node.device != "linux-host":
            errors.append(f"{name}: ip/gateway are only for linux-host nodes")
        if node.startup_config and dev.kind == "linux":
            errors.append(f"{name}: startup_config is not supported for {node.device}")
    for a, b in lab.endpoints():
        for ep in (a, b):
            dev_id = lab.nodes[ep.node].device
            if dev_id not in catalog.devices:
                continue
            limit = catalog.devices[dev_id].max_ports
            if ep.port > limit:
                errors.append(f"{ep}: {dev_id} has {limit} data ports (eth1..eth{limit})")
    if errors:
        raise PlanError("\n".join(errors))


def assign_mgmt_ips(lab: Lab) -> dict[str, str]:
    net = ipaddress.ip_network(lab.mgmt_subnet)
    hosts = list(net.hosts())
    taken = {n.mgmt_ip for n in lab.nodes.values() if n.mgmt_ip}
    for ip in taken:
        if ipaddress.ip_address(ip) not in net:
            raise PlanError(f"mgmt_ip {ip} is outside mgmt_subnet {net}")
    pool = (str(h) for h in hosts[FIRST_HOST_OFFSET - 1 :] if str(h) not in taken)
    out: dict[str, str] = {}
    for name, node in lab.nodes.items():
        if node.mgmt_ip:
            out[name] = node.mgmt_ip
            continue
        try:
            out[name] = next(pool)
        except StopIteration:
            raise PlanError(f"mgmt_subnet {net} has no free addresses left") from None
    return out


def compute_budget(
    lab: Lab, catalog: Catalog, available_mb: int | None, reserve_mb: int = DEFAULT_RESERVE_MB
) -> Budget:
    devices = [catalog.get(n.device) for n in lab.nodes.values()]
    required = sum(d.ram_mb for d in devices)
    kvm = sum(1 for d in devices if d.uses_kvm)
    usable = None if available_mb is None else max(available_mb - reserve_mb, 0)
    b = Budget(required_mb=required, available_mb=usable, kvm_nodes=kvm)
    if kvm > 1:
        b.warnings.append(
            f"{kvm} KVM virtual machines: each boots for 5-15 min under nested virtualization "
            "and they compete for CPU. Expect a slow first boot."
        )
    if usable is not None and required > usable:
        heavy = sorted(
            ((n, catalog.get(x.device)) for n, x in lab.nodes.items()),
            key=lambda t: -t[1].ram_mb,
        )[:3]
        names = ", ".join(f"{n} ({d.ram_mb} MB)" for n, d in heavy)
        b.warnings.append(
            f"needs {required} MB but only {usable} MB is free for labs. Biggest nodes: {names}. "
            "Swap a heavy VM for a light node (cisco-iol-*, arista-ceos, frr), destroy other "
            "labs, or raise WSL memory in %UserProfile%\\.wslconfig."
        )
    return b


def make_plan(
    lab: Lab,
    catalog: Catalog,
    available_mb: int | None = None,
    images: dict[str, str] | None = None,
    reserve_mb: int = DEFAULT_RESERVE_MB,
) -> Plan:
    """``images`` maps device id -> resolved image (from images.resolve_all)."""
    check_against_catalog(lab, catalog)
    ips = assign_mgmt_ips(lab)
    nodes = []
    for name, node in lab.nodes.items():
        dev = catalog.get(node.device)
        image = node.image or (images or {}).get(node.device) or dev.default_image
        nodes.append(PlannedNode(name, node.device, dev, image, ips[name]))
    return Plan(lab, nodes, compute_budget(lab, catalog, available_mb, reserve_mb))


# ------------------------------------------------------------------ containerlab topology


def render_topology(plan: Plan, lab_dir: Path) -> dict[str, Any]:
    """containerlab topology dict. Relative paths are resolved against ``lab_dir``."""
    lab = plan.lab
    nodes: dict[str, Any] = {}
    for pn in plan.nodes:
        src = lab.nodes[pn.name]
        n: dict[str, Any] = {"kind": pn.device.kind, "image": pn.image, "mgmt-ipv4": pn.mgmt_ip}
        if pn.device.type:
            n["type"] = pn.device.type
        if pn.device.cmd:
            n["cmd"] = pn.device.cmd
        if src.startup_config:
            base = lab.source.parent if lab.source else Path.cwd()
            n["startup-config"] = str((base / src.startup_config).resolve())
        if pn.device_id == "frr":
            n["binds"] = ["frr-daemons:/etc/frr/daemons"]
        if pn.device.lab_tls:
            n["binds"] = [*n.get("binds", []), f"{TLS_DIR}:/tls:ro"]
        if pn.device_id == "linux-host" and src.ip:
            execs = [f"ip addr add {src.ip} dev eth1"]
            if src.gateway:
                execs.append(f"ip route replace default via {src.gateway} dev eth1")
            n["exec"] = execs
        n["labels"] = {"netlab-device": pn.device_id, "netlab-role": pn.device.role}
        nodes[pn.name] = n
    return {
        "name": lab.name,
        "mgmt": {"network": plan.mgmt_network, "ipv4-subnet": lab.mgmt_subnet},
        "topology": {
            "nodes": nodes,
            "links": [
                {"endpoints": [_native(plan, a.node, a.port), _native(plan, b.node, b.port)]}
                for a, b in lab.endpoints()
            ],
        },
    }


def _native(plan: Plan, node: str, port: int) -> str:
    dev = next(pn.device for pn in plan.nodes if pn.name == node)
    return f"{node}:{dev.port_name(port)}"


# ------------------------------------------------------------------ automation inventory


def _password_ref(dev: Device) -> str:
    env = dev.password_env or "LAB_PASSWORD"
    return f"{{{{ lookup('env', '{env}') | default(lookup('env', 'LAB_PASSWORD'), true) }}}}"


def render_ansible_inventory(plan: Plan) -> dict[str, Any]:
    """Ansible YAML inventory.

    One group per device id (``cisco_iol_l2``) holding connection vars, plus parent groups
    ``role_<role>`` and ``vendor_<vendor>`` so playbooks can target ``role_firewall``.
    """
    children: dict[str, Any] = {}
    parents: dict[str, set[str]] = {}
    for pn in plan.nodes:
        group = pn.device_id.replace("-", "_")
        g = children.setdefault(group, {"hosts": {}, "vars": _ansible_vars(pn.device)})
        g["hosts"][pn.name] = {"ansible_host": pn.mgmt_ip}
        parents.setdefault(f"role_{pn.device.role}", set()).add(group)
        parents.setdefault(f"vendor_{pn.device.vendor}", set()).add(group)
    for parent, members in sorted(parents.items()):
        children[parent] = {"children": {m: {} for m in sorted(members)}}
    return {"all": {"vars": {"netlab_lab": plan.lab.name}, "children": children}}


def _ansible_vars(dev: Device) -> dict[str, Any]:
    v: dict[str, Any] = {"ansible_user": dev.username}
    if dev.vendor == "paloalto":
        # PA-VM and the repo's PAN-OS mocks alike: the paloaltonetworks.panos collection
        # runs on the controller and talks to the API (XML/REST over HTTPS).
        v["ansible_password"] = _password_ref(dev)
        v["ansible_connection"] = "local"
        return v
    if dev.kind == "linux":
        v["ansible_connection"] = "community.docker.docker"
        return v
    v["ansible_password"] = _password_ref(dev)
    if dev.ansible_network_os:
        v["ansible_connection"] = "ansible.netcommon.network_cli"
        v["ansible_network_os"] = dev.ansible_network_os
    else:  # API-only devices: modules run on the controller
        v["ansible_connection"] = "local"
    return v


def render_nornir_hosts(plan: Plan) -> dict[str, Any]:
    """Nornir SimpleInventory hosts.yml. Passwords come from env vars (see data.password_env)."""
    out: dict[str, Any] = {}
    for pn in plan.nodes:
        if pn.device.role == "host":
            continue
        out[pn.name] = {
            "hostname": pn.mgmt_ip,
            "platform": pn.device.nornir_platform or None,
            "username": pn.device.username,
            "groups": [pn.device.role],
            "data": {
                "device": pn.device_id,
                "vendor": pn.device.vendor,
                "role": pn.device.role,
                "password_env": pn.device.password_env or "LAB_PASSWORD",
            },
        }
    return out


def summary_rows(plan: Plan) -> list[tuple[str, str, str, str, str]]:
    return [
        (pn.name, pn.device_id, pn.mgmt_ip, f"{pn.device.ram_mb} MB", pn.image) for pn in plan.nodes
    ]
