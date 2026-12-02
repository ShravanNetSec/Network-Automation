# P03 · Device health check and facts report (HTML / Excel / JSON)

🟢 **Beginner** · Tier 1: Foundations & Operations · ⏱️ Estimated learning time: 4–6 hours
**Tools:** NAPALM getters, PAN-OS XML API, Jinja2, openpyxl · **Platforms:** Arista EOS, Cisco IOS/IOS-XE/NX-OS, Juniper Junos (NAPALM), PAN-OS/Panorama

## 1. Validation status

| Check | Result | Notes |
|-------|--------|-------|
| Unit tests (recorded NAPALM getter output, in-process PAN-OS mock) | ✅ | 18 tests, 97 % coverage: parsers, sources, an 11-case threshold matrix, HTML/XLSX/JSON reports, CLI exit codes |
| Lint (ruff, black, mypy --strict) | ✅ | |
| CLI against the **dockerized PAN-OS mock** | ✅ | real HTTP: system info, `show system resources` (top), HA state → OK. Output in section 12 |
| NAPALM against real devices | 🧪 | the real NAPALM EOS driver was invoked (it attempted eAPI and failed cleanly with no lab running). Getter mapping tested with recorded output |
| Real PAN-OS | 🧪 | the same three op commands. `show system resources` output formats differ by release (both top formats are parsed) |

Legend: ✅ tested in this environment · 🧪 written for the real platform, not executed · ➖ not applicable

## 2. Problem statement

Before a change window, after an incident, or every morning, someone logs into devices and
eyeballs `show version`, `show proc cpu`, `show env` and `show int`. It's slow, it's inconsistent,
and it misses the device that rebooted at 03:00 or is running an unapproved OS version. Audit
asks for "a list of all devices with model, serial and software version", and someone builds it
by hand in Excel.

P03 collects facts and health from every device in parallel, scores them against **tunable
thresholds**, and produces an HTML dashboard, an Excel sheet for the people who live in Excel,
JSON for machines, and a **Nagios-style exit code** so monitoring can run it.

## 3. Business value

| Value | KPI |
|---|---|
| Pre/post-change health in seconds instead of hours | time to produce a health snapshot of N devices |
| Catch silent problems: recent reboots, err-disabled ports, rising interface errors, failed PSUs | issues found by the report before users report them |
| Software compliance | % of devices on an approved OS version |
| Audit-ready hardware/software inventory | time to answer an inventory request |

## 4. Learning objectives

1. Use **NAPALM getters** (`get_facts`, `get_environment`, `get_interfaces`, `get_interfaces_counters`) to get vendor-neutral data.
2. Use **PAN-OS op commands** through the XML API and parse semi-structured text (`top`).
3. Design a **vendor-neutral facts model**, and keep "unknown" separate from "OK".
4. Externalise **thresholds** into validated YAML.
5. Generate **HTML** (Jinja2, autoescaped), **Excel** (openpyxl, conditional fills) and **JSON** from one dataset.
6. Use **exit codes** as an integration contract (Nagios: 0/1/2/3).

## 5. Prerequisites

| Kind | What |
|---|---|
| Knowledge | [chapters 2](../../docs/00-foundations/02-tooling-landscape.md), [6](../../docs/00-foundations/06-jinja2.md), [14](../../docs/00-foundations/14-observability.md); [NAPALM cheat sheet](../../docs/cheatsheets/napalm.md) |
| Software | this repo with `pip install -e ".[dev,projects]"`; Docker for the PAN-OS mock |
| Lab | `mock-panos`; cEOS via containerlab with eAPI enabled (`management api http-commands` / `no shutdown`); DevNet IOS-XE always-on sandbox for NAPALM `ios` |
| Inventory | P01 output or `inventory/lab.yml` |

## 6. Architecture

