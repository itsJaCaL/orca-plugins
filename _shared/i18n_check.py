"""Shared checks for the Portuguese (Brazil) translation of a plugin (used by each plugin's tests/test_language.py).

No OrcaSlicer, no network, no printer. What it checks:
  * English is unchanged (tr() gives back the same text);
  * every table line keeps its changing parts ({name}) and really is translated;
  * every English text on the page (HTML, titles, placeholders) and every text the page's code puts on
    screen comes out in Portuguese, so a new button can't be left out by mistake;
  * every message text the Python side sends to the page (status, error, ... in a message dict) and every
    Orca pop-up text comes out in Portuguese;
  * real messages, built the way the plugin builds them, come out in Portuguese;
  * the page's translator (JavaScript, run with node if it is installed) gives the same as the Python one;
  * the language box: saved with the plugin's settings, Auto / English / Português.

Finding the texts is done by reading the code, so it is a careful guess: a text it can't see (built from
pieces somewhere else) is caught only by the REAL examples. Texts that stay the same in both languages go in
`same`; things that look like text but never reach the screen go in `ignore`.

    python _shared/i18n_check.py "<plugin folder>"   lists the texts still missing (for writing the table)
"""
import ast
import html
import html.parser
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- a stand-in for OrcaSlicer's orca module
class _Meta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Meta(name, (object,), {})

    def __call__(cls, *a, **k):
        if len(a) == 1 and not k and callable(a[0]) and not cls.__dict__.get("_real", False):
            return a[0]            # used as a decorator
        return type.__call__(cls, *a, **k)


