# 7. Parsing unstructured output

## Concept

When a device has no API (or the API doesn't expose what you need), you read CLI output.
CLI output is made for humans, so you parse it into structured data before you make any decision with it.

```mermaid
flowchart LR
    raw[show ip int brief<br/>raw text]:::ext --> p{parser}:::ro
    p --> tfsm[TextFSM<br/>regex state machine]:::ro
    p --> ttp[TTP<br/>template looks like the output]:::ro
    p --> gen[Genie<br/>vendor-maintained parsers]:::ro
    tfsm --> data[(list of dicts)]:::ro
    ttp --> data
    gen --> data
    data --> logic[decisions / reports / diffs]:::change
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

| Parser | How it works | Strengths | Weaknesses |
|---|---|---|---|
| **TextFSM** + ntc-templates | `Value` regexes + state machine; ntc-templates = hundreds of community templates | fast, simple, built into Netmiko (`use_textfsm=True`) | templates break on unusual output; regex skills needed for custom ones |
| **TTP** | a template that *looks like* the output, with `{{ var }}` placeholders | very readable; great for config blocks | slower; less community coverage |
| **Genie** (pyATS) | Python parsers maintained by Cisco, with strict schemas | huge Cisco coverage, nested output, schema-validated | heavy dependency; mostly Cisco; Linux/macOS only |
| **Structured output** | `show ... \| json` (EOS, NX-OS), `\| display json` (Junos) | no parsing at all | not everywhere (IOS, ASA have none) |

!!! tip "Order of preference"
    1. An API or structured output (`| json`). 2. An existing community parser (ntc-templates / Genie).
    3. Write your own TTP/TextFSM template. 4. Raw regex, only for a single value.

## Example: TextFSM by hand

```python
--8<-- "ex07_textfsm.py"
```

Output:

```text
parsed 4 interfaces
up/down (check cabling or the peer): ['GigabitEthernet3']
```

Reading the template:

- `Value INTERFACE (\S+)` declares a column and the regex that captures it.
- `Start` is the initial state. Each `^...` line is a rule matched against each output line.
- `${INTERFACE}` substitutes the Value's regex. `$$` is a literal end-of-line `$`.
- `-> Record` saves the current row. `-> Continue` keeps matching more rules on the same line.

### The same thing with the libraries you'll actually use

```python
# Netmiko + ntc-templates (P04)
out = conn.send_command("show ip interface brief", use_textfsm=True)   # -> list[dict]

# TTP: the template mirrors the config (P35 uses this for config blocks)
template = """
interface {{ name }}
 description {{ description | ORPHRASE }}
 ip address {{ ip }} {{ mask }}
"""

# Genie (P09, P16; Linux/macOS)
parsed = device.parse("show interfaces")       # nested dict, schema-validated
```

## Common mistakes

- **Parsing config with regex line by line.** Config is hierarchical, so use `ciscoconfparse` (P24/P25/P35) or TTP to get parent/child structure.
- **Silent partial parses.** If the template doesn't match a new output format, you get *fewer rows*, not an error. Assert on expected counts (as `test_foundation_examples.py` does) and test parsers against recorded fixtures from every OS version you run.
- **Ignoring `terminal length 0`.** Netmiko handles paging for you. Raw paramiko scripts get `--More--` in the middle of the data.
- **Parsing `show running-config` to answer state questions.** Config tells you intent. Use `show` commands (or telemetry) for state.
- **Locale and platform differences.** The same command on IOS-XE 16 vs 17, or on NX-OS, prints different columns. Keep fixtures per version.

## Used by

P03, P04, P06, P09, P16, P24, P25, P35.
