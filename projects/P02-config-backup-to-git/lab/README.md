# P02 lab

| Device | Lab source | Needs |
|---|---|---|
| `pa-lab-01` | `shared/lab/compose/mocks.yml` → `mock-panos` on 127.0.0.1:8443 (HTTP) | Docker |
| `leaf1`, `leaf2` | `shared/lab/containerlab/campus-mixed.clab.yml` (cEOS) | WSL2/Linux + containerlab + cEOS image |
| `r1`, `r2` | `shared/lab/containerlab/core-frr.clab.yml` (FRR) | WSL2/Linux + containerlab |

```powershell
docker compose -f shared/lab/compose/mocks.yml up -d --build mock-panos
$r = curl.exe -s -X POST http://127.0.0.1:8443/api/ -d "type=keygen&user=admin&password=admin"
$env:PANOS_API_KEY = ([regex]::Match($r,'<key>(.*)</key>')).Groups[1].Value
$env:LAB_USER = "admin"; $env:LAB_PASSWORD = "<containerlab node password>"
```

Without containerlab running, the CLI devices fail fast and are reported as `FAILED`, while the
firewall is still backed up. That's the per-device isolation in action.
containerlab default credentials: cEOS `admin`/`admin`, SR Linux `admin`/`NokiaSrl1!`. FRR
containers have no sshd, so the inventory sets `data.container` and P02 runs
`docker exec clab-core-r1 vtysh -c 'show running-config'` (`FrrCollector`) on a host where Docker can see them.
