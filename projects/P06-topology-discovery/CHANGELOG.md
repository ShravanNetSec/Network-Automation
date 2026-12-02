# Changelog: P06

## [1.0.0] - 2026-11-22
### Added
- Neighbour sources: CLI CDP/LLDP via ntc-templates, NAPALM LLDP detail, lldpd JSON via docker exec.
- Graph builder: interface normalisation, dedupe, confirmed/one-sided, MISMATCH/UNKNOWN/SELF-NEIGHBOUR issues.
- Intended-vs-discovered diff; bounded, inventory-scoped crawl.
- Exports: Mermaid, Graphviz DOT, JSON, Markdown report.
- `shared/lab/lldp-docker-lab.ps1`: real LLDP between containers on plain Docker.

### Fixed (found by tests / the live lab)
- Interface abbreviation regexes matched prefixes of full names (`gi` inside `GigabitEthernet`).
- Self-neighbours (hairpin reflection / loops) were drawn as links; now reported as issues.
