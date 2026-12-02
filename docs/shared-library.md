# Shared library

Every project builds on three shared pieces, so the safety behaviour is written **once**
and tested once:

| Piece | Path | What it is |
|---|---|---|
| `netauto_common` | `shared/python/netauto_common/` | Python library: inventory, lab guard, logging, secrets, retry, diff, backup, reporting, **ChangeRunner** |
| `netauto_mocks` | `shared/lab/mocks/netauto_mocks/` | FastAPI mocks: PAN-OS firewall + Panorama, ISE ERS/ANC, NSX Policy, ServiceNow |
| Ansible roles | `shared/ansible/roles/` | `backup`, `precheck`, `postcheck`, `rollback`, `notify` + `playbooks/safe_change_example.yml` |
| Jinja2 macros | `shared/templates/macros.j2` | managed banner, interface description, ACL entry, PAN-OS address/member XML |

## Safety model

```mermaid
flowchart TD
    A[targets] --> B{len > max_devices?}
    B -- yes --> X1([BLAST_RADIUS_EXCEEDED: nothing touched]):::destructive
    B -- no --> C[precheck + plan on every device: read-only]:::ro
    C --> D{--apply?}
    D -- no --> X2([dry-run report, exit 0 or 2]):::ro
    D -- yes --> E{any precheck failed?}
    E -- yes --> X3([PRECHECK_FAILED: nothing changed]):::ro
    E -- no --> F{destructive or require_approval?}
    F -- yes --> G{approved?}:::destructive
    G -- no --> X4([APPROVAL_DENIED]):::ro
    G -- yes --> H
    F -- no --> H[canary device first, then batches]:::change
    H --> I[backup, apply, postcheck]:::change
    I -- fail --> J[rollback to backup]:::destructive
    J -- rollback fails --> X5([ROLLBACK_FAILED: halt everything]):::destructive
    J -- ok --> K[skip remaining devices]
    I -- ok --> L([APPLIED, next device]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

| Control | Default | How to change it (deliberately) |
|---|---|---|
| Dry-run | **on** | `--apply` (Python) / `-e apply=true` (Ansible) |
| Lab guard | non-lab IPs/hostnames **blocked** | `NETAUTO_ALLOW_NONLAB=I_UNDERSTAND` (exact value) |
| Blast radius | 10 devices | `--max-devices N` / `max_devices_per_run` |
| Canary | first device alone | `--no-canary` |
| Batch size | 1 | `--batch-size N` / `-e batch_size=N` |
| Stop on failure | on | `ChangePolicy(stop_on_failure=False)` |
| Approval | required when a plan is `destructive` | `--require-approval` makes it required for every change |
| Approval source | TTY prompt: type `APPROVE <change-id>` | CI: `NETAUTO_APPROVED_CHANGE=<change-id>` after PR approval |
| Backups | taken before every change, sha256-verified before restore | `BackupStore(keep=N)` / `backup_keep` |

!!! note "RFC1918 ≠ lab"
    The lab guard allows private ranges because containerlab uses them, but production networks
    use them too. Treat it as a seatbelt, not proof that you're in a lab.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | OK |
| 2 | dry-run found pending changes (a useful CI drift gate) |
| 10 | precheck failed, nothing changed |
| 20 / 21 | change / postcheck failed, **rolled back** |
| 30 | **rollback failed**: page a human |
| 40 / 41 / 42 | approval denied / blast radius exceeded / non-lab target |
| 50 | config error |

## Using the ChangeRunner

A project implements one small class per platform. The runner handles the rest:

```python
from netauto_common.safety import ChangePolicy, ChangeRunner, CheckResult, Plan

class PanosAddressTarget:          # (1)!
    def __init__(self, name, client, desired): ...
    def precheck(self) -> CheckResult: ...        # read-only: HA healthy? no pending commit?
    def plan(self) -> Plan: ...                   # read-only: diff desired vs candidate
    def backup(self) -> str: ...                  # export running config
    def apply(self, plan: Plan) -> None: ...      # set + commit + poll job
    def postcheck(self) -> CheckResult: ...       # job OK? object present in running?
    def rollback(self, backup: str) -> None: ...  # load backup + commit

report = ChangeRunner(ChangePolicy(change_id="CHG0001001", apply=False)).run(targets)
raise SystemExit(report.exit_code)
```

1. The full, tested version arrives in P17. The `FakeDevice` in
   `shared/python/tests/test_safety.py` is a complete working example today.

## Mock APIs

| Mock | Default port | Real API it imitates | Fault injection |
|---|---|---|---|
| `panos` | 8443 | PAN-OS 11.1 XML API (`/api/`) + REST (`/restapi/v11.1/`) | `commit_fail`, `commit_lock`, `rate_limit`, `server_error` |
| `panorama` | 8444 | same, in Panorama mode (device groups, `commit-all`, `show devices connected`) | same |
| `ise` | 9060 | ISE 3.x ERS (`/ers/config/...`) incl. ANC apply/clear | `rate_limit`, `server_error` |
| `nsx` | 8445 | NSX 4.x Policy API (`/policy/api/v1/infra/...`) with `_revision` locking | `rate_limit`, `server_error` |
| `servicenow` | 8446 | Table API (`/api/now/table/...`) | `rate_limit`, `server_error` |

```bash
netauto-mock panos --port 8443            # or: docker compose -f shared/lab/compose/mocks.yml up -d
curl -s -X POST localhost:8443/_mock/faults -H 'content-type: application/json' -d '{"name":"commit_fail","count":1}'
curl -s -X POST localhost:8443/_mock/reset
```

The mock credentials are `admin` / `admin` (lab only; override with `MOCK_USER` / `MOCK_PASSWORD`).

!!! warning "What the mocks are not"
    They follow each real API's URL layout, envelopes, async behaviour and common errors. They are
    **not** emulators: there is no commit validation, policy evaluation or real hit counting. The
    hit-count XML is simplified. Any project result verified only against a mock is marked as such
    in its Validation Status table.

The PAN-OS fixtures deliberately contain hygiene problems for P20 to find: an any/any rule,
a shadowed rule, a zero-hit rule, and unused address and service objects.

## Ansible roles

```yaml
- block:
    - ansible.builtin.include_role: {name: precheck}   # blast radius, window, state assertions
    - ansible.builtin.include_role: {name: backup}     # timestamped + sha256, refuses empty
    - <change task with check_mode: "{{ not (apply | bool) }}">
    - ansible.builtin.include_role: {name: postcheck}  # compares against precheck_state
  rescue:
    - ansible.builtin.include_role: {name: rollback}   # verifies checksum, then restores
    - ansible.builtin.include_role: {name: notify}     # JSONL audit log + optional webhook
```

The full example is `shared/ansible/playbooks/safe_change_example.yml`, which runs with
`serial` and `max_fail_percentage: 0`.
