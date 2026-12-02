# 4. APIs for security engineers

This chapter covers the four security platforms you use most and how their APIs actually behave:
the commit model, async jobs, auth and the failure modes.

## PAN-OS and Panorama

### XML API vs REST API

| | XML API (`/api/`) | REST API (`/restapi/v<ver>/`) |
|---|---|---|
| Coverage | **everything**: config, operational commands, commit, jobs, logs, User-ID, import/export | config objects and policies only (plus a few others) |
| Addressing | `xpath` into the config tree | resource + `location` query params |
| Format | XML (form-encoded request params) | JSON |
| Commit/push | yes (`type=commit`) | no: you still commit via the XML API or the GUI |
| Used by | pan-os-python, the `paloaltonetworks.panos` collection, the Terraform provider (largely) | quick integrations, simple CRUD |

The practical answer: **learn the XML API**. It's what the SDKs speak, and it's the only way to
commit, poll jobs, read hit counts and run op commands.

### The request types you'll use

| `type=` | Purpose | Example |
|---|---|---|
| `keygen` | user/password → API key | `type=keygen&user=svc-automation&password=…` |
| `config` | `get` (candidate), `show` (running), `set` (merge), `edit` (replace), `delete`, `move`, `rename` | `action=set&xpath=…/address&element=<entry …>` |
| `op` | operational commands as XML | `cmd=<show><system><info/></system></show>` |
| `commit` | commit candidate (firewall or Panorama) / `action=all` push to devices | `cmd=<commit-all><shared-policy><device-group><entry name="DG-DC"/>…` |
| `export` / `import` | configs, certificates | `category=configuration` (backups) |
| `user-id` | register IP→tag mappings (DAGs) | P19 |

### The commit model: candidate, running, push

```mermaid
stateDiagram-v2
    [*] --> Running
    Running --> Candidate: set / edit / delete (API or GUI)
    Candidate --> Candidate: more edits (any admin!)
    Candidate --> Running: commit (async job)
    Candidate --> Running: revert config (discard)
    state Panorama {
        PanoramaRunning --> DeviceGroups: commit-all / push (async job per device)
    }
    Running --> PanoramaRunning: on Panorama
```

Things that trip people up:

1. **`set` doesn't change the live firewall.** It edits the candidate. Nothing happens until `commit`.
2. **Commit is asynchronous.** You get a job ID and have to poll `show jobs id N` until `status=FIN`, then check `result=OK`.
3. **On Panorama, `commit` only commits to Panorama.** Reaching the firewalls takes a second async step, `commit-all` (push to device groups and templates), with its own job.
4. **The candidate is shared.** If another admin has uncommitted changes, *your* commit includes them. Use partial commits (`<commit><partial><admin><member>svc-automation</member>…`) or config locks, and always check what's pending first.
5. **"There are no changes to commit"** comes back as success with *no job ID*. That's the idempotent path, so handle it.

### Example: the full lifecycle against the mock

```python
--8<-- "ex04_panos_api.py"
```

Output:

```text
PAN-OS 11.1.4
first commit: job 1: OK
second commit: no changes to commit
```

### Auth and least privilege

- Create a dedicated **admin role profile** for automation: XML API (config, op, commit, export as needed) and/or REST API only, with **no Web UI and no CLI**. Bind it to a service account that can only be used from your automation hosts (permitted IPs on the management interface).
- API keys are long-lived. Rotate them, store them in a vault (chapter 12), and set an **API key lifetime** (Device → Setup → Management → Authentication Settings) so a leaked key expires.
- Send the key in the `X-PAN-KEY` header rather than the `key=` query parameter, and use POST, so neither the key nor the XML ends up in URL logs.

## Cisco ISE: ERS and OpenAPI

- **ERS** (External RESTful Services) is CRUD for network devices, endpoints, identity groups, ANC and more, at `https://<ise>:9060/ers/config/<resource>` (also served on 443 in recent releases). It's **disabled by default**: enable it under Administration → Settings → API Settings, and use an account with the **ERS Admin** (read-write) or **ERS Operator** (read-only) group.
- Bodies are wrapped: `{"NetworkDevice": {...}}`. Lists come back as `{"SearchResult": {"total": n, "resources": [...]}}` with paging (`size` max 100, `page`), and `filter=name.EQ.x`.
- Create returns **201 with an empty body**. The new ID is in the `Location` header.
- ISE 3.1+ also ships **OpenAPI** endpoints (`/api/v1/...`) for policy sets, certificates and more. `ciscoisesdk` covers both.
- **ANC** (Adaptive Network Control): `PUT /ers/config/ancendpoint/apply` with a MAC and a policy name (e.g. QUARANTINE). This is the "contain this host" lever in P31.

## VMware NSX: Policy API

- **Declarative, intent-based**: `/policy/api/v1/infra/domains/default/groups/<id>`, `.../security-policies/<id>/rules/<id>`.
- `PATCH` = create-or-merge (idempotent, preferred). `PUT` = full replace, and it **requires the current `_revision`** (optimistic locking). A stale revision gets **412**.
- **Hierarchical API**: one `PATCH /policy/api/v1/infra` with a tree of children can create groups, services and policies in a single transaction. That's ideal for "deploy this whole app's segmentation".
- Config is **realized** asynchronously. Check `realized-state` before you claim success.
- Deleting a group that a rule still references fails. Good. Your cleanup code must handle this (P26).

## Cisco ASA

- Day-to-day automation is **CLI over SSH**: Netmiko, or the `cisco.asa` Ansible collection (`asa_acls`, `asa_ogs` resource modules), with `show running-config` parsing.
- Cisco has deprecated the **ASA REST API** agent and it isn't available on newer platforms/releases. Check the release notes for your version, and don't build new tooling on it.
- For **FTD**, automate the manager instead: the FMC REST API, or FDM for standalone units.
- ASA has no candidate config: every command is live the moment you send it. That's why P24 relies on backup → change → verify → rollback.

## Patterns that apply to all of them

| Concern | Pattern |
|---|---|
| Async operations | submit → get job/task ID → poll with backoff → check the *result*, not just the status |
| Rate limits (429) and busy managers | retry with exponential backoff + jitter (`netauto_common.retry`); never retry auth failures |
| Pagination | loop until no `nextPage` / `result_count` reached; never assume one page |
| Idempotency | read → compare → write only the difference (chapter 8) |
| Concurrency | locks (PAN-OS config/commit locks), `_revision` (NSX), and never two pipelines on one manager at once |
| TLS | verify certificates, even in a lab: use a lab CA rather than `verify=False` |

## Common mistakes

- Treating `status="success"` on a commit request as "committed". It only means "job queued".
- Pushing from Panorama without first checking that the devices are connected and in sync (`show devices connected`).
- Hardcoding `localhost.localdomain` xpaths without understanding them. They're correct on both firewall and Panorama, but vsys and device-group paths differ.
- Using a superuser API key "for now".
- Polling as fast as possible: commits take seconds to minutes. Poll every 2–5 s with a timeout.

## Used by

P17–P31 directly. The mock APIs in `shared/lab/mocks` implement these behaviours (see the [shared library](../shared-library.md#mock-apis)).
