# Foundations primer

The "textbook" part of the library. Every chapter follows the same structure:
**concept → diagram → small runnable example → common mistakes → projects that use it**.

The runnable examples live in `docs/00-foundations/examples/` and are **tested in CI**
(`tools/tests/test_foundation_examples.py`). The code and the output shown in each chapter
are what actually runs.

| # | Chapter | Runnable example | Used by |
|---|---------|------------------|---------|
| 1 | [Why network automation](01-why-automation.md): maturity model, KPIs | | all |
| 2 | [Tooling landscape](02-tooling-landscape.md): Ansible, Python, Nornir, Terraform, SDKs, controllers | | all |
| 3 | [Data models and formats](03-data-models-formats.md): YAML, JSON, XML, YANG, NETCONF, RESTCONF, gNMI, OpenConfig | `ex03_formats.py` | P11, P29, P36 |
| 4 | [APIs for security engineers](04-apis-for-security-engineers.md): PAN-OS XML/REST, commit/push, jobs; ISE ERS; NSX Policy; ASA | `ex04_panos_api.py` | P17–P31 |
| 5 | [Source of truth and intent](05-source-of-truth.md) | | P01, P19, P45 |
| 6 | [Jinja2 deep dive](06-jinja2.md) | `ex06_jinja.py` | P08, P11, P14, P29 |
| 7 | [Parsing unstructured output](07-parsing.md): TextFSM, TTP, Genie | `ex07_textfsm.py` | P04, P09, P24 |
| 8 | [Idempotency, declarative vs imperative, drift](08-idempotency-drift.md) | `ex08_idempotency.py` | P07, P13, P17 |
| 9 | [Testing pyramid](09-testing-pyramid.md) | (the repo's own tests) | P15, P40 |
| 10 | [Git workflow for network teams](10-git-workflow.md) | | P02, P21, P40 |
| 11 | [CI/CD for networks](11-cicd.md) | | P21, P40, P41 |
| 12 | [Secrets management](12-secrets.md) | `ex12_secrets.py` | P05, all |
| 13 | [Safe change design](13-safe-change-design.md) | `ex13_safe_change.py` | every change project |
| 14 | [Observability](14-observability.md) | | P03, P27, P36 |
| 15 | [Event-driven automation and SOAR](15-event-driven-soar.md) | `ex15_event_rules.py` | P27, P31, P37 |
| 16 | [Lab building](16-lab-building.md) | | all |
| 17 | [AI in network operations](17-ai-in-netops.md) | | P44 |

!!! tip "Suggested reading order for the Security Engineer track"
    1 → 2 → 4 → 13 → 8 → 12 → 6 → 5 → 9 → 10 → 11. Then the rest as each project needs them.
