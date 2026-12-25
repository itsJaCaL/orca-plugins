"""Workbench 1.8 additions against fakes: no network, no printer, no Orca.

Run:  python tests/test_workbench_180.py

Covers the K1 camera over WebRTC (offer clean-up, the address fix, the relay, one viewer per printer),
pop-ups with a "Show printer" link, camera zoom memory and snapshots, the start-up panel's crash guard,
preset sets and the nozzle check, orca.host.tools detection, and the data folder that survives a reinstall.
The K1 camera's answer format is from its protocol notes, not a real K1: those cases are marked "no K1 here".
"""
import base64
import importlib.util
import json
import os
import socket
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "..", "Workbench_for_Creality_Cloud_any_any.py")
sys.dont_write_bytecode = True
sys.modules["orca"] = types.SimpleNamespace(
    base=object, plugin=lambda c: c, host=types.SimpleNamespace(),
    pages=types.SimpleNamespace(PagesPluginCapabilityBase=object))
spec = importlib.util.spec_from_file_location("workbench_180", SOURCE)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)

OFFER = "\r\n".join([
    "v=0", "o=- 1 2 IN IP4 127.0.0.1", "s=-", "t=0 0", "a=group:BUNDLE 0",
    "m=video 9 UDP/TLS/RTP/SAVPF 96 97 102 103 104",
    "c=IN IP4 0.0.0.0",
    "a=rtpmap:96 VP8/90000", "a=rtcp-fb:96 nack",
    "a=rtpmap:97 rtx/90000", "a=fmtp:97 apt=96",
    "a=rtpmap:102 H264/90000", "a=rtcp-fb:102 nack pli",
    "a=fmtp:102 level-asymmetry-allowed=1;packetization-mode=1;profile-level-id=42001f",
    "a=rtpmap:103 rtx/90000", "a=fmtp:103 apt=102",
    "a=rtpmap:104 H264/90000", "a=fmtp:104 profile-level-id=42e01f",
    "a=recvonly",
    "a=candidate:1 1 udp 2122260223 1a2b3c4d-1111-2222-3333-444455556666.local 54321 typ host",
    ""])


