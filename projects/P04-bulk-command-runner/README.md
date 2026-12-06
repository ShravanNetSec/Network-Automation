# P04 · Bulk command runner with structured parsing

🟢 **Beginner** · Tier 1: Foundations & Operations · ⏱️ Estimated learning time: 5–6 hours
**Tools:** Netmiko, TextFSM + ntc-templates, TTP, Genie (optional), JSON output · **Platforms:** IOS/IOS-XE/NX-OS, EOS, ASA, Junos, SR Linux (SSH), FRR (`docker exec vtysh`)

## 1. Validation status

| Check | Result | Notes |
|-------|--------|-------|
| Unit tests | ✅ | 44 tests, 93 % coverage: 37-case read-only guard table, all parsers with **real ntc-templates** and TTP, transports enforce the guard, end-to-end run + CSV, CLI |
| Lint (ruff, black, mypy --strict) | ✅ | |
| **Live: two real FRR 10.2.1 routers with an Established eBGP session** | ✅ | `shared/lab/containerlab/frr-docker-lab.ps1`. 6/6 commands OK, the JSON parser read `Established`, `| redirect` refused (section 12) |
| Netmiko SSH to cEOS/IOS/NX-OS/ASA/Junos | 🧪 | session handling tested with a fake connection. Run against containerlab |
| Genie parser | 🧪 | pyATS doesn't install on Windows. The code path is import-guarded and tested for the "unavailable" case |

Legend: ✅ tested in this environment · 🧪 written for the real platform, not executed · ➖ not applicable

## 2. Problem statement

"Can you check which switches still have VLAN 30 / what NTP server every router uses / which
ports are err-disabled?" Without tooling, someone logs into 200 devices, or writes a quick
script that pastes output into a text file nobody can query. Worse, the "quick script" often
accepts any command, and one typo or copy-paste turns it into a mass-change tool with no
safety at all.

P04 runs a reviewed **command set** across the inventory in parallel, enforces a strict
**read-only guard**, parses output into structured data (JSON, TextFSM via ntc-templates,
TTP, Genie), and writes per-device files plus **one CSV per command across all devices**,
so the answer to "which switches…" is a spreadsheet filter.

## 3. Business value

| Value | KPI |
|---|---|
| Fleet-wide answers in minutes | time to answer a "which devices…" question |
| No accidental changes from "read" tooling | commands blocked by the guard; incidents caused by ad-hoc scripts (target 0) |
| Reusable, structured data for other projects | number of reports/audits built on P04 CSV/JSON |
| Fewer interactive logins to production | SSH sessions per week by humans |

## 4. Learning objectives

1. Choose the right parser: structured output, then ntc-templates, then TTP or Genie, then raw ([decision guide](../../docs/decision-guides/parsers.md)).
2. Use **ntc-templates** through `ntc_templates.parse.parse_output`, and write a **TTP** template.
3. Design a **read-only command guard** (allowlist, chaining, pipe abuse) and apply it in depth.
4. Run commands in parallel with one session per device and per-device isolation.
5. Shape results for humans (CSV across devices) and machines (JSON per device).

## 5. Prerequisites

| Kind | What |
|---|---|
| Knowledge | [chapter 7: parsing](../../docs/00-foundations/07-parsing.md), [regex/TextFSM cheat sheet](../../docs/cheatsheets/regex-textfsm.md), [Netmiko cheat sheet](../../docs/cheatsheets/netmiko.md) |
| Software | this repo with `pip install -e ".[dev,projects]"` (ntc-templates, ttp, netmiko); Docker for FRR |
| Optional | pyATS/Genie on Linux/macOS: `pip install "pyats[library]"` |
| Lab | `shared/lab/containerlab/frr-docker-lab.ps1 up` (two FRR routers, no containerlab needed), containerlab cEOS for SSH |

## 6. Architecture

