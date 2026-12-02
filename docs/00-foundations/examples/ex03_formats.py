"""Chapter 3: the same interface expressed as YAML, JSON and XML.

All three parse to the same Python dict, so the format is only a wire encoding.
What matters is the data model (the field names and their meaning), which YANG
defines formally.
Run: python docs/00-foundations/examples/ex03_formats.py
"""

from __future__ import annotations

import json

import yaml
from defusedxml.ElementTree import fromstring

YAML_DOC = """
interface:
  name: Ethernet1
  description: uplink to core1
  enabled: true
  mtu: 9214
"""

JSON_DOC = (
    '{"interface": {"name": "Ethernet1", "description": "uplink to core1",'
    ' "enabled": true, "mtu": 9214}}'
)

XML_DOC = """
<interface>
  <name>Ethernet1</name>
  <description>uplink to core1</description>
  <enabled>true</enabled>
  <mtu>9214</mtu>
</interface>
"""

# The OpenConfig model (openconfig-interfaces) puts the same data under config/ containers.
# A gNMI path to the description: /interfaces/interface[name=Ethernet1]/config/description
OPENCONFIG_JSON_IETF = {
    "openconfig-interfaces:interfaces": {
        "interface": [
            {
                "name": "Ethernet1",
                "config": {
                    "name": "Ethernet1",
                    "description": "uplink to core1",
                    "enabled": True,
                    "mtu": 9214,
                },
            }
        ]
    }
}


def from_xml(text: str) -> dict[str, object]:
    root = fromstring(text)  # defusedxml: safe against XXE / billion-laughs
    raw = {child.tag: (child.text or "").strip() for child in root}
    # XML has no types: everything is a string until a schema (YANG/XSD) says otherwise.
    return {
        "interface": {
            "name": raw["name"],
            "description": raw["description"],
            "enabled": raw["enabled"] == "true",
            "mtu": int(raw["mtu"]),
        }
    }


def main() -> str:
    from_yaml = yaml.safe_load(YAML_DOC)  # never yaml.load(): it can construct arbitrary objects
    from_json = json.loads(JSON_DOC)
    xml_dict = from_xml(XML_DOC)
    same = from_yaml == from_json == xml_dict
    oc_desc = OPENCONFIG_JSON_IETF["openconfig-interfaces:interfaces"]["interface"][0]["config"][
        "description"
    ]
    return "\n".join(
        [
            f"yaml == json == xml: {same}",
            f"mtu type from YAML: {type(from_yaml['interface']['mtu']).__name__}",
            f"openconfig description: {oc_desc}",
        ]
    )


if __name__ == "__main__":
    print(main())
