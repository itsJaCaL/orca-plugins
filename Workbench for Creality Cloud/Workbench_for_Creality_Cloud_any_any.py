# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Creality Cloud Workbench"
# description = "All your Creality Cloud printers in one OrcaSlicer tab: live status, CFS colours, printer files, history, controls, macro buttons and G-code. Unofficial, not affiliated with Creality."
# author = "JaCaL"
# version = "1.3.4"
# ///
"""Creality Cloud Workbench for OrcaSlicer (v1.3.4).

One tab for every printer on your Creality Cloud account: live status, temperatures,
progress and time left, CFS slot colours, the files stored on each printer, your print
history, printer controls (home, move, pause/resume, cancel, temps, fan, speed, light),
saved macro buttons and a G-code box.

Plugin type: Pages tab. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.

Plugin type: Pages tab. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import base64
import email.utils
import gzip
import hashlib
import hmac
import http.cookiejar
import http.server
import json
import os
import platform
import re
import socketserver
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from pathlib import Path

try:
    import orca
except ImportError:
    orca = None

VERSION = "1.3.4"
BASE_URL = "https://www.crealitycloud.com"

DEFAULT_ALLOWED_HOSTS = [
    "https://www.crealitycloud.com",
    "https://id.creality.com",
    "https://pic2-cdn.creality.com",
    "https://file2-cdn.creality.com",
    # Creality Cloud's file storage (sliced G-code is uploaded here, like Creality Print does).
    "https://file2-creality.oss-accelerate.aliyuncs.com",
    "https://internal-creality-usa.oss-accelerate.aliyuncs.com",
    "https://internal-creality.oss-accelerate.aliyuncs.com",
    "https://creality-usa.oss-accelerate.aliyuncs.com",
]


def log(text: str) -> None:
    """One line in Orca's log/python_*.log. Orca only keeps stderr there, never stdout."""
    try:
        print(text, file=sys.stderr, flush=True)
    except Exception:
        pass


TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><rect x="172" y="172" width="304" height="304" rx="64" fill="none" stroke="#d8b4fe" stroke-width="62"/><rect x="548" y="172" width="304" height="304" rx="64" fill="none" stroke="#a855f7" stroke-width="62"/><path d="M618 386H782" stroke="#a855f7" stroke-width="43" stroke-linecap="round"/><path d="M618 386H738" stroke="#d8b4fe" stroke-width="43" stroke-linecap="round"/><rect x="172" y="548" width="304" height="304" rx="64" fill="none" stroke="#a855f7" stroke-width="62"/><path d="M242 762H406" stroke="#a855f7" stroke-width="43" stroke-linecap="round"/><path d="M242 762H302" stroke="#d8b4fe" stroke-width="43" stroke-linecap="round"/><rect x="548" y="548" width="304" height="304" rx="64" fill="none" stroke="#a855f7" stroke-width="62"/><path d="M618 762H782" stroke="#a855f7" stroke-width="43" stroke-linecap="round"/><path d="M618 762H768" stroke="#d8b4fe" stroke-width="43" stroke-linecap="round"/><path d="M324 223.28 L416 276.64 L324 330 L232 276.64 Z" fill="#d8b4fe"/><path d="M232 276.64 L324 330 L324 435.8 L232 382.44 Z" fill="#a855f7"/><path d="M324 330 L416 276.64 L416 382.44 L324 435.8 Z" fill="#7e22ce"/></svg>"""

# ------------------------------------------------------------------
# HTTP & Creality Cloud API Helpers
# ------------------------------------------------------------------

class _ExactHeaderKey(str):
    def capitalize(self):
        return self

    def title(self):
        return self


def ensure_hosts_approved_on_ui_thread(host_urls: list[str]) -> None:
    for host_url in host_urls:
        clean_host = host_url.strip().rstrip("/")
        if clean_host:
            sys.audit("urllib.Request", clean_host, None, {}, "GET")


def build_cxy_headers(uid: str = "", token: str = "", duid: str = "") -> dict:
    raw = {
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "__CXY_APP_ID_": "creality_model",
        "__CXY_APP_VER_": "7.3.28",
        "__CXY_OS_LANG_": "0",
        "__CXY_DUID_": duid or str(uuid.uuid4()),
        "__CXY_OS_VER_": platform.system(),
        "__CXY_PLATFORM_": "14",
        "__CXY_REQUESTID_": str(uuid.uuid4()),
        "Origin": BASE_URL,
        "Referer": BASE_URL + "/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }
    if uid:
        raw["__CXY_UID_"] = str(uid)
    if token:
        raw["__CXY_TOKEN_"] = str(token)
        raw["Cookie"] = f"cre-token={token}; model_token={token}; model_user_id={uid}"
    return {_ExactHeaderKey(k): v for k, v in raw.items()}


def cxy_post_json(path: str, payload: dict, uid: str = "", token: str = "", duid: str = "") -> dict:
    url = f"{BASE_URL}{path}"
    body = json.dumps(payload).encode("utf-8")
    headers = build_cxy_headers(uid, token, duid)
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", "ignore")
        raise RuntimeError(f"HTTP {exc.code} on {path}: {err_body[:240]}") from exc

    code = data.get("code")
    if code not in (0, None):
        raise RuntimeError(f"Creality API error ({code}): {data.get('msg') or 'Request failed'}")
    return data


# ------------------------------------------------------------------
# Creality Cloud sign-in (same code as the Model Browser and Uploader)
# ------------------------------------------------------------------

def creality_email_login(email: str, password: str, duid: str) -> tuple[str, str]:
    """Authenticate via id.creality.com loginV2 + oauth2/authorize and return (uid, token)."""
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    id_headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "__cxy_app_ch_": "Chrome 157.0.0.0",
        "__cxy_app_id_": "cxy-gen2",
        "__cxy_app_ver_": "0.0.1",
        "__cxy_duid_": duid,
        "__cxy_os_lang_": "0",
        "__cxy_os_ver_": platform.system(),
        "__cxy_platform_": "2",
        "__cxy_requestid_": str(uuid.uuid4()),
        "__cxy_timezone_": "39600",
        "Origin": "https://id.creality.com",
        "Referer": "https://id.creality.com/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }
    req_headers = {_ExactHeaderKey(k): v for k, v in id_headers.items()}
    login_body = json.dumps({"type": 2, "account": email, "password": password}).encode("utf-8")
    req = urllib.request.Request(
        "https://id.creality.com/api/cxy/account/v2/loginV2",
        data=login_body,
        headers=req_headers,
        method="POST",
    )
    try:
        with opener.open(req, timeout=20) as resp:
            login_data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", "ignore")
        raise RuntimeError(f"Login HTTP {exc.code}: {err_body[:200]}") from exc

    if login_data.get("code") not in (0, None):
        raise RuntimeError(login_data.get("msg") or f"Login rejected (code {login_data.get('code')})")

    res_obj = login_data.get("result") or {}
    uid = str(res_obj.get("userId") or res_obj.get("uid") or "")
    id_token = str(res_obj.get("token") or res_obj.get("accessToken") or "")

    for c in cj:
        if c.name == "id-application":
            try:
                app_obj = json.loads(urllib.parse.unquote(c.value))
                uid = uid or str(app_obj.get("userId") or "")
                id_token = id_token or str(app_obj.get("token") or "")
            except Exception:
                pass

    if not uid or not id_token:
        raise RuntimeError("Login succeeded but no UID/token was returned.")

    # Step 2: OAuth2 authorize -> exchange for crealitycloud.com model_token
    auth_qs = urllib.parse.urlencode({
        "lang": "en-US",
        "client_id": "f9c302ecc29c59a0a6e921ff39a073ca",
        "app_id": "cxy-gen2",
        "redirect_uri": "https://www.crealitycloud.com/",
        "platform": "-100",
        "back_url": "https://www.crealitycloud.com/oauth",
        "response_type": "code",
        "timestamp": str(int(time.time() * 1000)),
        "uid": str(uuid.uuid4()),
    })
    auth_headers = dict(id_headers)
    auth_headers["__cxy_uid_"] = uid
    auth_headers["__cxy_token_"] = id_token
    auth_headers["__cxy_requestid_"] = str(uuid.uuid4())
    auth_req = urllib.request.Request(
        f"https://id.creality.com/api/cxy/oauth2/authorize?{auth_qs}",
        headers={_ExactHeaderKey(k): v for k, v in auth_headers.items()},
        method="GET",
    )
    oauth_code = ""
    redirect_target = ""
    try:
        with opener.open(auth_req, timeout=20) as resp:
            raw_auth = resp.read().decode("utf-8", "replace")
            try:
                auth_json = json.loads(raw_auth)
                ar = auth_json.get("result") or {}
                oauth_code = str(ar.get("code") or auth_json.get("code") or "")
                redirect_target = str(ar.get("redirectUri") or ar.get("url") or ar.get("redirectUrl") or "")
            except Exception:
                pass
    except Exception:
        pass

    if redirect_target:
        try:
            with opener.open(urllib.request.Request(redirect_target, headers={"User-Agent": id_headers["User-Agent"]}), timeout=20):
                pass
        except Exception:
            pass
    elif oauth_code and oauth_code != "0":
        try:
            cb_url = f"https://www.crealitycloud.com/oauth?code={urllib.parse.quote(oauth_code)}"
            with opener.open(urllib.request.Request(cb_url, headers={"User-Agent": id_headers["User-Agent"]}), timeout=20):
                pass
        except Exception:
            pass

    model_token = ""
    for c in cj:
        if c.name in ("model_token", "cre-token") and c.value:
            model_token = c.value
        elif c.name == "model_user_id" and c.value:
            uid = c.value

    for candidate_token in (model_token, id_token):
        if not candidate_token:
            continue
        try:
            cxy_post_json("/api/cxy/v2/common/getOssInfo", {}, uid, candidate_token, duid)
            return uid, candidate_token
        except Exception:
            continue

    raise RuntimeError("Could not verify Creality Cloud session after OAuth.")




# ---------------------------------------------------------
# BROWSER SIGN-IN (Google / Apple / Facebook / X / email)
# Shared block: keep identical in the Uploader and the Cloud Browser.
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
                    ("#00e676", "Signed in to Creality Cloud", "You can close this tab and go back to OrcaSlicer.")
                    if ok else
                    ("#e74c3c", "Sign-in didn't finish", "Go back to OrcaSlicer and try again.")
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


def fetch_cxy_user_profile(uid: str, token: str, duid: str) -> tuple[str, str]:
    """Best-effort fetch of Creality Cloud (nickname, avatar_url)."""
    if not uid or not token:
        return "", ""
    for path, payload in (
        ("/api/cxy/v2/user/info", {"userId": uid}),
        ("/api/cxy/v2/user/getInfo", {"userId": uid}),
        ("/api/cxy/account/v2/getUserInfo", {}),
    ):
        try:
            res = cxy_post_json(path, payload, uid, token, duid)
            r = res.get("result") or {}
            u = r.get("userInfo") or r.get("info") or r
            if isinstance(u, dict):
                nick = str(u.get("nickName") or u.get("nickname") or u.get("userName") or u.get("name") or "").strip()
                avatar = str(u.get("avatar") or u.get("avatarUrl") or u.get("headImg") or u.get("headUrl") or "").strip()
                if nick or avatar:
                    return nick, avatar
        except Exception:
            continue
    return "", ""

# ------------------------------------------------------------------
# Workbench data (read-only: lists and status, never printer commands)
# ------------------------------------------------------------------

PRINTER_STATES = {0: "Idle", 1: "Printing", 2: "Complete", 3: "Error", 4: "Cancelled", 5: "Paused"}
# History / job printState (Creality's PrintState list, numbered from 1).
HISTORY_STATES = {1: "Printing", 2: "Done", 3: "Failed", 4: "Cancelled", 5: "Problem", 6: "Waiting"}

# Orca pop-ups when a printer changes state. While the tab's own 5-second refresh runs, its results are used
# (no extra requests). When it stops (tab never opened, or Orca pauses a hidden page), the plugin checks
# by itself once every WATCH_SECONDS: one printer-list call plus one status call, for all printers.
WATCH_SECONDS = 60
NOTIFY_STATES = {"Complete": ("regular", "print finished"),
                 "Error": ("error", "printer error"),
                 "Paused": ("warning", "print paused")}


def orca_notify(level: str, text: str) -> None:
    """Show an Orca pop-up (plater notification). level: "regular", "warning" or "error".
    Older Orca builds without push_notification just get a line in the log, never an error."""
    name = {"error": "ErrorNotificationLevel", "warning": "WarningNotificationLevel"}.get(
        level, "RegularNotificationLevel")
    try:
        ui = orca.host.ui
        lv = getattr(getattr(ui, "NotificationLevel", None), name, None) or getattr(ui, name, None)
        if lv is None:
            raise AttributeError(name)
        ui.push_notification(lv, text)
    except Exception as exc:
        log(f"[Workbench] {level}: {text} (no Orca pop-up: {exc})")


class StateWatcher:
    """Remembers each printer's last online state and pops up one Orca notification when it changes to
    Complete, Error or Paused. The first state seen for a printer (e.g. at startup) is only remembered.
    Going offline isn't a change, so Complete -> offline -> Complete stays quiet."""

    def __init__(self, notify=orca_notify):
        self._lock = threading.Lock()
        self._last = {}  # deviceName -> (label, file name)
        self._notify = notify

    def feed(self, printers) -> list:
        notes = []
        with self._lock:
            for p in printers or []:
                dn = p.get("deviceName") if isinstance(p, dict) else None
                if not dn or not p.get("online"):
                    continue
                label = p.get("label")
                prev = self._last.get(dn)
                file_name = p.get("file") or (prev[1] if prev else "")
                self._last[dn] = (label, file_name)
                if prev is None or prev[0] == label or label not in NOTIFY_STATES:
                    continue
                level, what = NOTIFY_STATES[label]
                if label == "Error" and p.get("error"):
                    what += f" {p['error']}"
                notes.append((level, f"{p.get('name') or 'Printer'}: {what}"
                                     + (f" ({file_name})" if file_name else "")))
        for level, text in notes:
            self._notify(level, text)
        return notes


def _num(value, default=None):
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value, default=0):
    n = _num(value)
    return default if n is None else int(n)


def _hex_colour(c) -> str:
    """CFS colours come as #AARRGGBB, #0RRGGBB or #RRGGBB; return #RRGGBB (or "")."""
    c = str(c or "").strip().lstrip("#")
    return ("#" + c[-6:].upper()) if len(c) >= 6 else ""


def parse_printer_files(fileinfo) -> list[dict]:
    """retGcodeFileInfo.fileinfo = "/local:name.gcode:size:mtime;..." -> list of files, newest first."""
    out = []
    for entry in str(fileinfo or "").split(";"):
        entry = entry.strip()
        if not entry:
            continue
        folder, _, rest = entry.partition(":")
        parts = rest.rsplit(":", 2)
        if len(parts) != 3:
            continue
        name, size, mtime = parts
        out.append({"folder": folder, "name": name, "size": _int(size), "mtime": _int(mtime)})
    out.sort(key=lambda f: f["mtime"], reverse=True)
    return out


def parse_cfs(boxs) -> list[dict]:
    """boxsInfo.materialBoxs -> [{id, humidity, temp, slots: [{label, type, colour, name, percent, loaded}]}]."""
    boxes = []
    if not isinstance(boxs, dict):
        return boxes
    for box in boxs.get("materialBoxs") or []:
        if not isinstance(box, dict):
            continue
        bid = _int(box.get("id"), 0)
        slots = []
        for m in box.get("materials") or []:
            if not isinstance(m, dict):
                continue
            idx = _int(m.get("id"), 0)
            colour = _hex_colour(m.get("color"))
            ftype = str(m.get("type") or "")
            slots.append({
                "label": f"{bid}{'ABCD'[idx] if 0 <= idx < 4 else idx}",
                "type": ftype,
                "colour": colour,
                "name": str(m.get("name") or ""),
                "vendor": str(m.get("vendor") or ""),
                "percent": _int(m.get("percent"), 0),
                "loaded": bool(colour or ftype),
            })
        boxes.append({"id": bid, "humidity": _num(box.get("humidity")), "temp": _num(box.get("temp")),
                      "type": _int(box.get("type"), 0), "slots": slots})
    return boxes


def live_values(d: dict) -> dict:
    """A printer's live values. A key can be in both lists (e.g. "state"); keep whichever was updated last."""
    live, stamp = {}, {}
    for a in list(d.get("iotAttr") or []) + list(d.get("iotTelemetry") or []):
        if isinstance(a, dict) and a.get("key"):
            ts = _int(a.get("lastUpdateTs"), 0)
            if a["key"] not in live or ts >= stamp[a["key"]]:
                live[a["key"]], stamp[a["key"]] = a.get("value"), ts
    return live


