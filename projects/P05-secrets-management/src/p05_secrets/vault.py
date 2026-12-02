"""HashiCorp Vault (KV v2) as a secret provider.

``get_secret("PANOS_API_KEY")`` stays the only call your automation makes. Whether the
value comes from an env var, a file, the OS keyring or Vault is configuration:

    from netauto_common.secrets import DEFAULT_PROVIDERS, get_secret
    vault = VaultProvider(HvacKV2.from_env(), load_secret_map("data/secret-map.yml"))
    key = get_secret("PANOS_API_KEY", providers=[*DEFAULT_PROVIDERS[:2], vault])

Auth: ``VAULT_TOKEN`` (short-lived, e.g. from a CI OIDC exchange) or AppRole
(``VAULT_ROLE_ID`` + ``VAULT_SECRET_ID``). The latter is the usual machine identity.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import yaml
from netauto_common.labguard import assert_lab_target


class KV2(Protocol):
    def read(self, path: str, version: int | None = None) -> tuple[dict[str, Any], int]: ...
    def write(self, path: str, data: dict[str, Any]) -> int: ...


@dataclass(frozen=True)
class SecretRef:
    path: str
    field: str


def load_secret_map(path: str | Path) -> dict[str, SecretRef]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return {name: SecretRef(**ref) for name, ref in raw.items()}


class HvacKV2:
    """KV v2 through hvac. Every read returns (data, version) so callers can roll back."""

    def __init__(self, client: Any, mount: str = "secret") -> None:
        self.client = client
        self.mount = mount

    @classmethod
    def from_env(cls, mount: str = "secret") -> HvacKV2:
        import hvac

        url = os.environ.get("VAULT_ADDR", "http://127.0.0.1:8200")
        assert_lab_target(url)
        client = hvac.Client(url=url, verify=os.environ.get("VAULT_CACERT", True))
        if os.environ.get("VAULT_TOKEN"):
            client.token = os.environ["VAULT_TOKEN"]
        elif os.environ.get("VAULT_ROLE_ID") and os.environ.get("VAULT_SECRET_ID"):
            client.auth.approle.login(
                role_id=os.environ["VAULT_ROLE_ID"], secret_id=os.environ["VAULT_SECRET_ID"]
            )
        else:
            raise PermissionError("set VAULT_TOKEN, or VAULT_ROLE_ID + VAULT_SECRET_ID")
        if not client.is_authenticated():
            raise PermissionError("Vault authentication failed")
        return cls(client, mount)

    def read(self, path: str, version: int | None = None) -> tuple[dict[str, Any], int]:
        resp = self.client.secrets.kv.v2.read_secret_version(
            path=path, version=version, mount_point=self.mount, raise_on_deleted_version=True
        )
        return dict(resp["data"]["data"]), int(resp["data"]["metadata"]["version"])

    def write(self, path: str, data: dict[str, Any]) -> int:
        resp = self.client.secrets.kv.v2.create_or_update_secret(
            path=path, secret=data, mount_point=self.mount
        )
        return int(resp["data"]["version"])


class MemoryKV2:
    """KV v2 semantics in memory (versions start at 1, every write adds a version)."""

    def __init__(self, seed: dict[str, dict[str, Any]] | None = None) -> None:
        self.versions: dict[str, list[dict[str, Any]]] = {}
        for path, data in (seed or {}).items():
            self.write(path, data)

    def read(self, path: str, version: int | None = None) -> tuple[dict[str, Any], int]:
        hist = self.versions.get(path)
        if not hist:
            raise KeyError(path)
        v = version or len(hist)
        return dict(hist[v - 1]), v

    def write(self, path: str, data: dict[str, Any]) -> int:
        self.versions.setdefault(path, []).append(dict(data))
        return len(self.versions[path])


class VaultProvider:
    """A ``get_secret`` provider: ``provider(name) -> value | None`` (None = not mapped)."""

    def __init__(self, kv: KV2, secret_map: dict[str, SecretRef]) -> None:
        self.kv = kv
        self.map = secret_map

    def __call__(self, name: str) -> str | None:
        ref = self.map.get(name)
        if ref is None:
            return None
        try:
            data, _ = self.kv.read(ref.path)
        except KeyError:
            return None
        value = data.get(ref.field)
        return str(value) if value is not None else None
