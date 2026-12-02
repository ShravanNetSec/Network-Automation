"""Credential resolution without ever hardcoding a secret.

Resolution order for :func:`get_secret` ("first hit wins"):

1. Environment variable ``NAME`` (CI, AWX credentials, ``direnv``).
2. Environment variable ``NAME_FILE`` pointing at a file (Docker/K8s secrets,
   or a file decrypted on the fly by ``ansible-vault view``).
3. OS keyring (``keyring`` package, optional), service ``netauto``.

Values come back wrapped in :class:`Secret`, so a stray ``print`` or log line
shows ``Secret('***')`` instead of the password.
HashiCorp Vault is covered in project P05, which plugs in as a fourth provider.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

KEYRING_SERVICE = "netauto"


class SecretNotFoundError(LookupError):
    pass


class Secret:
    """A string you have to unwrap on purpose (``.reveal()``) before you can use it."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret('***')"

    __str__ = __repr__

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Secret) and other._value == self._value

    def __hash__(self) -> int:
        return hash(self._value)

    def __bool__(self) -> bool:
        return bool(self._value)


def _from_keyring(name: str) -> str | None:
    try:
        import keyring  # optional dependency (mypy override in pyproject)
    except ImportError:
        return None
    value = keyring.get_password(KEYRING_SERVICE, name)
    return value if isinstance(value, str) else None


Provider = Callable[[str], str | None]


def _from_env(name: str) -> str | None:
    return os.environ.get(name)


def _from_env_file(name: str) -> str | None:
    path = os.environ.get(f"{name}_FILE")
    if not path:
        return None
    return Path(path).read_text(encoding="utf-8").strip()


# Public names, so projects can compose their own provider chains (e.g. P05 adds Vault).
env_provider: Provider = _from_env
env_file_provider: Provider = _from_env_file
keyring_provider: Provider = _from_keyring

DEFAULT_PROVIDERS: list[Provider] = [_from_env, _from_env_file, _from_keyring]


def get_secret(
    name: str,
    default: str | None = None,
    providers: list[Provider] | None = None,
) -> Secret:
    """Resolve *name* through the providers; raise if not found and no default."""
    for provider in providers or DEFAULT_PROVIDERS:
        value = provider(name)
        if value:
            return Secret(value)
    if default is not None:
        return Secret(default)
    raise SecretNotFoundError(
        f"Secret {name!r} not found. Set the env var {name} or {name}_FILE "
        "(see .env.example), or store it in the OS keyring under service 'netauto'."
    )
