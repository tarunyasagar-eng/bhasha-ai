"""Local link between the desktop app and the BHASHA Chrome extension.

A WebSocket server on 127.0.0.1 only (nothing outside this computer can connect). The extension connects to it,
receives tasks ({"type": "task", "id", "task"}) and sends back progress and the outcome ({"type": "progress" | "done"}).
Runs its own asyncio loop in a background thread so the Tk window stays responsive.
"""
from __future__ import annotations

import asyncio
import json
import threading
import uuid
from typing import Callable

import websockets

HOST, PORT = "127.0.0.1", 8765
# Only the extension may connect: browsers send an Origin header, and a web page's origin is never chrome-extension://.
ALLOWED_ORIGIN_PREFIX = "chrome-extension://"


class Bridge:
    def __init__(self, on_event: Callable[[dict], None], host: str = HOST, port: int = PORT):
        self.on_event, self.host, self.port = on_event, host, port
        self.loop = asyncio.new_event_loop()
        self.clients: set = set()
        self.ready = threading.Event()
        self.error: str | None = None
        self._stop: asyncio.Future | None = None
        self._thread: threading.Thread | None = None

    # -- lifecycle ---------------------------------------------------------------------------------------------
    def start(self) -> "Bridge":
        self._thread = threading.Thread(target=self._run, name="bhasha-bridge", daemon=True)
        self._thread.start()
        self.ready.wait(5)
        return self

    def stop(self):
        if self._stop and not self._stop.done():
            self.loop.call_soon_threadsafe(self._stop.set_result, None)
        if self._thread:
            self._thread.join(5)

    def _run(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._serve())
        except OSError as e:          # port busy: another copy of the app is running
            self.error = str(e)
            self.ready.set()

    async def _serve(self):
        async with websockets.serve(self._handler, self.host, self.port, process_request=self._check_origin):
            self._stop = asyncio.get_running_loop().create_future()
            self.ready.set()
            await self._stop

    def _check_origin(self, connection, request):
        origin = request.headers.get("Origin", "")
        if not origin.startswith(ALLOWED_ORIGIN_PREFIX):
            return connection.respond(403, "Only the BHASHA AI extension may connect.\n")
        return None

    async def _handler(self, ws):
        self.clients.add(ws)
        self.on_event({"type": "extension", "connected": True})
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if msg.get("type") in ("keepalive", "pong"):
                    continue
                self.on_event(msg)
        finally:
            self.clients.discard(ws)
            self.on_event({"type": "extension", "connected": bool(self.clients)})

    # -- API used by the app -----------------------------------------------------------------------------------
    @property
    def connected(self) -> bool:
        return bool(self.clients)

    def send(self, msg: dict) -> bool:
        """Send any message to the extension (e.g. the any-website helper's next step)."""
        if not self.clients:
            return False
        ws = next(iter(self.clients))
        asyncio.run_coroutine_threadsafe(ws.send(json.dumps(msg)), self.loop)
        return True

    def send_task(self, task: dict) -> str | None:
        """Send a task to the extension; returns its id, or None if the extension is not connected."""
        if not self.clients:
            return None
        tid = uuid.uuid4().hex[:10]
        data = json.dumps({"type": "task", "id": tid, "task": task})
        ws = next(iter(self.clients))
        asyncio.run_coroutine_threadsafe(ws.send(data), self.loop)
        return tid
