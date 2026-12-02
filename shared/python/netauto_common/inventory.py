"""YAML inventory -> typed :class:`Device` models.

The YAML format is deliberately close to an Ansible/Nornir inventory, so the
same file can feed Python tools and playbooks::

    defaults:
      username_env: LAB_USER        # name of the env var, never the value
      password_env: LAB_PASSWORD
    devices:
      - name: fw-lab-01
        host: 127.0.0.1
        port: 8443
        platform: panos
        role: firewall
        site: lab-dc1
        tags: [canary]

Every host is checked by the lab guard when it is loaded (fail early).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .labguard import assert_lab_target

Platform = Literal[
    "panos",
    "panorama",
    "asa",
    "ftd",
    "fortios",
    "nsx",
    "ise",
    "ios",
    "iosxe",
    "nxos",
    "eos",
    "junos",
    "srlinux",
    "frr",
    "linux",
    "aws",
    "mock",
]


class Device(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    host: str = Field(min_length=1)
    platform: Platform
    port: int | None = Field(default=None, ge=1, le=65535)
    role: str = "unknown"
    site: str = "unknown"
    tags: tuple[str, ...] = ()
    username_env: str = "LAB_USER"
    password_env: str = "LAB_PASSWORD"
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("host")
    @classmethod
    def _lab_only(cls, v: str) -> str:
        assert_lab_target(v)
        return v


class Inventory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    devices: list[Device]

    def __len__(self) -> int:
        return len(self.devices)

    def __iter__(self) -> Iterator[Device]:  # type: ignore[override]  # pydantic's __iter__ yields fields
        return iter(self.devices)

    def get(self, name: str) -> Device:
        for d in self.devices:
            if d.name == name:
                return d
        raise KeyError(name)

    def filter(
        self,
        *,
        platform: str | None = None,
        role: str | None = None,
        site: str | None = None,
        tag: str | None = None,
        names: Iterable[str] | None = None,
    ) -> Inventory:
        wanted = set(names) if names is not None else None
        out = [
            d
            for d in self.devices
            if (platform is None or d.platform == platform)
            and (role is None or d.role == role)
            and (site is None or d.site == site)
            and (tag is None or tag in d.tags)
            and (wanted is None or d.name in wanted)
        ]
        return Inventory(devices=out)


class InventoryError(ValueError):
    pass


def load_inventory(path: str | Path) -> Inventory:
    """Load and validate an inventory YAML file."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict) or "devices" not in raw:
        raise InventoryError(f"{path}: expected a mapping with a 'devices' list")
    defaults: dict[str, Any] = raw.get("defaults") or {}
    devices = [{**defaults, **d} for d in raw["devices"]]
    names = [str(d.get("name", "")) for d in devices]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise InventoryError(f"{path}: duplicate device names {sorted(dupes)}")
    return Inventory(devices=[Device(**d) for d in devices])
