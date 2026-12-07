"""Data models: the device catalog and a lab definition.

A *lab file* is deliberately simpler than containerlab YAML. You name devices from the
catalog and wire ports; netlab works out kinds, images, management IPs, RAM and inventory.

    name: campus
    mgmt_subnet: 172.30.1.0/24
    nodes:
      core1: {device: cisco-iol-l2}
      pc1:   {device: linux-host, ip: 10.10.10.11/24, gateway: 10.10.10.1}
    links:
      - [core1:eth1, pc1:eth1]
"""

from __future__ import annotations

import ipaddress
import re
from importlib import resources
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
PORT_RE = re.compile(r"^(?P<node>[a-z][a-z0-9-]*):eth(?P<port>[0-9]+)$")


class Build(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["vrnetlab", "docker-import", "pull", "repo"]
    dir: str = ""


class Device(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    vendor: str
    role: Literal["router", "switch", "firewall", "manager", "host", "wlc"]
    kind: str
    type: str = ""
    image_repo: str
    default_tag: str
    tag_prefix: str = ""
    tag_exclude_prefix: str = ""
    cmd: str = ""
    ram_mb: int = Field(gt=0)
    cpus: int = Field(gt=0)
    uses_kvm: bool
    max_ports: int = Field(ge=0)
    # containerlab's interface name for lab port N (lab files always say ethN)
    iface_format: str = "eth{n}"
    username: str
    password_env: str
    ansible_network_os: str
    nornir_platform: str
    get_image: str
    build: Build
    # argv run with `docker exec -it <container>` for the browser console
    console: list[str] = Field(min_length=1)
    # netlab makes a self-signed lab certificate at deploy and mounts it at /tls in the node
    lab_tls: bool = False

    def port_name(self, n: int) -> str:
        return self.iface_format.format(n=n)

    @property
    def default_image(self) -> str:
        return f"{self.image_repo}:{self.default_tag}"

    def tag_matches(self, tag: str) -> bool:
        if self.tag_prefix and not tag.startswith(self.tag_prefix):
            return False
        return not (self.tag_exclude_prefix and tag.startswith(self.tag_exclude_prefix))


class Planned(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    reason: str


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid")
    devices: dict[str, Device]
    planned: dict[str, Planned] = {}

    def get(self, device_id: str) -> Device:
        try:
            return self.devices[device_id]
        except KeyError:
            hint = ""
            if device_id in self.planned:
                hint = f" (planned, not deployable yet: {self.planned[device_id].reason})"
            known = ", ".join(sorted(self.devices))
            raise KeyError(f"unknown device {device_id!r}{hint}. Known: {known}") from None


def load_catalog(path: Path | None = None) -> Catalog:
    if path is None:
        text = resources.files("netlab").joinpath("catalog.yml").read_text(encoding="utf-8")
    else:
        text = path.read_text(encoding="utf-8")
    return Catalog.model_validate(yaml.safe_load(text))


class Position(BaseModel):
    """Where the portal canvas draws a node. Ignored by everything else."""

    model_config = ConfigDict(extra="forbid")
    x: float
    y: float


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device: str
    position: Position | None = None
    image: str = ""  # override the catalog's image resolution
    mgmt_ip: str = ""  # override automatic management IP
    startup_config: str = ""  # path relative to the lab file
    ip: str = ""  # linux-host only: data-plane address on eth1, CIDR
    gateway: str = ""  # linux-host only: default route via eth1

    @field_validator("ip")
    @classmethod
    def _cidr(cls, v: str) -> str:
        if v:
            ipaddress.ip_interface(v)
        return v

    @field_validator("gateway", "mgmt_ip")
    @classmethod
    def _addr(cls, v: str) -> str:
        if v:
            ipaddress.ip_address(v)
        return v


class Endpoint(BaseModel):
    node: str
    port: int

    @classmethod
    def parse(cls, text: str) -> Endpoint:
        m = PORT_RE.match(text)
        if not m:
            raise ValueError(f"bad endpoint {text!r}: use <node>:eth<N>, e.g. r1:eth1")
        return cls(node=m["node"], port=int(m["port"]))

    def __str__(self) -> str:
        return f"{self.node}:eth{self.port}"


class Lab(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str = ""
    mgmt_subnet: str = "172.30.0.0/24"
    nodes: dict[str, Node]
    links: list[tuple[str, str]] = []
    source: Path | None = Field(default=None, exclude=True)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not NAME_RE.match(v):
            raise ValueError("lab name: lowercase letters, digits and '-', max 31 chars")
        return v

    @field_validator("mgmt_subnet")
    @classmethod
    def _subnet(cls, v: str) -> str:
        net = ipaddress.ip_network(v)
        if not net.is_private or net.prefixlen > 26:
            raise ValueError("mgmt_subnet must be a private network, /26 or larger")
        return v

    @field_validator("nodes")
    @classmethod
    def _node_names(cls, v: dict[str, Node]) -> dict[str, Node]:
        if not v:
            raise ValueError("a lab needs at least one node")
        for n in v:
            if not NAME_RE.match(n):
                raise ValueError(f"node name {n!r}: lowercase letters, digits and '-'")
        return v

    @model_validator(mode="after")
    def _links(self) -> Lab:
        used: set[str] = set()
        for a, b in self.links:
            for ep in (Endpoint.parse(a), Endpoint.parse(b)):
                if ep.node not in self.nodes:
                    raise ValueError(f"link {a} -- {b}: unknown node {ep.node!r}")
                if ep.port < 1:
                    raise ValueError(f"{ep}: ports start at eth1 (eth0 is management)")
                if str(ep) in used:
                    raise ValueError(f"{ep} is used by more than one link")
                used.add(str(ep))
            if Endpoint.parse(a).node == Endpoint.parse(b).node:
                raise ValueError(f"link {a} -- {b} loops back to the same node")
        return self

    def endpoints(self) -> list[tuple[Endpoint, Endpoint]]:
        return [(Endpoint.parse(a), Endpoint.parse(b)) for a, b in self.links]


def load_lab(path: Path) -> Lab:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: not a lab file")
    lab = Lab.model_validate(data)
    lab.source = path.resolve()
    return lab


def builtin_labs_dir() -> Path:
    return Path(str(resources.files("netlab").joinpath("labs")))


def resolve_lab(name_or_path: str) -> Lab:
    """A built-in profile name (``campus``) or a path to a lab YAML file."""
    p = Path(name_or_path)
    if p.suffix in {".yml", ".yaml"} or p.exists():
        return load_lab(p)
    builtin = builtin_labs_dir() / f"{name_or_path}.yml"
    if builtin.exists():
        return load_lab(builtin)
    names = ", ".join(sorted(x.stem for x in builtin_labs_dir().glob("*.yml")))
    raise FileNotFoundError(f"no lab {name_or_path!r}. Built-in labs: {names}")
