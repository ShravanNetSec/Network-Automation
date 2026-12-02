# Contributing and conventions

## Adding a project

```bash
python -m tools.new_project P17     # scaffolds projects/P17-<slug>/ from projects/_template
python -m tools.build_index         # refreshes README / PROGRESS / docs tables
```

The scaffold contains all 20 mandatory README sections, each marked 🚧. A project is ✅
only when every item in the definition of done (PROGRESS.md) is met and its `project.yml`
validation entries are honest:

| `result` | Meaning | Shown as |
|---|---|---|
| `tested` | executed in this environment (unit tests, mocks, containerlab, Batfish, lint) | ✅ |
| `written` | written for the real platform but **not executed** against it | 🧪 |
| `n/a` | not applicable | ➖ |

## Diagram conventions

Mermaid only, so diagrams render on GitHub and in MkDocs. Use the same colour classes everywhere:

```mermaid
flowchart LR
    a[read-only]:::ro --> b[change]:::change --> c[destructive / approval]:::destructive --> d[external system]:::ext
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

```text
classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

`python -m tools.check_mermaid` runs structural checks offline. `--mmdc` renders every
block with mermaid-cli, which is what CI does.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/) scoped by project:
`feat(P17): panorama policy-as-code with check mode and rollback`,
`fix(shared): ...`, `docs(foundations): ...`, `chore(deps): ...`.
Commit one project at a time, and only once its lint and tests pass.

## Code standards

- Python 3.11+, type hints, `ruff` + `black` + `mypy --strict`, pytest with ≥ 80 % coverage on logic modules.
- Ansible: FQCN modules, `ansible-lint` production profile, idempotent (a second run gives `changed=0`).
- Terraform: `terraform fmt`, `tflint`, `checkov`; `plan` before `apply`.
- No credentials in the repo, ever. Use env vars or `*_FILE` paths, Ansible Vault, or HashiCorp Vault (P05).
