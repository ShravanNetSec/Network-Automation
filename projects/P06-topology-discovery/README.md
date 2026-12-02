# P06 · LLDP/CDP discovery and auto-generated topology diagrams

🟡 **Intermediate** · Tier 1: Foundations & Operations · ⏱️ Estimated learning time: 6–8 hours
**Tools:** Netmiko + ntc-templates (CDP/LLDP), NAPALM `get_lldp_neighbors_detail`, lldpd/`lldpcli`, Mermaid, Graphviz DOT · **Platforms:** IOS/IOS-XE/NX-OS (CDP+LLDP), EOS (LLDP), any NAPALM driver, Linux hosts running lldpd

## 1. Validation status

| Check | Result | Notes |
|-------|--------|-------|
| Unit tests | ✅ | 11 tests, 95 % coverage: interface normalisation, **CDP parsed with the real ntc-template**, NAPALM and lldpd mappings (both JSON shapes), dedupe, mismatch, one-sided, unknown and self-neighbour detection, intended-vs-discovered diff, bounded crawl, exports, CLI |
| Lint (ruff, black, mypy --strict) | ✅ | the generated Mermaid passes the repo's structural Mermaid check |
| **Live: real LLDP (lldpd) between three containers** | ✅ | `shared/lab/lldp-docker-lab.ps1`. Crawl from one seed, 2 confirmed links, the MISSING intended link, and hairpin self-neighbours detected (section 12) |
| CDP/LLDP over SSH on real IOS/NX-OS/EOS | 🧪 | template mapping tested with fixtures. Run against containerlab cEOS or DevNet |
| NAPALM `get_lldp_neighbors_detail` on real devices | 🧪 | mapping tested with recorded output |

Legend: ✅ tested in this environment · 🧪 written for the real platform, not executed · ➖ not applicable

## 2. Problem statement

Network diagrams are usually Visio files that were accurate the week they were drawn. During
an incident nobody trusts them, so engineers trace cables with `show cdp neighbors` one hop at
a time. Meanwhile real problems hide in plain sight: a port cabled to the wrong peer, a missing
redundant link, an **unknown device** plugged into an access port (a rogue AP or a personal
switch), or a loop.

P06 crawls the network through LLDP/CDP, **bounded** to devices you own, builds a de-duplicated
graph, checks every link from both ends, compares it with the **intended** links, and writes
diagrams (Mermaid for docs/Git, Graphviz for big maps) that are regenerated whenever you like.

## 3. Business value

| Value | KPI |
|---|---|
| Accurate diagrams for incidents and audits | diagram age (target: regenerated daily) |
| Cabling errors found before they cause outages | mismatched / one-sided links found per run |
| Redundancy verified | intended links MISSING (target 0) |
| Rogue / undocumented devices detected | UNKNOWN neighbours on access ports |
| Loops spotted | SELF-NEIGHBOUR findings |

## 4. Learning objectives

1. Collect neighbours from **CDP and LLDP** via three methods: CLI + ntc-templates, NAPALM, lldpd JSON.
2. **Normalise interface names** so both ends of a link match (and learn why regex alternation order matters).
3. Model a topology as a graph: dedupe, confirm from both ends, detect mismatches.
4. Write a **bounded crawler** (depth, device count, inventory scope) that never logs into unknown devices.
5. Compare **intent vs reality** (expected links) and generate **Mermaid** and **Graphviz** from data.

## 5. Prerequisites

| Kind | What |
|---|---|
| Knowledge | [chapter 5: source of truth](../../docs/00-foundations/05-source-of-truth.md), [chapter 7: parsing](../../docs/00-foundations/07-parsing.md); LLDP/CDP basics |
| Software | this repo with `pip install -e ".[dev,projects]"`; Docker for the LLDP lab; optional Graphviz (`dot`) to render `.dot` |
| Lab | `shared/lab/lldp-docker-lab.ps1` (Docker only); containerlab `campus-mixed.clab.yml` for cEOS/SR Linux LLDP |
| Inventory | P01 output (only inventoried devices are crawled) |

