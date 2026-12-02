# 5. Source of truth and intent-based networking

## Concept

A **source of truth (SoT)** is the system that says what the network *should* be. Automation
then has two jobs:

1. **Render**: make devices match the intent (push).
2. **Verify**: detect where reality differs from intent (drift).

```mermaid
flowchart LR
    subgraph sot[Intent]
        nb[(NetBox<br/>devices, IPs, VLANs, sites)]:::ext
        git[(Git YAML<br/>policies, rules)]:::ext
        cmdb[(CMDB / ServiceNow<br/>apps, owners)]:::ext
    end
    sot --> gen[Generate config / API calls]:::change
    gen --> dev[(Network)]:::ext
    dev --> obs[Collect actual state]:::ro
    obs --> cmp{Intent == actual?}:::ro
    cmp -- no --> drift[Drift report / ticket / auto-fix]:::destructive
    cmp -- yes --> ok([Compliant]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

### One authority per piece of data

You'll usually have several sources. That's fine as long as each *field* has exactly one authoritative home:

| Data | Typical authority | Consumed by |
|---|---|---|
| Devices, sites, racks, interfaces, cables | NetBox | inventory (P01), ZTP (P45) |
| IP prefixes, addresses, VLANs | NetBox IPAM (or Infoblox) | P07, P38 |
| Firewall rules | Git YAML, reviewed by PR | P17, P21 |
| Application ↔ server ↔ owner | CMDB | P19 (address objects/tags), P27 (enrichment) |
| Threat indicators | Threat-intel platform | P23 (EDLs) |
| "What is actually configured" | **the device** (observed state, never intent) | drift checks |

!!! warning "Observed ≠ intended"
    Importing every existing firewall rule into Git on day one feels like "having a SoT". Really,
    you've copied all your existing technical debt into a new format. Import it, but then
    review it (P20 helps), and only then declare it intent.

### Brownfield adoption path

1. **Discover.** Import what exists into NetBox/YAML (P01, P06), marked as "unverified".
2. **Reconcile.** Humans fix the obviously wrong data. Reports show the gaps.
3. **Read-only consumers first.** Generate inventories, reports and diagrams from the SoT. Bad data shows up here at zero risk.
4. **Generate, then compare.** Render config from intent and diff it against the device without pushing. The diff is a to-do list.
5. **Enforce.** Only once the diff is clean or explained do you push from the SoT and treat device edits as drift.

## Example: intent in, plan out

The same pattern runs through the whole library. Chapter 8's example is the runnable version
of the planning function. Here is the shape in NetBox terms (**illustrative**: P01 has the
tested implementation):

```python
import pynetbox
nb = pynetbox.api("http://127.0.0.1:8080", token=get_secret("NETBOX_TOKEN").reveal())

intended = {v.vid: v.name for v in nb.ipam.vlans.filter(site="lab-dc1")}   # intent
actual   = parse_show_vlan(run("show vlan brief"))                         # observed
plan     = declarative_plan(actual, intended, prune=False)                 # chapter 8
```

## Common mistakes

- **Two masters.** Someone edits NetBox *and* someone edits the switch. Decide which one wins, and make the other a drift alert.
- **SoT without ownership.** Every data domain needs a team that keeps it correct. Otherwise it rots within a quarter.
- **Over-modelling.** Don't model every knob in NetBox on day one. Model what you generate from. Everything else can stay in templates or defaults.
- **Trusting imported data.** Discovery tools record what *is*, including mistakes.
- **No validation.** A NetBox custom field with free text is how `"10.0.0.0/33"` ends up in a firewall push. Validate before rendering (pydantic, NetBox validators, CI).

## Used by

P01, P07, P08, P19, P38, P42, P45 (all fully SoT-driven).
