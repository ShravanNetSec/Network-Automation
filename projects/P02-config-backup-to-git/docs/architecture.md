# P02 architecture

```mermaid
flowchart LR
    inv[(inventory<br/>from P01/NetBox)]:::ext --> run[runner.run_backup]:::ro
    run -->|ThreadPool, workers=N| col{collector by platform}:::ro
    col --> nm[NetmikoCollector<br/>SSH: show running-config]:::ro
    col --> pa[PanosCollector<br/>XML API export]:::ro
    nm --> dev[(switches/routers/ASA)]:::ext
    pa --> fw[(PAN-OS / Panorama)]:::ext
    run --> san[sanitize<br/>pretty XML, drop volatile lines,<br/>mask secrets]:::ro
    san --> git[gitrepo.BackupRepo<br/>stage → one commit per run]:::change
    git --> repo[(backup Git repo)]:::ext
    run --> rep[HTML/JSON report]:::ro
    run --> alert[webhook alert<br/>only if changed or failed]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

| Decision | Why |
|---|---|
| Collectors take a connection factory | unit tests inject fakes; no SSH or network in CI |
| Per-device exception isolation | one dead switch must never cost you every other device's backup |
| Sanitize **before** Git | secrets in Git history are effectively permanent (chapter 10) |
| Keep line structure when masking | diffs still show *that* a secret line changed (a rotation), just not the value |
| Pretty-print PAN-OS XML | one element per line makes diffs show exactly which object changed |
| One commit per run, bot author | `git log` reads like a change journal; no fake human authorship |
| Exit 2 when something changed | schedulers and CI can alert on drift without parsing output |
| No `--apply` at all | the tool can't change a device, by construction |
