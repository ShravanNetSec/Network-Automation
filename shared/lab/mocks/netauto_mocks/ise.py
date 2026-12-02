"""Mock Cisco ISE External RESTful Services (ERS) API, including ANC.

Base path ``/ers/config/<resource>``, HTTP Basic auth, JSON bodies wrapped
the way ISE wraps them:

* list   -> ``{"SearchResult": {"total": n, "resources": [...], "nextPage": ...}}``
  where each resource is ``{id, name, description, link}``
* get    -> ``{"NetworkDevice": {...}}`` (the wrapper key depends on the resource)
* create -> ``201`` with an empty body and a ``Location`` header
* errors -> ``{"ERSResponse": {"operation": ..., "messages": [{"title","type","code"}]}}``

Filtering (``filter=name.EQ.x``, also ``mac`` and ``CONTAINS``) and paging (``size``
up to 100, ``page``) behave like ISE. ANC supports ``PUT /ers/config/ancendpoint/apply``
and ``/clear`` with an ``OperationAdditionalData`` body.
"""

from __future__ import annotations

import copy
import uuid
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from .common import Faults, check_basic_auth, install_mock_controls, load_json

RESOURCES: dict[str, str] = {
    "networkdevice": "NetworkDevice",
    "networkdevicegroup": "NetworkDeviceGroup",
    "endpointgroup": "EndPointGroup",
    "endpoint": "ERSEndPoint",
    "identitygroup": "IdentityGroup",
    "ancpolicy": "ErsAncPolicy",
    "ancendpoint": "ErsAncEndpoint",
}


def _ers_error(
    op: str, title: str, http: int, code: str = "Application resource validation exception"
) -> JSONResponse:
    return JSONResponse(
        {
            "ERSResponse": {
                "operation": op,
                "messages": [{"title": title, "type": "ERROR", "code": code}],
            }
        },
        status_code=http,
    )


class IseState:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.store: dict[str, dict[str, dict[str, Any]]] = {
            r: {item["id"]: item for item in items}
            for r, items in load_json("ise", "seed.json").items()
        }
        for r in RESOURCES:
            self.store.setdefault(r, {})


def _matches(item: dict[str, Any], flt: str) -> bool:
    try:
        field, op, value = flt.split(".", 2)
    except ValueError:
        return False
    actual = str(item.get(field, ""))
    if op == "EQ":
        return actual.lower() == value.lower()
    if op == "CONTAINS":
        return value.lower() in actual.lower()
    if op == "STARTSW":
        return actual.lower().startswith(value.lower())
    return False