```mermaid
flowchart LR
    inv[(inventory)]:::ext --> cli[cli: ThreadPool]:::ro
    cli --> nap[NapalmSource<br/>4 getters]:::ro --> sw[(EOS / IOS / NX-OS / Junos)]:::ext
    cli --> pan[PanosSource<br/>system info, resources, HA]:::ro --> fw[(PAN-OS)]:::ext
    nap --> hf[HealthFacts<br/>vendor-neutral]:::ro
    pan --> hf
    th[(data/thresholds.yml)]:::ext --> ev[evaluate<br/>OK / WARN / CRIT / UNKNOWN]:::ro
    hf --> ev --> rep[HTML · XLSX · JSON]:::ro
    ev --> code([exit 0/1/2/3]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

Details: [docs/architecture.md](docs/architecture.md).

## 7. Workflow

```mermaid
flowchart TD
    s([run]) --> v{inventory + thresholds valid?}
    v -- no --> e50([exit 50]):::destructive
    v -- yes --> c[collect per device, in parallel]:::ro
    c --> ok{collected?}
    ok -- no --> crit[device = CRIT 'unreachable']:::destructive
    ok -- yes --> ev[evaluate each check]:::ro
    ev --> miss{value available?}
    miss -- no --> unk[check = UNKNOWN]:::ro
    miss -- yes --> thr{≥ crit / ≥ warn?}
    thr --> st[check = CRIT / WARN / OK]:::ro
    crit --> agg
    unk --> agg
    st --> agg[device status = worst check]:::ro
    agg --> rep[write reports]:::ro --> exit([exit = worst device status]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

Read-only throughout, so there's no dry-run/apply and no rollback.

## 8. Sequence

```mermaid
sequenceDiagram
    participant M as Monitoring / operator
    participant P as p03_health_report
    participant S as Switch (NAPALM)
    participant F as Firewall (XML API)
    M->>P: run --inventory ... --thresholds ...
    par
        P->>S: get_facts, get_environment, get_interfaces, get_interfaces_counters
        S-->>P: dicts
    and
        P->>F: op show system info / resources / high-availability state
        F-->>P: XML (+ top text)
    end
    P->>P: normalise → evaluate thresholds
    P-->>M: HTML + XLSX + JSON, exit code (0 OK / 1 WARN / 2 CRIT)
```

## 9. Decision diagram: how a check gets its status

```mermaid
stateDiagram-v2
    [*] --> Collected
    [*] --> Unreachable: connect/auth/timeout error
    Unreachable --> CRIT
    Collected --> UNKNOWN: platform/role doesn't expose the value
    Collected --> CRIT: value ≥ crit, HW alarm, HA unhealthy
    Collected --> WARN: value ≥ warn, recent reboot, unapproved version, admin-up/oper-down
    Collected --> OK
```

## 10. Lab topology

```mermaid
flowchart LR
    host[python -m p03_health_report]:::ro -->|HTTP :8443 XML API| mock[mock-panos · pa-lab-01]:::ext
    host -->|eAPI HTTPS 172.20.20.11-12| ceos[cEOS leaf1/leaf2<br/>containerlab, WSL2]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

Setup: [lab/README.md](lab/README.md).

## 11. Code walkthrough

| File | Role |
|---|---|
| `facts.py` | `HealthFacts` model; `from_napalm()` (pure mapping); `NapalmSource`; `PanosSource` with `parse_uptime` / `parse_top` |
| `evaluate.py` | `Status` (ordered IntEnum = Nagios codes), `Thresholds` (pydantic, from YAML), `evaluate()` |
| `report.py` + `templates/health.html.j2` | HTML (dark-mode aware), Excel with fills, JSON |
| `cli.py` | parallel run, per-device isolation, exit code = worst status |
| `data/thresholds.yml` | the tunables |

### Key snippet 1: an ordered status makes "worst wins" trivial

```python
class Status(IntEnum):  # ordered: max() gives the worst; values = Nagios exit codes
    OK = 0; WARN = 1; CRIT = 2; UNKNOWN = 3
...
return max((c.status for c in self.checks), default=Status.UNKNOWN)   # device status
return int(worst)                                                       # process exit code
```

### Key snippet 2: unknown is not OK

```python
def _level(value: float | None, lim: Limits, label: str, unit: str = "%") -> Check:
    if value is None:                                  # e.g. role can't run `show system resources`
        return Check(label, Status.UNKNOWN, "not provided by this platform/role")
```

A report that shows OK for a value it never read gives false confidence.

### Key snippet 3: parsing `top` from PAN-OS (two formats)

```python
_CPU_NEW = re.compile(r"%Cpu\(s\):.*?([\d.]+)\s+id")     # PAN-OS 10+/11: "%Cpu(s): ... 91.2 id"
_CPU_OLD = re.compile(r"Cpu\(s\):.*?([\d.]+)%id")        # older:         "Cpu(s): ... 94.0%id"
cpu = round(100.0 - float(m.group(1)), 1)                # usage = 100 - idle
```

## 12. Step-by-step execution

```powershell
docker compose -f shared/lab/compose/mocks.yml up -d --build mock-panos
$r = curl.exe -s -X POST http://127.0.0.1:8443/api/ -d "type=keygen&user=admin&password=admin"
$env:PANOS_API_KEY = ([regex]::Match($r,'<key>(.*)</key>')).Groups[1].Value
$env:LAB_USER = "admin"; $env:LAB_PASSWORD = "admin"
cd projects/P03-health-check-report
python -m p03_health_report run --out reports/out
```

Real output (containerlab not running, so the switches are unreachable):

```text
CRIT     leaf1        unreachable: ConnectionError: Socket error during eAPI connection: [WinError 10060] ...
CRIT     leaf2        unreachable: ConnectionError: Socket error during eAPI connection: [WinError 10060] ...
OK       pa-lab-01    all checks OK
html: reports/out/health-20261122T162738Z.html
xlsx: reports/out/health-20261122T162738Z.xlsx
json: reports/out/health-20261122T162738Z.json
exit 2
```

```text
$ python -m p03_health_report run --limit pa-lab-01 --format html
OK       pa-lab-01    all checks OK
exit 0
```

With cEOS running (🧪), the recorded fixture `tests/fixtures/napalm_eos_leaf1.json` shows the
kind of findings to expect:

```text
WARN     leaf1        os_version=WARN(4.33.1F-39876543.4331F not in approved ['4.33.1F']); interfaces_down=WARN(admin-up but oper-down: Ethernet3); interface_errors=WARN(worst Ethernet2: 37 errors)
```

That first WARN is a real lesson: NAPALM returns the **full build string**. Put the exact
string you see in `approved_versions`, or normalise it (Level 2).

## 13. Testing

```bash
make test     # 18 tests
```

| Test | Proves |
|---|---|
| `test_parse_uptime_and_top` | both `top` formats; uptime with and without days; garbage → None |
| `test_napalm_source_maps_getters` | recorded EOS getters → `HealthFacts`; port passed through; unsupported platform rejected |
| `test_panos_source_against_mock` | three op calls against the PAN-OS mock: CPU 8.8 %, memory 70.2 %, HA active |
| `test_evaluate_eos_fixture` | realistic WARNs: version build string, a down port, interface errors |
| `test_threshold_matrix` (11 cases) | every check's OK/WARN/CRIT/UNKNOWN boundary |
| `test_reports_html_xlsx_json` | reports open; worst-first ordering; Excel fill colours; missing source → CRIT |
| `test_cli_exit_codes` | 0 / 2 / 50; a multi-line error collapsed to its first line |

## 14. Safety controls

| Control | Implementation |
|---|---|
| Read-only | only getters and `show` op commands |
| Lab guard | every source calls `assert_lab_target` |
| Load | `--workers` bounds parallel sessions |
| Isolation | one unreachable device = one CRIT row, the rest still reported |
| Honest results | missing data → UNKNOWN, never OK |
| Output safety | HTML autoescaped (device descriptions can contain `<script>`) |

## 15. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| EOS: `Socket error during eAPI connection` | NAPALM's EOS driver uses **eAPI (HTTPS)**, not SSH | on the switch: `management api http-commands` → `no shutdown`; reachable on 443 |
| IOS: `NetmikoAuthenticationException` | NAPALM `ios` uses SSH via Netmiko | check credentials, `enable` secret (`optional_args={"secret": ...}`) |
| Junos: `ConnectRefusedError` | NAPALM `junos` uses NETCONF (830) | `set system services netconf ssh` |
| `os_version=WARN` on every switch | full build string vs a short approved string | copy the exact string from the JSON report into `approved_versions` |
| `memory=UNKNOWN` on PAN-OS | the API role can't run `show system resources` | grant the op command in the admin role, or accept UNKNOWN |
| CPU looks low on PAN-OS | `top` shows **management-plane** CPU; dataplane CPU is `show running resource-monitor` | Level 2: add dataplane resource-monitor parsing |
| Excel opens with a repair warning | file written while open in Excel (Windows lock) | close it; each run writes a timestamped file |
| Interface errors WARN that never clears | counters are cumulative since boot/clear | alert on **rate** (compare two runs) instead (Level 2) |
| Exit 3 | only UNKNOWN results (e.g. an empty inventory after `--limit`) | check `--limit` names |
| Slow run | sequential timeouts on dead devices | lower the source timeout; raise `--workers` |

## 16. Production deployment checklist

- [ ] Read-only accounts per platform (EOS role with eAPI read, PAN-OS role with op `show` + XML API)
- [ ] TLS verification on (`PanosSource(verify="ca.pem")`; NAPALM EOS `optional_args={"verify": ...}` per driver docs)
- [ ] Thresholds reviewed with the operations team; `approved_versions` owned by the platform team
- [ ] Scheduled before and after change windows (P16 diffs two snapshots), plus daily
- [ ] Wired into monitoring via exit codes, or shipped as JSON to the metrics stack
- [ ] Reports stored with retention; access-controlled (serials and versions are sensitive)
- [ ] Inventory from NetBox (P01)

## 17. Advancements roadmap

```mermaid
flowchart LR
    L1[Level 1<br/>snapshot health<br/>+ reports]:::ro --> L2[Level 2: Enhance<br/>dataplane metrics, rates,<br/>more vendors, version normalisation]:::change
    L2 --> L3[Level 3: Scale<br/>Nornir, scheduled history,<br/>metrics export]:::change
    L3 --> L4[Level 4: Intelligent<br/>baselines + anomaly detection]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

- **Level 2 (Enhance)**
  1. PAN-OS dataplane CPU and session-table utilisation (`show running resource-monitor`, `show session info`).
  2. Error **rates** between two runs instead of cumulative counters; optics (`get_optics`) and BGP neighbour counts.
  3. Version normalisation (`4.33.1F-39876543.4331F` → `4.33.1F`) and a pyATS/Genie source for IOS-XE.
- **Level 3 (Scale)**
  1. Run via Nornir with the NetBox inventory plugin, for thousands of devices.
  2. Keep history (JSON per run) and export Prometheus metrics (feeds P36 dashboards).
  3. AWX scheduled job with surveys for ad-hoc "check this site" runs (P41).
- **Level 4 (Intelligent)**
  1. Per-device baselines (CPU at this hour, typical error rate), with alerts on deviation, not fixed thresholds.
  2. Automatic correlation with recent changes from P02 commits.
  3. An LLM summary of the report for the morning stand-up, generated from the JSON only (no device access).

## 18. Related projects

| Relation | Projects |
|---|---|
| Prerequisite | P01 (inventory), P05 (credentials) |
| Builds on P03 | P10 (upgrade pre/post checks), P16 (state diff), P22 (PAN-OS HA-aware upgrades), P36 (telemetry) |

## 19. Interview & real-world Q&A

1. **Why NAPALM getters instead of parsing `show` commands?** Normalised, vendor-neutral dicts with a documented schema. One code path for EOS, IOS, NX-OS and Junos.
2. **How do NAPALM drivers connect?** EOS uses eAPI (HTTPS), IOS uses SSH via Netmiko, NX-OS uses NX-API or SSH (`nxos_ssh`), Junos uses NETCONF. That's why connectivity problems differ per vendor.
3. **Why separate UNKNOWN from OK?** Missing data must be visible. Otherwise the report claims health it never measured.
4. **Why Nagios exit codes?** Monitoring systems, cron wrappers and CI all understand 0/1/2/3. It's integration for free.
5. **Management-plane vs dataplane CPU on PAN-OS?** `show system resources` is the management plane. The dataplane (packet processing) is `show running resource-monitor`. A busy dataplane with an idle management plane is common.
6. **Why thresholds in YAML?** Ops teams tune them without code changes, and pydantic validation catches typos.
7. **How do you avoid alert fatigue from interface errors?** Use rates, not cumulative counters. Ignore known-down interfaces. Tune per role.
8. **Why both Excel and HTML?** Different audiences. JSON is the source of truth for machines; the others are views.
9. **How would you scale to 5,000 devices?** Parallelism with bounded workers, short timeouts, sharding by site, and Nornir or AWX. Store results, don't just print them.
10. **Pre/post change usage?** Run before and after, then diff the JSON (P16 does this properly with pyATS learn/diff).

## 20. References

- NAPALM getters support matrix: <https://napalm.readthedocs.io/en/latest/support/>
- NAPALM `get_environment` model: <https://napalm.readthedocs.io/en/latest/base.html>
- PAN-OS XML API, operational commands: <https://docs.paloaltonetworks.com/pan-os/11-1/pan-os-panorama-api/pan-os-xml-api-request-types/run-operational-mode-commands-api>
- Arista eAPI: <https://arista.com/en/um-eos/eos-command-api> (requires an arista.com login for some pages)
- openpyxl: <https://openpyxl.readthedocs.io/>
- Nagios plugin return codes: <https://nagios-plugins.org/doc/guidelines.html#AEN78>
