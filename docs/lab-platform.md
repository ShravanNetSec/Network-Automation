# NetLab Portal: a local multi-vendor lab platform (design)

**Status:** phases 1 (engine + `netlab` CLI) and 2 (web portal, `netlab portal`) are built. **Target host:** this PC: Windows 11 Home, i5-13420H (12 threads),
16 GB RAM, WSL2 Ubuntu with `/dev/kvm` available, Docker Desktop.

## 1. Goal

One local web portal where you:

1. Drag devices from a catalog (Palo Alto firewall, Panorama, Nexus, Catalyst, IOS-XE router, WLC, Linux hosts) onto a canvas and wire them.
2. Press **Deploy** and get real vendor operating systems booting, with management IPs, SSH and API reachable.
3. Open a console per device in the browser.
4. Get a ready-made Ansible/Nornir inventory and a code workspace pointed at the lab, so you practise automation straight away.
5. Save, snapshot, tear down and redeploy labs in one click.

## 2. Hard constraints (read these first)

| Constraint | What it means |
|---|---|
| **Vendor images are licensed.** | The portal cannot ship PAN-OS, NX-OS or IOS. You download them with your own accounts (sections 5 and 8). The portal builds and registers them once. |
| **16 GB RAM is the real limit.** | Windows keeps about 5 GB. WSL2 gets 7 GB by default; we raise it to 11 GB. A Nexus 9000v or a PA-VM each eat 6-8 GB, so you run **one heavy VM at a time** plus many light nodes. |
| **Panorama needs 16 GB+ by itself.** | It cannot run alongside anything on this PC. Default is the repo's existing **Panorama API mock**. Real Panorama is a "solo" profile, or needs a 32 GB upgrade. |
| **Access points cannot be emulated.** | No vendor ships a virtual AP. You get a virtual **Catalyst 9800-CL WLC** (config and API automation) and a mock AP inventory behind it. |
| **Catalyst 9000v needs 18 GB.** | Out of reach. **IOL-L2** gives you Catalyst IOS syntax (VLANs, STP, trunks, SVIs) at about 0.5 GB per switch. |

## 3. Architecture

