# NAPALM cheat sheet

NAPALM = one Python API over many vendors for **getters** (structured facts) and **config
replace/merge with diff, commit and rollback**.

```python
from napalm import get_network_driver

driver = get_network_driver("eos")       # ios, nxos_ssh, eos, junos; community: panos, fortios...
with driver("172.20.20.11", user, pw, optional_args={"port": 22}) as dev:
    facts = dev.get_facts()               # hostname, os_version, uptime, serial ...
    bgp = dev.get_bgp_neighbors()
    dev.load_merge_candidate(config="vlan 100\n name netauto\n")
    diff = dev.compare_config()           # the dry-run
    if diff and APPLY:
        dev.commit_config()               # EOS: config session; Junos: commit
    else:
        dev.discard_config()
    # dev.rollback()                      # back to before the last commit
```

| Getter | Returns |
|---|---|
| `get_facts()` | vendor, model, os_version, serial, uptime, interface list |
| `get_interfaces()` / `get_interfaces_counters()` | state, speed, MAC / counters |
| `get_bgp_neighbors()` / `get_bgp_neighbors_detail()` | sessions, prefixes received/accepted |
| `get_lldp_neighbors()` | topology discovery (P06) |
| `get_arp_table()` / `get_mac_address_table()` | where-is lookups (P43) |
| `get_environment()` | CPU, memory, temperature, PSUs (P03) |
| `get_config(retrieve="running")` | backups (P02) |
| `compliance_report("validate.yml")` | declarative state validation (P12, P16) |

| Config method | Semantics |
|---|---|
| `load_merge_candidate` | add/update lines |
| `load_replace_candidate` | **full replace** (true declarative; dangerous on brownfield) |
| `compare_config` → `commit_config` / `discard_config` / `rollback` | plan → apply / abandon / undo |

## Gotchas

- IOS "replace" relies on `configure replace` with an archive, so test it in the lab first.
- Getter coverage differs per driver. Check the support matrix in the NAPALM docs.
- `compliance_report` is an underrated free post-check engine.