def normalize_printer(d: dict) -> dict:
    live = live_values(d)
    dtype = d.get("deviceType") if isinstance(d.get("deviceType"), dict) else {}
    # "connect" can stay 1 after a printer drops off; "active" and deviceState -1 say it's gone.
    online = (_int(d.get("connect"), 0) == 1 and live.get("active") is not False
              and _int(d.get("deviceState"), 0) != -1)
    state = _int(live.get("state"), 0)
    label = PRINTER_STATES.get(state, f"State {state}") if online else "Offline"
    file_name = str(live.get("printFileName") or live.get("filename") or "")
    if not file_name and str(live.get("print") or "").startswith("http"):
        file_name = urllib.parse.unquote(str(live.get("print")).split("?")[0].rsplit("/", 1)[-1])
    err = d.get("deviceErrorCode")
    if not err and isinstance(live.get("err"), dict):
        err = live["err"].get("errcode") or live["err"].get("code")
    files_info = live.get("retGcodeFileInfo") if isinstance(live.get("retGcodeFileInfo"), dict) else {}
    return {
        "deviceName": str(d.get("deviceName") or ""),
        "tbId": str(d.get("tbId") or ""),
        "name": str(d.get("aliasName") or live.get("deviceName") or d.get("model") or "Printer"),
        "model": str(d.get("model") or dtype.get("name") or live.get("model") or ""),
        "thumbnail": str(dtype.get("thumbnail") or ""),
        "online": online,
        "state": state,
        "label": label,
        "error": _int(err, 0),
        "progress": max(0, min(100, _int(live.get("printProgress"), 0))),
        "timeLeft": _int(live.get("printLeftTime"), 0),
        "jobTime": _int(live.get("printJobTime"), 0),
        "layer": _int(live.get("layer"), 0),
        "totalLayer": _int(live.get("TotalLayer") or live.get("totalLayer"), 0),
        "file": file_name,
        "nozzle": _num(live.get("nozzleTemp")),
        "nozzleTarget": _num(live.get("targetNozzleTemp")),
        "bed": _num(live.get("bedTemp")),
        "bedTarget": _num(live.get("targetBedTemp")),
        "chamber": _num(live.get("boxTemp")) if dtype.get("cavityTemperature") else None,
        "speed": _int(live.get("curFeedratePct") or live.get("printSpeed"), 0),
        "position": str(live.get("curPosition") or ""),
        "multicolor": bool(dtype.get("multicolor")),
        "cfsConnected": _int(live.get("cfsConnect"), 0) == 1,
        "cfs": parse_cfs(live.get("boxsInfo")),
        "files": parse_printer_files(files_info.get("fileinfo")),
        "video": _int(d.get("video"), 0) == 1,
        "size": [dtype.get("xSize"), dtype.get("ySize"), dtype.get("zSize")],
        "lastConnect": _int(live.get("lastConnectTime"), 0),
    }


def fetch_printers(uid: str, token: str, duid: str) -> list[dict]:
    """Every printer on the account with its live status (one pollState call for all)."""
    res = cxy_post_json("/api/rest/print/cluster/ctl/getAvailableDevices",
                        {"page": 1, "pageSize": 100, "includeMatched": True}, uid, token, duid)
    devices = [d for d in ((res.get("result") or {}).get("list") or []) if isinstance(d, dict) and d.get("deviceName")]
    if not devices:
        return []
    poll = cxy_post_json("/api/rest/print/cluster/devices/pollState",
                         {"dnList": [d["deviceName"] for d in devices]}, uid, token, duid)
    live = {p.get("deviceName"): p for p in (poll.get("result") or []) if isinstance(p, dict)}
    out = [normalize_printer({**d, **live.get(d["deviceName"], {})}) for d in devices]
    order = {"Printing": 0, "Paused": 1, "Error": 2, "Complete": 3, "Cancelled": 4, "Idle": 5, "Offline": 9}
    out.sort(key=lambda p: (order.get(p["label"], 6), p["name"].lower()))
    return out


def printer_names(printers: list[dict]) -> dict:
    """deviceName -> name, plus "model:<model>" -> name when only one printer is that model
    (history records often carry just the model)."""
    names = {p["deviceName"]: p["name"] for p in printers}
    models = {}
    for p in printers:
        models.setdefault(p["model"], []).append(p["name"])
    names.update({"model:" + m: n[0] for m, n in models.items() if len(n) == 1})
    return names


def fetch_history(uid: str, token: str, duid: str, page: int, names: dict) -> dict:
    res = cxy_post_json("/api/cxy/v3/print/record/list",
                        {"page": page, "pageSize": 20, "printState": 0}, uid, token, duid)
    result = res.get("result") or {}
    items = []
    for r in result.get("list") or []:
        if not isinstance(r, dict):
            continue
        state = _int(r.get("printState"), 0)
        printer = r.get("printer") if isinstance(r.get("printer"), dict) else {}
        dn = str(r.get("deviceName") or "")
        items.append({
            "name": str(r.get("name") or (r.get("gcodeInfo") or {}).get("name") or "Print"),
            "thumbnail": str(r.get("thumbnailUrl") or ""),
            "start": _int(r.get("printStartTime"), 0),
            "end": _int(r.get("printEndTime"), 0),
            "jobTime": _int(r.get("printJobTime"), 0),
            "state": state,
            "label": HISTORY_STATES.get(state, f"State {state}"),
            "error": _int(r.get("printErr"), 0),
            "printer": names.get(dn) or names.get("model:" + str(printer.get("name") or "")) or str(printer.get("name") or ""),
            "model": str(printer.get("name") or ""),
        })
    total = _int(result.get("count") or result.get("totalCount") or result.get("total"), 0)
    return {"items": items, "page": page, "total": total, "more": len(items) >= 20}


# ------------------------------------------------------------------
# Printer controls (the same rpc "set" commands Creality's Workbench sends)
# The page only names a command; the G-code and every value are built and
# range-checked here, so the page can never send raw G-code.
# ------------------------------------------------------------------

MOVE_STEPS = (0.1, 1, 10, 50, 100)
MOVE_SPEED = {"X": 6000, "Y": 6000, "Z": 600}


def build_control(cmd: dict) -> tuple[dict, str]:
    """Page request -> (rpc params, what to tell the user). Raises ValueError if not allowed."""
    kind = str(cmd.get("kind") or "")
    if kind == "home":
        which = str(cmd.get("axes") or "all")
        gcode = {"all": "G28", "xy": "G28 X Y", "z": "G28 Z"}.get(which)
        if not gcode:
            raise ValueError("Unknown home option.")
        return {"gcodeCmd": gcode}, {"all": "Homing all axes", "xy": "Homing X and Y", "z": "Homing Z"}[which]
    if kind == "move":
        axis = str(cmd.get("axis") or "").upper()
        dist = _num(cmd.get("dist"))
        if axis not in MOVE_SPEED or dist is None or abs(dist) not in MOVE_STEPS:
            raise ValueError("Unknown move.")
        step = f"{dist:g}"
        # Relative move, then back to absolute so a later print isn't affected.
        return {"gcodeCmd": f"G91\nG1 {axis}{step} F{MOVE_SPEED[axis]}\nG90"}, f"Moving {axis} {step} mm"
    if kind == "pause":
        return {"pause": 1}, "Pausing"
    if kind == "resume":
        return {"pause": 0}, "Resuming"
    if kind == "cancel":
        return {"stop": 1}, "Cancelling the print"
    if kind == "led":
        on = bool(cmd.get("on"))
        return {"led": 1 if on else 0}, "Light on" if on else "Light off"
    if kind in ("nozzle", "bed"):
        t = _num(cmd.get("temp"))
        limit = 350 if kind == "nozzle" else 130
        if t is None or not 0 <= t <= limit:
            raise ValueError(f"Pick a temperature from 0 to {limit}°C.")
        key = "nozzleTemp" if kind == "nozzle" else "bedTemp"
        return {key: int(t)}, f"{'Nozzle' if kind == 'nozzle' else 'Bed'} to {int(t)}°C" if t else f"{'Nozzle' if kind == 'nozzle' else 'Bed'} heater off"
    if kind == "fan":
        pct = _num(cmd.get("pct"))
        if pct is None or not 0 <= pct <= 100:
            raise ValueError("Fan must be 0 to 100%.")
        return {"modelFanPct": int(pct)}, f"Part fan {int(pct)}%"
    if kind == "print_file":
        folder = str(cmd.get("folder") or "").strip()
        name = str(cmd.get("name") or "").strip()
        if not re.fullmatch(r"/[A-Za-z0-9_./-]{0,200}", folder) or ".." in folder:
            raise ValueError("Unknown printer folder.")
        if (not name or len(name) > 255 or "/" in name or "\\" in name or ".." in name
                or any(ord(c) < 32 for c in name) or not re.search(r"\.(gcode|3mf)$", name, re.I)):
            raise ValueError("That isn't a G-code file.")
        # The same value Creality's app sends back when you press print on a printer file.
        return {"opGcodeFile": f"{folder.rstrip('/')}/{name}"}, f"Starting {name}"
    if kind == "speed":
        pct = _num(cmd.get("pct"))
        if pct is None or not 10 <= pct <= 300:
            raise ValueError("Speed must be 10 to 300%.")
        return {"setFeedratePct": int(pct)}, f"Speed {int(pct)}%"
    raise ValueError("Unknown command.")


MAX_MACROS = 40
MAX_GCODE_CHARS = 4000


def clean_gcode(text) -> str:
    """User G-code / macro text: trimmed, Windows line ends fixed, size-limited."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("Type some G-code first.")
    if len(text) > MAX_GCODE_CHARS:
        raise ValueError(f"That's too long (max {MAX_GCODE_CHARS} characters).")
    return text


def clean_macros(raw) -> list[dict]:
    """Saved macro buttons: [{id, label, gcode, dn}] where dn "" means every printer."""
    out = []
    for m in raw if isinstance(raw, list) else []:
        if not isinstance(m, dict):
            continue
        try:
            gcode = clean_gcode(m.get("gcode"))
        except ValueError:
            continue
        label = str(m.get("label") or "").strip()[:40] or gcode.split("\n")[0][:24]
        out.append({"id": str(m.get("id") or uuid.uuid4().hex[:10])[:16], "label": label, "gcode": gcode,
                    "dn": str(m.get("dn") or "")[:64]})
        if len(out) >= MAX_MACROS:
            break
    return out


def printer_rpc(uid: str, token: str, duid: str, tb_id: str, method: str, params: dict) -> dict:
    """Ask (get) or tell (set) the printer something through the cloud, and return its answer."""
    if not tb_id:
        raise ValueError("This printer has no cloud ID yet.")
    res = cxy_post_json(f"/api/rest/iotrouter/rpc/twoway/{urllib.parse.quote(tb_id, safe='-')}",
                        {"method": method, "params": params}, uid, token, duid)
    r = res.get("result")
    if isinstance(r, dict) and isinstance(r.get("result"), dict):
        r = r["result"]
    return r if isinstance(r, dict) else {}


def send_control(uid: str, token: str, duid: str, tb_id: str, params: dict) -> None:
    printer_rpc(uid, token, duid, tb_id, "set", params)


# ------------------------------------------------------------------
# Send a sliced plate to one or more printers (same calls as the Cloud Uploader)
# ------------------------------------------------------------------

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
SLICE_ROOT = os.path.join(tempfile.gettempdir(), "orcaslicer_model")
MAX_FARM = 20


def find_session_gcodes() -> list[str]:
    """Sliced plates Orca wrote for this window today or yesterday, newest first."""
    dirs = []
    now = time.time()
    for day in (now, now - 86400):
        t = time.localtime(day)
        folder = os.path.join(SLICE_ROOT, f"{_DAYS[t.tm_wday]}_{_MONTHS[t.tm_mon - 1]}_{t.tm_mday:02d}")
        try:
            dirs += [os.path.join(folder, n) for n in os.listdir(folder) if os.path.isdir(os.path.join(folder, n))]
        except OSError:
            pass
    if not dirs:
        return []
    dirs.sort(key=os.path.getmtime, reverse=True)
    # Each Orca window has its own session folder "HH_MM_SS#<process id>#N": prefer this window's.
    own_ids = {str(os.getpid())}
    try:
        own_ids.add(str(os.getppid()))
    except Exception:
        pass
    own = [d for d in dirs if len(os.path.basename(d).split("#")) > 1 and os.path.basename(d).split("#")[1] in own_ids]
    for session in own or dirs:
        found = []
        meta = os.path.join(session, "Metadata")
        for folder in (meta, session):
            try:
                for f in os.listdir(folder):
                    full = os.path.join(folder, f)
                    if (".pp." in f or f.endswith(".pp")) and not f.endswith(".txt"):
                        found.append(full)
                    elif f.endswith(".gcode") and f != "dispatch_processed.gcode" and not (folder == session and f.startswith(".")):
                        found.append(full)
            except OSError:
                pass
        if found:
            return sorted(set(found), key=os.path.getmtime, reverse=True)
    return []


def gcode_settings(path: str) -> dict:
    """key = value lines from the end of the G-code (Orca writes its settings there)."""
    out = {}
    try:
        size = os.path.getsize(path)
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            f.seek(max(0, size - 400_000))
            tail = f.read()
        for line in tail.splitlines():
            line = line.strip()
            if line.startswith(";") and "=" in line:
                k, v = line.lstrip(";").split("=", 1)
                out.setdefault(k.strip(), v.strip())
    except OSError:
        pass
    return out


_OBJ_LINE = re.compile(r"^; printing object (.+?) id:\d+ copy \d+\s*$", re.M)
_OBJ_DEFINE = re.compile(r"^EXCLUDE_OBJECT_DEFINE NAME=(\S+?)(?:_id_\d+_copy_\d+)?\s", re.M)


def plate_file_name(cfg: dict, objs: list[str], plate: int | None, machine: bool = True) -> str:
    """The Cloud Uploader's standard name: Cube_29m30s_0.19mm_PLA_Creality_Ender-5_Plus.gcode
    machine=False leaves the sliced-for printer off, so the page can add the ticked printer's own name."""
    first = lambda v: re.split(r"[;,]", str(v or ""))[0].strip().strip('"').strip()
    base = os.path.splitext(objs[0])[0] if objs else f"Plate {plate}" if plate else "Print"
    height = first(cfg.get("layer_height"))
    try:
        height = f"{float(height):.2f}"
    except ValueError:
        pass
    parts = [base, (cfg.get("estimated printing time (normal mode)") or "").replace(" ", ""),
             f"{height}mm" if height else "", first(cfg.get("filament_type")),
             str(cfg.get("printer_model") or cfg.get("printer_settings_id") or "").strip('"').replace(" ", "_")
             if machine else ""]
    return clean_file_name(re.sub("_{2,}", "_", "_".join(p for p in parts if p)))


def describe_plate(path: str) -> dict:
    st = os.stat(path)
    cfg = gcode_settings(path)
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(2_000_000)
    except OSError:
        head = ""
    objs = []
    for n in _OBJ_LINE.findall(head) or [n.replace("_", " ") for n in _OBJ_DEFINE.findall(head)]:
        n = n.strip()
        if n and n not in objs:
            objs.append(n)
    m = re.match(r"^\.\d+\.(\d+)\.gcode$", os.path.basename(path))
    weight = cfg.get("total filament used [g]") or ""
    try:
        weight = f"{float(weight):.1f} g" if weight else ""
    except ValueError:
        weight = ""
    plate = int(m.group(1)) + 1 if m else None
    return {"path": path, "plate": plate, "objects": objs, "file_name": plate_file_name(cfg, objs, plate),
            "file_base": plate_file_name(cfg, objs, plate, machine=False)[:-len(".gcode")],
            "time": (cfg.get("estimated printing time (normal mode)") or "").strip(), "weight": weight,
            "model": cfg.get("printer_model") or "", "preset": cfg.get("printer_settings_id") or "",
            "sliced": int(st.st_mtime), "size": st.st_size}


def list_sliced_plates() -> list[dict]:
    plates = []
    for p in find_session_gcodes():
        try:
            plates.append(describe_plate(p))
        except OSError:
            pass
    return plates


def model_key(name: str) -> str:
    """"Creality K2 Plus" and "K2 Plus" -> "k2plus" so sliced-for and printer models compare."""
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower().replace("creality", ""))


def clean_file_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(name or "")).strip(" .")[:120] or "Workbench print"
    return name if name.lower().endswith(".gcode") else name + ".gcode"


def request_sts_bundle(uid: str, token: str, duid: str, gz_md5: str) -> dict:
    oss_info = (cxy_post_json("/api/cxy/v2/common/getOssInfo", {}, uid, token, duid).get("result") or {}).get("info") or {}
    bucket_info = oss_info.get("file") or {}
    endpoint = str(oss_info.get("endpoint") or "").replace("https://", "").replace("http://", "").strip("/ ")
    bucket = str(bucket_info.get("bucket") or "").strip()
    prefix = str(bucket_info.get("prefixPath") or "model").strip("/")
    if not endpoint or not bucket:
        raise RuntimeError("Creality Cloud didn't say where to upload the file.")
    aliyun = (cxy_post_json("/api/cxy/account/v2/getAliyunInfo", {}, uid, token, duid).get("result") or {}).get("aliyunInfo") or {}
    if not (aliyun.get("accessKeyId") and aliyun.get("secretAccessKey") and aliyun.get("sessionToken")):
        raise RuntimeError("Creality Cloud didn't give an upload key.")
    return {"id": aliyun["accessKeyId"], "secret": aliyun["secretAccessKey"], "sts": aliyun["sessionToken"],
            "endpoint": endpoint, "bucket": bucket, "key": f"{prefix}/slice/{gz_md5.upper()}.gcode.gz",
            "cdn": str(bucket_info.get("cdnHost") or "").strip().rstrip("/")}


