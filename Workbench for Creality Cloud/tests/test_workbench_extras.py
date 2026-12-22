"""Workbench 1.4 additions against fakes: no network, no printer.

Run:  python tests/test_workbench_extras.py

Covers the status fields, the new controls, the printer list cache, file and object lists, the
7/30/90-day stats and the optional on-your-network (LAN) camera / Klipper helpers.
Field names come from CrealityBridge (bridge/creality_master_bridge.py) and the stock-printer notes in
carmanspb/k2-unlocked-creality-bridge docs/creality-cloud. Cases marked "made up" weren't seen on a real printer.
"""
import importlib.util
import json
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "..", "Workbench_for_Creality_Cloud_any_any.py")
sys.dont_write_bytecode = True
sys.modules["orca"] = types.SimpleNamespace(
    base=object, plugin=lambda c: c, host=types.SimpleNamespace(),
    pages=types.SimpleNamespace(PagesPluginCapabilityBase=object))
spec = importlib.util.spec_from_file_location("workbench_extras", SOURCE)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)


def device(live: dict, **extra) -> dict:
    """A getAvailableDevices + pollState record with these live values."""
    return {"deviceName": "dn1", "tbId": "tb1", "aliasName": "Larry", "connect": 1, "deviceState": 0,
            "deviceType": extra.pop("deviceType", {}), **extra,
            "iotAttr": [{"key": k, "value": v, "lastUpdateTs": 1} for k, v in live.items()]}


class StatusFields(unittest.TestCase):
    def test_crealitybridge_targets(self):
        # CrealityBridge reports targets as nozzleTemp2 / bedTemp2 (they never showed before 1.4.0).
        p = w.normalize_printer(device({"state": 1, "nozzleTemp": 210.2, "nozzleTemp2": 215, "bedTemp": 59,
                                        "bedTemp2": 60, "curFlowratePct": 98, "modelFanPct": 100,
                                        "caseFanPct": 0, "auxiliaryFanPct": 40, "led_state": 1,
                                        "printStartTime": "1766000000"}))
        self.assertEqual((p["nozzleTarget"], p["bedTarget"]), (215, 60))
        self.assertEqual((p["flow"], p["fan"], p["caseFan"], p["auxFan"], p["led"]), (98, 100, 0, 40, True))
        self.assertEqual(p["printStart"], 1766000000)
        self.assertIsNone(p["chamber"])

    def test_older_printer_targets_still_win(self):
        p = w.normalize_printer(device({"targetNozzleTemp": 220, "nozzleTemp2": 0, "targetBedTemp": 65}))
        self.assertEqual((p["nozzleTarget"], p["bedTarget"]), (220, 65))

    def test_fans_and_light_missing_stay_missing(self):
        p = w.normalize_printer(device({"state": 0}))
        self.assertIsNone(p["caseFan"])
        self.assertIsNone(p["auxFan"])
        self.assertIsNone(p["led"])
        self.assertFalse(p["chamberHeater"])

    def test_chamber_heater(self):
        # Made up: a K2-style printer with a chamber heater reports boxTemp2.
        p = w.normalize_printer(device({"boxTemp": 38, "boxTemp2": 45}))
        self.assertEqual((p["chamber"], p["chamberTarget"], p["chamberHeater"]), (38, 45, True))

    def test_stock_light_switch(self):
        p = w.normalize_printer(device({"lightSw": 0}))
        self.assertIs(p["led"], False)


