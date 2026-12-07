"""Container health check: ``python -m netauto_mocks.healthcheck``.

A mock listens on http://:8000 under docker compose, or on https://:443 with a self-signed
lab certificate under NetLab. Healthy when either answers ``/_mock/health``.
"""

from __future__ import annotations

import ssl
import urllib.request

URLS = ("http://127.0.0.1:8000/_mock/health", "https://127.0.0.1:443/_mock/health")


def main() -> int:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # lab self-signed cert on loopback only
    for url in URLS:
        try:
            resp = urllib.request.urlopen(url, timeout=2, context=ctx)  # noqa: S310 - fixed URLs
            with resp:
                if resp.status == 200:
                    return 0
        except OSError:
            continue
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
