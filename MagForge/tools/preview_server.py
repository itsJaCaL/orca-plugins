"""Run the MagForge page in a normal browser, backed by the real Python code and a fake plate.

    python tools/preview_server.py [port]

Open http://localhost:8765/ . The page's orca bridge is replaced by a shim that sends each message to
this server, which runs plugin.dispatch() against tests/fake_host.FakeHost.
"""
from __future__ import annotations

import json
import math
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import numpy as np  # noqa: E402
from fake_host import FakeHost  # noqa: E402
from magforge import plugin  # noqa: E402
from magforge.meshio import merge  # noqa: E402
from magforge.solids import cell, rect_polygon, regular_polygon  # noqa: E402

SHIM = """<script>
window.orca = (function(){
  const subs = [];
  async function poll(){ try { const r = await fetch('/poll'); const msgs = await r.json(); msgs.forEach(m => subs.forEach(f => f(m))); } catch(e) {} setTimeout(poll, 60); }
  poll();
  return { postMessage(o){ fetch('/msg', {method:'POST', body: JSON.stringify(o)}); }, onMessage(f){ subs.push(f); } };
})();
</script>"""

OUTBOX = []
LOCK = threading.Lock()


def post(obj):
    with LOCK:
        OUTBOX.append(obj)


def demo_host():
    """The plate: a few of the test models (tools/make_test_models.py), side by side."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import make_test_models as T
    h = FakeHost(storage=os.path.join(ROOT, ".preview-data"))
    os.makedirs(h.dir, exist_ok=True)
    for i, name in enumerate(["01_blind_6x3_snug", "02_blind_lowpoly_8_sided", "03_rect_pocket_10x5x2",
                              "04_hex_pocket_8AF", "06_sealed_void_6x3", "07_tilted_30deg_hole"]):
        h.add_object(name + ".stl", T.MODELS[name][0], offset=((i % 3) * 50, (i // 3) * 50, 0))
    return h


def old_demo_host():
    h = FakeHost(storage=os.path.join(ROOT, ".preview-data"))
    os.makedirs(h.dir, exist_ok=True)
    # a lid with four 6x3 holes (one low-poly) and a base with a sealed void
    outer = rect_polygon(16, 16)
    cells = [cell(outer, regular_polygon(3.1, 64 if i != 3 else 8, math.pi / 8 if i == 3 else 0), 6, 3.1,
                  centre=(sx * 9, sy * 9)) for i, (sx, sy) in enumerate([(-1, -1), (1, -1), (-1, 1), (1, 1)])]
    h.add_object("Lid", merge(cells), offset=(0, 0, 0))
    h.add_object("Base", cell(rect_polygon(40, 30), regular_polygon(3.1, 64), 12, (6, 9.2), "enclosed"),
                 offset=(50, 0, 0))
    return h


HOST = demo_host()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/poll"):
            with LOCK:
                msgs = OUTBOX[:]
                OUTBOX.clear()
            self._send(200, json.dumps(msgs), "application/json")
        elif self.path in ("/", "/index.html"):
            html = open(os.path.join(ROOT, "src", "magforge", "ui", "app.html"), encoding="utf-8").read()
            self._send(200, html.replace("<head>", "<head>" + SHIM, 1), "text/html; charset=utf-8")
        elif self.path == "/dock":
            html = open(os.path.join(ROOT, "src", "magforge", "ui", "dock.html"), encoding="utf-8").read()
            self._send(200, html.replace("<head>", "<head>" + SHIM, 1), "text/html; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n).decode("utf-8")
        self._send(200, "{}", "application/json")
        try:
            msg = json.loads(body)
        except ValueError:
            return
        if msg.get("type") in ("hello", "check"):
            post({"type": "state", "state": plugin.dock_state()})
            return
        plugin.dispatch(post, msg, host=HOST)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"MagForge preview on http://localhost:{port}/")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