class K1Camera(unittest.TestCase):
    def test_k1_models(self):
        for m in ("K1", "K1C", "K1 Max", "Creality K1_Max", "k1 se", "K1-C"):
            self.assertTrue(w.is_k1_model(m), m)
        for m in ("K10", "K2 Plus", "Ender-3 V3 KE", "", None, "AK1"):
            self.assertFalse(w.is_k1_model(m), m)

    def test_keeps_only_the_first_h264(self):
        sdp = w.sdp_keep_first_h264(OFFER)
        self.assertIn("m=video 9 UDP/TLS/RTP/SAVPF 102\r\n", sdp)
        self.assertIn("a=rtpmap:102 H264/90000", sdp)
        self.assertIn("a=fmtp:102 level-asymmetry", sdp)
        self.assertIn("a=rtcp-fb:102 nack pli", sdp)
        for gone in ("VP8", "rtpmap:97", "apt=96", "rtpmap:104", "rtcp-fb:96", "rtpmap:103"):
            self.assertNotIn(gone, sdp)
        self.assertIn("a=candidate:", sdp)                # the rest is untouched
        no264 = OFFER.replace("H264", "AV1")
        self.assertEqual(w.sdp_keep_first_h264(no264), no264)

    def test_mdns_name_becomes_the_pc_address(self):
        sdp = w.sdp_fix_mdns(OFFER, "192.168.50.20")
        self.assertIn("192.168.50.20 54321 typ host", sdp)
        self.assertNotIn(".local", sdp)

    def test_local_ip_towards(self):
        class FakeSock:
            def connect(self, addr): self.addr = addr
            def getsockname(self): return ("192.168.50.20", 50000)
            def close(self): pass
        self.assertEqual(w.local_ip_towards("192.168.50.40", sock_factory=FakeSock), "192.168.50.20")

        class Public(FakeSock):
            def getsockname(self): return ("8.8.8.8", 1)
        # Orca blocked the socket or it gave a public address: this PC's own addresses, the closest one
        self.assertEqual(w.local_ip_towards("192.168.50.40", sock_factory=Public,
                                            own_ips=lambda: ["127.0.0.1", "10.0.0.5", "192.168.50.20", "larry"]),
                         "192.168.50.20")

        def blocked():
            raise PermissionError("socket not allowed")
        self.assertEqual(w.local_ip_towards("192.168.50.40", sock_factory=blocked, own_ips=lambda: ["10.0.0.5"]),
                         "10.0.0.5")
        with self.assertRaises(RuntimeError):
            w.local_ip_towards("192.168.50.40", sock_factory=Public, own_ips=lambda: ["127.0.0.1"])

    def test_k1_camera_address(self):
        yes, no = (lambda base: True), (lambda base: False)
        self.assertEqual(w.k1_webrtc_for("192.168.50.40", "K1 Max", False, yes), "http://192.168.50.40:8000")
        self.assertEqual(w.k1_webrtc_for("192.168.50.40", "K1 Max", True, yes), "")     # has a normal camera
        self.assertEqual(w.k1_webrtc_for("192.168.50.40", "K2 Plus", False, yes), "")
        self.assertEqual(w.k1_webrtc_for("192.168.50.40", "K1", False, no), "")         # port closed
        self.assertEqual(w.k1_webrtc_for("8.8.8.8", "K1", False, yes), "")
        self.assertEqual(w.clean_webrtc("http://192.168.50.40:8000"), "http://192.168.50.40:8000")
        for bad in ("http://8.8.8.8:8000", "http://192.168.50.40:80", "http://192.168.50.40:8000/x", "", None):
            self.assertEqual(w.clean_webrtc(bad), "")

    def test_offer_and_answer_encoding(self):          # no K1 here: from the protocol notes
        body = w.encode_offer("v=0\r\n")
        self.assertEqual(json.loads(base64.b64decode(body)), {"type": "offer", "sdp": "v=0\r\n"})
        ans = {"type": "answer", "sdp": "v=0\r\nm=video 1 x 102\r\n"}
        self.assertEqual(w.decode_answer(base64.b64encode(json.dumps(ans).encode())), ans)
        self.assertEqual(w.decode_answer(json.dumps(ans).encode()), ans)       # plain JSON also accepted
        for bad in (b"", b"<html>busy</html>", base64.b64encode(b'{"type":"offer","sdp":"v=0"}'),
                    json.dumps({"type": "answer", "sdp": "hello"}).encode()):
            with self.assertRaises(RuntimeError):
                w.decode_answer(bad)

    def test_exchange_sends_cleaned_offer(self):
        sent = {}

        def poster(url, body, ctype):
            sent.update(url=url, offer=json.loads(base64.b64decode(body)), ctype=ctype)
            return "text/plain", base64.b64encode(json.dumps({"type": "answer", "sdp": "v=0\r\nx"}).encode())
        ans = w.webrtc_exchange("http://192.168.50.40:8000", OFFER, poster=poster,
                                ip_for=lambda h, p: "192.168.50.20")
        self.assertEqual(ans["type"], "answer")
        self.assertEqual(sent["url"], "http://192.168.50.40:8000/call/webrtc_local")
        self.assertEqual(sent["ctype"], "plain/text")
        self.assertIn("192.168.50.20 54321", sent["offer"]["sdp"])
        self.assertIn("SAVPF 102\r\n", sent["offer"]["sdp"])
        with self.assertRaises(ValueError):
            w.webrtc_exchange("http://192.168.50.40:8000", "hello", poster=poster)
        with self.assertRaises(RuntimeError):     # nothing to connect to
            w.webrtc_exchange("http://192.168.50.40:8000", "v=0\r\nm=video 9 x 96\r\n", poster=poster)

    def test_post_only_on_your_network(self):
        for url in ("http://8.8.8.8:8000/call/webrtc_local", "https://192.168.50.40:8000/x", "file:///c:/x"):
            with self.assertRaises(ValueError):
                w.lan_post(url, b"", "plain/text")

    def test_one_viewer_and_retry_gap(self):
        now = [1000.0]
        g = w.OneViewer(clock=lambda: now[0])
        self.assertEqual(g.claim("k1", "card"), 0)
        self.assertGreater(g.claim("k1", "window"), 0)        # someone is watching
        now[0] += 2
        self.assertGreater(g.claim("k1", "card"), 0)          # too soon to offer again
        now[0] += w.WEBRTC_RETRY_S
        self.assertEqual(g.claim("k1", "card"), 0)            # the same viewer may retry
        g.alive("k1", "card")
        now[0] += w.WEBRTC_HOLD_S - 1
        self.assertGreater(g.claim("k1", "window"), 0)
        g.release("k1", "card")
        self.assertEqual(g.claim("k1", "window"), 0)          # released: the window gets it
        self.assertEqual(g.claim("other", "card"), 0)         # printers are separate
        now[0] += w.WEBRTC_HOLD_S + 1                         # a viewer that went quiet loses it
        self.assertEqual(g.claim("k1", "card"), 0)


