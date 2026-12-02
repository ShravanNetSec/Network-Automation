# P05 lab

```powershell
$env:VAULT_DEV_ROOT_TOKEN = "lab-root-" + [guid]::NewGuid().ToString('N').Substring(0,12)
docker compose -f shared/lab/compose/vault.yml up -d
docker compose -f shared/lab/compose/mocks.yml up -d --build mock-panos
$env:VAULT_ADDR = "http://127.0.0.1:8200"; $env:VAULT_TOKEN = $env:VAULT_DEV_ROOT_TOKEN
python projects/P05-secrets-management/lab/bootstrap_vault.py
Remove-Item Env:VAULT_TOKEN
Get-Content .local/vault-approle.env | ForEach-Object { $k,$v = $_ -split '=',2; Set-Item "env:$k" $v }
```

- Vault UI: <http://127.0.0.1:8200> (sign in with the dev root token, lab only).
- `.local/` is gitignored; it holds the AppRole credentials.
- Dev mode is in memory: after a restart, run the bootstrap again.
