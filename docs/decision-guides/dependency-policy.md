# Dependency policy

Network automation breaks quietly when a library changes underneath it. So the library pins **everything**:

| What | Where | How it is pinned |
|---|---|---|
| Python direct deps | `pyproject.toml` | exact `==` versions |
| Python full tree | `requirements-lock.txt` | `pip freeze` of a clean install |
| Ansible collections | `shared/ansible/requirements.yml` | exact versions |
| Container images | `shared/lab/compose/*.yml`, `*.clab.yml` | exact tags, or a digest when the vendor only publishes `latest` (Batfish) |
| pre-commit hooks | `.pre-commit-config.yaml` | exact `rev` |
| CI tools | `.github/workflows/ci.yml` | exact versions |

**Upgrading:** bump one dependency per PR, read its changelog, run `make ci`, and record the
bump in the affected projects' `CHANGELOG.md`. Never upgrade during a change freeze.

**Known floating exception:** `ghcr.io/hellt/network-multitool:latest` is a test client
container with no versioned tags. It never runs automation code.
