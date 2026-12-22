"""Load the BUILT single-file plugin (MagForge_any_any.py) against a fake orca module, the way
OrcaSlicer would, and drive it: register, open the page, talk to it, slice."""
from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BUNDLE = os.path.join(ROOT, "MagForge_any_any.py")

SCRIPT = r'''
import json, os, runpy, sys, time
sys.path.insert(0, HERE)
import numpy as np
import fake_orca
sys.path.insert(0, os.path.join(ROOT, "src"))
from magforge.solids import cell, rect_polygon, regular_polygon
m = cell(rect_polygon(30, 30), regular_polygon(3.1, 64), 10, 3.1)
lo, hi = m.bbox(); c = (lo + hi) / 2
M = np.eye(4); M[:3, 3] = [100, 100, 5]
V = m.V - c
sys.path.pop(0)                        # the bundle must not need src/ on the path
for k in [k for k in sys.modules if k.startswith("magforge")]:
    del sys.modules[k]
orca, storage = fake_orca.install(meshes=[("Base", V, m.F, M, [])])
g = runpy.run_path(BUNDLE)
R = fake_orca.REGISTERED
R["plugins"][0]().register_capabilities()
out = {"plugins": len(R["plugins"]), "caps": [c.__name__ for c in R["capabilities"]], "perms": R["permissions"]}
page_cls, pipe_cls = R["capabilities"]
page = page_cls(); page.on_load()
out["dock"] = len(R["docks"])
out["ui_len"] = len(page.get_ui())
out["icon"] = os.path.exists(page.get_icon())

def ask(cmd, args=None, wait=10):
    n = len(page.sent)
    page.on_message(json.dumps({"type": "cmd", "id": 7, "cmd": cmd, "args": args or {}}))
    t = time.time()
    while len(page.sent) == n and time.time() - t < wait:
        time.sleep(0.02)
    msg = page.sent[-1]
    json.dumps(msg)                     # everything sent to the page must be JSON
    return msg
h = ask("hello")["result"]
out["printer"] = h["printer"]["printer"]
sc = ask("scene.load")["result"]
out["objects"] = [o["name"] for o in sc["objects"]]
det = ask("detect.run", {"object_id": "all"})["result"]
cav = det["objects"][0]["cavities"][0]
out["best"] = cav["best"]["magnet_id"]
add = ask("pocket.add", {"object_id": sc["objects"][0]["id"], "magnet_id": "disc-6x3", "fit": "sealed",
                         "point": [107, 107, 10], "normal": [0, 0, 1], "pole": "N"})
out["add_error"] = add.get("error")
# the user adds the negative part in Orca; Orca reports ObjectChanged
card = add["result"]["card"]
cylinder = g["_mod_pocket"].cylinder   # the plain file exposes each module as _mod_<name>
cyl = cylinder(card["size"][0], card["size"][2], 128, -card["size"][2] / 2)
NM = np.eye(4); NM[:3, 3] = card["position"]
obj0 = orca.host._model.objs[0]
obj0._v.append(type(obj0._v[0])(card["name"], cyl.V, cyl.F, NM, True, 99))
class Ev: name = "ObjectChanged"
page.on_lifecycle_event(Ev(), None)
out["status"] = [p["status"] for p in ask("pocket.list")["result"]["pockets"]]
out["pause_z"] = add["result"]["pause_z"]
bad = ask("no.such.command")
out["unknown"] = bad["error"]["code"]
crash = ask("pocket.update", {"n": 999})
out["bad_args_error"] = crash["error"]["code"]
out["missing_args_error"] = ask("pocket.update", {})["error"]["code"]
gpath = os.path.join(storage, "t.gcode")
open(gpath, "w").write("; HEADER_BLOCK_END\nM83\n;LAYER_CHANGE\n;Z:9.0\n;HEIGHT:0.2\n; printing object Base id:0 copy 0\nG1 X1 Y1 E1\n;LAYER_CHANGE\n;Z:9.2\n;HEIGHT:0.2\nG1 X2 Y1 E1\n;LAYER_CHANGE\n;Z:9.4\n;HEIGHT:0.2\nG1 X3 Y1 E1\n; CONFIG_BLOCK_START\n; gcode_flavor = klipper\n; machine_pause_gcode = PAUSE\n; print_sequence = by layer\n; CONFIG_BLOCK_END\n")
class Ctx: step = orca.slicing.Step.psGCodePostProcess; gcode_path = gpath
res = pipe_cls().execute(Ctx())
out["slice"] = [res.status.name, res.message]
text = open(gpath).read()
out["pause_before"] = text.index("PAUSE\n") < text.index(";Z:9.2")
class Ctx2: step = orca.slicing.Step.posSlice; gcode_path = None
out["other_step"] = pipe_cls().execute(Ctx2()).status.name
# language (1.2.0): the box on the tab switches the tab, the side panel and Orca's pop-ups
box = {"cfg": json.dumps({"OTHER": 1})}
page.get_config = lambda: box["cfg"]
page.save_config = lambda v: box.__setitem__("cfg", v)
page.on_message({"rl_i18n": "set_language", "language": "pt"})
out["lang_reply"] = page.sent[-1]
out["lang_saved"] = json.loads(box["cfg"])
out["dock_lang"] = [m for m in R["docks"][0].sent if m.get("type") == "rl_language"][-1]["lang"]
g["_mod_plugin"].OrcaHost().notify("info", "Pick a magnet first.")
out["note_pt"] = R["notes"][-1][1]
out["ui_has_table"] = "Escolha um ímã primeiro." in page.get_ui()
page.on_message({"rl_i18n": "set_language", "language": "en"})
g["_mod_plugin"].OrcaHost().notify("info", "Pick a magnet first.")
out["note_en"] = R["notes"][-1][1]
print("RESULT" + json.dumps(out))
'''