class _FakeOrca(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        val = _Meta(name, (object,), {})
        setattr(self, name, val)
        return val


def load(path, name="plugin_under_test"):
    """The plugin module, loaded with a stand-in orca module."""
    if not isinstance(sys.modules.get("orca"), _FakeOrca):
        sys.modules["orca"] = _FakeOrca("orca")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- deciding what looks like screen text
_PH = re.compile(r"\{\w*\}")
_CODEY = re.compile(r"(=>|===|!==|&&|\|\||;\s*\w+\s*[:=]|var\(--|\bfunction\b|\b(?:document|window)\.[A-Za-z_]|\$\{|"
                    r"^\s*[.#\[]\w|^[\w-]+:\s*[\w#(-]+;?$|^\w+\(.*\)$|\\[nt]|^https?://|^[\w./\\-]+\.\w{2,4}$)")


def looks_like_text(s: str) -> bool:
    s = s.strip()
    bare = _PH.sub("", s).strip()
    if not re.search(r"[A-Za-zÀ-ÿ]{2,}", bare):
        return False
    if _CODEY.search(s):
        return False
    words = re.findall(r"[A-Za-zÀ-ÿ'](?:[A-Za-zÀ-ÿ']|-(?=[a-zà-ÿ]))+", bare)  # Sign-off is one word
    if " " in bare.strip() and len(words) >= 2:
        return True
    # one word: screen text when it starts with a capital and goes on in small letters (Cancel, Printer:,
    # Enabled (1)), or ends like a sentence
    if len(words) == 1 and re.fullmatch(r"[A-Z][a-zà-ÿ]{2,}[a-zà-ÿ'’]*(-[a-zà-ÿ]+)*", words[0]) and \
            not re.search(r"[A-Za-z_]", bare.replace(words[0], "", 1)):
        return True
    return bool(re.search(r"[A-Za-z]\W*[.!?…:]$", bare)) and not re.search(r"[_.]\w", bare)


# ---------------------------------------------------------------- reading the page
_TAG = re.compile(r"<[^<>]*>")
_ATTR_IN_TAG = re.compile(r"""\b(title|placeholder|alt|aria-label|label)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_SKIP_JS_BEFORE = re.compile(
    r"(console\.\w+|querySelector(All)?|getElementById|getElementsBy\w+|classList\.\w+|addEventListener|"
    r"removeEventListener|[gs]etAttribute|removeAttribute|hasAttribute|closest|matches|createElement|"
    r"setProperty|getPropertyValue|toggleAttribute|postMessage\(\s*\{[^}]*\b(action|type|cmd)\s*:)\s*\(?\s*$"
    r"|\.style\.\w+\s*=\s*$|cssText\s*[+]?=\s*$|\.(className|id|type|name|value|src|href)\s*[+]?=\s*$|"
    r"\b(action|type|cmd|kind|key|id|mode|state|status_code|className|class|op|tab|view|sort)\s*[:=]=*\s*$|"
    r"(===?|!==?)\s*$|\bcase\s+$|\[\s*$|\.dataset\.\w+\s*=\s*$|\bin\s+$")
_JS_BLOCK = re.compile(r"// ==== 3D RoyaL Lab languages: start.*?// ==== 3D RoyaL Lab languages: end ====|"
                       r"// ==== 3D RoyaL Lab more plugins: start.*?// ==== 3D RoyaL Lab more plugins: end ====", re.S)  # has its own Portuguese


_JS_ESC = re.compile(r"\\(u\{[0-9A-Fa-f]+\}|u[0-9A-Fa-f]{4}|x[0-9A-Fa-f]{2}|.)", re.S)


def _js_unescape(text):
    """A template literal's text as the page sees it: \\u2026 -> …, \\n -> new line, \\` -> `."""
    def one(m):
        e = m.group(1)
        if e[0] == "u" and len(e) > 1:
            return chr(int(e[2:-1] if e[1] == "{" else e[1:], 16))
        if e[0] == "x" and len(e) == 3:
            return chr(int(e[1:], 16))
        return {"n": "\n", "t": "\t", "r": "\r", "0": "\0"}.get(e, e)
    return _JS_ESC.sub(one, text)


def _js_literals(code):
    """(text, code before it) for every string literal in a script. ${...} in a template becomes {x}."""
    out = []
    i, n = 0, len(code)
    last_sig = ""

    def template(j):
        buf = []
        while j < n:
            ch = code[j]
            if ch == "\\":
                buf.append(code[j:j + 2]); j += 2; continue
            if ch == "`":
                return "".join(buf), j + 1
            if ch == "$" and j + 1 < n and code[j + 1] == "{":
                depth, k = 1, j + 2
                start = k
                while k < n and depth:
                    c = code[k]
                    if c in "'\"`":
                        # skip nested strings inside the expression (they are read on their own below)
                        if c == "`":
                            _, k = template(k + 1); continue
                        k2 = k + 1
                        while k2 < n and code[k2] != c:
                            k2 += 2 if code[k2] == "\\" else 1
                        k = k2 + 1; continue
                    depth += c == "{"
                    depth -= c == "}"
                    k += 1
                out.extend(_js_literals(code[start:k - 1]))
                buf.append("{x}")
                j = k
                continue
            buf.append(ch); j += 1
        return "".join(buf), j

    while i < n:
        ch = code[i]
        if code.startswith("//", i):
            j = code.find("\n", i)
            i = n if j < 0 else j
            continue
        if code.startswith("/*", i):
            j = code.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if ch in "'\"":
            j = i + 1
            while j < n and code[j] != ch and code[j] != "\n":
                j += 2 if code[j] == "\\" else 1
            raw = code[i + 1:j]
            try:
                text = json.loads('"' + raw.replace('"', '\\"').replace("\\'", "'") + '"') if ch == "'" else json.loads('"' + raw + '"')
            except Exception:
                text = raw
            out.append((text, code[max(0, i - 80):i]))
            i = j + 1; last_sig = ch
            continue
        if ch == "`":
            text, j = template(i + 1)
            text = _js_unescape(text)
            out.append((text, code[max(0, i - 80):i]))
            i = j; last_sig = "`"
            continue
        if ch == "/" and (last_sig == "" or last_sig in "(,=:[!&|?{};+-*%<>~^" or
                          re.search(r"\b(return|typeof|case|in|of)\s*$", code[max(0, i - 10):i])):
            j, in_class = i + 1, False
            while j < n and code[j] != "\n":
                c = code[j]
                if c == "\\":
                    j += 2; continue
                if c == "[":
                    in_class = True
                elif c == "]":
                    in_class = False
                elif c == "/" and not in_class:
                    break
                j += 1
            i = j + 1
            while i < n and code[i].isalpha():
                i += 1
            last_sig = "/"
            continue
        if not ch.isspace():
            last_sig = ch
        i += 1
    return out


def _fragments(text):
    """The pieces of a literal a person would read: text between tags, and title/placeholder/alt values."""
    pieces = [a or b for _, a, b in _ATTR_IN_TAG.findall(text)]
    if "<" in text and _TAG.search(text):
        pieces += _TAG.split(text)
    else:
        pieces.append(text)
    return [html.unescape(re.sub(r"\s+", " ", p)).strip() for p in pieces if p and p.strip()]


class _Page(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts, self.scripts, self.i18n_keys = [], [], []
        self.skip = []          # open tags whose content is not translated
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self.in_script = True
            return
        if "data-i18n" in a:
            self.i18n_keys.append(a["data-i18n"])
        no = tag in ("style", "code", "pre", "textarea") or a.get("translate") == "no" or \
            "notranslate" in (a.get("class") or "").split() or "data-i18n" in a
        if self.skip or no:
            if tag == "textarea" and not self.skip and not (a.get("translate") == "no" or "data-i18n" in a):
                # a text box's own hint (placeholder, title) is translated, its contents are not
                self.texts += [a[k] for k in ("title", "placeholder", "aria-label") if a.get(k)]
            if tag not in ("br", "img", "input", "meta", "hr", "link", "source", "wbr"):
                self.skip.append(tag)
            return
        self.texts += [a[k] for k in ("title", "placeholder", "alt", "aria-label") if a.get(k)]
        if tag in ("optgroup", "option") and a.get("label"):
            self.texts.append(a["label"])

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False
            return
        if self.skip and tag == self.skip[-1]:
            self.skip.pop()

    def handle_data(self, data):
        if self.in_script:
            self.scripts.append(data)
            return
        text = re.sub(r"\s+", " ", data).strip()
        if text and not self.skip:
            self.texts.append(text)


def page_texts(page_html):
    """(static texts, texts in the page's code, data-i18n keys)."""
    p = _Page()
    p.feed(page_html)
    static = [t for t in p.texts if looks_like_text(t)]
    dynamic = []
    for script in p.scripts:
        script = _JS_BLOCK.sub("", script)
        for lit, before in _js_literals(script):
            if _SKIP_JS_BEFORE.search(before):
                continue
            frags = [f for f in _fragments(lit) if looks_like_text(f)]
            if frags:
                # A literal with tags inside may be translated whole (T(...) around it in the page's code).
                dynamic.append(_Lit(frags, lit.strip()) if "<" in lit else frags[0] if len(frags) == 1 else _Lit(frags, None))
    return static, dynamic, p.i18n_keys


class _Lit(list):
    """The readable pieces of one literal, and the whole literal when it holds HTML."""
    def __init__(self, frags, whole):
        super().__init__(frags)
        self.whole = whole


def flatten(texts, tr=None):
    """Plain list of texts; a literal translated whole counts as its whole text."""
    out = []
    for t in texts:
        if isinstance(t, _Lit):
            if t.whole and tr and tr(t.whole, "pt") != t.whole:
                out.append(t.whole)
            else:
                out.extend(t)
        else:
            out.append(t)
    return out


# ---------------------------------------------------------------- reading the Python side
UI_KEYS = {"message", "error", "status", "text", "headline", "title", "detail", "details", "label", "hint",
           "note", "warning", "reason", "summary", "msg", "info", "caption", "subtitle", "tip", "help",
           "description", "progress", "result_text", "toast", "body", "line", "what"}
NOTIFY_FUNCS = {"orca_notify", "notify", "push_notification", "_notify", "show_message", "message_box",
                "_toast", "toast", "tr"}


def _templates(node):
    """Possible texts for an expression: strings, f-strings (parts -> {x}), + joins, a if c else b."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        s = ""
        for v in node.values:
            s += v.value if isinstance(v, ast.Constant) else "{x}"
        return [s]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _templates(node.left) or ["{x}"], _templates(node.right) or ["{x}"]
        return [a + b for a in left[:4] for b in right[:4]]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return [re.sub(r"%[-#0 +]*\d*(?:\.\d+)?[sdifr]", "{x}", t) for t in _templates(node.left)]
    if isinstance(node, ast.IfExp):
        return _templates(node.body) + _templates(node.orelse)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return [re.sub(r"\{[^{}]*\}", "{x}", t) for t in _templates(node.func.value)]
    return []


def python_texts(source, ui_keys=UI_KEYS, notify=NOTIFY_FUNCS, raises=False, extra_calls=()):
    """Texts the Python side shows: message dict values under ui_keys, Orca pop-ups, optionally raise messages."""
    tree = ast.parse(source)
    found = []
    calls = set(notify) | set(extra_calls)
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value in ui_keys and v is not None:
                    found += _templates(v)
        elif isinstance(node, ast.Call):
            fn = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if fn in calls:
                for a in node.args:
                    found += _templates(a)
            if fn == "dict":
                for kw in node.keywords:
                    if kw.arg in ui_keys:
                        found += _templates(kw.value)
        elif raises and isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args:
            found += _templates(node.exc.args[0])
        elif isinstance(node, ast.Assign) and isinstance(node.value, (ast.Constant, ast.JoinedStr, ast.BinOp)):
            for t in node.targets:
                if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value in ui_keys:
                    found += _templates(node.value)
    out = []
    for t in found:
        for frag in _fragments(t):
            if looks_like_text(frag):
                out.append(frag)
    return out


# ---------------------------------------------------------------- the page's translator, run in node
_NODE_PRELUDE = """
const navigator = {language: 'en'};
const document = {readyState: 'complete', documentElement: {}, getElementById: () => null,
                  addEventListener: () => {}, body: null};
const window = {alert() {}, confirm() {}, prompt() {}};
const NodeFilter = {SHOW_ELEMENT: 1, SHOW_TEXT: 4};
class MutationObserver { observe() {} }
const orca = {postMessage() {}};
function setTimeout() {}
"""


def node_translate(texts, table):
    """The page's own translator (rlTr) run in node on these texts; None when node isn't installed."""
    node = shutil.which("node")
    if not node:
        return None
    block = _read(os.path.join(HERE, "i18n_block.js"))
    js = _NODE_PRELUDE + block.replace("__RL_I18N__", json.dumps(table, ensure_ascii=False)) + \
        "\nconst input = JSON.parse(require('fs').readFileSync(0, 'utf8'));" \
        "\nprocess.stdout.write(JSON.stringify(input.map(t => rlTr(t))));\n"
    script = os.path.join(os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp", "rl_i18n_check.js")
    with open(script, "w", encoding="utf-8") as f:
        f.write(js)
    try:
        res = subprocess.run([node, script], input=json.dumps(texts), capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
    finally:
        try:
            os.remove(script)
        except OSError:
            pass
    if res.returncode:
        raise AssertionError("node: " + res.stderr[-2000:])
    return json.loads(res.stdout)


# ---------------------------------------------------------------- the tests
_ENGLISH_LEFT = re.compile(r"\b(the|and|your|you|with|from|this|that|isn't|didn't|can't|couldn't|was|were|"
                           r"please|click|select|choose|loading|failed|error|found|open|save|saved|"
                           r"search|file|files|printer|printers|settings|cancel|done|none|no|yes|"
                           r"not|is|are|has|have|will|for|of|to|in|on|at|or)\b", re.I)


def make_tests(plugin_file, page_attr="PAGE_HTML", same=(), ignore=(), real=(), keep_english=(),
               ui_keys=UI_KEYS, notify=NOTIFY_FUNCS, raises=False, extra_calls=(), page_class=None,
               page_html=None):
    """A TestCase class for one plugin. `real`: messages built the way the plugin builds them.
    `keep_english`: words allowed to stay in a Portuguese line (names, technical terms)."""
    mod = load(plugin_file)
    source = _read(plugin_file)
    same, ignore = set(same), set(ignore)
    keep = set(keep_english) | {"G-code", "CFS", "PA", "OrcaSlicer", "Orca", "Creality", "STL", "3MF", "STEP"}
    if page_html is None:
        page_html = getattr(mod, page_attr, "") if page_attr else ""

    def missing(texts):
        return sorted({t for t in texts if t not in same and t not in ignore and mod.tr(t, "pt") == t})

    class LanguageTests(unittest.TestCase):
        maxDiff = None

        def test_english_is_unchanged(self):
            for en in list(mod.PT_BR)[:200] + list(real):
                self.assertEqual(mod.tr(en, "en"), en)

        def test_table_lines_keep_their_parts(self):
            for en, pt in mod.PT_BR.items():
                self.assertEqual(sorted(mod._RL_FIELD.findall(en)), sorted(mod._RL_FIELD.findall(pt)), en)
                self.assertTrue(pt.strip(), en)
                if en not in same:
                    self.assertNotEqual(en, pt, en)
                self.assertEqual(en.strip(), en, f"no spaces at the ends of table lines: {en!r}")

        def test_every_page_text_has_portuguese(self):
            if not page_html:
                self.skipTest("no page")
            static, dynamic, keys = page_texts(page_html)
            dynamic = flatten(dynamic, mod.tr)
            self.assertEqual(missing(static), [], "page texts without Portuguese: add them to PT_BR")
            self.assertEqual(missing(dynamic), [], "texts in the page's code without Portuguese: add them to PT_BR")
            self.assertEqual(sorted(set(keys) - set(mod.PT_HTML)), [], "data-i18n keys missing from PT_HTML")
            self.assertEqual(sorted(set(mod.PT_HTML) - set(keys)), [], "PT_HTML keys not used on the page")

        def test_every_python_message_has_portuguese(self):
            texts = python_texts(source, ui_keys, notify, raises, extra_calls)
            self.assertEqual(missing(texts), [], "messages from the Python side without Portuguese: add them to PT_BR")

        def test_real_messages_come_out_in_portuguese(self):
            for msg in real:
                out = mod.tr(msg, "pt")
                self.assertNotEqual(out, msg, msg)
                rest = out
                for w in sorted(keep, key=len, reverse=True):
                    rest = rest.replace(w, "")
                left = [w for w in _ENGLISH_LEFT.findall(rest)
                        if w.lower() not in ("no", "a", "para", "do", "de", "e", "com", "is", "on", "in", "to")]
                # Portuguese shares "no", "do" etc.; real English words are the sign of a missed piece.
                self.assertEqual([w for w in left if w.lower() in
                                  ("the", "your", "you", "with", "from", "this", "that", "please", "click",
                                   "failed", "found", "printer", "printers", "file", "files", "settings",
                                   "isn't", "didn't", "can't", "couldn't", "was", "were", "will", "have", "has")],
                                 [], f"{msg!r} -> {out!r}")

        def test_page_translator_matches_python(self):
            if not page_html:
                self.skipTest("no page")
            static, dynamic, _ = page_texts(page_html)
            dynamic = flatten(dynamic, mod.tr)
            sample = sorted(set(static + dynamic + list(real) + list(mod.PT_BR)[:300]))
            got = node_translate(sample, {"pt": mod.PT_BR, "html": mod.PT_HTML})
            if got is None:
                self.skipTest("node isn't installed")
            want = [mod.tr(t, "pt") for t in sample]
            diffs = [(t, g, w) for t, g, w in zip(sample, got, want) if g != w]
            self.assertEqual(diffs[:10], [])

        def test_page_has_the_language_box(self):
            if not page_html:
                self.skipTest("no page")
            self.assertIn("__RL_I18N__", page_html)
            self.assertIn('id="rlLangBox"', page_html)
            self.assertIn("rlI18nMessage(", page_html.split("// ==== 3D RoyaL Lab languages: end ====")[-1])
            filled = mod.i18n_page(page_html)
            self.assertNotIn("__RL_I18N__", filled)
            self.assertNotIn("</script>", filled.split("const RL_I18N = ", 1)[1].split(";\n", 1)[0])

        def test_shared_blocks_are_current(self):
            py = _read(os.path.join(HERE, "i18n_block.py"))
            self.assertIn(py, source, "run: python _shared/apply_i18n.py \"<plugin folder>\"")
            if page_html:
                js = _read(os.path.join(HERE, "i18n_block.js"))
                self.assertIn(js, page_html, "run: python _shared/apply_i18n.py \"<plugin folder>\"")

        def test_language_setting(self):
            cls = getattr(mod, page_class, None) if page_class else None

            class Page:
                pass
            page = Page()
            box = {"saved": json.dumps({"OTHER": 1})}
            page.get_config = lambda: box["saved"]
            page.save_config = lambda s: box.__setitem__("saved", s)
            sent = []
            page.post_message = sent.append
            try:
                self.assertTrue(mod.i18n_on_message(page, {"rl_i18n": "set_language", "language": "pt"}))
                self.assertEqual(json.loads(box["saved"]), {"OTHER": 1, "LANGUAGE": "pt"})
                self.assertEqual(sent[-1], {"type": "rl_language", "lang": "pt", "setting": "pt"})
                self.assertEqual(mod.UI_LANG, "pt")
                self.assertFalse(mod.i18n_on_message(page, {"action": "something"}))
                self.assertEqual(mod.UI_LANG, "pt")
                mod.i18n_on_message(page, {"rl_i18n": "set_language", "language": "xx", "lang_hint": "pt-BR"})
                self.assertEqual(json.loads(box["saved"])["LANGUAGE"], "auto")
                mod._RL_DETECTED.clear()
                mod.i18n_on_message(page, {"rl_i18n": "set_language", "language": "en"})
                self.assertEqual((mod.UI_LANG, sent[-1]["setting"]), ("en", "en"))
                self.assertTrue(mod.i18n_on_message(page, {"rl_i18n": "hello", "lang_hint": "pt-BR"}))
                self.assertEqual(mod.UI_LANG, "en")   # English chosen by hand wins over the system
            finally:
                mod._set_ui_lang("en")
                mod._RL_DETECTED.clear()
            if cls is not None:
                self.assertTrue(callable(getattr(cls, "on_message", None)))

        def test_auto_follows_orca_then_system(self):
            mod._RL_DETECTED.clear()
            old = mod.orca.host.__dict__.get("app_info") if hasattr(mod.orca, "host") else None
            try:
                mod.orca.host.app_info = staticmethod(lambda: {"language": "pt_BR"})
                self.assertEqual(mod.resolve_language("auto", "en-US"), "pt")
                mod._RL_DETECTED.clear()
                mod.orca.host.app_info = staticmethod(lambda: {"version": "2.5"})
                self.assertEqual(mod.resolve_language("auto", "pt-BR"), "pt")
                mod._RL_DETECTED.clear()
                self.assertEqual(mod.resolve_language("en", "pt-BR"), "en")
                self.assertEqual(mod.resolve_language("auto", "de-DE"), "en")
            finally:
                if old is None:
                    try:
                        del mod.orca.host.app_info
                    except Exception:
                        pass
                else:
                    mod.orca.host.app_info = old
                mod._RL_DETECTED.clear()

    LanguageTests.module = mod
    return LanguageTests


def report(folder):
    """Lists the texts of a plugin that don't have Portuguese yet."""
    root = os.path.join(HERE, "..", folder)
    files = [f for f in os.listdir(root) if f.endswith("_any_any.py")]
    path = os.path.join(root, files[0])
    mod = load(path)
    src = _read(path)
    page = getattr(mod, "PAGE_HTML", None) or getattr(mod, "TAB_HTML", "")
    static, dynamic, keys = page_texts(page) if page else ([], [], [])
    dynamic = flatten(dynamic, mod.tr)
    py = python_texts(src, raises="--raises" in sys.argv)
    seen = set()
    for label, texts in (("PAGE", static), ("PAGE CODE", dynamic), ("PYTHON", py)):
        print(f"# --- {label}")
        for t in texts:
            if t not in seen and mod.tr(t, "pt") == t:
                seen.add(t)
                print(json.dumps(t, ensure_ascii=False) + ": \"\",")


if __name__ == "__main__":
    report(sys.argv[1])
