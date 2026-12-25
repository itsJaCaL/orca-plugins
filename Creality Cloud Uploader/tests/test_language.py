"""Portuguese (Brazil) translation, 1.9.0: no network, no printer.

Run:  python tests/test_language.py

Checks that English stays exactly as before, that the plugin's real messages come out fully in
Portuguese, that the Language setting works, and that every English text on the page has a
Portuguese line (so a new button can't be left out by mistake).
"""
import html.parser
import importlib.util
import json
import os
import re
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "..", "creality_cloud_direct_uploader_any_any.py")
sys.dont_write_bytecode = True
sys.modules["orca"] = types.SimpleNamespace(
    base=object, plugin=lambda c: c, host=types.SimpleNamespace(),
    pages=types.SimpleNamespace(PagesPluginCapabilityBase=object))
spec = importlib.util.spec_from_file_location("uploader_lang", SOURCE)
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)

FIELD = re.compile(r"\{(\w+)\}")
F = "Cube_PLA_1h2m.gcode"

# Real messages, built the way the plugin builds them.
REAL = [
    f"Signed in as Lenon + synced 2 printer(s)!",
    "Configuration saved!",
    "Sign in failed: Login rejected (code 7)",
    "Browser sign-in failed: Creality didn't return a login token.",
    "Couldn't open a local sign-in port (busy). Use the email & password boxes instead.",
    f"Compressing & Uploading '{F}' to Creality Cloud...",
    "Creality Cloud is checking the file... 1:05 (state 0). This can take a few minutes when Creality Cloud is busy.",
    "Print sent. Waiting for the printer to start... 0:12",
    "Printer is downloading the file (no print)... 40%",
    "Printer is downloading the file... 40%",
    u.CLOUD_CHECK_TIMEOUT_MSG,
    "Creality Cloud didn't accept the file (check state 7, msg: bad). Please send this message to the plugin "
    "author, along with the printer profile you sliced with.",
    "Creality Cloud says it checked the file (state 3) but didn't give a download link for the printer. The "
    "file is saved in your Creality Cloud account. " + u.PRINT_SENT_ONCE_MSG,
    "Creality Cloud is limiting how often files can be saved, and still said no after 2 minutes. The file "
    "wasn't saved and nothing was sent to the printer. Wait a few minutes, then press the button once.",
    "Success! The printer has started. (This printer has no timelapse option.)",
    "The print was sent twice, but the printer hasn't reported starting. " + f"Check the printer screen. '{F}' "
    "is in your Creality Cloud files, so you can start it from the Creality app if needed.",
    f"Sent! '{F}' is in the printer's files. Nothing was started.",
    f"Upload Complete! '{F}' saved to Cloud Library.",
    "Stopped waiting. " + u.PRINT_SENT_ONCE_MSG,
    f"Cancelled before anything reached the printer. '{F}' is in your Creality Cloud files; delete it there "
    "if you don't want it.",
    f"Chris: print sent twice, but it hasn't started. Check the printer ({F})",
    f"Chris: print started ({F})",
    "Cloud Uploader: sending to Chris failed. Printer not found in your Creality Cloud account.",
    "Plate 2 · Cube, Bracket, Lid +3 more · 1h 2m · 12.5 g · sliced 14:05 · post-processed",
]
# English bits that may stay inside a Portuguese message: names and data, not sentences.
LEFT_ALONE = {"Lenon", "Chris", "Cube", "Bracket", "Lid", "Cloud Uploader", "Creality Cloud", "OrcaSlicer"}


def plain(text):
    """The text with file names and known names taken out, for checking nothing English is left."""
    text = text.replace(F, "")
    for w in LEFT_ALONE:
        text = text.replace(w, "")
    return text


class Translation(unittest.TestCase):
    def test_english_is_unchanged(self):
        for msg in REAL:
            self.assertIs(u.tr(msg, "en"), msg)
        m = {"type": "upload_result", "headline": REAL[0]}
        self.assertIs(u.tr_message(m, "en"), m)

    def test_table_lines_keep_their_parts(self):
        for en, pt in u.PT_BR:
            self.assertEqual(sorted(FIELD.findall(en)), sorted(FIELD.findall(pt)), en)
            self.assertNotEqual(en, pt, en)

    def test_real_messages_come_out_in_portuguese(self):
        english_words = re.compile(r"\b(the|printer|file|sent|your|Cloud Library|was|isn't|didn't|"
                                   r"Nothing|Please|Waiting|Success|Cancelled|Check|sliced|Plate|more)\b")
        for msg in REAL:
            out = u.tr(msg, "pt")
            self.assertNotEqual(out, msg, msg)
            self.assertIsNone(english_words.search(plain(out)), f"{msg!r} -> {out!r}")
            if F in msg:
                self.assertIn(F, out)  # file names stay exactly as they are

    def test_numbers_and_names_survive(self):
        self.assertEqual(u.tr("Printer is downloading the file... 40%", "pt"),
                         "A impressora está baixando o arquivo... 40%")
        self.assertEqual(u.tr("Signed in as Lenon + synced 2 printer(s)!", "pt"),
                         "Conectado como Lenon + 2 impressora(s) sincronizada(s)!")

    def test_only_words_are_translated_not_data(self):
        msg = {"type": "auth_update", "error": True, "headline": "Signed out of Creality Cloud.",
               "nickname": "Sign Out", "plates": [{"path": "C:/x/plate_1.gcode", "label": "Plate 1 · Cube · sliced 10:00"}]}
        out = u.tr_message(msg, "pt")
        self.assertEqual(out["headline"], "Você saiu da Creality Cloud.")
        self.assertIs(out["error"], True)
        self.assertEqual(out["nickname"], "Sign Out")
        self.assertEqual(out["plates"][0]["path"], "C:/x/plate_1.gcode")
        self.assertEqual(out["plates"][0]["label"], "Placa 1 · Cube · fatiado às 10:00")
        self.assertEqual(msg["headline"], "Signed out of Creality Cloud.")  # the original is left alone


