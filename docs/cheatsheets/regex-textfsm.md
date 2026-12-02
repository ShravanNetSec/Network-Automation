# Regex and TextFSM cheat sheet

Deep dive: [chapter 7](../00-foundations/07-parsing.md).

## Regex for network output

| Pattern | Matches |
|---|---|
| `\S+` | one "word" (interface names, hostnames) |
| `\d+` | digits |
| `(?:\d{1,3}\.){3}\d{1,3}` | IPv4-looking text (validate with `ipaddress` afterwards) |
| `[0-9a-fA-F]{4}\.[0-9a-fA-F]{4}\.[0-9a-fA-F]{4}` | Cisco MAC `0050.56aa.bb01` |
| `(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}` | MAC `00:50:56:AA:BB:01` |
| `(?P<name>…)` | named group → `m["name"]` |
| `^…$` with `re.M` | per line in multi-line output |
| `.*?` | non-greedy |
| `\s+` | any whitespace run (column separators) |

```python
import re
m = re.search(r"uptime is (?P<uptime>.+)$", out, re.M)
for m in re.finditer(r"^(?P<intf>\S+)\s+(?P<ip>\S+)\s+\w+\s+\w+\s+(?P<status>up|down)", out, re.M):
    print(m.groupdict())
```

Test regexes against **recorded output from every OS version** you run (pytest fixtures).

## TextFSM template syntax

```text
Value Required INTERFACE (\S+)
Value List VLANS (\d+)
Value Filldown VRF (\S+)
Value Key MAC ([0-9a-f.]+)

Start
  ^VRF ${VRF}
  ^${INTERFACE}\s+.*vlan ${VLANS} -> Record
  ^\s*$$
  ^. -> Error "unexpected line: check the template"
```

| Element | Meaning |
|---|---|
| `Value [opts] NAME (regex)` | a column; the regex must have exactly one group |
| `Required` | don't record rows where it's empty |
| `List` | collect multiple matches into a list |
| `Filldown` | carry the value into later rows (headers like VRF) |
| `Fillup` | fill earlier rows backwards |
| `Key` | identifies a row uniquely |
| `-> Record` / `-> Next` / `-> Continue` | save row / next line (default) / keep matching rules on this line |
| `-> NewState` / `-> Record NewState` | state transition |
| `-> Error "msg"` | fail loudly on unexpected output (recommended at the end) |
| `$$` | literal end of line |

Netmiko: `send_command(cmd, use_textfsm=True)` uses **ntc-templates** keyed by `device_type` + command.
