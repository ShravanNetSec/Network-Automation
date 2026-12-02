"""Mock VMware NSX Policy API (subset used for DFW micro-segmentation).

Paths (``/policy/api/v1`` prefix):

* ``/infra/domains/{domain}/groups[/{id}]``
* ``/infra/domains/{domain}/security-policies[/{id}]``
* ``/infra/domains/{domain}/security-policies/{policy}/rules[/{id}]``
* ``/infra/services[/{id}]``
* ``/infra/realized-state/status?intent_path=...``

The semantics match the real Policy API:

* ``PATCH`` creates or merges and returns 200 with an empty body.
* ``PUT`` is a full replace. When the object already exists, the body has to carry the
  current ``_revision``, otherwise the mock returns **412** (optimistic locking).
* ``DELETE`` of a group that a rule still references returns **400**, error code
  500030. That check is a safety net that cleanup code has to handle.
* Objects carry ``id``, ``path``, ``parent_path``, ``resource_type``, ``_revision``.
"""

from __future__ import annotations

import copy
import time
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from .common import Faults, check_basic_auth, install_mock_controls, load_json

PREFIX = "/policy/api/v1"
TYPES = {
    "groups": "Group",
    "security-policies": "SecurityPolicy",
    "rules": "Rule",
    "services": "Service",
}


def _err(http: int, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        {
            "httpStatus": {400: "BAD_REQUEST", 404: "NOT_FOUND", 412: "PRECONDITION_FAILED"}.get(
                http, "ERROR"
            ),
            "error_code": code,
            "module_name": "Policy",
            "error_message": message,
        },
        status_code=http,
    )


class NsxState:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        # path -> object, e.g. "/infra/domains/default/groups/web"
        self.objects: dict[str, dict[str, Any]] = {}
        for obj in load_json("nsx", "seed.json"):
            self.objects[obj["path"]] = obj

    def children(self, parent: str, kind: str) -> list[dict[str, Any]]:
        prefix = f"{parent}/{kind}/"
        return [
            o
            for p, o in self.objects.items()
            if p.startswith(prefix) and "/" not in p[len(prefix) :]
        ]

    def references(self, path: str) -> list[str]:
        refs = []
        for p, o in self.objects.items():
            if o.get("resource_type") != "Rule":
                continue
            if path in (
                o.get("source_groups", []) + o.get("destination_groups", []) + o.get("scope", [])
            ):
                refs.append(p)
        return refs


def create_app() -> FastAPI:
    state = NsxState()
    faults = Faults()
    app = FastAPI(title="mock-nsx-policy", version="4.2-mock")
    app.state.nsx = state
    install_mock_controls(app, faults, state.reset)

    @app.middleware("http")
    async def _auth(request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path.startswith(PREFIX) and not check_basic_auth(request):
            return _err(
                403, 403, "The credentials were incorrect or the account specified has been locked."
            )
        return await call_next(request)

    @app.get(PREFIX + "/infra/realized-state/status")
    def realized(intent_path: str) -> Response:
        if intent_path not in state.objects:
            return _err(404, 500012, f"{intent_path} not found")
        return JSONResponse(
            {
                "consolidated_status": {"consolidated_status": "SUCCESS"},
                "publish_status": "REALIZED",
                "intent_path": intent_path,
            }
        )

    def split(path: str) -> tuple[str, str, str | None]:
        """'/infra/domains/default/groups/web' -> (parent, kind, id)."""
        parts = path.strip("/").split("/")
        if parts[-1] in TYPES:
            return "/" + "/".join(parts[:-1]), parts[-1], None
        if len(parts) >= 2 and parts[-2] in TYPES:
            return "/" + "/".join(parts[:-2]), parts[-2], parts[-1]
        raise KeyError(path)

    @app.api_route(PREFIX + "/{path:path}", methods=["GET", "PATCH", "PUT", "DELETE"])
    async def policy(path: str, request: Request) -> Response:
        try:
            parent, kind, oid = split("/" + path)
        except KeyError:
            return _err(404, 500012, f"/{path} is not mocked")
        if (
            parent != "/infra"
            and parent not in state.objects
            and not parent.startswith("/infra/domains/")
        ):
            return _err(404, 500012, f"parent {parent} not found")
        full = f"{parent}/{kind}/{oid}" if oid else None

        if request.method == "GET":
            if full is None:
                items = sorted(
                    state.children(parent, kind), key=lambda o: o.get("display_name", o["id"])
                )
                return JSONResponse(
                    {
                        "results": items,
                        "result_count": len(items),
                        "sort_by": "display_name",
                        "sort_ascending": True,
                    }
                )
            obj = state.objects.get(full)
            return JSONResponse(obj) if obj else _err(404, 500012, f"{full} not found")

        if full is None:
            return _err(400, 255, "object id required")

        if request.method == "DELETE":
            if full not in state.objects:
                return Response(status_code=200)  # NSX deletes are idempotent
            refs = state.references(full)
            if refs:
                return _err(
                    400, 500030, f"Group {full} is referenced by {refs}; remove references first"
                )
            for p in [p for p in state.objects if p == full or p.startswith(full + "/")]:
                del state.objects[p]
            return Response(status_code=200)

        body: dict[str, Any] = await request.json()
        existing = state.objects.get(full)
        stale = existing is not None and body.get("_revision") != existing["_revision"]
        if request.method == "PUT" and stale:
            return _err(412, 604, "The object was modified by somebody else. Please retry.")
        now = int(time.time() * 1000)
        base = {} if (request.method == "PUT" or existing is None) else copy.deepcopy(existing)
        base.update({k: v for k, v in body.items() if not k.startswith("_")})
        base.update(
            id=oid,
            path=full,
            relative_path=oid,
            parent_path=parent,
            resource_type=TYPES[kind],
            marked_for_delete=False,
            _revision=(existing["_revision"] + 1) if existing else 0,
            _create_time=existing["_create_time"] if existing else now,
            _last_modified_time=now,
        )
        base.setdefault("display_name", oid)
        state.objects[full] = base
        if request.method == "PUT":
            return JSONResponse(base)
        return Response(status_code=200)

    return app
