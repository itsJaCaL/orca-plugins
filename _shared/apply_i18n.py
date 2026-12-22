"""Put the shared language blocks (English / Portuguese (Brazil)) into plugins, or bring them up to date.

    python apply_i18n.py "Local Model Library" [more plugin folders]
    python apply_i18n.py --page "MagForge/src/magforge/ui/app.html"   (a page kept as its own file)

For each plugin it edits <folder>/<name>_any_any.py:
  * the Python block (_shared/i18n_block.py) goes just after the VERSION = "..." line (or, with no VERSION,
    after the "import orca" block), followed by an empty
    PT_BR / PT_HTML table for the plugin's own translations (only the first time);
  * the page block (_shared/i18n_block.js) goes at the start of the first <script> of PAGE_HTML / TAB_HTML.
Blocks already there (between the "3D RoyaL Lab languages: start" and "end" markers) are replaced, so
re-running it is safe. The plugin's own wiring (rlLangBox in the header, rlI18nMessage in onMessage,
i18n_on_message in on_message, i18n_page around the page) is done by hand: see README.md, "Languages".
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY_BLOCK = (HERE / "i18n_block.py").read_text(encoding="utf-8")
JS_BLOCK = (HERE / "i18n_block.js").read_text(encoding="utf-8")
PY_RE = re.compile(r"# ==== 3D RoyaL Lab languages: start.*?# ==== 3D RoyaL Lab languages: end ====\n", re.S)
JS_RE = re.compile(r"// ==== 3D RoyaL Lab languages: start.*?// ==== 3D RoyaL Lab languages: end ====\n", re.S)
PAGE_RE = re.compile(r'(?:PAGE_HTML|TAB_HTML) = r?"""(.*?)"""', re.S)
TABLES = '''
# Portuguese (Brazil). English as written in the code or page -> Portuguese. Keep technical names
# (G-code, CFS, file and printer names) as they are. tests/test_language.py checks nothing is missing.
PT_BR = {
}
# Whole paragraphs with links or code inside, for page elements marked data-i18n="key".
PT_HTML = {
}
'''


def put_js(text: str) -> tuple[str, str]:
    if JS_RE.search(text):
        return JS_RE.sub(lambda m: JS_BLOCK, text, count=1), "page block updated"
    i = text.find("<script>")
    if i < 0:
        raise SystemExit("no <script> in the page")
    i += len("<script>")
    return text[:i] + "\n" + JS_BLOCK + text[i:], "page block added"


def apply(folder: str) -> str:
    files = list((ROOT / folder).glob("*_any_any.py"))
    if len(files) != 1:
        return f"{folder}: expected one *_any_any.py, found {len(files)}"
    path = files[0]
    src = path.read_text(encoding="utf-8")
    if '"""' in JS_BLOCK:
        raise SystemExit("i18n_block.js must not contain triple quotes")
    done = []
    if PY_RE.search(src):
        src = PY_RE.sub(lambda m: PY_BLOCK, src, count=1)
        done.append("python block updated")
    else:
        m = re.search(r'^VERSION = "[^"]*"\n', src, re.M) or re.search(r'^    orca = None\n', src, re.M)
        if not m:
            return f"{folder}: no VERSION line and no 'import orca' block"
        src = src[:m.end()] + "\n\n" + PY_BLOCK + TABLES + src[m.end():]
        done.append("python block added")
    page = PAGE_RE.search(src)
    if page:
        body, how = put_js(page.group(1))
        src = src[:page.start(1)] + body + src[page.end(1):]
        done.append(how)
    else:
        done.append("no PAGE_HTML/TAB_HTML: page block not added")
    path.write_text(src, encoding="utf-8", newline="\n")
    return f"{folder}: " + ", ".join(done)


def apply_page(file: str) -> str:
    path = ROOT / file
    text, how = put_js(path.read_text(encoding="utf-8"))
    path.write_text(text, encoding="utf-8", newline="\n")
    return f"{file}: {how}"


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    if args[0] == "--page":
        for f in args[1:]:
            print(apply_page(f))
    else:
        for f in args:
            print(apply(f))
