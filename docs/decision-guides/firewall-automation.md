# Choosing the firewall automation path (PAN-OS focus)

## Where to make the change

| Managed by Panorama? | Change on | Why |
|---|---|---|
| yes | **Panorama** (device groups / templates), then push | local firewall edits become drift and get overwritten or conflict |
| no | the firewall | |
| mixed (local overrides) | Panorama for shared policy, firewall only for documented local exceptions | keep the exception list small and in Git |

## Which interface

| Need | XML API | REST API | pan-os-python | Ansible `paloaltonetworks.panos` | Terraform `panos` |
|---|---|---|---|---|---|
| CRUD objects and rules | ✅ | ✅ | ✅ | ✅ | ✅ |
| Rule ordering | ✅ `move` | ✅ (`:move` action) | ✅ `.move()` | ✅ `location`/`existing_rule` | ✅ (rule groups / position) |
| Commit / push + job tracking | ✅ | ❌ | ✅ `sync=True` | ✅ commit modules | via provider mechanism / script (check your version) |
| Op commands (HA, sessions, hit counts) | ✅ | ❌ | ✅ `op()` | ✅ `panos_op` | ❌ |
| User-ID / DAG tags | ✅ | ❌ | ✅ `userid` | ✅ | ❌ |
| Import/export (backup/restore) | ✅ | ❌ | ✅ (via xapi) | ✅ `panos_export/import` | ❌ |
| Drift detection | DIY | DIY | DIY | `--check --diff` | ✅ `plan` |
| Best for | escape hatch, learning | quick integrations | analysis, complex logic | procedures, ops teams | steady-state policy as code |

```mermaid
flowchart TD
    a{What are you building?}
    a -- steady-state policy repo,<br/>team knows Terraform --> tf([Terraform panos]):::change
    a -- procedure: upgrade, HA failover,<br/>content update, change window --> an([Ansible panos collection]):::change
    a -- analysis / cleanup / migration /<br/>enrichment / DAG sync --> py([pan-os-python]):::ro
    a -- something none of these model --> x([raw XML API via pan.xapi]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
```

## Other vendors in this library

| Platform | Primary path | Project |
|---|---|---|
| Cisco ASA | CLI via `cisco.asa` resource modules / Netmiko (no candidate config) | P24 |
| Cisco FTD | FMC REST API (not covered in depth) | — |
| FortiGate | `fortinet.fortios` (httpapi / REST) | P28 |
| VMware NSX | Policy API via Terraform (`nsxt` provider) or hierarchical `PATCH` | P26 |
| AWS SG / Network Firewall | Terraform + boto3 audits | P32, P33 |

## Projects

P17 (Ansible + pan-os-python), P18 (Terraform), P20 (analysis), P21 (pipeline), P22 (procedures), P29 (abstraction).