class Notifications(unittest.TestCase):
    def ui(self, takes_link=True):
        calls = []
        levels = types.SimpleNamespace(**{n: n for n in w.NOTIFY_LEVELS.values()})

        def push(level, text, *link):
            if link and not takes_link:
                raise TypeError("push_notification() takes 2 positional arguments")
            calls.append((level, text) + link)
        return types.SimpleNamespace(NotificationLevel=levels, push_notification=push), calls

    def test_link_and_serious_level(self):
        ui, calls = self.ui()
        click = lambda: True
        self.assertEqual(w.orca_notify("serious", "Larry: print paused", "Show printer", click, ui=ui), "link")
        self.assertEqual(calls, [("SeriousWarningNotificationLevel", "Larry: print paused", "Show printer", click)])

    def test_older_orca_gets_a_plain_popup(self):
        ui, calls = self.ui(takes_link=False)
        self.assertEqual(w.orca_notify("error", "Chris: printer error", "Show printer", lambda: None, ui=ui), "plain")
        self.assertEqual(calls, [("ErrorNotificationLevel", "Chris: printer error")])

    def test_no_serious_level_falls_back_to_warning(self):
        ui = types.SimpleNamespace(NotificationLevel=types.SimpleNamespace(WarningNotificationLevel="W"),
                                   push_notification=lambda *a: calls.append(a))
        calls = []
        w.orca_notify("serious", "x", ui=ui)
        self.assertEqual(calls, [("W", "x")])

    def test_never_raises(self):
        self.assertEqual(w.orca_notify("regular", "x", ui=types.SimpleNamespace()), "log")


