# 14. Observability

## Concept

Automation needs eyes. You can't safely auto-remediate (chapter 15) or post-check (chapter 13)
what you can't measure. The three signal types:

| Signal | What | Network examples | Typical stack |
|---|---|---|---|
| **Metrics** | numbers over time | interface counters, CPU, session table %, BGP prefix count | Prometheus/InfluxDB + Grafana |
| **Logs / events** | discrete things that happened | syslog, traffic/threat logs, config audit, SNMP traps | Splunk, ELK, Loki, SIEM |
| **Traces / flows** | the path of a request or flow | NetFlow/IPFIX, VPC Flow Logs, PAN-OS traffic logs | flow collectors, SIEM |

### SNMP polling vs streaming telemetry

```mermaid
sequenceDiagram
    participant C as Collector
    participant D as Device
    Note over C,D: SNMP polling (pull)
    loop every 60-300 s
        C->>D: GET ifHCInOctets...
        D-->>C: values
    end
    Note over C,D: gNMI streaming (push)
    C->>D: Subscribe(path=/interfaces/..., mode=SAMPLE 10s or ON_CHANGE)
    loop continuously
        D-->>C: update (only what changed, or every 10 s)
    end
```

| | SNMP | Streaming telemetry (gNMI) |
|---|---|---|
| Model | pull, MIBs | push, YANG/OpenConfig paths |
| Resolution | minutes in practice | seconds; `ON_CHANGE` for state |
| Device cost | CPU-heavy walks at scale | designed for it |
| Transport/security | v2c (community, insecure) / v3 (auth+priv) | gRPC over TLS, mutual auth |
| Coverage | universal, including old gear | modern platforms only |
| Verdict | still needed for legacy and many firewalls | prefer it where available |

Many firewalls (including PAN-OS) are mostly SNMP + syslog + API-polled. P36 uses
gNMI on SR Linux/cEOS, and shows API polling to Prometheus for platforms without gNMI.

### Metrics design that works

- **Labels:** `device`, `site`, `role`, `interface`, never unbounded values (IP addresses, session IDs).
- **Rates, not counters:** alert on `rate(ifHCInOctets[5m])`, not raw counters.
- **Alert on symptoms users feel** (loss, latency, errors, session-table exhaustion, HA failover), not on every metric.
- **Automation emits metrics too:** run duration, changes applied, rollbacks, drift count. If your automation silently stops running, you want to know.

## Example: what the library already emits

Every CLI built on `netauto_common` can log JSON lines (`--log-json`), which any log stack
can ingest and alert on:

```json
{"ts": "2026-11-22T10:00:01+00:00", "level": "WARNING", "logger": "netauto_common.safety",
 "msg": "rolling back", "device": "fw-dc-01a", "reason": "postcheck failed: bgp down"}
{"ts": "2026-11-22T10:00:09+00:00", "level": "ERROR", "logger": "netauto_common.safety",
 "msg": "1 device(s) changed", "change_id": "CHG0001001", "exit": 21}
```

A useful first alert: `exit` in (20, 21, 30), meaning a change was rolled back or rollback failed.

## Common mistakes

- **SNMP v2c with `public` on the internet-facing interface.** Use v3 authPriv, and ACL the management plane.
- **Dashboards nobody looks at.** Alerts route to a channel or on-call. Dashboards are for diagnosis.
- **High-cardinality labels** that blow up Prometheus.
- **No baseline.** "Is 40 % CPU normal for this firewall at 10:00?" You need history to answer, so collect it before the incident.
- **Monitoring the network but not the automation.** A backup job that has been failing for 3 weeks is an outage waiting to happen.

## Used by

P03 (health snapshot), P16 (state diff), P27 (incident enrichment), P36 (telemetry stack), P37 (events → remediation).
