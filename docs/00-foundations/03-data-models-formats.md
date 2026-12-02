# 3. Data models and formats

## Concept

Keep two things apart:

- **Format (encoding):** how bytes look on the wire or on disk: YAML, JSON, XML, protobuf.
- **Model (schema):** what the fields *mean* and which values are valid: YANG, OpenConfig, a vendor's XML schema, your own intent schema.

Swapping JSON for XML changes nothing important. Swapping one model for another changes everything.

| Format | Where you meet it | Notes |
|---|---|---|
| **YAML** | Ansible, intent files, NetBox exports, this library | human-friendly; indentation is syntax; always load with `safe_load` |
| **JSON** | REST APIs (ISE ERS, NSX, ServiceNow, PAN-OS REST), RESTCONF, gNMI (JSON_IETF) | strict, typed (string/number/bool/null) |
| **XML** | PAN-OS XML API, NETCONF, Junos | no native types; attributes vs elements; namespaces; parse with `defusedxml` |
| **Protobuf** | gNMI/gRPC | binary, schema-first, fast |

### The model-driven stack

```mermaid
flowchart LR
    yang[YANG model<br/>RFC 7950]:::ro --> nc[NETCONF<br/>RFC 6241, SSH :830<br/>XML]:::ext
    yang --> rc[RESTCONF<br/>RFC 8040, HTTPS<br/>JSON or XML]:::ext
    yang --> gn[gNMI<br/>gRPC, protobuf/JSON<br/>Get/Set/Subscribe]:::ext
    oc[OpenConfig models<br/>vendor-neutral YANG]:::ro --> yang
    nat[Vendor native models<br/>Cisco-IOS-XE-*, Junos]:::ro --> yang
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

- **YANG** is a language for describing a data tree: containers, lists keyed by a leaf, typed leaves, and constraints.
- **NETCONF** is an RPC protocol over SSH. Its useful parts are `get-config`, `edit-config`, a **candidate datastore**, and `commit` with **confirmed commit** (auto-rollback if you don't confirm). That's the same idea as PAN-OS candidate config.
- **RESTCONF** gives the same YANG data over HTTP verbs: `GET /restconf/data/ietf-interfaces:interfaces`.
- **gNMI** is gRPC-based, with `Get`, `Set` and, most importantly, `Subscribe` for streaming telemetry (chapter 14). Ports are vendor-specific: Arista commonly uses 6030, Nokia/IOS-XR commonly 57400.
- **OpenConfig** is a set of vendor-neutral YANG models. One path such as `/interfaces/interface[name=Ethernet1]/config/description` works on every vendor that implements it.

!!! info "Where firewalls sit"
    PAN-OS doesn't use YANG/NETCONF for config. Its model is its own XML schema, reached
    via **xpaths** through the XML API (chapter 4). The PAN-OS REST API exposes the same
    objects as JSON. ISE, NSX and ServiceNow are plain REST/JSON with vendor-defined schemas.

## Example: one interface, three encodings

```python
--8<-- "ex03_formats.py"
```

Output:

```text
yaml == json == xml: True
mtu type from YAML: int
openconfig description: uplink to core1
```

Note `from_xml`: XML gave us the string `"9214"`, and we had to know the type from the model.
This is the most common bug in hand-written XML handling.

## YAML gotchas worth memorising

```yaml
country: NO          # YAML 1.1 reads this as boolean false (the "Norway problem")
vlan: 010            # can be read as octal 8 by YAML 1.1 parsers
version: 11.10       # a float: 11.1, not "11.10"
mac: 00:50:56:aa:bb:01   # can be read as a sexagesimal number by YAML 1.1 parsers
time: 22:00          # same
password: !vault |   # Ansible-specific tag; plain YAML parsers don't understand it
```

Quote anything that isn't obviously a string: `"NO"`, `"010"`, `"11.10"`, `"00:50:56:aa:bb:01"`.
This repo's `.yamllint` forbids implicit octals for this reason.

## Your own intent model

Most projects in this library define a small **intent schema** in YAML, validated with
pydantic (like `netauto_common.inventory.Device`). A model you validate is better than
a model you hope for:

```python
class SecurityRule(BaseModel):
    model_config = ConfigDict(extra="forbid")   # a typo'd key is an error, not ignored
    name: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,63}$")   # PAN-OS name limit is 63
    from_zones: list[str]
    to_zones: list[str]
    source: list[str]
    destination: list[str]
    application: list[str] = ["any"]
    service: list[str] = ["application-default"]
    action: Literal["allow", "deny", "drop"]
```

## Common mistakes

- `yaml.load()` instead of `yaml.safe_load()`: the former can execute arbitrary constructors.
- Parsing XML with the stdlib `xml.etree` on untrusted input: use `defusedxml` (XXE, billion-laughs).
- Treating "the JSON the API returned" as the model. Vendor envelopes (`{"result": ...}`, `{"SearchResult": ...}`) aren't your data. Unwrap them in one place.
- Building XML by string concatenation without escaping: a rule description containing `&` or `<` breaks the API call. The shared macro `panos_address` escapes it for you.
- Assuming OpenConfig coverage is complete. Vendors implement subsets, so check with `gnmic capabilities` (P36).

## Used by

P01 (NetBox model), P11 (intent YAML), P17/P19 (PAN XML), P29 (vendor-neutral firewall model), P36 (gNMI/OpenConfig).
