"""Portuguese (Brazil) translation, 1.5.0: no OrcaSlicer, no files written.

Run:  python tests/test_language.py

Uses the checks shared by all the plugins (_shared/i18n_check.py): English stays exactly as before, every
text on the tab, in the tab's code and in the plugin's messages has a Portuguese line, real messages come
out fully in Portuguese, and the Language setting (Auto / English / Português) is saved with the tab's
settings. The G-code the plugin writes (the "; FlowTemp" comments) and its log stay in English.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "_shared"))
import i18n_check  # noqa: E402

PLUGIN = os.path.join(HERE, "..", "Dynamic_Flow_Temp_any_any.py")

SAME = {"Dynamic Flow Temp", "→ Dynamic Flow Temp Adjuster."}

# Real messages, built the way the tab and the plugin build them.
REAL = [
    "Raises and lowers nozzle temperature with volumetric flow · v1.5.0",
    "Minimum (225 °C) is above Base (220 °C).",
    "It now prints at 225 °C as the base. Set Base to 225 °C or lower the minimum.",
    "Silk row: Min °C (230) is above its base (220).",
    "Keep 220 °C",
    "Generic PLA · PLA → main settings",
    "Bambu PLA Silk · PLA → Silk row",
    "12 (from 205 to 245 °C)",
    "1.2 s for 3.4 MB",
    "Added 2 row(s). Fill them in, then Save.",
    "0.4 (default)",
    "Could not look for the sliced G-code ([Errno 13] denied). If OrcaSlicer asked for permission, allow it"
    " and click Check again.",
    "Opening the viewer: 14 temperature changes. It's a preview copy, deleted when you close the viewer.",
    "slice from 14:05",
]
KEEP = {"Generic PLA", "Bambu PLA Silk", "Silk", "PLA", "Errno", "denied"}

LanguageTests = i18n_check.make_tests(PLUGIN, page_attr="TAB_HTML", same=SAME, real=REAL, keep_english=KEEP,
                                      raises=True, page_class="FlowTempTab")


class SidebarAndPopUps(unittest.TestCase):
    mod = LanguageTests.module

    def test_sidebar_page_follows_the_language(self):
        m = self.mod
        old = (m.UI_LANG, m._TAB_LANGUAGE_KNOWN)
        try:
            m._TAB_LANGUAGE_KNOWN = True
            m.UI_LANG = "pt"
            self.assertIn("As configurações ficam na aba <b>Flow Temp</b>", m.config_page())
            self.assertIn('lang="pt-BR"', m.config_page())
            m.UI_LANG = "en"
            self.assertIn("Settings are in the <b>Flow Temp</b> tab", m.config_page())
        finally:
            m.UI_LANG, m._TAB_LANGUAGE_KNOWN = old

    def test_orca_pop_up_goes_through_tr(self):
        src = i18n_check._read(PLUGIN)
        self.assertIn("ui.push_notification(lv, tr(text))", src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
