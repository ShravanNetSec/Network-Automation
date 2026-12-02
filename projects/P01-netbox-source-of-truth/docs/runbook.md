# P01 operations runbook

| Task | Command | Notes |
|---|---|---|
| Validate a seed change (no NetBox needed) | `make check` (first step) / `python -m p01_netbox_sot validate` | exit 50 means invalid data, with every error listed |
| Dry run | `python -m p01_netbox_sot plan` | exit 0 = in sync, 2 = changes pending, 10 = precheck failed |
| Apply | `make apply CHANGE_ID=CHG0001234` | creates/updates only; journalled |
| Orphan review | `make orphans` | report only. Delete in the NetBox UI if intended |
| Export inventories | `make inventory` | writes `inventory/from-netbox.yml` and `inventory/netauto.yml` |
| Scheduled drift check | cron/CI: `python -m p01_netbox_sot plan --log-json` | alert on exit 2 (someone edited NetBox outside Git) |

## Monitoring

- Run `plan` nightly. A non-zero exit is your drift signal.
- `--log-json` gives one JSON line per event for your log stack. Alert on `exit` in (20, 21, 30).

## Rollback

1. **Automatic:** if any write fails, or the post-check plan is not empty, every object
   created in the run is deleted and every updated field is restored (`exit 20/21`).
2. **Manual (a bad seed was merged):** `git revert` the seed commit, then `make apply CHANGE_ID=...`.
   Objects the bad commit *created* show up as orphans. Review and delete them in the UI.
3. **Disaster:** restore the NetBox database from its own backup (`pg_dump`). P01's JSON
   backup (in `BackupStore`, when configured) shows the exact pre-change state per object.

## Troubleshooting quick reference

See README section 15.