def create_app() -> FastAPI:
    state = IseState()
    faults = Faults()
    app = FastAPI(title="mock-ise-ers", version="3.3-mock")
    app.state.ise = state
    install_mock_controls(app, faults, state.reset)

    def link(request: Request, resource: str, rid: str) -> dict[str, str]:
        base = str(request.base_url).rstrip("/")
        return {
            "rel": "self",
            "href": f"{base}/ers/config/{resource}/{rid}",
            "type": "application/json",
        }

    @app.middleware("http")
    async def _auth(request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path.startswith("/ers") and not check_basic_auth(request):
            return JSONResponse(
                {"error": "Unauthorized"}, 401, headers={"WWW-Authenticate": "Basic"}
            )
        return await call_next(request)

    # -------------------------------------------------------------- ANC actions
    @app.put("/ers/config/ancendpoint/{action}")
    async def anc_action(action: str, request: Request) -> Response:
        if action not in {"apply", "clear"}:
            return await item_put("ancendpoint", action, request)
        body = await request.json()
        data = {
            d["name"]: d["value"]
            for d in body.get("OperationAdditionalData", {}).get("additionalData", [])
        }
        mac = data.get("macAddress", "").upper()
        op = f"PUT-{action}-ancendpoint"
        if not mac:
            return _ers_error(op, "macAddress is required", 400)
        store = state.store["ancendpoint"]
        existing = next((k for k, v in store.items() if v["macAddress"] == mac), None)
        if action == "apply":
            policy = data.get("policyName", "")
            if not any(p["name"] == policy for p in state.store["ancpolicy"].values()):
                return _ers_error(op, f"ANC policy {policy!r} does not exist", 400)
            rid = existing or str(uuid.uuid4())
            store[rid] = {"id": rid, "name": mac, "macAddress": mac, "policyName": policy}
        else:
            if existing is None:
                return _ers_error(op, f"{mac} has no ANC policy applied", 404, "Resource not found")
            del store[existing]
        return Response(status_code=204)

    # -------------------------------------------------------------- generic CRUD
    @app.get("/ers/config/{resource}")
    def list_items(resource: str, request: Request, size: int = 20, page: int = 1) -> Response:
        if resource not in RESOURCES:
            return _ers_error(
                f"GET-list-{resource}", "Resource not supported by mock", 404, "Resource not found"
            )
        size = max(1, min(size, 100))
        page = max(1, page)
        items = list(state.store[resource].values())
        for flt in request.query_params.getlist("filter"):
            items = [i for i in items if _matches(i, flt)]
        total = len(items)
        chunk = items[(page - 1) * size : page * size]
        result: dict[str, Any] = {
            "total": total,
            "resources": [
                {
                    "id": i["id"],
                    "name": i.get("name", ""),
                    "description": i.get("description", ""),
                    "link": link(request, resource, i["id"]),
                }
                for i in chunk
            ],
        }
        if page * size < total:
            base = str(request.base_url).rstrip("/")
            result["nextPage"] = {
                "rel": "next",
                "href": f"{base}/ers/config/{resource}?size={size}&page={page + 1}",
                "type": "application/json",
            }
        return JSONResponse({"SearchResult": result})

    @app.get("/ers/config/{resource}/name/{name}")
    def get_by_name(resource: str, name: str, request: Request) -> Response:
        if resource not in RESOURCES:
            return _ers_error(
                f"GET-getbyname-{resource}", "Resource not supported", 404, "Resource not found"
            )
        item = next((i for i in state.store[resource].values() if i.get("name") == name), None)
        if item is None:
            return _ers_error(
                f"GET-getbyname-{resource}", f"{name} not found", 404, "Resource not found"
            )
        return JSONResponse(
            {RESOURCES[resource]: {**item, "link": link(request, resource, item["id"])}}
        )

    @app.get("/ers/config/{resource}/{rid}")
    def get_item(resource: str, rid: str, request: Request) -> Response:
        item = state.store.get(resource, {}).get(rid)
        if resource not in RESOURCES or item is None:
            return _ers_error(f"GET-get-{resource}", f"{rid} not found", 404, "Resource not found")
        return JSONResponse({RESOURCES[resource]: {**item, "link": link(request, resource, rid)}})

    @app.post("/ers/config/{resource}")
    async def create_item(resource: str, request: Request) -> Response:
        op = f"POST-create-{resource}"
        if resource not in RESOURCES:
            return _ers_error(op, "Resource not supported", 404, "Resource not found")
        body = await request.json()
        data = body.get(RESOURCES[resource])
        if not isinstance(data, dict) or not data.get("name"):
            return _ers_error(op, f"Body must be {{'{RESOURCES[resource]}': {{'name': ...}}}}", 400)
        if any(i.get("name") == data["name"] for i in state.store[resource].values()):
            return _ers_error(
                op,
                f"Resource with name {data['name']} already exists",
                400,
                "CRUD operation exception",
            )
        rid = str(uuid.uuid4())
        state.store[resource][rid] = {**copy.deepcopy(data), "id": rid}
        return Response(status_code=201, headers={"Location": link(request, resource, rid)["href"]})

    @app.put("/ers/config/{resource}/{rid}")
    async def item_put(resource: str, rid: str, request: Request) -> Response:
        op = f"PUT-update-{resource}"
        if resource not in RESOURCES or rid not in state.store.get(resource, {}):
            return _ers_error(op, f"{rid} not found", 404, "Resource not found")
        body = await request.json()
        data = body.get(RESOURCES[resource])
        if not isinstance(data, dict):
            return _ers_error(op, "invalid body", 400)
        before = state.store[resource][rid]
        after = {**before, **copy.deepcopy(data), "id": rid}
        state.store[resource][rid] = after
        changed = [k for k in after if before.get(k) != after.get(k)]
        return JSONResponse(
            {
                "UpdatedFieldsList": {
                    "updatedField": [
                        {"field": k, "oldValue": str(before.get(k, "")), "newValue": str(after[k])}
                        for k in changed
                    ]
                }
            }
        )

    @app.delete("/ers/config/{resource}/{rid}")
    def delete_item(resource: str, rid: str) -> Response:
        if resource not in RESOURCES or state.store.get(resource, {}).pop(rid, None) is None:
            return _ers_error(
                f"DELETE-delete-{resource}", f"{rid} not found", 404, "Resource not found"
            )
        return Response(status_code=204)

    return app
