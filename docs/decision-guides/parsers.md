# Choosing an output parser

Background: [chapter 7](../00-foundations/07-parsing.md).

| Situation | Choose | Why |
|---|---|---|
| Device can output JSON (`\| json`, `\| display json`, eAPI, NX-API) | **structured output** | no parsing to maintain |
| Common command on a common platform | **ntc-templates via Netmiko `use_textfsm=True`** | community-maintained, zero effort |
| Cisco platform, nested/complex output, schema matters | **Genie** | richest Cisco parsers; schema-validated (Linux/macOS only) |
| Config blocks / hierarchical text | **TTP** or **ciscoconfparse** | the template mirrors the config; parent/child structure |
| A custom table-like `show` output | **TextFSM** (write a template) | simple, fast, well understood |
| One value out of one line | **regex** | anything more is overkill |

Rules regardless of choice:

1. Keep **recorded fixtures per OS version** and test the parser against them.
2. **Assert on counts** (e.g. number of interfaces parsed vs `show interfaces | count`) so partial parses fail loudly.
3. End custom TextFSM templates with `^. -> Error` so unexpected lines raise instead of being dropped.

## Projects

P04 (all three side by side), P09 (Genie), P24/P25/P35 (ciscoconfparse/TTP).
