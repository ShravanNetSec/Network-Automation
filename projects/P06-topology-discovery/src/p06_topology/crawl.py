"""Bounded discovery crawl.

Starting from seed devices, collect neighbours, then visit neighbours that are **in the
inventory** (they have credentials and passed the lab guard on load). Neighbours outside
the inventory are recorded as *unknown* but never logged into. Crawling into devices you
don't own or haven't inventoried is how discovery tools cause incidents.

Bounds: ``max_depth`` hops from the seeds, ``max_devices`` logins in total.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field

from netauto_common.inventory import Inventory

from .neighbors import Neighbor, NeighborSource

log = logging.getLogger(__name__)


@dataclass
class CrawlResult:
    neighbors: list[Neighbor] = field(default_factory=list)
    visited: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    stopped_reason: str = ""


def crawl(
    inventory: Inventory,
    sources: dict[str, NeighborSource],
    seeds: list[str],
    max_depth: int = 3,
    max_devices: int = 50,
) -> CrawlResult:
    by_name = {d.name: d for d in inventory}
    by_ip = {d.host: d for d in inventory}
    res = CrawlResult()
    queue = deque((s, 0) for s in seeds if s in by_name)
    queued = {s for s, _ in queue}
    while queue:
        name, depth = queue.popleft()
        if len(res.visited) >= max_devices:
            res.stopped_reason = f"max_devices={max_devices} reached"
            break
        dev = by_name[name]
        src = sources.get(dev.platform)
        if src is None:
            res.failed[name] = f"no neighbour source for {dev.platform!r}"
            continue
        res.visited.append(name)
        try:
            found = src.neighbors(dev)
        except Exception as exc:
            first = next((ln for ln in str(exc).splitlines() if ln.strip()), "")
            res.failed[name] = f"{type(exc).__name__}: {first}"
            log.warning("neighbour collection failed", extra={"device": name, "error": first})
            continue
        res.neighbors += found
        if depth >= max_depth:
            continue
        for n in found:
            nxt = by_name.get(n.remote_device) or by_ip.get(n.remote_mgmt_ip)
            if nxt is not None and nxt.name not in queued:
                queued.add(nxt.name)
                queue.append((nxt.name, depth + 1))
    return res