```mermaid
flowchart LR
    subgraph win[Windows host]
        br[Browser: http://127.0.0.1:8800]:::ro
    end
    subgraph wsl[WSL2 Ubuntu, 11 GB, nested KVM]
        ui[Portal UI: React + React Flow canvas]:::ro
        api[Portal API: FastAPI]:::change
        cat[Device catalog + RAM budgeter]:::ro
        clab[containerlab engine]:::ext
        vr[vrnetlab images: KVM inside containers]:::ext
        con[Web consoles: xterm.js over WebSocket]:::ro
        ws[Automation workspace: code-server + Ansible/Nornir/pan-os-python]:::change
        mocks[Existing mocks: Panorama, ISE, NSX]:::ro
    end
    br --> ui --> api
    api --> cat
    api -->|generates topology YAML| clab
    clab --> vr
    clab --> light[Light nodes: IOL, IOL-L2, cEOS, SR Linux, FRR, Linux hosts]:::ext
    api --> con
    api -->|writes inventory| ws
    ws -->|SSH / NETCONF / XML API on 172.30.x.0/24| vr
    ws --> light
    ws --> mocks
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

Why containerlab as the engine (rather than EVE-NG or GNS3):

- The repo already uses it (`shared/lab/containerlab/`), and it is code-first: a lab is a YAML file you can commit, diff and generate. That *is* automation practice.
- It runs in the WSL2 you already have. EVE-NG/GNS3 on Windows Home need a second hypervisor (VMware) fighting Hyper-V for nested virtualization.
- Through vrnetlab it already supports `paloalto_panos`, `cisco_n9kv`, `cisco_c8000v`, `cisco_iol` (router and `type: L2` switch) and more.

The portal is a thin layer on top: catalog, canvas, RAM guard, consoles, inventory generation and lab lifecycle.

## 4. Components

| Component | Responsibility |
|---|---|
| **Catalog** (`catalog.yml`) | Each device kind: vendor, image tag, RAM/CPU, interface naming, default creds source, mgmt protocol, icon, "image present?" status. |
| **Image manager** | Takes a qcow2/bin you downloaded, runs the matching vrnetlab build, tags it `netlab/<kind>:<version>`, marks it available in the catalog. |
| **Canvas** | Drag, drop, link interfaces, set hostname. Export and import plain containerlab YAML so the portal never locks you in. |
| **RAM budgeter** | Sums node RAM before deploy; refuses anything over the WSL budget and suggests swaps (for example, N9Kv to cEOS). |
| **Lifecycle API** | deploy, destroy, status, boot progress (heavy VMs take 5-15 min), save running configs, snapshot. |
| **Consoles** | xterm.js in the browser, proxied SSH or `docker exec` / vrnetlab serial. |
| **Automation bridge** | On deploy: write `inventory/ansible.yml` and `inventory/nornir-hosts.yml`, seed NetBox optionally, open code-server in the lab folder. Lab guard stays on: only lab addresses (172.30.x.0/24 and 127.0.0.1) are reachable. |
| **Exercise packs** | Starter labs that map to this repo's projects (P07 VLAN lifecycle, P11 campus fabric, firewall-track projects) with a check script that grades the result. |

## 5. Device catalog for this PC

| Device in the portal | Real OS / kind | RAM | Where the image comes from |
|---|---|---|---|
| Cisco router (IOS-XE CLI) | IOL, `cisco_iol` | ~0.5 GB | CML Free: download the reference-platform ISO from Cisco (free account) |
| Cisco Catalyst switch (L2/L3) | IOL-L2, `cisco_iol type: L2` | ~0.5 GB | Same CML ISO |
| Cisco Catalyst 8000v router (RESTCONF/NETCONF) | `cisco_c8000v` | 4 GB | software.cisco.com, free with a Cisco account |
| Cisco Nexus 9000 | NX-OSv 9000, `cisco_n9kv` | 8 GB (lite: ~6) | software.cisco.com (Nexus 9000v is a free download) |
| Palo Alto firewall | PA-VM KVM, `paloalto_panos` / API mock | 6.5 / 0.1 GB | Palo Alto support portal; eval licence via your account team. Unlicensed boots and accepts config/commit/XML API, with limited features. Without an image, use the repo's **firewall API mock** (`paloalto-pavm-mock`) |
| Palo Alto Panorama | mock (default) / Panorama KVM (solo) | 0.1 / 16 GB | Repo mock / Palo Alto support portal |
| Wireless LAN controller | Catalyst 9800-CL, generic KVM node | 8 GB | software.cisco.com |
| Access points | mock AP inventory + WLC config | ~0 | built-in |
| Arista switch | cEOS, `ceos` | 1.5 GB | arista.com, free account |
| Nokia switch / router | SR Linux | 1 GB | public |
| Generic router | FRR | 0.1 GB | public |
| Hosts / clients | network-multitool | 0.05 GB | public |

## 6. Lab profiles (built in)

All fit an 11 GB WSL2 budget. `netlab labs` lists them. Each has its own management subnet,
so several can run side by side when RAM allows.

| Profile | Nodes | RAM | KVM VMs |
|---|---|---|---|
| `starter` | 2 FRR, 1 SR Linux, 2 hosts. **Free images only**: proves the platform | 1.9 GB | 0 |
| `campus` | 2 IOL routers, 4 IOL-L2 Catalyst switches, 4 hosts | 3.2 GB | 0 |
| `security-edge` | PA-VM, IOL ISP router, IOL-L2 core, DMZ/inside/internet hosts, Panorama mock | 7.9 GB | 1 |
| `datacenter` | Nexus 9000v spine, 2 IOL-L2 leaves, 4 servers | 9.2 GB | 1 |
| `programmability` | 2 Catalyst 8000v (RESTCONF/NETCONF), 2 IOL routers | 9.0 GB | 2 |

Real Panorama ("Panorama solo") is not in phase 1: it needs 16 GB+ by itself.

**Biggest upgrade:** 32 GB RAM. Then you can run PA-VM + N9Kv together, or real Panorama + one PA-VM.

## 7. Setup (one time)

`netlab` installs with the repo (`python -m pip install -e .`) and runs from the Windows prompt.
It drives WSL2 for you (`wsl -d Ubuntu -u root -- ...`).

1. **Give WSL2 more RAM** (Windows PowerShell):

    ```powershell
    powershell -ExecutionPolicy Bypass -File shared\lab\netlab\setup-host.ps1
    wsl --shutdown
    ```

2. **Docker Desktop:** Settings > Resources > WSL integration > turn **off** "Ubuntu".
   containerlab needs Docker Engine *inside* the distro, because it wires links between container
   network namespaces that Docker Desktop's engine keeps out of reach. Docker Desktop keeps
   working for everything else (mocks, NetBox).

3. **Install Docker Engine, containerlab and vrnetlab** in Ubuntu. The first run enables systemd
   and asks you to `wsl --shutdown`; run it again to install:

    ```bash
    sudo bash /mnt/d/Network_Automation_LABS/shared/lab/netlab/setup-wsl.sh
    ```

4. **Check** from Windows: `netlab doctor`. Every line should say PASS.

## 8. Using it

```powershell
netlab doctor                     # WSL2, real KVM guest run, Docker Engine, containerlab, vrnetlab
netlab catalog                    # every device and what it costs
netlab labs                       # built-in profiles
netlab deploy starter             # free lab, no vendor downloads needed
netlab status starter
netlab destroy starter
```

**Vendor images.** `netlab images` shows which are ready and where to download the rest.
Build each one once:

```powershell
netlab image-build cisco-iol-l2   C:\Users\you\Downloads\<IOL-L2 binary from the CML ISO>
netlab image-build paloalto-pavm  C:\Users\you\Downloads\PA-VM-KVM-11.1.4.qcow2
netlab image-build cisco-n9kv     C:\Users\you\Downloads\nexus9300v64.10.5.2.F.qcow2
netlab image-build arista-ceos    C:\Users\you\Downloads\cEOS64-lab-4.33.1F.tar.xz
```

vrnetlab is picky about file names. If a build produces nothing, read the README in
`/opt/vrnetlab/<vendor>/<platform>/` and rename the file. The built tag is recorded in
`.local/netlab/images.yml`, and labs pick it up automatically.

**Your own labs.** Copy a profile from `shared/lab/netlab/netlab/labs/` and edit it:

```yaml
name: mylab
mgmt_subnet: 172.30.10.0/24
nodes:
  fw1: {device: paloalto-pavm}
  sw1: {device: cisco-iol-l2}
  pc1: {device: linux-host, ip: 10.1.1.10/24, gateway: 10.1.1.1}
