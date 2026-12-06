"""``netlab portal``: run the portal on 127.0.0.1 and open it in the browser."""

from __future__ import annotations

import threading
import webbrowser

import uvicorn

from .. import host
from .app import create_app

BIND = "127.0.0.1"  # never 0.0.0.0: the portal deploys labs and opens root consoles


def serve(port: int = 8080, *, open_browser: bool = True) -> None:
    url = f"http://{BIND}:{port}/"
    print(f"NetLab portal on {url}  (Ctrl+C to stop)", flush=True)
    keepalive = host.keep_wsl_awake()
    if open_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    try:
        uvicorn.run(create_app(), host=BIND, port=port, log_level="warning")
    finally:
        if keepalive:
            keepalive.terminate()
