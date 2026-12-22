"""Portuguese (Brazil) translation, 1.2.0: no OrcaSlicer, no files written.

Run:  python tests/test_language.py

Uses the checks shared by all the plugins (_shared/i18n_check.py): English stays exactly as before, every
text on the tab, on the side panel, in the pages' code and in the plugin's messages has a Portuguese line,
real messages come out fully in Portuguese, and the Language setting (Auto / English / Português) is saved
with the tab's settings. The translation table lives in src/magforge/i18n.py. Orca's own menu names
(Add Negative Part, Load…, Position, Slicing Pipeline Plugin…) stay in English, as do the pause messages
written into the G-code and the values the Copy button puts on the clipboard.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
SRC = os.path.join(ROOT, "src", "magforge")
sys.path.insert(0, os.path.join(ROOT, "..", "_shared"))
import i18n_check  # noqa: E402

PLUGIN = os.path.join(SRC, "i18n.py")
APP = i18n_check._read(os.path.join(SRC, "ui", "app.html"))
DOCK = i18n_check._read(os.path.join(SRC, "ui", "dock.html"))

SAME = {"Mag", "Forge", "Ferrite", "Linear", "Circular", "Material", "Add Negative Part", "Position", "Load…",
        "Add Part", "→ Add pause.", "+ Add plugin", "MagForge pauses", "(firmware: {fw})",
        "{first}; {second}"}

IGNORE = {
    "use strict", 'type="text" style="width:90px"', 'type="number" step="0.1"',
    # what the Copy button puts on the clipboard (typed into Orca, so it stays English)
    "{x} Add negative part > {x} Size: {x} Position: {x} Rotation: {x}",
    "{x} Add negative part > Load: {x} Position: {x}",
    "FILLER {x}: Add part > {x}, size {x}, position {x}, rotation {x}",
    # pieces of longer messages: the whole messages have their own lines (see REAL)
    "· hole compensation {x} mm (allowed for)", ", {x} mm spare depth", "{x} best:", "({x}{x} mm per side{x})",
    "; {x} need a filler part first (see the card)", "{x} pocket(s) planned{x}. Add them in Orca from the cards.",
    "{x}Uses the hole that is already in the model. Nothing to add in Orca.{x}{x}",
    ", Add Negative Part → Load…, Position {x}", ", Position:", ", {x} skipped (off the face)",
    "{x} copies added{x}. Tip: tick them and use \"STL of selected\" to load them in one go.",
    "; {x} row(s) skipped: {x}", "Imported {x} magnet(s){x}.", "{x}: {x} pause(s) added{x}{x}{x}",
    "MagForge: {x}",
    # the side panel's own fault lines (for a bug report, not for the user)
    "send failed:", "Orca bridge not found.", "bad message:", "onMessage failed:", "Orca bridge not ready.",
}

REAL = [
    "Prusa MK4 0.4 nozzle · Generic PLA · layer 0.2 mm (first 0.2) · hole compensation 0.05 mm (allowed for)",
    "(+0.10 mm per side, 1.20 mm spare depth)",
    "3 pocket(s) planned; 1 need a filler part first (see the card). Add them in Orca from the cards.",
    "Found automatically: a sealed void in the model. Uses the hole that is already in the model. Nothing to add in"
    " Orca. Its pause is added. Not for a magnet? Press ✕ and it stays gone.",
    ". In the box that opens: Diameter 6.20, Height 3.40.",
    "4 copies added, 1 skipped (off the face). Tip: tick them and use \"STL of selected\" to load them in one go.",
    "Imported 5 magnet(s); 2 row(s) skipped: row 3: diameter must be a number.",
    "12:04:31: 2 pause(s) added",
    "6×3 disc selected. Click a face in the 3D view.",
    "Coupon for 10×5×2 block (press-fit)",
    "too small by 0.12 mm; off by 0.40 mm",
    "(clearance +0.10 / side, calibrated (type))",
    "Pocket(s) 2, 3 have no negative part in Orca yet. Add them, or they will not be cut.",
    "Planned 2 sealed void(s) automatically (Box, Lid). Delete any that are not for magnets.",
    "hello took too long",
    "Z 4.20 (layer 21)",
]
KEEP = {"Prusa MK4", "nozzle", "Generic PLA", "Box", "Lid", "hello", "STL", "row 3"}

LanguageTests = i18n_check.make_tests(PLUGIN, page_attr=None, page_html=APP, same=SAME, ignore=IGNORE, real=REAL,
                                      keep_english=KEEP)
LanguageTests.module.orca = sys.modules["orca"]  # plugin.py hands the module the real orca the same way


class MagForgeParts(unittest.TestCase):
    """MagForge is several modules and two pages: check the parts the shared tests don't reach."""
    mod = LanguageTests.module

    def missing(self, texts):
        return sorted({t for t in texts if t not in SAME and t not in IGNORE and self.mod.tr(t, "pt") == t})

    def test_side_panel_texts(self):
        static, dynamic, _ = i18n_check.page_texts(DOCK)
        self.assertEqual(self.missing(static + i18n_check.flatten(dynamic, self.mod.tr)), [])
        self.assertIn(i18n_check._read(os.path.join(ROOT, "..", "_shared", "i18n_block.js")), DOCK)
        self.assertIn("if (rlI18nMessage(m)) return;", DOCK)

    def test_messages_from_every_module(self):
        for fn in sorted(os.listdir(SRC)):
            if fn.endswith(".py") and fn != "i18n.py":
                src = i18n_check._read(os.path.join(SRC, fn))
                texts = i18n_check.python_texts(src, raises=True, extra_calls=("CommandError",))
                self.assertEqual(self.missing(texts), [], fn)

    def test_plugin_wiring(self):
        src = i18n_check._read(os.path.join(SRC, "plugin.py"))
        self.assertIn('i18n.i18n_page(assets.text("ui/app.html"))', src)
        self.assertIn('i18n.i18n_page(assets.text("ui/dock.html"))', src)
        self.assertIn("if i18n.i18n_on_message(self, data):", src)
        self.assertIn("f\"MagForge: {i18n.tr(text)}\"", src)

    def test_built_plugin_carries_it(self):
        built = i18n_check._read(os.path.join(ROOT, "MagForge_any_any.py"))
        self.assertTrue("# magforge/i18n.py" in built, "run: python tools/build.py")


if __name__ == "__main__":
    unittest.main(verbosity=1)
