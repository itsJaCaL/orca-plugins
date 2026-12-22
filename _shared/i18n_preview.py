"""Make a local preview of a plugin's page (dev/lang_preview.html) with a stand-in for OrcaSlicer, to see the
language box and the Portuguese page in a normal browser. dev/ folders are never published.

    python _shared/i18n_preview.py "<plugin folder>" [pt|en|auto]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import i18n_check  # noqa: E402

STUB = """<script>
window.__sent = [];
window.orca = {
  postMessage(m) {
    window.__sent.push(m);
    if (m && m.rl_i18n) {
      const s = m.rl_i18n === 'set_language' ? (m.language || 'auto') : window.__setting;
      window.__setting = s;
      const lang = s === 'auto' ? (/^pt/i.test(m.lang_hint || '') ? 'pt' : 'en') : s;
      setTimeout(() => window.__cb && window.__cb({type: 'rl_language', lang, setting: s}), 5);
    }
  },
  onMessage(cb) { window.__cb = cb; }
};
window.__setting = %s;
</script>"""


def main(folder, setting="pt"):
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", folder)
    path = [os.path.join(root, f) for f in os.listdir(root) if f.endswith("_any_any.py")][0]
    mod = i18n_check.load(path)
    page = getattr(mod, "PAGE_HTML", None) or getattr(mod, "TAB_HTML")
    page = page.replace("__VERSION__", getattr(mod, "VERSION", "?"))
    page = mod.i18n_page(page)
    stub = STUB % json.dumps(setting)
    i = page.find("<head>")
    page = page[:i + 6] + stub + page[i + 6:] if i >= 0 else stub + page
    os.makedirs(os.path.join(root, "dev"), exist_ok=True)
    out = os.path.join(root, "dev", "lang_preview.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print(os.path.abspath(out))


if __name__ == "__main__":
    main(*sys.argv[1:])