```mermaid
flowchart LR
    cmds[(data/commands.yml)]:::ext --> g{guard.enforce<br/>read-only allowlist}:::destructive
    g -- refused --> stop([exit 40, nothing sent]):::ro
    g -- ok --> r[runner: ThreadPool<br/>one session per device]:::ro
    inv[(inventory)]:::ext --> r
    r --> t1[NetmikoTransport<br/>guard again]:::ro --> sw[(switches/routers/ASA)]:::ext
    r --> t2[VtyshTransport<br/>guard again]:::ro --> frr[(FRR containers)]:::ext
    r --> p[parsers: json · textfsm · ttp · genie · raw]:::ro
    p --> o1[(per-device .txt / .json)]:::ro
    p --> o2[(per-command .csv<br/>all devices)]:::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

## 7. Workflow

```mermaid
flowchart TD
    s([run]) --> load[load commands.yml]:::ro
    load --> gate{every command<br/>passes the guard?}
    gate -- no --> e40([exit 40: whole file refused,<br/>no device contacted]):::destructive
    gate -- yes --> each[per device in parallel]:::ro
    each --> tr{transport for platform?}
    tr -- no --> fail1[all its commands: error]:::destructive
    tr -- yes --> conn{session OK?}
    conn -- no --> fail2[all its commands: error,<br/>first line of the exception]:::destructive
    conn -- yes --> cmd[send each command<br/>guard re-checked]:::ro
    cmd --> parse{parser succeeded<br/>and found rows?}
    parse -- no --> perr[result error 'parse: ...'<br/>raw still saved]:::destructive
    parse -- yes --> ok[result ok]:::ro
    fail1 --> out
    fail2 --> out
    perr --> out
    ok --> out[write txt/json/csv + summary.json]:::ro
    out --> ex{any errors?}
    ex -- yes --> e1([exit 1]):::destructive
    ex -- no --> e0([exit 0]):::ro
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

## 8. Sequence

```mermaid
sequenceDiagram
    actor U as Engineer
    participant C as p04 CLI
    participant G as guard
    participant T as Transport
    participant D as Device
    U->>C: run --commands data/commands.yml
    C->>G: enforce(each command)
    G-->>C: ok (or refuse → exit 40)
    par per device
        C->>T: run(device, commands)
        T->>G: enforce again (defence in depth)
        T->>D: show ... (one session)
        D-->>T: text
    end
    C->>C: parse → rows
    C-->>U: summary + out/<run>/... (CSV per command)
```

## 9. Decision diagram: the guard

```mermaid
stateDiagram-v2
    [*] --> Empty: blank
    [*] --> Chained: contains ; newline && || $() or backtick
    [*] --> Verb
    Verb --> NotRead: not show/display/get/info
    Verb --> DenyWord: reload/clear/debug/configure/... in the command
    Verb --> Pipes
    Pipes --> PipeWrite: redirect/tee/append/copy/bash/python...
    Pipes --> RegexContinuation: single token after include/exclude/... → part of regex
    Pipes --> Filter: include/exclude/section/json/display set/count...
    Filter --> Heavy: tech-support etc. without allow_heavy
    Filter --> Allowed
    RegexContinuation --> Allowed
    Empty --> Refused
    Chained --> Refused
    NotRead --> Refused
    DenyWord --> Refused
    PipeWrite --> Refused
    Heavy --> Refused
```

## 10. Lab topology

