# When *not* to automate (yet)

Automation is a multiplier: it multiplies good process and it multiplies bad process. Hold off, or
automate only the read-only part, when any of these hold:

| Signal | Why it hurts | Do this instead |
|---|---|---|
| The task happens a few times a year and is different each time | you'll spend more on the tool than the task | a good runbook; automate the *checks* |
| Nobody agrees on the correct outcome | you'll encode one person's opinion | agree a standard first (and write it as data) |
| The input data is wrong or missing | garbage in, garbage pushed everywhere | fix the source of truth (P01); start with reports |
| No safe way to roll back, and no lab | one bad run with no undo | build the lab and backups first (chapters 13, 16) |
| It's a one-time migration with heavy judgement | the edge cases dominate | tool-*assisted*: generate + verify + human review (P25) |
| The platform is about to be replaced | wasted effort | automate the migration instead |
| You'd be automating around a vendor bug or a broken design | the automation becomes the design | fix the root cause |

## The cost check (rough)

```text
worth it  ≈  (minutes per run × runs per year × people)  +  (incidents avoided × cost per incident)
             ─────────────────────────────────────────────────────────────────────────────────────────
             (build time + maintenance time per year)
```

Risk reduction and audit evidence often matter more than time saved, which is why
read-only automation (backups, compliance, hygiene reports) almost always pays off.

## Projects

P20 is report-only by default for exactly these reasons. P25 is "assist, don't auto-migrate".
