"""Portuguese (Brazil) translation, 1.7.0: no OrcaSlicer, no network, no files written.

Run:  python tests/test_language.py

Uses the checks shared by all the plugins (_shared/i18n_check.py): English stays exactly as before, every
text on the page, in the page's code and in the plugin's messages has a Portuguese line, real messages come
out fully in Portuguese, and the Language setting (Auto / English / Português) is saved with the settings.

Printer names, file names, G-code and the log stay as they are.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "_shared"))
import i18n_check  # noqa: E402

PLUGIN = os.path.join(HERE, "..", "Workbench_for_Creality_Cloud_any_any.py")

# Names that are the same in both languages.
SAME = {"Creality Cloud Workbench", "📹 Creality Cloud ↗", "Macros", "Home", "Klipper", "Klipper:", "Creality Cloud",
        "Raspberry Pi (CrealityBridge)", "Login HTTP {x}: {x}"}

# Not text (a CSS value), and templates whose parts change the wording (singular/plural, optional pieces).
# Each one has full lines in the table instead, and real examples in REAL below.
IGNORE = {
    "background:{x}", "Signed in{x}.", "Error{x}", "Camera{x}", "Really start {x} print{x}?{x}",
    "{x} files{x}, read {x}.", ", and ≈ marks {x} print{x} worked out from length (1.75 mm, usual density) because the file had no weight",
}

# Messages as the tab really shows them.
REAL = [
    "Signed in.",
    "Signed in as royal.",
    "Error code 2001",
    "Camera · Larry cam",
    "1 file on the printer",
    "12 files on the printer",
    "Really start 1 print?",
    "Really start 3 prints? (1 not what it was sliced for)",
    "Add to queue",
    "Add to 1 queue",
    "Add to 3 queues",
    "Print on 1 printer",
    "Print on 2 printers",
    "Print on printers",
    "12 files, read 3:45 pm.",
    "60 files so far (newest first), read 3:45 pm.",
    "From your Creality Cloud print history (120 prints read, back to 1/9/2026).",
    "Updated 3:45 pm.",
    "Other printers count prints sent from Workbench, using the slicer's figure for the whole file, "
    "and ≈ marks 2 prints worked out from length (1.75 mm, usual density) because the file had no weight.",
    "Alerts on",
    "Off: pop-ups inside Orca's window when a print finishes, fails or pauses (a JKS prompt or a filament runout "
    "pauses too). Workbench checks once a minute while this is on, even with this tab closed.",
    "Starting Cube.gcode on Chris…",
    "Nozzle 210/210°C · Bed 60/60°C",
    "Humidity 41%",
    "Box 2",
    "Files on the printer (37)",
    "18 of 240 loaded",
    "Found Klipper (Moonraker) and a camera.",
    "Found a camera.",
    "Sent Cube.gcode to Chris · CFS 1A PLA, 2B PETG.",
    "The printer is downloading the file 45%…",
    "Chris isn't ready (Printing). Nothing was started.",
    "Nozzle to 210°C",
    "Bed heater off",
    "Case fan 40%",
    "Homing all axes",
    "Moving Z 10 mm",
    "Skipping Part_3",
    "Light on failed: Creality API error (500): busy",
    "The queue is full (50 prints).",
    "Pick a temperature from 0 to 300°C.",
]
# Names inside those examples that stay as they are.
KEEP = {"royal", "Larry cam", "Cube", "Chris", "Klipper (Moonraker)", "Part_3", "busy", "PLA", "PETG", "pm"}

LanguageTests = i18n_check.make_tests(PLUGIN, same=SAME, ignore=IGNORE, real=REAL, keep_english=KEEP, raises=True,
                                      extra_calls=("_job", "_signed_in_msg", "_fail"), page_class="WorkbenchPage")


class OrcaPopUpsFollowTheTab(unittest.TestCase):
    """The pop-ups Workbench shows when a print finishes, fails or pauses come out in the tab's language."""
    mod = LanguageTests.module

    def _notes(self):
        m, shown = self.mod, []
        watch = m.StateWatcher(notify=lambda level, text: shown.append(text))
        watch.feed([{"deviceName": "d1", "name": "Chris", "online": True, "label": "Printing", "file": "Cube.gcode"}])
        watch.feed([{"deviceName": "d1", "name": "Chris", "online": True, "label": "Complete", "file": "Cube.gcode"}])
        return shown

    def test_both_languages(self):
        m = self.mod
        try:
            m._set_ui_lang("pt")
            pt = self._notes()
            m._set_ui_lang("en")
            en = self._notes()
        finally:
            m._set_ui_lang("en")
        self.assertTrue(en and pt, "no pop-up was made")
        self.assertIn("print finished", en[0])
        self.assertIn("impressão concluída", pt[0])
        self.assertIn("Chris", pt[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
