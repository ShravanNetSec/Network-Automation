# 12. Secrets management

## Concept

Automation needs credentials for many devices, so it's a juicy target. The goals:

1. **No secret in code, Git, logs or tickets.** Ever.
2. **Least privilege.** Each automation identity can do only its job (read-only for reports, scoped write for changes).
3. **Short-lived where possible**, rotated where not.
4. **Auditable.** You can tell which identity did what.

```mermaid
flowchart LR
    subgraph store[Secret stores]
        hv[(HashiCorp Vault<br/>dynamic, leased)]:::ext
        av[(Ansible Vault<br/>encrypted files)]:::ext
        ci[(CI / AWX credentials)]:::ext
        kr[(OS keyring<br/>laptops)]:::ext
    end
    store -->|env var or *_FILE| app[netauto_common.secrets.get_secret]:::ro
    app -->|Secret wrapper,<br/>masked in repr/logs| code[automation code]:::change
    code -->|reveal at call site only| dev[(device / API)]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

### The options

| Store | Good for | Notes |
|---|---|---|
| **Environment variables** | CI, containers, quick local use | the common interface; everything below can *inject* env vars |
| **`*_FILE` variables** | Docker/K8s secrets, files decrypted on the fly | the value never sits in the process environment listing |
| **Ansible Vault** | secrets that travel with a playbook repo | AES256-encrypted file or `!vault` string; the vault password comes from a script/prompt, never a file in the repo |
| **HashiCorp Vault** | teams, rotation, dynamic credentials, audit | KV for static secrets; PKI for certs; AppRole/OIDC auth for automation (P05) |
| **CI / AWX credential stores** | pipeline-injected secrets | masked in logs, scoped per environment |
| **OS keyring** | an engineer's laptop | `keyring` package; Windows Credential Manager / macOS Keychain |

This library's `get_secret("NAME")` checks `NAME` → `NAME_FILE` → the OS keyring, and returns a
`Secret` that refuses to print itself. P05 adds a HashiCorp Vault provider.

## Example

```python
--8<-- "ex12_secrets.py"
```

Output (timestamp varies):

```text
repr: Secret('***')
f-string: Secret('***')
length when revealed: 12
json log: {"ts": "...", "level": "INFO", "logger": "demo", "msg": "login", "password": "***"}
missing secret -> fail fast: SecretNotFoundError
```

### Ansible Vault essentials

```bash
ansible-vault create group_vars/panos/vault.yml          # encrypted from the start
ansible-vault edit   group_vars/panos/vault.yml
ansible-vault encrypt_string --name panos_api_key        # inline !vault value
ansible-playbook site.yml --vault-id lab@prompt          # or @scripts/vault-client.sh
```

Pattern: `vault.yml` holds `vault_panos_api_key`, and plain `vars.yml` holds
`panos_api_key: "{{ vault_panos_api_key }}"`, so `grep` still finds where a variable is used.
Add `no_log: true` to any task that handles a secret.

### Security-engineer specifics

- **PAN-OS:** use a dedicated admin with an API-only role profile and a key lifetime set. Don't share the GUI admin's key.
- **ISE:** separate ERS Operator (read) and ERS Admin (write) accounts.
- **RADIUS/TACACS shared secrets and SNMP communities are secrets too.** Template them from vault variables, never literally.
- **Webhooks** (Slack/Teams incoming URLs) *are* credentials. Anyone with the URL can post as your bot.

## Common mistakes

- Committing `.env` "just for the lab". This repo's `.gitignore` blocks it, and the pre-commit hooks catch most other cases.
- `print(password)` while debugging, then shipping it. Use the `Secret` wrapper.
- `ansible-playbook -vvv` printing module arguments: use `no_log: true`.
- One "automation" superuser for everything. Split read and write, and split per platform.
- Keeping the Ansible Vault password in `~/.vault_pass` on a shared jump host.
- Not rotating after someone leaves the team.

## Used by

P05 (deep dive), and every project through `netauto_common.secrets` and the inventory `*_env` fields.