class CameraView(unittest.TestCase):
    def test_clean_views(self):
        v = w.clean_cam_views({"larry": {"z": 9, "x": -3, "y": 0.25}, "chris": {"z": 1}, "": {"z": 2},
                               "bad": "x", "sparky": {"z": "2.5", "x": "0.1"}})
        self.assertEqual(v, {"larry": {"z": 6.0, "x": -1.0, "y": 0.25}, "sparky": {"z": 2.5, "x": 0.1, "y": 0.0}})
        self.assertEqual(w.clean_cam_views(None), {})

    def test_snapshot_saved_as_png(self):
        png = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
        url = "data:image/png;base64," + base64.b64encode(png).decode()
        with tempfile.TemporaryDirectory() as d:
            p1 = w.save_snapshot(url, "Larry/Ender: 3", Path(d), when=1766400000)
            p2 = w.save_snapshot(url, "Larry/Ender: 3", Path(d), when=1766400000)
            self.assertEqual(p1.read_bytes(), png)
            self.assertTrue(p1.name.startswith("Larry_Ender_ 3 "))
            self.assertTrue(p2.name.endswith(" (2).png"))
            jpg = b"\xff\xd8\xff\xe0" + b"\0" * 8      # the printer's own snapshot when the page can't read it
            p3 = w.save_snapshot("data:image/jpeg;base64," + base64.b64encode(jpg).decode(), "Larry", Path(d))
            self.assertEqual(p3.suffix, ".jpg")
            for bad in ("data:image/jpeg;base64,AAAA", "data:image/png;base64,QUJD", "data:image/png;base64,@@",
                        "data:text/html;base64,PGI+", "hello", ""):
                with self.assertRaises(ValueError):
                    w.save_snapshot(bad, "x", Path(d))


class Panel(unittest.TestCase):
    def test_crash_guard(self):
        self.assertEqual(w.startup_panel_decision("dock", False), "open")
        self.assertEqual(w.startup_panel_decision("window", True), "crashed")
        self.assertEqual(w.startup_panel_decision("", True), "off")
        self.assertEqual(w.startup_panel_decision("evil", False), "off")

    def test_compact_card(self):
        c = w.panel_printer_view({"deviceName": "larry", "name": "Larry", "progress": 40, "token": "secret"}, 2)
        self.assertEqual(c["queue"], 2)
        self.assertNotIn("token", c)


class PresetSets(unittest.TestCase):
    def test_clean(self):
        s = w.clean_preset_sets({"K2 Plus": {"model": "K2 Plus", "printer": "Creality K2 Plus 0.4 nozzle",
                                             "process": "0.20mm Standard", "filaments": ["Hyper PLA", "", 5],
                                             "nozzle": "0.4"},
                                 "x": {"printer": ""}, "y": "bad"})
        self.assertEqual(list(s.values()), [{"model": "K2 Plus", "printer": "Creality K2 Plus 0.4 nozzle",
                                             "process": "0.20mm Standard", "filaments": ["Hyper PLA", "5"],
                                             "nozzle": 0.4}])

    def test_apply_selects_through_orca(self):
        done = []

        class Ed:
            def __init__(self, kind): self.kind = kind

            def begin_update(self, *a):
                done.append((self.kind,) + a)
                return types.SimpleNamespace(commit=lambda: done.append("commit"))
        eds = types.SimpleNamespace(printer=Ed("printer"), process=Ed("process"), filament=Ed("filament"))
        out = w.apply_preset_set({"printer": "P", "process": "Q", "filaments": ["A", "B"]}, eds)
        self.assertEqual(out, ["P", "Q", "1: A", "2: B"])
        self.assertEqual(done, [("printer", "P"), "commit", ("process", "Q"), "commit",
                                ("filament", 1, "A"), "commit", ("filament", 2, "B"), "commit"])

    def test_nozzle_check(self):
        self.assertEqual(w.plate_nozzle({"nozzle_diameter": "0.6,0.6"}), 0.6)
        self.assertIsNone(w.plate_nozzle({}))
        self.assertIn("0.6 mm nozzle", w.nozzle_warning(0.6, 0.4))
        self.assertEqual(w.nozzle_warning(0.4, 0.4), "")
        self.assertEqual(w.nozzle_warning(0.4, None), "")

    def test_nozzle_from_klipper(self):       # shape from Larry (read-only)
        reply = {"result": {"status": {"configfile": {"settings": {"extruder": {"nozzle_diameter": 0.4}}}}}}
        getter = lambda url, max_bytes=0, timeout=0: ("application/json", json.dumps(reply).encode())
        self.assertEqual(w.moonraker_nozzle({"moonraker": "http://192.168.50.157:7125"}, getter), 0.4)
        self.assertIsNone(w.moonraker_nozzle({}, getter))


