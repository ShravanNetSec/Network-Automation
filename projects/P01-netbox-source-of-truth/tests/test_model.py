from __future__ import annotations

import copy
from typing import Any

import pytest
import yaml
from p01_netbox_sot.model import Seed
from pydantic import ValidationError

from .conftest import SEED


def raw() -> dict[str, Any]:
    return yaml.safe_load(SEED.read_text(encoding="utf-8"))


def test_lab_seed_is_valid(seed: Seed) -> None:
    assert len(seed.devices) == 6
    assert seed.devices[1].primary_ip == "172.20.20.11/24"


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d["devices"][0].update(site="nowhere"), "unknown site 'nowhere'"),
        (lambda d: d["devices"][0].update(platform="ios"), "unknown platform 'ios'"),
        (lambda d: d["devices"][1].update(tags=["ghost"]), "unknown tag 'ghost'"),
        (lambda d: d["platforms"][0].update(manufacturer="acme"), "unknown manufacturer 'acme'"),
        (lambda d: d["device_types"][0].update(manufacturer="acme"), "unknown manufacturer 'acme'"),
        (lambda d: d["vlans"][0].update(site="x"), "unknown site 'x'"),
        (lambda d: d["prefixes"][0].update(site="x"), "unknown site 'x'"),
        (
            lambda d: d["devices"].append(copy.deepcopy(d["devices"][0])),
            "devices: duplicate ['spine1']",
        ),
        (
            lambda d: d["devices"][0]["interfaces"][0].update(ip="198.18.0.1/24"),
            "not inside any declared prefix",
        ),
        (
            lambda d: d["devices"][1]["interfaces"][0].update(ip="172.20.20.10/24"),
            "ip addresses: duplicate",
        ),
        (lambda d: d.update(managed_tag="other"), "managed_tag 'other' must be defined"),
    ],
)
def test_reference_and_ipam_errors(mutate: Any, message: str) -> None:
    data = raw()
    mutate(data)
    with pytest.raises(ValidationError, match=message.replace("[", r"\[").replace("]", r"\]")):
        Seed(**data)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["vlans"][0].update(vid=4095),
        lambda d: d["prefixes"][0].update(prefix="10.0.0.1/24"),  # host bits set
        lambda d: d["devices"][0]["interfaces"][0].update(ip="not-an-ip"),
        lambda d: d["devices"][0]["interfaces"][1].update(primary=True),  # primary without ip
        lambda d: d["devices"][0]["interfaces"].append({"name": "mgmt0"}),  # duplicate interface
        lambda d: d["devices"][3]["interfaces"][1].update(primary=True),  # two primaries
        lambda d: d["sites"][0].update(unknown_field=1),  # typo protection
        lambda d: d["tags"][0].update(color="BLUE"),
    ],
)
def test_field_validation(mutate: Any) -> None:
    data = raw()
    mutate(data)
    with pytest.raises(ValidationError):
        Seed(**data)
