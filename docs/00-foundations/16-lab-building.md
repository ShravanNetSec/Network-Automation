# 16. Lab building

## Concept

You need somewhere safe to break things. Different labs answer different questions:

| Lab type | Answers | Examples | Cost |
|---|---|---|---|
| **Mocks / fixtures** | "Does my code handle the API's shape, async jobs, errors and paging?" | this repo's FastAPI mocks, recorded outputs | free, instant, offline, CI-friendly |
| **Container labs** | "Does real network software accept my config and converge?" | containerlab + FRR, SR Linux, cEOS, Cisco XRd/c8000v (user-supplied) | free–cheap; Linux/WSL2 |
| **VM labs** | "Does this vendor appliance behave as I expect?" | EVE-NG, GNS3, CML, vendor eval VMs (PAN-OS, FortiGate, ASAv) | licences and RAM |
| **Remote sandboxes** | "Can I try a platform I can't run locally?" | Cisco DevNet Sandbox, VMware Hands-on Labs | free, time-limited |
| **Cloud emulators** | "Does my IaC plan and apply?" | LocalStack, `terraform plan` | free tier |
| **Model-based** | "What *would* happen?" | Batfish | free |

```mermaid
flowchart LR
    m[Mocks<br/>seconds]:::ro --> c[containerlab<br/>minutes]:::ro --> v[Vendor VM / sandbox<br/>hours]:::change --> s[Staging / canary<br/>production-like]:::destructive
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

### containerlab essentials

A topology is YAML: nodes (kind + image) and links. That makes the lab itself code you can
version and run in CI.

```bash
sudo containerlab deploy  -t shared/lab/containerlab/core-frr.clab.yml   # bring up
sudo containerlab inspect -t shared/lab/containerlab/core-frr.clab.yml   # mgmt IPs
docker exec -it clab-core-r1 vtysh -c "show bgp summary"                 # poke a node
sudo containerlab graph   -t shared/lab/containerlab/core-frr.clab.yml   # web topology view
sudo containerlab destroy -t shared/lab/containerlab/core-frr.clab.yml --cleanup
```

### Security platforms in a lab

| Platform | Practical lab option |
|---|---|
| PAN-OS firewall / Panorama | PAN-OS VM-Series and Panorama eval licences (through your Palo Alto Networks account team or partner); this repo's mock for daily development |
| Cisco ASA / FTD | ASAv / FTDv eval, Cisco CML, DevNet sandboxes |
| Cisco ISE | DevNet ISE sandbox (reservable); ISE eval VM (needs a lot of RAM) |
| FortiGate | FortiGate-VM eval (permanent trial with limits) |
| VMware NSX | VMware Hands-on Labs |
| AWS | LocalStack for plan/apply tests; a dedicated sandbox account with budget alarms for real tests |

## Example: this repo's lab, end to end

```bash
# 1. offline: in-process mocks (what CI uses)
python -m tools.tasks test
# 2. mock APIs as real HTTP servers
docker compose -f shared/lab/compose/mocks.yml up -d --build
curl -s http://127.0.0.1:8444/_mock/health          # Panorama mock
# 3. real routing software (inside WSL2/Linux)
sudo containerlab deploy -t shared/lab/containerlab/core-frr.clab.yml
```

Full instructions: [Lab guide](../lab.md).

## Common mistakes

- **A lab that only exists on one person's laptop.** Topologies, configs and startup steps belong in Git.
- **Lab IPs that overlap production**, and a laptop with VPN access to production. That's how "lab" scripts hit real devices. This library's lab guard is a seatbelt here, not a replacement for network separation.
- **Over-building.** A 40-node EVE-NG topology for a test that needs 2 FRR containers. Use the cheapest lab that answers the question.
- **Never testing on the real platform.** Mocks and containers catch most bugs, not all of them. That's why every project's Validation Status says what ran where.
- **Leaving eval VMs and cloud labs running.** Destroy them when you're done, and set budget alarms.

## Used by

All projects. The shared lab framework is in `shared/lab/`.
