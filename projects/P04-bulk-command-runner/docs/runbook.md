# P04 operations runbook

| Task | Command |
|---|---|
| Is a command allowed? | `python -m p04_bulk_runner check "<command>"` (exit 0 allowed / 40 refused) |
| Standard command set | `python -m p04_bulk_runner run -i inventory/prod.yml --commands data/commands.yml --out /var/lib/netauto/p04` |
| One question, whole fleet | `... --command "show ntp associations" --parser textfsm` |
| One site | `... --limit sw-site1-01,sw-site1-02` |

| Exit | Meaning |
|---|---|
| 0 | every command on every device OK |
| 1 | some failed (connection or parse); everything else saved, see `summary.json` |
| 40 | a command was refused by the guard; nothing was sent |
| 50 | bad inventory or command file |

Adding a command: add it to `data/commands.yml` and run `make test` (the file is guard-checked
on load). If it uses TTP, add a fixture and a test with the expected rows.
