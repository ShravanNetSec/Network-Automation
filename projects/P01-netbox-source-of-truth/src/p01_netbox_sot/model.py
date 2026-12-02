"""The seed file schema. Bad data is rejected *before* anything talks to NetBox.

Validation goes beyond types:
* every reference (site, role, platform, ...) points at an object defined in the seed
* VLAN IDs are 1-4094, and prefixes/IPs are valid networks or interfaces
* every interface IP falls inside a declared prefix (so IPAM stays consistent)
* names are unique, and at most one primary IP is set per device
"""

from __future__ import annotations

import ipaddress
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Slug = str


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tag(_Strict):
    name: str
    slug: Slug
    color: str = Field(default="9e9e9e", pattern=r"^[0-9a-f]{6}$")


class Site(_Strict):
    name: str
    slug: Slug
    status: Literal["planned", "staging", "active", "decommissioning", "retired"] = "active"
    description: str = ""


class Manufacturer(_Strict):
    name: str
    slug: Slug


class DeviceRole(_Strict):
    name: str
    slug: Slug
    color: str = Field(default="9e9e9e", pattern=r"^[0-9a-f]{6}$")


class Platform(_Strict):
    name: str
    slug: Slug
    manufacturer: Slug


class DeviceType(_Strict):
    model: str
    slug: Slug
    manufacturer: Slug


class Vlan(_Strict):
    vid: int = Field(ge=1, le=4094)
    name: str
    site: Slug
    status: Literal["active", "reserved", "deprecated"] = "active"


class Prefix(_Strict):
    prefix: str
    site: Slug
    description: str = ""
    status: Literal["container", "active", "reserved", "deprecated"] = "active"

    @field_validator("prefix")
    @classmethod
    def _valid_network(cls, v: str) -> str:
        return str(ipaddress.ip_network(v, strict=True))


class Interface(_Strict):
    name: str
    type: str = "virtual"
    mgmt_only: bool = False
    description: str = ""
    enabled: bool = True
    ip: str | None = None
    primary: bool = False

    @field_validator("ip")
    @classmethod
    def _valid_ip(cls, v: str | None) -> str | None:
        return None if v is None else str(ipaddress.ip_interface(v))

    @model_validator(mode="after")
    def _primary_needs_ip(self) -> Interface:
        if self.primary and not self.ip:
            raise ValueError(f"interface {self.name}: primary=true requires an ip")
        return self


class Device(_Strict):
    name: str
    role: Slug
    device_type: Slug
    platform: Slug
    site: Slug
    status: Literal["offline", "active", "planned", "staged", "failed", "inventory"] = "active"
    tags: tuple[Slug, ...] = ()
    interfaces: tuple[Interface, ...] = ()

    @model_validator(mode="after")
    def _interfaces(self) -> Device:
        names = [i.name for i in self.interfaces]
        if len(names) != len(set(names)):
            raise ValueError(f"device {self.name}: duplicate interface names")
        if sum(i.primary for i in self.interfaces) > 1:
            raise ValueError(f"device {self.name}: more than one primary interface")
        return self

    @property
    def primary_ip(self) -> str | None:
        return next((i.ip for i in self.interfaces if i.primary), None)


class Seed(_Strict):
    managed_tag: Slug = "netauto-managed"
    tags: tuple[Tag, ...] = ()
    sites: tuple[Site, ...] = ()
    manufacturers: tuple[Manufacturer, ...] = ()
    device_roles: tuple[DeviceRole, ...] = ()
    platforms: tuple[Platform, ...] = ()
    device_types: tuple[DeviceType, ...] = ()
    vlans: tuple[Vlan, ...] = ()
    prefixes: tuple[Prefix, ...] = ()
    devices: tuple[Device, ...] = ()

    @model_validator(mode="after")
    def _references(self) -> Seed:
        errors: list[str] = []

        def unique(kind: str, keys: list[str]) -> set[str]:
            dupes = sorted({k for k in keys if keys.count(k) > 1})
            if dupes:
                errors.append(f"{kind}: duplicate {dupes}")
            return set(keys)

        tags = unique("tags", [t.slug for t in self.tags])
        sites = unique("sites", [s.slug for s in self.sites])
        mfrs = unique("manufacturers", [m.slug for m in self.manufacturers])
        roles = unique("device_roles", [r.slug for r in self.device_roles])
        plats = unique("platforms", [p.slug for p in self.platforms])
        types = unique("device_types", [t.slug for t in self.device_types])
        unique("vlans", [f"{v.site}/{v.vid}" for v in self.vlans])
        unique("prefixes", [p.prefix for p in self.prefixes])
        unique("devices", [d.name for d in self.devices])

        if self.managed_tag not in tags:
            errors.append(f"managed_tag {self.managed_tag!r} must be defined under tags")

        def ref(owner: str, kind: str, value: str, known: set[str]) -> None:
            if value not in known:
                errors.append(f"{owner}: unknown {kind} {value!r}")

        for p in self.platforms:
            ref(f"platform {p.slug}", "manufacturer", p.manufacturer, mfrs)
        for t in self.device_types:
            ref(f"device_type {t.slug}", "manufacturer", t.manufacturer, mfrs)
        for v in self.vlans:
            ref(f"vlan {v.vid}", "site", v.site, sites)
        for pf in self.prefixes:
            ref(f"prefix {pf.prefix}", "site", pf.site, sites)

        networks = [ipaddress.ip_network(p.prefix) for p in self.prefixes]
        all_ips: list[str] = []
        for d in self.devices:
            ref(f"device {d.name}", "role", d.role, roles)
            ref(f"device {d.name}", "device_type", d.device_type, types)
            ref(f"device {d.name}", "platform", d.platform, plats)
            ref(f"device {d.name}", "site", d.site, sites)
            for tg in d.tags:
                ref(f"device {d.name}", "tag", tg, tags)
            for i in d.interfaces:
                if i.ip is None:
                    continue
                all_ips.append(i.ip)
                addr = ipaddress.ip_interface(i.ip).ip
                if not any(addr in n for n in networks):
                    errors.append(f"{d.name}/{i.name}: {i.ip} is not inside any declared prefix")
        unique("ip addresses", [str(ipaddress.ip_interface(ip).ip) for ip in all_ips])

        if errors:
            raise ValueError("seed validation failed:\n  - " + "\n  - ".join(errors))
        return self


def load_seed(path: str | Path) -> Seed:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Seed(**data)
