# pan-os-python cheat sheet

The official Python SDK for PAN-OS and Panorama (`pip install pan-os-python`, imported as `panos`).
It models the config as an **object tree** that mirrors the xpath hierarchy.

```python
from panos.firewall import Firewall
from panos.panorama import Panorama, DeviceGroup
from panos.objects import AddressObject, AddressGroup, Tag
from panos.policies import PreRulebase, SecurityRule

pano = Panorama("192.0.2.5", api_key=key)                 # lab address
dg = DeviceGroup("DG-DC"); pano.add(dg)
pre = PreRulebase(); dg.add(pre)

# READ: refreshall pulls existing objects from the live/candidate config
rules = SecurityRule.refreshall(pre)
names = [r.name for r in rules]

# WRITE: build objects, then create/apply
web = AddressObject("web-srv-03", "10.10.10.13/32", tag=["prod"]); dg.add(web)
web.create()                                               # set (merge) into the candidate
rule = SecurityRule(name="allow-web-03", fromzone=["untrust"], tozone=["dmz"],
                    source=["any"], destination=["web-srv-03"], application=["ssl"],
                    service=["application-default"], action="allow")
pre.add(rule); rule.create()
rule.move("before", ref="TEMP-any-any")                  # order matters!

job = pano.commit(sync=True)                               # Panorama commit (polls the job)
pano.commit_all(sync=True, devicegroup="DG-DC")            # push to firewalls (polls)
```

| Method | XML API equivalent | Notes |
|---|---|---|
| `obj.refresh()` / `Class.refreshall(parent)` | `config get` | read candidate (or running with `running_config=True`) |
| `obj.create()` | `config set` | merge, adds members |
| `obj.apply()` | `config edit` | replace this object exactly (idempotent for desired state) |
| `obj.update("field")` | `config edit` on one field | |
| `obj.delete()` | `config delete` | |
| `fw.op("show system info", xml=True)` | `type=op` | CLI-style string is converted to XML |
| `fw.commit(sync=True)` / `pano.commit_all(...)` | `type=commit` | `sync=True` polls the job to completion |
| `fw.userid.register(ip, tags=[...])` | User-ID API | DAG tagging (P19) |
| `fw.xapi` | raw `pan.xapi` | escape hatch for anything not modelled |

## Gotchas

- `create()` **merges** member lists. To *remove* a member, use `apply()` with the full desired list.
- Objects must be attached to the right parent (vsys/device group/Panorama shared) before `create()`.
- Always `sync=True` (or poll yourself) and check the job **result**, not just completion.
- On Panorama, a change is only on firewalls after `commit_all`.
- Pin the version (`pan-os-python==x.y.z`). Its object model maps to PAN-OS versions.
