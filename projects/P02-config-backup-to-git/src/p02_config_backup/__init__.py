"""P02: multi-vendor configuration backup to Git, with diffs and change alerts.

inventory → collect (parallel, read-only) → sanitize (strip secrets/volatile lines)
→ write + commit to a Git repo → change summary → report + optional webhook alert
"""

__version__ = "1.0.0"
