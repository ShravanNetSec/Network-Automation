"""The read-only guard: the single most important file in this project.

A "bulk command runner" that accepts any command is a mass-change tool with no
safety controls. This guard allows only commands that read state, and it blocks the
ways a read-only-looking command can still write or chain:

* ``show running-config | redirect flash:x`` / ``| tee`` / ``| append`` → writes a file
* ``show version ; reload`` / newlines → command chaining
* ``show tech-support`` → not dangerous, but it can run for minutes and load the CPU, so
  it's blocked by default and allowed only with an explicit ``allow_heavy``
* abbreviations: ``sh ip int br`` is fine, ``conf t`` is not

The policy is *allowlist first, then denylist*. Anything not positively recognised is refused.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

READ_VERBS = re.compile(r"^(?:sh(?:o(?:w)?)?|display|get|info)\b", re.IGNORECASE)
CHAINING = re.compile(r"[;\n\r`]|&&|\|\||\$\(")
# pipe modifiers that only filter or format output
SAFE_PIPES = re.compile(
    r"^\s*(?:i(?:nclude)?|e(?:xclude)?|b(?:egin)?|s(?:ection)?|c(?:ount)?|json|"
    r"display (?:json|xml|set)|no-more|match|except|last \d+|grep|cut|head|tail|sort)\b",
    re.IGNORECASE,
)
# words that must not appear in the command itself (conservative on purpose:
# a few harmless commands such as Junos `show system commit` are refused too)
DENY_WORDS = re.compile(
    r"\b(?:redirect|tee|append|save|copy|write|delete|erase|reload|restart|clear|debug|"
    r"configure|commit|rollback|request|set|shutdown|format|undebug|test)\b",
    re.IGNORECASE,
)
# pipe targets that write files or start a shell, even though they follow a "show"
PIPE_WRITES = re.compile(
    r"\b(?:redirect|tee|append|save|copy|write|file|bash|python|run|exec|source)\b", re.IGNORECASE
)
# filters whose argument is a regex that may itself contain "|", e.g. include (up|down)
REGEX_FILTERS = re.compile(
    r"^\s*(?:i(?:nclude)?|e(?:xclude)?|b(?:egin)?|s(?:ection)?|match|except|" r"grep)\b",
    re.IGNORECASE,
)
HEAVY = re.compile(r"\b(?:tech(?:-support)?|logging all|debug|core-dump)\b", re.IGNORECASE)


class CommandRefusedError(ValueError):
    pass


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str


def check(command: str, allow_heavy: bool = False) -> Verdict:  # noqa: PLR0911
    """One early return per policy rule: reads top to bottom like the policy itself."""
    cmd = command.strip()
    if not cmd:
        return Verdict(False, "empty command")
    if CHAINING.search(cmd):
        return Verdict(False, "command chaining (; newline && || $( `) is not allowed")
    head, *pipes = (part.strip() for part in cmd.split("|"))
    if not READ_VERBS.match(head):
        return Verdict(False, "not a read command (allowed verbs: show/display/get/info)")
    if m := DENY_WORDS.search(head):
        return Verdict(False, f"contains a state-changing keyword {m.group(0)!r}")
    previous = ""
    for p in pipes:
        if PIPE_WRITES.search(p):
            return Verdict(False, f"pipe '| {p}' is not an output filter")
        if SAFE_PIPES.match(p):
            previous = p
            continue
        # "include (up|down)" splits into "include (up" + "down)". A single token after a
        # regex filter is treated as part of that regex; anything with spaces is refused.
        if REGEX_FILTERS.match(previous) and p and not re.search(r"\s", p):
            continue
        return Verdict(False, f"pipe '| {p}' is not an output filter")
    if HEAVY.search(cmd) and not allow_heavy:
        return Verdict(False, "heavy command (tech-support etc.): pass allow_heavy explicitly")
    return Verdict(True, "read-only")


def enforce(command: str, allow_heavy: bool = False) -> str:
    v = check(command, allow_heavy)
    if not v.allowed:
        raise CommandRefusedError(f"refused {command!r}: {v.reason}")
    return command.strip()
