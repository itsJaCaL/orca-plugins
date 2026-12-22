"""Portuguese (Brazil) translation, 1.2.0: no OrcaSlicer, no files written.

Run:  python tests/test_language.py

Uses the checks shared by all the plugins (_shared/i18n_check.py): English stays exactly as before, every
text on the page, in the page's code and in the plugin's messages has a Portuguese line, real messages come
out fully in Portuguese, and the Language setting (Auto / English / Português) is saved with the settings.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "_shared"))
import i18n_check  # noqa: E402

PLUGIN = os.path.join(HERE, "..", "Creality_Profile_Bridge_any_any.py")

# Names that are the same in both languages.
SAME = {"Creality Print Profile Bridge", "Profile Bridge for Creality Print", "Orca", "Multimaterial"}

# Real messages, built the way the plugin builds them.
REAL = [
    "Saved & Imported 'Creality K2 Plus 0.4 nozzle' -> C:/Users/x/AppData/Roaming/OrcaSlicer/user/default/machine/K2.json"
    " (Restart OrcaSlicer or refresh presets to see it).",
    "Saved & Imported 3 filament profile(s) -> C:/x/filament (Restart OrcaSlicer to see them).",
    "Writing all 3 filament profiles to OrcaSlicer...",
    "Loaded 12 profiles into memory buffer. Target: C:/x/user/default",
    "Saved as a standalone filament with all of 'Hyper PLA' filled in, because OrcaSlicer doesn't have Creality"
    " Print's presets and skips filaments whose parent is missing. (Parent profile not found in Creality Print's"
    " system folder: only your own changes are included.)",
    "Scan failed: [Errno 2] No such file or directory",
    "Normalized percentage 95% -> 0.95",
    "Converted Creality flush length (120 mm) -> OrcaSlicer flush multiplier (1.2).",
    "Mapped Creality 'support_style' -> OrcaSlicer 'tree_hybrid'.",
]
KEEP = {"Hyper PLA", "Creality K2 Plus 0.4 nozzle", "Errno", "No such file or directory", "support_style",
        "tree_hybrid", "Print's"}

LanguageTests = i18n_check.make_tests(PLUGIN, same=SAME, real=REAL, keep_english=KEEP,
                                      page_class="CrealityProfileBridgePage")


class FilterFindsPortugueseNames(unittest.TestCase):
    def test_filter_also_matches_the_translated_label(self):
        src = i18n_check._read(PLUGIN)
        self.assertIn("T(label).toLowerCase().includes(q)", src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
