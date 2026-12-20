"""The G-code library's print button against a fake Creality Cloud: no network, no printer.

Run:            python tests/test_reprint.py
Older version:  python tests/test_reprint.py "dev/old_v1.4.0.py"
                (the tests named BUG must FAIL there; that proves they can see the bug)

The filament list's shape was read from Creality Print 7.2's send page: cId = CFS slot, filamentId = G-code tool.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "..", "Creality_Cloud_Browser_any_any.py")
if len(sys.argv) > 1 and sys.argv[1].endswith(".py"):
    SOURCE = sys.argv.pop(1)

sys.dont_write_bytecode = True
sys.modules["orca"] = types.SimpleNamespace(
    base=object, plugin=lambda c: c, host=types.SimpleNamespace(),
    pages=types.SimpleNamespace(PagesPluginCapabilityBase=object))
spec = importlib.util.spec_from_file_location("browser", SOURCE)
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

PINK = {"index": 0, "slot": "T1A", "cId": "T1A", "type": "PLA", "color": "#FF80C0"}
RED = {"index": 1, "slot": "T1C", "cId": "T1C", "type": "PLA", "color": "#F00000"}


class ReprintTest(unittest.TestCase):
    def setUp(self):
        self.real, self.sent, self.err = b.cxy_post_json, [], io.StringIO()
        b.cxy_post_json = lambda path, payload, *a: self.sent.append((path, payload)) or {"code": 0}

    def tearDown(self):
        b.cxy_post_json = self.real

    def reprint(self, rows):
        with contextlib.redirect_stderr(self.err):
            ok, _ = b.reprint_gcode("UID-9", "SECRET-TOKEN", "DUID-9", "printer-1", "gcode-1", "Cube.gcode", rows)
        self.assertTrue(ok)
        self.assertEqual(len(self.sent), 1)
        return self.sent[0][1]

    def tools(self, rows):
        return [(f["filamentId"], f["cId"]) for f in self.reprint(rows)["filamentsList"]]

    def test_BUG_second_filament_goes_to_the_slot_that_was_picked(self):
        p = self.reprint([RED, PINK])
        self.assertEqual(p["filamentsList"], [
            {"cId": "T1A", "filamentId": "T1A", "filamentType": "PLA", "filamentsColor": "#FFFF80C0"},
            {"cId": "T1C", "filamentId": "T1B", "filamentType": "PLA", "filamentsColor": "#FFF00000"}])
        self.assertEqual(p["enableCfs"], 1)

    def test_BUG_unused_filament_does_not_shift_the_tools(self):
        self.assertEqual(self.tools([PINK, dict(RED, index=2, slot="T1B", cId="T1B")]), [("T1A", "T1A"), ("T1C", "T1B")])

    def test_BUG_fifth_filament_is_the_second_box(self):
        self.assertEqual(self.tools([dict(PINK, index=4)]), [("T2A", "T1A")])

    def test_without_cfs_no_mapping_is_sent(self):
        for rows in ([], None):
            self.sent.clear()
            p = self.reprint(rows)
            self.assertNotIn("filamentsList", p)
            self.assertNotIn("enableCfs", p)

    def test_BUG_log_shows_the_mapping_but_no_account_details(self):
        p = self.reprint([PINK, RED])
        text = self.err.getvalue()
        self.assertIn("filamentsList: ", text)
        self.assertEqual(json.loads(text.split("filamentsList: ")[1]), p["filamentsList"])
        for secret in ("SECRET-TOKEN", "UID-9", "DUID-9", "printer-1"):
            self.assertNotIn(secret, text)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_BUG_page_sends_the_files_colour_not_the_spools(self):
        func = re.search(r"function libCfsMap\(\)\{.*?\n\}", b.PAGE_HTML, re.S).group(0)
        js = ('const lib={cfs:{available:true,slots:[{slot:"T1C",cId:"T1C",type:"PLA",color:"#FF0000"}],'
              'filaments:[{index:1,type:"PLA",color:"#F00000"}]}};'
              'const document={querySelectorAll:()=>[{value:"T1C",dataset:{index:"1"}}]};'
              + func + ';console.log(JSON.stringify(libCfsMap()))')
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [RED])

    def test_BUG_heading_shows_the_version(self):
        with open(SOURCE, encoding="utf-8") as f:
            version = re.search(r'^# version = "(.+)"', f.read(), re.M).group(1)
        page = b.CrealityCloudBrowserPage().get_ui() if hasattr(b, "CrealityCloudBrowserPage") else b.PAGE_HTML
        self.assertIn(f">v{version}</span>", page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
