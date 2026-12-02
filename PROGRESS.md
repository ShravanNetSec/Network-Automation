# Progress tracker

_Last updated: 2026-11-22 (Phase 1)_

## Phases

| Phase | Scope | Status |
|-------|-------|--------|
| 0 | Scaffold, shared libs, tooling, CI, docs site, lab framework, mocks | ✅ done |
| 1 | Foundations primer, cheat sheets, decision guides, glossary | ✅ done |
| 2 | Tier 1 (P01–P06) | ✅ built and tested; pre-commit/gitleaks re-run + Mermaid mmdc render of new diagrams still pending |
| 3 | Tier 2 + 3 (P07–P16) | ⏳ |
| 4 | Tier 4 Firewalls & Security (P17–P29) | ⏳ |
| 5 | Tier 5 + 6 (P30–P34) | ⏳ |
| 6 | Tier 7 (P35–P39) | ⏳ |
| 7 | Tier 8 + Capstone (P40–P45) | ⏳ |
| 8 | Bonus (P46–P50), if approved | ⏳ |
| 9 | Final QA, cross-links, PDF | ⏳ |

## Phase 0 deliverables

| Item | Status | Validation |
|------|--------|------------|
| Repo layout, `pyproject.toml` (pinned), lock file | ✅ | `pip install -e .[dev,docs]` on Python 3.11.9 (Windows) |
| `netauto_common`: inventory, labguard, logging, secrets, retry, diff, backup, reporting, safety/ChangeRunner, cli | ✅ | ✅ pytest, mypy --strict, ruff, black |
| Mocks: PAN-OS firewall + Panorama (XML + REST), ISE ERS/ANC, NSX Policy, ServiceNow Table API | ✅ | ✅ pytest via FastAPI TestClient; 🧪 not yet exercised with pan-os-python / ciscoisesdk (Phase 4/5) |
| Mock container image + compose stack | ✅ | ✅ image built; Panorama mock container answered `/_mock/health` and keygen |
| Compose: NetBox, Batfish, Prometheus/Grafana | ✅ | ✅ `docker compose config` valid · image tags verified to exist · 🧪 stacks not started |
| containerlab: `core-frr`, `campus-mixed` | ✅ | 🧪 written, not deployed (needs WSL2/Linux; cEOS is user-supplied) |
| Shared Ansible roles: backup, precheck, postcheck, rollback, notify + example playbook | ✅ | ✅ ansible-lint (production profile, 28 files) + `--syntax-check` in a Linux container with the pinned collections · 🧪 not run against devices |
| Jinja2 shared macros | ✅ | ✅ pytest |
| Tools: catalog, build_index, new_project, sync_docs, check_mermaid, tasks | ✅ | ✅ pytest |
| MkDocs Material site (+ Mermaid) | ✅ | ✅ `mkdocs build --strict` · ✅ all 7 Mermaid blocks rendered with mermaid-cli 11.4.2 |
| pre-commit (ruff, black, yamllint, gitleaks, detect-secrets) | ✅ | ✅ all 13 hooks pass; 4 detect-secrets hits reviewed as lab placeholders and recorded in `.secrets.baseline` |
| GitHub Actions CI | ✅ | 🧪 workflow written, not yet run on GitHub (no remote configured) |

## Phase 1 deliverables

| Item | Status | Validation |
|------|--------|------------|
| 17 foundation chapters (concept → diagram → example → mistakes → projects) | ✅ | ✅ `mkdocs build --strict` |
| 8 runnable chapter examples (`docs/00-foundations/examples/`, embedded via snippets) | ✅ | ✅ executed by `tools/tests/test_foundation_examples.py`; the output shown in the docs is the real output |
| 10 cheat sheets | ✅ | ✅ build · 🧪 third-party library snippets (Netmiko, Nornir, NAPALM, pan-os-python, Terraform) are reference snippets, not executed here; they get exercised in the projects that use them |
| 6 decision guides + dependency policy | ✅ | ✅ build |
| Glossary (~60 terms, cross-linked) | ✅ | ✅ build |
| Mermaid diagrams (30 across the site) | ✅ | ✅ all rendered with mermaid-cli 11.4.2 |
| Mock PAN-OS error codes aligned with the documented XML API codes (7, 8, 12, 14, 16, 17, 18) | ✅ | ✅ pytest |

## Project status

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

## Definition of done (per project)

- [ ] Runs end-to-end in dry-run against the lab/mock, with the expected output documented
- [ ] Idempotent (the second run makes no changes)
- [ ] Rollback demonstrated in tests
- [ ] All required Mermaid diagrams render (`make mermaid`)
- [ ] README has all 20 sections
- [ ] Lint and tests pass in CI
- [ ] No secrets in the repo (gitleaks clean)
- [ ] Validation Status is accurate and honest
- [ ] Advancement roadmap has at least 3 concrete next steps per level

## Known gaps / next steps

- **Not committed yet:** git has no `user.name`/`user.email` configured for this repo, so Phases 0 and 1 are staged but uncommitted.
- Phase 2: build P01–P06, one project at a time (code + tests + docs + diagrams), each scaffolded with `python -m tools.new_project`.
- Molecule scenarios for the shared roles are deferred to the projects that use them (P07, P17), where there is a real device or a lab to converge against.
- Coverage note: lines that follow an `await` in the async FastAPI mock handlers show as uncovered
  (a coverage/anyio thread-tracing quirk). The tests exercise them and assert on the results.