class LanguageSetting(unittest.TestCase):
    def setUp(self):
        u._DETECTED.clear()

    def test_setting_wins(self):
        self.assertEqual(u.resolve_language("pt", "en-US"), "pt")
        self.assertEqual(u.resolve_language("en", "pt-BR"), "en")

    def test_auto_follows_the_language(self):
        self.assertEqual(u.resolve_language("auto", "pt-BR"), "pt")
        self.assertEqual(u.resolve_language("auto", "en-US"), "en")
        self.assertEqual(u.resolve_language("", "pt"), "pt")
        self.assertEqual(u._lang_of("Portuguese_Brazil"), "pt")
        self.assertEqual(u._lang_of("de_DE"), "en")

    def test_orcas_own_language_comes_first(self):
        old = getattr(u.orca.host, "app_info", None)
        u.orca.host.app_info = lambda: {"version": "2.5.0", "language": "pt_BR"}
        try:
            self.assertEqual(u.resolve_language("auto", "en-US"), "pt")
        finally:
            if old is None:
                del u.orca.host.app_info
            else:
                u.orca.host.app_info = old
            u._DETECTED.clear()


class Page(unittest.TestCase):
    """The tab: messages leave in the chosen language, and the setting is saved."""

    def setUp(self):
        self.page = u.CrealityCloudUploaderPage()
        self.saved = json.dumps({"CXY_DUID": "d", "LANGUAGE": "pt"})
        self.page.get_config = lambda: self.saved
        self.page.save_config = lambda s: setattr(self, "saved", s)
        self.sent = []
        self.page.post_message = self.sent.append

    def tearDown(self):
        u._set_ui_lang("en")

    def test_messages_are_translated_when_portuguese_is_set(self):
        self.page.on_message({"action": "logout"})
        self.assertEqual(self.sent[-1]["headline"], "Você saiu da Creality Cloud.")

    def test_messages_from_worker_threads_too(self):
        self.page.on_message({"action": "logout"})
        self.page.post_message({"type": "upload_progress", "text": "Getting the printer ready..."})
        self.assertEqual(self.sent[-1]["text"], "Preparando a impressora...")

    def test_switching_to_english(self):
        self.page.on_message({"action": "set_language", "language": "en"})
        self.assertEqual(json.loads(self.saved)["LANGUAGE"], "en")
        self.assertEqual(self.sent[-1], {"type": "language", "lang": "en", "setting": "en"})
        self.page.on_message({"action": "logout"})
        self.assertEqual(self.sent[-1]["headline"], "Signed out of Creality Cloud.")

    def test_unknown_setting_falls_back_to_auto(self):
        self.page.on_message({"action": "set_language", "language": "xx", "lang_hint": "pt-BR"})
        self.assertEqual(json.loads(self.saved)["LANGUAGE"], "auto")


class PageText(html.parser.HTMLParser):
    """Every piece of English text and every title/placeholder/alt on the page."""

    def __init__(self):
        super().__init__()
        self.found, self.skip = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style") or "data-i18n" in a:
            self.skip.append(tag)
        elif self.skip and tag == self.skip[-1]:
            self.skip.append(tag)
        if not self.skip:
            self.found += [a[k] for k in ("title", "placeholder", "alt") if a.get(k)]

    def handle_endtag(self, tag):
        if self.skip and tag == self.skip[-1]:
            self.skip.pop()

    def handle_data(self, data):
        text = re.sub(r"\s+", " ", data).strip()
        if text and not self.skip:
            self.found.append(text)


# Product names, version, codes and examples that are the same in both languages.
SAME_IN_BOTH = {"🚀 Cloud Uploader for Creality", "v1.10.1", "?", "1", "2", "3", "🌐 Auto", "English", "Português",
                "Creality UID (", "Creality Token (", "model_user_id", "model_token", ")", ".",
                "{input_filename_base}_{print_time}_{layer_height}mm_{filament_type}_{printer_model}.gcode"}


class PageIsComplete(unittest.TestCase):
    def setUp(self):
        script = re.search(r"<script>(.*)</script>", u.PAGE_HTML, re.S).group(1)
        self.pt = set(re.findall(r'^\s*"((?:[^"\\]|\\.)+)":', script, re.M))
        self.script = script

    def test_every_page_text_has_portuguese(self):
        p = PageText()
        p.feed(u.PAGE_HTML.split("<script>")[0])
        missing = sorted({t for t in p.found if t not in self.pt and t not in SAME_IN_BOTH})
        self.assertEqual(missing, [], "add these to PT in the page")

    def test_every_text_in_the_code_has_portuguese(self):
        used = set(re.findall(r'\bL\(\s*"((?:[^"\\]|\\.)+)"', self.script))
        used |= set(re.findall(r"\bL\(\s*'((?:[^'\\]|\\.)+)'", self.script))
        self.assertEqual(sorted(used - self.pt), [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
