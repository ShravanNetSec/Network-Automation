# P01 architecture

## Components

```mermaid
flowchart LR
    subgraph repo[Git repository]
        seed[(data/lab-seed.yml<br/>intent)]:::ext
    end
    subgraph p01[p01_netbox_sot]
        model[model.py<br/>pydantic schema +<br/>reference/IPAM checks]:::ro
        sync[sync.py<br/>desired vs current,<br/>plan, apply, rollback]:::change
        be[backend.py<br/>Backend protocol]:::ro
        pnb[pynetbox_backend.py<br/>flatten + retry]:::ro
        mem[MemoryBackend<br/>tests/offline]:::ro
        inv[inventory.py<br/>Ansible + netauto export]:::ro
        cli[cli.py]:::ro
    end
    runner[netauto_common.safety<br/>ChangeRunner]:::change
    nb[(NetBox 4.x<br/>REST API)]:::ext
    seed --> model --> sync
    cli --> runner --> sync
    sync --> be
    be --> pnb --> nb
    be --> mem
    nb --> inv --> out[(inventory/*.yml)]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

## Design decisions

| Decision | Why |
|---|---|
| Logical records with `Ref(endpoint, key)` instead of IDs | IDs differ between NetBox instances. Keys (slugs, names, `site/vid`) are portable, so the same seed works on any NetBox |
| One `Backend` protocol, with `MemoryBackend` alongside the real one | the whole sync engine is tested offline, and the real adapter is about 60 lines |
| Flatten API responses (nested → ID, choice → value) in the adapter | the engine compares like with like. Version-specific JSON shapes stay in one file |
| Dependency-ordered endpoints + deferred `primary_ip4` | a device's primary IP points at an IP that points at an interface that points at the device. That cycle needs two passes |
| Never delete. Report orphans | deleting from a source of truth is destructive and needs judgement (chapter 13). The managed tag scopes the orphan report |
| Adopt existing objects by key | brownfield NetBox already has manufacturers and sites. Duplicates would be worse than drift |
| Journalled rollback (created IDs, previous field values) | precise undo. The JSON backup is kept for audit and manual restore |
| Field-level diffs, only managed fields compared | fields P01 doesn't manage (comments, custom fields edited by humans) are never overwritten |

## Object dependency order

```mermaid
flowchart LR
    tags --> sites --> manufacturers --> roles[device_roles] --> platforms --> types[device_types]
    types --> vlans --> prefixes --> devices --> interfaces --> ips[ip_addresses] --> primary[devices.primary_ip4<br/>deferred pass]
```
