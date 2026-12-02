# 2. Tooling landscape

## Concept

There's no single "network automation tool". There are layers, and each project picks one
tool per layer:

```mermaid
flowchart TB
    subgraph trig[Triggers]
        cli([CLI / cron]):::ext
        ci([CI pipeline]):::ext
        ev([Events / webhooks]):::ext
        ui([Portal / ChatOps]):::ext
    end
    subgraph orch[Orchestration: what runs, in what order]
        ans[Ansible / AWX]:::change
        tf[Terraform]:::change
        py[Python scripts / Nornir]:::change
    end
    subgraph conn[Connection / API layer]
        ssh[Netmiko, Scrapli, NAPALM<br/>SSH + CLI]:::ro
        api[pan-os-python, ciscoisesdk,<br/>boto3, REST/XML clients]:::ro
        mdl[ncclient, pygnmi<br/>NETCONF / gNMI]:::ro
    end
    subgraph data[Data]
        sot[(NetBox / YAML / Git)]:::ext
        tpl[Jinja2 templates]:::ro
    end
    trig --> orch --> conn --> dev[(Devices / controllers / cloud)]:::ext
    data --> orch
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

### The main options

| Tool | Model | Best at | Weak at |
|---|---|---|---|
| **Ansible** | procedural playbooks of idempotent modules, agentless | multi-step procedures across many devices; huge vendor collection ecosystem; ops teams can read YAML | complex logic and data transformation; it gets awkward fast |
| **Python** (Netmiko, NAPALM, Nornir) | general code | analysis, parsing, reporting, custom logic, anything with real data structures | you own the structure, tests and safety yourself |
| **Nornir** | a Python framework: inventory + parallel task runner | Ansible-style "run on many hosts" with full Python | smaller ecosystem than Ansible |
| **Terraform** | declarative desired state + a state file | resources with a good provider: AWS, Panorama, NSX, cloud firewalls | ordered procedures, ad-hoc ops, devices without a provider |
| **Vendor SDKs** | language bindings for one API | the deepest coverage of one platform (pan-os-python, ciscoisesdk, boto3) | single-vendor lock-in for your code |
| **Controllers** (Panorama, NSX Manager, DNA Center, FMC) | the vendor's own management plane | the vendor's own lifecycle, at scale | you automate *the controller*, not the devices behind it |

!!! info "You already know two of these"
    **Terraform:** a `plan` is the same idea as Ansible `--check --diff` and this library's
    dry-run. **Panorama:** it already is an orchestration layer. Automating it means
    driving its API (device groups, templates, commit and push) instead of the GUI.

### Decision matrix

| Question | → Choose |
|---|---|
| Is there a mature Terraform provider and is the target "a set of resources"? | **Terraform** (P18, P26, P32) |
| Is it a *procedure* (upgrade, drain, check, change, verify, rollback)? | **Ansible** (P07, P10, P22) |
| Is it analysis/reporting/transform (hit counts, migration, compliance scoring)? | **Python** (P20, P25, P35) |
| Do you need Python logic *and* parallel execution over an inventory? | **Nornir** (P02, P06, P09) |
| Only one vendor, and you need features the generic modules don't expose? | **Vendor SDK** (P17, P19, P30) |

More detail: [Decision guides](../decision-guides/index.md).

## Example: one task, three tools

"Make sure address object `db-01` = 10.10.40.31/32 exists on the firewall":

=== "Ansible"

    ```yaml
    - name: Ensure db-01 exists
      paloaltonetworks.panos.panos_address_object:
        provider: "{{ provider }}"
        name: db-01
        value: 10.10.40.31/32
        state: present        # idempotent: only changes when it differs
    ```

=== "Terraform"

    ```hcl
    resource "panos_address_object" "db_01" {
      name  = "db-01"
      value = "10.10.40.31/32"
    }
    # terraform plan  -> shows the diff; terraform apply -> makes it so
    ```

=== "Python (pan-os-python)"

    ```python
    from panos.firewall import Firewall
    from panos.objects import AddressObject

    fw = Firewall("192.0.2.10", api_key=key)           # lab address
    obj = AddressObject("db-01", "10.10.40.31/32")
    fw.add(obj)
    obj.create()   # pushes to candidate config; fw.commit() makes it live
    ```

All three end in the same API call. They differ in **who tracks state** (Terraform: the
state file; Ansible/Python: the device itself) and **how you express order and logic**.

## Common mistakes

- **Tool tribalism.** "We're an Ansible shop" shouldn't mean writing a 400-line playbook full of `set_fact` gymnastics that 40 lines of Python would do better. Mixing tools is normal: Ansible can call a Python module, and Python can call the Terraform CLI.
- **Two tools owning the same object.** If Terraform manages a Panorama rule and a human or an Ansible play also edits it, every plan shows drift and someone's change gets reverted. Make one tool authoritative per object type.
- **Screen-scraping when an API exists.** Parsing `show` output is fragile. Use the PAN-OS API, NETCONF or REST where they exist, and parse CLI only where they don't (chapter 7).
- **Ignoring the controller.** On managed firewalls, change Panorama, not each firewall. Local changes on a Panorama-managed firewall are drift.

## Used by

All projects. Direct comparisons: **P17 vs P18** (Ansible vs Terraform for Panorama), **P28** (the same design on FortiGate), **P29** (one abstraction, many vendors).
