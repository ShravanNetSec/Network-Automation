"""Chapter 8: imperative vs declarative, and why idempotency matters.

Run: python docs/00-foundations/examples/ex08_idempotency.py
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Switch:
    vlans: dict[int, str] = field(default_factory=lambda: {1: "default", 30: "legacy"})
    commands_sent: list[str] = field(default_factory=list)

    def send(self, cmd: str) -> None:
        self.commands_sent.append(cmd)
        verb, vid, *name = cmd.split()
        if verb == "vlan":
            self.vlans[int(vid)] = name[0] if name else f"VLAN{vid}"
        elif verb == "no-vlan":
            self.vlans.pop(int(vid), None)


def imperative_add(sw: Switch, vid: int, name: str) -> None:
    """'Do this': sends the command every run, whether or not it is needed."""
    sw.send(f"vlan {vid} {name}")


def declarative_plan(current: dict[int, str], desired: dict[int, str], prune: bool) -> list[str]:
    """'Make it look like this': compute only the difference."""
    cmds = [f"vlan {v} {n}" for v, n in sorted(desired.items()) if current.get(v) != n]
    if prune:  # removing things you don't know about is a *destructive* decision
        cmds += [f"no-vlan {v}" for v in sorted(current) if v not in desired and v != 1]
    return cmds


def main() -> str:
    desired = {1: "default", 10: "users", 20: "voice"}
    lines = []

    sw = Switch()
    for _ in range(2):
        imperative_add(sw, 10, "users")
    lines.append(f"imperative, 2 runs: {len(sw.commands_sent)} commands sent")

    sw = Switch()
    for run in (1, 2):
        plan = declarative_plan(sw.vlans, desired, prune=False)
        for cmd in plan:
            sw.send(cmd)
        lines.append(f"declarative run {run}: changed={bool(plan)} plan={plan}")

    lines.append(f"drift left behind (VLAN 30): {30 in sw.vlans}")
    lines.append(f"with prune=True the plan would be: {declarative_plan(sw.vlans, desired, True)}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(main())