## 6. Architecture

```mermaid
flowchart LR
    inv[(inventory)]:::ext --> cr[crawl<br/>BFS, max_depth, max_devices,<br/>inventory-only]:::ro
    cr --> s1[CliSource<br/>CDP/LLDP + ntc-templates]:::ro --> d1[(IOS / NX-OS / EOS)]:::ext
    cr --> s2[NapalmSource<br/>get_lldp_neighbors_detail]:::ro --> d2[(any NAPALM driver)]:::ext
    cr --> s3[LldpctlSource<br/>lldpcli -f json]:::ro --> d3[(Linux / lldpd)]:::ext
    cr --> nb[neighbours]:::ro --> g[graph.build<br/>normalise, dedupe, verify]:::ro
    exp[(expected links<br/>YAML / NetBox cables)]:::ext --> df[diff_expected]:::ro
    g --> df
    g --> out[topology.json · .mmd · .dot · report.md]:::ro
    df --> out
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

## 7. Workflow

```mermaid
flowchart TD
    s([discover --seed X]) --> q[queue seeds]:::ro
    q --> lim{visited < max_devices?}
    lim -- no --> stop[stop: limit reached]:::destructive
    lim -- yes --> get[collect neighbours of next device]:::ro
    get -- error --> f[record failure, continue]:::destructive
    get --> nb{each neighbour}
    nb -->|in inventory and depth < max| enq[enqueue]:::ro
    nb -->|not in inventory| unk[record UNKNOWN, never log in]:::destructive
    enq --> lim
    stop --> b
    f --> lim
    unk --> b[build graph]:::ro
    lim -->|queue empty| b
    b --> chk{per link: seen from both ends?}
    chk -- yes --> conf[confirmed]:::ro
    chk -- "no, far end reports another peer" --> mm[MISMATCH]:::destructive
    chk -- "no, far end silent" --> os[ONE-SIDED]:::destructive
    b --> self{device hears itself?}
    self -- yes --> sn[SELF-NEIGHBOUR: loop?]:::destructive
    conf --> d[diff vs intended → MISSING / UNEXPECTED]:::ro
    d --> w[write json/mmd/dot/report]:::ro --> ex([exit 0 clean / 2 issues / 1 failures]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

## 8. Sequence

```mermaid
sequenceDiagram
    participant P as p06 discover
    participant A as sw-a (seed)
    participant B as sw-b
    participant C as sw-c
    P->>A: lldpcli -f json show neighbors details
    A-->>P: sw-b via eth0
    P->>B: (sw-b is in inventory → crawl)
    B-->>P: sw-a via eth0, sw-c via eth1
    P->>C: (crawl)
    C-->>P: sw-b via eth0
    P->>P: build graph: 2 confirmed links
    P->>P: diff vs expected: sw-a:eth1 ↔ sw-c:eth1 MISSING
    P-->>P: write topology.mmd / .dot / .json / report.md
```

## 9. State diagram: a link's verdict

```mermaid
stateDiagram-v2
    [*] --> ReportedOnce: one end reports it
    ReportedOnce --> Confirmed: other end reports the same pair
    ReportedOnce --> Mismatch: other end reports a different peer/port
    ReportedOnce --> OneSided: other end in scope but silent
    ReportedOnce --> ToUnknown: other end not in inventory
    Confirmed --> Expected: in intended links
    Confirmed --> Unexpected: not in intended links
    [*] --> SelfNeighbour: device hears itself
```

## 10. Lab topology

```mermaid
flowchart LR
    a[lldp-sw-a]:::ext ---|netauto-lldp-ab<br/>10.99.1.0/24| b[lldp-sw-b]:::ext
    b ---|netauto-lldp-bc<br/>10.99.2.0/24| c[lldp-sw-c]:::ext
    c -.-|intended, NOT cabled| a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

```powershell
.\shared\lab\lldp-docker-lab.ps1 up      # ~30 s until neighbours appear; "down" removes it
```

Why the script touches `group_fwd_mask`: Docker networks are Linux bridges, and bridges
**don't forward LLDP** (destination 01:80:c2:00:00:0e is link-local). Setting bit 14 on the
lab bridges lets LLDP through. Docker also enables **hairpin** mode, so each node hears its
own frames. P06 reports those as SELF-NEIGHBOUR, exactly as it would a physical loop.

## 11. Code walkthrough

| File | Role |
|---|---|
| `neighbors.py` | `Neighbor` model; `CliSource` (+`from_ntc_rows`), `NapalmSource` (+`from_napalm_lldp`), `LldpctlSource` (+`from_lldpctl_json`), `short_name` |
| `graph.py` | `norm_intf`, `build()` → `Topology` (links, issues, unknown), `diff_expected()` |
| `crawl.py` | bounded BFS, inventory-scoped |
| `export.py` | Mermaid, DOT, JSON, Markdown report |
| `cli.py` | `discover`; exit codes |

### Key snippet 1: a regex bug worth remembering

```python
# BROKEN: alternation takes the first alternative that matches
(r"^(?:gi|gige|gigabitethernet)", "GigabitEthernet")
#  "GigabitEthernet1/0/1" → matches "gi" → "GigabitEthernet" + "gabitEthernet1/0/1"  ✗
# FIXED: require a digit right after the abbreviation, forcing the whole token to match
(r"^(?:gi|gige|gigabitethernet)(?=\d)", "GigabitEthernet")
```

The unit test `test_interface_normalisation` caught this before any device was touched.

### Key snippet 2: verify every link from both ends

```python
key = Link(n.local_device, li, n.remote_device, ri).key()     # sorted pair of (device, intf)
seen.setdefault(key, set()).add(n.local_device)               # who reported it
...
status = "confirmed" if len(reporters) == 2 else "one-sided"
```

A link one end reports and the other doesn't is information: LLDP is disabled, or (with a
different peer reported back) **the cabling doesn't match**.

### Key snippet 3: the crawl never leaves your inventory

```python
nxt = by_name.get(n.remote_device) or by_ip.get(n.remote_mgmt_ip)
if nxt is not None and nxt.name not in queued:   # only inventoried devices are visited
    queue.append((nxt.name, depth + 1))
# everything else is recorded as UNKNOWN and reported, never logged into
```

## 12. Step-by-step execution

```powershell
.\shared\lab\lldp-docker-lab.ps1 up
cd projects/P06-topology-discovery
python -m p06_topology discover --seed sw-a --expected data/expected-links.yml --out out
```

Real output (three containers running lldpd):

```text
visited 3: sw-a, sw-b, sw-c
confirmed sw-a:Ethernet0 <-> sw-b:Ethernet0
confirmed sw-b:Ethernet1 <-> sw-c:Ethernet0
SELF-NEIGHBOUR sw-a:Ethernet0 hears sw-a:Ethernet0 (loop, or a reflecting segment)
SELF-NEIGHBOUR sw-b:Ethernet0 hears sw-b:Ethernet0 (loop, or a reflecting segment)
SELF-NEIGHBOUR sw-b:Ethernet1 hears sw-b:Ethernet1 (loop, or a reflecting segment)
SELF-NEIGHBOUR sw-c:Ethernet0 hears sw-c:Ethernet0 (loop, or a reflecting segment)
MISSING    sw-a:Ethernet1 <-> sw-c:Ethernet1
wrote out/topology.{json,mmd,dot} and report.md
exit 2
```

(Linux `eth0` normalises to `Ethernet0`. Names are normalised for matching, so the expected-links
file can say `eth0` or `Ethernet0`.)

The generated `out/topology.mmd`, rendered:

```mermaid
flowchart LR
    n_sw_a["sw-a"]:::dev
    n_sw_b["sw-b"]:::dev
    n_sw_c["sw-c"]:::dev
    n_sw_a ---|"Ethernet0 ↔ Ethernet0"| n_sw_b
    n_sw_b ---|"Ethernet1 ↔ Ethernet0"| n_sw_c
    classDef dev fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
    classDef unknown fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

Render the Graphviz version: `dot -Tsvg out/topology.dot -o out/topology.svg`.

**On real switches (🧪):** add them to the inventory (platform `ios`/`nxos`/`eos`) and run with
`--seed core1 --max-depth 3`. CDP and LLDP are both collected on Cisco.

## 13. Testing

```bash
make test     # 11 tests
```

| Test | Proves |
|---|---|
| `test_interface_normalisation` | abbreviations ↔ full names for Gi/Te/Fa/Eth/Po/Ma; SR Linux names untouched |
| `test_cdp_with_real_ntc_template` | the real `cisco_ios_show_cdp_neighbors_detail` template parses the fixture; domain stripped; incomplete rows dropped |
| `test_napalm_and_lldpctl_mapping` | NAPALM detail; lldpd's single-interface dict **and** multi-interface list shapes |
| `test_build_confirms_dedupes_and_flags` | one link from two reports; MISMATCH, ONE-SIDED, UNKNOWN |
| `test_self_neighbour_is_an_issue_not_a_link` | regression from the live lab (hairpin) |
| `test_diff_against_intended_links` | MISSING / UNEXPECTED |
| `test_exports_are_valid` | Mermaid passes the repo's checker; DOT dashed for one-sided; JSON |
| `test_crawl_bounds_and_scope` | depth limit, device limit, failures isolated, outsiders never visited |
| `test_cli_end_to_end` | exit codes 0 / 2 / 1 / 50 |

## 14. Safety controls

| Control | Implementation |
|---|---|
| Read-only | fixed show/lldpcli commands only |
| Scope | crawl only into inventoried devices; unknown neighbours are reported, never contacted |
| Lab guard | SSH sources call `assert_lab_target`; inventories validated on load |
| Bounds | `--max-depth`, `--max-devices` |
| Isolation | per-device failures recorded; the crawl continues |
| Injection | container names validated; fixed argv for `docker exec` |

## 15. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| No neighbours at all | LLDP/CDP disabled (`no lldp run`, `no cdp run`, per-interface `no lldp transmit`) | enable them; NX-OS needs `feature lldp` |
| Everything ONE-SIDED | the other ends aren't in the inventory or failed | check `FAILED` lines; add them to the inventory (P01) |
| Same link appears twice | interface names not normalised (new abbreviation) | add the pattern to `ABBREV` **with `(?=\d)`** and a test |
| MISMATCH on a link you know is right | a port-channel member vs the port-channel reported | compare physical members, or normalise channels per platform |
| UNKNOWN neighbour with the system name as a MAC | the peer doesn't send a system name (phones, cheap devices) | expected. Identify it by MAC or chassis ID (Level 2) |
| `docker exec ... lldpcli: not found` | lldpd not installed in the container | rerun `lldp-docker-lab.ps1 up` |
| No LLDP between Docker containers | Linux bridges drop LLDP by default | `group_fwd_mask` (the lab script does this) |
| SELF-NEIGHBOUR in the Docker lab | hairpin mode on Docker bridge ports | expected in the lab. On real gear: look for a loop |
| CLI source returns nothing on IOS LLDP | `show lldp neighbors detail` returns raw text when no template matched | check the ntc-templates version for your platform; use NAPALM |
| Crawl stops early | `--max-depth` or `--max-devices` reached | raise them deliberately |
| Huge, unreadable Mermaid | hundreds of nodes | use the `.dot` output with Graphviz, or filter by site/role |

## 16. Production deployment checklist

- [ ] Read-only accounts; LLDP/CDP enabled on infrastructure ports per standard (and **disabled on untrusted edge ports** if policy says so)
- [ ] Inventory from NetBox so the crawl scope equals what you own
- [ ] Expected links exported from NetBox cables (P01 Level 2) and reviewed
- [ ] Scheduled daily; diagrams committed to a docs repo or published (MkDocs renders the `.mmd`)
- [ ] UNKNOWN neighbours on access ports routed to the security team (possible rogue device)
- [ ] MISMATCH / MISSING findings open tickets automatically (Level 3)

## 17. Advancements roadmap

```mermaid
flowchart LR
    L1[Level 1<br/>discover, verify,<br/>diagram, diff]:::ro --> L2[Level 2: Enhance<br/>NetBox cables sync, MAC/ARP<br/>to find end hosts, N2G/drawio]:::change
    L2 --> L3[Level 3: Scale<br/>scheduled, per-site maps,<br/>tickets on findings]:::change
    L3 --> L4[Level 4: Intelligent<br/>change detection, impact analysis,<br/>graph queries]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

- **Level 2 (Enhance)**
  1. Read expected links from **NetBox cables**, and optionally propose missing cables to NetBox as a PR to the seed (P01).
  2. Add end-host discovery from MAC/ARP tables (where is 10.1.2.3 plugged in? Feeds P43 `/whereis`).
  3. Export to draw.io/yEd via N2G for teams that want editable diagrams; per-site and per-layer views.
- **Level 3 (Scale)**
  1. Scheduled runs with history; alert on topology *changes* between runs.
  2. Parallel collection (Nornir) for thousands of devices; incremental crawls.
  3. Automatic tickets for MISMATCH / MISSING / UNKNOWN (ServiceNow mock).
- **Level 4 (Intelligent)**
  1. Store the graph (networkx / a graph DB) and answer "what breaks if this link fails?" (single points of failure).
  2. Correlate topology changes with config changes (P02) and incidents.
  3. A natural-language "show me the path from A to B" through the read-only MCP server (P44).

## 18. Related projects

| Relation | Projects |
|---|---|
| Prerequisite | P01 (inventory, intended links), P04 (parsing patterns) |
| Uses P06 | P11 (fabric validation), P15 (Batfish topology input), P43 (`/whereis`), P45 (ZTP post-checks) |

## 19. Interview & real-world Q&A

1. **CDP vs LLDP?** CDP is Cisco-proprietary and LLDP (IEEE 802.1AB) is the standard. Collect both on Cisco, LLDP everywhere else.
2. **Why verify a link from both ends?** One-sided reports reveal disabled LLDP, and mismatched reports reveal miscabling. Neither shows up if you only look from one side.
3. **How do you stop discovery from wandering into networks you don't own?** Crawl only devices in your inventory. Record everything else as unknown and never log into it.
4. **Why normalise interface names?** CDP reports `GigabitEthernet1/0/1` while LLDP or the other vendor reports `Gi1/0/1`. Without normalisation the two ends never match.
5. **Security value of discovery?** Unknown neighbours on access ports (rogue APs or switches), unexpected links, and loops.
6. **Should LLDP be enabled everywhere?** On infrastructure links, yes. On untrusted edge ports it leaks information, so many policies disable transmit there (but keep receive for phones).
7. **Mermaid vs Graphviz?** Mermaid renders in Git and MkDocs, which is ideal for docs and small sites. Graphviz handles big graphs and gives you layout control.
8. **Intent vs discovered: which is right?** Neither by default. A diff is a question. Fix the cabling or fix the intent (NetBox), but decide explicitly.
9. **Why might LLDP not work in container labs?** Linux bridges drop link-local multicast (01:80:c2:00:00:0e). containerlab uses veth pairs; plain Docker needs `group_fwd_mask`.
10. **How do you scale this?** Parallel collection, incremental crawls, storing the graph, and per-site diagrams. Don't render the whole network as one picture.

## 20. References

- IEEE 802.1AB (LLDP): <https://standards.ieee.org/ieee/802.1AB/6047/>
- lldpd / lldpcli: <https://lldpd.github.io/usage.html>
- ntc-templates (CDP/LLDP templates): <https://github.com/networktocode/ntc-templates/tree/master/ntc_templates/templates>
- NAPALM `get_lldp_neighbors_detail`: <https://napalm.readthedocs.io/en/latest/base.html>
- Mermaid flowcharts: <https://mermaid.js.org/syntax/flowchart.html>
- Graphviz DOT language: <https://graphviz.org/doc/info/lang.html>
- Linux bridge `group_fwd_mask`: <https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-class-net> (bridge attributes)
