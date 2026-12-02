"""P04: bulk read-only command runner with structured parsing.

commands.yml → guard (read-only allowlist) → run on many devices in parallel
→ parse (json / TextFSM-ntc-templates / TTP / Genie / raw) → per-device files + per-command CSV
"""

__version__ = "1.0.0"