links:
  - [fw1:eth1, sw1:eth1]          # always ethN here; netlab maps it to the vendor's name
  - [sw1:eth2, pc1:eth1]
```

`netlab plan mylab.yml` validates ports, checks free RAM and writes the files without deploying.
`netlab deploy mylab.yml` refuses to start a lab that does not fit (`--force` overrides).

**What deploy writes** to `.local/netlab/labs/<lab>/` (gitignored):

| File | Use |
|---|---|
| `<lab>.clab.yml` | the generated containerlab topology |
| `inventory/ansible.yml` | groups per device (`paloalto_pavm`), role (`role_firewall`) and vendor (`vendor_cisco`) |
| `inventory/nornir-hosts.yml` | Nornir SimpleInventory hosts |
| `lab.json` | node, device, management IP, image |

containerlab's own runtime folders (`clab-<lab>/`, node configs, TLS certs) go to
`/var/lib/netlab` inside WSL. They have to live on a Linux filesystem: on `/mnt/d` file
permissions can't be set, and SR Linux and cEOS fail to start.

Inventories never contain passwords. They read `NETLAB_<VENDOR>_PASSWORD`, else `LAB_PASSWORD`
(see `.env.example`). The images' default lab logins:

| Device | Login |
|---|---|
| Cisco IOL, IOL-L2, C8000v, N9Kv | `admin` / `admin` |
| PA-VM | `admin` / `Admin@123` |
| Arista cEOS | `admin` / `admin` |
| Nokia SR Linux | `admin` / `NokiaSrl1!` |
| Panorama mock | `MOCK_USER` / `MOCK_PASSWORD` (default `admin` / `admin`) |

Heavy KVM devices keep booting for 5-15 minutes after `deploy` returns. `netlab status`
shows them as healthy once they are ready.

**Keep WSL running while a lab is up.** Windows stops the WSL2 VM about a minute after the
last WSL window or command exits, and every lab container stops with it. Docker starts them
again on the next WSL command, but addresses netlab set at deploy (linux-host `ip`) and any
config you typed are gone, and KVM devices reboot. `setup-host.ps1` sets `vmIdleTimeout=-1` in
`.wslconfig` to stop this (then `wsl --shutdown` once). `netlab portal` also holds WSL open
while it runs.

### Palo Alto without a vendor image

Two catalog devices run the repo's PAN-OS API mock, so you can practise Palo Alto automation
before (or without) getting a PA-VM image:

| Device | Answers as | Use it for |
|---|---|---|
| `paloalto-pavm-mock` | a PA-VM firewall (vsys1, three interfaces, zones, rules) | XML/REST API, commits, `test security-policy-match`, `show interface` / `show routing route`, User-ID tags |
| `paloalto-panorama-mock` | Panorama (device groups DG-DC / DG-BRANCH, template stack TS-DC) | shared objects, pre/post rules, `commit-all`, `show devicegroups` / `show templates`, dynamic address groups |

Build the image once (`netlab image-build paloalto-pavm-mock`), then add either device to a
lab. Each listens on `https://<mgmt-ip>` (port 443) with a self-signed lab certificate that
netlab creates at deploy, so pan-os-python, the `paloaltonetworks.panos` Ansible collection
and plain `curl -k` work as they would against a real device (turn certificate verification
off). Login `admin` / `admin` unless you set `MOCK_USER` / `MOCK_PASSWORD`.

