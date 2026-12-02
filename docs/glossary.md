# Glossary

Terms used across the library, with the chapter or project where each one matters most.

AAP / AWX
:   Ansible Automation Platform (Red Hat product) and AWX (its upstream open-source project): a UI/API for running Ansible with RBAC, credentials, schedules and workflows. P41.

ANC (Adaptive Network Control)
:   Cisco ISE feature to apply a policy (quarantine, shut down, port bounce) to an endpoint by MAC/IP via API. P31.

Approval gate
:   A step that blocks a change until a human (or a recorded approval) allows it. In the library: required for destructive plans. [Ch. 13](00-foundations/13-safe-change-design.md).

Batfish
:   An open-source tool that builds a model of the network from configs and answers questions (reachability, ACL impact, routing) without touching devices. P13, P15.

Blast radius
:   The most a single run can affect. Limited by `max_devices`, canary and batch size. [Ch. 13](00-foundations/13-safe-change-design.md).

Candidate config
:   An edited, not-yet-active configuration (PAN-OS, Junos, NETCONF). `commit` activates it. [Ch. 4](00-foundations/04-apis-for-security-engineers.md).

Canary
:   The first device in a change run, changed alone. Its failure stops the run.

Check mode / dry-run
:   Compute and show changes without applying them. The library default.

CI/CD
:   Continuous integration (automatic tests on every change) / continuous delivery or deployment (automated, gated promotion). [Ch. 11](00-foundations/11-cicd.md).

Circuit breaker
:   A limit that stops automated actions when too many fire in a window, escalating to a human. [Ch. 15](00-foundations/15-event-driven-soar.md).

Collection (Ansible)
:   A distributable package of modules, plugins and roles, e.g. `paloaltonetworks.panos`.

Commit-all / push
:   Panorama operation that sends device-group and template config to managed firewalls. An async job.

Confirmed commit
:   A commit that rolls itself back unless confirmed within a timeout (NETCONF, Junos). The best rollback safety net there is.

containerlab
:   A tool that runs network OS containers in topologies defined as YAML. [Ch. 16](00-foundations/16-lab-building.md).

DAG (Dynamic Address Group)
:   PAN-OS address group whose members come from tags (registered via API/User-ID or VM Monitoring), not static lists. P19.

Declarative
:   Describing the end state, not the steps. [Ch. 8](00-foundations/08-idempotency-drift.md).

Device group
:   Panorama container for policy and objects shared by a set of firewalls. Hierarchical.

Drift
:   Actual state ≠ intended state. [Ch. 8](00-foundations/08-idempotency-drift.md).

EDA (Event-Driven Ansible)
:   Rulebooks that map events to actions. P37.

EDL (External Dynamic List)
:   A URL-hosted list of IPs/domains/URLs that a PAN-OS firewall polls and uses in policy. P23.

ERS
:   Cisco ISE External RESTful Services API. [Ch. 4](00-foundations/04-apis-for-security-engineers.md), P30.

FQCN
:   Fully Qualified Collection Name, e.g. `ansible.builtin.copy`. Required by the library's ansible-lint profile.

Genie / pyATS
:   Cisco's test framework (pyATS) and parser/model library (Genie). P09, P16.

gNMI
:   gRPC Network Management Interface: Get/Set/Subscribe on YANG paths. [Ch. 3](00-foundations/03-data-models-formats.md), [14](00-foundations/14-observability.md).

Golden config
:   The approved baseline configuration that devices are compared against. P35.

Hit count
:   How many times a firewall rule matched traffic, with first/last-hit timestamps. P20.

Idempotent
:   Same result however many times it runs. The second run changes nothing.

Intent / intent-based
:   Desired state expressed as data, from which config is generated. [Ch. 5](00-foundations/05-source-of-truth.md).

Inventory
:   The list of devices (and their variables) that automation targets.

Jinja2
:   The templating language used to render config from data. [Ch. 6](00-foundations/06-jinja2.md).

Lab guard
:   `netauto_common.labguard`: refuses non-lab targets unless `NETAUTO_ALLOW_NONLAB=I_UNDERSTAND`.

MCP (Model Context Protocol)
:   A standard for exposing tools and data to LLMs. P44. [Ch. 17](00-foundations/17-ai-in-netops.md).

Molecule
:   Testing framework for Ansible roles (create → converge → idempotence → verify → destroy).

NAPALM
:   Multi-vendor Python library for getters and config merge/replace/rollback.

NETCONF / RESTCONF
:   YANG-model-driven management protocols over SSH (RFC 6241) / HTTP (RFC 8040).

NetBox
:   Open-source DCIM/IPAM, commonly used as a network source of truth. P01.

Nornir
:   Python automation framework: inventory + parallel task execution.

OpenConfig
:   Vendor-neutral YANG data models.

Partial commit
:   PAN-OS commit limited to specific admins' changes or config areas.

Post-check / pre-check
:   Read-only verifications after/before a change.

Resource module (Ansible)
:   A network module that manages one resource declaratively with `state: merged/replaced/overridden/deleted/gathered`.

Rollback
:   Restoring the pre-change state, automatically on failure in the library.

Shadowed rule
:   A firewall rule that can never match because an earlier rule matches all of its traffic. P20.

SoT (source of truth)
:   The authoritative system for intended state. [Ch. 5](00-foundations/05-source-of-truth.md).

SOAR
:   Security Orchestration, Automation and Response. [Ch. 15](00-foundations/15-event-driven-soar.md), P27.

Template (Panorama)
:   Panorama container for network/device settings (interfaces, zones, server profiles). Grouped into template stacks.

Terraform state
:   Terraform's record of the real resources it manages. It must be stored remotely, locked and encrypted.

TextFSM / TTP
:   Template-based parsers that turn CLI text into structured data. [Ch. 7](00-foundations/07-parsing.md).

User-ID
:   PAN-OS mapping of IPs to users (and, via the API, to tags for DAGs).

Vault (Ansible / HashiCorp)
:   Encrypted secret storage: Ansible Vault (files) / HashiCorp Vault (a service). [Ch. 12](00-foundations/12-secrets.md), P05.

xpath (PAN-OS)
:   The path to a node in the PAN-OS config tree, used by the XML API.

YANG
:   A data modelling language for network config and state (RFC 7950).

Zero-hit rule
:   A firewall rule with no recorded hits over a period. A cleanup *candidate*, not proof that it's unused. P20.

ZTP (zero-touch provisioning)
:   A device boots, fetches its config automatically (DHCP options + config server) and onboards itself. P45.
