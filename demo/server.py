"""Demo: the Dino-Lite live in a browser with its LEDs on, without DinoCapture. Standard library only.

    python demo/server.py          then open http://localhost:8765/ in Chrome or Edge (close DinoCapture first)

The page (index.html) streams the microscope with getUserMedia; the browser cannot switch the LEDs, so it asks this
server, which runs on the same computer and uses dinolite_led.py:
    GET  /api/status            {"connected": true, "name": "...", "led": false}
    POST /api/led  {"on": true} switches the LEDs, answers like /api/status
Only a browser on this computer may use it: the server listens on 127.0.0.1, accepts only a localhost Host header
and refuses POSTs whose Origin is another site.
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from dinolite_led import DinoLite, DinoLiteError, com_init  # noqa: E402

PORT = 8765
LOCAL_HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}


def led_state(on: bool | None = None) -> dict:
    try:
        with DinoLite() as scope:
            led = scope.led() if on is None else scope.set_led(on)
            return {"connected": True, "name": scope.camera.name, "led": led}
    except DinoLiteError as exc:
        return {"connected": False, "name": None, "led": None, "detail": str(exc)}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, kind: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, data: dict) -> None:
        self._send(code, json.dumps(data).encode())

    def _local(self) -> bool:
        return self.headers.get("Host", "") in LOCAL_HOSTS

    def do_GET(self) -> None:  # noqa: N802
        if not self._local():
            return self._json(403, {"detail": "Open the demo at http://localhost:8765/"})
        if self.path in ("/", "/index.html"):
            return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/status":
            return self._json(200, led_state())
        self._json(404, {"detail": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        origin = self.headers.get("Origin")
        if not self._local() or (origin and origin.replace("http://", "") not in LOCAL_HOSTS):
            return self._json(403, {"detail": "Only a browser on this computer, on this page, may switch the light."})
        if self.path != "/api/led":
            return self._json(404, {"detail": "not found"})
        try:
            on = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0))["on"]
            if not isinstance(on, bool):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self._json(422, {"detail": 'Send {"on": true} or {"on": false}.'})
        state = led_state(on)
        self._json(200 if state["connected"] else 503, state)

    def log_message(self, fmt, *args) -> None:
        sys.stderr.write(f"{self.command} {self.path} -> {args[1] if len(args) > 1 else ''}\n")


if __name__ == "__main__":
    com_init()  # one thread: HTTPServer handles one request at a time
    print(f"Dino-Lite demo on http://localhost:{PORT}/  (Ctrl+C to stop)")
    try:
        HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        led_state(False)  # never leave the microscope lit
