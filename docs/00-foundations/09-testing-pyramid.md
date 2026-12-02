# 9. The testing pyramid for networks

## Concept

Every change gets tested at the cheapest layer that can catch the problem. Cheap tests run on
every commit in seconds. Expensive tests run less often, closer to production.

```mermaid
flowchart BT
    l1[Lint and schema<br/>yamllint, ruff, ansible-lint, pydantic<br/>seconds, every commit]:::ro
    l2[Unit tests<br/>templates, parsers, plan logic, mocks<br/>seconds, every commit]:::ro
    l3[Model-based analysis<br/>Batfish: reachability, ACL/rule impact<br/>minutes, every PR]:::ro
    l4[Lab integration<br/>containerlab / mock APIs: real apply + rollback<br/>minutes, every PR or nightly]:::change
    l5[Canary in production<br/>one device first, full checks<br/>per change]:::change
    l6[Production rollout<br/>batches, post-checks, auto-rollback]:::destructive
    l1 --> l2 --> l3 --> l4 --> l5 --> l6
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

| Layer | Catches | Tools in this library |
|---|---|---|
| Lint / schema | typos, bad YAML, wrong types, a rule name over 63 chars, non-FQCN modules | `yamllint`, `ruff`, `mypy`, `ansible-lint`, pydantic models |
| Unit | template renders wrong, parser misses rows, plan computes the wrong diff, rollback path broken | `pytest` + fixtures + the FastAPI mocks |
| Batfish | "this ACL change blocks DNS from branch", "this new rule is shadowed", unreachable prefixes | `pybatfish` (P13, P15, P21) |
| Lab | the device actually accepts the config; idempotency on real software; timings | containerlab, mock APIs (P40) |
| Canary | anything environmental | `ChangePolicy(canary=True)`, Ansible `serial: 1` |
| Production | the long tail | post-checks + automatic rollback + monitoring |

### What "tested" means in this library

Every project's README has a **Validation Status** table that states, per layer, what actually
ran:

- ✅ executed here (unit tests, mocks, containerlab, Batfish, linting)
- 🧪 written for the real platform but **not executed against it**, with the exact steps to run it in your lab

A mock proves your code handles the API's *shape and behaviour* (async jobs, errors, paging).
It doesn't prove the real platform accepts your config. Don't blur the two.

## Example: a unit test for a rollback path

From `shared/python/tests/test_safety.py`. The fake device fails mid-apply, and the test proves
the original config comes back:

```python
def test_apply_failure_rolls_back_to_backup(tmp_path) -> None:
    store = BackupStore(tmp_path)
    d = FakeDevice("fw1", fail_apply=True)          # apply() leaves junk, then raises
    _, report = run([d], apply=True, backups=store)
    assert report.exit_code == ExitCode.CHANGE_FAILED_ROLLED_BACK
    assert d.config == {"hostname x"}               # junk removed, original restored
    assert d.calls[-1] == "rollback"
    assert store.latest("fw1").read() == "hostname x"
```

And a fault-injection test against the mock Panorama. A real API behaviour (commit fails
validation) gets reproduced on demand:

```python
fw.post("/_mock/faults", json={"name": "commit_fail", "count": 1})
...
assert final.findtext("result") == "FAIL"           # job finished, but failed
assert running_config_unchanged
```

### Tests every change project must have

1. Dry-run makes **no** write calls.
2. Apply makes exactly the planned writes.
3. **The second apply changes nothing** (idempotency).
4. A failed apply and a failed post-check both **roll back**.
5. The blast-radius limit and the approval gate block what they should.
6. A parser/template test against **recorded fixtures** from each OS version you support.

## Common mistakes

- Only testing the happy path. The rollback code is the code you need most and run least, so test it every commit.
- Tests that need a live device. They won't run in CI and they'll rot. Record fixtures once, then test offline.
- Mocks that are too kind: they always succeed instantly. Real APIs are async, paginated and rate-limited. The library's mocks are deliberately not kind.
- Treating "it worked in the lab" as "it's safe". Labs don't have your production scale, routing table or other admins' pending changes. That's why canary and post-checks exist.

## Used by

All projects (unit + lint). Batfish: P13, P15, P21, P35. Lab integration: P40. The pipeline that strings them together: P40.
