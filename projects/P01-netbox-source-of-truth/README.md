# P01 · Network Source of Truth with NetBox + dynamic inventory

🟢 **Beginner** · Tier 1: Foundations & Operations · ⏱️ Estimated learning time: 6–8 hours
**Tools:** NetBox 4.1, pynetbox, pydantic, Ansible `netbox.netbox` inventory plugin · **Platforms:** any (NetBox describes them all)

## 1. Validation status

| Check | Result | Notes |
|-------|--------|-------|
| Unit tests (offline, `MemoryBackend`) | ✅ | 41 tests: schema validation, plan, apply, idempotency, drift, orphans, rollback on apply failure and on post-check failure, inventory export, CLI |
| Lint (ruff, black, mypy --strict) | ✅ | |
| **Live NetBox 4.1.7** (`shared/lab/compose/netbox.yml`) | ✅ | `tests/test_live_netbox.py`: apply → idempotent re-plan → inventory export → rollback, against the real REST API. The CLI flow in section 12 was also run against it, and the outputs shown are real |
| `netbox.netbox.nb_inventory` plugin config | ✅ | `ansible-inventory --graph` run in a Linux container (ansible-core 2.17.7, netbox.netbox 3.20.0) against the lab NetBox: site/role/platform/tag groups and `ansible_host` resolved |
| Production NetBox | 🧪 | not applicable here. See the checklist in section 16 |

Legend: ✅ tested in this environment · 🧪 written for the real platform, not executed · ➖ not applicable

## 2. Problem statement

Every other project in this library needs to know *what devices exist, where they are, how to
reach them and what they should look like*. In most teams that knowledge is scattered across
spreadsheets, an IPAM nobody trusts, the Panorama device list and engineers' heads. The
symptoms are familiar:

- Playbooks with hardcoded host lists that drift from reality; scripts run against decommissioned devices.
- Duplicate IP assignments found during an outage, not before.
- Audit asks "list every firewall and its management IP", and it takes a week of reconciliation.
- Automation can't be trusted because its input data can't be trusted.

P01 makes **NetBox the source of truth**: intended state lives in a reviewed YAML file in Git,
a tool reconciles NetBox to it idempotently and safely, and every other tool gets its
inventory *from* NetBox.

## 3. Business value

| Value | How P01 delivers it | KPI to track |
|---|---|---|
| One trusted inventory | every project's inventory is generated from NetBox | % of automation runs using a generated inventory (target 100 %) |
| Data quality before it hurts | the seed is validated (references, VLAN ranges, every IP inside a declared prefix, no duplicate IPs) | invalid-data rejections per month; duplicate-IP incidents (target 0) |
| Reviewable changes to the SoT | seed changes go through PRs, and `plan` shows the exact diff | % of NetBox changes made through Git |
| Drift detection | a nightly `plan` returns exit 2 when someone edits NetBox by hand | drift events per week, mean time to reconcile |
| Safe | dry-run default, no deletes, automatic rollback | failed syncs that left partial data (target 0) |

## 4. Learning objectives

After this project you can:

1. Explain what a source of truth is, and why each data field needs exactly one owner ([chapter 5](../../docs/00-foundations/05-source-of-truth.md)).
2. Model network intent in YAML and **validate** it with pydantic, beyond types: references and IPAM rules.
3. Build an **idempotent reconciler**: desired vs current, field-level diff, dependency-ordered apply.
4. Handle circular references (a device's primary IP) with a deferred second pass.
5. Use the shared **ChangeRunner** for dry-run, post-check and journalled rollback against an API, not just devices.
6. Generate Ansible and Python inventories from NetBox, and use the official `nb_inventory` plugin.
7. Test API automation offline with an in-memory backend, and prove it against the real API with a live test.

## 5. Prerequisites

| Kind | What |
|---|---|
| Knowledge | YAML basics, REST API basics (chapters [3](../../docs/00-foundations/03-data-models-formats.md), [5](../../docs/00-foundations/05-source-of-truth.md), [8](../../docs/00-foundations/08-idempotency-drift.md)) |
| Software | Python 3.11+, this repo installed (`pip install -e ".[dev,projects]"`), Docker for the lab NetBox |
| Optional | Ansible in WSL2/Linux for the `nb_inventory` plugin (`ansible-galaxy collection install -r requirements.yml`) |
| Free lab | the bundled `shared/lab/compose/netbox.yml`; public demo: NetBox Labs' demo instance (read-only, don't push lab data there) |

