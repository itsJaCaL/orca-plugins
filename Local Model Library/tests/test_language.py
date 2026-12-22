"""Portuguese (Brazil) translation, 1.6.0: no OrcaSlicer, no files written.

Run:  python tests/test_language.py

Uses the checks shared by all the plugins (_shared/i18n_check.py): English stays exactly as before, every
text on the tab, in the tab's code and in the plugin's messages has a Portuguese line, real messages come
out fully in Portuguese, and the Language setting (Auto / English / Português) is saved with the settings.
File and folder names stay exactly as they are on disk.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "_shared"))
import i18n_check  # noqa: E402

PLUGIN = os.path.join(HERE, "..", "Local_Model_Library_any_any.py")

SAME = {"Local Model Library"}

# Code words and CSS classes, and the reasons a preview couldn't be made (only written to the log).
IGNORE = {"use strict", "badge zip", "badge cloud", "btn primary",
          "flat profile", "loop doesn't sit on the surface", "loop goes round the tube", "bad knots",
          "archive member too large for a preview", "STEP too large for a preview", "{x} too large for a preview"}

# Real messages, built the way the tab builds them.
REAL = [
    "1,234 models indexed · updated 5 min ago",
    "12 models indexed · updated just now",
    "Full scan… 40 folders, 1,234 models",
    "Checking for new files… 3 folders, 12 models",
    "Making previews: 3 of 20",
    "Sending 2 model(s) to the plate…",
    "Add 3 to plate",
    "Scan finished: 1,234 models in 12.5s.",
    "Finds everything on C:, D:, skipping Windows, program and game folders.",
    "⚠ OrcaSlicer blocked 2 folder(s) (hover to see which). Orca always protects some paths; their models are"
    " skipped.",
    "load failed: [Errno 2] missing",
]
KEEP = {"1,234", "Errno", "missing", "load", "C:, D:"}

LanguageTests = i18n_check.make_tests(PLUGIN, same=SAME, ignore=IGNORE, real=REAL, keep_english=KEEP,
                                      raises=True, page_class="LocalModelLibraryPage")


class StatusLinePieces(unittest.TestCase):
    def test_cancelled_and_offline_are_their_own_pieces(self):
        src = i18n_check._read(PLUGIN)
        self.assertIn('t.append(" (last scan was cancelled)")', src)
        self.assertIn("if(p.current) txt.append(", src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