class Controls(unittest.TestCase):
    def test_new_controls(self):
        self.assertEqual(w.build_control({"kind": "flow", "pct": 105})[0], {"setFlowratePct": 105})
        self.assertEqual(w.build_control({"kind": "casefan", "pct": 40})[0], {"caseFanPct": 40})
        self.assertEqual(w.build_control({"kind": "auxfan", "pct": 0})[0], {"auxiliaryFanPct": 0})
        self.assertEqual(w.build_control({"kind": "chamber", "temp": 45})[0], {"boxTemp2": 45})
        self.assertEqual(w.build_control({"kind": "cooldown"})[0], {"nozzleTemp": 0, "bedTemp": 0})
        self.assertEqual(w.build_control({"kind": "exclude", "id": 2, "name": "Cube"})[0], {"excludeObjectIds": [2]})

    def test_out_of_range_is_refused(self):
        for cmd in ({"kind": "flow", "pct": 300}, {"kind": "flow", "pct": "x"}, {"kind": "casefan", "pct": 101},
                    {"kind": "chamber", "temp": 90}, {"kind": "exclude", "id": -1}, {"kind": "exclude", "id": 1.5},
                    {"kind": "exclude"}, {"kind": "gcode_raw", "text": "M112"}):
            with self.assertRaises(ValueError, msg=cmd):
                w.build_control(cmd)

    def test_one_setting_per_command(self):
        sent = []
        real = w.printer_rpc
        w.printer_rpc = lambda uid, token, duid, tb, method, params: sent.append((method, params)) or {}
        try:
            w.send_control("u", "t", "d", "tb", {"nozzleTemp": 0, "bedTemp": 0})
        finally:
            w.printer_rpc = real
        self.assertEqual(sent, [("set", {"nozzleTemp": 0}), ("set", {"bedTemp": 0})])


class PrinterLists(unittest.TestCase):
    def test_device_list_is_cached(self):
        calls, now = [], [1000.0]
        cache = w.DeviceCache(fetch=lambda *a: calls.append(a) or [{"deviceName": "a"}], clock=lambda: now[0])
        cache.get("u", "t", "d")
        cache.get("u", "t", "d")
        self.assertEqual(len(calls), 1)
        now[0] += w.DEVICE_LIST_S + 1
        cache.get("u", "t", "d")
        self.assertEqual(len(calls), 2)
        cache.get("u", "t", "d", fresh=True)  # ⟳ Refresh
        self.assertEqual(len(calls), 3)
        cache.get("u2", "t2", "d")  # another account never sees the old list
        self.assertEqual(len(calls), 4)

    def test_files_page_by_page(self):
        # CrealityBridge: 5 per page, an empty fileinfo past the end. The reply's "result" is the page itself.
        pages = {0: "/local:a.gcode:10:100;/local:b.gcode:10:300;", 1: "/local:c.gcode:10:200;", 2: ""}
        asked = []
        res = w.fetch_printer_files("u", "t", "d", "tb", ask=lambda p: asked.append(p) or
                                    {"tf": 0, "fileinfo": pages.get(p, ""), "pageindex": p})
        self.assertEqual([f["name"] for f in res["files"]], ["b.gcode", "c.gcode", "a.gcode"])
        self.assertEqual(asked, [0, 1, 2])
        self.assertFalse(res["more"])

    def test_files_stop_when_a_page_repeats(self):
        # Made up: a printer that ignores the page number would otherwise be asked 12 times for nothing.
        asked = []
        res = w.fetch_printer_files("u", "t", "d", "tb", ask=lambda p: asked.append(p) or
                                    {"retGcodeFileInfo": {"fileinfo": "/local:a.gcode:1:1;"}})
        self.assertEqual(len(res["files"]), 1)
        self.assertEqual(asked, [0, 1])

    def test_show_more_carries_on(self):
        # "Show 60 more": start at the page the last ask stopped at, and skip files already shown.
        asked = []

        def ask(p):
            asked.append(p)
            return {"fileinfo": f"/local:f{p}a.gcode:1:{1000 - p};/local:f{p}b.gcode:1:{999 - p};" if p < 15 else ""}

        first = w.fetch_printer_files("u", "t", "d", "tb", ask=ask)
        self.assertEqual((len(first["files"]), first["more"], first["next"]), (24, True, 12))
        asked.clear()
        rest = w.fetch_printer_files("u", "t", "d", "tb", ask=ask, start=first["next"], known=first["files"])
        self.assertEqual(asked, [12, 13, 14, 15])
        self.assertEqual((len(rest["files"]), rest["more"]), (6, False))

    def test_show_more_has_an_end(self):
        res = w.fetch_printer_files("u", "t", "d", "tb", start=99999,
                                    ask=lambda p: {"fileinfo": f"/local:x{p}.gcode:1:1;"})
        self.assertFalse(res["more"])

    def test_print_objects(self):
        real = w.printer_rpc
        w.printer_rpc = lambda *a: {"printObjects": [{"id": 0, "name": "Cube", "excluded": False},
                                                     {"id": 1, "name": "Benchy", "excluded": True}, {"name": ""}],
                                    "result": []}
        try:
            objs = w.fetch_print_objects("u", "t", "d", "tb")
        finally:
            w.printer_rpc = real
        self.assertEqual(objs, [{"id": 0, "name": "Cube", "excluded": False},
                                {"id": 1, "name": "Benchy", "excluded": True}])