class FakePage(w.Wb170Mixin):
    """The page class's own parts that the 1.7 code uses, without Orca."""
    def __init__(self, cfg=None):
        self.cfg, self.posted, self.threads = dict(cfg or {}), [], []
        self._last_printers = [{"deviceName": "larry", "name": "Larry", "label": "Idle", "online": True}]

    def _read_cfg(self): return dict(self.cfg)
    def _write_cfg(self, cfg): self.cfg = dict(cfg)
    def post_message(self, m): self.posted.append(m)
    def _thread(self, fn, *a): fn(*a)
    def _approve(self, origins): pass
    def _lan_page(self): return {}


class FakeUi:
    def __init__(self, fail=False):
        self.opened, self.fail, self.pushed = [], fail, []
        self.NotificationLevel = types.SimpleNamespace(**{n: n for n in w.NOTIFY_LEVELS.values()})

    def push_notification(self, *a): self.pushed.append(a)

    def _make(self, kind, html, **k):
        if self.fail:
            raise RuntimeError("no frame yet")
        panel = types.SimpleNamespace(kind=kind, k=k, sent=[], open=True)
        panel.post = panel.sent.append
        panel.is_open = lambda: panel.open
        panel.show = lambda: None
        self.opened.append(panel)
        return panel

    def create_dock_panel(self, html, **k): return self._make("dock", html, **k)
    def create_window(self, html, **k): return self._make("window", html, **k)


