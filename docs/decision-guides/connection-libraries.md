# Choosing a device connection library

| Library | Transport | Use it when | Avoid when |
|---|---|---|---|
| **Netmiko** | SSH/Telnet CLI | you need CLI on almost any vendor; simplest API; TextFSM/TTP/Genie built in | an API exists; you need very high concurrency |
| **Scrapli** | SSH CLI (system ssh/paramiko/asyncssh), NETCONF | speed, asyncio, strict typing; large fleets | you need an obscure vendor Netmiko supports and Scrapli doesn't |
| **NAPALM** | per driver (SSH, eAPI, NETCONF, NX-API) | normalised getters across vendors; config replace/compare/rollback | features outside the getters; vendors without a driver |
| **ncclient** | NETCONF | model-driven config with candidate datastore + confirmed commit | devices without good NETCONF/YANG support |
| **pygnmi / gNMIc** | gNMI | streaming telemetry, OpenConfig Get/Set | older platforms; most firewalls |
| **Vendor SDK / REST** | HTTPS | firewalls, controllers, cloud (pan-os-python, ciscoisesdk, boto3, NSX SDK) | — prefer it whenever it exists |

```mermaid
flowchart LR
    a{API or SDK exists?} -- yes --> sdk([Vendor SDK / REST]):::ro
    a -- no --> b{NETCONF/gNMI with good models?}
    b -- yes --> nc([ncclient / pygnmi]):::ro
    b -- no --> c{Need normalised getters or<br/>config replace + rollback?}
    c -- yes --> np([NAPALM]):::ro
    c -- no --> d{Hundreds of devices or asyncio?}
    d -- yes --> sc([Scrapli]):::ro
    d -- no --> nm([Netmiko]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
```

**Library default:** Netmiko for CLI (simplest to learn), NAPALM for facts and multi-vendor
config workflows, SDKs for every security platform. Nornir wraps any of them for parallel runs.

## Projects

P02, P03, P04 (Netmiko/NAPALM), P12 (NAPALM validation), P17/P19/P20 (pan-os-python), P30 (ciscoisesdk), P36 (gNMI).