def upload_to_oss(b: dict, gz: bytes, file_name: str) -> None:
    """Signed PUT to Creality Cloud's storage, the same request Creality Print and the Uploader make."""
    import unicodedata
    gz_name = file_name + ".gz"
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", gz_name) if not unicodedata.combining(ch))
    ascii_name = plain.encode("ascii", "replace").decode("ascii").replace("?", "_").replace('"', "_")
    disposition = f"attachment;filename=\"{ascii_name}\";filename*=UTF-8''{urllib.parse.quote(gz_name, safe='')}"
    md5 = base64.b64encode(hashlib.md5(gz).digest()).decode("ascii")
    date = email.utils.formatdate(usegmt=True)
    ctype = "application/octet-stream"
    to_sign = f"PUT\n{md5}\n{ctype}\n{date}\nx-oss-security-token:{b['sts']}\n/{b['bucket']}/{b['key']}"
    sig = base64.b64encode(hmac.new(b["secret"].encode(), to_sign.encode(), hashlib.sha1).digest()).decode("ascii")
    raw = {"Date": date, "Content-Type": ctype, "Content-MD5": md5, "Content-Length": str(len(gz)),
           "x-oss-security-token": b["sts"], "Content-Disposition": disposition,
           "Authorization": f"OSS {b['id']}:{sig}", "User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request(f"https://{b['bucket']}.{b['endpoint']}/{b['key']}", data=gz,
                                 headers={_ExactHeaderKey(k): v for k, v in raw.items()}, method="PUT")
    try:
        with urllib.request.urlopen(req, timeout=180):
            pass
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Upload failed (HTTP {exc.code}).") from exc


class FarmCancelled(Exception):
    pass


# parseState values from gcodev2/detail (checked on the real cloud 2026-12-19).
# 0 = not checked yet: 2 seconds to many minutes, at random. 3 = checked, slicer details found.
# 4 = checked, no slicer details found (hand-made G-code): NOT a rejection, the file prints normally.
# 1 and 2 are taken to mean "checking". Anything else is treated as rejected.
CLOUD_CHECK_DONE = (3, 4)
CLOUD_CHECK_PENDING = (None, 0, 1, 2)
CLOUD_CHECK_WAIT_S = 120    # how long to wait for a download link (normally there within a second)


def _cloud_check_reason(r: dict) -> str:
    """Any message Creality Cloud gives with the check result (field names vary, so look for likely ones)."""
    for key, val in r.items():
        k = str(key).lower()
        if val not in (None, "", 0) and isinstance(val, (str, int)) and any(
                w in k for w in ("msg", "reason", "err", "fail")):
            return f"{key}: {val}"
    return ""


def _cloud_reply_for_log(res: dict) -> str:
    """The file check reply without the account's details: people paste this log in public comments."""
    def strip(v):
        if isinstance(v, dict):
            return {k: strip(x) for k, x in v.items()
                    if not str(k).lower().startswith(("author", "user", "uid", "nick", "avatar", "email", "token"))}
        return [strip(x) for x in v] if isinstance(v, list) else v
    return json.dumps(strip(res), ensure_ascii=False, default=str)[:4000]


def wait_cloud_check(uid: str, token: str, duid: str, gcode_id: str, cancel, on_wait,
                     timeout: int = CLOUD_CHECK_WAIT_S) -> None:
    """Wait until the upload has a download link. Like Creality Print, don't wait for the check to finish: it can
    stall for good, and the link works without it. If a printer drops the print, watch_starts says so.
    on_wait(secs, state) keeps the page up to date; a file already rejected stops at once."""
    start = time.time()
    logged, ready_since = False, None
    while time.time() - start < timeout:
        if cancel.is_set():
            raise FarmCancelled()
        try:
            res = cxy_post_json("/api/cxy/v2/gcodev2/detail", {"id": gcode_id}, uid, token, duid)
        except OSError as exc:  # one lost reply isn't a reason to give up
            log(f"[Workbench] Couldn't read the cloud file check: {exc}")
            if cancel.wait(2):
                raise FarmCancelled()
            continue
        r = res.get("result") or {}
        state = r.get("parseState")
        if not logged:
            log(f"[Workbench] Cloud file check reply for gcode {gcode_id}: {_cloud_reply_for_log(res)}")
            logged = True
        if state in CLOUD_CHECK_DONE:
            if r.get("downloadLink"):
                return
            ready_since = ready_since or time.time()
            if time.time() - ready_since > 30:
                log(f"[Workbench] Cloud check ready but no downloadLink: {_cloud_reply_for_log(res)}")
                raise RuntimeError(f"Nothing was started. Creality Cloud says it checked the file (state {state}) but "
                                   "didn't give a download link for the printers. The file is in your Creality "
                                   "Cloud files.")
        elif state not in CLOUD_CHECK_PENDING:
            log(f"[Workbench] Cloud check failed: {_cloud_reply_for_log(res)}")
            reason = _cloud_check_reason(r)
            raise RuntimeError(f"Nothing was started. Creality Cloud didn't accept the file (check state {state}"
                               + (f", {reason}" if reason else "") + "). Please send this message to the plugin "
                               "author, along with the printer profile you sliced with.")
        elif r.get("downloadLink"):
            return
        on_wait(int(time.time() - start), state)
        if cancel.wait(2):
            raise FarmCancelled()
    raise RuntimeError("Nothing was started. Creality Cloud didn't give a download link for the file. "
                       "It's in your Creality Cloud files.")


SAVE_LIMIT = re.compile(r'API error \(1088\)|"code"\s*:\s*1088\b')   # "Take a rest and try it later"
SAVE_RETRY_S = 10           # a second save within about 3 seconds is refused; 10 to 21 seconds later it works
SAVE_RETRY_FOR_S = 120


def save_to_cloud_files(uid: str, token: str, duid: str, file_name: str, key: str, cancel, on_wait) -> dict:
    """Save the uploaded file, waiting when Creality Cloud says files are being saved too quickly.
    Only that refusal is retried: it means nothing was saved, so a retry can't make a second copy."""
    start = time.time()
    while True:
        try:
            return cxy_post_json("/api/cxy/v2/gcode/uploadGcode", {"list": [{"name": file_name, "filekey": key}]},
                                 uid, token, duid)
        except RuntimeError as exc:
            if not SAVE_LIMIT.search(str(exc)):
                raise
            log(f"[Workbench] Creality Cloud asked us to slow down: {str(exc)[:200]}")
            if time.time() - start >= SAVE_RETRY_FOR_S:
                raise RuntimeError("Nothing was started. Creality Cloud is limiting how often files can be saved, and "
                                   "still said no after 2 minutes. Wait a few minutes, then press Print once.") from exc
        on_wait(int(time.time() - start))
        if cancel.wait(SAVE_RETRY_S):
            raise FarmCancelled()


PREPARE_NO_ANSWER_S = 20    # a printer that knows the command answers within seconds
PREPARE_STALLED_S = 300     # Creality Print's own limit without any download progress


def _cfs_slot_count(uid: str, token: str, duid: str, p: dict) -> int:
    """Slots the way Creality Print 7.2 counts them before a print (formatBoxsInfoData): every slot that reports
    a colour, external spool included, even if no filament type is set. Not the same as what's loaded."""
    slots = [s for box in p.get("cfs") or [] for s in box.get("slots") or [] if s.get("colour")]
    if p.get("cfsConnected") and len(slots) > 1:
        return len(slots)
    # The status didn't list them, so ask the printer, as Creality Print does.
    r = printer_rpc(uid, token, duid, p["tbId"], "get", {"cfsList": 1})
    ports = [port for box in r.get("cfsList") or [] for port in (box or {}).get("portList") or []]
    rack = r.get("rackFilament")
    return sum(1 for port in ports + [rack] if isinstance(port, dict) and port.get("filamentsColor"))


def prepare_printers(uid: str, token: str, duid: str, printers: list[dict], link: str, cancel, on_wait):
    """Yield (printer, note) as soon as each printer may be sent the print.
    Creality Print 7.2 has every printer with more than one CFS slot download and read the file first
    (parseGCode, WITHOUT isOnlySend) and only sends the print once it answers state 2. All of them download at
    the same time. Other printers come straight back, and so does one that can't do this (the note says why)."""
    waiting = []
    for p in printers:
        if cancel.is_set():
            raise FarmCancelled()
        try:
            if not link or not p.get("tbId") or not p.get("multicolor") or _cfs_slot_count(uid, token, duid, p) < 2:
                note = "not needed"
            else:
                printer_rpc(uid, token, duid, p["tbId"], "set", {"parseGCode": link})
                waiting.append({"p": p, "moved": None, "progress": None, "answered": False, "errors": 0})
                continue
        except Exception as exc:
            note = f"couldn't ask the printer: {str(exc)[:200]}"
        yield p, note
    while waiting:
        on_wait([(w["p"]["name"], w["progress"]) for w in waiting])
        if cancel.wait(2):
            raise FarmCancelled()
        for w in list(waiting):
            if cancel.is_set():
                raise FarmCancelled()
            note = _prepare_note(uid, token, duid, w, link)
            if note:
                waiting.remove(w)
                yield w["p"], note


def _prepare_note(uid: str, token: str, duid: str, w: dict, link: str) -> str:
    """Ask one downloading printer how far it is. "" = keep waiting."""
    w["moved"] = w["moved"] or time.time()
    try:
        r = printer_rpc(uid, token, duid, w["p"]["tbId"], "get", {"queryParseGCode": link})
        w["errors"] = 0
    except Exception as exc:
        w["errors"] += 1
        return f"the printer stopped answering: {str(exc)[:200]}" if w["errors"] >= 5 else ""
    state, progress = _int(r.get("state"), None), _num(r.get("progress"))
    if state == 2:
        return "ready"
    if state == 3:
        return "the printer couldn't download or read the file"
    w["answered"] = w["answered"] or progress is not None or state is not None
    if progress is not None and progress != w["progress"]:
        w["progress"], w["moved"] = progress, time.time()
    if time.time() - w["moved"] > (PREPARE_STALLED_S if w["answered"] else PREPARE_NO_ANSWER_S):
        return "no progress from the printer" if w["answered"] else "the printer doesn't answer this command"
    return ""


START_WATCH_S = 90          # how long to watch for the printers to start


def printer_live_states(uid: str, token: str, duid: str, dns: list[str]) -> dict:
    """deviceName -> (state, file name). state is None when the printer is offline or doesn't say."""
    poll = cxy_post_json("/api/rest/print/cluster/devices/pollState", {"dnList": list(dns)}, uid, token, duid)
    out = {}
    for d in poll.get("result") or []:
        if not isinstance(d, dict):
            continue
        live = live_values(d)
        gone = _int(d.get("connect"), 1) != 1 or live.get("active") is False or _int(d.get("deviceState"), 0) == -1
        out[str(d.get("deviceName"))] = (None if gone else _int(live.get("state"), None),
                                         str(live.get("printFileName") or live.get("filename") or ""))
    return out


def is_our_print(now: tuple, before: tuple, file_name: str) -> bool:
    """Is the printer's (state, file name) our print, given what it reported just before we sent it?
    Complete (2) counts too: a short print can be over before we look. But not if the printer couldn't be read
    before: then it could be an older print of the same file.
    Names are compared the way CrealityBridge saves them, with spaces and symbols as "_"."""
    saved = lambda f: re.sub(r"[^\w.\-]", "_", f.strip()).lstrip(".")
    stem = saved(os.path.splitext(file_name)[0])
    names = lambda f: bool(f) and stem in saved(urllib.parse.unquote(f))
    (state, current), (old_state, old_current) = now, before
    if state in (1, 5):
        if old_state in (1, 5) and names(old_current):
            return False  # it was already printing this before we sent it
        return names(current) or (not current and old_state not in (None, 1, 5))
    return state == 2 and old_state is not None and names(current) and not names(old_current)


def send_print(payload: dict, uid: str, token: str, duid: str) -> bool:
    """Send one print, once. True = the cloud took it. False = no clear answer: it may have been taken, so
    never send it again. Raises RuntimeError when the cloud clearly refused it."""
    try:
        cxy_post_json("/api/rest/print/cluster/addSingleTask", payload, uid, token, duid)
        return True
    except Exception as exc:
        if isinstance(exc, RuntimeError) and not str(exc).startswith("HTTP 5"):
            raise
        log(f"[Workbench] No clear reply to the print command: {type(exc).__name__}: {str(exc)[:200]}")
        return False


def watch_starts(uid: str, token: str, duid: str, sent: dict, file_name: str, cancel, on_wait, on_start) -> dict:
    """Watch the printers we sent to. sent: deviceName -> (state, file name) just before its print was sent.
    Returns the ones that weren't seen starting: deviceName -> last state read (None = can't tell)."""
    start, left = time.time(), {dn: None for dn in sent}
    while left and time.time() - start < START_WATCH_S and not cancel.is_set():
        try:
            states = printer_live_states(uid, token, duid, list(left))
        except Exception as exc:
            log(f"[Workbench] Couldn't read printer status: {str(exc)[:200]}")
            states = {}
        for dn in list(left):
            now = states.get(dn, (None, ""))
            left[dn] = now[0]
            if is_our_print(now, sent[dn], file_name):
                del left[dn]
                on_start(dn)
        if left:
            on_wait(int(time.time() - start))
            cancel.wait(3)
    return left


def gcode_filaments(cfg: dict, path: str) -> list[dict]:
    """Filaments the plate actually uses: [{index, type, color}]."""
    split = lambda v: [x.strip().strip('"') for x in re.split(r"[;,]", str(v or "")) if x.strip()]
    colours = split(cfg.get("filament_colour") or cfg.get("extruder_colour"))
    types = split(cfg.get("filament_type"))
    used = [float(x) for x in re.findall(r"[0-9.]+", cfg.get("filament used [g]") or cfg.get("filament used [mm]") or "")]
    out = []
    for i in range(max(len(colours), len(types))):
        if used and (i >= len(used) or used[i] <= 0):
            continue
        c = colours[i].lstrip("#") if i < len(colours) else "FFFFFF"
        out.append({"index": i, "type": types[i] if i < len(types) else "", "color": "#" + c[-6:].upper()})
    return out


def gcode_tool_id(index: int) -> str:
    """The G-code's tool number the way Creality Print writes it: T0 -> "T1A", T1 -> "T1B", T4 -> "T2A".
    It looks like a CFS slot but isn't one: it says which filament of the file is meant."""
    return f"T{index // 4 + 1}{'ABCD'[index % 4]}"


