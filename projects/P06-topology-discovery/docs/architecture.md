# P06 architecture

```mermaid
flowchart TB
    cli[cli.discover] --> crawl[crawl.crawl<br/>bounded BFS]
    crawl --> src[neighbors.*Source]
    crawl --> build[graph.build]
    build --> diff[graph.diff_expected]
    build --> exp[export: mermaid / dot / json / report]
```

| Decision | Why |
|---|---|
| Sources return one `Neighbor` model | the graph code is vendor-neutral; adding a vendor = one mapper + a fixture |
| Mapping functions are pure (`from_ntc_rows`, `from_napalm_lldp`, `from_lldpctl_json`) | tested with recorded output, no device needed |
| Link key = sorted pair of (device, normalised interface) | both directions collapse into one link |
| Issues are strings with a fixed prefix (MISMATCH / ONE-SIDED / UNKNOWN / SELF-NEIGHBOUR) | easy to grep, alert on, or turn into tickets |
| Crawl scoped to the inventory | discovery must not become unauthorised access |
| Exit 2 on issues | schedulers can alert on topology problems |
