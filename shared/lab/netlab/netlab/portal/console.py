"""Bridge a browser terminal (WebSocket) to a lab node's CLI.

The process is ``wsl -u root -- script ... docker exec -it <container> <cli>``: ``script`` gives
the node a real terminal on the Linux side, so this side only moves bytes over pipes. Threads
do the blocking pipe reads, so it works on any asyncio event loop, Windows included.
"""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
import threading
from collections.abc import Sequence

from fastapi import WebSocket, WebSocketDisconnect


class ConsoleSession:
    def __init__(self, argv: Sequence[str]) -> None:
        self.argv = list(argv)
        self.proc: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        self.proc = subprocess.Popen(  # noqa: S603 - argv list built by host.console_argv
            self.argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )

    def write(self, data: bytes) -> None:
        if self.proc and self.proc.stdin and self.proc.poll() is None:
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except OSError:
                pass

    def close(self) -> None:
        p = self.proc
        if not p:
            return
        try:
            if p.stdin:
                p.stdin.close()
        except OSError:
            pass
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


async def bridge(ws: WebSocket, session: ConsoleSession) -> None:
    """Pump bytes both ways until either side closes."""
    loop = asyncio.get_running_loop()
    out: asyncio.Queue[bytes | None] = asyncio.Queue()
    session.start()
    proc = session.proc
    assert proc is not None and proc.stdout is not None
    stdout = proc.stdout

    def reader() -> None:
        try:
            while True:
                chunk = stdout.read(4096)
                if not chunk:
                    break
                loop.call_soon_threadsafe(out.put_nowait, chunk)
        except (OSError, ValueError):
            pass
        loop.call_soon_threadsafe(out.put_nowait, None)

    threading.Thread(target=reader, daemon=True).start()

    async def to_browser() -> None:
        while (chunk := await out.get()) is not None:
            await ws.send_bytes(chunk)
        code = await asyncio.to_thread(proc.wait)
        await ws.send_text(f"\r\n[console closed, exit {code}]\r\n")

    async def from_browser() -> None:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                return
            data = msg.get("bytes") or (msg.get("text") or "").encode()
            if data:
                await asyncio.to_thread(session.write, data)

    tasks = [asyncio.create_task(to_browser()), asyncio.create_task(from_browser())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.to_thread(session.close)
        with contextlib.suppress(RuntimeError):
            await ws.close()
