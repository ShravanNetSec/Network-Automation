# Changelog: P01

All notable changes to this project are documented here ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/)).

## [1.0.0] - 2026-11-22
### Added
- Seed schema with reference and IPAM validation (`model.py`).
- Idempotent seed → NetBox sync: plan, apply in dependency order, deferred primary IPs, journalled rollback (`sync.py`).
- Orphan report (managed-tag objects missing from the seed); never deletes.
- `MemoryBackend` (offline) and `PynetboxBackend` (real NetBox, retry on 429/5xx).
- Inventory exporters: Ansible YAML and the netauto format, with lab overrides; `nb_inventory` plugin config.
- CLI: `validate | plan | apply | orphans | inventory`.
- Tests: offline unit tests and a live integration test against NetBox 4.1.7.
