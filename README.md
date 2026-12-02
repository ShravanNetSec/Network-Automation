# Network Automation Project Library

A self-contained, industry-grade library of **50 network automation projects**: 45 core projects plus 5 bonus.
The firewall and security track goes deepest. The library serves three purposes:

1. **Learning resource.** Each project reads top to bottom like a chapter: problem → design → code → tests → operations.
2. **Deployable toolkit.** Every project uses production patterns: dry-run by default, backups, pre/post checks, automatic rollback, blast-radius limits and approval gates.
3. **Permanent reference.** Everything is searchable and renders as a MkDocs Material site with Mermaid diagrams.

> **Safety rule #1:** nothing in this repo talks to a real device, cloud account or API.
> Everything runs against containerlab, Batfish, LocalStack or the bundled **FastAPI mocks** for
> PAN-OS/Panorama, ISE, NSX and ServiceNow. The shared library's *lab guard* refuses
> non-lab addresses unless you opt out explicitly (see [Safety model](docs/shared-library.md#safety-model)).

## Quick start

Windows (PowerShell) or Linux/macOS. Requires Python 3.11+ and Git. Docker is optional, for the lab.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
python -m pip install -e ".[dev,docs]"
python -m tools.tasks lint test        # same targets as `make lint test`
```

| Task | Linux / macOS / WSL | Windows (no make) |
|------|---------------------|-------------------|
| Install deps + git hooks | `make setup` | `python -m tools.tasks setup` |
| Lint everything | `make lint` | `python -m tools.tasks lint` |
| Offline test suite | `make test` | `python -m tools.tasks test` |
| Ansible lint (in Docker) | `make ansible-lint` | `python -m tools.tasks ansible-lint` |
| Build docs site | `make docs` | `python -m tools.tasks docs` |
| Render-check all Mermaid | `make mermaid` | `python -m tools.tasks mermaid` |
| Start mock APIs | `make lab-up` | `python -m tools.tasks lab-up` |

Ansible and containerlab need a Linux control node. On Windows, use **WSL2 (Ubuntu)**.
See [Lab guide](docs/lab.md).

## How to navigate

| Where | What |
|-------|------|
| [docs/learning-paths.md](docs/learning-paths.md) | Three ordered tracks: Security Engineer, Core Network, NetDevOps/Platform |
| [docs/00-foundations/](docs/00-foundations/index.md) | The "textbook": 17 concept chapters |
| [docs/cheatsheets/](docs/cheatsheets/index.md) | Ansible, Netmiko, Nornir, NAPALM, pan-os-python, PAN XML API, Terraform, Jinja2, Git, regex/TextFSM |
| [docs/decision-guides/](docs/decision-guides/index.md) | "Which tool when?" matrices |
| [docs/shared-library.md](docs/shared-library.md) | `netauto_common`, the mocks and the shared Ansible roles |
| [projects/](projects/) | One folder per project, every one with the same 20-section README |
| [PROGRESS.md](PROGRESS.md) | Live build and validation tracker |

## Project index

The table below is generated from `projects/catalog.yml` and each project's `project.yml`
by `python -m tools.build_index`. Don't edit it by hand.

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

## Repository layout

```
├── docs/                  MkDocs site: foundations, cheat sheets, decision guides, glossary
├── shared/
│   ├── python/netauto_common/  inventory, labguard, logging, secrets, retry, diff, backup, reporting, safety (ChangeRunner)
│   ├── ansible/           roles: backup, precheck, postcheck, rollback, notify + example safe-change playbook
│   ├── templates/         shared Jinja2 macros
│   └── lab/               containerlab topologies, docker-compose stacks, FastAPI vendor mocks
├── projects/              P01 … P50 (scaffolded from projects/_template)
└── tools/                 catalog, index builder, project scaffolder, docs sync, Mermaid checker, task runner
```

## License

MIT. See [LICENSE](LICENSE).