class Stats(unittest.TestCase):
    NOW = 1_800_000_000

    def rec(self, days_ago, label, printer="Larry", hours=1.0, name="Cube"):
        return {"start": self.NOW - days_ago * 86400, "label": label, "printer": printer,
                "jobTime": int(hours * 3600), "name": name}

    def test_windows(self):
        items = [self.rec(1, "Done"), self.rec(2, "Failed", "Chris", 2), self.rec(10, "Done", name="Benchy"),
                 self.rec(20, "Cancelled"), self.rec(60, "Done", "Chris"), self.rec(100, "Done"),
                 self.rec(0, "Printing")]
        st = w.history_stats(items, self.NOW)
        self.assertEqual((st["7"]["prints"], st["7"]["done"], st["7"]["failed"]), (3, 1, 1))
        self.assertEqual(st["7"]["success"], 50)  # the running print doesn't count either way
        self.assertEqual((st["30"]["prints"], st["30"]["cancelled"]), (5, 1))
        self.assertEqual(st["90"]["prints"], 6)
        self.assertEqual(st["90"]["printers"][0]["printer"], "Larry")
        self.assertEqual(st["30"]["files"][0], {"name": "Cube", "count": 4})
        self.assertEqual(st["7"]["hours"], 4.0)

    def test_no_result_is_counted_apart(self):
        items = [self.rec(1, "Done"), self.rec(1, "No result", "Raspberry Pi (CrealityBridge)", 12),
                 self.rec(2, "No result", "Raspberry Pi (CrealityBridge)", 12)]
        st = w.history_stats(items, self.NOW)["7"]
        self.assertEqual((st["unknown"], st["success"]), (2, 100))
        rpi = [p for p in st["printers"] if p["printer"].startswith("Raspberry")][0]
        self.assertEqual((rpi["prints"], rpi["done"], rpi["unknown"], rpi["hours"]), (2, 0, 2, 24.0))

    def test_history_labels_and_names(self):
        now = w.time.time()
        recs = [{"printState": 2, "printStartTime": int(now - 3600), "deviceName": "dn1", "printer": {"name": "K2 Plus"}},
                {"printState": 1, "printStartTime": int(now - 3600), "deviceName": "", "printer": {"name": "Raspberrypi"}},
                {"printState": 1, "printStartTime": int(now - 10 * 86400), "deviceName": "", "printer": {"name": "Raspberrypi"}},
                {"printState": 0, "printStartTime": int(now - 3600), "deviceName": "", "printer": {"name": "Ender-3"}}]
        real = w.cxy_post_json
        w.cxy_post_json = lambda *a, **k: {"result": {"list": recs}}
        try:
            got = w.fetch_history("u", "t", "d", 1, {"dn1": "Chris", "model:Ender-3": "Larry"})["items"]
        finally:
            w.cxy_post_json = real
        self.assertEqual([h["label"] for h in got], ["Done", "Printing", "No result", "No result"])
        self.assertEqual([h["printer"] for h in got],
                         ["Chris", "Raspberry Pi (CrealityBridge)", "Raspberry Pi (CrealityBridge)", "Larry"])

    def test_millisecond_times(self):
        st = w.history_stats([{"start": (self.NOW - 3600) * 1000, "label": "Done", "jobTime": 60}], self.NOW)
        self.assertEqual(st["7"]["prints"], 1)

    def test_nothing_finished_has_no_success_rate(self):
        self.assertIsNone(w.history_stats([], self.NOW)["7"]["success"])

    def test_reads_only_as_far_back_as_needed(self):
        asked = []

        def page(n):
            asked.append(n)
            return {"items": [self.rec(n * 40, "Done")], "more": True}

        res = w.fetch_stats("u", "t", "d", {}, now=self.NOW, fetch_page=page)
        self.assertEqual(asked, [1, 2, 3])  # page 3 is 120 days back: stop
        self.assertTrue(res["complete"])

    def test_says_when_it_gave_up_early(self):
        res = w.fetch_stats("u", "t", "d", {}, now=self.NOW,
                            fetch_page=lambda n: {"items": [self.rec(0, "Done")], "more": True})
        self.assertFalse(res["complete"])
        self.assertEqual(res["read"], w.STATS_MAX_PAGES)