def auto_cfs(filaments: list[dict], cfs: list[dict]) -> list[dict]:
    """Pick a CFS slot for each filament: same material first, then the closest colour (like the Uploader).
    Entries are what Creality Print 7.2 sends: cId is the CFS slot to print from, filamentId is the G-code tool it
    replaces, and type and colour are the slicer filament's."""
    slots = [s for bx in cfs for s in bx.get("slots") or [] if s.get("loaded") and s.get("type")]
    if not filaments or not slots:
        return []

    def rgb(h):
        try:
            return tuple(int(str(h)[i:i + 2], 16) for i in (1, 3, 5))
        except Exception:
            return (128, 128, 128)

    def dist(a, b):
        (r1, g1, b1), (r2, g2, b2) = rgb(a), rgb(b)
        rm = (r1 + r2) / 2
        return ((2 + rm / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + (2 + (255 - rm) / 256) * (b1 - b2) ** 2) ** 0.5

    out = []
    for f in filaments:
        same = [s for s in slots if s["type"].upper() == f["type"].upper()] or slots
        s = min(same, key=lambda s: dist(f["color"], s.get("colour") or "#808080"))
        slot = "T" + s["label"]  # "1A" -> "T1A"
        out.append({"cId": slot, "filamentId": gcode_tool_id(f["index"]), "filamentType": f["type"] or s["type"],
                    "filamentsColor": "#FF" + str(f["color"] or "#FFFFFF").lstrip("#")[-6:].upper(),
                    "_text": f"{f['type'] or 'filament'} → {s['label']}"})
    return out


PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Creality Cloud Workbench</title>
<style>
/* rl: no-look */
/* Colours come from the shared theme block (_shared/theme.css) at the end of this style.
   Workbench keeps its own purple design; html:root outranks the shared :root. */
html:root{
  --rl-accent:#a855f7; --rl-accent-2:#c084fc; --rl-accent-text:#e9d5ff;
  --wb-on-accent:#160a22; --wb-title:linear-gradient(90deg,#d8b4fe,#a855f7);
  --wb-ok:#22c55e; --wb-warn:#f59e0b; --wb-danger:#ef5350; --wb-info:#38bdf8;
  --wb-ok-text:#86efac; --wb-bad-text:#fca5a5; --wb-warn-text:#fde68a; --wb-danger-text:#fecaca; --wb-soft-text:#c4b5fd;
}
html:root[data-orca-theme="light"]{
  --rl-accent:#7e22ce; --rl-accent-2:#9333ea; --rl-accent-text:#6b21a8;
  --wb-on-accent:#ffffff; --wb-title:linear-gradient(90deg,#7e22ce,#6b21a8);
  --wb-ok:#15803d; --wb-warn:#b45309; --wb-danger:#c62828; --wb-info:#0369a1;
  --wb-ok-text:#166534; --wb-bad-text:#b91c1c; --wb-warn-text:#92400e; --wb-danger-text:#991b1b; --wb-soft-text:#6d28d9;
}
:root{
  --bg: var(--rl-field);
  --panel: var(--rl-panel);
  --card: var(--rl-card);
  --border: var(--rl-border);
  --fg: var(--rl-fg);
  --muted: var(--rl-muted);
  --accent: var(--rl-accent);
  --accent-2: var(--rl-accent-2);
  --accent-fg: var(--wb-on-accent);
  --ok: var(--wb-ok);
  --warn: var(--wb-warn);
  --danger: var(--wb-danger);
  --info: var(--wb-info);
}
*{box-sizing:border-box;}
html,body{margin:0;height:100%;background:var(--rl-canvas);color:var(--fg);font:13.5px/1.45 var(--rl-font);}
button{font:inherit;}
.app{display:flex;flex-direction:column;height:100vh;overflow:hidden;}

.topbar{display:flex;align-items:center;gap:14px;padding:12px 18px;background:var(--panel);border-bottom:1px solid var(--border);
  box-shadow:0 1px 0 color-mix(in srgb,var(--rl-accent) 35%,transparent),0 6px 18px -10px color-mix(in srgb,var(--rl-accent) 55%,transparent);flex-shrink:0;}
.brand{display:flex;align-items:center;gap:9px;font-weight:800;font-size:15px;white-space:nowrap;
  background:var(--wb-title);-webkit-background-clip:text;background-clip:text;color:transparent;}
.unoff{font-size:10.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--wb-warn-text);border:1px solid color-mix(in srgb,var(--wb-warn) 50%,transparent);background:color-mix(in srgb,var(--wb-warn) 12%,transparent);border-radius:999px;padding:2px 8px;margin-left:-6px;white-space:nowrap;cursor:help;}
.brand-dot{width:10px;height:10px;border-radius:50%;background:var(--accent);box-shadow:0 0 10px var(--accent);}
.tabs{display:flex;gap:6px;}
.pill{background:var(--card);border:1px solid var(--border);color:var(--muted);border-radius:999px;padding:6px 14px;cursor:pointer;font-size:12.5px;font-weight:600;}
.pill:hover{color:var(--fg);}
.pill.active{background:linear-gradient(135deg,color-mix(in srgb,var(--rl-accent) 28%,transparent),color-mix(in srgb,var(--rl-accent-2) 14%,transparent));border-color:var(--accent);color:var(--rl-accent-text);}
.spacer{flex:1;}
.updated{font-size:12px;color:var(--muted);white-space:nowrap;}
.icon-btn{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:999px;padding:6px 12px;cursor:pointer;font-size:12.5px;font-weight:600;}
.icon-btn:hover{border-color:var(--accent);}
.auth-btn{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:999px;padding:6px 14px;cursor:pointer;font-size:12.5px;font-weight:600;display:flex;align-items:center;gap:6px;white-space:nowrap;}
.auth-btn.signed-in{border-color:var(--accent);color:var(--rl-accent-text);padding:4px 12px 4px 6px;}
.auth-avatar{width:22px;height:22px;border-radius:50%;object-fit:cover;background:var(--accent);color:var(--accent-fg);display:inline-flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;}

.content{flex:1;overflow-y:auto;padding:18px 20px;}
.summary{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px;}
.chip{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:8px 14px;cursor:pointer;display:flex;gap:8px;align-items:baseline;color:var(--muted);font-size:12.5px;font-weight:600;}
.chip b{font-size:18px;color:var(--fg);}
.chip.active{border-color:var(--accent);background:color-mix(in srgb,var(--rl-accent) 12%,transparent);color:var(--rl-accent-text);}
.note{color:var(--muted);font-size:12.5px;margin:-4px 0 14px;}

