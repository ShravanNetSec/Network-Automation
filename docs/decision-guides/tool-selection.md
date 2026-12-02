# Choosing the automation tool

```mermaid
flowchart TD
    q1{Is the target a set of resources<br/>with a mature Terraform provider?<br/>cloud, Panorama, NSX}
    q1 -- yes --> q2{Do you need ordered steps,<br/>checks or waits between them?}
    q2 -- no --> tf([Terraform]):::change
    q2 -- yes --> mix([Terraform for resources +<br/>Ansible/Python for the procedure]):::change
    q1 -- no --> q3{Mostly analysis, reporting,<br/>transformation or custom logic?}
    q3 -- yes --> q4{Run across many devices in parallel?}
    q4 -- yes --> nr([Nornir]):::ro
    q4 -- no --> py([Python + SDK / Netmiko]):::ro
    q3 -- no --> q5{An ops procedure across many devices,<br/>maintained by a mixed team?}
    q5 -- yes --> an([Ansible]):::change
    q5 -- no --> py
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
```

| Criterion | Ansible | Python | Nornir | Terraform | Vendor SDK |
|---|---|---|---|---|---|
| Learning curve for network engineers | low | medium | medium | medium | medium |
| Multi-step procedures (upgrade, drain, verify) | ★★★ | ★★ | ★★★ | ★ | ★★ |
| Declarative desired state + drift | ★★ (resource modules) | DIY | DIY | ★★★ | DIY |
| Data transformation / analysis | ★ | ★★★ | ★★★ | ★ | ★★ |
| Multi-vendor breadth | ★★★ | ★★★ | ★★★ | ★★ (provider-dependent) | single vendor |
| Parallelism | forks/serial | DIY | built in | built in | DIY |
| Testability (unit tests) | ★★ (molecule) | ★★★ | ★★★ | ★★ (plan checks) | ★★★ |
| Enterprise UI/RBAC | AWX/AAP | — | — | TFC/TFE | — |

## Recommendations for this learner profile

- **Panorama policy:** Ansible *or* Terraform for policy objects (P17 vs P18 compares them). Python (pan-os-python) for analysis (P20) and anything stateful like hit-count cleanup.
- **AWS networking:** Terraform (you know it already, and it's the strongest fit) (P32).
- **NSX DFW:** Terraform for steady-state policy, Python for reports and audits (P26).
- **ISE:** Python (ERS/SDK). Ansible's ISE collection works, but onboarding logic tends to outgrow YAML (P30).
- **Switch/router fleet ops:** Ansible for changes, Nornir for audits and collection (P07, P09).

## Projects

P17 vs P18 (head-to-head), P24 vs P28 (CLI vs API vendor), P29 (abstraction across all of them).
