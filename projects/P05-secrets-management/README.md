# P05 · Secrets and credential management patterns

🟢 **Beginner** · Tier 1: Foundations & Operations · ⏱️ Estimated learning time: 5–7 hours
**Tools:** HashiCorp Vault (KV v2, AppRole, policies), hvac, Ansible Vault, `community.hashi_vault`, OS keyring · **Platforms:** PAN-OS API keys (rotation example); applies to every project

## 1. Validation status

| Check | Result | Notes |
|-------|--------|-------|
| Unit tests | ✅ | 14 tests, 95 % coverage: KV v2 semantics, provider chain, hvac adapter, rotation dry-run/apply/**rollback on post-check and on apply failure**, prechecks, audit rules incl. gitignore awareness, CLI |
| Lint (ruff, black, mypy --strict; ansible-lint production profile) | ✅ | |
| **Real HashiCorp Vault 1.18.2** (dev mode, `shared/lab/compose/vault.yml`) | ✅ | AppRole login, read, **policy boundary enforced (403 Forbidden outside `secret/netauto/*`)**, rotation end-to-end with the dockerized PAN-OS mock |
| **Ansible**: Ansible Vault file + `community.hashi_vault` lookup | ✅ | playbook run in a Linux container (ansible-core 2.17.7, collection 6.2.0) against the lab Vault over AppRole |
| Repo audit of this repository | ✅ | `0 finding(s)` |
| Production Vault (HA, TLS, auto-unseal, audit device) | 🧪 | see section 16. The dev server shows the APIs, not the operations |

Legend: ✅ tested in this environment · 🧪 written for the real platform, not executed · ➖ not applicable

## 2. Problem statement

Every automation project needs credentials, and most early automation stores them badly:
`password: Cisco123` in `group_vars`, an `.env` committed "just once", a superuser PAN-OS API
key shared by five scripts and never rotated, Ansible Vault files decrypted on a jump host. The
consequences show up as audit findings ("hardcoded credentials in repository"), as incidents
(leaked key in a public repo), and as fragility (rotating one password breaks ten scripts).

P05 shows the patterns the rest of the library relies on:

- **One call** in code (`get_secret("PANOS_API_KEY")`), with the source decided by configuration: env, file, keyring or HashiCorp Vault.
- **Machine identity** (AppRole) with a **least-privilege policy**, instead of a personal or root token.
- **Rotation as a safe change**: dry-run, apply, post-check, rollback (Vault keeps versions).
- **Ansible**: Ansible Vault for at-rest encryption, HashiCorp Vault lookups for runtime secrets.
- A **report-only audit** that catches the practice mistakes scanners miss.

## 3. Business value

| Value | KPI |
|---|---|
| Fewer secrets in repos and on disks | audit findings for hardcoded credentials (target 0) |
| Shorter exposure window | API key age (rotation interval) |
| Rotation without outages | rotations that needed a rollback; consumers broken by a rotation (target 0) |
| Traceability | % of automation secrets read via an identity with an audit trail |

## 4. Learning objectives

1. Explain env vars vs `*_FILE` vs keyring vs Ansible Vault vs HashiCorp Vault, and when each fits ([chapter 12](../../docs/00-foundations/12-secrets.md)).
2. Use **Vault KV v2**: versions, reads, writes, rollback by re-writing an old version.
3. Configure **AppRole** and a **policy**, and prove the boundary holds.
4. Plug Vault into the shared `get_secret` provider chain without changing calling code.
5. Treat **rotation** as a ChangeRunner change with pre/post checks and rollback.
6. Use **Ansible Vault** and the **`community.hashi_vault`** lookup with `no_log`.
7. Audit a repository for secret-handling *practices*, respecting `.gitignore`.

## 5. Prerequisites

| Kind | What |
|---|---|
| Knowledge | [chapter 12](../../docs/00-foundations/12-secrets.md), [chapter 13](../../docs/00-foundations/13-safe-change-design.md) |
| Software | this repo with `pip install -e ".[dev,projects]"` (hvac, keyring); Docker; Ansible in WSL2/Linux or a container for the playbook |
| Lab | `shared/lab/compose/vault.yml` (Vault dev) + `mock-panos`. Free alternative: HashiCorp's own Vault dev server binary |

## 6. Architecture

```mermaid
flowchart LR
    code[automation code<br/>get_secret NAME]:::ro --> chain{provider chain}:::ro
    chain --> env[env / *_FILE]:::ext
    chain --> vp[VaultProvider<br/>secret-map.yml]:::ro
    chain --> kr[OS keyring]:::ext
    vp --> kv[(Vault KV v2<br/>secret/netauto/*)]:::ext
    ar[AppRole login<br/>role_id + secret_id]:::ro --> kv
    pol[policy netauto-p05]:::destructive -.limits.-> kv
    rot[PanosKeyRotation<br/>ChangeRunner target]:::change --> kv
    rot --> fw[(PAN-OS API)]:::ext
    ans[Ansible: Ansible Vault vars +<br/>hashi_vault lookup]:::ro --> kv
    aud[audit: report-only repo scan]:::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

Details: [docs/architecture.md](docs/architecture.md).

## 7. Workflow: key rotation

```mermaid
flowchart TD
    s([rotate --device fw]) --> pre{Vault readable?<br/>user/password/api_key present?<br/>current key works?}
    pre -- no --> e10([exit 10: investigate first]):::ro
    pre -- yes --> plan[plan: api_key vN → vN+1]:::ro
    plan --> mode{--apply?}
    mode -- no --> e2([exit 2: dry-run]):::ro
    mode -- yes --> bk[backup = version N]:::change
    bk --> kg[keygen with the service account]:::change
    kg -- fails --> rb1[rollback: write vN as new version]:::destructive --> e20([exit 20])
    kg --> wr[write vN+1 to Vault]:::change
    wr --> post{new key from Vault<br/>works on the firewall?}
    post -- no --> rb2[rollback: write vN as vN+2]:::destructive --> e21([exit 21])
    post -- yes --> ok([exit 0: rotated]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

## 8. Sequence

```mermaid
sequenceDiagram
    participant R as p05 rotate
    participant V as Vault
    participant F as PAN-OS
    R->>V: AppRole login (role_id, secret_id)
    V-->>R: token (TTL 15m, policy netauto-p05)
    R->>V: read secret/netauto/panos/pa-lab-01 (v N)
    R->>F: show system info (with the current key)
    F-->>R: success
    Note over R: --apply
    R->>F: keygen (service account)
    F-->>R: new key
    R->>V: write v N+1
    R->>V: read latest
    R->>F: show system info (with the new key)
    alt rejected
        R->>V: write v N data as v N+2 (rollback)
    end
```

## 9. Decision diagram: where should this secret live?

```mermaid
flowchart TD
    a{Who consumes it?} -->|a person at a laptop| kr([OS keyring / password manager]):::ro
    a -->|a playbook in Git, static| av([Ansible Vault file<br/>password from a script or prompt]):::ro
    a -->|automation at runtime| b{Team / platform?}
    b -->|yes| hv([HashiCorp Vault<br/>AppRole / OIDC, policies, audit]):::ro
    b -->|single pipeline| ci([CI / AWX credential store → env]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
```

## 10. Lab topology

```mermaid
flowchart LR
    host[p05 CLI / tests]:::ro -->|HTTP :8200 AppRole| v[(vault dev 1.18.2)]:::ext
    host -->|HTTP :8443| m[mock-panos]:::ext
    ac[ansible container]:::ro -->|host.docker.internal:8200| v
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

Setup: [lab/README.md](lab/README.md).

## 11. Code walkthrough

| File | Role |
|---|---|
| `src/p05_secrets/vault.py` | `HvacKV2` (token or AppRole, lab guard), `MemoryKV2`, `VaultProvider`, `load_secret_map` |
| `src/p05_secrets/rotate.py` | `PanosKeyRotation` ChangeTarget |
| `src/p05_secrets/audit.py` | report-only practice audit; Git-aware file listing |
| `src/p05_secrets/cli.py` | `get` / `rotate` / `audit` |
| `data/secret-map.yml` | logical name → Vault path/field |
| `lab/bootstrap_vault.py` | policy, AppRole, lab secrets |
| `ansible/` | inventory with `group_vars/all/{vars,vault}.yml`, `playbooks/vault_demo.yml` |

### Key snippet 1: Vault is just another provider

```python
vault = VaultProvider(HvacKV2.from_env(), load_secret_map("data/secret-map.yml"))
key = get_secret("PANOS_API_KEY", providers=[env_provider, env_file_provider, vault])
```

Calling code doesn't change between laptop (env), CI (env injected) and production (Vault).
An env var still wins first, which is handy for break-glass and tests.

### Key snippet 2: rollback without rewriting history

```python
def rollback(self, backup: str) -> None:
    data, _ = self.kv.read(self.path, version=int(backup))   # the version before the change
    self.kv.write(self.path, data)                           # becomes the newest version
```

KV v2 keeps every version. The rolled-back state is a *new* version (v1 → v2 broken → v3 = v1),
so the audit trail shows exactly what happened.

### Key snippet 3: least privilege that's actually tested

```hcl
path "secret/data/netauto/*"     { capabilities = ["create", "read", "update"] }
path "secret/metadata/netauto/*" { capabilities = ["read", "list"] }
```

`test_approle_read_and_policy_boundary` writes to `other-team/db` and asserts **Forbidden**.
A policy you never test is a policy you hope works.

## 12. Step-by-step execution

```powershell
$env:VAULT_DEV_ROOT_TOKEN = "lab-root-" + [guid]::NewGuid().ToString('N').Substring(0,12)
docker compose -f shared/lab/compose/vault.yml up -d
docker compose -f shared/lab/compose/mocks.yml up -d --build mock-panos
$env:VAULT_ADDR = "http://127.0.0.1:8200"; $env:VAULT_TOKEN = $env:VAULT_DEV_ROOT_TOKEN
python projects/P05-secrets-management/lab/bootstrap_vault.py
Remove-Item Env:VAULT_TOKEN          # from here on: the AppRole machine identity only
Get-Content .local/vault-approle.env | ForEach-Object { $k,$v = $_ -split '=',2; Set-Item "env:$k" $v }
cd projects/P05-secrets-management
```

Real output:

```text
$ python -m p05_secrets get PANOS_API_KEY
PANOS_API_KEY: Secret('***') length=43 source=vault

$ python -m p05_secrets rotate --device pa-lab-01
[would_change] pa-lab-01: rotate API key for pa-lab-01
~ vault netauto/panos/pa-lab-01 api_key: v2 -> v3 (new PAN-OS key for pa-lab-01)
dry-run: nothing was changed (use --apply)                       # exit 2

$ python -m p05_secrets rotate --device pa-lab-01 --apply --change-id CHG-LAB-0005
[applied] pa-lab-01:
~ vault netauto/panos/pa-lab-01 api_key: v2 -> v3 (new PAN-OS key for pa-lab-01)
1 device(s) changed                                              # exit 0

$ python -m p05_secrets audit ../..
0 finding(s) (report only; nothing was changed)
```

(v2 → v3 because the live test had already rotated once.)

Ansible (Linux/WSL or container). The demo Ansible Vault password is **`netauto-lab-demo`**,
published on purpose because the encrypted file holds only a fake lab token:

```text
$ ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/vault_demo.yml --vault-id lab@prompt
TASK [Ansible Vault | the encrypted variable is available in memory] ***  ok: [localhost]
TASK [HashiCorp Vault | read the PAN-OS secret with AppRole (KV v2)] ***  ok: [localhost]
TASK [HashiCorp Vault | prove we got it without showing it] ***
ok: [localhost] => { "msg": "api_key length=43, user=admin" }
PLAY RECAP: localhost ok=3 changed=0 failed=0
```

## 13. Testing

```bash
make test                                         # 14 offline tests
VAULT_ADDR=... VAULT_ROLE_ID=... VAULT_SECRET_ID=... pytest -m lab tests   # live Vault
```

| Test | Proves |
|---|---|
| `test_memory_kv2_versions`, `test_hvac_kv2_adapter_with_fake_client` | KV v2 version semantics; adapter request shape; refuses missing creds and non-lab URLs |
| `test_vault_provider_in_get_secret_chain` | env wins over Vault; unmapped/missing → None (chain continues) |
| `test_rotation_dry_run_then_apply` | dry-run writes nothing; apply creates v2; v1 kept |
| `test_rotation_rolls_back_when_new_key_is_rejected` | post-check fails → v1 restored as v3 |
| `test_keygen_failure_rolls_back`, `test_rotation_prechecks` | stale password, missing fields, invalid current key, Vault down |
| `test_audit_*` | every rule; HashiCorp *compose* file not confused with an Ansible Vault file; gitignored files skipped; **this repo has no high findings** |
| `test_live_vault.py` | AppRole + policy boundary + rotation against real Vault |

## 14. Safety controls

| Control | Implementation |
|---|---|
| Secrets never printed | `Secret` wrapper; `get` prints length + source only; `no_log: true` in Ansible |
| Least privilege | policy limited to `secret/*/netauto/*`, tested for Forbidden |
| Short-lived tokens | AppRole token TTL 15 m, max 1 h; secret_id TTL 24 h |
| Rotation = change | dry-run default, pre/post checks, rollback via KV versions |
| No history rewrite | rollback writes a new version |
| Lab guard | Vault URL and firewall host checked |
| Audit is report-only | never modifies files; never prints values |
| **Old key is not revoked** | PAN-OS keys remain valid until their lifetime expires or an admin expires all keys. Set an **API key lifetime** so rotation actually bounds exposure |

## 15. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `PermissionError: set VAULT_TOKEN, or VAULT_ROLE_ID + VAULT_SECRET_ID` | no auth configured | load `.local/vault-approle.env` (lab) or have CI inject a token |
| `hvac.exceptions.Forbidden` | the policy doesn't cover the path | check the path is under `netauto/`; update the policy deliberately |
| `invalid secret id` | secret_id expired (24 h TTL) or used up | `bootstrap_vault.py` again, or generate a new secret_id |
| Everything gone after a restart | dev mode is **in memory** | expected. Re-run the bootstrap; production uses persistent storage |
| `exit 10 current API key is already invalid` | someone rotated or expired keys outside this process | find out why first, then re-seed Vault with a working key |
| Playbook task fails with only `censored` output | `no_log: true` hides the reason | rerun the single task without `no_log` **in the lab only**, or check that the vars loaded |
| `group_vars` not loaded | inventory given as `-i localhost,`, so there's no inventory dir | keep `group_vars/` next to an inventory file (as in `ansible/inventory/`) |
| `Decryption failed` (Ansible Vault) | wrong vault password / vault-id | `--vault-id lab@prompt`; check the `$ANSIBLE_VAULT;1.1;AES256` header |
| `ansible-lint ... ANSIBLE_COLLECTIONS_PATHS was detected` | the deprecated plural variable is set | use `ANSIBLE_COLLECTIONS_PATH` |
| Audit flags `vault.yml` you didn't expect | it sits in a vars directory unencrypted | `ansible-vault encrypt <file>` |
| `NonLabTargetError` for Vault | URL isn't a lab address | production: `NETAUTO_ALLOW_NONLAB=I_UNDERSTAND` deliberately |

## 16. Production deployment checklist

- [ ] Vault in HA with integrated storage (Raft), TLS everywhere, auto-unseal (cloud KMS / HSM)
- [ ] **Audit device** enabled (file/syslog) and shipped to the SIEM
- [ ] AppRole `secret_id` delivered by a trusted orchestrator (response wrapping), or OIDC/JWT auth from CI instead of static secret_ids
- [ ] One AppRole/policy per automation system; no shared tokens; no root token in daily use (revoke it after setup)
- [ ] PAN-OS: dedicated API admin with a minimal role profile, **API key lifetime** set, rotation scheduled (e.g. monthly) via this tool
- [ ] Ansible Vault passwords from a vault-id client script, never a file in the repo
- [ ] pre-commit gitleaks + detect-secrets in every repo; `p05_secrets audit` in CI
- [ ] Break-glass procedure documented (who can read what, and how it's logged)

## 17. Advancements roadmap

```mermaid
flowchart LR
    L1[Level 1<br/>providers, AppRole,<br/>rotation, audit]:::ro --> L2[Level 2: Enhance<br/>more rotations, dynamic secrets,<br/>response wrapping]:::change
    L2 --> L3[Level 3: Scale<br/>CI OIDC auth, scheduled rotation,<br/>Vault agent]:::change
    L3 --> L4[Level 4: Intelligent<br/>usage analytics, anomaly alerts,<br/>automatic leak response]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

- **Level 2 (Enhance)**
  1. Rotation targets for ISE ERS passwords, NetBox tokens, and local device accounts (via the ChangeRunner pattern).
  2. Response-wrapped secret_id delivery (`-wrap-ttl`) so the secret_id is never visible in transit.
  3. Vault PKI engine for short-lived device/management certificates (P39).
- **Level 3 (Scale)**
  1. GitHub Actions / GitLab OIDC → Vault JWT auth (no static secrets in CI at all).
  2. Scheduled rotation via AWX (P41), with a notification to owners.
  3. Vault Agent sidecar/template rendering for long-running services (P42 portal, P43 bot).
- **Level 4 (Intelligent)**
  1. Analyse the Vault audit log for unusual reads (time, volume, path) and alert.
  2. Automatic response to a gitleaks hit: rotate the affected secret and open a ticket.
  3. A secret-dependency map: which jobs use which secret, so rotations are planned with no surprise outages.

## 18. Related projects

| Relation | Projects |
|---|---|
| Used by | every project (`get_secret`), especially P02/P03/P04 (device creds), P17–P22 (PAN-OS keys), P30–P31 (ISE), P32–P34 (cloud) |
| Builds on | [chapter 12](../../docs/00-foundations/12-secrets.md), P01 (inventory `*_env` fields) |
| Next | P39 (certificates), P40 (CI with OIDC), P41 (AWX credentials) |

## 19. Interview & real-world Q&A

1. **Ansible Vault vs HashiCorp Vault?** Ansible Vault encrypts files at rest in a repo, with one shared password and no audit. HashiCorp Vault is a service with identities, policies, leases, versioning and an audit log. Use Ansible Vault for small static sets, HashiCorp Vault for anything shared or rotated.
2. **What is AppRole?** A machine identity: `role_id` (like a username) plus `secret_id` (like a password, short-lived and ideally delivered wrapped). It logs in to get a short-TTL token bound to policies.
3. **How do you rotate a PAN-OS API key without breaking consumers?** Consumers read the key from Vault at runtime, not from their own config. Rotate = new key → Vault → verify → (later) let the old one expire via the key lifetime.
4. **Does generating a new PAN-OS key revoke the old one?** No. Set an API key lifetime or expire keys explicitly. Otherwise rotation doesn't shrink the exposure window.
5. **Why KV v2?** Versioning gives rollback and history; KV v1 overwrites in place.
6. **How do you keep secrets out of logs?** Wrapper types that mask themselves, log formatters that mask secret-like keys, `no_log` in Ansible, and never running `-vvv` in production on tasks with secrets.
7. **A secret got committed. What now?** Rotate it **first**, then clean history if policy requires (it's already been cloned). Then add a pre-commit rule so it can't recur.
8. **How should CI authenticate to Vault?** OIDC/JWT from the CI provider, bound to the repo and branch, with no static secrets stored in CI.
9. **What's the risk of `-i localhost,` with Ansible Vault?** No inventory directory means `group_vars/` isn't loaded, and with `no_log` the failure is opaque. That actually happened while building this project.
10. **Why audit practices when gitleaks exists?** Scanners find secret *values*. They don't catch an unencrypted `vault.yml`, a committed `.env` with weak values, or a missing `.gitignore` rule.

## 20. References

- Vault KV v2: <https://developer.hashicorp.com/vault/docs/secrets/kv/kv-v2>
- Vault AppRole auth: <https://developer.hashicorp.com/vault/docs/auth/approle>
- Vault policies: <https://developer.hashicorp.com/vault/docs/concepts/policies>
- hvac: <https://hvac.readthedocs.io/>
- Ansible Vault: <https://docs.ansible.com/ansible/latest/vault_guide/index.html>
- `community.hashi_vault.vault_kv2_get`: <https://docs.ansible.com/ansible/latest/collections/community/hashi_vault/vault_kv2_get_lookup.html>
- PAN-OS API key lifetime: <https://docs.paloaltonetworks.com/pan-os/11-1/pan-os-panorama-api/get-started-with-the-pan-os-xml-api/get-your-api-key>
