# Choosing where automation runs

| Runner | Trigger | Good for | Weak at |
|---|---|---|---|
| **Laptop / jump host** | a human | learning, break-glass | audit, consistency, credentials on laptops |
| **cron / systemd timer** | schedule | simple read-only jobs (backups, reports) | visibility, retries, RBAC |
| **CI pipeline** (GitHub Actions, GitLab CI) | Git events | anything Git-driven: lint, test, plan on PR, apply on merge | interactive ops, non-Git triggers |
| **AWX / AAP** | API, schedule, survey, workflow | RBAC, credential vaulting, self-service job templates, approvals, audit | being a CI system; complex data logic |
| **Event-Driven Ansible / SOAR** | events | closed-loop remediation, incident enrichment | anything that needs human judgement first |
| **Portal / ChatOps** | users | self-service requests, read-only queries | becoming a second source of truth |

```mermaid
flowchart LR
    git([Git push / PR]):::ext --> ci[CI: lint, test, plan]:::ro
    ci -->|merge| awx[AWX job template<br/>holds credentials + RBAC]:::change
    sched([schedule]):::ext --> awx
    portal([portal / chat]):::ext -->|approved request| awx
    ev([events]):::ext --> eda[EDA rulebook]:::ro --> awx
    awx --> net[(network)]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

**Recommended target architecture:** every trigger ends at **one execution layer** (AWX or a
single deploy pipeline) that owns the credentials, logging and concurrency control. Then the
safety rails only have to be right in one place.

## Projects

P40 (CI/CD), P41 (AWX), P37 (EDA), P42 (portal), P43 (ChatOps).
