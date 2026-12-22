"""Workbench 1.6 additions against fakes: no network, no printer, no Orca.

Run:  python tests/test_workbench_160.py

Covers the print queue, Print again (history fields, reading a cloud file's settings), filament use and cost,
time-lapse lists, the Alerts switch and the print request shared by Send, the queue and Print again.
Moonraker shapes come from Larry (read-only). Creality Cloud history weights and the time-lapse reply are
best guesses: those cases are marked "made up".
"""
import gzip
import importlib.util
import io
import os
import sys
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "..", "Workbench_for_Creality_Cloud_any_any.py")
sys.dont_write_bytecode = True
sys.modules["orca"] = types.SimpleNamespace(
    base=object, plugin=lambda c: c, host=types.SimpleNamespace(),
    pages=types.SimpleNamespace(PagesPluginCapabilityBase=object))
spec = importlib.util.spec_from_file_location("workbench_160", SOURCE)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)

CLOUD = {"kind": "cloud", "gcodeId": "abc123", "name": "Bauble.gcode"}
LOCAL = {"kind": "printer_file", "folder": "/usr/data/printer_data/gcodes", "name": "Rear_brace.gcode"}


class Queue(unittest.TestCase):
    def test_add_keeps_order_and_gives_ids(self):
        q = w.queue_add({}, "larry", LOCAL)
        q = w.queue_add(q, "larry", CLOUD)
        self.assertEqual([e["name"] for e in q["larry"]], ["Rear_brace.gcode", "Bauble.gcode"])
        self.assertNotEqual(q["larry"][0]["id"], q["larry"][1]["id"])
        self.assertTrue(q["larry"][0]["added"] > 0)

    def test_bad_items_refused(self):
        for bad in ({"kind": "printer_file", "folder": "/a/../etc", "name": "x.gcode"},
                    {"kind": "printer_file", "folder": "/a", "name": "x.sh"},
                    {"kind": "printer_file", "folder": "/a", "name": "../x.gcode"},
                    {"kind": "cloud", "gcodeId": "a b;c", "name": "x.gcode"},
                    {"kind": "cloud", "gcodeId": "1", "name": ""},
                    {"kind": "macro", "name": "x"}):
            with self.assertRaises(ValueError):
                w.queue_add({}, "larry", bad)

    def test_full(self):
        q = {}
        for _ in range(w.QUEUE_MAX):
            q = w.queue_add(q, "chris", CLOUD)
        with self.assertRaises(ValueError):
            w.queue_add(q, "chris", CLOUD)

    def test_move_and_remove(self):
        q = {}
        for n in ("a.gcode", "b.gcode", "c.gcode"):
            q = w.queue_add(q, "larry", {**CLOUD, "name": n})
        ids = [e["id"] for e in q["larry"]]
        q = w.queue_move(q, "larry", ids[2], -1)
        self.assertEqual([e["name"] for e in q["larry"]], ["a.gcode", "c.gcode", "b.gcode"])
        q = w.queue_move(q, "larry", ids[0], -1)            # already first: stays
        self.assertEqual(q["larry"][0]["name"], "a.gcode")
        q = w.queue_move(q, "larry", ids[0], +5)            # one step at a time
        self.assertEqual([e["name"] for e in q["larry"]], ["c.gcode", "a.gcode", "b.gcode"])
        self.assertEqual(w.queue_find(q, "larry", ids[1])["name"], "b.gcode")
        for i in ids:
            q = w.queue_remove(q, "larry", i)
        self.assertNotIn("larry", q)                         # empty queues disappear

    def test_clean_queue_drops_junk_and_duplicates(self):
        raw = {"larry": [{**CLOUD, "id": "x1"}, {**CLOUD, "id": "x1"}, {"kind": "cloud", "name": "no id"}, "junk"],
               "": [CLOUD], "chris": "not a list", 5: [CLOUD]}
        q = w.clean_queue(raw)
        self.assertEqual(list(q), ["larry"])
        self.assertEqual(len(q["larry"]), 1)
        self.assertEqual(w.clean_queue("garbage"), {})

    def test_cloud_item_keeps_filaments_and_usage(self):
        e = w.clean_queue_item({**CLOUD, "filaments": [{"index": 1, "type": "PLA", "color": "#ff0000"},
                                                       {"index": 999, "type": "PETG", "color": "red"}],
                                "usage": {"grams": [12.5, 3], "mm": [4000, 900], "names": ["A", "B"],
                                          "types": ["PLA", "PETG"], "costs": [20, 0]}})
        self.assertEqual(e["filaments"][0]["color"], "#FF0000")
        self.assertEqual(e["filaments"][1], {"index": 63, "type": "PETG", "color": "#FFFFFF"})
        self.assertEqual(e["usage"]["grams"], [12.5, 3.0])
        self.assertNotIn("usage", w.clean_queue_item({**CLOUD, "usage": {"grams": [0]}}))


