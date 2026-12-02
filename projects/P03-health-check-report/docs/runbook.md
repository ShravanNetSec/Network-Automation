# P03 operations runbook

| Task | Command |
|---|---|
| Full report | `python -m p03_health_report run -i inventory/prod.yml --out /var/lib/netauto/health` |
| One site / device | `... --limit fw-dc-01a,fw-dc-01b` |
| From monitoring (Nagios/Icinga/cron) | `... --format json`; the exit code is the status |
| Pre/post change | run before and after with `--format json`, compare the files (P16 automates this) |

| Exit | Meaning |
|---|---|
| 0 | all devices OK |
| 1 | at least one WARN |
| 2 | at least one CRIT or unreachable |
| 3 | only UNKNOWN |
| 50 | bad inventory or thresholds |

Tuning: edit `data/thresholds.yml` (validated on load). Add short-lived exceptions to
`ignore_down_interfaces` with a comment and a ticket number.
