"""Pieces shared by every mock: lab credentials, fault injection, fixtures."""

from __future__ import annotations

import base64
import binascii
import json
import os
import secrets
from collections.abc import Awaitable, Callable
from importlib import resources
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

FIXTURES = resources.files("netauto_mocks") / "fixtures"

# Lab-only credentials. These are deliberately trivial and documented: the mocks
# never hold real data. Override with MOCK_USER / MOCK_PASSWORD.
DEFAULT_USER = "admin"
DEFAULT_PASSWORD = "admin"  # noqa: S105 - documented lab default for a local mock


def lab_credentials() -> tuple[str, str]:
    return (
        os.environ.get("MOCK_USER", DEFAULT_USER),
        os.environ.get("MOCK_PASSWORD", DEFAULT_PASSWORD),
    )


def check_credentials(user: str | None, password: str | None) -> bool:
    exp_user, exp_pass = lab_credentials()
    return bool(user and password) and (
        secrets.compare_digest(user or "", exp_user)
        and secrets.compare_digest(password or "", exp_pass)
    )


def check_basic_auth(request: Request) -> bool:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("basic "):
        return False
    try:
        user, _, pw = base64.b64decode(header[6:]).decode().partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    return check_credentials(user, pw)


def load_json(*parts: str) -> Any:
    return json.loads(FIXTURES.joinpath(*parts).read_text(encoding="utf-8"))


def load_text(*parts: str) -> str:
    return FIXTURES.joinpath(*parts).read_text(encoding="utf-8")


# --------------------------------------------------------------------- faults
class Faults:
    """Named, counted fault injections. ``consume('x')`` returns True and
    decrements while the count is positive.

    Generic faults handled by the middleware:
      * ``rate_limit``   -> HTTP 429 with Retry-After: 1
      * ``server_error`` -> HTTP 503
    Mock-specific faults (e.g. ``commit_fail``, ``commit_lock``) are consumed
    by the mock's own handlers.
    """

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}

    def set(self, name: str, count: int) -> None:
        if count <= 0:
            self._counts.pop(name, None)
        else:
            self._counts[name] = count

    def consume(self, name: str) -> bool:
        n = self._counts.get(name, 0)
        if n <= 0:
            return False
        self.set(name, n - 1)
        return True

    def snapshot(self) -> dict[str, int]:
        return dict(self._counts)

    def clear(self) -> None:
        self._counts.clear()


class FaultRequest(BaseModel):
    name: str = Field(min_length=1)
    count: int = Field(default=1, ge=0, le=1000)


def install_mock_controls(app: FastAPI, faults: Faults, reset: Callable[[], None]) -> None:
    """Add /_mock endpoints and the generic fault middleware to *app*."""

    @app.middleware("http")
    async def _fault_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if not request.url.path.startswith("/_mock"):
            if faults.consume("rate_limit"):
                return JSONResponse(
                    {"error": "rate limited (injected fault)"},
                    status_code=429,
                    headers={"Retry-After": "1"},
                )
            if faults.consume("server_error"):
                return JSONResponse({"error": "service unavailable (injected)"}, status_code=503)
        return await call_next(request)

    @app.get("/_mock/health")
    def _health() -> dict[str, Any]:
        return {"status": "ok", "mock": app.title, "faults": faults.snapshot()}

    @app.post("/_mock/reset")
    def _reset() -> dict[str, str]:
        faults.clear()
        reset()
        return {"status": "reset"}

    @app.post("/_mock/faults")
    def _faults(req: FaultRequest) -> dict[str, int]:
        faults.set(req.name, req.count)
        return faults.snapshot()
