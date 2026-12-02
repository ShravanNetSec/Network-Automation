# P05 architecture

```mermaid
flowchart TB
    subgraph code[calling code]
        gs[netauto_common.secrets.get_secret]
    end
    gs --> e[env_provider] & f[env_file_provider] & vp[p05 VaultProvider] & k[keyring_provider]
    vp --> map[(data/secret-map.yml)]
    vp --> kv[HvacKV2 / MemoryKV2]
    kv --> vault[(Vault KV v2)]
    rot[PanosKeyRotation] --> kv
    rot --> pan[(PAN-OS XML API)]
```

| Decision | Why |
|---|---|
| A name → path/field map in YAML | code never hardcodes Vault paths; ops can move secrets |
| Provider returns `None` when unmapped | the chain keeps going: env → file → Vault → keyring |
| `MemoryKV2` with real KV v2 semantics | rotation and rollback logic tested offline |
| Rollback re-writes the old version | history stays append-only and auditable |
| Precheck requires the *current* key to work | rotating on top of an unknown failure hides the root cause |
| Audit uses `git ls-files --exclude-standard` | judges what can be committed, not correct local practice |
