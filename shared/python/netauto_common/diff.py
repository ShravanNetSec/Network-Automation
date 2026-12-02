"""Config diffs that people can review.

``config_diff`` returns a unified diff plus counts. Volatile lines, such as
"Last configuration change at ..." or NTP clock periods, are stripped first so
that backups taken a minute apart don't show up as changes.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable
from dataclasses import dataclass

DEFAULT_IGNORE = (
    r"^! Last configuration change at",
    r"^! NVRAM config last updated at",
    r"^ntp clock-period",
    r"^Building configuration",
    r"^Current configuration :",
    r"^: Written by .* at",  # ASA
    r"^Cryptochecksum:",  # ASA
)


@dataclass(frozen=True)
class DiffResult:
    diff: str
    added: int
    removed: int

    @property
    def changed(self) -> bool:
        return bool(self.added or self.removed)

    def summary(self) -> str:
        return f"+{self.added} -{self.removed}" if self.changed else "no changes"


def normalise(text: str, ignore: Iterable[str] = DEFAULT_IGNORE) -> list[str]:
    patterns = [re.compile(p) for p in ignore]
    lines = []
    for line in text.replace("\r\n", "\n").split("\n"):
        stripped = line.rstrip()
        if any(p.search(stripped) for p in patterns):
            continue
        lines.append(stripped)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def config_diff(
    before: str,
    after: str,
    *,
    fromfile: str = "before",
    tofile: str = "after",
    ignore: Iterable[str] = DEFAULT_IGNORE,
    context: int = 3,
) -> DiffResult:
    a, b = normalise(before, ignore), normalise(after, ignore)
    lines = list(difflib.unified_diff(a, b, fromfile, tofile, n=context, lineterm=""))
    added = sum(1 for ln in lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in lines if ln.startswith("-") and not ln.startswith("---"))
    return DiffResult("\n".join(lines), added, removed)
