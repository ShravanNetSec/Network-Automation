# 13. Safe change design

## Concept

Automation changes many devices quickly, and that includes the wrong change. Safe change design
assumes the change *will* fail sometimes and makes the failure **small, detected and reversed**.

The seven controls, all built into the library's `ChangeRunner` and the shared Ansible roles:

| # | Control | Question it answers | Library default |
|---|---|---|---|
| 1 | **Dry-run by default** | "What exactly will change?" | on; `--apply` to change |
| 2 | **Pre-checks** | "Is the device healthy enough to change?" (HA synced, no pending commit, CPU OK, peer up) | `precheck()` / `precheck` role |
| 3 | **Backup** | "Can I get back to exactly where I was?" | before every change, sha256-verified |
| 4 | **Blast radius** | "How many devices can this run break at most?" | 10 devices; canary first; batch size 1 |
| 5 | **Approval gate** | "Did a human agree to the destructive part?" | required when a plan is destructive |
| 6 | **Post-checks** | "Did it work, and did nothing else break?" | `postcheck()` / `postcheck` role |
| 7 | **Automatic rollback** | "If not, put it back, now" | on post-check or apply failure |

Plus the operational wrappers: **maintenance windows** (`precheck_window_start/end`) and
**notifications** (`notify` role).

```mermaid
flowchart TD
    a([start]) --> br{targets ≤ max_devices?}
    br -- no --> s1([stop: blast radius]):::destructive
    br -- yes --> pre[pre-checks + plan, read-only]:::ro
    pre --> dry{--apply?}
    dry -- no --> rep([report the plan]):::ro
    dry -- yes --> ap{destructive?}
    ap -- yes --> gate{approved?}:::destructive
    gate -- no --> s2([stop: not approved]):::ro
    gate -- yes --> can
    ap -- no --> can[canary device]:::change
    can --> pc{post-check OK?}
    pc -- no --> rb[rollback canary, stop run]:::destructive
    pc -- yes --> batch[next batch]:::change
    batch --> pc2{post-check OK?}
    pc2 -- yes --> batch
    pc2 -- no --> rb2[rollback device, halt remaining]:::destructive
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef destructive fill:#ffd6d6,stroke:#cf222e,color:#4a0a0a
```

## Example

```python
--8<-- "ex13_safe_change.py"
```

Output:

```text
dry-run: exit=2 [sw1=would_change, sw2=would_change]
apply: exit=0 [sw1=applied, sw2=applied]
re-apply: exit=0 [sw1=no_change, sw2=no_change]
apply with a failure: exit=21 [sw3=applied, sw4=postcheck_failed_rolled_back, sw5=skipped]
sw4 restored to backup: True
```

Read the last run carefully. sw4's post-check failed, so sw4 was rolled back and **sw5 was never
touched**. sw3 stays changed because its own post-check passed. If the change itself is bad
everywhere, roll sw3 back as well (re-run with the previous intent). That's a decision for a
human, not the runner.

### Designing good pre- and post-checks

| Good check | Why |
|---|---|
| HA pair in sync, peer healthy (PAN-OS `show high-availability state`) | changing an out-of-sync pair is a classic outage |
| No uncommitted candidate changes from other admins | otherwise your commit ships their half-finished work |
| BGP neighbours Established, prefix counts within ±X % | catches the routing impact of a policy/route-map change |
| Interfaces that were up are still up | catches the "wrong port" change |
| Application reachability probe (synthetic test) | the check that actually reflects user impact |
| Commit/push job result = OK, *and* the object exists in running config | "API said success" isn't enough |

Bad checks: "ping the device" (proves almost nothing), or checks that compare volatile counters.

### Rollback, per platform

| Platform | Mechanism | Caveat |
|---|---|---|
| PAN-OS / Panorama | load a saved/imported config (`load config from`) or **revert** before commit; commit again | Panorama: you must also re-push |
| NETCONF devices | **confirmed commit**: auto-reverts unless confirmed within N minutes | the best built-in safety net there is; use it |
| Junos | `commit confirmed`, `rollback 1` | same idea |
| Arista EOS | config sessions + `configure replace`, `commit timer` | |
| Cisco IOS-XE | `configure replace flash:backup.cfg` (needs archive) | merge-based "rollback" can leave added lines behind |
| Cisco ASA | no candidate/replace for most config, so re-apply the inverse commands or restore the backup carefully | test the inverse in the lab |
| Terraform-managed | revert the commit and `apply` | state must be healthy |

## Common mistakes

- **Rollback that was never tested.** It fails exactly when you need it. Test it in CI (chapter 9).
- **Rollback that depends on the thing you just broke** (management access through the firewall you just changed). Keep out-of-band access, and on NETCONF/Junos use confirmed commits.
- **Batch size 50 on the first run.** Canary first, always.
- **Approval fatigue.** If every trivial change needs approval, approvals become a rubber stamp. Gate *destructive* changes and use the dry-run plan as the approval artefact.
- **Retrying a failed change in a loop.** Retries are for transient API errors (429, timeouts), never for "the change failed validation".

## Used by

Every change project. The implementation is in `shared/python/netauto_common/safety.py` and `shared/ansible/roles/*`.
