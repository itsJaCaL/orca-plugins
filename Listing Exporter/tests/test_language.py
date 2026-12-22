"""Portuguese (Brazil) translation, 1.2.0: no OrcaSlicer, no files written.

Run:  python tests/test_language.py

Uses the checks shared by all the plugins (_shared/i18n_check.py): English stays exactly as before, every
text on the page, in the page's code and in the plugin's messages has a Portuguese line, real messages come
out fully in Portuguese, and the Language setting (Auto / English / Português) is saved with the settings.

The listings themselves (the text you copy or post) stay in English: the page builds them in its code and
shows them in text boxes, which are never translated. Those pieces are in IGNORE below.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "_shared"))
import i18n_check  # noqa: E402

PLUGIN = os.path.join(HERE, "..", "Listing_Exporter_any_any.py")

# Names that are the same in both languages: sites, formats and licence codes.
SAME = {"Listing Exporter", "Gadgets", "Links", "Tags", "Client ID", "Printables", "MakerWorld", "Creality Cloud", "Thingiverse", "Cults3D", "Markdown", "MakerWorld Export",
        "Total", "Item: {title}", "Material: {list}", "CC BY 4.0", "CC BY-SA 4.0", "CC BY-NC 4.0", "CC BY-NC-SA 4.0", "CC BY-ND 4.0", "CC BY-NC-ND 4.0"}

# Listing text (copied or posted, stays English), the sites' own category names, and CSS class names.
IGNORE = {
    "{x}{x}px \"Segoe UI\", Arial, sans-serif",  # the quote picture's font
    "no supports", ", {x} mm nozzle", "(first layer {x} mm)", ", top {x} / bottom {x} layers", "None needed",
    "{x} mm tall", "Untitled", "Print time: {x}", "none needed", "Supports: {x}", "Colours: {x}", "At a glance",
    "{x}, ready to print.", "Printer: {x}", "Yes", "Rafts: {x}", "Resolution: {x} mm", "Infill: {x}",
    "Filament brand: {x}", "Filament color: {x}", "Filament material: {x}", "Notes: {x}",
    "3D Printers / 3D Printer Parts", "3D Printer Parts", "3D Printers / 3D Printer Accessories",
    "3D Printer Accessories", "3D Printers / Test Models", "Test Models", "Art & Design / Other",
    "Other Art Models", "Fashion", "Fashion / Cosplay", "Other Props & Cosplays", "Learning",
    "Education / Other", "Other Education Models", "Fashion / Other", "Other Fashion Models",
    "Household / Other", "Hobby", "Hobbies & DIY / Other", "Other Hobby & DIY", "Other House Models", "Models",
    "Miniatures / Other", "Other Miniatures", "Organizers", "Household / Tools & Spare Parts", "Other Tools",
    "Toys & Games", "Toys & Games / Other", "Other Toys & Games", "Other",
    "btn small", "badge auto", "card helper", "btn small primary",
}

# Real messages, built the way the plugin builds them.
REAL = [
    "Thingiverse doesn't offer \"Standard Digital File License\". Pick another licence on the left"
    " (for example CC BY-NC-SA 4.0).",
    "Port 12345 is busy, so Thingiverse can't send you back ([WinError 10048] in use). Close whatever uses it"
    " and try again.",
    "Signed in to Thingiverse as @royal.",
    "Uploading Cube.stl (2/3)…",
    "Couldn't make Cube.stl: no mesh",
    "No sliced plate found. Slice a plate in OrcaSlicer, then press ⟳ Refresh.",
]
KEEP = {"Standard Digital File License", "WinError", "in use", "as @royal", "Cube", "no mesh"}

LanguageTests = i18n_check.make_tests(PLUGIN, same=SAME, ignore=IGNORE, real=REAL, keep_english=KEEP,
                                      raises=True, page_class="ListingExporterPage")


class ListingsStayEnglish(unittest.TestCase):
    def test_copy_everything_uses_the_english_field_names(self):
        src = i18n_check._read(PLUGIN)
        self.assertIn("f.dataset.name = name", src)
        self.assertIn("${f.dataset.name}", src)

    def test_hint_is_redone_when_the_language_changes(self):
        src = i18n_check._read(PLUGIN)
        self.assertIn('if (rlI18nMessage(msg)) { $("hint").innerHTML = T(PLATFORMS[PLATFORM].hint); QFIL_FOR = ""; qRender(); return; }', src)


class BrowserPagesFollowTheTab(unittest.TestCase):
    """The pages Listing Exporter serves to the web browser (after the Thingiverse sign-in, and its helper
    address) come out in the tab's language."""
    mod = LanguageTests.module

    def test_both_languages(self):
        m = self.mod
        pages = ((m._TV_DONE_PAGE, m._TV_DONE_TEXTS), (m._HELPER_INFO_PAGE, m._HELPER_INFO_TEXTS))
        try:
            m._set_ui_lang("pt")
            for page, texts in pages:
                out = m._in_ui_language(page, texts)
                for t in texts:
                    self.assertIn(t, page)
                    self.assertNotEqual(m.tr(t, "pt"), t, t)
                    self.assertNotIn(t, out)
                self.assertNotIn('"', "".join(m.tr(t, "pt") for t in texts))  # they sit inside JS strings
            self.assertIn("Conectado ao Thingiverse", m._in_ui_language(*pages[0]))
            m._set_ui_lang("en")
            for page, texts in pages:
                self.assertEqual(m._in_ui_language(page, texts), page)
        finally:
            m._set_ui_lang("en")


if __name__ == "__main__":
    unittest.main(verbosity=1)