class Lan(unittest.TestCase):
    def test_only_your_own_network(self):
        for ok in ("192.168.50.157", "10.0.0.5:7125", "http://172.16.3.4/webcam/?action=stream", "larry.local",
                   "larry", "printer.lan", "[fe80::1]"):
            w.parse_lan_address(ok)
        for bad in ("", "8.8.8.8", "example.com", "127.0.0.1", "localhost.example", "ftp://192.168.1.2",
                    "http://u:p@192.168.1.2", "192.168.1.2:99999", "file:///c:/x"):
            with self.assertRaises(ValueError, msg=bad):
                w.parse_lan_address(bad)

    def test_origins_to_approve(self):
        self.assertEqual(w.lan_origins_for("192.168.1.5"), ["http://192.168.1.5:7125", "http://192.168.1.5"])
        self.assertEqual(w.lan_origins_for("192.168.1.5:8080"), ["http://192.168.1.5:8080"])
        self.assertEqual(w.lan_origins_for("http://192.168.1.5/webcam/?action=stream"), ["http://192.168.1.5"])

    @staticmethod
    def getter(routes):
        def get(url, max_bytes=0, timeout=0):
            if url not in routes:
                raise OSError("connection refused")
            body = routes[url]
            if isinstance(body, bytes):
                return "image/jpeg", body
            return "application/json", json.dumps(body).encode()
        return get

    def test_moonraker_with_a_webcam(self):
        # Larry (Sonic Pad) as read on 2026-12-22: relative URLs, camera on port 80, rotated 270.
        get = self.getter({
            "http://192.168.50.157:7125/server/info": {"result": {"klippy_state": "ready"}},
            "http://192.168.50.157:7125/server/webcams/list": {"result": {"webcams": [{
                "name": "cam1", "enabled": True, "service": "mjpegstreamer-adaptive", "rotation": 270,
                "stream_url": "/webcam/?action=stream", "snapshot_url": "/webcam/?action=snapshot"}]}},
            "http://192.168.50.157/webcam/?action=snapshot": b"\xff\xd8\xff\xe0jpeg",
        })
        e = w.resolve_lan("192.168.50.157", getter=get)
        self.assertEqual(e["moonraker"], "http://192.168.50.157:7125")
        self.assertEqual(e["snapshot"], "http://192.168.50.157/webcam/?action=snapshot")
        self.assertEqual(e["stream"], "http://192.168.50.157/webcam/?action=stream")
        self.assertEqual(e["rotate"], 270)
        self.assertEqual(w.lan_entry_origins(w.clean_lan_entry(e)),
                         ["http://192.168.50.157", "http://192.168.50.157:7125"])

    def test_webrtc_camera_gives_pictures_not_a_stream(self):
        get = self.getter({
            "http://10.0.0.9:7125/server/info": {"result": {}},
            "http://10.0.0.9:7125/server/webcams/list": {"result": {"webcams": [{
                "name": "c", "service": "webrtc-camerastreamer", "stream_url": "/webcam/webrtc",
                "snapshot_url": "/webcam/?action=snapshot"}]}},
            "http://10.0.0.9/webcam/?action=snapshot": b"\x89PNG\r\n\x1a\nxx",
        })
        e = w.resolve_lan("10.0.0.9", getter=get)
        self.assertEqual(e["stream"], "")
        self.assertTrue(e["snapshot"])

    def test_webcam_on_another_network_is_ignored(self):
        get = self.getter({
            "http://10.0.0.9:7125/server/info": {"result": {}},
            "http://10.0.0.9:7125/server/webcams/list": {"result": {"webcams": [{
                "name": "c", "snapshot_url": "http://cams.example.com/snap.jpg"}]}},
            "http://cams.example.com/snap.jpg": b"\xff\xd8\xff",
        })
        e = w.resolve_lan("10.0.0.9", getter=get)
        self.assertEqual((e["moonraker"], e["snapshot"]), ("http://10.0.0.9:7125", ""))

    def test_stock_k1_camera_on_8080(self):
        get = self.getter({"http://192.168.1.7:8080/?action=snapshot": b"\xff\xd8\xff"})
        e = w.resolve_lan("192.168.1.7:8080", getter=get)
        self.assertEqual((e["moonraker"], e["stream"]), ("", "http://192.168.1.7:8080/?action=stream"))

    def test_nothing_there(self):
        with self.assertRaises(RuntimeError):
            w.resolve_lan("192.168.1.99", getter=self.getter({}))

    def test_saved_entry_is_checked_again(self):
        self.assertIsNone(w.clean_lan_entry({"moonraker": "http://example.com:7125", "snapshot": "file:///x"}))
        e = w.clean_lan_entry({"addr": "x", "moonraker": "http://10.0.0.2:7125", "snapshot": "http://8.8.8.8/s"})
        self.assertEqual((e["moonraker"], e["snapshot"]), ("http://10.0.0.2:7125", ""))

    def test_klipper_info_and_meshes(self):
        moon = "http://10.0.0.2:7125"
        q = ("print_stats=state,message,filename&display_status=message&webhooks=state,state_message&bed_mesh")
        get = self.getter({
            f"{moon}/printer/objects/query?{q}": {"result": {"status": {
                "print_stats": {"state": "printing", "message": ""},
                "display_status": {"message": "Layer 3 of 90"},
                "webhooks": {"state": "ready", "state_message": "Printer is ready"},
                "bed_mesh": {"profile_name": "", "mesh_min": [0, 0], "mesh_max": [0, 0], "probed_matrix": [[]],
                             "profiles": {"default": {"points": [[0.1, -0.1], [0.0, 0.2]],
                                                      "mesh_params": {"min_x": 30, "max_x": 200, "min_y": 20,
                                                                      "max_y": 190}}}}}}},
            f"{moon}/server/history/totals": {"result": {"job_totals": {
                "total_jobs": 607.0, "total_print_time": 3748554.0, "total_filament_used": 6580531.0,
                "longest_print": 68458.8}}},
        })
        info = w.fetch_lan_info({"moonraker": moon}, getter=get)
        self.assertEqual(info["messages"], ["Layer 3 of 90"])
        self.assertEqual([m["name"] for m in info["meshes"]], ["default"])  # the empty active mesh is left out
        self.assertEqual(info["meshes"][0]["min"], [30, 20])
        self.assertEqual(info["totals"], {"jobs": 607, "printHours": 1041.3, "filamentM": 6580.5,
                                          "longestHours": 19.0})

    def test_snapshot_must_be_a_picture(self):
        with self.assertRaises(RuntimeError):
            w.snapshot_data_url({"snapshot": "http://10.0.0.2/s"}, getter=lambda *a: ("text/html", b"<html>"))
        url = w.snapshot_data_url({"snapshot": "http://10.0.0.2/s"}, getter=lambda *a: ("image/jpeg", b"\xff\xd8\xffx"))
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