class PageParts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (w.orca.host, getattr(w, "wb_data_dir", None), w.PANEL_HTML if hasattr(w, "PANEL_HTML") else None,
                    w.Wb170Mixin._start_panel_loop)
        self.ui = FakeUi()
        w.orca.host = types.SimpleNamespace(ui=self.ui)
        w.wb_data_dir = lambda *a: Path(self.tmp.name)
        w.PANEL_HTML = "<html>panel</html>"
        w.Wb170Mixin._start_panel_loop = lambda self: None

    def tearDown(self):
        w.orca.host, data_dir, panel, w.Wb170Mixin._start_panel_loop = self.old
        if data_dir:
            w.wb_data_dir = data_dir
        if panel is not None:
            w.PANEL_HTML = panel
        self.tmp.cleanup()

    def marker(self): return Path(self.tmp.name) / w.PANEL_MARKER

    def test_startup_opens_dock_and_clears_marker_when_loaded(self):
        page = FakePage({"PANEL_AT_START": "dock"})
        page._startup_panel()
        self.assertEqual([p.kind for p in self.ui.opened], ["dock"])
        self.assertEqual(self.ui.opened[0].k["dock"], "right")
        self.assertTrue(self.marker().exists())          # until the panel's page says it loaded
        page._panel_message({"action": "panel_ready"})
        self.assertFalse(self.marker().exists())
        self.assertEqual(self.ui.opened[0].sent[-1]["type"], "panel_state")

    def test_startup_after_a_crash_turns_the_option_off(self):
        self.marker().write_text("dock")
        page = FakePage({"PANEL_AT_START": "dock"})
        page._startup_panel()
        self.assertEqual(self.ui.opened, [])
        self.assertEqual(page.cfg["PANEL_AT_START"], "")
        self.assertFalse(self.marker().exists())
        self.assertEqual(self.ui.pushed[0][0], "WarningNotificationLevel")

    def test_failed_open_leaves_no_marker_and_retries_later(self):
        self.ui.fail = True
        page = FakePage({"PANEL_AT_START": "window"})
        page._startup_panel()
        self.assertFalse(self.marker().exists())
        self.assertFalse(page._startup_done)

    def test_show_printer_opens_a_window_on_that_printer(self):
        page = FakePage()
        page._show_printer("larry")
        self.assertEqual(page.posted[0], {"type": "show_printer", "dn": "larry"})
        self.assertEqual([p.kind for p in self.ui.opened], ["window"])
        page._show_printer("larry")                      # already open: no second window
        self.assertEqual(len(self.ui.opened), 1)
        self.assertEqual(self.ui.opened[0].sent[-1]["pick"], "larry")

    def test_panel_ignores_other_actions(self):
        page = FakePage()
        page._panel_message({"action": "logout"})
        page._panel_message("not json")
        self.assertEqual(page.posted, [])

    def test_popup_link_shows_the_printer(self):
        page = FakePage()
        self.assertEqual(page._notify("serious", "Larry: print paused", "larry"), "link")
        level, text, link, click = self.ui.pushed[0]
        self.assertEqual((level, link), ("SeriousWarningNotificationLevel", "Show printer"))
        self.assertTrue(click())
        self.assertEqual(page.posted[0]["type"], "show_printer")

    def test_webrtc_offer_relay(self):
        page = FakePage()
        old = (w.read_lan, w.webrtc_exchange)
        try:
            w.read_lan = lambda: {"k1": {"webrtc": "http://192.168.50.40:8000"}}
            w.webrtc_exchange = lambda base, sdp: {"type": "answer", "sdp": "v=0 " + base}
            page._on_170("webrtc_offer", {"dn": "k1", "viewer": "a", "sdp": "v=0"})
            self.assertEqual(page.posted[-1]["sdp"], "v=0 http://192.168.50.40:8000")
            page._on_170("webrtc_offer", {"dn": "k1", "viewer": "b", "sdp": "v=0"})
            self.assertIn("busy", page.posted[-1]["error"])
            self.assertGreater(page.posted[-1]["wait"], 0)
            page._on_170("webrtc_offer", {"dn": "nope", "viewer": "a", "sdp": "v=0"})
            self.assertIn("no K1 camera", page.posted[-1]["error"])

            def broken(base, sdp):
                raise RuntimeError("The camera said HTTP 500.")
            w.webrtc_exchange = broken
            page._rtc = None
            page._on_170("webrtc_offer", {"dn": "k1", "viewer": "a", "sdp": "v=0"})
            self.assertEqual(page.posted[-1]["error"], "The camera said HTTP 500.")
        finally:
            w.read_lan, w.webrtc_exchange = old

    def test_nozzles_from_klipper_printers(self):
        page = FakePage()
        old = (w.read_lan, w.moonraker_nozzle)
        try:
            w.read_lan = lambda: {"larry": {"moonraker": "http://192.168.50.157:7125", "snapshot": ""},
                                  "cam": {"moonraker": "", "snapshot": "http://192.168.50.9/s"}}
            w.moonraker_nozzle = lambda e: 0.4
            page._on_170("nozzles", {})
            self.assertEqual(page.posted[-1], {"type": "nozzles", "nozzles": {"larry": 0.4}})
        finally:
            w.read_lan, w.moonraker_nozzle = old

    def test_file_pictures(self):
        page = FakePage()
        old = (w.read_lan, w.lan_get)
        png = b"\x89PNG\r\n\x1a\n" + b"x" * 8
        asked = []
        try:
            w.read_lan = lambda: {"larry": {"moonraker": "http://192.168.50.157:7125", "snapshot": ""}}

            def getter(url, max_bytes=0, timeout=0):
                asked.append(url)
                if "metadata" in url:
                    return "application/json", b'{"result": {"thumbnails": []}}'
                return "image/png", png
            w.lan_get = getter
            page._on_170("file_thumbs", {"dn": "larry", "names": ["/usr/data/printer_data/gcodes/cube.gcode"]})
            self.assertTrue(page.posted[-1]["data"].startswith("data:image/png;base64,"))
            self.assertEqual(asked[-1], "http://192.168.50.157/downloads/thumbnail/mnt/UDISK/creality/local_gcode/original/cube.gcode.png")
            page._on_170("file_thumbs", {"dn": "nobody", "names": ["a.gcode"]})
            self.assertEqual(len(page.posted), 1)
        finally:
            w.read_lan, w.lan_get = old

    def test_cam_view_and_start_option_saved(self):
        page = FakePage()
        page._on_170("cam_view", {"dn": "larry", "z": 2, "x": 0.5, "y": 0})
        self.assertEqual(page.cfg["CAM_VIEW"], {"larry": {"z": 2.0, "x": 0.5, "y": 0.0}})
        page._on_170("cam_view", {"dn": "larry", "z": 1})
        self.assertEqual(page.cfg["CAM_VIEW"], {})
        page._on_170("panel_option", {"kind": "dock"})
        self.assertEqual(page.cfg["PANEL_AT_START"], "dock")
        page._on_170("panel_option", {"kind": "rm -rf"})
        self.assertEqual(page.cfg["PANEL_AT_START"], "")
        self.assertFalse(page._on_170("logout", {}))

    def test_preset_set_saved_from_orca_and_applied(self):
        done = []

        class Ed:
            def __init__(self, kind, cur): self.kind, self.cur = kind, cur
            def current(self): return self.cur
            def begin_update(self, *a):
                done.append((self.kind,) + a)
                return types.SimpleNamespace(commit=lambda: None)
        name = lambda n: types.SimpleNamespace(name=n)
        w.orca.host.preset = types.SimpleNamespace(
            printer=Ed("printer", name("Creality K2 Plus 0.4 nozzle")), process=Ed("process", name("0.20mm Standard")),
            filament=Ed("filament", [name("Hyper PLA"), name("Hyper PETG")]))
        page = FakePage()
        page._on_170("save_preset_set", {"model": "K2 Plus", "nozzle": 0.4})
        self.assertEqual(page.posted[-1]["sets"][w.model_key("K2 Plus")]["filaments"],
                         ["Hyper PLA", "Hyper PETG"])
        page._on_170("apply_preset_set", {"model": "K2 Plus"})
        self.assertEqual(page.posted[-1]["type"], "preset_applied")
        self.assertEqual(done[0], ("printer", "Creality K2 Plus 0.4 nozzle"))

        def cancelled(*a):
            raise RuntimeError("cancelled")
        w.orca.host.preset.printer.begin_update = cancelled
        page._on_170("apply_preset_set", {"model": "K2 Plus"})
        self.assertIn("unsaved changes", page.posted[-1]["error"])
        page._on_170("apply_preset_set", {"model": "Ender 5"})
        self.assertIn("No preset set", page.posted[-1]["error"])


