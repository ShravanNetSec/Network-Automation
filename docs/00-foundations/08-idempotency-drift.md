# 8. Idempotency, declarative vs imperative, and drift

## Concept

**Idempotent:** running it once or ten times leaves the same end state, and every run after the
first reports *no changes*. That property is what makes automation safe to re-run after a
failure, to schedule, and to put in CI.

| | Imperative | Declarative |
|---|---|---|
| You describe | the **steps** ("add VLAN 10") | the **end state** ("VLANs are {1, 10, 20}") |
| The tool | executes the steps | computes the difference and executes only that |
| Re-running | repeats the steps (may fail, duplicate or flap) | does nothing if already compliant |
| Examples | a CLI script; `cli_command`; raw API calls | Terraform; Ansible resource modules (`state: merged/replaced/overridden`); NSX `PATCH`; this library's `plan()` |

```mermaid
flowchart TD
    a[Read current state]:::ro --> b[Compare to desired state]:::ro
    b --> c{Difference?}:::ro
    c -- none --> d([changed=false, nothing sent]):::ro
    c -- yes --> e[Send only the difference]:::change
    e --> f[Re-read and verify]:::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
```

## Example

```python
--8<-- "ex08_idempotency.py"
```

Output:

```text
imperative, 2 runs: 2 commands sent
declarative run 1: changed=True plan=['vlan 10 users', 'vlan 20 voice']
declarative run 2: changed=False plan=[]
drift left behind (VLAN 30): True
with prune=True the plan would be: ['no-vlan 30']
```

### Merge vs replace: the most important decision

Declarative tools give you a choice. Ansible network resource modules make it explicit:

| `state:` | Meaning | Risk |
|---|---|---|
| `merged` | add/update what I list, leave everything else alone | safe; leaves drift (VLAN 30 above) |
| `replaced` | make each listed item exactly like this (per item) | moderate |
| `overridden` | make the whole resource exactly my list, **delete the rest** | **destructive**: anything not in your data is removed |
| `deleted` | remove what I list | destructive |

The library's rule: **start with `merged`, report drift, and only move to `overridden`/prune
once the source of truth is trusted**. Even then, deletions go through the approval gate
(`Plan(destructive=True)`).

### Drift

Drift = actual ≠ intended. Causes: emergency CLI fixes, another tool, a GUI change, a failed
half-applied change. Handle it in stages:

1. **Detect.** A scheduled dry-run shows `exit code 2` (changes pending). That's your drift alarm (P13, P35).
2. **Explain.** The diff, plus who changed it (device logs, Panorama config audit).
3. **Decide.** Either update the intent (the change was right) or re-apply the intent (the change was wrong).

## Where idempotency breaks

- **Non-normalised values.** The device prints `10.0.0.0 255.255.255.0` and your data says `10.0.0.0/24`, so the comparison is always "different". Normalise before comparing.
- **Ordering.** Lists that the device reorders (members, allowed VLANs). Compare as sets where order isn't meaningful, and as lists where it is (firewall rule order, ACL sequence).
- **Volatile fields.** Timestamps, counters, `_revision`, "last changed" lines. The shared `diff.normalise` strips the common ones.
- **Commands that always report change.** `cli_command`, `shell`, `uri` POSTs. Add `changed_when:` with a real condition.
- **Commit with nothing pending.** PAN-OS returns "no changes to commit". Treat it as success, not failure.

## Common mistakes

- Testing only the first run. **Always run twice and assert the second run changed nothing.** It's in every project's definition of done.
- `state: overridden` on the first day against a brownfield device.
- Thinking "the module is idempotent" means the *play* is. One raw `cli_command` breaks it.
- Ignoring drift reports until there are 400 of them.

## Used by

Everywhere. Explicitly: P07 (VLAN lifecycle), P13 (drift), P17 (policy-as-code), P26 (NSX PATCH), P35 (compliance).
