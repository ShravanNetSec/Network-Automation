# P05 operations runbook

| Task | Command |
|---|---|
| Where does a secret come from? | `python -m p05_secrets get NAME` |
| Rotate a PAN-OS key (plan) | `python -m p05_secrets rotate --device <fw>` |
| Rotate (apply) | `python -m p05_secrets rotate --device <fw> --apply --change-id CHG...` |
| Audit a repo | `python -m p05_secrets audit <path>` (exit 1 on high findings) |
| Vault history of a secret | `vault kv metadata get secret/netauto/panos/<fw>` |
| Manual rollback | `vault kv rollback -version=<n> secret/netauto/panos/<fw>` |

## Rotation exit codes

| Code | Meaning |
|---|---|
| 0 | rotated and verified |
| 2 | dry-run: rotation planned |
| 10 | precheck failed (Vault unreadable, fields missing, current key invalid): nothing changed |
| 20 | keygen failed: Vault restored |
| 21 | new key rejected: Vault restored |
| 30 | rollback failed: **page**. Restore manually with `vault kv rollback` |

## Lab reset

Vault dev mode is in memory: `docker compose -f shared/lab/compose/vault.yml restart`, then re-run `lab/bootstrap_vault.py`.
