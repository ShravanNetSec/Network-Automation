# Changelog: P03

## [1.0.0] - 2026-11-22
### Added
- `HealthFacts` model; NAPALM source (4 getters) and PAN-OS source (system info, resources/top, HA).
- Threshold evaluation (CPU, memory, uptime, approved versions, hardware alarms, down interfaces, interface errors, HA) from YAML.
- HTML (dark-mode aware), Excel (conditional fills) and JSON reports; Nagios-style exit codes.
- Mock PAN-OS gained `show system resources` (shared/lab/mocks).
