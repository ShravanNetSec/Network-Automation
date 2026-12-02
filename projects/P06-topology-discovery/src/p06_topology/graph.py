"""Neighbour list → de-duplicated, validated topology.

* Interface names are normalised (``Gi1/0/1`` == ``GigabitEthernet1/0/1``, ``Eth1`` ==
  ``Ethernet1``)
  so the two ends of a link match.
* Every physical link is reported by both ends. Seen from both sides → **confirmed**;
  from one side only → **one-sided** (LLDP off on the other end, or the far end isn't in scope).
* If A says "B:Eth2" but B says "A:Gi3 ↔ B:Eth5", that's a **mismatch**: cabling or a
  config problem worth a ticket.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .neighbors import Neighbor

# Every pattern ends in (?=\d): regex alternation takes the FIRST alternative that matches,
# so without it "gi" would match inside "GigabitEthernet1/0/1" and produce garbage.
ABBREV = [
    (r"^(?:gi|gige|gigabitethernet)(?=\d)", "GigabitEthernet"),
    (r"^(?:te|tengig|tengige|tengigabitethernet)(?=\d)", "TenGigabitEthernet"),
    (r"^(?:twe|twentyfivegige)(?=\d)", "TwentyFiveGigE"),
    (r"^(?:fo|fortygige|fortygigabitethernet)(?=\d)", "FortyGigabitEthernet"),
    (r"^(?:hu|hundredgige)(?=\d)", "HundredGigE"),
    (r"^(?:fa|fastethernet)(?=\d)", "FastEthernet"),
    (r"^(?:et|eth|ethernet)(?=\d)", "Ethernet"),
    (r"^(?:po|port-channel)(?=\d)", "Port-channel"),
    (r"^(?:ma|mgmt|management)(?=\d)", "Management"),
]


def norm_intf(name: str) -> str:
    n = name.strip().replace(" ", "")
    for pattern, full in ABBREV:
        m = re.match(pattern, n, re.IGNORECASE)
        if m:
            return full + n[m.end() :]
    return n


@dataclass(frozen=True)
class Link:
    a: str
    a_intf: str
    b: str
    b_intf: str
    status: str = "confirmed"  # confirmed | one-sided

    def key(self) -> tuple[tuple[str, str], tuple[str, str]]:
        ends = sorted([(self.a, self.a_intf), (self.b, self.b_intf)])
        return ends[0], ends[1]


@dataclass
class Topology:
    nodes: set[str] = field(default_factory=set)
    links: list[Link] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    unknown: list[Neighbor] = field(default_factory=list)  # neighbours not in the inventory


def build(neighbors: list[Neighbor], known: set[str]) -> Topology:
    topo = Topology(nodes=set(known))
    seen: dict[tuple[tuple[str, str], tuple[str, str]], set[str]] = {}
    by_local_intf: dict[tuple[str, str], Neighbor] = {}
    for n in neighbors:
        li, ri = norm_intf(n.local_intf), norm_intf(n.remote_intf)
        if n.remote_device == n.local_device:
            # a device hearing itself: a cable looped between two of its own ports, or a
            # hairpin/reflecting segment (Docker bridges do this). Report it; never draw it.
            topo.issues.append(
                f"SELF-NEIGHBOUR {n.local_device}:{li} hears {n.remote_device}:{ri} "
                "(loop, or a reflecting segment)"
            )
            continue
        by_local_intf.setdefault((n.local_device, li), n)
        if n.remote_device not in known:
            topo.unknown.append(n)
            topo.nodes.add(n.remote_device)
        key = Link(n.local_device, li, n.remote_device, ri).key()
        seen.setdefault(key, set()).add(n.local_device)

    for (end1, end2), reporters in sorted(seen.items()):
        both_in_scope = end1[0] in known and end2[0] in known
        status = "confirmed" if len(reporters) == 2 else "one-sided"
        topo.links.append(Link(end1[0], end1[1], end2[0], end2[1], status))
        if status == "one-sided" and both_in_scope:
            far = end2 if end1[0] in reporters else end1
            near = end1 if far is end2 else end2
            back = by_local_intf.get(far)
            if back is not None:
                topo.issues.append(
                    f"MISMATCH {near[0]}:{near[1]} sees {far[0]}:{far[1]}, but {far[0]}:{far[1]} "
                    f"sees {back.remote_device}:{norm_intf(back.remote_intf)}"
                )
            else:
                topo.issues.append(
                    f"ONE-SIDED {near[0]}:{near[1]} -> {far[0]}:{far[1]} "
                    f"({far[0]} doesn't report it: LLDP disabled on that port?)"
                )
    for n in topo.unknown:
        topo.issues.append(
            f"UNKNOWN neighbour {n.remote_device} ({n.remote_mgmt_ip or 'no mgmt ip'}) "
            f"on {n.local_device}:{norm_intf(n.local_intf)}: not in the inventory"
        )
    return topo


@dataclass(frozen=True)
class LinkDiff:
    missing: list[str]  # intended but not discovered
    unexpected: list[str]  # discovered (confirmed) but not intended


def diff_expected(topo: Topology, expected: list[tuple[str, str, str, str]]) -> LinkDiff:
    """Compare with intended links [(a, a_intf, b, b_intf)] (e.g. from NetBox cables or YAML)."""
    want = {Link(a, norm_intf(ai), b, norm_intf(bi)).key() for a, ai, b, bi in expected}
    have = {lk.key() for lk in topo.links if lk.status == "confirmed"}

    def fmt(k: tuple[tuple[str, str], tuple[str, str]]) -> str:
        return f"{k[0][0]}:{k[0][1]} <-> {k[1][0]}:{k[1][1]}"

    return LinkDiff(sorted(fmt(k) for k in want - have), sorted(fmt(k) for k in have - want))
