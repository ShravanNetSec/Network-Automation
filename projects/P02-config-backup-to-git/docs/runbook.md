# P02 operations runbook

| Task | Command |
|---|---|
| Ad-hoc backup of one device | `python -m p02_config_backup run -i inventory/prod.yml --repo /var/lib/netauto/backups --limit fw-dc-01a` |
| Scheduled daily backup | `deploy/netauto-backup.{service,timer}` (systemd), cron, or an AWX schedule (P41) |
| What changed on a device | `git -C <repo> log -p -- <site>/<device>.cfg` |
| What changed yesterday | `git -C <repo> log --since=yesterday --stat` |
| Device history (tool) | `python -m p02_config_backup history --repo <repo> --device <name> --platform <p>` |

## Exit codes

| Code | Meaning | Action |
|---|---|---|
| 0 | all devices backed up, nothing changed | none |
| 2 | all devices backed up, some configs changed (committed) | review the diff: was there a change ticket? |
| 1 | at least one device failed (others saved) | check the report. Persistent failures mean the backups are going stale |
| 50 | bad inventory | fix the input |

## Monitoring

- Alert if a device's last successful backup is older than 48 h (the JSON report has per-device status).
- Alert on exit 1 three runs in a row for the same device.
- A config change with no matching change ticket is a finding (P21 closes this loop).

## Recovery

- **Bad commit in the backup repo:** `git revert <sha>`. Never rewrite history in a backup repo.
- **Restoring a device:** sanitized files can't be pushed back verbatim (secrets are `[removed]`).
  Use them to *see* what the config should be, and use the change projects' own pre-change
  backups (unsanitized, local) for automated rollback.
