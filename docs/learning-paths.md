# Learning paths

Three tracks through the library. Each box is a project. Do them in order, because later
projects reuse the earlier ones' code and assume their concepts. Colours show the level:
🟢 beginner, 🟡 intermediate, 🔴 advanced, ⚫ capstone.

## Security Engineer track

For firewall/IDS/IPS/ISE engineers. It starts with the firewall projects you'll recognise
from daily work and builds up to multi-vendor policy abstraction.

```mermaid
flowchart LR
    P01[P01 NetBox SoT]:::b --> P02[P02 Config backup]:::b --> P05[P05 Secrets]:::b --> P17[P17 Panorama policy-as-code]:::i
    P17 --> P19[P19 Object/DAG sync]:::i --> P20[P20 Rule hygiene]:::a --> P24[P24 ASA automation]:::i
    P24 --> P23[P23 Threat-intel EDL]:::i --> P30[P30 ISE ERS]:::i --> P21[P21 FW change pipeline]:::a
    P21 --> P26[P26 NSX DFW]:::a --> P27[P27 FW incident automation]:::c --> P29[P29 Unified FW abstraction]:::c
    classDef b fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef i fill:#fff3b0,stroke:#9a6700,color:#3d2a00
    classDef a fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef c fill:#d0d0d0,stroke:#24292f,color:#111111
```

## Core Network track

Switching and routing, with config generation, validation and telemetry.

```mermaid
flowchart LR
    P01[P01 NetBox SoT]:::b --> P02[P02 Config backup]:::b --> P03[P03 Health report]:::b --> P04[P04 Bulk commands]:::b
    P04 --> P07[P07 VLAN lifecycle]:::b --> P12[P12 BGP provisioning]:::i --> P13[P13 IGP drift]:::i
    P13 --> P10[P10 OS upgrades]:::a --> P15[P15 Batfish what-if]:::a --> P36[P36 Streaming telemetry]:::a
    classDef b fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef i fill:#fff3b0,stroke:#9a6700,color:#3d2a00
    classDef a fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

## NetDevOps / Platform track

Pipelines, platforms and self-service: the "automation of the automation".

```mermaid
flowchart LR
    P05[P05 Secrets]:::b --> P35[P35 Golden config]:::i --> P15[P15 Batfish what-if]:::a --> P40[P40 CI/CD pipeline]:::a
    P40 --> P41[P41 AWX]:::i --> P37[P37 Event-driven]:::a --> P42[P42 Self-service portal]:::c
    P42 --> P44[P44 AI-ops MCP server]:::c --> P45[P45 Branch ZTP capstone]:::c
    classDef b fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef i fill:#fff3b0,stroke:#9a6700,color:#3d2a00
    classDef a fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef c fill:#d0d0d0,stroke:#24292f,color:#111111
```

!!! tip "Already know Terraform and AWS?"
    Do **P18** (Panorama with Terraform) straight after P17, and **P32** whenever you like.
    Those two compare a tool you know with the Ansible/Python approach.
