# Changelog: P04

## [1.0.0] - 2026-11-22
### Added
- Read-only command guard (allowlist, chaining, write/shell pipes, regex continuation, heavy commands).
- Parsers: json, TextFSM (ntc-templates), TTP (group flattening), Genie (optional), raw.
- Netmiko and `docker exec vtysh` transports, both enforcing the guard.
- Runner with per-device isolation; txt/json per device, CSV per command, summary.json.
- `shared/lab/containerlab/frr-docker-lab.ps1`: a two-router FRR lab on plain Docker.

### Fixed (found by tests)
- `include (up|down)` was misread as a pipe; pipe splitting now handles regex continuations.
- `| display set` (Junos) was blocked by an over-broad deny word.
- TTP `flat_list` group nesting is now flattened to rows.