## 6. Architecture

```mermaid
flowchart LR
    git[(Git: data/lab-seed.yml)]:::ext --> val[validate<br/>pydantic + IPAM rules]:::ro
    val --> plan[plan<br/>desired vs current]:::ro
    nb[(NetBox REST API)]:::ext -->|read| plan
    plan --> cr{ChangeRunner<br/>--apply?}
    cr -->|dry-run| rpt([diff report, exit 2]):::ro
    cr -->|apply| app[apply in dependency order<br/>journal every write]:::change
    app -->|write| nb
    app --> post{post-check:<br/>re-plan empty?}
    post -- no --> rb[rollback from journal]:::destructive
    nb -->|export| inv[(Ansible / netauto inventories)]:::ro
    inv --> other([P02-P45 consume it]):::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

Details: [docs/architecture.md](docs/architecture.md).

## 7. Workflow

```mermaid
flowchart TD
    s([make check / apply]) --> v{seed valid?}
    v -- no --> e50([exit 50: every error listed]):::destructive
    v -- yes --> pre{NetBox reachable<br/>and version ≥ 4?}
    pre -- no --> e10([exit 10: nothing changed]):::ro
    pre -- yes --> pl[plan: creates + field-level updates<br/>+ orphan report]:::ro
    pl --> emp{plan empty?}
    emp -- yes --> ok([exit 0: in sync]):::ro
    emp -- no --> mode{--apply?}
    mode -- no --> e2([exit 2: show diff]):::ro
    mode -- yes --> appr{--require-approval?}
    appr -- yes --> gate{approved?}:::destructive
    gate -- no --> e40([exit 40]):::ro
    gate -- yes --> bk
    appr -- no --> bk[JSON backup of current state]:::change
    bk --> ap[apply: parents first,<br/>primary IPs last]:::change
    ap -- write error --> rb1[rollback journal]:::destructive --> e20([exit 20])
    ap --> pc{re-plan empty?}
    pc -- no --> rb2[rollback journal]:::destructive --> e21([exit 21])
    pc -- yes --> done([exit 0: applied]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

## 8. Sequence

```mermaid
sequenceDiagram
    actor Eng as Engineer
    participant G as Git (PR)
    participant P as p01_netbox_sot
    participant N as NetBox API
    participant A as Other projects
    Eng->>G: edit data/lab-seed.yml, open PR
    G->>P: CI: validate + plan
    P->>N: GET status, GET every managed endpoint
    P-->>G: plan posted on PR (exit 2)
    Eng->>G: review + merge
    G->>P: apply --change-id CHG...
    P->>N: POST/PATCH in dependency order
    P->>N: GET again (post-check re-plan)
    alt post-check fails
        P->>N: DELETE created, PATCH restored fields
    end
    P-->>Eng: result + exit code
    A->>N: inventory export / nb_inventory
```

## 9. State / decision diagram: an object's lifecycle in NetBox

```mermaid
stateDiagram-v2
    [*] --> Absent
    Absent --> Managed: in seed → create (tagged netauto-managed)
    Unmanaged --> Managed: in seed with the same key → adopted (updated, tag added)
    Managed --> Managed: seed or NetBox changed → field-level update
    Managed --> Orphan: removed from seed (still tagged)
    Orphan --> Absent: human deletes in UI after review
    Orphan --> Managed: added back to seed
```

## 10. Lab topology

NetBox only needs its own stack. The *data* describes the shared containerlab topologies and
the mock firewall:

```mermaid
flowchart LR
    spine1[spine1 · SR Linux<br/>172.20.20.10]:::ext --- leaf1[leaf1 · cEOS<br/>172.20.20.11 · canary]:::ext
    spine1 --- leaf2[leaf2 · cEOS<br/>172.20.20.12]:::ext
    r1[r1 · FRR<br/>172.20.20.21]:::ext ---|10.0.12.0/30| r2[r2 · FRR<br/>172.20.20.22]:::ext
    fw[pa-lab-01 · PA-VM mock<br/>192.0.2.10 → 127.0.0.1:8443]:::ext
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

Bring up NetBox: [lab/README.md](lab/README.md) (`make lab`).

## 11. Code walkthrough

| File | Role |
|---|---|
| `data/lab-seed.yml` | the intent: tags, site, manufacturers, roles, platforms, types, VLANs, prefixes, devices with interfaces and IPs |
| `src/p01_netbox_sot/model.py` | pydantic schema. `Seed._references` checks every cross-reference and IPAM rule and lists **all** errors at once |
| `src/p01_netbox_sot/backend.py` | `Backend` protocol, `ENDPOINTS` dependency order, `MemoryBackend` |
| `src/p01_netbox_sot/pynetbox_backend.py` | real NetBox: `flatten()` + retry on 429/5xx + lab guard on the URL |
| `src/p01_netbox_sot/sync.py` | desired state, current state, plan, `Applier` (journal + rollback), `NetBoxSyncTarget` |
| `src/p01_netbox_sot/inventory.py` | NetBox → Ansible / netauto inventories |
| `src/p01_netbox_sot/cli.py` | subcommands and exit codes |

### Key snippet 1: comparing logical, not raw, records (`sync.build_plan`)

```python
for ep in ENDPOINTS:                                   # (1) parents before children
    for key, want in desired[ep].items():              # (2) key = slug / name / "site/vid"
        rid = k2i[ep].get(key)                         # (3) does NetBox already have it?
        if rid is None:
            changes.append(Change(ep, key, "create", want))
            continue
        have = to_logical(ep, current.flat[ep][rid],   # (4) IDs → Ref(endpoint, key),
                          list(want), current.id_to_key)#     only the fields we manage
        diff = {f: (have[f], want[f]) for f in want if have[f] != want[f]}
        if diff:                                       # (5) nothing different → nothing to do
            changes.append(Change(ep, key, "update", want, diff, rid))
```

1. `ENDPOINTS` is ordered so a device's site, role and type always exist first.
2. Keys are portable. The same seed works on any NetBox, whatever its database IDs are.
3. An existing object with the same key is **adopted**, never duplicated.
4. Comparing logical forms means a site referenced as ID 3 in NetBox equals `Ref("dcim.sites", "lab-dc1")` in the seed.
5. This is idempotency: the second run produces an empty plan and makes zero writes (tested).

### Key snippet 2: the circular reference (`Applier.apply`)

```python
later = DEFERRED.get(c.endpoint, set())                # {"primary_ip4"} for devices
now = {f: v for f, v in c.desired.items() if f not in later}
self._write(c, now)                                    # create the device without a primary IP
...
for c, fields in deferred:                             # after interfaces and IPs exist:
    c.rid = self.k2i[c.endpoint][c.key]
    self._write(c, fields)                             # set primary_ip4
```

A device's primary IP is an IP object, assigned to an interface, which belongs to the device. That
can't be created in one pass, so the field is deferred until everything it points at exists.

### Key snippet 3: journalled rollback

```python
self.updated.append((c.endpoint, rid, {f: before.get(f) for f in data}))   # old values
...
def rollback(self) -> None:
    for ep, rid, old in reversed(self.updated):  self.backend.update(ep, rid, old)
    for ep, rid in reversed(self.created):       self.backend.delete(ep, rid)   # children first
```

## 12. Step-by-step execution

```bash
cd projects/P01-netbox-source-of-truth
python -m p01_netbox_sot validate                  # 1. validate the intent (no NetBox needed)
```
```text
seed OK: 6 devices, 4 prefixes, 3 vlans
```

```bash
python -m p01_netbox_sot --memory plan             # 2. offline dry-run against an empty in-memory NetBox
```
```text
[would_change] netbox: 54 create, 0 update, 0 orphan(s)
+ extras.tags netauto-managed
+ extras.tags canary
+ dcim.sites lab-dc1
...
+ ipam.ip_addresses 192.0.2.10/24
dry-run: nothing was changed (use --apply)          # exit code 2
```

```bash
make lab                                           # 3. real NetBox (see lab/README.md for the token)
export NETBOX_URL=http://127.0.0.1:8080 NETBOX_TOKEN=...
python -m p01_netbox_sot plan                      # 4. dry-run against real NetBox
python -m p01_netbox_sot apply --change-id CHG0001 # 5. apply
```
```text
[applied] netbox:
+ extras.tags netauto-managed
...
1 device(s) changed                                 # exit code 0 ("device" = the NetBox target)
```

```bash
python -m p01_netbox_sot plan                      # 6. idempotency: nothing left to do
```
```text
[no_change] netbox:
dry-run: nothing was changed (use --apply)          # exit code 0
```

```bash
make inventory                                     # 7. generate inventories for the other projects
ansible-inventory -i inventory/from-netbox.yml --graph          # (WSL/Linux)
ansible-inventory -i inventory/netbox_inventory.yml --graph      # official plugin (WSL/Linux)
```

**Try drift:** edit the site description in the NetBox UI, then run `plan`:
```text
[would_change] netbox: 0 create, 1 update, 0 orphan(s)
~ dcim.sites lab-dc1: description: 'edited by hand in the UI' -> 'containerlab + mock lab'
```

## 13. Testing

```bash
make test                                           # offline: 41 tests, coverage gate 80 %
NETBOX_URL=... NETBOX_TOKEN=... pytest -m lab tests # live NetBox lifecycle test
```

| Test file | Covers |
|---|---|
| `test_model.py` | the real seed is valid; 11 reference/IPAM errors; 8 field-validation errors |
| `test_sync.py` | plan order, dry-run writes nothing, apply + **zero-write second run**, drift, field-level updates incl. primary IP moves, orphans never deleted, adoption of existing objects, **rollback on write failure** (state identical to before), **rollback on post-check failure**, prechecks |
| `test_inventory_cli.py` | Ansible groups/vars, netauto inventory loads through the lab guard, filtering, `flatten()`, every CLI subcommand and exit code |
| `test_live_netbox.py` | the full lifecycle against a real NetBox (skipped unless `NETBOX_URL`/`NETBOX_TOKEN` are set) |

**Extend:** to add an object type (e.g. `dcim.racks`), add it to `ENDPOINTS` (in dependency order),
the seed model, `desired_state`, `_key_of` and `REFS`, then add a test that plans, applies and re-plans it.

## 14. Safety controls

| Control | Implementation |
|---|---|
| Dry-run default | `plan` never writes. `apply` is a separate subcommand that requires `--change-id` |
| Input validation | invalid seed → exit 50 before any API call |
| Lab guard | `PynetboxBackend` refuses non-lab URLs unless `NETAUTO_ALLOW_NONLAB=I_UNDERSTAND` |
| No deletes | orphans are reported, never removed |
| Blast radius | one target (NetBox) per run; only fields P01 manages are ever written |
| Approval gate | optional `--require-approval` (CI: `NETAUTO_APPROVED_CHANGE`) |
| Backup | JSON snapshot of all managed endpoints before writes |
| Post-check | re-plan must be empty, otherwise rollback |
| Rollback | journal: delete created objects (children first), restore updated fields |
| Retries | 429/502/503/504 retried with backoff. Auth/validation errors are never retried |

## 15. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `exit 50` `Input should be a valid string ... input_value=795548` | YAML read an all-digit colour as an integer | quote it: `color: "795548"` ([chapter 3](../../docs/00-foundations/03-data-models-formats.md)) |
| `exit 50 ... is not inside any declared prefix` | IP outside every `prefixes` entry | add the prefix, or fix the IP: P01 enforces IPAM consistency |
| `exit 10 NetBox unreachable` | NetBox not up yet (first start runs migrations for about 2–3 min) | `docker compose ... ps`; wait for `healthy` |
| `exit 10 NetBox 3.x < 4.x` | P01 targets the NetBox 4 data model (`role`, not `device_role`) | upgrade NetBox or pin an older P01 |
| `403 Invalid token` | wrong or expired `NETBOX_TOKEN` | use `SUPERUSER_API_TOKEN` from `netbox.env` or create a token in the UI |
| `NonLabTargetError` | URL isn't a lab address | intended for prod? set `NETAUTO_ALLOW_NONLAB=I_UNDERSTAND` deliberately |
| Plan always shows the same update | NetBox normalises a value differently (e.g. trailing spaces, case in slugs) | fix the seed to the normalised form; the diff shows both values |
| `400 ... slug already exists` | an object with the same *slug* but a different *name* (or vice versa) exists | keys are slugs: align the seed with the existing object, or rename it in NetBox |
| Postgres `password authentication failed` (lab) | `DB_PASSWORD` ≠ `POSTGRES_PASSWORD` in `netbox.env` | regenerate with `make_netbox_env.py --force`, then `down -v` and `up -d` |
| `Bind for 127.0.0.1:8080 failed: port is already allocated` | another service uses the port | `NETBOX_PORT=8090 docker compose ... up -d` and update `NETBOX_URL` |
| An orphan you didn't expect | the object was removed from the seed (or renamed: a new key) | renamed? update the existing object's slug in NetBox to the new key, so it's adopted |
| `nb_inventory` fails with an HTML `Bad Request (400)` | NetBox (Django) rejects the `Host` header, e.g. `host.docker.internal` from a container | add the name to `ALLOWED_HOSTS` (the lab generator includes `netbox` and `host.docker.internal`) |
| Rollback left an object behind (older versions) | the API created it, but the client failed before seeing the response (timeout or parse error), so it was never journalled | fixed: rollback also re-reads NetBox and removes anything this run attempted to create that wasn't there before. **Found by the live test**, see below |
| `nb_inventory` returns no hosts | devices lack a primary IP or the `netauto-managed` tag | run `apply`, check `device_query_filters` |
| Slow on a large NetBox | `list()` reads whole endpoints | Level 3: filter by tag/site server-side (roadmap) |

### Lessons from the live test

The first run against real NetBox failed where all 38 offline tests passed. `flatten()` treated
the top-level record (which also has `id`, `url` and `display`) as a nested reference and collapsed
it into its ID. Worse, the POST had already succeeded, so the rollback journal never saw the new
object and left it behind. Both fixes now have regression tests
(`test_flatten_record_keeps_top_level_fields`,
`test_rollback_sweeps_objects_created_server_side_but_not_seen_by_client`). The point: **an
in-memory fake proves your logic, and only the real API proves your assumptions about it**
([chapter 9](../../docs/00-foundations/09-testing-pyramid.md)).

## 16. Production deployment checklist

- [ ] NetBox is backed up (`pg_dump` + media) and restore is tested; P01's JSON backup isn't a substitute
- [ ] Dedicated **service account** with an API token restricted to the needed object types (NetBox permissions: add/change on these endpoints, **no delete**)
- [ ] Token in a vault (P05), injected as `NETBOX_TOKEN`, with a rotation schedule
- [ ] TLS with a trusted CA (`verify_tls` is on by default)
- [ ] The seed lives in a protected Git branch; CI runs `validate` + `plan` on every PR and posts the diff
- [ ] `apply` runs only from the pipeline, after merge, with a change ID
- [ ] Nightly `plan` as a drift alarm, with alerting on exit 2/20/21/30
- [ ] Data ownership agreed: which team owns which part of the seed (CODEOWNERS)
- [ ] Brownfield: import existing data first (see the roadmap), reconcile, *then* enforce
- [ ] The `netauto-managed` tag is reserved: humans don't add it by hand

## 17. Advancements roadmap

```mermaid
flowchart LR
    L1[Level 1<br/>seed → NetBox sync<br/>+ inventory export]:::ro --> L2[Level 2: Enhance<br/>more object types, brownfield import,<br/>custom fields, cables]:::change
    L2 --> L3[Level 3: Scale<br/>CI/PR plans, server-side filters,<br/>webhooks → downstream automation]:::change
    L3 --> L4[Level 4: Intelligent<br/>discovery reconciliation,<br/>anomaly detection on data quality]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

- **Level 2 (Enhance)**
  1. Brownfield `import` subcommand: read NetBox and write a seed file (round-trip) so existing data becomes reviewable intent.
  2. More object types: racks, cables (with P06 discovery), VRFs, circuits, custom fields (e.g. `mgmt_port` instead of lab overrides).
  3. Split the seed into per-site files with an `include:` mechanism, plus a JSON Schema for editor autocompletion.
- **Level 3 (Scale)**
  1. A GitHub Actions job that posts the `plan` on every PR and applies on merge (pattern from [chapter 11](../../docs/00-foundations/11-cicd.md), built in P40).
  2. Server-side filtering (`?tag=netauto-managed`) and pagination tuning for NetBox instances with 100k+ objects; bulk create/update calls.
  3. NetBox webhooks / event rules → trigger downstream automation (P07 VLAN push, P45 ZTP) when intent changes.
- **Level 4 (Intelligent)**
  1. Compare discovered reality (P06 LLDP, P02 configs) with NetBox and auto-open PRs that fix the *seed* when reality is right.
  2. Data-quality scoring and anomaly detection (devices without owners, IPs outside expected pools, naming-convention outliers).
  3. Natural-language queries over NetBox through the read-only MCP server (P44).

## 18. Related projects

| Relation | Projects |
|---|---|
| Prerequisite | none. This is the starting point. Read [chapters 3, 5, 8](../../docs/00-foundations/index.md) |
| Uses P01's inventory | P02 (backup), P03 (health), P04 (bulk commands), P06 (discovery), P07 (VLANs) |
| Extends P01 | P08 (port provisioning from NetBox), P19 (firewall objects from SoT), P38 (IPAM/DNS/DHCP), P45 (ZTP from NetBox intent) |

## 19. Interview & real-world Q&A

1. **What's a source of truth, and can you have more than one?** It's the authoritative system for *intended* state. You can have several, but each data field must have exactly one owner: NetBox for devices and IPs, Git for firewall rules, the CMDB for app ownership.
2. **Why not just let engineers edit NetBox in the UI?** You can, for fields P01 doesn't manage. For managed data, Git gives review, history and a diff before the change. UI edits to managed fields show up as drift in the next `plan`.
3. **How do you make a NetBox sync idempotent?** Compare desired and current state per field using portable keys (slugs, names), not IDs, and write only the differences. The second run must make zero writes, and that's tested.
4. **How do you handle object dependencies and circular references?** Apply in dependency order (tags → sites → … → IPs) and defer fields that point "backwards", like `primary_ip4`, to a second pass.
5. **Why doesn't P01 delete objects that are missing from the seed?** Deletion from a SoT is destructive: a typo in the seed could wipe devices. Orphans are reported for a human decision, and the managed tag limits the report to objects automation owns.
6. **How do you bring an existing NetBox under management?** Adopt by key: an existing object with the same slug or name is updated, not duplicated. Start by importing NetBox into a seed (Level 2), review it, then enforce.
7. **How do you test API automation without the API?** Put all API access behind a small interface, implement an in-memory version for unit tests, and keep a live integration test for the real API.
8. **Static inventory export or the `nb_inventory` plugin?** The plugin is always current and needs no generation step. The export is useful where Ansible plugins can't run (pure Python tools, air-gapped runners), and it can be committed for audit.
9. **What NetBox permissions should the automation account have?** Add/change on exactly the object types it manages, no delete, and no admin. Tokens can be restricted to write or read-only.
10. **What breaks most often in production?** Data quality (duplicates, wrong slugs), version changes in the NetBox data model (`device_role` → `role` in 4.0), and token expiry. Hence validation, a version precheck and secret management.

## 20. References

- NetBox documentation: <https://netboxlabs.com/docs/netbox/>
- NetBox REST API guide: <https://netboxlabs.com/docs/netbox/en/stable/integrations/rest-api/>
- pynetbox: <https://pynetbox.readthedocs.io/>
- netbox-docker (the image used in the lab): <https://github.com/netbox-community/netbox-docker>
- Ansible `netbox.netbox.nb_inventory`: <https://docs.ansible.com/ansible/latest/collections/netbox/netbox/nb_inventory_inventory.html>
- pydantic validators: <https://docs.pydantic.dev/latest/concepts/validators/>
