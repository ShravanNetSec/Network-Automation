"""Backend interface: the only place that knows *how* to talk to NetBox.

Records are plain "flat" dicts: foreign keys are integer IDs, choice fields are
their value (``"active"``), and tags are a list of tag IDs. The sync engine only
ever sees that shape, which is why it can be tested against :class:`MemoryBackend`.
"""

from __future__ import annotations

import copy
from typing import Any, Protocol

Record = dict[str, Any]

# Endpoints in dependency order (parents first). Rollback walks this backwards.
ENDPOINTS: tuple[str, ...] = (
    "extras.tags",
    "dcim.sites",
    "dcim.manufacturers",
    "dcim.device_roles",
    "dcim.platforms",
    "dcim.device_types",
    "ipam.vlans",
    "ipam.prefixes",
    "dcim.devices",
    "dcim.interfaces",
    "ipam.ip_addresses",
)


class Backend(Protocol):
    def status(self) -> dict[str, Any]: ...
    def list(self, endpoint: str) -> list[Record]: ...
    def create(self, endpoint: str, data: Record) -> Record: ...
    def update(self, endpoint: str, rid: int, data: Record) -> Record: ...
    def delete(self, endpoint: str, rid: int) -> None: ...


class BackendError(RuntimeError):
    pass


class MemoryBackend:
    """An in-memory NetBox for tests and offline dry-runs.

    ``fail_on`` = (endpoint, n) makes the n-th create on that endpoint raise, to
    exercise rollback.
    """

    def __init__(
        self,
        version: str = "4.1.7",
        records: dict[str, list[Record]] | None = None,
        fail_on: tuple[str, int] | None = None,
    ) -> None:
        self.version = version
        self.data: dict[str, dict[int, Record]] = {e: {} for e in ENDPOINTS}
        self._next = 1
        self.fail_on = fail_on
        self._creates: dict[str, int] = {}
        self.calls: list[tuple[str, str]] = []
        for ep, recs in (records or {}).items():
            for r in recs:
                self.data[ep][r["id"]] = copy.deepcopy(r)
                self._next = max(self._next, r["id"] + 1)

    def status(self) -> dict[str, Any]:
        return {"netbox-version": self.version}

    def list(self, endpoint: str) -> list[Record]:
        self.calls.append(("list", endpoint))
        return [copy.deepcopy(r) for r in self.data[endpoint].values()]

    def create(self, endpoint: str, data: Record) -> Record:
        self.calls.append(("create", endpoint))
        n = self._creates[endpoint] = self._creates.get(endpoint, 0) + 1
        if self.fail_on == (endpoint, n):
            raise BackendError(f"injected failure creating {endpoint} #{n}")
        rec = {"id": self._next, **copy.deepcopy(data)}
        self.data[endpoint][self._next] = rec
        self._next += 1
        return copy.deepcopy(rec)

    def update(self, endpoint: str, rid: int, data: Record) -> Record:
        self.calls.append(("update", endpoint))
        if rid not in self.data[endpoint]:
            raise BackendError(f"{endpoint} id {rid} not found")
        self.data[endpoint][rid].update(copy.deepcopy(data))
        return copy.deepcopy(self.data[endpoint][rid])

    def delete(self, endpoint: str, rid: int) -> None:
        self.calls.append(("delete", endpoint))
        self.data[endpoint].pop(rid, None)

    def writes(self) -> int:
        return sum(1 for op, _ in self.calls if op != "list")
