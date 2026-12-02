# 15. Event-driven automation and SOAR

## Concept

Everything so far was *run by a person or a pipeline*. Event-driven automation is *run by
the network*: an event arrives, a rule matches, an action runs.

```mermaid
flowchart LR
    subgraph src[Event sources]
        sys[syslog]:::ext
        trap[SNMP traps]:::ext
        siem[SIEM alerts]:::ext
        tel[telemetry thresholds]:::ext
        wh[webhooks: tickets, chat]:::ext
    end
    src --> bus[(event bus / queue<br/>Kafka, webhook receiver)]:::ext
    bus --> eng[Rules engine<br/>EDA rulebook / SOAR playbook]:::ro
    eng --> dd{dedup, throttle,<br/>circuit breaker}:::ro
    dd --> ro[Read-only action:<br/>enrich, diagnose, ticket]:::ro
    dd --> ch[Change action:<br/>bounce port, quarantine]:::change
    ch --> gate{approval needed?}:::destructive
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

### Event-Driven Ansible (EDA) in one screen

```yaml
- name: Network events
  hosts: all
  sources:
    - ansible.eda.webhook: {host: 0.0.0.0, port: 5000}
  rules:
    - name: BGP neighbour down -> collect diagnostics
      condition: event.payload.type == "BGP_ADJCHANGE" and event.payload.state == "Idle"
      throttle: {once_within: 5 minutes, group_by_attributes: [event.payload.host]}
      action:
        run_job_template: {name: bgp-diagnostics, organization: netops}   # read-only
```

A **rulebook** is sources + rules (condition → action). EDA hands actions to playbooks or AWX job templates.

### SOAR for security engineers

SOAR (Security Orchestration, Automation and Response, e.g. Cortex XSOAR, Splunk SOAR) applies
the same idea to incidents: alert → **enrich** (logs, asset owner, threat intel, HA state) →
**triage** (severity routing) → **respond** (ticket, notify, contain) → **close** with evidence.
P27 builds a small SOAR-style flow for firewall incidents, and P31 builds SIEM → ISE ANC quarantine.

### Severity routing

```mermaid
stateDiagram-v2
    [*] --> Received
    Received --> Enriched: add context
    Enriched --> P1: outage / active compromise
    Enriched --> P2: degraded / likely malicious
    Enriched --> P3: informational
    P1 --> Contain: approval (or pre-approved playbook)
    P2 --> Ticket
    P3 --> Ticket
    Contain --> Ticket
    Ticket --> [*]
```

## Example: rules, dedup and a circuit breaker

```python
--8<-- "ex15_event_rules.py"
```

Output:

```text
bgp-down: collect diagnostics + notify r1:10.0.12.2
bgp-down: duplicate of r1:10.0.12.2, suppressed
intf-flap: shutdown + ticket sw1:Gi1/0/7 (queued for approval)
bgp-down: collect diagnostics + notify r2:10.9.9.9
bgp-down: collect diagnostics + notify r3:10.9.9.9
bgp-down: rate limit hit -> page a human instead
```

The last line is the important one. When many devices report the same failure at once, the cause
is probably upstream (a core link, a route reflector, a bad push). Running 50 automated
"fixes" in parallel makes it worse. The circuit breaker stops and escalates to a human.

### Rules for auto-remediation

1. **Read-only actions can be fully automatic.** Enrichment, diagnostics collection and tickets are always safe.
2. **Change actions must be small, reversible and well understood.** Bounce one port, shut one flapping link, quarantine one confirmed host.
3. **Every action has a dedup key, a throttle and a global circuit breaker.**
4. **Destructive or high-impact actions need approval**, or a playbook pre-approved by the CAB with an explicit scope.
5. **Auto-release.** Quarantines and shutdowns carry an expiry or a review task (P31), so a forgotten auto-action doesn't become permanent.
6. **Log everything** with the triggering event ID, so post-incident review can reconstruct what the automation did.

## Common mistakes

- **Automation storms:** a remediation that causes the event that triggers the remediation.
- **No idempotency in actions.** The same event delivered twice (at-least-once queues) runs the action twice.
- **Trusting the event blindly.** A spoofed syslog message shouldn't be able to shut your core links. Authenticate the sources and validate the payloads.
- **Auto-quarantine with no release path.**
- **Building SOAR before you have good enrichment data.** Triage quality depends on context: CMDB, owners, asset criticality (chapter 5).

## Used by

P23 (threat intel → EDL), P27 (firewall incidents), P31 (SIEM → ISE ANC), P37 (EDA remediation), P43 (ChatOps).
