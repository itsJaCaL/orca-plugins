"""Portuguese (Brazil) translation, 1.5.0: no OrcaSlicer, no network, no files written.

Run:  python tests/test_language.py

Uses the checks shared by all the plugins (_shared/i18n_check.py): English stays exactly as before, every
text on the page, in the page's code and in the plugin's messages has a Portuguese line, real messages come
out fully in Portuguese, and the Language setting (Auto / English / Português) is saved with the settings.
Model names, descriptions and tags from Creality Cloud stay as Creality sends them.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "_shared"))
import i18n_check  # noqa: E402

PLUGIN = os.path.join(HERE, "..", "Creality_Cloud_Browser_any_any.py")

# Names that are the same in both languages, and Creality's own tag names.
SAME = {"Creality Cloud Browser", "Model Browser for Creality Cloud", "Premium / VIP", "Premium", "Moki", "Fidget",
        "⬇ Downloads"}

# Search words sent to Creality Cloud (never shown) and holiday names matched against Creality's tags.
IGNORE = {"easy to print", "tech digital", "printer upgrade", "art sculpture", "fidget toy", "diy organizer",
          "household holder", "keychain wearable", "organizer box", "mother's day", "father's day"}

# Real messages, built the way the plugin builds them.
REAL = [
    "Signed in as Russell!",
    "Imported Benchy.3mf onto your OrcaSlicer build plate!",
    "Downloaded to C:/Users/x/Downloads/Benchy.3mf, but plate import failed: bad zip",
    "Creality API error (401): token expired",
    "Page 2 of 5",
    "Showing 48 models",
    "External spool · PLA",
]
KEEP = {"Russell", "Benchy.3mf", "bad zip", "token expired", "PLA"}

LanguageTests = i18n_check.make_tests(PLUGIN, same=SAME, ignore=IGNORE, real=REAL, keep_english=KEEP,
                                      raises=True, page_class="CrealityCloudBrowserPage")

if __name__ == "__main__":
    unittest.main(verbosity=1)
