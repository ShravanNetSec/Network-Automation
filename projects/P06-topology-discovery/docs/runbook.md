# P06 operations runbook

| Task | Command |
|---|---|
| Full discovery from the core | `python -m p06_topology discover -i inventory/prod.yml --seed core1 --seed core2 --out /var/lib/netauto/topology` |
| Verify against intent | `... --expected data/expected-links.yml` |
| One site only | inventory filtered to the site (P01 export with a site filter), seeds from that site |
| Render SVG | `dot -Tsvg topology.dot -o topology.svg` |

| Exit | Meaning | Action |
|---|---|---|
| 0 | clean | none |
| 2 | issues or link differences | review `report.md`: MISMATCH/MISSING → network team; UNKNOWN on access ports → security |
| 1 | some devices failed | fix reachability/credentials (results are incomplete) |
| 50 | bad input | fix the inventory / expected file |