```mermaid
flowchart LR
    host[python -m p04_bulk_runner]:::ro -->|docker exec vtysh| r1[clab-core-r1<br/>FRR AS65001]:::ext
    host -->|docker exec vtysh| r2[clab-core-r2<br/>FRR AS65002]:::ext
    r1 ---|eth1 10.0.12.0/30<br/>eBGP + OSPF| r2
    host -.->|SSH, containerlab| eos[cEOS leaf1/leaf2]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

```powershell
.\shared\lab\containerlab\frr-docker-lab.ps1 up     # down to remove
```

## 11. Code walkthrough

| File | Role |
|---|---|
| `guard.py` | `check()` / `enforce()`: the read-only policy |
| `parsers.py` | `parse(parser, raw, ...)` dispatch; TTP group flattening; Genie import guard |
| `transport.py` | `NetmikoTransport` (one session, many commands), `VtyshTransport` (docker exec); both call `enforce` |
| `runner.py` | `CommandSet` (pydantic, refuses unsafe files on load), `run()`, `write()` (txt/json/csv/summary) |
| `cli.py` | `check` (explains a verdict) and `run`; exit codes |
| `data/commands.yml`, `data/templates/*.ttp` | the reviewed command sets |

### Key snippet: pipes are where "read-only" breaks

```python
for p in pipes:
    if PIPE_WRITES.search(p):                       # (1) | redirect flash:x, | tee, | bash ...
        return Verdict(False, f"pipe '| {p}' is not an output filter")
    if SAFE_PIPES.match(p):                         # (2) include / section / json / count ...
        previous = p
        continue
    if REGEX_FILTERS.match(previous) and p and not re.search(r"\s", p):
        continue                                    # (3) "include (up|down)" splits on the "|"
    return Verdict(False, f"pipe '| {p}' is not an output filter")
```

1. On IOS, `show running-config | redirect flash:x` **writes a file**. "It starts with show" is not a safety check.
2. Only filters and formatters are allowed after a pipe.
3. A regex like `(up|down)` contains `|`. A single token after a regex filter is accepted as part of the regex, but a token with spaces, or a shell/write word, is refused. That's conservative on purpose.

### Key snippet: ntc-templates in one call

```python
from ntc_templates.parse import parse_output
rows = parse_output(platform="cisco_ios", command="show ip interface brief", data=raw)
# -> [{"interface": "GigabitEthernet1", "ip_address": "10.0.0.1", "status": "up", "proto": "up"}, ...]
if not rows:
    raise ParseError("template matched no rows (format change? wrong platform?)")   # never silent
```

## 12. Step-by-step execution

```powershell
.\shared\lab\containerlab\frr-docker-lab.ps1 up
cd projects/P04-bulk-command-runner
python -m p04_bulk_runner run --commands data/commands.yml --limit r1,r2 --out out
```

Real output (two FRR 10.2.1 routers with a live eBGP session):

```text
ok  r1         show interface brief                          raw
ok  r2         show interface brief                          raw
ok  r1         show ip bgp summary json                      dict
ok  r2         show ip bgp summary json                      dict
ok  r1         show running-config                           raw
ok  r2         show running-config                           raw
output: out/20261122T163412Z
exit 0
```

From the parsed JSON (`out/<run>/r1/show-ip-bgp-summary-json.json`):

```text
r1 AS 65001 {'10.0.12.2': ('Established', 65002)}
```

The guard in action:

```text
$ python -m p04_bulk_runner check "show ip bgp summary json | redirect /tmp/x"
REFUSED: pipe '| redirect /tmp/x' is not an output filter          # exit 40
$ python -m p04_bulk_runner check "show interfaces | include (up|down)"
ALLOWED: read-only
```

Ad-hoc, one command for every device, parsed with ntc-templates (🧪 against SSH devices):

```bash
python -m p04_bulk_runner run -i inventory/lab.yml --command "show version" --parser textfsm
```

## 13. Testing

```bash
make test     # 44 tests
```

| Test | Proves |
|---|---|
| `test_guard.py` (37 cases) | allowed reads incl. abbreviations and regex pipes; refused config verbs, chaining, `redirect/tee/append/copy/bash`, regex-disguised shell, heavy commands |
| `test_textfsm_with_real_ntc_templates` | the real templates parse the IOS `show ip interface brief` and EOS `show version` fixtures; no-match → error |
| `test_ttp_json_raw_and_errors` | TTP rows (incl. `shutdown` flag), JSON, raw, every error path |
| `test_command_file_loads_and_unsafe_file_is_refused` | one unsafe line refuses the whole file |
| `test_transports_enforce_guard_themselves` | defence in depth; container name validation |
| `test_run_and_write_outputs` | parallel run, a dead device, a parse failure, missing transport, skipped platforms, CSV across devices |

## 14. Safety controls

| Control | Implementation |
|---|---|
| Read-only by policy | `guard.enforce` on file load, on ad-hoc commands, **and** inside every transport |
| No chaining / pipe abuse | `CHAINING`, `PIPE_WRITES`, `SAFE_PIPES`, the regex-continuation rule |
| Heavy commands opt-in | `show tech-support` etc. need `allow_heavy=True` |
| Lab guard | `assert_lab_target` in the SSH transport; inventories validated on load |
| Load | `--workers`; one session per device for all its commands |
| Injection | `docker exec` uses a fixed argv; container names validated; no shell |
| Isolation | per-device failure → errors in results, run continues |

## 15. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `parse: textfsm: template matched no rows` | output format differs (OS version) or wrong platform | check `netmiko_platform`; inspect the saved `.txt`; update ntc-templates or switch to `raw` |
| `textfsm: ... No template found` | no ntc-template for that platform/command | use TTP, structured output (`\| json`), or contribute a template |
| `REFUSED: not a read command` for something harmless | the guard is conservative (e.g. `show system commit`) | intended. Use a different read command or extend the allowlist with a test |
| `pipe ... is not an output filter` for a valid regex with spaces | a regex continuation may not contain spaces | use `\s` in the regex, or a character class |
| Genie: `genie not installed` | pyATS isn't available on Windows | run on Linux/macOS/WSL with `pyats[library]` |
| `docker exec ... No such container` | FRR lab not up / different names | `frr-docker-lab.ps1 up`; `docker ps` |
| CSV missing for a command | parsed result was a dict (JSON) or raw | per-device `.json` files hold dict results |
| `ReadTimeout` | long output (e.g. full routing table) | raise `read_timeout`, or filter with `\| include` |
| Many `Authentication failed` | wrong creds or AAA lockout after parallel attempts | fix the credentials first, then lower `--workers` |
| TTP rows missing fields | template line didn't match exactly (spaces matter) | compare the template line with the saved raw output |

## 16. Production deployment checklist

- [ ] Command sets live in Git and changes are reviewed (they define what runs on every device)
- [ ] Read-only accounts (IOS parser views / privilege levels, PAN-OS/EOS read-only roles), so the guard isn't the only control
- [ ] AAA accounting on: every command is logged centrally
- [ ] `--workers` sized for AAA and devices
- [ ] Outputs stored with access control and retention (outputs reveal topology and addressing)
- [ ] ntc-templates pinned (template changes alter CSV columns)
- [ ] Run via AWX/CI with injected credentials, not from laptops

## 17. Advancements roadmap

```mermaid
flowchart LR
    L1[Level 1<br/>guarded bulk show<br/>+ parsing]:::ro --> L2[Level 2: Enhance<br/>Nornir, Scrapli, PAN-OS op,<br/>more templates]:::change
    L2 --> L3[Level 3: Scale<br/>API/ChatOps front-end,<br/>results in a database]:::change
    L3 --> L4[Level 4: Intelligent<br/>natural-language queries<br/>over parsed data]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

- **Level 2 (Enhance)**
  1. Nornir runner (`nornir_netmiko`) and an asyncio Scrapli transport for large fleets.
  2. A PAN-OS transport: CLI-style op strings → XML (`pan-os-python`'s `op(cmd, xml=True)`).
  3. Schema checks on parsed rows (pydantic) so a template upgrade that renames a column fails CI.
- **Level 3 (Scale)**
  1. A small FastAPI service with saved, named queries ("ntp-servers", "err-disabled-ports"), feeding the P43 ChatOps bot.
  2. Store results in SQLite/Postgres with a timestamp, to answer "since when" questions.
  3. Run on a schedule from AWX (P41) and diff consecutive runs.
- **Level 4 (Intelligent)**
  1. Natural-language → named query mapping through the read-only MCP server (P44). The LLM picks a query; it never writes commands.
  2. Anomaly detection across devices ("this one switch has a different NTP server").
  3. Auto-generated TTP templates from examples, gated by fixture tests.

## 18. Related projects

| Relation | Projects |
|---|---|
| Prerequisite | P01 (inventory), P05 (credentials) |
| Uses P04 patterns | P06 (LLDP parsing), P09 (interface/STP audit), P13 (state checks), P43 (ChatOps queries) |

## 19. Interview & real-world Q&A

1. **TextFSM vs TTP vs Genie?** TextFSM + ntc-templates has huge coverage for common show commands. TTP is easiest for config blocks and custom output. Genie has the richest, schema-validated Cisco parsers (Linux/macOS). Structured output beats all three when the device offers it.
2. **Why isn't "starts with show" a sufficient safety check?** Pipes can write (`| redirect`, `| tee`, `| append`), commands can be chained, and some shows are heavy. Use an allowlist, block chaining, and check pipes.
3. **Why enforce the guard in the transport too?** Defence in depth. A future caller that forgets `enforce` still can't send a write command.
4. **How do you detect parser breakage after an OS upgrade?** Recorded fixtures per OS version, asserting row counts. Treat "matched no rows" as an error, never as empty data.
5. **How do you keep 500 parallel SSH sessions from hurting?** Bounded workers, one session per device, AAA capacity planning, and short timeouts.
6. **Raw vs parsed storage?** Keep both: raw for evidence and re-parsing, parsed for queries.
7. **How does this differ from Ansible ad-hoc `*_command`?** Same idea. Here you get a policy layer, parsing and cross-device CSV built in, and pure-Python testability.
8. **What would you never put in a command set?** Anything that changes state, `show tech` on a busy device during business hours, and unbounded outputs (a full Internet routing table).
9. **Why JSON first for FRR/EOS/NX-OS?** It's the vendor's own structure: no template drift, no regex.
10. **Least privilege for this tool?** Read-only AAA roles or parser views, plus accounting.

## 20. References

- ntc-templates: <https://github.com/networktocode/ntc-templates>
- TextFSM: <https://github.com/google/textfsm/wiki/TextFSM>
- TTP: <https://ttp.readthedocs.io/>
- Genie parsers: <https://pubhub.devnetcloud.com/media/genie-feature-browser/docs/#/parsers>
- Netmiko: <https://github.com/ktbyers/netmiko>
- FRR `vtysh` and JSON output: <https://docs.frrouting.org/en/latest/vtysh.html>
- Cisco IOS output modifiers (`| include`, `| redirect`): Cisco IOS Configuration Fundamentals guide, "Using the Cisco IOS Command-Line Interface"
