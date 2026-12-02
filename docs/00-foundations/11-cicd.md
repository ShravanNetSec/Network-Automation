# 11. CI/CD for networks

## Concept

**CI** (continuous integration) runs the testing pyramid (chapter 9) automatically on every
push and PR. **CD** (continuous delivery/deployment) promotes an approved change through
environments with gates. For networks, "deployment" is a change to production, so CD always
keeps its safety rails and usually keeps a human approval.

```mermaid
flowchart LR
    pr([PR opened]):::ext --> lint[Lint + schema]:::ro --> unit[Unit tests]:::ro --> bf[Batfish analysis]:::ro
    bf --> plan[Dry-run plan vs<br/>staging/prod<br/>posted to PR]:::ro
    plan --> rev{Peer review +<br/>CAB approval}:::destructive
    rev -- approved --> merge([merge to main]):::ext
    merge --> lab[Deploy to lab<br/>integration tests]:::change
    lab --> canary[Canary: 1 device<br/>post-checks]:::change
    canary --> prod[Batches + post-checks]:::change
    prod -- failure --> rb[Auto-rollback + page]:::destructive
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

### Design rules

1. **The same code path for CI and humans.** CI runs `make check` and `make apply`, not a separate script. If it works in the pipeline, it works from a laptop, and vice versa.
2. **Dry-run on PR, apply on merge.** The PR shows the exact plan, and merging is the approval to apply *that* plan.
3. **Approval is data.** After approval, the pipeline sets `NETAUTO_APPROVED_CHANGE=<change-id>`, which is what `netauto_common.safety.env_or_prompt_approver` checks. There's no TTY in CI, so no approval means no destructive change, by design.
4. **Runners close to the network.** Hosted CI runners can't (and shouldn't) reach your management network. Use **self-hosted runners** in a management VLAN, with an outbound-only connection to the CI service.
5. **Credentials are injected by the CI system**: environment secrets with protection rules, or OIDC to a vault. Never stored in the repo, never printed in logs.
6. **One deploy at a time per target.** Use a concurrency group (`concurrency:` in GitHub Actions) so two merges never commit to the same Panorama at once.
7. **Exit codes drive the pipeline**: `2` = drift/changes pending, `20/21` = rolled back, `30` = rollback failed (page). See the [exit code table](../shared-library.md#exit-codes).

## Example: the shape of a network pipeline (GitHub Actions)

This repo's own `.github/workflows/ci.yml` covers the CI half. A deploy workflow adds this:

```yaml
jobs:
  plan:
    if: github.event_name == 'pull_request'
    runs-on: [self-hosted, netauto, lab]
    steps:
      - uses: actions/checkout@v4
      - run: make check                         # dry-run; exit 2 means "changes pending"
        continue-on-error: true
      - run: gh pr comment ${{ github.event.number }} --body-file reports/plan.md
        env: { GH_TOKEN: "${{ secrets.GITHUB_TOKEN }}" }

  apply:
    if: github.ref == 'refs/heads/main'
    runs-on: [self-hosted, netauto, prod]
    environment: production                   # protection rule = required reviewers
    concurrency: { group: panorama-prod, cancel-in-progress: false }
    steps:
      - uses: actions/checkout@v4
      - run: make apply
        env:
          PANOS_API_KEY: ${{ secrets.PANOS_API_KEY }}
          NETAUTO_APPROVED_CHANGE: ${{ vars.CHANGE_ID }}
```

## GitLab CI and AWX

- **GitLab CI**: the same stages (`lint`, `test`, `plan`, `deploy`), `rules:` for MR vs main, `environment:` with protected environments for approvals, `resource_group:` for one-at-a-time deploys.
- **AWX/AAP** (P41) is often the *CD engine*. CI calls the AWX API to launch a job template, and AWX holds the credentials and the RBAC. That keeps device credentials out of the CI system entirely.

## Common mistakes

- **Auto-applying to production on every merge with no window or approval.** Change management still applies; the pipeline just enforces it.
- **CI that only lints.** If the pipeline doesn't produce a *plan*, reviewers are approving YAML, not network changes.
- **Pipelines with standing admin credentials.** Scope tokens to what the job needs, and prefer short-lived credentials.
- **Flaky lab stages that everyone learns to ignore.** Fix them or remove them. A red build that people override trains people to override red builds.
- **No rollback stage.** The pipeline must know how to undo, not only how to do.

## Used by

P21 (firewall change pipeline), P40 (full NetDevOps pipeline), P41 (AWX as CD), P45.
