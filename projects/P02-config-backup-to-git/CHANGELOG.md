# Changelog: P02

## [1.0.0] - 2026-11-22
### Added
- Netmiko collector (IOS, IOS-XE, NX-OS, EOS, ASA, Junos, SR Linux, FRR) and PAN-OS XML API export collector.
- Secret sanitizer for IOS/EOS/NX-OS, ASA, Junos, PAN-OS XML and FRR, plus volatile-line removal and PAN-OS XML pretty-printing.
- Git backup repo: one file per device, one commit per run, bot author, per-device diff stats.
- Parallel runner with per-device isolation, HTML/JSON report, Slack/Teams webhook alert.
- systemd service/timer examples.

### Fixed (found while validating)
- SNMPv3 `priv` keys, EOS `enable password sha512 <hash>` and Junos `key "..."` were not masked.
- The mask `<removed>` broke PAN-OS XML; it is now `[removed]`.
- Multi-line Netmiko errors flooded the output; only the first line is shown (the full text is in the logs).
