# Lab guide

```mermaid
flowchart LR
    subgraph win[Windows host]
        py[Python venv: tests, tools, mocks]:::ro
        dd[Docker Desktop]:::ext
    end
    subgraph wsl[WSL2 Ubuntu]
        ans[Ansible control node]:::change
        clab[containerlab]:::ext
    end
    dd --> mocks[Mock APIs :8443-8446, :9060]:::ro
    dd --> nb[NetBox :8080]:::ext
    dd --> bf[Batfish :9996]:::ext
    dd --> obs[Prometheus :9090 / Grafana :3000]:::ext
    clab --> frr[FRR / SR Linux / cEOS nodes on 172.20.20.0/24]:::ext
    ans --> frr
    ans --> mocks
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

All published ports bind to **127.0.0.1 only**.

> **Real vendor devices (PA-VM, Nexus 9000v, Catalyst, IOS-XE):** use the
> [NetLab platform](lab-platform.md). `netlab deploy <lab>` builds and starts multi-vendor
> labs from the Windows prompt and writes the Ansible/Nornir inventory for you;
> `netlab portal` does the same from a topology canvas in your browser.

## 1. Offline (no Docker)

`make test` / `python -m tools.tasks test` runs everything against in-process mocks. Nothing else is needed.

## 2. Mock vendor APIs

```bash
docker compose -f shared/lab/compose/mocks.yml up -d --build
curl -s http://127.0.0.1:8443/_mock/health
```

Or run one without Docker: `netauto-mock panorama --port 8444`.
For SDKs that insist on HTTPS (pan-os-python, ciscoisesdk), pass `--tls-cert/--tls-key`
with a self-signed lab certificate. P17 and P30 show how.

## 3. NetBox

```bash
python shared/lab/compose/make_netbox_env.py            # random lab secrets -> netbox.env (gitignored)
docker compose -f shared/lab/compose/netbox.yml up -d   # about 2-3 minutes on first start
# UI and API: http://127.0.0.1:8080 (set NETBOX_PORT to change); token = SUPERUSER_API_TOKEN in netbox.env
```

## 4. Batfish and observability

```bash
docker compose -f shared/lab/compose/batfish.yml up -d
GRAFANA_ADMIN_PASSWORD='<choose one>' docker compose -f shared/lab/compose/observability.yml up -d
```

## 5. containerlab (inside WSL2 or Linux)

```bash
# one-time, in WSL2 Ubuntu with Docker Desktop's WSL integration enabled
bash -c "$(curl -sL https://get.containerlab.dev)"
cd /mnt/d/Network_Automation_LABS
sudo containerlab deploy  -t shared/lab/containerlab/core-frr.clab.yml
sudo containerlab inspect -t shared/lab/containerlab/core-frr.clab.yml
sudo containerlab destroy -t shared/lab/containerlab/core-frr.clab.yml --cleanup
```

| Topology | Images | Cost |
|---|---|---|
| `core-frr.clab.yml`: 2 FRR routers (eBGP + OSPF) + 2 hosts | FRR 10.2.1, network-multitool | free, public |
| `campus-mixed.clab.yml`: SR Linux spine + 2 cEOS leaves + 2 hosts | SR Linux 24.10.1 (public), **cEOS 4.33.1F (free arista.com account, import manually)** | free |

## 6. Free real-platform labs (for the 🧪 items)

| Platform | Where |
|---|---|
| PAN-OS / Panorama | PAN-OS VM eval licence through your Palo Alto Networks account team or partner portal |
| Cisco IOS-XE, NX-OS, ISE, ASA | Cisco DevNet Sandbox (always-on and reservable) |
| Arista EOS | cEOS-lab / vEOS-lab (free download with an arista.com account) |
| Juniper | vJunos-switch / vJunos-router (free download) |
| AWS | LocalStack for tests. For real AWS, use a dedicated sandbox account with a budget alarm |
| VMware NSX | VMware Hands-on Labs |
