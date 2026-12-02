"""Chapter 12: resolve a credential without it ever appearing in code, logs or repr().

Run: LAB_PASSWORD=example python docs/00-foundations/examples/ex12_secrets.py
"""

from __future__ import annotations

import logging
import os

from netauto_common.logging import JsonFormatter
from netauto_common.secrets import SecretNotFoundError, get_secret


def main() -> str:
    os.environ.setdefault("LAB_PASSWORD", "example-only")  # a real run gets this from the env/vault
    pw = get_secret("LAB_PASSWORD")
    lines = [f"repr: {pw!r}", f"f-string: {pw}", f"length when revealed: {len(pw.reveal())}"]

    record = logging.LogRecord("demo", logging.INFO, __file__, 1, "login", (), None)
    record.password = pw.reveal()  # even if someone logs the raw value under a secret-ish key...
    lines.append(f"json log: {JsonFormatter().format(record)}")  # ...the formatter masks it

    try:
        get_secret("DOES_NOT_EXIST_ANYWHERE", providers=[lambda _n: None])
    except SecretNotFoundError as exc:
        lines.append(f"missing secret -> fail fast: {type(exc).__name__}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(main())
