# P03 architecture

```mermaid
flowchart TB
    subgraph sources[facts.py: sources]
        n[NapalmSource] -->|from_napalm| hf
        p[PanosSource] -->|parse_uptime / parse_top| hf[HealthFacts]
    end
    hf --> e[evaluate.py<br/>Thresholds + checks]
    e --> dh[DeviceHealth<br/>status = worst check]
    dh --> r[report.py<br/>rows → HTML / XLSX / JSON]
    dh --> x[cli.py exit code]
```

| Decision | Why |
|---|---|
| One vendor-neutral `HealthFacts` | the evaluator and reports never change when a vendor is added |
| `from_napalm()` is a pure function | tested with recorded getter output, no fake driver needed for the mapping |
| `Status` is an ordered IntEnum equal to the Nagios codes | `max()` = worst status = exit code |
| `None` → UNKNOWN | honest reporting |
| Per-device try/except in `check_device` | isolation |
| Thresholds validated by pydantic (`extra="forbid"`) | a typo like `cpu_pcnt` fails loudly instead of being ignored |