class PrintAgain(unittest.TestCase):
    def test_record_gcode_id(self):
        self.assertEqual(w.record_gcode_id({"gcodeId": "6612ab"}), "6612ab")
        self.assertEqual(w.record_gcode_id({"gcodeInfo": {"id": 778}}), "778")       # made up
        self.assertEqual(w.record_gcode_id({"gcodeId": "0", "gcodeInfo": {"gcodeId": "k9"}}), "k9")
        self.assertEqual(w.record_gcode_id({"gcodeId": "../../x"}), "")
        self.assertEqual(w.record_gcode_id({}), "")

    def test_record_grams(self):     # made up: Creality's field name isn't confirmed
        self.assertEqual(w.record_grams({"filamentWeight": "48.234"}), 48.23)
        self.assertEqual(w.record_grams({"gcodeInfo": {"totalWeight": 12}}), 12)
        self.assertIsNone(w.record_grams({"weight": 0}))
        self.assertIsNone(w.record_grams({"weight": 1e9}))
        self.assertIsNone(w.record_grams({}))

    def test_print_payload(self):
        p = w.print_payload("a.gcode", "dn1", "g1", "https://x/a.gcode", [])
        self.assertEqual(p["gcodeId"], "g1")
        self.assertNotIn("filamentsList", p)
        p = w.print_payload("a.gcode", "dn1", "g1", "https://x/a.gcode", [{"t": 0, "_text": "T1 → 1A"}])
        self.assertEqual(p["filamentsList"], [{"t": 0}])
        self.assertEqual(p["enableCfs"], 1)

    def test_gcode_tail_plain_and_gzip(self):
        body = ("G1 X1\n" * 50000 + "; filament_colour = #FF0000;#00FF00\n; filament_type = PLA;PETG\n").encode()
        for data in (body, gzip.compress(body)):
            tail = w.gcode_tail_text(io.BytesIO(data), keep=2000)
            self.assertTrue(tail.endswith("PLA;PETG\n"))
            self.assertLessEqual(len(tail), 2000)
        s = w.parse_settings_text(w.gcode_tail_text(io.BytesIO(gzip.compress(body))))
        self.assertEqual(s.get("filament_type"), "PLA;PETG")

    def test_gcode_tail_size_limit(self):
        with self.assertRaises(RuntimeError):
            w.gcode_tail_text(io.BytesIO(b"x" * 300000), limit=100000)

    def test_cloud_file_settings_only_creality_hosts(self):
        class Opener:
            def __init__(self): self.opened = []
            def open(self, req, timeout=0):
                self.opened.append(req.full_url)
                return io.BytesIO(b"; filament_type = ABS\n")
        o = Opener()
        for bad in ("http://" + w._FILE_HOSTS[0] + "/a.gcode", "https://evil.example/a.gcode", "file:///c:/x"):
            with self.assertRaises(RuntimeError):
                w.cloud_file_settings(bad, o)
        self.assertEqual(o.opened, [])
        good = "https://" + w._FILE_HOSTS[0] + "/a.gcode"
        self.assertEqual(w.cloud_file_settings(good, o).get("filament_type"), "ABS")