@unittest.skipUnless(os.path.exists(BUNDLE), "build first: python tools/build.py")
class Bundle(unittest.TestCase):
    def test_bundle_in_fake_orca(self):
        code = "HERE=%r\nROOT=%r\nBUNDLE=%r\n" % (HERE, ROOT, BUNDLE) + SCRIPT
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
        line = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT")]
        self.assertTrue(line, p.stdout + p.stderr)
        r = json.loads(line[0][6:])
        self.assertEqual(r["plugins"], 1)
        self.assertEqual(r["caps"], ["MagForgePage", "MagForgePauses"])
        self.assertEqual(r["perms"].get("threading"), True)
        self.assertEqual(len(r["perms"].get("process", [])), 1)  # the file manager, for Open folder
        self.assertEqual(set(r["perms"]), {"threading", "process"})
        self.assertEqual(r["dock"], 1)
        self.assertGreater(r["ui_len"], 10000)
        self.assertTrue(r["icon"])
        self.assertEqual(r["printer"], "Fake Printer")
        self.assertEqual(r["objects"], ["Base"])
        self.assertEqual(r["best"], "disc-6x3")
        self.assertIsNone(r["add_error"])
        self.assertEqual(r["status"], ["ok"])
        self.assertAlmostEqual(r["pause_z"], 9.2)
        self.assertEqual(r["unknown"], "unknown_command")
        self.assertEqual(r["bad_args_error"], "no_pocket")
        self.assertEqual(r["missing_args_error"], "internal")  # a crash becomes an error reply, not an exception
        self.assertEqual(r["slice"][0], "Success", r["slice"])
        self.assertTrue(r["pause_before"])
        self.assertEqual(r["other_step"], "Skipped")
        self.assertEqual(r["lang_reply"], {"type": "rl_language", "lang": "pt", "setting": "pt"})
        self.assertEqual(r["lang_saved"], {"OTHER": 1, "LANGUAGE": "pt"})
        self.assertEqual(r["dock_lang"], "pt")
        self.assertEqual(r["note_pt"], "MagForge: Escolha um ímã primeiro.")
        self.assertTrue(r["ui_has_table"])
        self.assertEqual(r["note_en"], "MagForge: Pick a magnet first.")


if __name__ == "__main__":
    unittest.main()
