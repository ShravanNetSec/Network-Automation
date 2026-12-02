"""Chapter 6: rendering device config from data with Jinja2.

Data (YAML) + template = config. Nothing about the device is hardcoded in Python.
Run: python docs/00-foundations/examples/ex06_jinja.py
"""

from __future__ import annotations

import yaml
from jinja2 import Environment, StrictUndefined, UndefinedError

DATA = """
hostname: leaf1
vlans:
  - {id: 10, name: users}
  - {id: 20, name: voice}
  - {id: 99, name: quarantine, shutdown: true}
interfaces:
  - {name: Ethernet1, mode: trunk, allowed: [10, 20], description: uplink core1}
  - {name: Ethernet2, mode: access, vlan: 10, description: desk-101}
"""

TEMPLATE = """\
hostname {{ hostname }}
!
{% for v in vlans | sort(attribute='id') %}
vlan {{ v.id }}
   name {{ v.name | upper }}
{% if v.shutdown | default(false) %}
   state suspend
{% endif %}
{% endfor %}
!
{% for i in interfaces %}
interface {{ i.name }}
   description {{ i.description }}
{% if i.mode == 'trunk' %}
   switchport mode trunk
   switchport trunk allowed vlan {{ i.allowed | join(',') }}
{% else %}
   switchport access vlan {{ i.vlan }}
{% endif %}
{% endfor %}
"""


def make_env() -> Environment:
    return Environment(
        undefined=StrictUndefined,  # a missing variable is an error, never a silent blank line
        trim_blocks=True,  # drop the newline after a {% block %} tag
        lstrip_blocks=True,  # drop the indentation before a {% block %} tag
        keep_trailing_newline=True,
        autoescape=False,  # noqa: S701 - rendering CLI text, not HTML
    )


def main() -> str:
    env = make_env()
    config = env.from_string(TEMPLATE).render(**yaml.safe_load(DATA))
    try:
        env.from_string("hostname {{ hostnmae }}").render(hostname="x")  # typo on purpose
    except UndefinedError as exc:
        config += f"! StrictUndefined caught: {exc}\n"
    return config


if __name__ == "__main__":
    print(main())
