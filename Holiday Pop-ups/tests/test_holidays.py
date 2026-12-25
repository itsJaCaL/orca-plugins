"""Holiday Pop-ups against a fake Orca. Run: python tests/test_holidays.py"""
import datetime
import json
import os
import sys
import unittest
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "_shared"))
import i18n_check  # noqa: E402

PLUGIN = os.path.join(HERE, "..", "Holiday_Popups_any_any.py")
h = i18n_check.load(PLUGIN)
D = datetime.date


class Language(unittest.TestCase):
    def test_both_languages(self):
        for en in h.PT_BR:
            self.assertEqual(h.tr(en, "en"), en)
            self.assertNotEqual(h.tr(en, "pt"), en)
        for lang, label in (("en", "Show a pop-up on holidays"), ("pt", "Mostrar um aviso nos feriados")):
            page = h.config_page(lang)
            self.assertIn(label, page)
            self.assertNotIn("__", page)


class Greetings(unittest.TestCase):
    def check(self, country, day, text, lang="en"):
        self.assertEqual(h.greetings_for(country, day, lang), text, (country, day))

    def test_christmas(self):
        for c in ("AU", "GB", "US", "DE", "BR"):
            self.check(c, D(2026, 12, 25), "🎄 Merry Christmas!")
        self.check("BR", D(2026, 12, 25), "🎄 Feliz Natal!", "pt")

    def test_25_december_where_christmas_is_not_a_holiday(self):
        for c in ("SA", "TR", "JP", "IL"):
            self.check(c, D(2026, 12, 25), "🎁 Happy holidays!")

    def test_others(self):
        self.check("US", D(2027, 7, 4), "🎉 Happy Independence Day!")
        self.check("AU", D(2027, 1, 1), "🎆 Happy New Year!")
        self.check("AU", D(2027, 4, 25), "📅 Today is ANZAC Day.")
        self.check("IL", D(2027, 10, 2), "🍎 Shana Tova!")
        self.assertIn("Eid Mubarak", h.next_greeting("SA", D(2027, 3, 1)))
        self.assertEqual(h.next_greeting("AU", D(2027, 8, 11)), "🎄 Merry Christmas!")
        self.assertTrue(h.next_greeting("", D(2027, 8, 11)))
        self.check("AU", D(2027, 8, 11), "")
        self.check("AU", D(2027, 3, 28), "🐣 Happy Easter!")
        self.check("BR", D(2027, 1, 1), "🎆 Feliz Ano Novo!", "pt")
        self.assertIn("Diwali", h.greetings_for("IN", D(2027, 10, 29)))

    def test_solemn_days_are_never_happy(self):
        bad = ("Memorial", "Martyr", "Genocide", "Ashura", "Good Friday", "Remembrance", "Mourning", "Yom Kippur",
               "Islamic New Year", "Death", "Souls")
        for k, n in h.NAMES:
            if any(b in n for b in bad):
                self.assertEqual(k, "n", n)

    def test_every_country_every_day_works(self):
        for c in h.HOLIDAYS:
            self.assertTrue(h.country_days(c), c)
            for d in h.country_days(c):
                self.assertTrue(h.greetings_for(c, d) and h.greetings_for(c, d, "pt"))


class PlainText(unittest.TestCase):
    def test_no_emoji_reaches_orcas_popup(self):
        got = []
        real = h.orca
        h.orca = SimpleNamespace(host=SimpleNamespace(ui=SimpleNamespace(
            NotificationLevel=SimpleNamespace(RegularNotificationLevel=1),
            push_notification=lambda level, text: got.append(text))))
        try:
            self.assertTrue(h.push_popup("🎄 Merry Christmas!"))
            self.assertTrue(h.push_popup("🎉 Happy National Day! 📅 Today is Ashura."))
            for kind, name in h.NAMES + [["c", "x"]]:
                for lang in ("en", "pt"):
                    h.push_popup(h.greeting(kind, name, lang))
            for lang in ("en", "pt"):
                h.push_popup(h.greetings_for("SA", D(2026, 12, 25), lang))
        finally:
            h.orca = real
        self.assertEqual(got[:2], ["Merry Christmas!", "Happy National Day! Today is Ashura."])
        for text in got:
            self.assertTrue(text and all(ord(c) < 0x2190 for c in text), text)


class PopUp(unittest.TestCase):
    def setUp(self):
        self.shown, self.ok, self.today = [], True, D(2026, 12, 25)
        test = self

        class Day(datetime.date):
            @classmethod
            def today(cls):
                return test.today
        self.saved = (h.datetime, h.push_popup, h.detect_country)
        h.datetime = type(sys)("dt")
        h.datetime.date = Day
        h.push_popup = lambda t: self.ok and (self.shown.append(t) or True)
        h.detect_country = lambda: "AU"
        self.cfg = "{}"

    def tearDown(self):
        h.datetime, h.push_popup, h.detect_country = self.saved

    def page(self):
        p = h.HolidayPopups()
        p.get_config = lambda: self.cfg
        p.save_config = lambda s: setattr(self, "cfg", s) or True
        return p

    def test_once_a_day_also_after_a_restart(self):
        p = self.page()
        p.on_load()
        p.on_lifecycle_event("SliceStarted", None)
        self.page().on_load()
        self.assertEqual(self.shown, ["🎄 Merry Christmas!"])

    def test_orca_left_open_past_midnight(self):
        p = self.page()
        p.on_load()
        self.today = D(2027, 1, 1)
        p.on_lifecycle_event("SliceStarted", None)
        self.assertEqual(self.shown[-1], "🎆 Happy New Year!")

    def test_tries_again_when_orca_was_not_ready(self):
        self.ok = False
        p = self.page()
        p.on_load()
        self.ok = True
        p.on_lifecycle_event("NewProject", None)
        self.assertEqual(len(self.shown), 1)

    def test_off_is_remembered_and_run_still_works(self):
        self.cfg = json.dumps({"ON": False})
        self.page().on_load()
        self.page().on_load()
        self.assertEqual(self.shown, [])
        real = h.orca
        h.orca = SimpleNamespace(ExecutionResult=SimpleNamespace(success=lambda m: ("ok", m),
                                                                 failure=lambda s, m: ("failed", m)),
                                 PluginResult=SimpleNamespace(RecoverableError=1))
        try:
            self.assertEqual(self.page().execute()[0], "ok")
            self.ok = False
            self.assertEqual(self.page().execute()[0], "failed")
        finally:
            h.orca = real
        self.assertEqual(self.shown, ["🎄 Merry Christmas!"])

    def test_picked_country_wins_over_the_computers(self):
        for saved, text in (("SA", "🎁 Happy holidays!"), ("", "🎄 Merry Christmas!"), ("XX", "🎄 Merry Christmas!"),
                            (["SA"], "🎄 Merry Christmas!")):
            self.cfg = json.dumps({"ON": True, "COUNTRY": saved})
            self.page().on_load()
            self.assertEqual(self.shown[-1], text, saved)
        self.assertEqual(len(self.shown), 4)

    def test_switching_it_on_takes_effect_and_keeps_the_setting(self):
        self.cfg = json.dumps({"ON": False})
        p = self.page()
        p.on_load()
        self.cfg = json.dumps({"ON": True})
        p.on_lifecycle_event("SliceStarted", None)
        self.assertEqual(len(self.shown), 1)
        self.assertEqual(json.loads(self.cfg), {"ON": True, "SHOWN": "2026-12-25"})


if __name__ == "__main__":
    unittest.main()