.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));grid-auto-rows:1fr;gap:14px;align-items:stretch;}
.card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:12px 14px;cursor:pointer;display:flex;flex-direction:column;gap:10px;transition:transform .12s,border-color .12s,box-shadow .12s;}
.card:hover{transform:translateY(-2px);border-color:var(--accent);box-shadow:0 8px 22px -12px color-mix(in srgb,var(--rl-accent) 70%,transparent);}
.card.offline{opacity:.55;}
.card-head{display:flex;gap:12px;align-items:center;}
.pimg{width:54px;height:54px;border-radius:10px;background:var(--rl-well);object-fit:contain;flex-shrink:0;}
.pname{font-weight:700;font-size:14.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pmodel{font-size:12px;color:var(--muted);}
.badge{margin-left:auto;align-self:flex-start;border-radius:999px;padding:3px 10px;font-size:11.5px;font-weight:700;white-space:nowrap;border:1px solid transparent;}
.b-Printing{background:color-mix(in srgb,var(--wb-info) 15%,transparent);color:var(--info);border-color:color-mix(in srgb,var(--wb-info) 40%,transparent);}
.b-Paused{background:color-mix(in srgb,var(--wb-warn) 15%,transparent);color:var(--warn);border-color:color-mix(in srgb,var(--wb-warn) 40%,transparent);}
.b-Error{background:color-mix(in srgb,var(--wb-danger) 15%,transparent);color:var(--danger);border-color:color-mix(in srgb,var(--wb-danger) 45%,transparent);}
.b-Complete{background:color-mix(in srgb,var(--wb-ok) 15%,transparent);color:var(--ok);border-color:color-mix(in srgb,var(--wb-ok) 40%,transparent);}
.b-Idle{background:color-mix(in srgb,var(--wb-ok) 10%,transparent);color:var(--wb-ok-text);border-color:color-mix(in srgb,var(--wb-ok) 30%,transparent);}
.b-Cancelled{background:color-mix(in srgb,var(--rl-muted) 15%,transparent);color:var(--muted);border-color:var(--border);}
.b-Offline{background:transparent;color:var(--muted);border-color:var(--border);}
.temps{display:flex;gap:14px;font-size:12.5px;color:var(--muted);}
.temps b{color:var(--fg);font-weight:600;}
.job{font-size:12.5px;}
.job .file{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600;}
.bar{height:7px;background:var(--rl-well);border-radius:999px;overflow:hidden;margin:6px 0 4px;}
.bar i{display:block;height:100%;background:linear-gradient(90deg,#7e22ce,var(--rl-accent-2));border-radius:999px;}
.job .meta{display:flex;justify-content:space-between;color:var(--muted);font-size:12px;}
.swatches{display:flex;gap:8px;flex-wrap:wrap;align-items:center;}
.swbox{display:inline-flex;gap:3px;}
.sw{width:18px;height:18px;border-radius:5px;border:1px solid var(--rl-border-strong);background:var(--rl-well);}
.sw.empty{background:repeating-linear-gradient(45deg,var(--rl-well),var(--rl-well) 3px,var(--rl-hover) 3px,var(--rl-hover) 6px);}
.small{font-size:12px;color:var(--muted);}

.empty-state{text-align:center;color:var(--muted);padding:60px 20px;}
.empty-state h3{color:var(--fg);margin:0 0 6px;}
.btn{background:linear-gradient(135deg,#9333ea,#7e22ce);color:#fff;border:0;border-radius:8px;padding:8px 16px;font-weight:700;cursor:pointer;}
.btn:hover{filter:brightness(1.12);}
.btn.secondary{background:var(--card);border:1px solid var(--border);color:var(--fg);}
.btn:disabled{opacity:.5;cursor:not-allowed;}
.error-line{color:var(--danger);font-size:12.5px;margin-bottom:10px;}

.hist{display:flex;flex-direction:column;gap:8px;max-width:980px;}
.hrow{display:flex;gap:12px;align-items:center;background:var(--card);border:1px solid var(--border);border-radius:10px;padding:8px 12px;}
.hrow img{width:52px;height:52px;border-radius:8px;object-fit:cover;background:var(--rl-well);flex-shrink:0;}
.hmain{flex:1;min-width:0;}
.hname{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hsub{font-size:12px;color:var(--muted);}
.more{margin:14px 0;}

.backdrop{position:fixed;inset:0;background:var(--rl-overlay);display:none;align-items:center;justify-content:center;z-index:50;padding:20px;}
.backdrop.open{display:flex;}
.modal{background:var(--panel);border:1px solid var(--border);border-radius:14px;width:100%;max-width:760px;max-height:88vh;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 20px 50px var(--rl-shadow);}
.modal.narrow{max-width:440px;}
.mhead{display:flex;align-items:center;gap:12px;padding:14px 18px;border-bottom:1px solid var(--border);}
.mhead h3{margin:0;font-size:16px;}
.close{margin-left:auto;background:transparent;border:0;color:var(--muted);font-size:22px;cursor:pointer;line-height:1;}
.mbody{padding:16px 18px;overflow-y:auto;}
.section{margin-bottom:18px;}
.section h4{margin:0 0 8px;font-size:12px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);}
.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:8px;}
.kv div{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:7px 10px;}
.kv span{display:block;font-size:11px;color:var(--muted);}
.kv b{font-weight:600;}
.box{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin-bottom:8px;}
.box-head{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin-bottom:8px;}
.slots{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;}
.slot{display:flex;gap:8px;align-items:center;font-size:12px;}
.slot .sw{width:24px;height:24px;flex-shrink:0;}
.files{width:100%;border-collapse:collapse;font-size:12.5px;}
.files td{padding:6px 8px;border-top:1px solid var(--border);}
.files td:last-child{width:1%;white-space:nowrap;text-align:right;}
.send{max-width:980px;}
.send .panel{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px 16px;margin-bottom:14px;}
.send h4{margin:0 0 10px;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);}
.send select,.send input[type=text]{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);padding:8px 10px;font:inherit;}
.send select:focus,.send input[type=text]:focus{outline:none;border-color:var(--accent);}
.plateinfo{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;}
.prow{display:grid;grid-template-columns:26px 44px 1fr auto;gap:10px;align-items:center;padding:8px 6px;border-top:1px solid var(--border);}
.prow:first-of-type{border-top:0;}
.prow img{width:40px;height:40px;border-radius:8px;object-fit:contain;background:var(--rl-well);}
.prow.dis{opacity:.45;}
.prow input{width:17px;height:17px;accent-color:var(--rl-accent);}
.prow .why{font-size:11.5px;color:var(--muted);}
.prow .mm{font-size:11.5px;color:var(--wb-warn-text);max-width:340px;text-align:right;}
.sendbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;}
.flog{margin-top:12px;font-size:12.5px;display:flex;flex-direction:column;gap:4px;}
.flog .ok{color:var(--wb-ok-text);} .flog .bad{color:var(--wb-bad-text);} .flog .warn{color:var(--wb-warn-text);}
.files td:nth-child(2),.files td:nth-child(3){color:var(--muted);white-space:nowrap;text-align:right;}
.field{display:flex;flex-direction:column;gap:4px;margin-bottom:10px;}
.field input{background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);padding:8px 10px;font:inherit;}
.field input:focus{outline:none;border-color:var(--accent);}
.or{text-align:center;color:var(--muted);font-size:12px;margin:12px 0;}
.wait{display:none;gap:8px;flex-direction:column;margin-top:10px;}
.wait input{background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--muted);padding:6px 8px;font-size:11.5px;}
.status{font-size:12.5px;color:var(--muted);margin-top:10px;min-height:18px;}
.grid.controls{grid-template-columns:repeat(auto-fill,minmax(350px,1fr));}
.chip.ctl-toggle{margin-left:8px;}
.chip.ctl-toggle.active{background:linear-gradient(135deg,color-mix(in srgb,var(--rl-accent) 32%,transparent),color-mix(in srgb,var(--rl-accent-2) 16%,transparent));}
.ctl{border-top:1px solid var(--border);padding-top:10px;display:flex;flex-direction:column;gap:8px;cursor:default;}
.card > .ctl{margin-top:auto;}
.reads{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;}
.read{background:var(--rl-field);border:1px solid var(--border);border-radius:999px;padding:4px 12px;font-size:12px;color:var(--muted);white-space:nowrap;}
.read b{color:var(--fg);font-weight:600;margin-left:4px;}
.crow{display:flex;gap:6px;align-items:center;flex-wrap:wrap;}
.cspacer{flex:1;}
.clabel{font-size:11.5px;color:var(--muted);min-width:42px;}
.cb{background:var(--rl-field);border:1px solid var(--border);color:var(--fg);border-radius:7px;padding:5px 10px;cursor:pointer;font-size:12.5px;font-weight:600;line-height:1.2;}
.cb:hover:not(:disabled){border-color:var(--accent);background:color-mix(in srgb,var(--rl-accent) 12%,transparent);}
.cb:active:not(:disabled){transform:translateY(1px);}
.cb:disabled{opacity:.35;cursor:not-allowed;}
.cb.danger{background:color-mix(in srgb,var(--wb-danger) 18%,transparent);border-color:var(--danger);color:var(--wb-danger-text);}
.cb.sel{background:color-mix(in srgb,var(--rl-accent) 25%,transparent);border-color:var(--accent);color:var(--rl-accent-text);}
.jogwrap{display:flex;gap:14px;align-items:center;flex-wrap:wrap;}
.pad{display:grid;grid-template-columns:repeat(3,38px);grid-template-rows:repeat(3,32px);gap:4px;}
.pad .cb,.zcol .cb{padding:0;display:flex;align-items:center;justify-content:center;}
.pad .mid{display:flex;align-items:center;justify-content:center;font-size:10.5px;color:var(--muted);}
.zcol{display:grid;grid-template-rows:repeat(2,32px);gap:4px;width:46px;}
.steps{display:flex;flex-direction:column;gap:4px;}
.steps .row{display:flex;gap:4px;}
.cmsg{font-size:12px;color:var(--muted);min-height:16px;}
.cmsg.bad{color:var(--danger);}
.cmsg.good{color:var(--wb-soft-text);}
.tune2{display:flex;flex-direction:column;background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;}
.trow{display:grid;grid-template-columns:96px 190px 1fr;gap:12px;align-items:center;padding:9px 12px;}
.trow + .trow{border-top:1px solid var(--border);}
.tl{font-weight:600;font-size:12.5px;}
.tin{display:flex;align-items:center;gap:6px;}
.tin .box{display:flex;align-items:center;background:var(--bg);border:1px solid var(--border);border-radius:7px;padding:0 8px;height:28px;}
.tin .box:focus-within{border-color:var(--accent);}
.tin input[type=number]{width:46px;background:transparent;border:0;color:var(--fg);font:inherit;outline:none;-moz-appearance:textfield;}
.tin input[type=number]::-webkit-inner-spin-button{display:none;}
.tin .unit{font-size:11.5px;color:var(--muted);}
.tin input[type=range]{width:96px;accent-color:var(--rl-accent);}
.tin .rv{font-size:12px;width:34px;text-align:right;color:var(--fg);}
.presets{display:flex;gap:5px;flex-wrap:wrap;align-items:center;}
.presets .cb{padding:4px 9px;font-size:12px;}
.presets .cb.off{color:var(--wb-bad-text);}
.mrow{display:flex;gap:6px;flex-wrap:wrap;align-items:center;}
.cb.mac{border-color:color-mix(in srgb,var(--rl-accent) 45%,transparent);}
.cb.armed{background:color-mix(in srgb,var(--wb-warn) 20%,transparent);border-color:var(--warn);color:var(--wb-warn-text);}
.gbox textarea,.madd textarea,.madd input,.madd select{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);padding:7px 9px;font:12.5px/1.4 ui-monospace,Consolas,monospace;}
.madd input,.madd select{font:inherit;}
.gbox textarea:focus,.madd textarea:focus,.madd input:focus{outline:none;border-color:var(--accent);}
.gbox .crow{margin-top:6px;}
.recent{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;}
.recent .cb{font:11.5px ui-monospace,Consolas,monospace;max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.mlist{display:flex;flex-direction:column;gap:6px;margin-bottom:10px;}
.mitem{display:flex;gap:10px;align-items:center;background:var(--card);border:1px solid var(--border);border-radius:8px;padding:7px 10px;}
.mitem .mt{flex:1;min-width:0;}
.mitem code{display:block;font-size:11.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.mitem .scope{font-size:11px;color:var(--muted);white-space:nowrap;}
.madd{display:grid;grid-template-columns:1fr 1fr;gap:8px;}
.madd .full{grid-column:1/-1;}
.foot{font-size:11.5px;color:var(--muted);text-align:center;padding:14px 0 4px;}
@media (forced-colors:active){
  .bar{border:1px solid CanvasText;}
  .bar i{forced-color-adjust:none;background:Highlight;}
}
/* ==== 3D RoyaL Lab theme: start (copied from _shared/theme.css by apply_theme.py; edit it there) ==== */
/* Follows OrcaSlicer's light / dark theme and Windows contrast themes.
   Orca injects --orca-bg/fg/muted/border/accent/accent-fg/font and sets
   <html data-orca-theme="dark|light">, and updates both live when the theme changes.
   Plugins use only the --rl-* names below, never fixed colours. */
:root{
  color-scheme:dark;
  --rl-bg:var(--orca-bg,#16181c);
  --rl-fg:var(--orca-fg,#eef1f4);
  --rl-muted:var(--orca-muted,#98a1ad);
  --rl-font:var(--orca-font,system-ui,-apple-system,"Segoe UI",sans-serif);
  /* surfaces (dark fallbacks; mixed from Orca's colours below when supported) */
  --rl-canvas:#16181c; --rl-panel:#1c2025; --rl-card:#23282f; --rl-card2:#2b3139; --rl-hover:#2f353e;
  --rl-field:#16181c; --rl-well:#111418; --rl-faint:#3b434d;
  --rl-border:#343942; --rl-border-strong:#4a525e; --rl-scroll:#3a414c;
  /* brand + status */
  --rl-accent:#19b3a3; --rl-accent-2:#64d8cb; --rl-accent-text:#4fd1c1;
  --rl-accent-soft:rgba(25,179,163,.18); --rl-accent-glow:rgba(25,179,163,.22);
  --rl-on-accent:#04110a;
  --rl-grad:linear-gradient(135deg,#19b3a3,#64d8cb);
  --rl-grad-text:linear-gradient(90deg,#19b3a3,#64d8cb);
  --rl-halo:rgba(25,179,163,.13);
  --rl-sheen:rgba(255,255,255,.035);
  --rl-danger:#ff7b72; --rl-warn:#f0b429; --rl-ok:#37c871; --rl-info:#8ec5ff;
  --rl-shadow:rgba(0,0,0,.35); --rl-overlay:rgba(0,0,0,.55);
}
@supports (color:color-mix(in srgb,red,blue)){
  :root{
    --rl-canvas:var(--rl-bg);
    --rl-field:var(--rl-bg);
    --rl-panel:color-mix(in srgb,var(--rl-bg) 95%,var(--rl-fg));
    --rl-card:color-mix(in srgb,var(--rl-bg) 91%,var(--rl-fg));
    --rl-card2:color-mix(in srgb,var(--rl-bg) 87%,var(--rl-fg));
    --rl-hover:color-mix(in srgb,var(--rl-bg) 84%,var(--rl-fg));
    --rl-well:color-mix(in srgb,var(--rl-bg) 72%,#000);
    --rl-faint:color-mix(in srgb,var(--rl-bg) 78%,var(--rl-fg));
    --rl-border:color-mix(in srgb,var(--rl-bg) 80%,var(--rl-fg));
    --rl-border-strong:color-mix(in srgb,var(--rl-bg) 66%,var(--rl-fg));
    --rl-scroll:color-mix(in srgb,var(--rl-bg) 76%,var(--rl-fg));
  }
}
:root[data-orca-theme="light"]{
  color-scheme:light;
  --rl-bg:var(--orca-bg,#ffffff);
  --rl-fg:var(--orca-fg,#262e30);
  --rl-muted:var(--orca-muted,#5f6b76);
  --rl-canvas:#f3f4f6; --rl-panel:#ffffff; --rl-card:#ffffff; --rl-card2:#f6f7f9; --rl-hover:#eef0f3;
  --rl-field:#ffffff; --rl-well:#eef0f3; --rl-faint:#b9c0c8;
  --rl-border:#d5d9de; --rl-border-strong:#aab2bc; --rl-scroll:#c3c9d0;
  --rl-accent:#00796b; --rl-accent-2:#00a392; --rl-accent-text:#00695c;
  --rl-accent-soft:rgba(0,137,123,.12); --rl-accent-glow:rgba(0,137,123,.20);
  --rl-on-accent:#ffffff;
  --rl-grad:linear-gradient(135deg,#00695c,#00796b);
  --rl-grad-text:linear-gradient(90deg,#00796b,#00a392);
  --rl-halo:rgba(0,137,123,.08);
  --rl-sheen:rgba(255,255,255,0);
  --rl-danger:#b42318; --rl-warn:#a15c00; --rl-ok:#137333; --rl-info:#2563aa;
  --rl-shadow:rgba(16,24,40,.10); --rl-overlay:rgba(16,24,40,.40);
}
@supports (color:color-mix(in srgb,red,blue)){
  :root[data-orca-theme="light"]{
    --rl-canvas:color-mix(in srgb,var(--rl-bg) 96%,var(--rl-fg));
    --rl-panel:var(--rl-bg);
    --rl-card:var(--rl-bg);
    --rl-field:var(--rl-bg);
    --rl-card2:color-mix(in srgb,var(--rl-bg) 96%,var(--rl-fg));
    --rl-hover:color-mix(in srgb,var(--rl-bg) 93%,var(--rl-fg));
    --rl-well:color-mix(in srgb,var(--rl-bg) 94%,var(--rl-fg));
    --rl-faint:color-mix(in srgb,var(--rl-bg) 70%,var(--rl-fg));
    --rl-border:color-mix(in srgb,var(--rl-bg) 82%,var(--rl-fg));
    --rl-border-strong:color-mix(in srgb,var(--rl-bg) 62%,var(--rl-fg));
    --rl-scroll:color-mix(in srgb,var(--rl-bg) 74%,var(--rl-fg));
  }
}
/* "Increase contrast" without a full contrast theme: stronger lines and grey text */
@media (prefers-contrast:more){
  :root{--rl-border:var(--rl-border-strong);}
  @supports (color:color-mix(in srgb,red,blue)){
    :root{--rl-muted:color-mix(in srgb,var(--orca-muted,#98a1ad) 40%,var(--rl-fg));}
  }
}

/* ---- always on: scrollbars and keyboard focus ---- */
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-track{background:transparent}::-webkit-scrollbar-thumb{background:var(--rl-scroll);border-radius:8px}::-webkit-scrollbar-thumb:hover{background:var(--rl-accent)}
:focus-visible{outline:2px solid var(--rl-accent);outline-offset:1px;}


/* ---- Windows contrast themes ----
   The browser swaps every colour for the user's contrast colours. Undo the effects that
   would hide things (gradient text, background-only selection) and mark state with
   system colours, which are kept as written. */
@media (forced-colors:active){
  html,body{background:Canvas !important;}
  .topbar,.top{background:Canvas !important;border-image:none !important;border-bottom:1px solid CanvasText !important;box-shadow:none;}
  .brand .bt{background:none;-webkit-background-clip:border-box;background-clip:border-box;color:CanvasText;}
  .btn-primary,.primary-btn,.btn.primary,.search-wrap button{background:ButtonFace !important;color:ButtonText !important;border:2px solid ButtonText !important;box-shadow:none;}
  button:disabled,.btn:disabled{color:GrayText !important;border-color:GrayText !important;}
  /* Only controls (buttons, links, list rows, tabs...): pages and panels shown with .on/.active stay
     normal. Add class rl-sel to any other element whose selected state should show.
     :root lifts these above the look rules (.chip.on etc.). forced-color-adjust:none stops the
     browser drawing a Canvas box behind the HighlightText; every colour set here is a system one. */
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]){forced-color-adjust:none;background:Highlight !important;color:HighlightText !important;border-color:Highlight !important;box-shadow:none !important;}
  .sel{outline:3px solid Highlight !important;outline-offset:-1px;border-color:Highlight !important;box-shadow:none !important;}
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]) *:not(input,select,textarea,option){forced-color-adjust:none;color:HighlightText !important;}
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]) :is(input,select,textarea){forced-color-adjust:auto;}
  /* Colour data (filament swatches, colour pickers) keeps its real colour. Give such elements
     class "sw" or "swatch" (or a data-colour attribute). */
  .sw,.swatch,[data-colour]{forced-color-adjust:none;border:1px solid CanvasText !important;}
  .card:hover,.model-card:hover,.lib-card:hover{border-color:Highlight !important;box-shadow:none;}
  input:focus,select:focus,textarea:focus,.search:focus-within,.search-wrap:focus-within,:focus-visible{outline:2px solid Highlight !important;outline-offset:1px;box-shadow:none !important;}
  ::-webkit-scrollbar-thumb{background:CanvasText}
}
/* ==== 3D RoyaL Lab theme: end ==== */
</style>
</head>
<body>
<div class="app">
  <div class="topbar">
    <div class="brand"><span class="brand-dot"></span>Creality Cloud Workbench</div><span class="unoff" title="Made by JaCaL. Not made by, or affiliated with, Creality.">Unofficial</span><span class="small" id="ver"></span>
    <div class="tabs">
      <button class="pill active" data-tab="printers">🖨 Printers</button>
      <button class="pill" data-tab="send">📤 Send</button>
      <button class="pill" data-tab="history">🕘 History</button>
    </div>
    <div class="spacer"></div>
    <span class="updated" id="updated"></span>
    <button class="icon-btn" id="refreshBtn" title="Refresh now">⟳ Refresh</button>
    <button class="auth-btn" id="authBtn">Sign In</button>
  </div>

  <div class="content" id="content">
    <div id="printersView">
      <div class="error-line" id="printersError" style="display:none"></div>
      <div class="summary" id="summary"></div>
      <div class="grid" id="grid"></div>
    </div>
    <div id="sendView" class="send" style="display:none">
      <div class="panel">
        <h4>1 · Sliced plate</h4>
        <div class="sendbar"><select id="plateSel" style="flex:1"></select><button class="cb" id="platesBtn">⟳ Find plates</button></div>
        <div class="plateinfo" id="plateInfo"></div>
        <div class="small" style="margin-top:8px">Slice in OrcaSlicer first. Workbench sends the G-code Orca made. If you use post-processing plugins, send with Cloud Uploader instead.</div>
      </div>
      <div class="panel">
        <h4>2 · Printers</h4>
        <div class="sendbar" style="margin-bottom:6px"><button class="cb" id="farmAll">Tick every ready match</button><button class="cb" id="farmNone">Clear</button><span class="small">Only online, ready printers can be ticked. "Tick every ready match" picks the ones whose model matches the plate.</span></div>
        <div id="farmList"></div>
      </div>
      <div class="panel">
        <h4>3 · Print</h4>
        <div class="field" style="margin-bottom:10px"><label class="small" for="farmName">File name</label><input type="text" id="farmName"></div>
        <div class="sendbar"><button class="btn" id="farmGo" disabled>Print</button><button class="btn secondary" id="farmCancel" style="display:none">Cancel</button><span class="small" id="farmStatus"></span></div>
        <div class="flog" id="farmLog"></div>
      </div>
    </div>
    <div id="historyView" style="display:none">
      <div class="error-line" id="historyError" style="display:none"></div>
      <div class="hist" id="hist"></div>
      <div class="more"><button class="btn secondary" id="moreBtn" style="display:none">Load more</button></div>
    </div>
    <div class="foot">Controls go to the printer through Creality Cloud, the same way Creality's app sends them. Unofficial, not affiliated with Creality.</div>
  </div>
</div>

<div class="backdrop" id="detailBackdrop">
  <div class="modal">
    <div class="mhead"><img class="pimg" id="dImg" alt=""><div><h3 id="dName"></h3><div class="pmodel" id="dModel"></div></div>
      <span class="badge" id="dBadge" style="margin-left:12px"></span><button class="close" data-close>×</button></div>
    <div class="mbody" id="dBody"><div id="dStatus"></div><div id="dCtl"></div><div id="dTune"></div><div id="dMacro"></div><div id="dRest"></div></div>
  </div>
</div>

<div class="backdrop" id="loginBackdrop">
  <div class="modal narrow">
    <div class="mhead"><h3>Creality Cloud account</h3><button class="close" data-close>×</button></div>
    <div class="mbody">
      <div id="signedOutBox">
        <button class="btn" id="browserLoginBtn" style="width:100%">Sign in with Google, Apple, Facebook, X or email</button>
        <div class="wait" id="browserLoginWait">
          <div class="small">Waiting for you to finish signing in in your web browser… If it didn't open, copy this link into it:</div>
          <input id="browserLoginUrl" readonly onclick="this.select()">
          <button class="btn secondary" id="browserLoginCancel">Cancel</button>
        </div>
        <div class="or">or with your Creality password</div>
        <div class="field"><label class="small" for="email">Email</label><input id="email" type="email" autocomplete="username"></div>
        <div class="field"><label class="small" for="password">Password</label><input id="password" type="password" autocomplete="current-password"></div>
        <button class="btn secondary" id="emailLoginBtn" style="width:100%">Sign in</button>
      </div>
      <div id="signedInBox" style="display:none">
        <p id="signedInText" style="margin-top:0"></p>
        <button class="btn secondary" id="logoutBtn">Sign out</button>
      </div>
      <div class="status" id="loginStatus"></div>
    </div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
const S = {signedIn:false, tab:"printers", printers:[], filter:"All", hist:[], histPage:1, timer:null, openDn:null, at:0,
  control:false, step:10, msg:{}, msgOk:{}, confirm:{}, tuneFor:null, macros:[], recent:{}, macroFor:null,
  plates:[], plateIdx:0, farmSel:{}, farmBusy:false, farmArmed:false, nameEdited:false};
const POLL_MS = 5000;

function esc(s){return String(s ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function dur(sec){sec=Math.max(0,Math.round(sec||0)); const h=Math.floor(sec/3600), m=Math.floor(sec%3600/60); return h?`${h}h ${m}m`:`${m}m`;}
function temp(v,t){if(v==null) return "–"; let s=`${Math.round(v)}°`; if(t) s+=` / ${Math.round(t)}°`; return s;}
function size(b){if(!b) return ""; const u=["B","KB","MB","GB"]; let i=0; while(b>=1024&&i<3){b/=1024;i++;} return `${b.toFixed(i?1:0)} ${u[i]}`;}
function when(ts){if(!ts) return ""; if(ts>1e12) ts=Math.round(ts/1000); return new Date(ts*1000).toLocaleString([], {dateStyle:"medium", timeStyle:"short"});}

function renderAuth(signedIn, nick, avatar){
  S.signedIn = !!signedIn;
  const b=$("authBtn"); b.classList.toggle("signed-in", S.signedIn);
  if(!S.signedIn){ b.textContent="Sign In"; }
  else { const n=esc(nick||"Signed in"); b.innerHTML = avatar ? `<img class="auth-avatar" src="${esc(avatar)}" alt=""><span>${n}</span>` : `<span class="auth-avatar">${esc((nick||"C")[0].toUpperCase())}</span><span>${n}</span>`; }
  $("signedOutBox").style.display = S.signedIn?"none":"block";
  $("signedInBox").style.display = S.signedIn?"block":"none";
  $("signedInText").textContent = S.signedIn ? `Signed in${nick?` as ${nick}`:""}.` : "";
}

function showSignedOut(){
  $("summary").innerHTML=""; $("updated").textContent="";
  $("grid").innerHTML = `<div class="empty-state" style="grid-column:1/-1"><h3>Sign in to see your printers</h3>
    <p>Use the same Creality Cloud account as the Creality app.</p><button class="btn" onclick="openLogin()">Sign in</button></div>`;
  $("hist").innerHTML=""; $("moreBtn").style.display="none";
}

function swatches(p){
  if(!p.cfs.length) return "";
  return `<div class="swatches" title="CFS slots">${p.cfs.map(b=>`<span class="swbox">${b.slots.map(s=>
    `<span class="sw ${s.loaded?"":"empty"}" style="${s.colour?`background:${s.colour}`:""}" title="${esc(s.label+" · "+(s.type||"empty")+(s.name?" · "+s.name:""))}"></span>`).join("")}</span>`).join("")}</div>`;
}

function card(p){
  const active = ["Printing","Paused"].includes(p.label);
  const job = active || p.label==="Complete" ? `<div class="job"><div class="file">${esc(p.file||"Print")}</div>
      <div class="bar"><i style="width:${p.progress}%"></i></div>
      <div class="meta"><span>${p.progress}%${p.layer?` · layer ${p.layer}${p.totalLayer?"/"+p.totalLayer:""}`:""}</span><span>${active&&p.timeLeft?dur(p.timeLeft)+" left":""}</span></div></div>` : "";
  const err = p.label==="Error" || p.error ? `<div class="small" style="color:var(--danger)">Error${p.error?` code ${p.error}`:""}</div>` : "";
  return `<div class="card ${p.online?"":"offline"}" data-dn="${esc(p.deviceName)}">
    <div class="card-head"><img class="pimg" src="${esc(p.thumbnail)}" alt="" onerror="this.style.visibility='hidden'">
      <div style="min-width:0"><div class="pname">${esc(p.name)}</div><div class="pmodel">${esc(p.model)}</div></div>
      <span class="badge b-${esc(p.label.split(" ")[0])}">${esc(p.label)}</span></div>
    ${p.online?`<div class="temps"><span>Nozzle <b>${temp(p.nozzle,p.nozzleTarget)}</b></span><span>Bed <b>${temp(p.bed,p.bedTarget)}</b></span>${p.chamber!=null?`<span>Chamber <b>${temp(p.chamber)}</b></span>`:""}</div>`:""}
    ${job}${err}${swatches(p)}
    ${p.files.length?`<div class="small">${p.files.length} file${p.files.length>1?"s":""} on the printer</div>`:""}
    ${S.control&&p.online?ctlBlock(p):""}
  </div>`;
}

function isActive(p){ return ["Printing","Paused"].includes(p.label); }
function macrosFor(p){ return S.macros.filter(m=>!m.dn || m.dn===p.deviceName); }
function macroRow(p){
  const ms=macrosFor(p); if(!ms.length) return "";
  return `<div class="mrow"><span class="clabel">Macros</span>${ms.map(m=>{ const armed=S.confirm[p.deviceName+":m:"+m.id];
    return `<button class="cb mac ${armed?"armed":""}" data-k="macro" data-id="${esc(m.id)}" title="${esc(m.gcode)}" ${p.online?"":"disabled"}>${armed?"Run during print?":esc(m.label)}</button>`;}).join("")}</div>`;
}
function macroPanel(p){
  const ms=macrosFor(p);
  return `<div class="section"><h4>G-code</h4><div class="ctl gbox" data-dn="${esc(p.deviceName)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0">
      <textarea rows="3" data-in="gcode" placeholder="Any G-code or macro name, one per line. For example: G28, M105, CLEAN_NOZZLE"></textarea>
      <div class="crow"><button class="cb" data-k="gsend">Send to ${esc(p.name)}</button><span class="small">Nothing comes back from the printer: Creality Cloud only confirms it got the command.</span></div>
      <div class="recent" id="dRecent"></div></div></div>
    <div class="section"><h4>Saved macros</h4><div class="ctl" data-dn="${esc(p.deviceName)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0">
      <div class="mlist">${ms.length?ms.map(m=>`<div class="mitem"><div class="mt"><b>${esc(m.label)}</b><code>${esc(m.gcode.split("\n").join(" · "))}</code></div>
        <span class="scope">${m.dn?"This printer":"All printers"}</span><button class="cb" data-k="mdel" data-id="${esc(m.id)}">Delete</button></div>`).join("")
        :`<div class="small">No macros yet. Add one below and it shows as a button on this printer's card (in Control) and in this window.</div>`}</div>
      <div class="madd"><input data-in="mlabel" maxlength="40" placeholder="Button name, e.g. Clean nozzle">
        <select data-in="mscope"><option value="this">Only ${esc(p.name)}</option><option value="all">All printers</option></select>
        <textarea class="full" rows="3" data-in="mgcode" placeholder="G-code or macro, one command per line"></textarea>
        <div class="full"><button class="cb" data-k="msave">Save macro</button></div></div>
    </div></div>`;
}
function renderRecent(p){
  const el=$("dRecent"); if(!el) return;
  el.innerHTML=(S.recent[p.deviceName]||[]).map((t,i)=>`<button class="cb" data-k="recent" data-i="${i}" title="Put back in the box">${esc(t.split("\n").join(" · "))}</button>`).join("");
}
function canMove(p){ return p.online && !["Printing","Paused"].includes(p.label); }
function canPrint(p){ return p.online && ["Idle","Complete","Cancelled"].includes(p.label); }
function ctlBlock(p){
  const off=!p.online, mv=!canMove(p), active=["Printing","Paused"].includes(p.label), dn=p.deviceName;
  const pr = p.label==="Paused" ? `<button class="cb" data-k="resume" ${off?"disabled":""}>▶ Resume</button>`
                                : `<button class="cb" data-k="pause" ${off||p.label!=="Printing"?"disabled":""}>⏸ Pause</button>`;
  const cc = S.confirm[dn] ? `<button class="cb danger" data-k="cancel">Really cancel?</button>`
                           : `<button class="cb" data-k="cancel-ask" ${off||!active?"disabled":""}>✖ Cancel</button>`;
  const j=(axis,d,t,tip)=>`<button class="cb" data-k="move" data-axis="${axis}" data-d="${d}" title="${tip}" ${mv?"disabled":""}>${t}</button>`;
  const steps=[1,10,50].map(v=>`<button class="cb ${S.step===v?"sel":""}" data-k="step" data-s="${v}">${v}</button>`).join("");
  const msg=S.msg[dn]||(off?"Offline":mv?"Moving and homing are off while a print is running.":"");
  return `<div class="ctl" data-dn="${esc(dn)}" data-tb="${esc(p.tbId)}">
    <div class="crow">${pr}${cc}<span class="cspacer"></span>
      <button class="cb" data-k="led" data-on="1" ${off?"disabled":""} title="Light on">💡 On</button><button class="cb" data-k="led" data-on="0" ${off?"disabled":""} title="Light off">Off</button></div>
    <div class="crow"><span class="clabel">Home</span>
      <button class="cb" data-k="home" data-axes="all" ${mv?"disabled":""}>⌂ All</button>
      <button class="cb" data-k="home" data-axes="xy" ${mv?"disabled":""}>XY</button>
      <button class="cb" data-k="home" data-axes="z" ${mv?"disabled":""}>Z</button></div>
    <div class="jogwrap">
      <div class="pad"><span></span>${j("Y",1,"Y+","Y forward")}<span></span>${j("X",-1,"X−","X left")}<span class="mid">XY</span>${j("X",1,"X+","X right")}<span></span>${j("Y",-1,"Y−","Y back")}<span></span></div>
      <div class="zcol">${j("Z",1,"Z+","Z up (nozzle away from bed)")}${j("Z",-1,"Z−","Z down (nozzle toward bed)")}</div>
      <div class="steps"><span class="clabel">Step (mm)</span><div class="row">${steps}</div></div>
    </div>
    ${macroRow(p)}
    <div class="cmsg ${S.msgOk[dn]===false?"bad":S.msgOk[dn]?"good":""}">${esc(msg)}</div>
  </div>`;
}
function tuneBlock(p){
  const q=(what,vals,unit)=>vals.map(v=>`<button class="cb" data-k="quick" data-what="${what}" data-v="${v}">${v}${unit}</button>`).join("");
  const temp=(what,label,max,vals)=>`<div class="trow"><div class="tl">${label}</div>
    <div class="tin"><div class="box"><input type="number" min="0" max="${max}" data-in="${what}" placeholder="0"><span class="unit">°C</span></div>
      <button class="cb" data-k="set" data-what="${what}">Set</button></div>
    <div class="presets">${q(what,vals,"°")}<button class="cb off" data-k="off" data-what="${what}">Off</button></div></div>`;
  return `<div class="section"><h4>Temperature, fan and speed</h4><div class="ctl" data-dn="${esc(p.deviceName)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0">
    <div class="tune2">
      ${temp("nozzle","Nozzle",350,[200,220,240,260])}
      ${temp("bed","Bed",130,[50,60,70,80])}
      <div class="trow"><div class="tl">Part fan</div>
        <div class="tin"><input type="range" min="0" max="100" step="5" value="0" data-in="fan" oninput="this.nextElementSibling.textContent=this.value+'%'"><span class="rv">0%</span>
          <button class="cb" data-k="set" data-what="fan">Set</button></div>
        <div class="presets">${q("fan",[0,50,100],"%")}</div></div>
      <div class="trow"><div class="tl">Print speed</div>
        <div class="tin"><div class="box"><input type="number" min="10" max="300" data-in="speed" placeholder="${p.speed||100}"><span class="unit">%</span></div>
          <button class="cb" data-k="set" data-what="speed">Set</button></div>
        <div class="presets">${q("speed",[50,75,100,125,150],"%")}</div></div>
    </div></div></div>`;
}
function rerender(){ renderPrinters(); }
function sendCtl(dn,tb,cmd){ S.msg[dn]="Sending…"; S.msgOk[dn]=null; rerender(); orca.postMessage({action:"control", dn, tbId:tb, cmd}); }
function onCtl(e){
  const b=e.target.closest(".cb"); if(!b||b.disabled) return;
  const box=b.closest(".ctl"); if(!box) return;
  e.stopPropagation();
  const dn=box.dataset.dn, tb=box.dataset.tb, k=b.dataset.k;
  if(k==="step"){ S.step=+b.dataset.s; rerender(); return; }
  const pr=S.printers.find(x=>x.deviceName===dn);
  if(k==="recent"){ const t=(S.recent[dn]||[])[+b.dataset.i]; const ta=document.querySelector('#dMacro [data-in="gcode"]'); if(t&&ta){ ta.value=t; ta.focus(); } return; }
  if(k==="macro"){ const key=dn+":m:"+b.dataset.id;
    if(pr&&isActive(pr)&&!S.confirm[key]){ S.confirm[key]=true; rerender(); setTimeout(()=>{ if(S.confirm[key]){ delete S.confirm[key]; rerender(); } },5000); return; }
    delete S.confirm[key]; S.msg[dn]="Sending…"; S.msgOk[dn]=null; rerender();
    orca.postMessage({action:"run_macro", dn, tbId:tb, id:b.dataset.id}); return; }
  if(k==="gsend"){ const ta=box.querySelector('[data-in="gcode"]'); const text=(ta.value||"").trim(); if(!text) return;
    if(pr&&isActive(pr)&&!b.dataset.armed){ b.dataset.armed="1"; b.classList.add("armed"); b.textContent="Send during print?";
      setTimeout(()=>{ delete b.dataset.armed; b.classList.remove("armed"); b.textContent="Send to "+(pr?pr.name:"printer"); },5000); return; }
    delete b.dataset.armed; b.classList.remove("armed"); b.textContent="Send to "+(pr?pr.name:"printer");
    S.msg[dn]="Sending…"; S.msgOk[dn]=null; rerender();
    orca.postMessage({action:"gcode", dn, tbId:tb, text}); return; }
  if(k==="msave"){ const label=box.querySelector('[data-in="mlabel"]').value.trim(), gcode=box.querySelector('[data-in="mgcode"]').value.trim();
    if(!gcode){ box.querySelector('[data-in="mgcode"]').focus(); return; }
    const scope=box.querySelector('[data-in="mscope"]').value;
    orca.postMessage({action:"macros_save", macros:S.macros.concat([{id:"", label, gcode, dn:scope==="all"?"":dn}])}); return; }
  if(k==="mdel"){ orca.postMessage({action:"macros_save", macros:S.macros.filter(m=>m.id!==b.dataset.id)}); return; }
  if(k==="pfile-ask"){ const key=dn+":f:"+b.dataset.i; S.confirm[key]=true; rerender(); setTimeout(()=>{ if(S.confirm[key]){ delete S.confirm[key]; rerender(); } },5000); return; }
  if(k==="pfile"){ delete S.confirm[dn+":f:"+b.dataset.i]; const p=S.printers.find(x=>x.deviceName===dn), f=p&&p.files[+b.dataset.i];
    if(!f) return; sendCtl(dn,tb,{kind:"print_file", folder:f.folder, name:f.name}); return; }
  if(k==="cancel-ask"){ S.confirm[dn]=true; rerender(); setTimeout(()=>{ if(S.confirm[dn]){ delete S.confirm[dn]; rerender(); } },5000); return; }
  let cmd;
  if(k==="cancel"){ delete S.confirm[dn]; cmd={kind:"cancel"}; }
  else if(k==="move") cmd={kind:"move", axis:b.dataset.axis, dist:(+b.dataset.d)*S.step};
  else if(k==="home") cmd={kind:"home", axes:b.dataset.axes};
  else if(k==="led") cmd={kind:"led", on:b.dataset.on==="1"};
  else if(k==="off") cmd={kind:b.dataset.what, temp:0};
  else if(k==="quick"){ const w=b.dataset.what, v=+b.dataset.v; cmd=(w==="fan"||w==="speed")?{kind:w, pct:v}:{kind:w, temp:v}; }
  else if(k==="set"){ const inp=box.querySelector(`[data-in="${b.dataset.what}"]`), w=b.dataset.what;
    if(inp.value==="" && inp.type!=="range"){ inp.focus(); return; }
    const v=Number(inp.value); if(!Number.isFinite(v)) return; cmd=(w==="fan"||w==="speed")?{kind:w, pct:v}:{kind:w, temp:v}; }
  else cmd={kind:k};
  sendCtl(dn,tb,cmd);
}
document.addEventListener("click", e=>{ if(e.target.closest(".ctl")) onCtl(e); }, true);

function renderPrinters(){
  const ps=S.printers;
  const counts={All:ps.length, Printing:0, Idle:0, Problem:0, Offline:0};
  ps.forEach(p=>{ if(p.label==="Offline") counts.Offline++; else if(["Printing","Paused"].includes(p.label)) counts.Printing++;
    else if(p.label==="Error"||p.error) counts.Problem++; else counts.Idle++; });
  $("summary").innerHTML = Object.entries(counts).filter(([k,v])=>k==="All"||v).map(([k,v])=>
    `<div class="chip ${S.filter===k?"active":""}" data-f="${k}"><b>${v}</b>${k==="Idle"?"Ready":k}</div>`).join("")
    + `<div class="chip ctl-toggle ${S.control?"active":""}" data-ctl="1" title="Show controls on every printer"><b>🎮</b>Control</div>`;
  $("grid").classList.toggle("controls", S.control);
  const keep = p => S.filter==="All" || (S.filter==="Offline"&&p.label==="Offline") ||
    (S.filter==="Printing"&&["Printing","Paused"].includes(p.label)) || (S.filter==="Problem"&&p.label!=="Offline"&&(p.label==="Error"||p.error)) ||
    (S.filter==="Idle"&&p.label!=="Offline"&&!["Printing","Paused","Error"].includes(p.label)&&!p.error);
  const list=ps.filter(p=>keep(p));
  $("grid").innerHTML = list.length ? list.map(card).join("") :
    `<div class="empty-state" style="grid-column:1/-1"><h3>${ps.length?"No printers here":"No printers on this account"}</h3><p>${ps.length?"Pick another filter above.":"Add a printer in the Creality Cloud app first."}</p></div>`;
  if(S.openDn) renderDetail();
}

function renderDetail(){
  const p=S.printers.find(x=>x.deviceName===S.openDn); if(!p) return;
  $("dImg").src=p.thumbnail; $("dName").textContent=p.name; $("dModel").textContent=p.model;
  const b=$("dBadge"); b.textContent=p.label; b.className="badge b-"+p.label.split(" ")[0];
  const kv=[["State",p.label]];
  const reads=[["Nozzle",temp(p.nozzle,p.nozzleTarget)],["Bed",temp(p.bed,p.bedTarget)]];
  if(p.chamber!=null) reads.push(["Chamber",temp(p.chamber)]);
  if(p.speed) reads.push(["Speed",p.speed+"%"]);
  if(["Printing","Paused","Complete"].includes(p.label)){ kv.push(["File",p.file||"–"],["Progress",p.progress+"%"],["Time left",dur(p.timeLeft)],["Printing for",dur(p.jobTime)]); if(p.layer) kv.push(["Layer",p.layer+(p.totalLayer?" / "+p.totalLayer:"")]); }
  if(p.position) kv.push(["Position",p.position]);
  if(p.error) kv.push(["Error code",p.error]);
  $("dStatus").innerHTML=`<div class="section"><h4>Status</h4>${p.online?`<div class="reads">${reads.map(([k,v])=>`<span class="read">${esc(k)}<b>${esc(v)}</b></span>`).join("")}</div>`:""}<div class="kv">${kv.map(([k,v])=>`<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")}</div></div>`;
  $("dCtl").innerHTML=`<div class="section"><h4>Controls</h4>${ctlBlock(p)}</div>`;
  if(S.tuneFor!==p.deviceName || !p.online){ $("dTune").innerHTML = p.online ? tuneBlock(p) : ""; S.tuneFor = p.online ? p.deviceName : null; }
  if(S.macroFor!==p.deviceName){ $("dMacro").innerHTML=macroPanel(p); S.macroFor=p.deviceName; }
  renderRecent(p);
  let html="";
  if(p.cfs.length){
    html+=`<div class="section"><h4>CFS${p.cfsConnected?"":" (not connected)"}</h4>${p.cfs.map(bx=>`<div class="box"><div class="box-head"><span>Box ${bx.id}</span><span>${bx.humidity?`Humidity ${Math.round(bx.humidity)}%`:""}${bx.temp?` · ${Math.round(bx.temp)}°`:""}</span></div>
      <div class="slots">${bx.slots.map(s=>`<div class="slot"><span class="sw ${s.loaded?"":"empty"}" style="${s.colour?`background:${s.colour}`:""}"></span><div><b>${esc(s.label)}</b><div class="small">${esc(s.loaded?[s.type,s.name].filter(Boolean).join(" · ")||"Loaded":"Empty")}${s.loaded&&s.percent?` · ${s.percent}%`:""}</div></div></div>`).join("")}</div></div>`).join("")}</div>`;
  }
  const cp=canPrint(p);
  const fbtn=(f,i)=>{ const armed=S.confirm[p.deviceName+":f:"+i];
    return `<button class="cb ${armed?"armed":""}" data-k="${armed?"pfile":"pfile-ask"}" data-i="${i}" ${cp?"":"disabled"} title="${cp?"Print this file":"The printer must be online and not printing"}">${armed?"Start print?":"▶ Print"}</button>`; };
  html+=`<div class="section"><h4>Files on the printer (${p.files.length})</h4>${p.files.length?`<div class="ctl" data-dn="${esc(p.deviceName)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0"><table class="files">${p.files.map((f,i)=>`<tr><td>${esc(f.name)}</td><td>${size(f.size)}</td><td>${esc(when(f.mtime))}</td><td>${fbtn(f,i)}</td></tr>`).join("")}</table></div>`:`<div class="small">${p.online?"The printer hasn't reported any files.":"Offline."}</div>`}</div>`;
  $("dRest").innerHTML=html;
}

function renderHistory(append){
  $("hist").innerHTML = S.hist.length ? S.hist.map(h=>`<div class="hrow"><img src="${esc(h.thumbnail)}" alt="" onerror="this.style.visibility='hidden'">
    <div class="hmain"><div class="hname">${esc(h.name)}</div><div class="hsub">${esc(h.printer||h.model)} · ${esc(when(h.start))}${h.jobTime?" · "+dur(h.jobTime):""}</div></div>
    <span class="badge b-${{Done:"Complete",Failed:"Error",Problem:"Error",Printing:"Printing",Cancelled:"Cancelled",Waiting:"Paused"}[h.label]||"Cancelled"}">${esc(h.label)}</span></div>`).join("")
    : `<div class="empty-state"><h3>No prints yet</h3></div>`;
}

function mkey(s){ return String(s||"").toLowerCase().replace(/creality/g,"").replace(/[^a-z0-9]/g,""); }
function curPlate(){ return S.plates[S.plateIdx]||null; }
function farmWhy(p, pl){
  if(!p.online) return "Offline";
  if(!canPrint(p)) return p.label;
  return "";
}
// Orca's printer_model can be a custom name ("cre e3s1p"), so a different name is a warning, not a block.
function farmMismatch(p, pl){ return !!(pl && pl.model && mkey(pl.model)!==mkey(p.model)); }
// One printer ticked: your own name for it. Several share one upload, so the name says what it was sliced for.
function autoName(pl, ticked){ return ticked.length===1 ? pl.file_base+"_"+ticked[0].name.trim().replace(/\s+/g,"_")+".gcode" : pl.file_name; }
function plateName(pl){ const base=(pl.objects[0]||"Plate"+(pl.plate?" "+pl.plate:"")).replace(/\.(stl|3mf|obj|step)$/i,""); return base+(pl.objects.length>1?" +"+(pl.objects.length-1):""); }
function renderSend(){
  const sel=$("plateSel");
  sel.innerHTML = S.plates.length ? S.plates.map((pl,i)=>`<option value="${i}" ${i===S.plateIdx?"selected":""}>${esc([pl.plate?"Plate "+pl.plate:"",plateName(pl),pl.time,"sliced "+new Date(pl.sliced*1000).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})].filter(Boolean).join(" · "))}</option>`).join("")
    : `<option>No sliced plates found. Slice in OrcaSlicer, then press Find plates.</option>`;
  const pl=curPlate();
  $("plateInfo").innerHTML = pl ? [["Sliced for",pl.model||pl.preset||"unknown printer"],["Time",pl.time||"–"],["Filament",pl.weight||"–"],["Objects",pl.objects.length?pl.objects.slice(0,4).join(", ")+(pl.objects.length>4?"…":""):"–"]]
    .map(([k,v])=>`<span class="read">${esc(k)}<b>${esc(v)}</b></span>`).join("") : "";
  const ps=S.printers.filter(p=>p.online).concat(S.printers.filter(p=>!p.online));
  for(const dn in S.farmSel){ const p=S.printers.find(x=>x.deviceName===dn); if(!p||farmWhy(p,pl)) delete S.farmSel[dn]; }
  $("farmList").innerHTML = ps.length ? ps.map(p=>{ const why=farmWhy(p,pl), mm=!why&&farmMismatch(p,pl);
    return `<label class="prow ${why?"dis":""}"><input type="checkbox" data-fdn="${esc(p.deviceName)}" ${S.farmSel[p.deviceName]?"checked":""} ${why||S.farmBusy?"disabled":""}>
      <img src="${esc(p.thumbnail)}" alt="" onerror="this.style.visibility='hidden'"><div><b>${esc(p.name)}</b><div class="small">${esc(p.model)}</div></div>
      ${mm?`<span class="mm">Plate says “${esc(pl.model)}”. Only tick it if this plate was sliced for this printer.</span>`:`<span class="${why?"why":"badge b-"+p.label}">${esc(why||"Ready")}</span>`}</label>`; }).join("")
    : `<div class="small">No printers yet.</div>`;
  if(pl && !S.nameEdited) $("farmName").value=autoName(pl, S.printers.filter(p=>S.farmSel[p.deviceName]));
  const n=Object.keys(S.farmSel).length;
  const nmm=Object.keys(S.farmSel).filter(dn=>{ const p=S.printers.find(x=>x.deviceName===dn); return p&&farmMismatch(p,pl); }).length;
  const go=$("farmGo"); go.disabled = S.farmBusy || !pl || !n;
  go.textContent = S.farmArmed ? `Really start ${n} print${n>1?"s":""}?${nmm?` (${nmm} not the sliced-for model)`:""}` : `Print on ${n||""} printer${n===1?"":"s"}`.replace("  "," ");
  go.classList.toggle("danger", S.farmArmed);
  $("farmCancel").style.display = S.farmBusy ? "inline-block" : "none";
}
function loadPlates(){ orca.postMessage({action:"plates"}); $("plateSel").innerHTML="<option>Looking…</option>"; }
$("platesBtn").onclick=loadPlates;
$("plateSel").onchange=e=>{ S.plateIdx=+e.target.value||0; S.nameEdited=false; S.farmArmed=false; renderSend(); };
$("farmName").oninput=()=>{ S.nameEdited=true; };
$("farmList").onchange=e=>{ const c=e.target.closest("[data-fdn]"); if(!c) return; if(c.checked) S.farmSel[c.dataset.fdn]=true; else delete S.farmSel[c.dataset.fdn]; S.farmArmed=false; renderSend(); };
$("farmAll").onclick=()=>{ const pl=curPlate(); S.printers.forEach(p=>{ if(!farmWhy(p,pl)&&!farmMismatch(p,pl)) S.farmSel[p.deviceName]=true; }); S.farmArmed=false; renderSend(); };
$("farmNone").onclick=()=>{ S.farmSel={}; S.farmArmed=false; renderSend(); };
$("farmGo").onclick=()=>{ const pl=curPlate(), dns=Object.keys(S.farmSel); if(!pl||!dns.length) return;
  if(!S.farmArmed){ S.farmArmed=true; renderSend(); setTimeout(()=>{ if(S.farmArmed){ S.farmArmed=false; renderSend(); } },6000); return; }
  S.farmArmed=false; S.farmBusy=true; $("farmLog").innerHTML=""; $("farmStatus").textContent="Starting…"; renderSend();
  const anyway=dns.filter(dn=>{ const p=S.printers.find(x=>x.deviceName===dn); return p&&farmMismatch(p,pl); });
  orca.postMessage({action:"farm_print", path:pl.path, dns, anyway, name:$("farmName").value}); };
$("farmCancel").onclick=()=>orca.postMessage({action:"farm_cancel"});
function farmLine(text, cls){ const d=document.createElement("div"); d.className=cls||""; d.textContent=text; $("farmLog").appendChild(d); }

function loadPrinters(){ if(S.signedIn) orca.postMessage({action:"printers"}); }
function loadHistory(page){ if(!S.signedIn) return; S.histPage=page; if(page===1){S.hist=[]; $("hist").innerHTML='<div class="small">Loading…</div>';} orca.postMessage({action:"history", page}); }
function tick(){ if(document.visibilityState==="visible" && (S.tab==="printers"||S.tab==="send")) loadPrinters(); }
function startPolling(){ clearInterval(S.timer); S.timer=setInterval(tick, POLL_MS); loadPrinters(); }

function setTab(t){
  S.tab=t; document.querySelectorAll(".pill[data-tab]").forEach(b=>b.classList.toggle("active", b.dataset.tab===t));
  $("printersView").style.display = t==="printers"?"block":"none";
  $("historyView").style.display = t==="history"?"block":"none";
  $("sendView").style.display = t==="send"?"block":"none";
  if(t==="send"){ renderSend(); loadPlates(); }
  if(t==="history" && S.signedIn && !S.hist.length) loadHistory(1);
  if(t==="printers"||t==="send") loadPrinters();
}
function openLogin(){ $("loginStatus").textContent=""; $("loginBackdrop").classList.add("open"); }

document.querySelectorAll(".pill[data-tab]").forEach(b=>b.onclick=()=>setTab(b.dataset.tab));
$("refreshBtn").onclick=()=>{ if(!S.signedIn) return openLogin(); if(S.tab==="history") loadHistory(1); else { loadPrinters(); if(S.tab==="send") loadPlates(); } };
$("authBtn").onclick=openLogin;
$("summary").onclick=e=>{const c=e.target.closest(".chip"); if(!c) return;
  if(c.dataset.ctl){ S.control=!S.control; orca.postMessage({action:"pref", control:S.control}); }
  else S.filter=c.dataset.f;
  renderPrinters();};
$("grid").onclick=e=>{if(e.target.closest(".ctl")) return; const c=e.target.closest(".card"); if(c){S.openDn=c.dataset.dn; S.tuneFor=null; S.macroFor=null; renderDetail(); $("detailBackdrop").classList.add("open");}};
$("moreBtn").onclick=()=>loadHistory(S.histPage+1);
document.querySelectorAll("[data-close]").forEach(x=>x.onclick=()=>{x.closest(".backdrop").classList.remove("open"); S.openDn=null;});
document.querySelectorAll(".backdrop").forEach(bd=>bd.onclick=e=>{if(e.target===bd){bd.classList.remove("open"); S.openDn=null;}});
document.addEventListener("keydown",e=>{if(e.key==="Escape") document.querySelectorAll(".backdrop.open").forEach(b=>{b.classList.remove("open"); S.openDn=null;});});
document.addEventListener("visibilitychange",()=>{ if(document.visibilityState==="visible") tick(); });

$("browserLoginBtn").onclick=()=>{ $("browserLoginBtn").disabled=true; $("loginStatus").textContent="Opening your browser…"; orca.postMessage({action:"browser_login"}); };
$("browserLoginCancel").onclick=()=>orca.postMessage({action:"cancel_browser_login"});
$("emailLoginBtn").onclick=()=>{ $("emailLoginBtn").disabled=true; $("loginStatus").textContent="Signing in…"; orca.postMessage({action:"email_login", email:$("email").value, password:$("password").value}); };
$("logoutBtn").onclick=()=>orca.postMessage({action:"logout"});

orca.onMessage(msg=>{
  if(msg.type==="init"){ $("ver").textContent=msg.version?"v"+msg.version:"";
    S.macros=msg.macros||[]; S.control=!!msg.control;
    renderAuth(msg.signedIn, msg.nickname, msg.avatar);
    if(msg.signedIn){ $("grid").innerHTML='<div class="small">Loading your printers…</div>'; startPolling(); } else showSignedOut();
  } else if(msg.type==="printers"){
    $("printersError").style.display="none";
    S.printers=msg.printers||[]; S.at=msg.at; renderPrinters(); if(S.tab==="send") renderSend();
    $("updated").textContent="Updated "+new Date(msg.at*1000).toLocaleTimeString();
  } else if(msg.type==="history"){
    $("historyError").style.display="none";
    S.hist = msg.page===1 ? msg.items : S.hist.concat(msg.items); renderHistory();
    $("moreBtn").style.display = msg.more ? "inline-block" : "none";
  } else if(msg.type==="load_error"){
    const el=$(msg.what==="history"?"historyError":"printersError");
    el.textContent=(msg.expired?"Your Creality Cloud sign-in may have expired. Sign in again. ":"Couldn't reach Creality Cloud: ")+msg.error;
    el.style.display="block";
  } else if(msg.type==="macros"){
    S.macros=msg.macros||[]; S.macroFor=null; rerender();
  } else if(msg.type==="control_result"){
    if(msg.ok && msg.sent){ const r=(S.recent[msg.dn]||[]).filter(t=>t!==msg.sent); r.unshift(msg.sent); S.recent[msg.dn]=r.slice(0,6); }
    S.msg[msg.dn]=msg.message; S.msgOk[msg.dn]=!!msg.ok; rerender();
    if(msg.ok) setTimeout(loadPrinters, 1500);
    setTimeout(()=>{ if(S.msg[msg.dn]===msg.message){ delete S.msg[msg.dn]; delete S.msgOk[msg.dn]; rerender(); } }, 7000);
  } else if(msg.type==="plates"){
    const old=curPlate(); S.plates=msg.plates||[];
    const keep=old?S.plates.findIndex(p=>p.path===old.path):-1; S.plateIdx=keep>=0?keep:0; if(keep<0) S.nameEdited=false; renderSend();
  } else if(msg.type==="farm_progress"){
    $("farmStatus").textContent=msg.text||""; $("farmCancel").textContent=msg.stop?"Stop waiting":"Cancel";
  } else if(msg.type==="farm_line"){
    farmLine(msg.text, msg.cls);
  } else if(msg.type==="farm_done"){
    S.farmBusy=false; $("farmStatus").textContent=msg.text||""; if(msg.ok) S.farmSel={}; renderSend(); setTimeout(loadPrinters,2000);
  } else if(msg.type==="need_login"){
    renderAuth(false); showSignedOut();
  } else if(msg.type==="browser_login_started"){
    $("browserLoginUrl").value=msg.url||""; $("browserLoginWait").style.display="flex";
    $("loginStatus").textContent = msg.opened ? "Your browser opened Creality's login page. Sign in there, then come back here." : "Couldn't open your browser. Copy the link above into it.";
  } else if(msg.type==="auth_result"){
    $("emailLoginBtn").disabled=false;
    if(!msg.silent){ $("browserLoginBtn").disabled=false; $("browserLoginWait").style.display="none"; }
    const was=S.signedIn; renderAuth(msg.signedIn, msg.nickname, msg.avatar);
    $("loginStatus").textContent = msg.message || "";
    $("loginStatus").style.color = msg.error ? "var(--danger)" : "var(--accent-2)";
    if(S.signedIn && !was){ $("password").value=""; setTimeout(()=>$("loginBackdrop").classList.remove("open"),900); startPolling(); S.hist=[]; }
    if(!S.signedIn && was){ clearInterval(S.timer); S.printers=[]; S.hist=[]; showSignedOut(); }
  }
});

$("grid").innerHTML='<div class="small">Loading…</div>';
orca.postMessage({action:"ready"});
</script>
</body>
</html>
"""


# ------------------------------------------------------------------
# OrcaSlicer Plugin Capability
# ------------------------------------------------------------------

if orca is not None:
    class WorkbenchPage(orca.pages.PagesPluginCapabilityBase):
        def get_name(self):
            return "Creality Cloud Workbench"

        def get_icon(self):
            try:
                icon = Path(orca.host.plugin.storage()) / "workbench_creality_v1.svg"
                if not icon.exists() or icon.read_bytes() != TAB_ICON_SVG.encode("utf-8"):
                    icon.write_bytes(TAB_ICON_SVG.encode("utf-8"))
                return str(icon)
            except OSError:
                return "menu_obj_cube"

        def has_config_ui(self):
            return False

        def get_ui(self):
            return PAGE_HTML

        def _read_cfg(self) -> dict:
            try:
                cfg = json.loads(self.get_config() or "{}")
                return cfg if isinstance(cfg, dict) else {}
            except Exception:
                return {}

        def _write_cfg(self, cfg: dict) -> None:
            self.save_config(json.dumps(cfg))

        # ---- printer state pop-ups ----
        def on_load(self):
            self._start_watch()

        def on_unload(self):
            stop = getattr(self, "_watch_stop", None)
            if stop is not None:
                stop.set()

        def _watcher(self) -> StateWatcher:
            if getattr(self, "_watch", None) is None:
                self._watch = StateWatcher()
            return self._watch

        def _start_watch(self):
            if getattr(self, "_watch_stop", None) is not None:
                return  # already running
            self._watch_stop = threading.Event()
            threading.Thread(target=self._watch_loop, args=(self._watch_stop,), daemon=True).start()

        def _watch_loop(self, stop):
            """Check printers every WATCH_SECONDS, but only while the tab's own refresh isn't running."""
            last_err = ""
            stop.wait(WATCH_SECONDS)  # let Orca finish starting; an open tab takes over meanwhile
            while not stop.is_set():
                quiet = time.time() - getattr(self, "_last_poll", 0.0) >= WATCH_SECONDS
                if quiet and not getattr(self, "_busy", False):
                    cfg = self._read_cfg()
                    uid, token, duid = (str(cfg.get(k) or "") for k in ("CXY_UID", "CXY_TOKEN", "CXY_DUID"))
                    if uid and token and duid:
                        self._busy = True
                        try:
                            self._watcher().feed(fetch_printers(uid, token, duid))
                            last_err = ""
                        except Exception as exc:
                            if str(exc) != last_err:  # log each new problem once, not every minute
                                last_err = str(exc)
                                log(f"[Workbench] Background printer check failed: {last_err[:300]}")
                        finally:
                            self._busy = False
                            self._last_poll = time.time()
                stop.wait(10)

        def _signed_in_msg(self, uid, token, nick, avatar, message="", silent=False, error=False):
            self.post_message({"type": "auth_result", "signedIn": bool(uid and token), "nickname": nick,
                               "avatar": avatar, "message": message, "silent": silent, "error": error})

        def _save_login(self, new_uid, new_token, duid):
            nick, avatar = fetch_cxy_user_profile(new_uid, new_token, duid)
            c2 = self._read_cfg()
            c2.update({"CXY_UID": new_uid, "CXY_TOKEN": new_token, "CXY_NICKNAME": nick, "CXY_AVATAR": avatar})
            self._write_cfg(c2)
            self._signed_in_msg(new_uid, new_token, nick, avatar,
                                f"Signed in as {nick}!" if nick else "Signed in to Creality Cloud!")

        def _send_async(self, uid, token, duid, dn, tb_id, params, label, sent=None):
            def _go():
                try:
                    send_control(uid, token, duid, tb_id, params)
                    self.post_message({"type": "control_result", "dn": dn, "ok": True,
                                       "message": label if sent is not None else label + "…", "sent": sent})
                except Exception as exc:
                    self.post_message({"type": "control_result", "dn": dn, "ok": False,
                                       "message": f"{label} failed: {str(exc)[:200]}"})

            threading.Thread(target=_go, daemon=True).start()

        def _farm_print(self, uid, token, duid, data, cancel):
            say = lambda text, stop=False: self.post_message({"type": "farm_progress", "text": text, "stop": stop})
            line = lambda text, cls="": self.post_message({"type": "farm_line", "text": text, "cls": cls})
            saved, sent, started = False, {}, set()  # sent: deviceName -> its status just before we sent
            names = {}
            clock = lambda s: f"{s // 60}:{s % 60:02d}"
            try:
                path = str(data.get("path") or "")
                if path not in find_session_gcodes():
                    raise RuntimeError("That plate's G-code is gone (it may have been re-sliced). Press Find plates.")
                plate = describe_plate(path)
                wanted = list(dict.fromkeys(str(d) for d in (data.get("dns") or [])))[:MAX_FARM]  # each printer once
                anyway = {str(d) for d in (data.get("anyway") or [])}
                say("Checking the printers…")
                printers = {p["deviceName"]: p for p in fetch_printers(uid, token, duid)}
                targets = []
                for dn in wanted:
                    p = printers.get(dn)
                    if not p:
                        line(f"{dn}: not on your account any more, skipped.", "bad")
                    elif not p["online"] or p["label"] not in ("Idle", "Complete", "Cancelled"):
                        line(f"{p['name']}: {p['label']}, skipped.", "bad")
                    elif plate["model"] and model_key(plate["model"]) != model_key(p["model"]) and dn not in anyway:
                        line(f"{p['name']}: the plate is sliced for {plate['model']}, not {p['model']}. Skipped.", "bad")
                    else:
                        if plate["model"] and model_key(plate["model"]) != model_key(p["model"]):
                            line(f"{p['name']}: sending although the plate says {plate['model']} (you ticked it).", "warn")
                        targets.append(p)
                if not targets:
                    raise RuntimeError("No printer is ready for this plate.")
                names = {p["deviceName"]: p["name"] for p in targets}
                file_name = clean_file_name(data.get("name") or "")
                say(f"Uploading {file_name}…")
                with open(path, "rb") as f:
                    gz = gzip.compress(f.read(), mtime=0)
                if cancel.is_set():
                    raise FarmCancelled()
                bundle = request_sts_bundle(uid, token, duid, hashlib.md5(gz).hexdigest())
                upload_to_oss(bundle, gz, file_name)
                if cancel.is_set():
                    raise FarmCancelled()
                res = save_to_cloud_files(uid, token, duid, file_name, bundle["key"], cancel,
                                          lambda s: say("Creality Cloud wants a short break between uploads. "
                                                        f"Trying again… {clock(s)}"))
                saved = True
                gcode_id = str((((res.get("result") or {}).get("list") or [{}])[0] or {}).get("id") or "")
                if not gcode_id:
                    raise RuntimeError("Creality Cloud saved the file but didn't return its ID.")
                line(f"Uploaded {file_name} to your Creality Cloud files.", "ok")
                wait_cloud_check(uid, token, duid, gcode_id, cancel,
                                 lambda s, st=None: say(f"Creality Cloud is checking the file… {clock(s)}"
                                                        + (f" (state {st})" if st is not None else "")))
                if cancel.is_set():
                    raise FarmCancelled()
                cfg = gcode_settings(path)
                fils = gcode_filaments(cfg, path)
                link = f"{bundle['cdn']}/{bundle['key']}" if bundle["cdn"] else ""

                def downloading(waiting):
                    say("Downloading to " + ", ".join(
                        name + (f" {pct:.0f}%" if pct is not None else "") for name, pct in waiting) + "…")

                say("Getting the printers ready…")
                for p, note in prepare_printers(uid, token, duid, targets, link, cancel, downloading):
                    dn = p["deviceName"]
                    log(f"[Workbench] Multi-colour preparation, {p['model']}: {note}")
                    say(f"Sending to {p['name']}…")
                    try:
                        before = printer_live_states(uid, token, duid, [dn]).get(dn, (None, ""))
                    except Exception as exc:
                        log(f"[Workbench] Couldn't read the printer before sending: {str(exc)[:200]}")
                        before = (None, "")
                    if cancel.is_set():
                        raise FarmCancelled()
                    if before[0] in (1, 3, 5):  # it was ready when we began, but that can be minutes ago
                        line(f"{p['name']}: {PRINTER_STATES[before[0]]}, skipped.", "bad")
                        continue
                    payload = {"taskName": file_name, "deviceName": dn, "printCount": 1, "gcodeId": gcode_id,
                               "modelName": file_name, "gcodeFilePath": link}
                    mapping = auto_cfs(fils, p.get("cfs") or []) if p.get("cfsConnected") else []
                    if mapping:
                        payload["filamentsList"] = [{k: v for k, v in m.items() if not k.startswith("_")} for m in mapping]
                        payload["enableCfs"] = 1
                    log(f"[Workbench] filamentsList, {p['model']}: {json.dumps(payload.get('filamentsList', []))}")
                    try:
                        clear = send_print(payload, uid, token, duid)
                    except Exception as exc:
                        log(f"[Workbench] Print refused: {str(exc)[:300]}")
                        msg = "offline or busy" if "2100804" in str(exc) else str(exc)[:160]
                        line(f"{p['name']}: not started ({msg}).", "bad")
                        continue
                    sent[dn] = before
                    extra = (" · CFS " + ", ".join(m["_text"] for m in mapping)) if mapping else ""
                    if clear:
                        line(f"{p['name']}: print sent{extra}.")
                    else:
                        line(f"{p['name']}: Creality Cloud didn't answer, so the print may or may not have been sent{extra}.", "warn")

                def on_start(dn):
                    started.add(dn)
                    line(f"{names[dn]}: print started.", "ok")

                left = watch_starts(uid, token, duid, sent, file_name, cancel,
                                    lambda s: say(f"Waiting for the printers to start… {clock(s)}", stop=True), on_start)
                for dn, state in left.items():
                    why = ("couldn't confirm it started" if cancel.is_set() or state in (None, 1, 5)
                           or (state == 2 and sent[dn][0] is None)
                           else "it hasn't started")
                    log(f"[Workbench] Not seen starting (gcode {gcode_id}): before {sent[dn]}, last state {state}")
                    line(f"{names[dn]}: {why}. Check the printer before sending again.", "warn")
                text = f"Started on {len(started)} of {len(targets)} printer{'s' if len(targets) != 1 else ''}."
                if left:
                    text += f" Check {', '.join(names[dn] for dn in left)} before sending again."
                # ok also clears the ticks, so a printer that may have the print isn't sent it again by accident.
                self.post_message({"type": "farm_done", "ok": bool(sent), "text": text})
            except FarmCancelled:
                text = "Cancelled before any printer started." + (" The file is in your Creality Cloud files." if saved else "")
                if sent:
                    text = f"Cancelled. Already sent to {', '.join(names[dn] for dn in sent)}; nothing else was sent."
                self.post_message({"type": "farm_done", "ok": bool(sent), "text": text})
            except Exception as exc:
                log(f"[Workbench] Send failed: {type(exc).__name__}: {str(exc)[:500]}")
                text = str(exc)[:300]
                if sent:
                    text += f" Already sent to {', '.join(names[dn] for dn in sent)}: check before sending again."
                self.post_message({"type": "farm_done", "ok": bool(sent), "text": text})
            finally:
                self._farm_busy = False

        def on_message(self, data):
            if not isinstance(data, dict):
                return
            action = data.get("action")
            cfg = self._read_cfg()
            if not cfg.get("CXY_DUID"):
                cfg["CXY_DUID"] = str(uuid.uuid4())
                self._write_cfg(cfg)
            uid = str(cfg.get("CXY_UID") or "")
            token = str(cfg.get("CXY_TOKEN") or "")
            duid = str(cfg.get("CXY_DUID") or "")

            if action == "ready":
                self._start_watch()  # in case this Orca build didn't call on_load
                self.post_message({"type": "init", "signedIn": bool(uid and token), "version": VERSION,
                                   "macros": clean_macros(cfg.get("MACROS")), "control": bool(cfg.get("CONTROL")),
                                   "nickname": cfg.get("CXY_NICKNAME") or "", "avatar": cfg.get("CXY_AVATAR") or ""})

            elif action == "browser_login":
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self._signed_in_msg("", "", "", "", f"Network permission declined: {exc}", error=True)
                    return
                old = getattr(self, "_browser_login", None)
                if old is not None:
                    old.cancel()

                def _fail(message):
                    self._signed_in_msg("", "", "", "", message, error=True)

                def _got_code(code, redirect_uri):
                    try:
                        new_uid, new_token = exchange_browser_code(code, redirect_uri)
                        self._save_login(new_uid, new_token, duid)
                    except Exception as exc:
                        _fail(f"Browser sign-in failed: {exc}")

                login = BrowserLogin(_got_code, _fail)
                try:
                    url = login.start()
                except Exception as exc:
                    _fail(f"{exc} Use the email & password boxes instead.")
                    return
                self._browser_login = login
                opened = open_in_system_browser(url)
                self.post_message({"type": "browser_login_started", "url": url, "opened": opened})

            elif action == "cancel_browser_login":
                old = getattr(self, "_browser_login", None)
                if old is not None:
                    old.cancel()
                    self._browser_login = None
                self._signed_in_msg(uid, token, cfg.get("CXY_NICKNAME"), cfg.get("CXY_AVATAR"),
                                    "Browser sign-in cancelled.")

            elif action == "email_login":
                email = str(data.get("email") or "").strip()
                password = str(data.get("password") or "")
                if not email or not password:
                    self._signed_in_msg("", "", "", "", "Enter both email and password.", error=True)
                    return
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self._signed_in_msg("", "", "", "", f"Network permission declined: {exc}", error=True)
                    return

                def _do_login():
                    try:
                        new_uid, new_token = creality_email_login(email, password, duid)
                        self._save_login(new_uid, new_token, duid)
                    except Exception as exc:
                        self._signed_in_msg("", "", "", "", f"Sign in failed: {exc}", error=True)

                threading.Thread(target=_do_login, daemon=True).start()

            elif action == "logout":
                for k in ("CXY_UID", "CXY_TOKEN", "CXY_NICKNAME", "CXY_AVATAR"):
                    cfg.pop(k, None)
                self._write_cfg(cfg)
                self._signed_in_msg("", "", "", "", "Signed out.")

            elif action in ("printers", "history"):
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                if action == "printers" and getattr(self, "_busy", False):
                    return  # a poll is still running; skip this tick

                def _work():
                    try:
                        if action == "printers":
                            self._busy = True
                            printers = fetch_printers(uid, token, duid)
                            self._watcher().feed(printers)
                            self._names = printer_names(printers)
                            self.post_message({"type": "printers", "printers": printers, "at": int(time.time())})
                        else:
                            names = getattr(self, "_names", None)
                            if names is None:
                                names = printer_names(fetch_printers(uid, token, duid))
                                self._names = names
                            page = max(1, int(data.get("page") or 1))
                            self.post_message({"type": "history", **fetch_history(uid, token, duid, page, names)})
                    except Exception as exc:
                        text = str(exc)
                        expired = any(s in text.lower() for s in ("token", "login", "401", "unauthor"))
                        self.post_message({"type": "load_error", "what": action, "error": text[:300],
                                           "expired": expired})
                    finally:
                        if action == "printers":
                            self._busy = False
                            self._last_poll = time.time()  # the tab is refreshing: no background check needed

                threading.Thread(target=_work, daemon=True).start()

            elif action == "control":
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                dn = str(data.get("dn") or "")
                tb_id = str(data.get("tbId") or "")
                try:
                    params, label = build_control(data.get("cmd") or {})
                except ValueError as exc:
                    self.post_message({"type": "control_result", "dn": dn, "ok": False, "message": str(exc)})
                    return

                self._send_async(uid, token, duid, dn, tb_id, params, label)

            elif action in ("gcode", "run_macro"):
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                dn = str(data.get("dn") or "")
                tb_id = str(data.get("tbId") or "")
                try:
                    if action == "gcode":
                        text, label = clean_gcode(data.get("text")), "G-code"
                    else:
                        macro = next((m for m in clean_macros(cfg.get("MACROS")) if m["id"] == str(data.get("id"))
                                      and m["dn"] in ("", dn)), None)
                        if macro is None:
                            raise ValueError("That macro isn't saved any more.")
                        text, label = macro["gcode"], f"Macro “{macro['label']}”"
                except ValueError as exc:
                    self.post_message({"type": "control_result", "dn": dn, "ok": False, "message": str(exc)})
                    return
                self._send_async(uid, token, duid, dn, tb_id, {"gcodeCmd": text}, f"{label} sent", sent=text)

            elif action == "plates":
                def _plates():
                    try:
                        self.post_message({"type": "plates", "plates": list_sliced_plates()})
                    except Exception as exc:
                        self.post_message({"type": "plates", "plates": [], "error": str(exc)[:200]})
                threading.Thread(target=_plates, daemon=True).start()

            elif action == "farm_cancel":
                ev = getattr(self, "_farm_cancel", None)
                if ev is not None:
                    ev.set()

            elif action == "farm_print":
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                if getattr(self, "_farm_busy", False):
                    log("[Workbench] Send ignored: one is already running.")
                    self.post_message({"type": "farm_progress", "text": "A send is already running. Wait for it to "
                                                                        "finish, or cancel it."})
                    return
                self._farm_busy = True  # before the approval window, which can let a second press through
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self._farm_busy = False
                    self.post_message({"type": "farm_done", "ok": False, "text": f"Network permission declined: {exc}"})
                    return
                except Exception:
                    self._farm_busy = False
                    raise
                self._farm_cancel = threading.Event()
                try:
                    threading.Thread(target=self._farm_print, daemon=True,
                                     args=(uid, token, duid, data, self._farm_cancel)).start()
                except Exception:
                    self._farm_busy = False
                    raise

            elif action == "pref":
                cfg["CONTROL"] = bool(data.get("control"))
                self._write_cfg(cfg)

            elif action == "macros_save":
                macros = clean_macros(data.get("macros"))
                cfg["MACROS"] = macros
                self._write_cfg(cfg)
                self.post_message({"type": "macros", "macros": macros})

            elif action == "open_url":
                target_url = str(data.get("url") or "").strip()
                if target_url.startswith("https://www.crealitycloud.com"):
                    webbrowser.open_new_tab(target_url)


    @orca.plugin
    class WorkbenchPlugin(orca.base):
        def register_capabilities(self):
            # Printer controls go through Creality Cloud (rpc set), like Creality's own Workbench.
            # Files are only written in the plugin's own storage folder (the tab icon).
            # 127.0.0.1 is the short-lived browser sign-in listener.
            # fs_read: only Orca's own sliced-plate folder (plus "<folder>\\*", everything inside it,
            # so sending a plate needs no extra prompt), to send a sliced plate to printers.
            perms = {
                "network_http": DEFAULT_ALLOWED_HOSTS,
                "fs_read": [SLICE_ROOT, os.path.join(SLICE_ROOT, "*")],
                "network_socket": ["127.0.0.1", "localhost"],
                "threading": True,
            }
            try:
                perms["fs_readwrite"] = [str(orca.host.plugin.storage())]
            except Exception:
                pass
            orca.request_permissions(**perms)
            orca.register_capability(WorkbenchPage)
