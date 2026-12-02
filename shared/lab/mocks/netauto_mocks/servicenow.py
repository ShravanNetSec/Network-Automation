"""Mock ServiceNow Table API (``/api/now/table/<table>``).

* ``GET /api/now/table/change_request?sysparm_query=state=-1^assignment_group=netsec``
  (plus ``sysparm_limit`` / ``sysparm_offset``)
* ``GET/PATCH/PUT /api/now/table/<table>/<sys_id>``
* ``POST /api/now/table/<table>`` -> 201, record with generated ``sys_id`` and ``number``

The responses are wrapped in ``{"result": ...}`` like the real API. The query
syntax supports ``field=value``, ``field!=value``, ``fieldLIKEvalue`` and
``ORDERBY``/``ORDERBYDESC``, joined by ``^``. HTTP Basic auth.
"""

from __future__ import annotations

import copy
import time
import uuid
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from .common import Faults, check_basic_auth, install_mock_controls, load_json

PREFIXES = {"change_request": "CHG", "incident": "INC", "sc_req_item": "RITM"}


def _parse_query(q: str) -> tuple[list[tuple[str, str, str]], list[tuple[str, bool]]]:
    conds: list[tuple[str, str, str]] = []
    order: list[tuple[str, bool]] = []
    for part in filter(None, q.split("^")):
        if part.startswith("ORDERBYDESC"):
            order.append((part[11:], True))
        elif part.startswith("ORDERBY"):
            order.append((part[7:], False))
        elif "!=" in part:
            f, v = part.split("!=", 1)
            conds.append((f, "!=", v))
        elif "LIKE" in part:
            f, v = part.split("LIKE", 1)
            conds.append((f, "LIKE", v))
        elif "=" in part:
            f, v = part.split("=", 1)
            conds.append((f, "=", v))
    return conds, order


def _sort_key(field: str) -> Callable[[dict[str, Any]], str]:
    return lambda rec: str(rec.get(field, ""))


def _match(rec: dict[str, Any], conds: list[tuple[str, str, str]]) -> bool:
    for f, op, v in conds:
        actual = str(rec.get(f, ""))
        if (op == "=" and actual != v) or (op == "!=" and actual == v):
            return False
        if op == "LIKE" and v.lower() not in actual.lower():
            return False
    return True


class SnowState:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.tables: dict[str, dict[str, dict[str, Any]]] = {
            t: {r["sys_id"]: r for r in rows}
            for t, rows in load_json("servicenow", "seed.json").items()
        }
        self.counters: dict[str, int] = {t: 1000 + len(r) for t, r in self.tables.items()}


def create_app() -> FastAPI:
    state = SnowState()
    faults = Faults()
    app = FastAPI(title="mock-servicenow", version="xanadu-mock")
    app.state.snow = state
    install_mock_controls(app, faults, state.reset)

    def err(http: int, message: str) -> JSONResponse:
        return JSONResponse(
            {"error": {"message": message, "detail": ""}, "status": "failure"}, http
        )

    @app.middleware("http")
    async def _auth(request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path.startswith("/api/now") and not check_basic_auth(request):
            return err(401, "User Not Authenticated")
        return await call_next(request)

    @app.get("/api/now/table/{table}")
    def list_records(
        table: str, sysparm_query: str = "", sysparm_limit: int = 100, sysparm_offset: int = 0
    ) -> Response:
        rows = list(state.tables.get(table, {}).values())
        conds, order = _parse_query(sysparm_query)
        rows = [r for r in rows if _match(r, conds)]
        for field, desc in reversed(order):
            rows.sort(key=_sort_key(field), reverse=desc)
        total = len(rows)
        rows = rows[sysparm_offset : sysparm_offset + max(1, sysparm_limit)]
        return JSONResponse({"result": rows}, headers={"X-Total-Count": str(total)})

    @app.get("/api/now/table/{table}/{sys_id}")
    def get_record(table: str, sys_id: str) -> Response:
        rec = state.tables.get(table, {}).get(sys_id)
        return JSONResponse({"result": rec}) if rec else err(404, "No Record found")

    @app.post("/api/now/table/{table}")
    async def create_record(table: str, request: Request) -> Response:
        body = await request.json()
        if not isinstance(body, dict):
            return err(400, "Invalid body")
        tbl = state.tables.setdefault(table, {})
        state.counters[table] = state.counters.get(table, 1000) + 1
        sys_id = uuid.uuid4().hex
        now = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
        rec = {
            **copy.deepcopy(body),
            "sys_id": sys_id,
            "number": f"{PREFIXES.get(table, 'REC')}{state.counters[table]:07d}",
            "sys_created_on": now,
            "sys_updated_on": now,
        }
        rec.setdefault("state", "-5" if table == "change_request" else "1")
        tbl[sys_id] = rec
        return JSONResponse({"result": rec}, status_code=201)

    @app.api_route("/api/now/table/{table}/{sys_id}", methods=["PATCH", "PUT"])
    async def update_record(table: str, sys_id: str, request: Request) -> Response:
        rec = state.tables.get(table, {}).get(sys_id)
        if rec is None:
            return err(404, "No Record found")
        body = await request.json()
        rec.update({k: v for k, v in body.items() if k not in {"sys_id", "number"}})
        rec["sys_updated_on"] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
        return JSONResponse({"result": rec})

    return app