class Filament(unittest.TestCase):
    def test_plate_usage_from_orca_settings(self):
        cfg = {"filament used [g]": "12.40, 0.00, 3.10", "filament used [mm]": "4100.2, 0, 1000",
               "filament_settings_id": '"Generic PLA";"Unused";"Hyper PETG"',
               "filament_type": "PLA;PLA;PETG", "filament_cost": "20,0,24.5"}
        u = w.plate_usage(cfg)
        self.assertEqual(u["grams"], [12.4, 3.1])                 # unused filament left out
        self.assertEqual(u["names"], ["Generic PLA", "Hyper PETG"])
        self.assertEqual(u["costs"], [20.0, 24.5])
        self.assertEqual(w.plate_usage({"total filament used [g]": "7.5"})["grams"], [7.5])
        self.assertEqual(w.plate_usage({}), {})

    def test_lan_job_exact(self):     # shape seen on Larry
        job = {"filename": "sub/Rear_brace.gcode", "status": "completed", "start_time": 1700000000,
               "filament_used": 8000.0,
               "metadata": {"filament_total": 8000.0, "filament_weight_total": 83.26, "filament_type": "ABS",
                            "filament_name": "Generic ABS"}}
        u = w.lan_job_usage(job)
        self.assertEqual(u["grams"], [83.26])
        self.assertEqual(u["name"], "Rear_brace.gcode")
        self.assertEqual(u["status"], "Done")
        self.assertFalse(u["est"])
        half = w.lan_job_usage({**job, "status": "cancelled", "filament_used": 4000.0})
        self.assertAlmostEqual(half["grams"][0], 41.63, places=2)
        self.assertEqual(half["status"], "Cancelled")
        over = w.lan_job_usage({**job, "filament_used": 20000.0})
        self.assertAlmostEqual(over["grams"][0], 83.26 * 1.05, places=2)   # capped

    def test_lan_job_estimate_and_split(self):
        u = w.lan_job_usage({"filament_used": 1000.0, "status": "klippy_shutdown", "metadata": {"filament_type": "PETG"}})
        self.assertTrue(u["est"])
        self.assertAlmostEqual(u["grams"][0], 1000 * 3.14159 * 0.875 ** 2 / 1000 * 1.27, places=1)
        self.assertEqual(u["status"], "Failed")
        u = w.lan_job_usage({"filament_used": 100.0, "metadata": {
            "filament_total": 100.0, "filament_weight_total": 30.0, "filament_weights": [10, 20],
            "filament_name": "A;B", "filament_type": "PLA;PETG"}})
        self.assertEqual(u["grams"], [10.0, 20.0])
        self.assertEqual(u["types"], ["PLA", "PETG"])
        self.assertIsNone(w.lan_job_usage({"filament_used": 0}))

    def test_collect_usage_priority_and_dedupe(self):
        now = time.time()
        printers = [{"deviceName": "larry", "name": "Larry"}, {"deviceName": "chris", "name": "Chris"},
                    {"deviceName": "sparky", "name": "Sparky"}]
        lan = {"larry": {"moonraker": "http://192.168.50.157:7125"}}

        def getter(url, limit=0):
            self.assertIn("/server/history/list", url)
            return "application/json", ('{"result":{"jobs":[{"filename":"k.gcode","status":"completed",'
                                        f'"start_time":{now - 100},"filament_used":1000,'
                                        '"metadata":{"filament_total":1000,"filament_weight_total":10}}]}}').encode()
        cloud = [{"dn": "chris", "printer": "Chris", "name": "c.gcode", "start": now - 3600, "grams": 48.0},
                 {"dn": "larry", "printer": "Larry", "name": "dup", "start": now - 50, "grams": 9.0}]
        logged = [{"dn": "chris", "start": now - 3000, "name": "c.gcode", "grams": [47], "mm": [1], "names": [""],
                   "types": [""], "costs": [0]},                                 # same print as the cloud's
                  {"dn": "sparky", "start": now - 200, "name": "s.gcode", "grams": [5], "mm": [1600],
                   "names": ["PLA x"], "types": ["PLA"], "costs": [0]},
                  {"dn": "larry", "start": now - 10, "name": "l.gcode", "grams": [99]}]   # Klipper wins
        recs, notes = w.collect_usage(printers, lan, cloud, logged, now - 86400, getter)
        self.assertEqual(notes, [])
        self.assertEqual(sorted((r["printer"], r["source"]) for r in recs),
                         [("Chris", "cloud"), ("Larry", "klipper"), ("Sparky", "workbench")])

    def test_collect_usage_reports_unreachable_klipper(self):
        def getter(url, limit=0):
            raise OSError("timed out")
        recs, notes = w.collect_usage([{"deviceName": "larry", "name": "Larry"}],
                                      {"larry": {"moonraker": "http://1.2.3.4:7125"}}, [], [], 0, getter)
        self.assertEqual(recs, [])
        self.assertIn("Larry", notes[0])

    def test_price_order(self):
        price = w.make_price_for({"Mine": 30, "Both": 25, "type:PLA": 15}, {"Both": 20, "Orca": 22})
        self.assertEqual(price("Both", "PLA", 10), 25)      # your price first
        self.assertEqual(price("Orca", "PLA", 10), 22)      # then Orca's preset
        self.assertEqual(price("Other", "PLA", 10), 10)     # then the file's
        self.assertEqual(price("Other", "pla", None), 15)   # then your price for the type
        self.assertIsNone(price("Other", "ABS", None))
        self.assertEqual(w.clean_prices({"a": "20", "b": -1, "c": "x", "": 5}), {"a": 20.0})

    def test_summary(self):
        now = time.mktime((2026, 12, 22, 12, 0, 0, 0, 0, -1))
        day = 86400
        usage = [
            {"printer": "Larry", "start": now - day, "grams": [100.0], "names": ["Generic PLA"], "types": ["PLA"],
             "costs": [], "mm": 33000.0, "est": False, "name": "a", "status": "Done", "source": "klipper"},
            {"printer": "Chris", "start": now - 20 * day, "grams": [50.0, 50.0], "names": ["", "Hyper PETG"],
             "types": ["ABS", "PETG"], "costs": [0, 24.0], "mm": 0.0, "est": True, "name": "b", "status": "",
             "source": "workbench"},
            {"printer": "Larry", "start": now - 200 * day, "grams": [999.0], "names": ["x"], "types": ["PLA"],
             "costs": [], "mm": 0.0, "est": False, "name": "old", "status": "", "source": "klipper"}]
        s = w.filament_summary(usage, w.make_price_for({}, {"Generic PLA": 20}), now)
        self.assertEqual(s["windows"]["7"]["prints"], 1)
        self.assertEqual(s["windows"]["7"]["g"], 100.0)
        self.assertEqual(s["windows"]["7"]["m"], 33.0)
        self.assertEqual(s["windows"]["7"]["cost"], 2.0)
        w30 = s["windows"]["30"]
        self.assertEqual((w30["prints"], w30["g"], w30["cost"], w30["unpriced"], w30["est"]), (2, 200.0, 3.2, 50.0, 1))
        self.assertEqual([p["printer"] for p in w30["printers"]], ["Chris", "Larry"])
        self.assertEqual([m["month"] for m in s["months"]][:2], ["2026-12", "2026-11"])
        self.assertEqual(len(s["months"]), 6)
        self.assertEqual(s["months"][0]["prints"], 2)          # 21 and 2 December
        self.assertEqual({f["key"] for f in s["filaments"]}, {"Generic PLA", "type:ABS", "Hyper PETG"})
        self.assertEqual(next(f for f in s["filaments"] if f["key"] == "Hyper PETG")["filePrice"], 24.0)
        self.assertEqual(s["recent"][0]["name"], "a")