What makes it worth practising against:

- **Commits validate references.** A rule naming an address, service or zone that does not
  exist fails the commit job with PAN-OS style `... is not a valid reference` lines, and the
  running config stays as it was. `<validate><full/></validate>` runs the same check without
  committing.
- **Policy match is evaluated**, not canned: `test security-policy-match` walks the running
  rulebase with address objects, groups, service ports and registered tags, and falls back to
  `intrazone-default` / `interzone-default` like a real firewall.
- **User-ID tag registration** (`type=user-id`) feeds dynamic address groups and policy match.

It is an API mock: it has no data plane, so traffic does not pass through it. The full list
of calls is in `shared/lab/mocks/netauto_mocks/panos/app.py`.

**Run automation from inside WSL.** The lab management networks (172.30.x.0/24) live on a
Docker bridge inside the WSL VM, so Windows cannot reach them directly. Run scripts and
Ansible in the Ubuntu shell (`cd /mnt/d/Network_Automation_LABS`).

### The portal

```powershell
netlab portal                     # opens http://127.0.0.1:8080 in your browser
netlab portal --port 8090 --no-browser
```

| Area | What it does |
|---|---|
| Left: devices | The catalog by vendor, with RAM, `VM` for KVM devices, and whether the image is built. Drag one onto the canvas. |
| Canvas | Drag from a device's blue dot to another device to cable them; the next free `ethN` is picked on each side. Click a cable to change its ports. Delete removes the selection. |
| Right: inspector | Lab settings and a live RAM meter, or the selected device's settings and state. **Plan** shows the budget, warnings and missing images. |
| Top bar | Open a built-in profile or one of your labs, New, Import a lab YAML, Save / Save as, Plan, Deploy, Destroy, Export (lab file, containerlab topology, Ansible, Nornir). |
| Bottom drawer | Deploy/destroy output as it happens, and one tab per console. Double-click a running device for its CLI (FRR `vtysh`, SR Linux `sr_cli`, cEOS `Cli`, vrnetlab VMs' serial console). |

Labs you save go to `.local/netlab/designs/<name>.yml`, the same format as above, so
`netlab deploy .local/netlab/designs/<name>.yml` works too. Built-in profiles are read-only:
Save as makes your own copy. Device badges show `booting` until a KVM device's health check
passes.

The portal listens on 127.0.0.1 only and refuses requests whose Host or Origin is not
localhost, so other web pages in your browser cannot drive it. There is no login: anyone who
can use this PC's localhost can deploy labs and open root consoles.

To change the UI: `cd shared/lab/netlab/portal-ui`, `npm ci`, then `npm run dev` (port 5173,
proxies the API to a running `netlab portal`) or `npm run build`. The build goes to
`netlab/portal/static/` and is committed, so running the portal needs only Python.

## 9. Build phases

| Phase | Delivers | Status |
|---|---|---|
| **1. Engine + CLI** | Setup scripts, catalog, image builder (vrnetlab wrapper), RAM guard, `netlab deploy/destroy/status/doctor`, 5 profiles, inventory generation | **built** |
| **2. Portal** | FastAPI + React Flow canvas, deploy button, boot progress, browser consoles | **built** |
| **3. Automation workspace** | code-server, NetBox sync, Panorama mock wired to PA-VM, real Panorama solo profile, 9800-CL + mock APs | planned |
| **4. Exercise packs** | Graded labs tied to repo projects, snapshot/reset | planned |

## 10. Safety

- Lab management networks are 172.30.x.0/24 inside WSL2, which the repo's lab guard allows.
  Nothing is published on your LAN.
- The lab guard stays on, so automation cannot reach real devices by accident.
- Vendor files and built images stay outside Git; `.local/` is gitignored.
