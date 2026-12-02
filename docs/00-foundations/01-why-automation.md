# 1. Why network automation

## Concept

Most network outages and audit findings don't come from exotic bugs. They come from
**inconsistency**: a rule added on one firewall but not its HA peer, a VLAN left on a trunk
after decommissioning, an "any/any temporary" rule that became permanent. Humans are bad at
doing the same thing the same way 500 times. Computers are good at it.

Automation is not about typing faster. It changes **where the truth lives**:

| Manual | Automated |
|---|---|
| The device config *is* the truth | The intended state lives in data (YAML, NetBox, Git), and the device is made to match it |
| Change = an engineer at a CLI | Change = a reviewed edit to data, applied by a tool |
| Audit = screenshots and spreadsheets | Audit = Git history + diffs + logs |
| Rollback = "what did we have before?" | Rollback = restore the last verified backup automatically |

### The maturity model

```mermaid
flowchart LR
    L0[0 Manual<br/>CLI, GUI, copy-paste]:::ext --> L1[1 Scripted<br/>one-off scripts]:::ro
    L1 --> L2[2 Orchestrated<br/>playbooks, checks, rollback]:::change
    L2 --> L3[3 Intent-based<br/>source of truth drives config]:::change
    L3 --> L4[4 Autonomous<br/>closed loop, event-driven]:::destructive
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

| Level | What it looks like | What it gets you | Typical risk |
|---|---|---|---|
| 0 Manual | Panorama GUI, SSH, change tickets with pasted config | flexibility | inconsistency, slow, no audit trail |
| 1 Scripted | a Python script that pulls `show` output from 200 switches | speed for reads | scripts nobody else can run, no safety |
| 2 Orchestrated | Ansible playbooks with check mode, backups, pre/post checks | repeatable changes | automation that does the wrong thing fast |
| 3 Intent-based | NetBox/YAML is the source of truth, and config is *generated* | drift detection, consistency | bad data becomes bad config everywhere |
| 4 Autonomous | events trigger remediation without a human | minutes become seconds | runaway loops, so guardrails are mandatory |

Most organisations should aim for **level 2 everywhere and level 3 where the data is good**.
Level 4 suits narrow, well-understood, reversible actions: bounce a flapping port, quarantine a host that has a confirmed IOC.

!!! tip "Start with reads"
    Your first automation should change nothing: backups (P02), health reports (P03),
    rule-hygiene reports (P20). Reads build trust and data quality, and they carry no outage risk.

## Example: what changes for a firewall rule request

```mermaid
sequenceDiagram
    autonumber
    actor Req as Requester
    participant T as Ticket (ServiceNow)
    participant G as Git (policy YAML)
    participant CI as CI checks
    participant P as Panorama
    Req->>T: "allow app-01 -> db-01 tcp/5432"
    T->>G: PR with 6 lines of YAML (auto-generated)
    G->>CI: lint, duplicate/shadow check, Batfish reachability
    CI-->>G: ✅ / ❌ with the reason
    Note over G: peer review = the change approval
    G->>P: merge, then set + commit + push (job polled)
    P-->>T: job OK, ticket auto-closed with the diff
```

This is project **P21**. Every step that used to be a person copying text is now either data
or a check.

## Measuring it

Pick 2–3 KPIs **before** you start, or you can't prove value later:

- Mean time to implement a standard change (for example, a firewall rule: days → hours)
- Change failure rate (changes that cause an incident or a rollback)
- Config drift count (devices not matching intent)
- Audit evidence effort (hours per audit)

## Common mistakes

- **Automating a broken process.** If nobody agrees how a rule request should look, automating it gives you broken requests faster. Fix the process first, then encode it.
- **Starting with the hardest thing.** Don't make "zero-touch everything" your first project. P45 is the capstone for a reason.
- **No source of truth.** If the script's input is "whatever is on the device now", you've built a copier, not automation.
- **Skipping the safety rails** (chapter 13) "because it's just a small change".
- **One hero writes everything.** Code nobody else can read or run is a new single point of failure. Reviews and docs (chapter 10) are part of the work.

## Used by

All projects. Start with [learning paths](../learning-paths.md).
