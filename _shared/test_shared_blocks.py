"""Tests for the shared code blocks (no OrcaSlicer, no network, no printer).

    python _shared/test_shared_blocks.py

Each block is run on its own, with only the imports it says it needs, so a block that leans on something
only one plugin has fails here. Then every plugin's copy is checked against the block (build_shared.py --check).
"""
import base64
import json
import os
import re
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.parse
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import build_shared  # noqa: E402


def load_block(name: str, **extra) -> dict:
    ns = {"json": json, "os": os, "re": re, "sys": sys, "time": time, "uuid": uuid, "Path": Path,
          "base64": base64, "urllib": urllib, "threading": threading, "__file__": str(HERE / "x.py"), **extra}
    exec(compile(build_shared.block_text(name), name, "exec"), ns)
    return ns


class WorkbenchData(unittest.TestCase):
    def setUp(self):
        self.d = load_block("workbench_data", orca=types.SimpleNamespace(
            host=types.SimpleNamespace(plugin=types.SimpleNamespace(storage=lambda: ""))))
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_data_dir_is_beside_the_plugins_not_inside_one(self):
        d = self.d["wb_data_dir"]
        inst = self.root / "OrcaSlicer" / "orca_plugins" / "Workbench_for_Creality_Cloud_any_any.py"
        sub = self.root / "OrcaSlicer" / "orca_plugins" / "_subscribed" / "u1" / "Cloud_Uploader"
        want = self.root / "OrcaSlicer" / "orca_plugins" / "creality_workbench_data"
        self.assertEqual(d(str(inst)), want)
        self.assertEqual(d(str(sub)), want)          # the Uploader finds the same folder
        self.assertEqual(d(str(self.root / "elsewhere" / "plug")), self.root / "elsewhere" / "creality_workbench_data")

    def test_migrate_moves_old_files_once(self):
        old, new = self.root / "old", self.root / "new"
        old.mkdir()
        (old / "queue.json").write_text(json.dumps({"larry": []}), encoding="utf-8")
        (old / "prints_log.json").write_text("[1]", encoding="utf-8")
        new.mkdir()
        (new / "prints_log.json").write_text("[2]", encoding="utf-8")     # newer data wins
        self.assertEqual(self.d["wb_migrate"](old, new), ["queue.json"])
        self.assertEqual(json.loads((new / "queue.json").read_text()), {"larry": []})
        self.assertEqual((new / "prints_log.json").read_text(), "[2]")
        self.assertFalse((old / "queue.json").exists())
        self.assertTrue((old / "queue.json.moved").exists())
        self.assertEqual(self.d["wb_migrate"](old, new), [])
        self.assertEqual(self.d["wb_migrate"](new, new), [])

    def test_lock_between_writers(self):
        path = self.root / "queue.json"
        errors = []

        def add(n):
            try:
                for i in range(10):
                    self.d["wb_queue_add_saved"]("larry", {"kind": "cloud", "gcodeId": f"g{n}{i}",
                                                          "name": f"{n}-{i}.gcode"}, self.root)
            except Exception as exc:
                errors.append(exc)
        ts = [threading.Thread(target=add, args=(n,)) for n in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertEqual(len(json.loads(path.read_text())["larry"]), 40)    # nothing lost
        self.assertFalse(Path(str(path) + ".lock").exists())

    def test_stale_lock_is_taken_over(self):
        path = self.root / "queue.json"
        lock = Path(str(path) + ".lock")
        lock.write_text("")
        old = time.time() - 100
        os.utime(lock, (old, old))
        self.d["wb_update_json"](path, {}, lambda q: {"ok": True})
        self.assertEqual(json.loads(path.read_text()), {"ok": True})

    def test_busy_lock_times_out(self):
        path = self.root / "queue.json"
        Path(str(path) + ".lock").write_text("")
        lock = self.d["WbFileLock"](path, wait=0.2)
        with self.assertRaises(TimeoutError):
            lock.__enter__()

    def test_uploader_item_is_checked(self):
        q = self.d["wb_queue_add_saved"]("chris", {"kind": "cloud", "gcodeId": "abc", "name": "a.gcode",
                                                   "from": "uploader", "usage": {"grams": [5]}}, self.root)
        self.assertEqual(q["chris"][0]["from"], "uploader")
        with self.assertRaises(ValueError):
            self.d["wb_queue_add_saved"]("chris", {"kind": "cloud", "gcodeId": "../x", "name": "a"}, self.root)


class CfsMatch(unittest.TestCase):
    def setUp(self):
        self.c = load_block("cfs_match")

    def test_hex(self):
        h = self.c["cfs_hex"]
        self.assertEqual(h("#FF112233"), "#112233")
        self.assertEqual(h("0a1b2c3"), "#A1B2C3")
        self.assertEqual(h("#abc"), "#AABBCC")
        self.assertEqual(h("red"), "")
        self.assertEqual(h(None), "")

    def test_material_first_then_colour(self):
        slots = [{"label": "1A", "type": "PLA", "color": "#FF0000"}, {"label": "1B", "type": "PETG", "color": "#FE0000"},
                 {"label": "1C", "type": "PLA", "color": "#0000FF"}, {"label": "1D", "type": "", "color": "#FF0000"}]
        fils = [{"index": 0, "type": "PETG", "color": "#0000FF"}, {"index": 1, "type": "pla", "color": "#EE1111"},
                {"index": 2, "type": "ABS", "color": "#0011EE"}]
        got = [(f["index"], s["label"]) for f, s in self.c["cfs_pick"](fils, slots)]
        self.assertEqual(got, [(0, "1B"), (1, "1A"), (2, "1C")])     # ABS: no ABS loaded, closest colour of any
        self.assertEqual(self.c["cfs_pick"](fils, []), [])

    def test_same_as_the_old_uploader_formula(self):
        # The plugins' old auto-match code, kept here to show the shared one picks the same slots.
        def old_pick(filaments, slots):
            def rgb(h):
                try:
                    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
                except Exception:
                    return (128, 128, 128)

            def dist(a, b):
                (r1, g1, b1), (r2, g2, b2) = rgb(a), rgb(b)
                rm = (r1 + r2) / 2
                return ((2 + rm / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + (2 + (255 - rm) / 256) * (b1 - b2) ** 2) ** 0.5
            return {f["index"]: min([s for s in slots if s["type"].upper() == f["type"].upper()] or slots,
                                    key=lambda s: dist(f["color"], s["color"]))["slot"] for f in filaments}
        import random
        rnd = random.Random(7)
        col = lambda: "#%06X" % rnd.randrange(1 << 24)
        for _ in range(200):
            slots = [{"slot": i, "type": rnd.choice(["PLA", "PETG", "ABS"]), "color": col()} for i in range(4)]
            fils = [{"index": i, "type": rnd.choice(["PLA", "PETG", "TPU"]), "color": col()} for i in range(3)]
            new = {f["index"]: s["slot"] for f, s in self.c["cfs_pick"](fils, slots)}
            self.assertEqual(new, old_pick(fils, slots))


class PrinterThumbs(unittest.TestCase):
    def setUp(self):
        self.t = load_block("printer_thumbs")
        self.png = b"\x89PNG\r\n\x1a\n" + b"x" * 20

    def test_clean_file(self):
        c = self.t["pt_clean_file"]
        self.assertEqual(c("/usr/data/printer_data/gcodes/parts/a b.gcode"), "parts/a b.gcode")
        self.assertEqual(c("cube.gcode"), "cube.gcode")
        for bad in ("", "../printer.cfg", "a/../../b", "a//b", "x\x00"):
            self.assertEqual(c(bad), "")

    def test_moonraker_first(self):
        asked = []

        def getter(url, limit=0):
            asked.append(url)
            if "/server/files/metadata" in url:
                return "application/json", json.dumps({"result": {"thumbnails": [
                    {"width": 32, "relative_path": ".thumbs/a b-32x32.png"},
                    {"width": 300, "relative_path": ".thumbs/a b-300x300.png"}]}}).encode()
            return "image/png", self.png
        d = self.t["pt_file_picture"]("http://p:7125", "http://p", "parts/a b.gcode", getter)
        self.assertTrue(d.startswith("data:image/png;base64,"))
        self.assertEqual(asked[1], "http://p:7125/server/files/gcodes/parts/.thumbs/a%20b-300x300.png")

    def test_bridge_picture_when_moonraker_has_none(self):
        asked = []

        def getter(url, limit=0):
            asked.append(url)
            if "/server/files/metadata" in url:
                return "application/json", b'{"result": {"thumbnails": []}}'
            return "image/png", self.png
        self.t["pt_file_picture"]("http://p:7125", "http://p", "cube.gcode", getter)
        self.assertEqual(asked[-1], "http://p/downloads/thumbnail/mnt/UDISK/creality/local_gcode/original/cube.gcode.png")

    def test_not_a_picture_or_unreachable(self):
        self.assertEqual(self.t["pt_file_picture"]("", "http://p", "a.gcode", lambda u, l=0: ("text/html", b"<html>")), "")

        def down(url, limit=0):
            raise OSError("no route")
        self.assertEqual(self.t["pt_file_picture"]("http://p:7125", "http://p", "a.gcode", down), "")
        self.assertEqual(self.t["pt_pick_thumb"]({"thumbnails": [{"width": 1, "relative_path": "../x.png"}]}), "")


class BrowserLogin(unittest.TestCase):
    def test_block_runs_on_its_own(self):
        import http.server  # noqa: F401
        ns = load_block("browser_login", urllib=__import__("urllib.request"), webbrowser=types.SimpleNamespace(),
                        tr=lambda t: t, cxy_post_json=None, DEFAULT_HEADERS={})
        url, back = ns["browser_login_url"](18765)
        self.assertIn("client_id=", url)
        self.assertIn("localhost%3A18765", back)


class CopiesInPlugins(unittest.TestCase):
    def test_every_copy_matches_its_block(self):
        bad = [(n, p, st) for n, (_, plugins) in build_shared.BLOCKS.items() for p in plugins
               if (st := build_shared.plugin_status(n, p)) == "differs"]
        self.assertEqual(bad, [], "run: python _shared/build_shared.py")


if __name__ == "__main__":
    unittest.main(verbosity=1)
