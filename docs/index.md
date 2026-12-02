# Network Automation Project Library

A learning resource, a deployable toolkit and a permanent reference: **50 projects**, from a
NetBox source of truth to firewall policy-as-code, event-driven remediation and branch ZTP.

!!! danger "Safety rule #1"
    Nothing here talks to a real device, cloud account or API. Projects run against
    containerlab, Batfish, LocalStack or the bundled FastAPI mocks, and the shared library's
    **lab guard** blocks non-lab addresses unless you opt out explicitly.
    See the [safety model](shared-library.md#safety-model).

## Start here

1. Pick a track in [Learning paths](learning-paths.md). The **Security Engineer** track starts from firewalls and goes deepest.
2. Read the matching [Foundations](00-foundations/index.md) chapters before each project.
3. Bring up the lab: [Lab guide](lab.md).
4. Keep the [cheat sheets](cheatsheets/index.md) and [decision guides](decision-guides/index.md) open while you work.

## How every project works

```mermaid
flowchart LR
    intent[(Intent YAML / NetBox)]:::ext --> plan[Plan: dry-run diff]:::ro
    plan -->|--apply + approval| change[Backup, change, verify]:::change
    change -->|post-check fails| rb[Automatic rollback]:::destructive
    change --> report[Report + notify]:::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

## Project index

<!-- BEGIN:project-index -->
**Tier 1: Foundations & Operations**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P01 | [Network Source of Truth with NetBox + dynamic inventory](projects/P01-netbox-source-of-truth/README.md) | 🟢 | NetBox, pynetbox, Ansible inventory plugin | ✅ done | ✅ ➖ |
| P02 | [Multi-vendor config backup to Git with diffs and alerts](projects/P02-config-backup-to-git/README.md) | 🟢 | Nornir, Netmiko, NAPALM, GitPython | ✅ done | ✅ 🧪 |
| P03 | [Device health check and facts report (HTML/Excel)](projects/P03-health-check-report/README.md) | 🟢 | NAPALM, pyATS/Genie, Jinja2 | ✅ done | ✅ 🧪 |
| P04 | [Bulk command runner with structured parsing](projects/P04-bulk-command-runner/README.md) | 🟢 | Netmiko, TextFSM, TTP, Genie | ✅ done | ✅ 🧪 |
| P05 | [Secrets and credential management patterns](projects/P05-secrets-management/README.md) | 🟢 | Ansible Vault, HashiCorp Vault, keyring | ✅ done | ✅ 🧪 |
| P06 | [LLDP/CDP discovery and auto-generated topology diagrams](projects/P06-topology-discovery/README.md) | 🟡 | Nornir, N2G, Graphviz, Mermaid | ✅ done | ✅ 🧪 |

**Tier 2: Switching**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P07 | VLAN lifecycle: create/modify/retire with dependency checks | 🟢 | Ansible, cisco.ios, cisco.nxos, arista.eos | ⏳ planned | — |
| P08 | Self-service access ports with 802.1X/MAB templates | 🟡 | Ansible, Jinja2, NetBox | ⏳ planned | — |
| P09 | Interface/STP/err-disable audit and safe remediation | 🟡 | Nornir, Genie | ⏳ planned | — |
| P10 | OS upgrade orchestration with state diff and rollback | 🔴 | Ansible, pyATS | ⏳ planned | — |
| P11 | Campus fabric day-0/day-1 config from intent YAML | 🔴 | Jinja2, Ansible, containerlab | ⏳ planned | — |

**Tier 3: Routing**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P12 | BGP peer provisioning and validation | 🟡 | Ansible, NAPALM, containerlab, FRR | ⏳ planned | — |
| P13 | OSPF/IS-IS compliance and drift detection | 🟡 | Batfish, Nornir | ⏳ planned | — |
| P14 | Prefix-list/route-map management as code | 🟡 | Jinja2, Ansible | ⏳ planned | — |
| P15 | Pre-change what-if: reachability and ACL impact | 🔴 | Batfish, pybatfish | ⏳ planned | — |
| P16 | Network state snapshot and diff around maintenance | 🟡 | pyATS learn/diff | ⏳ planned | — |

**Tier 4: Firewalls & Security**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P17 | Panorama policy-as-code (Ansible + pan-os-python) | 🟡 | paloaltonetworks.panos, pan-os-python, PAN XML/REST API | ⏳ planned | — |
| P18 | Panorama policy-as-code with Terraform (vs Ansible) | 🟡 | Terraform panos provider | ⏳ planned | — |
| P19 | Address/service object and DAG sync from source of truth | 🟡 | pan-os-python, User-ID/tag API, NetBox | ⏳ planned | — |
| P20 | Firewall rule hygiene analyzer (report-only default) | 🔴 | pan-os-python, hit-count API, pandas | ⏳ planned | — |
| P21 | Firewall change-request pipeline: ticket to commit | 🔴 | GitHub Actions, Python, Panorama API, ServiceNow | ⏳ planned | — |
| P22 | PAN-OS HA-aware upgrade and content updates | 🔴 | paloaltonetworks.panos, pan-os-python | ⏳ planned | — |
| P23 | Threat intel to firewall via validated, aged EDLs | 🟡 | Python, FastAPI, MISP/OTX mock | ⏳ planned | — |
| P24 | Cisco ASA ACL/object-group/NAT automation and compliance | 🟡 | cisco.asa, Netmiko | ⏳ planned | — |
| P25 | ASA to Palo Alto migration helper with verification | 🔴 | ciscoconfparse, pan-os-python | ⏳ planned | — |
| P26 | NSX DFW micro-segmentation as code | 🔴 | Terraform NSX-T provider, NSX Policy API | ⏳ planned | — |
| P27 | Firewall incident automation P1/P2/P3 (SOAR pattern) | ⚫ | Python, Panorama API, Slack/Teams webhooks | ⏳ planned | — |
| P28 | FortiGate policy automation (mirrors P17) | 🟡 | fortinet.fortios | ⏳ planned | — |
| P29 | One intent YAML rendered to PAN, ASA, FortiGate, NSX | ⚫ | Python plugins, Jinja2 | ⏳ planned | — |

**Tier 5: NAC & Identity**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P30 | Cisco ISE ERS automation and bulk onboarding | 🟡 | requests, ISE ERS API, ciscoisesdk | ⏳ planned | — |
| P31 | SIEM alert to ISE ANC quarantine with auto-release | 🔴 | ISE ANC API, FastAPI | ⏳ planned | — |

**Tier 6: Cloud & Hybrid**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P32 | AWS network foundation as code (VPC/TGW/SG/Flow Logs) | 🟡 | Terraform AWS, LocalStack | ⏳ planned | — |
| P33 | AWS Security Group and Network Firewall auditing | 🟡 | boto3, Terraform | ⏳ planned | — |
| P34 | Hybrid IPsec VPN: on-prem firewall to AWS from one definition | 🔴 | Terraform, pan-os-python | ⏳ planned | — |

**Tier 7: Validation, Compliance & Observability**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P35 | Golden-config compliance engine with scored reports | 🟡 | Batfish, ciscoconfparse, Jinja2 | ⏳ planned | — |
| P36 | Streaming telemetry: gNMI to Prometheus/Grafana | 🔴 | gNMIc, Telegraf, Prometheus, Grafana | ⏳ planned | — |
| P37 | Event-driven auto-remediation with EDA rulebooks | 🔴 | Event-Driven Ansible | ⏳ planned | — |
| P38 | IPAM/DNS/DHCP: next free IP to DNS to DHCP reservation | 🟡 | NetBox, Infoblox WAPI mock | ⏳ planned | — |
| P39 | Certificate lifecycle on firewalls/load balancers | 🟡 | Python, PAN API, ACME | ⏳ planned | — |

**Tier 8: Platform, CI/CD & Self-Service**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P40 | NetDevOps CI/CD: lint to Batfish to lab to staged deploy | 🔴 | GitHub Actions, containerlab | ⏳ planned | — |
| P41 | AWX/AAP: RBAC, credentials, surveys, workflows | 🟡 | AWX, awx.awx | ⏳ planned | — |
| P42 | Self-service network portal with approval workflow | ⚫ | FastAPI, AWX API | ⏳ planned | — |
| P43 | Read-only ChatOps bot for Slack/Teams | 🔴 | Slack Bolt, Nornir | ⏳ planned | — |
| P44 | Read-only MCP server for AI-assisted network operations | ⚫ | Python MCP SDK, NetBox, pan-os-python | ⏳ planned | — |
| P45 | Capstone: branch zero-touch provisioning end to end | ⚫ | Everything above | ⏳ planned | — |

**Tier 9: Bonus**

| ID | Project | Level | Key tools | Status | Validation |
|----|---------|-------|-----------|--------|------------|
| P46 | F5 BIG-IP AS3 declarative automation | 🟡 | AS3, Ansible | ⏳ planned | — |
| P47 | Cisco Meraki API: SSIDs, firmware, org audits | 🟡 | Meraki Dashboard API | ⏳ planned | — |
| P48 | DR config-restore runbook automation | 🟡 | Ansible, Nornir | ⏳ planned | — |
| P49 | Juniper Junos PyEZ automation | 🟡 | PyEZ | ⏳ planned | — |
| P50 | Compliance evidence pack (ISO 27001 / PCI-DSS mapping) | 🔴 | Python, Jinja2 | ⏳ planned | — |

Legend: 🟢 beginner · 🟡 intermediate · 🔴 advanced · ⚫ capstone · ✅ tested here · 🧪 written for the real platform, not executed · ➖ n/a
<!-- END:project-index -->