class Timelapses(unittest.TestCase):
    def test_lan_pairs_videos_with_covers(self):    # shape seen on Larry
        files = [{"path": "timelapse_a.mp4", "size": 3000, "modified": 200},
                 {"path": "timelapse_a.jpg", "size": 10, "modified": 200},
                 {"path": "timelapse b.mp4", "size": 4000, "modified": 300},
                 {"path": "notes.txt", "modified": 400}, {"path": "../x.mp4", "modified": 500}]
        import json
        getter = lambda url, limit=0: ("application/json", json.dumps({"result": files}).encode())
        t = w.lan_timelapses({"moonraker": "http://192.168.50.157:7125"}, getter)
        self.assertEqual([v["name"] for v in t], ["timelapse b.mp4", "timelapse_a.mp4"])
        self.assertEqual(t[1]["cover"], "timelapse_a.jpg")
        self.assertEqual(t[0]["cover"], "")
        self.assertEqual(t[0]["url"], "http://192.168.50.157:7125/server/files/timelapse/timelapse%20b.mp4")
        self.assertEqual(w.lan_timelapses({}), [])

    def test_lan_cover(self):
        jpg = b"\xff\xd8\xff\xe0" + b"0" * 20
        url = []
        getter = lambda u, limit=0: (url.append(u), ("image/jpeg", jpg))[1]
        d = w.lan_cover({"moonraker": "http://m"}, "a b.jpg", getter)
        self.assertTrue(d.startswith("data:image/jpeg;base64,"))
        self.assertEqual(url, ["http://m/server/files/timelapse/a%20b.jpg"])
        for bad in ("../a.jpg", "a.mp4"):
            with self.assertRaises(ValueError):
                w.lan_cover({"moonraker": "http://m"}, bad, getter)

    def test_parse_cloud_videos(self):   # made up: reply shape not confirmed
        res = {"result": {"list": [
            {"fileName": "v1.mp4", "videoUrl": "https://file.crealitycloud.com/v1.mp4", "createTime": 1700000000000,
             "coverUrl": "https://file.crealitycloud.com/v1.jpg", "fileSize": 123},
            {"name": "v2", "url": "http://insecure/v2.mp4"},
            {"title": "v3", "playUrl": "https://x.aliyuncs.com/v3.mp4", "ctime": 1700000500, "cover": "http://no"}]}}
        v = w.parse_cloud_videos(res)
        self.assertEqual([x["name"] for x in v], ["v3", "v1.mp4"])
        self.assertEqual(v[1]["time"], 1700000000)
        self.assertEqual(v[0]["cover"], "")
        self.assertEqual(w.parse_cloud_videos({"result": [{"url": "https://a.creality.com/z.mp4"}]})[0]["name"], "z.mp4")
        self.assertEqual(w.parse_cloud_videos({}), [])

    def test_video_url_ok(self):
        lan = {"larry": {"moonraker": "http://192.168.50.157:7125"}}
        self.assertTrue(w.video_url_ok("http://192.168.50.157:7125/server/files/timelapse/a.mp4", lan))
        self.assertFalse(w.video_url_ok("http://192.168.50.157:7125/server/files/config/printer.cfg", lan))
        self.assertFalse(w.video_url_ok("http://192.168.50.157:7125/server/files/timelapse/../config/x", lan))
        self.assertFalse(w.video_url_ok("http://192.168.50.99/server/files/timelapse/a.mp4", lan))
        self.assertTrue(w.video_url_ok("https://file.crealitycloud.com/a.mp4", lan))
        self.assertFalse(w.video_url_ok("http://file.crealitycloud.com/a.mp4", lan))
        self.assertFalse(w.video_url_ok("https://crealitycloud.com.evil.example/a.mp4", lan))