class HostTools(unittest.TestCase):
    def test_detect_and_call(self):
        old = w.orca.host
        calls = []
        try:
            w.orca.host = types.SimpleNamespace(tools=types.SimpleNamespace(call=lambda n, a: calls.append((n, a)) or {"ok": True}))
            self.assertIsNotNone(w.host_tools())
            self.assertTrue(w.try_host_tool("view_set", {"view": "prepare"}))
            self.assertEqual(calls, [("view_set", {"view": "prepare"})])
            w.orca.host = types.SimpleNamespace(tools=types.SimpleNamespace(call=lambda n, a: {"error": "unknown args"}))
            self.assertFalse(w.try_host_tool("view_set", {}))
            def boom(n, a):
                raise ValueError("no such tool")
            w.orca.host = types.SimpleNamespace(tools=types.SimpleNamespace(call=boom))
            self.assertFalse(w.try_host_tool("view_set", {}))     # never raises
            w.orca.host = types.SimpleNamespace(tools=types.SimpleNamespace(view_set=1))
            self.assertIsNone(w.host_tools())                      # no call(): treated as missing
            w.orca.host = types.SimpleNamespace()
            self.assertIsNone(w.host_tools())                      # Orca 2.5.3
            self.assertFalse(w.try_host_tool("view_set", {}))
        finally:
            w.orca.host = old


