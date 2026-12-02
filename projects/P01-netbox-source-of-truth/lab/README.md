# P01 lab

P01 needs only NetBox: `shared/lab/compose/netbox.yml` (NetBox 4.1.7 + Postgres + Valkey).

```bash
python shared/lab/compose/make_netbox_env.py         # once: random secrets -> netbox.env
docker compose -f shared/lab/compose/netbox.yml up -d
# wait about 2-3 minutes on first start, then:
export NETBOX_URL=http://127.0.0.1:8080
export NETBOX_TOKEN=$(grep SUPERUSER_API_TOKEN shared/lab/compose/netbox.env | cut -d= -f2)
```

PowerShell:

```powershell
$env:NETBOX_URL = "http://127.0.0.1:8080"
$env:NETBOX_TOKEN = ((Select-String -Path shared/lab/compose/netbox.env -Pattern '^SUPERUSER_API_TOKEN=').Line -split '=',2)[1]
```

Reset to empty: `docker compose -f shared/lab/compose/netbox.yml down -v`.
No NetBox at all? Every command accepts `--memory` (an in-memory NetBox) for offline practice.
