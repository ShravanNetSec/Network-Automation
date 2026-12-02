"""Real NetBox via pynetbox, flattened to the shape the sync engine expects."""

from __future__ import annotations

from typing import Any

import pynetbox
from netauto_common.labguard import assert_lab_target
from netauto_common.retry import TransientError, retry

from .backend import Record


def flatten_record(rec: Any) -> Record:
    """Flatten one top-level record. Only its *fields* are flattened: the record itself
    also has id/url/display and must not collapse into its own ID."""
    return {k: flatten(v) for k, v in dict(rec).items()}


def flatten(value: Any) -> Any:
    """Normalise a field value: nested objects become IDs, choices become values."""
    if isinstance(value, dict):
        if "value" in value and "label" in value:  # choice field
            return value["value"]
        if "id" in value and ("url" in value or "display" in value):  # nested object
            return value["id"]
        return {k: flatten(v) for k, v in value.items()}
    if isinstance(value, list):
        return [flatten(v) for v in value]
    return value


class PynetboxBackend:
    def __init__(self, url: str, token: str, verify_tls: bool | str = True) -> None:
        assert_lab_target(url)
        self.api = pynetbox.api(url, token=token)
        self.api.http_session.verify = verify_tls

    def _ep(self, endpoint: str) -> Any:
        app, name = endpoint.split(".")
        return getattr(getattr(self.api, app), name)

    @retry(attempts=4, retry_on=(TransientError,))
    def _call(self, fn: Any, *args: Any) -> Any:
        try:
            return fn(*args)
        except pynetbox.RequestError as exc:
            status = getattr(getattr(exc, "req", None), "status_code", 0)
            if status in (429, 502, 503, 504):
                raise TransientError(str(exc)) from exc
            raise

    def status(self) -> dict[str, Any]:
        result: dict[str, Any] = self._call(self.api.status)
        return result

    def list(self, endpoint: str) -> list[Record]:
        records = self._call(lambda: list(self._ep(endpoint).all()))
        return [flatten_record(r) for r in records]

    def create(self, endpoint: str, data: Record) -> Record:
        rec = self._call(self._ep(endpoint).create, data)
        return flatten_record(rec)

    def update(self, endpoint: str, rid: int, data: Record) -> Record:
        self._call(self._ep(endpoint).update, [{"id": rid, **data}])
        rec = self._call(self._ep(endpoint).get, rid)
        return flatten_record(rec)

    def delete(self, endpoint: str, rid: int) -> None:
        self._call(self._ep(endpoint).delete, [rid])
