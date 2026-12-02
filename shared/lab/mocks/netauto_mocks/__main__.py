"""Run a mock server: ``python -m netauto_mocks panos --port 8443``.

Binds to 127.0.0.1 by default. Inside docker-compose it binds 0.0.0.0 (``--host``).
"""

from __future__ import annotations

import argparse

import uvicorn
from fastapi import FastAPI

from . import ise, nsx, servicenow
from .panos import create_app as panos_app

DEFAULT_PORTS = {"panos": 8443, "panorama": 8444, "ise": 9060, "nsx": 8445, "servicenow": 8446}


def build(name: str) -> FastAPI:
    if name == "panos":
        return panos_app("firewall")
    if name == "panorama":
        return panos_app("panorama")
    return {"ise": ise.create_app, "nsx": nsx.create_app, "servicenow": servicenow.create_app}[
        name
    ]()


def main() -> None:
    p = argparse.ArgumentParser(prog="netauto-mock")
    p.add_argument("mock", choices=sorted(DEFAULT_PORTS))
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int)
    p.add_argument("--tls-cert", help="serve HTTPS (pan-os-python/ciscoisesdk expect HTTPS)")
    p.add_argument("--tls-key")
    a = p.parse_args()
    uvicorn.run(
        build(a.mock),
        host=a.host,
        port=a.port or DEFAULT_PORTS[a.mock],
        ssl_certfile=a.tls_cert,
        ssl_keyfile=a.tls_key,
    )


if __name__ == "__main__":
    main()
