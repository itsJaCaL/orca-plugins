"""Put the shared light / dark / contrast theme (_shared/theme.css) into plugin pages.

    python apply_theme.py "Local Model Library" [more plugin folders, or a page file such as "MagForge/src/magforge/ui/app.html"]

For each plugin it edits <folder>/<name>_any_any.py and, in its page HTML:
  * replaces an earlier copy of the theme block (between the "3D RoyaL Lab theme: start"
    and "end" markers), or
  * replaces the old fixed-colour "/* ---- 3D RoyaL Lab look ---- */" block, or
  * adds the block just before the first </style> of PAGE_HTML (the tab's page).
The plugin's own CSS must use the --rl-* names (see theme.css) instead of fixed colours;
this script does not change that part. Re-running it is safe (idempotent).
A page containing the comment /* rl: no-look */ gets the colours and contrast rules but not
the shared "3D RoyaL Lab look" (for plugins with their own design).
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOCK = (Path(__file__).resolve().parent / "theme.css").read_text(encoding="utf-8").strip() + "\n"

THEME_RE = re.compile(r"/\* ==== 3D RoyaL Lab theme: start.*?3D RoyaL Lab theme: end ==== \*/\n?", re.S)
NO_LOOK = "/* rl: no-look */"
LOOK_RE = re.compile(r"/\* ---- 3D RoyaL Lab look: start.*?3D RoyaL Lab look: end ---- \*/\n", re.S)
PAGE_RE = re.compile(r'(?:PAGE_HTML|TAB_HTML) = r?"""(.*?)"""', re.S)
OLD_LOOK_RE = re.compile(r"/\* ---- 3D RoyaL Lab look ---- \*/\n.*?(?=</style>)", re.S)


def apply(folder: str) -> str:
    if folder.lower().endswith(".html"):
        # A page kept as its own file and bundled by the plugin's build (MagForge: src/magforge/ui/app.html).
        path = (ROOT / folder)
        if not path.is_file():
            return f"{folder}: not found"
        src = path.read_text(encoding="utf-8")
        page = re.search(r"(.*)", src, re.S)
    else:
        files = [p for p in (ROOT / folder).glob("*_any_any.py")]
        if len(files) != 1:
            return f"{folder}: expected one *_any_any.py, found {len(files)}"
        path = files[0]
        src = path.read_text(encoding="utf-8")
        page = PAGE_RE.search(src)
    if '"""' in BLOCK:
        raise SystemExit("theme.css must not contain triple quotes")
    block = BLOCK
    if page and NO_LOOK in page.group(1):
        # The plugin keeps its own design: leave the shared look out, keep colours and contrast rules.
        block = LOOK_RE.sub("", BLOCK)
    if THEME_RE.search(src):
        new, how = THEME_RE.sub(lambda m: block, src, count=1), "updated"
    elif OLD_LOOK_RE.search(src):
        new, how = OLD_LOOK_RE.sub(lambda m: block, src, count=1), "replaced old look"
    else:
        # Only inside the tab's page. Other HTML in the file (e.g. the browser sign-in page, which is
        # filled in with % formatting) must not get the block.
        if not page or "</style>" not in page.group(1):
            return f"{folder}: no <style> in PAGE_HTML"
        body = page.group(1).replace("</style>", block + "</style>", 1)
        new, how = src[:page.start(1)] + body + src[page.end(1):], "added"
    if new == src:
        return f"{folder}: already current"
    crlf = b"\r\n" in path.read_bytes()[:4096]
    path.write_text(new, encoding="utf-8", newline="\r\n" if crlf else "\n")
    return f"{folder}: {how}"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    for f in sys.argv[1:]:
        print(apply(f))
