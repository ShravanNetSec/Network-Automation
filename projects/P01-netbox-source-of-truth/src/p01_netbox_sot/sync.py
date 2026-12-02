"""Seed → NetBox reconciliation: plan, apply, verify, roll back.

How it works
------------
1. Build the **desired** state from the seed as *logical* records, where references
   are ``Ref(endpoint, key)`` objects, never database IDs.
2. Read the **current** state from NetBox and convert it to the same logical form,
   using id→key maps built in dependency order.
3. **Plan** = per object, a ``create`` or the field-level differences for an ``update``.
   No deletes, ever: objects that carry the managed tag but aren't in the seed are
   reported as **orphans** for a human to review.
4. **Apply** in dependency order, resolving refs to IDs as parents get created.
   Every write is journalled so :meth:`rollback` can undo it.

:class:`NetBoxSyncTarget` wraps this as a ``ChangeTarget`` for the shared ChangeRunner,
so dry-run, approval, backup, post-check and rollback behave exactly as in every other project.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

from netauto_common.safety import CheckResult, Plan

from .backend import ENDPOINTS, Backend, Record
from .model import Seed


@dataclass(frozen=True)
class Ref:
    endpoint: str
    key: str

    def __repr__(self) -> str:
        return f"<{self.key}>"


Logical = dict[str, Any]

# Fields whose values are references to other endpoints.
REFS: dict[str, dict[str, str]] = {
    "dcim.platforms": {"manufacturer": "dcim.manufacturers"},
    "dcim.device_types": {"manufacturer": "dcim.manufacturers"},
    "ipam.vlans": {"site": "dcim.sites"},
    "ipam.prefixes": {"site": "dcim.sites"},
    "dcim.devices": {
        "role": "dcim.device_roles",
        "device_type": "dcim.device_types",
        "platform": "dcim.platforms",
        "site": "dcim.sites",
        "primary_ip4": "ipam.ip_addresses",
    },
    "dcim.interfaces": {"device": "dcim.devices"},
    "ipam.ip_addresses": {"assigned_object_id": "dcim.interfaces"},
}
TAGGED = {"dcim.sites", "ipam.vlans", "ipam.prefixes", "dcim.devices", "ipam.ip_addresses"}
# Fields applied in a second pass, after the objects they point at exist.
DEFERRED: dict[str, set[str]] = {"dcim.devices": {"primary_ip4"}}


# --------------------------------------------------------------------- desired state
def desired_state(seed: Seed) -> dict[str, dict[str, Logical]]:
    managed = Ref("extras.tags", seed.managed_tag)
    d: dict[str, dict[str, Logical]] = {e: {} for e in ENDPOINTS}

    def tags(*extra: str) -> list[Ref]:
        return sorted({managed, *(Ref("extras.tags", t) for t in extra)}, key=lambda r: r.key)

    for t in seed.tags:
        d["extras.tags"][t.slug] = {"name": t.name, "slug": t.slug, "color": t.color}
    for s in seed.sites:
        d["dcim.sites"][s.slug] = {
            "name": s.name,
            "slug": s.slug,
            "status": s.status,
            "description": s.description,
            "tags": tags(),
        }
    for m in seed.manufacturers:
        d["dcim.manufacturers"][m.slug] = {"name": m.name, "slug": m.slug}
    for r in seed.device_roles:
        d["dcim.device_roles"][r.slug] = {"name": r.name, "slug": r.slug, "color": r.color}
    for p in seed.platforms:
        d["dcim.platforms"][p.slug] = {
            "name": p.name,
            "slug": p.slug,
            "manufacturer": Ref("dcim.manufacturers", p.manufacturer),
        }
    for dt in seed.device_types:
        d["dcim.device_types"][dt.slug] = {
            "model": dt.model,
            "slug": dt.slug,
            "manufacturer": Ref("dcim.manufacturers", dt.manufacturer),
        }
    for v in seed.vlans:
        d["ipam.vlans"][f"{v.site}/{v.vid}"] = {
            "vid": v.vid,
            "name": v.name,
            "site": Ref("dcim.sites", v.site),
            "status": v.status,
            "tags": tags(),
        }
    for pf in seed.prefixes:
        d["ipam.prefixes"][pf.prefix] = {
            "prefix": pf.prefix,
            "site": Ref("dcim.sites", pf.site),
            "status": pf.status,
            "description": pf.description,
            "tags": tags(),
        }
    for dev in seed.devices:
        primary = dev.primary_ip
        d["dcim.devices"][dev.name] = {
            "name": dev.name,
            "role": Ref("dcim.device_roles", dev.role),
            "device_type": Ref("dcim.device_types", dev.device_type),
            "platform": Ref("dcim.platforms", dev.platform),
            "site": Ref("dcim.sites", dev.site),
            "status": dev.status,
            "tags": tags(*dev.tags),
            "primary_ip4": Ref("ipam.ip_addresses", primary) if primary else None,
        }
        for i in dev.interfaces:
            ikey = f"{dev.name}/{i.name}"
            d["dcim.interfaces"][ikey] = {
                "device": Ref("dcim.devices", dev.name),
                "name": i.name,
                "type": i.type,
                "mgmt_only": i.mgmt_only,
                "description": i.description,
                "enabled": i.enabled,
            }
            if i.ip:
                d["ipam.ip_addresses"][i.ip] = {
                    "address": i.ip,
                    "status": "active",
                    "assigned_object_type": "dcim.interface",
                    "assigned_object_id": Ref("dcim.interfaces", ikey),
                    "tags": tags(),
                }
    return d


# --------------------------------------------------------------------- current state
@dataclass
class Current:
    flat: dict[str, dict[int, Record]]
    id_to_key: dict[str, dict[int, str]]

    def key_to_id(self) -> dict[str, dict[str, int]]:
        return {ep: {k: i for i, k in m.items()} for ep, m in self.id_to_key.items()}


def _key_of(ep: str, r: Record, idk: dict[str, dict[int, str]]) -> str:
    if ep in {
        "extras.tags",
        "dcim.sites",
        "dcim.manufacturers",
        "dcim.device_roles",
        "dcim.platforms",
        "dcim.device_types",
    }:
        return str(r["slug"])
    if ep == "ipam.vlans":
        return f"{idk['dcim.sites'].get(r.get('site') or -1, '-')}/{r['vid']}"
    if ep == "ipam.prefixes":
        return str(r["prefix"])
    if ep == "dcim.devices":
        return str(r["name"])
    if ep == "dcim.interfaces":
        return f"{idk['dcim.devices'].get(r['device'], '?')}/{r['name']}"
    if ep == "ipam.ip_addresses":
        return str(r["address"])
    raise KeyError(ep)  # pragma: no cover


def read_current(backend: Backend) -> Current:
    flat: dict[str, dict[int, Record]] = {}
    idk: dict[str, dict[int, str]] = {}
    for ep in ENDPOINTS:
        records = backend.list(ep)
        flat[ep] = {int(r["id"]): r for r in records}
        idk[ep] = {int(r["id"]): _key_of(ep, r, idk) for r in records}
    return Current(flat, idk)


def to_logical(ep: str, r: Record, fields: list[str], idk: dict[str, dict[int, str]]) -> Logical:
    out: Logical = {}
    refs = REFS.get(ep, {})
    for f in fields:
        v = r.get(f)
        if f == "tags":
            out[f] = sorted(
                (Ref("extras.tags", idk["extras.tags"].get(t, f"#{t}")) for t in v or []),
                key=lambda x: x.key,
            )
        elif f in refs:
            out[f] = Ref(refs[f], idk[refs[f]].get(v, f"#{v}")) if v is not None else None
        else:
            out[f] = "" if v is None and f == "description" else v
    return out


# --------------------------------------------------------------------- plan
@dataclass
class Change:
    endpoint: str
    key: str
    op: Literal["create", "update"]
    desired: Logical
    diff: dict[str, tuple[Any, Any]] = field(default_factory=dict)
    rid: int | None = None

    def line(self) -> str:
        if self.op == "create":
            return f"+ {self.endpoint} {self.key}"
        parts = ", ".join(f"{k}: {old!r} -> {new!r}" for k, (old, new) in self.diff.items())
        return f"~ {self.endpoint} {self.key}: {parts}"


@dataclass
class SyncPlan:
    changes: list[Change]
    orphans: list[str]

    @property
    def empty(self) -> bool:
        return not self.changes

    def text(self) -> str:
        return "\n".join(c.line() for c in self.changes)

    def summary(self) -> str:
        creates = sum(c.op == "create" for c in self.changes)
        return (
            f"{creates} create, {len(self.changes) - creates} update, {len(self.orphans)} orphan(s)"
        )


def build_plan(seed: Seed, current: Current) -> SyncPlan:
    desired = desired_state(seed)
    k2i = current.key_to_id()
    changes: list[Change] = []
    for ep in ENDPOINTS:
        for key, want in desired[ep].items():
            rid = k2i[ep].get(key)
            if rid is None:
                changes.append(Change(ep, key, "create", want))
                continue
            have = to_logical(ep, current.flat[ep][rid], list(want), current.id_to_key)
            diff = {f: (have[f], want[f]) for f in want if have[f] != want[f]}
            if diff:
                changes.append(Change(ep, key, "update", want, diff, rid))
    managed_id = k2i["extras.tags"].get(seed.managed_tag)
    orphans = [
        f"{ep} {current.id_to_key[ep][rid]}"
        for ep in sorted(TAGGED)
        for rid, rec in current.flat[ep].items()
        if managed_id in (rec.get("tags") or []) and current.id_to_key[ep][rid] not in desired[ep]
    ]
    return SyncPlan(changes, orphans)


# --------------------------------------------------------------------- apply / rollback
class Applier:
    def __init__(self, backend: Backend, current: Current) -> None:
        self.backend = backend
        self.k2i = current.key_to_id()
        self.flat = current.flat
        self.created: list[tuple[str, int]] = []
        self.updated: list[tuple[str, int, Record]] = []
        # creates we *attempted*: if the API succeeded but the client then failed
        # (timeout, parse error), the object exists but was never journalled
        self.attempted: list[tuple[str, str]] = []
        self.preexisting = {ep: set(m) for ep, m in self.k2i.items()}

    def _resolve(self, ep: str, logical: Logical) -> Record:
        out: Record = {}
        for f, v in logical.items():
            if isinstance(v, Ref):
                out[f] = self.k2i[v.endpoint][v.key]
            elif isinstance(v, list):
                out[f] = [self.k2i[x.endpoint][x.key] if isinstance(x, Ref) else x for x in v]
            else:
                out[f] = v
        return out

    def _write(self, c: Change, fields: Logical) -> None:
        if not fields:
            return
        data = self._resolve(c.endpoint, fields)
        rid = c.rid if c.rid is not None else self.k2i[c.endpoint].get(c.key)
        if rid is None:
            self.attempted.append((c.endpoint, c.key))
            rec = self.backend.create(c.endpoint, data)
            self.k2i[c.endpoint][c.key] = int(rec["id"])
            self.created.append((c.endpoint, int(rec["id"])))
        else:
            before = self.flat.get(c.endpoint, {}).get(rid, {})
            self.updated.append((c.endpoint, rid, {f: before.get(f) for f in data}))
            self.backend.update(c.endpoint, rid, data)

    def apply(self, plan: SyncPlan) -> None:
        deferred: list[tuple[Change, Logical]] = []
        for c in plan.changes:  # already in dependency order
            later = DEFERRED.get(c.endpoint, set())
            now = {f: v for f, v in c.desired.items() if f not in later}
            if c.op == "update":
                now = {f: v for f, v in now.items() if f in c.diff}
            self._write(c, now)
            rest = {f: v for f, v in c.desired.items() if f in later and v is not None}
            if c.op == "update":
                rest = {f: v for f, v in rest.items() if f in c.diff}
            if rest:
                deferred.append((c, rest))
        for c, fields in deferred:
            c.rid = self.k2i[c.endpoint][c.key]
            self._write(c, fields)

    def rollback(self) -> None:
        for ep, rid, old in reversed(self.updated):
            self.backend.update(ep, rid, old)
        journalled = set(self.created)
        for ep, rid in reversed(self.created):
            self.backend.delete(ep, rid)
        # sweep: anything we tried to create that now exists, was not there before,
        # and was not journalled (the server succeeded, the client did not see it)
        if self.attempted:
            now = read_current(self.backend).key_to_id()
            for ep, key in reversed(self.attempted):
                found = now[ep].get(key)
                if (
                    found is not None
                    and key not in self.preexisting[ep]
                    and (ep, found) not in journalled
                ):
                    self.backend.delete(ep, found)
        self.created.clear()
        self.updated.clear()
        self.attempted.clear()


# --------------------------------------------------------------------- ChangeTarget
class NetBoxSyncTarget:
    """NetBox treated as one ChangeRunner target."""

    min_major = 4

    def __init__(self, backend: Backend, seed: Seed, name: str = "netbox") -> None:
        self.name = name
        self.backend = backend
        self.seed = seed
        self._current: Current | None = None
        self._plan: SyncPlan | None = None
        self._applier: Applier | None = None

    def precheck(self) -> CheckResult:
        try:
            version = str(self.backend.status().get("netbox-version", "0"))
        except Exception as exc:
            return CheckResult(False, message=f"NetBox unreachable: {exc}")
        major = int(version.split(".")[0] or 0)
        if major < self.min_major:
            return CheckResult(
                False, {"version": version}, f"NetBox {version} < {self.min_major}.x"
            )
        return CheckResult(True, {"version": version})

    def plan(self) -> Plan:
        self._current = read_current(self.backend)
        self._plan = build_plan(self.seed, self._current)
        return Plan(diff=self._plan.text(), destructive=False, summary=self._plan.summary())

    @property
    def sync_plan(self) -> SyncPlan:
        if self._plan is None:
            self.plan()
        assert self._plan is not None
        return self._plan

    def backup(self) -> str:
        assert self._current is not None
        return json.dumps(
            {ep: list(recs.values()) for ep, recs in self._current.flat.items()},
            indent=1,
            sort_keys=True,
            default=str,
        )

    def apply(self, plan: Plan) -> None:
        assert self._current is not None and self._plan is not None
        self._applier = Applier(self.backend, self._current)
        self._applier.apply(self._plan)

    def postcheck(self) -> CheckResult:
        again = build_plan(self.seed, read_current(self.backend))
        if again.empty:
            return CheckResult(True)
        return CheckResult(
            False, {"remaining": again.text()}, f"{len(again.changes)} change(s) still pending"
        )

    def rollback(self, backup: str) -> None:
        if self._applier is not None:
            self._applier.rollback()