class Alerts(unittest.TestCase):
    def test_off_means_quiet_but_remembers(self):
        sent, on = [], [False]
        sw = w.StateWatcher(notify=lambda lvl, t: sent.append(t), enabled=lambda: on[0])
        p = {"deviceName": "dn", "name": "Larry", "online": True, "file": "a.gcode"}
        sw.feed([{**p, "label": "Printing"}])
        self.assertEqual(sw.feed([{**p, "label": "Complete"}]), [])
        on[0] = True
        self.assertEqual(sw.feed([{**p, "label": "Complete"}]), [])   # no change while off was remembered
        sw.feed([{**p, "label": "Printing"}])
        self.assertEqual(len(sw.feed([{**p, "label": "Paused"}])), 1)
        self.assertEqual(len(sent), 1)

    def test_extra_text_for_the_queue(self):
        sent = []
        sw = w.StateWatcher(notify=lambda lvl, t: sent.append(t), extra=lambda dn, label: ". Next: b.gcode")
        p = {"deviceName": "dn", "name": "Larry", "online": True, "file": "a.gcode"}
        sw.feed([{**p, "label": "Printing"}])
        sw.feed([{**p, "label": "Complete"}])
        self.assertTrue(sent[0].startswith("Larry: print finished (a.gcode)"))
        self.assertTrue(sent[0].endswith(". Next: b.gcode"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