class SafeStorage(unittest.TestCase):
    """The queue and print log live in orca_plugins/creality_workbench_data, so a reinstall keeps them."""
    def test_queue_beside_plugins_and_moved(self):
        import tempfile
        old = w.orca.host
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(tmp) / "orca_plugins" / "Workbench_for_Creality_Cloud_any_any.py"
            own.mkdir(parents=True)
            (own / "queue.json").write_text('{"d1": [{"id": "x1", "kind": "cloud", "gcodeId": "5", "name": "a.gcode"}]}',
                                            encoding="utf-8")
            try:
                w.orca.host = types.SimpleNamespace(plugin=types.SimpleNamespace(storage=lambda: str(own)))
                data = Path(tmp) / "orca_plugins" / "creality_workbench_data"
                self.assertEqual(w.storage_path(w.QUEUE_FILE), data / "queue.json")
                self.assertEqual(w.storage_path("lan_hosts.json"), own / "lan_hosts.json")
                self.assertEqual(w.wb_migrate(own, w.wb_data_dir()), ["queue.json"])
                self.assertFalse((own / "queue.json").exists())
                w.update_store(w.QUEUE_FILE, {}, lambda q: w.queue_add(q, "d2", {"kind": "cloud", "gcodeId": "7",
                                                                                  "name": "b.gcode"}))
                q = w.clean_queue(w.read_store(w.QUEUE_FILE, {}))
                self.assertEqual(sorted(q), ["d1", "d2"])
                w.log_print("d1", "Larry", "a.gcode", {"grams": [3.0]})
                self.assertEqual(len(w.read_store(w.PRINTS_LOG_FILE, [])), 1)
                w.orca.host = types.SimpleNamespace()        # outside Orca: nowhere to save, never next to the .py
                self.assertIsNone(w.storage_path(w.QUEUE_FILE))
            finally:
                w.orca.host = old


class OrcaLeftOpenTest(unittest.TestCase):
    """Orca names a project's temp folder once, by the day it was made (Model::get_backup_path), and keeps writing
    slices there. Up to 1.8.0 only today's and yesterday's folders were read, so with Orca left open for
    longer every slice was invisible until it was restarted (BoriSRT, 2026-12-25)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "orcaslicer_model")
        self.real, w.SLICE_ROOT = w.SLICE_ROOT, self.root

    def tearDown(self):
        w.SLICE_ROOT = self.real
        self.tmp.cleanup()

    def session(self, days_ago, pid):
        import datetime
        d = datetime.date.today() - datetime.timedelta(days=days_ago)
        day = f"{w._DAYS[d.weekday()]}_{w._MONTHS[d.month - 1]}_{d.day:02d}"
        meta = os.path.join(self.root, day, f"10_00_00#{pid}#7", "Metadata")
        os.makedirs(meta)
        path = os.path.join(meta, f".{pid}.0.gcode")
        with open(path, "w") as f:
            f.write("G28\n")
        return path

    def test_BUG_slices_are_found_when_orca_has_been_open_for_days(self):
        for days in (2, 5, 20):
            with self.subTest(days=days):
                path = self.session(days, os.getpid())
                self.assertEqual(w.find_session_gcodes(), [path])
                os.remove(path)

    def test_BUG_another_windows_plate_is_not_offered_instead(self):
        mine = self.session(5, os.getpid())
        self.session(0, 999999)
        self.assertEqual(w.find_session_gcodes(), [mine])

    def test_old_sessions_of_other_windows_stay_hidden(self):
        self.session(5, 999999)
        self.assertEqual(w.find_session_gcodes(), [])

    def test_todays_slice_still_comes_first(self):
        self.session(5, os.getpid())
        today = self.session(0, os.getpid())
        self.assertEqual(w.find_session_gcodes(), [today])


if __name__ == "__main__":
    unittest.main(verbosity=1)
