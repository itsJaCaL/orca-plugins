# >>> shared: browser_login  (edit _shared/browser_login_block.py, then run: python _shared/build_shared.py)
# ---------------------------------------------------------
# BROWSER SIGN-IN (Google / Apple / Facebook / X / email)
# Shared by the Uploader, Workbench and the Model Browser. Needs tr() (the plugin's translator).
# The system browser opens Creality's own login page. After sign-in Creality
# sends a one-time code to crealitycloud.com/oauth, which forwards it to a tiny
# listener on this PC (127.0.0.1 only). The code is swapped for a token.
# ---------------------------------------------------------

_BL_CLIENT_ID = "f9c302ecc29c59a0a6e921ff39a073ca"
_BL_PORTS = (18765, 18766, 18767, 28765, 38765)
_BL_TIMEOUT_S = 300
_BL_DONE_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Signed in</title>
<style>body{background:#16181c;color:#e6e6e6;font-family:Segoe UI,Arial,sans-serif;display:flex;
align-items:center;justify-content:center;height:100vh;margin:0}.c{text-align:center;background:#1f2329;
border:1px solid #343942;border-radius:12px;padding:32px 40px}h2{margin:0 0 8px;color:%s}p{margin:0;color:#9aa3af}</style>
</head><body><div class="c"><h2>%s</h2><p>%s</p></div></body></html>"""


def browser_login_url(port: int) -> tuple[str, str]:
    back = "https://www.crealitycloud.com/oauth?back_url=" + urllib.parse.quote(
        f"http://localhost:{port}/login", safe="")
    return "https://id.creality.com/?" + urllib.parse.urlencode({
        "lang": "en-US",
        "client_id": _BL_CLIENT_ID,
        "app_id": "cxy-gen2",
        "redirect_uri": back,
        "platform": "-100",
        "back_url": back,
        "response_type": "code",
    }), back


def exchange_browser_code(code: str, redirect_uri: str) -> tuple[str, str]:
    """Swap the one-time code for (uid, token)."""
    body = json.dumps({
        "clientId": _BL_CLIENT_ID,
        "code": code,
        "redirecturi": redirect_uri,
        "redirectUri": redirect_uri,
    }).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "__CXY_PLATFORM_": "6",
        "__CXY_APP_ID_": "creality_model",
        "__CXY_OS_LANG_": "0",
        "__CXY_TIMEZONE_": "0",
        "__CXY_REQUESTID_": str(uuid.uuid4()),
    }
    req = urllib.request.Request(
        "https://www.crealitycloud.com/api/cxy/account/v2/oauthLogin",
        data=body,
        headers={_ExactHeaderKey(k): v for k, v in headers.items()},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    if data.get("code") not in (0, None):
        raise RuntimeError(data.get("msg") or f"Creality rejected the sign-in (code {data.get('code')})")
    res = data.get("result") or {}
    uid = str(res.get("userId") or (res.get("user_info") or {}).get("userId") or "")
    token = str(res.get("token") or res.get("access_token") or "")
    if not uid or not token:
        raise RuntimeError("Creality didn't return a login token.")
    return uid, token


class BrowserLogin:
    """One sign-in attempt: local listener + timeout. Calls on_code(code, redirect_uri)
    or on_error(message) exactly once, from a worker thread."""

    def __init__(self, on_code, on_error):
        self._on_code = on_code
        self._on_error = on_error
        self._server = None
        self._finished = threading.Event()
        self.url = ""
        self.redirect_uri = ""

    def start(self) -> str:
        outer = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path not in ("/login", "/oauth"):
                    self.send_response(404)
                    self.end_headers()
                    return
                code = (urllib.parse.parse_qs(parsed.query).get("code") or [""])[0]
                ok = bool(code) and not outer._finished.is_set()
                page = _BL_DONE_PAGE % (
                    ("#00e676", tr("Signed in to Creality Cloud"), tr("You can close this tab and go back to OrcaSlicer."))
                    if ok else
                    ("#e74c3c", tr("Sign-in didn't finish"), tr("Go back to OrcaSlicer and try again."))
                )
                data = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                if ok:
                    outer._finish(lambda: outer._on_code(code, outer.redirect_uri))

            def log_message(self, *args):
                pass

        last_exc = None
        for port in _BL_PORTS:
            try:
                srv = socketserver.TCPServer(("127.0.0.1", port), _Handler, bind_and_activate=False)
                srv.allow_reuse_address = False
                srv.server_bind()
                srv.server_activate()
                self._server = srv
                self.url, self.redirect_uri = browser_login_url(port)
                break
            except OSError as exc:
                last_exc = exc
                continue
        if self._server is None:
            raise RuntimeError(f"Couldn't open a local sign-in port ({last_exc}).")

        threading.Thread(target=self._serve, daemon=True).start()
        threading.Thread(target=self._watchdog, daemon=True).start()
        return self.url

    def _serve(self):
        try:
            self._server.serve_forever(poll_interval=0.3)
        except Exception:
            pass

    def _watchdog(self):
        if not self._finished.wait(_BL_TIMEOUT_S):
            self._finish(lambda: self._on_error("Browser sign-in timed out. Click the button to try again."))

    def cancel(self):
        self._finish(None)

    def _finish(self, callback):
        if self._finished.is_set():
            return
        self._finished.set()
        srv = self._server
        if srv is not None:
            threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
        if callback is not None:
            threading.Thread(target=callback, daemon=True).start()


def open_in_system_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open_new_tab(url))
    except Exception:
        return False
# <<< shared: browser_login
