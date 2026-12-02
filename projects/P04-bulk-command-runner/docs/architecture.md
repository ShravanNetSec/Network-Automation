# P04 architecture

```mermaid
flowchart TB
    cli[cli.py] --> rl[runner.load_commands<br/>CommandSet + guard on load]
    cli --> run[runner.run<br/>ThreadPool]
    run --> tr[transport.*<br/>guard again]
    run --> pa[parsers.parse]
    run --> wr[runner.write<br/>txt / json / csv / summary]
```

| Decision | Why |
|---|---|
| Guard in three places (file load, ad-hoc, transport) | a single check is one refactor away from being bypassed |
| Allowlist, not denylist | unknown means refused |
| One session per device | fewer AAA hits, faster, consistent snapshot |
| Parse failures are errors, raw still saved | silent empty data is worse than a visible failure |
| CSV per command across devices | answers "which devices" with a spreadsheet filter |
| Optional parsers imported lazily | Genie/pyATS is heavy and Linux-only; the rest works without it |
