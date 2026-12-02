# Changelog: P05

## [1.0.0] - 2026-11-22
### Added
- Vault KV v2 provider (token/AppRole) for `get_secret`, a secret map, and an in-memory KV v2.
- PAN-OS API key rotation as a ChangeRunner target, with rollback through KV versions.
- Report-only practice audit (env files, PEM keys, unencrypted Ansible Vault files, plaintext vars, .gitignore), Git-aware.
- Lab: `shared/lab/compose/vault.yml` + `lab/bootstrap_vault.py` (policy, AppRole, secrets).
- Ansible demo: an Ansible Vault-encrypted vars file and a `community.hashi_vault.vault_kv2_get` lookup.
- `netauto_common.secrets`: public `env_provider`, `env_file_provider`, `keyring_provider`.

### Fixed (found during validation)
- The audit flagged the HashiCorp Vault compose file as an "unencrypted Ansible Vault file"; the rule now applies only to Ansible vars locations.
- The audit flagged gitignored local files; in Git repos it now audits committable files only.
