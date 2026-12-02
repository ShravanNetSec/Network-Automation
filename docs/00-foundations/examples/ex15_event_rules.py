"""Chapter 15: a minimal event -> rule -> action engine with dedup and rate limiting.

These are the same ideas Event-Driven Ansible rulebooks and SOAR playbooks use, in 60 lines.
Run: python docs/00-foundations/examples/ex15_event_rules.py
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

Event = dict[str, str | int]


@dataclass
class Rule:
    name: str
    condition: Callable[[Event], bool]
    action: str
    dedup_key: Callable[[Event], str]
    window_s: int = 300  # identical events inside the window fire once
    max_actions_per_window: int = 3  # circuit breaker: stop an automation storm
    requires_approval: bool = False
    _last_fired: dict[str, int] = field(default_factory=dict)
    _fired_ts: list[int] = field(default_factory=list)

    def evaluate(self, ev: Event) -> str | None:
        if not self.condition(ev):
            return None
        now = int(ev["ts"])
        key = self.dedup_key(ev)
        if now - self._last_fired.get(key, -(10**9)) < self.window_s:
            return f"{self.name}: duplicate of {key}, suppressed"
        self._fired_ts = [t for t in self._fired_ts if now - t < self.window_s]
        if len(self._fired_ts) >= self.max_actions_per_window:
            return f"{self.name}: rate limit hit -> page a human instead"
        self._last_fired[key] = now
        self._fired_ts.append(now)
        gate = " (queued for approval)" if self.requires_approval else ""
        return f"{self.name}: {self.action} {key}{gate}"


RULES = [
    Rule(
        name="intf-flap",
        condition=lambda e: e["type"] == "LINK_UPDOWN" and int(e.get("flaps", 0)) >= 5,
        action="shutdown + ticket",
        dedup_key=lambda e: f"{e['host']}:{e['intf']}",
        requires_approval=True,  # shutting ports is disruptive
    ),
    Rule(
        name="bgp-down",
        condition=lambda e: e["type"] == "BGP_ADJCHANGE" and e.get("state") == "Idle",
        action="collect diagnostics + notify",  # read-only action: safe to automate fully
        dedup_key=lambda e: f"{e['host']}:{e['peer']}",
    ),
]


def run(events: list[Event]) -> list[str]:
    results = []
    for ev in events:
        for rule in RULES:
            outcome = rule.evaluate(ev)
            if outcome:
                results.append(outcome)
    return results


def main() -> str:
    events: list[Event] = [
        {"ts": 0, "type": "BGP_ADJCHANGE", "host": "r1", "peer": "10.0.12.2", "state": "Idle"},
        {"ts": 5, "type": "BGP_ADJCHANGE", "host": "r1", "peer": "10.0.12.2", "state": "Idle"},
        {"ts": 10, "type": "LINK_UPDOWN", "host": "sw1", "intf": "Gi1/0/7", "flaps": 7},
        {"ts": 20, "type": "LINK_UPDOWN", "host": "sw1", "intf": "Gi1/0/8", "flaps": 2},
    ] + [
        {
            "ts": 30 + i,
            "type": "BGP_ADJCHANGE",
            "host": f"r{i + 2}",
            "peer": "10.9.9.9",
            "state": "Idle",
        }
        for i in range(3)
    ]
    return "\n".join(run(events))


if __name__ == "__main__":
    print(main())
