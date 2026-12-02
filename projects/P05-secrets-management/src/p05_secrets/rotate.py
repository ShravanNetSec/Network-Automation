"""Rotate a PAN-OS API key safely, with Vault as both the store and the rollback.

    precheck : Vault readable, the current key works against the firewall
    plan     : "rotate api_key at <path> (version N -> N+1)"
    backup   : the current secret version number
    apply    : keygen with the service account's credentials → write a new KV version
    postcheck: the key now in Vault works against the firewall
    rollback : re-write version N as N+2 (KV v2 never loses history)

What this does NOT do: revoke the old key. PAN-OS keys stay valid until they expire
(set an API key lifetime) or all keys are expired by an admin. Rotation + lifetime together
bound the exposure window. See README section 14.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import httpx
from defusedxml.ElementTree import fromstring
from netauto_common.inventory import Device
from netauto_common.labguard import assert_lab_target
from netauto_common.safety import CheckResult, Plan

from .vault import KV2

ClientFactory = Callable[[str], httpx.Client]


def _base(device: Device) -> str:
    scheme = device.data.get("scheme", "https")
    port = f":{device.port}" if device.port else ""
    return f"{scheme}://{device.host}{port}"


class PanosKeyRotation:
    def __init__(
        self,
        device: Device,
        kv: KV2,
        path: str,
        client_factory: ClientFactory | None = None,
        verify: bool | str = True,
    ) -> None:
        assert_lab_target(device.host)
        self.name = device.name
        self.device = device
        self.kv = kv
        self.path = path
        self.client_factory = client_factory or (
            lambda base: httpx.Client(base_url=base, verify=verify, timeout=30)
        )
        self._version: int | None = None

    # -- helpers
    def _key_works(self, key: str) -> bool:
        with self.client_factory(_base(self.device)) as c:
            r = c.post(
                "/api/",
                data={"type": "op", "cmd": "<show><system><info/></system></show>"},
                headers={"X-PAN-KEY": key},
            )
        try:
            return bool(fromstring(r.text).get("status") == "success")
        except Exception:
            return False

    def _keygen(self, user: str, password: str) -> str:
        with self.client_factory(_base(self.device)) as c:
            r = c.post("/api/", data={"type": "keygen", "user": user, "password": password})
        m = re.search(r"<key>([^<]+)</key>", r.text)
        if r.status_code != 200 or not m:
            raise RuntimeError(f"keygen failed: HTTP {r.status_code}")
        return m.group(1)

    # -- ChangeTarget
    def precheck(self) -> CheckResult:
        try:
            data, version = self.kv.read(self.path)
        except Exception as exc:
            return CheckResult(False, message=f"vault read failed: {type(exc).__name__}: {exc}")
        missing = {"username", "password", "api_key"} - set(data)
        if missing:
            return CheckResult(False, message=f"secret at {self.path} lacks {sorted(missing)}")
        if not self._key_works(str(data["api_key"])):
            return CheckResult(
                False, message="current API key is already invalid: investigate before rotating"
            )
        self._version = version
        return CheckResult(True, {"version": version})

    def plan(self) -> Plan:
        v = self._version or 0
        return Plan(
            diff=f"~ vault {self.path} api_key: v{v} -> v{v + 1} (new PAN-OS key for {self.name})",
            summary=f"rotate API key for {self.name}",
        )

    def backup(self) -> str:
        return str(self._version or 0)

    def apply(self, plan: Plan) -> None:
        data, _ = self.kv.read(self.path)
        new_key = self._keygen(str(data["username"]), str(data["password"]))
        self.kv.write(self.path, {**data, "api_key": new_key})

    def postcheck(self) -> CheckResult:
        data, version = self.kv.read(self.path)
        ok = self._key_works(str(data["api_key"]))
        return CheckResult(
            ok, {"version": version}, "" if ok else "new key rejected by the firewall"
        )

    def rollback(self, backup: str) -> None:
        previous = int(backup)
        if previous < 1:
            return
        data, _ = self.kv.read(self.path, version=previous)
        self.kv.write(self.path, data)  # restore as a NEW version: history is never rewritten
