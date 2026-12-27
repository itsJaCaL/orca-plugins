"""Put the "🧩 More plugins" button (a small list of the other plugins) into every plugin, or bring it up to date.

    python _shared/apply_more_plugins.py

One list for all of them: names and links come from ITEMS in apply_footer.py, the short lines are in SHORT below.
After adding or renaming a plugin, change those two and run this again. Safe to re-run. For each plugin:
  * a <script> block goes after the page's last script. It fills <span id="rlMoreBox"></span> in the header;
  * a Python block goes after the VERSION line. The page only sends a plugin's id, and Python opens that
    plugin's own Orca Cloud page in the web browser. An id that isn't in the list does nothing.
By hand, once per plugin: the rlMoreBox span in the header (class rl-more-short: only 🧩 in windows up to 1500 px
wide; rl-more-icon: always only 🧩), and first in on_message:
    if more_plugins_on_message(data): return
MagForge: the page is src/magforge/ui/app.html and the Python side src/magforge/moreplugins.py; run its
tools/build.py afterwards. Holiday Pop-ups only has a settings page, which Orca doesn't let open web pages, so
it gets the names as plain text.
"""
import json
import re
from pathlib import Path

from apply_footer import ITEMS, URL

ROOT = Path(__file__).resolve().parent.parent
START, END = "==== 3D RoyaL Lab more plugins: start", "==== 3D RoyaL Lab more plugins: end ===="
NOTE = " (made by _shared/apply_more_plugins.py; edit it there) ===="
PAGE_RE = re.compile(r'(?:PAGE_HTML|TAB_HTML) = r?"""(.*?)"""', re.S)
PY_RE = re.compile(r"# " + re.escape(START) + r".*?# " + re.escape(END) + r"\n", re.S)
JS_RE = re.compile(r"<script>\n// " + re.escape(START) + r".*?// " + re.escape(END) + r"\n</script>\n?", re.S)
HTML_RE = re.compile(r"<!-- " + re.escape(START) + r".*?<!-- " + re.escape(END) + r" -->\n?", re.S)

# folder: (English, Portuguese (Brazil)). No quotes or backslashes: these go inside Python and JavaScript text.
SHORT = {
    "Creality Cloud Uploader": ("Send sliced G-code to Creality Cloud and start the print.",
                                "Envie o G-code fatiado para a Creality Cloud e inicie a impressão."),
    "Creality Cloud Browser": ("Search Creality Cloud and put models on your plate.",
                               "Pesquise na Creality Cloud e coloque modelos na placa."),
    "Creality Print Profile Bridge": ("Bring your Creality Print profiles into OrcaSlicer.",
                                      "Traga seus perfis do Creality Print para o OrcaSlicer."),
    "Local Model Library": ("Every 3D model on your PC, one click from the plate.",
                            "Todos os modelos 3D do seu PC, a um clique da placa."),
    "Dynamic Flow Temp": ("Nozzle temperature that follows your flow.",
                          "Temperatura do bico que acompanha o fluxo."),
    "MagForge": ("Find magnet holes, match magnets and add the pauses.",
                 "Encontre furos para ímãs, escolha os ímãs e adicione as pausas."),
    "Orca Mega Debugger": ("Tools for people who write OrcaSlicer plugins.",
                           "Ferramentas para quem cria plugins do OrcaSlicer."),
    "Listing Exporter": ("Write your model listing from the sliced plate.",
                         "Escreva o anúncio do modelo a partir da placa fatiada."),
    "Workbench for Creality Cloud": ("All your Creality Cloud printers in one tab.",
                                     "Todas as suas impressoras da Creality Cloud em uma aba."),
    "Holiday Pop-ups": ("A small greeting on your country’s holidays.",
                        "Uma pequena saudação nos feriados do seu país."),
}

JS = r"""<script>
// @START@
// The button in <span id="rlMoreBox">. The page sends only a plugin id; the plugin's Python opens its page.
(function () {
    const LIST = [
@ROWS@
    ];
    const box = document.getElementById("rlMoreBox");
    if (!box) return;
    const pt = () => /^pt/i.test(document.documentElement.lang || "");
    const make = (tag, cls, text) => {
        const e = document.createElement(tag);
        e.className = cls;
        if (text) e.textContent = text;
        return e;
    };
    const style = make("style", "");
    style.textContent = `
html #rlMoreBox button.rl-more-open{flex:none;width:auto;margin:0;padding:3px 8px;border:1px solid transparent !important;border-radius:8px;background:transparent !important;color:var(--rl-muted) !important;font:600 12px/1.4 var(--rl-font);white-space:nowrap;cursor:pointer;box-shadow:none}
html #rlMoreBox button.rl-more-open:hover{color:var(--rl-fg) !important;border-color:var(--rl-border) !important;filter:none}
html #rlMoreBox.rl-more-icon .rl-more-word{display:none}
@media (max-width:1500px){html #rlMoreBox.rl-more-short .rl-more-word{display:none}}
html .rl-more-bg{position:fixed;inset:0;z-index:99999;display:flex;align-items:center;justify-content:center;background:var(--rl-overlay)}
html .rl-more-win{box-sizing:border-box;width:min(520px,94vw);max-height:88vh;overflow:auto;padding:16px;border:1px solid var(--rl-border-strong);border-radius:12px;background:var(--rl-panel);color:var(--rl-fg);font:13px/1.4 var(--rl-font);text-align:left}
html .rl-more-head{display:flex;align-items:center;gap:8px;margin:0 0 4px;font-size:15px;font-weight:700}
html .rl-more-note{margin:0 0 10px;color:var(--rl-muted);font-size:12px}
html .rl-more-win button{box-sizing:border-box;flex:none;margin:0;border:1px solid var(--rl-border);border-radius:8px;background:var(--rl-card);color:var(--rl-fg);font:13px/1.4 var(--rl-font);cursor:pointer;box-shadow:none}
html .rl-more-win button:hover{border-color:var(--rl-accent);filter:none}
html .rl-more-win button.rl-more-x{margin-left:auto;padding:2px 9px}
html .rl-more-win button.rl-more-item{display:block;width:100%;margin-top:6px;padding:8px 11px;text-align:left;white-space:normal}
html .rl-more-item b{display:block;color:var(--rl-accent-text)}
html .rl-more-item span{color:var(--rl-muted);font-size:12px}`;
    document.head.append(style);
    const open = make("button", "rl-more-open");
    open.type = "button";
    let bg = null;
    const close = () => { if (bg) { bg.remove(); bg = null; open.focus(); } };
    const show = () => {
        close();
        const p = pt();
        bg = make("div", "rl-more-bg");
        const win = make("div", "rl-more-win"), head = make("div", "rl-more-head");
        const x = make("button", "rl-more-x", "✕");
        bg.setAttribute("translate", "no");
        win.setAttribute("role", "dialog");
        win.setAttribute("aria-modal", "true");
        win.setAttribute("aria-label", p ? "Mais plugins" : "More plugins");
        x.type = "button";
        x.setAttribute("aria-label", p ? "Fechar" : "Close");
        x.onclick = close;
        head.append(make("span", "", p ? "🧩 Mais plugins de JaCaL" : "🧩 More plugins by JaCaL"), x);
        win.append(head, make("p", "rl-more-note", p ? "Gratuitos na Orca Cloud. Abrem no seu navegador."
                                                      : "Free on Orca Cloud. They open in your web browser."));
        for (const [id, name, en, br] of LIST) {
            const b = make("button", "rl-more-item");
            b.type = "button";
            b.append(make("b", "", name), make("span", "", p ? br : en));
            b.onclick = () => orca.postMessage({rl_more: id});
            win.append(b);
        }
        bg.append(win);
        bg.onclick = e => { if (e.target === bg) close(); };
        document.body.append(bg);
        x.focus();
    };
    open.onclick = show;
    document.addEventListener("keydown", e => { if (bg && e.key === "Escape") { e.stopPropagation(); close(); } }, true);
    const label = () => {
        const word = pt() ? "Mais plugins" : "More plugins";
        open.replaceChildren("🧩", make("span", "rl-more-word", " " + word));
        open.title = word + (pt() ? ": outros plugins gratuitos de JaCaL" : ": other free plugins by JaCaL");
        open.setAttribute("aria-label", word);
        if (bg) show();
    };
    box.setAttribute("translate", "no");
    box.append(open);
    label();
    new MutationObserver(label).observe(document.documentElement, {attributes: true, attributeFilter: ["lang"]});
})();
// @END@
</script>
"""

PY = '''# @START@
RL_MORE_URL = "@URL@"
RL_MORE_IDS = (
@IDS@
)


def more_plugins_on_message(data) -> bool:
    """Call at the top of the page's on_message. True when the message was the More plugins list's own.
    Opens only the pages above, in the web browser."""
    if isinstance(data, str) and '"rl_more"' in data:
        try:
            import json as _json
            data = _json.loads(data)
        except ValueError:
            return False
    if not isinstance(data, dict) or "rl_more" not in data:
        return False
    if data["rl_more"] in RL_MORE_IDS:
        try:
            import webbrowser as _browser
            _browser.open_new_tab(RL_MORE_URL + data["rl_more"])
        except Exception:
            pass
    return True
# @END@
'''


def others(folder):
    return [(link[len(URL):], name, *SHORT[f]) for f, name, link, _ in ITEMS if f and f != folder]


def fill(text):
    return text.replace("@START@", START + NOTE).replace("@END@", END).replace("@URL@", URL)


def js_block(folder):
    rows = ",\n".join("        " + json.dumps(list(r), ensure_ascii=False) for r in others(folder))
    out = fill(JS).replace("@ROWS@", rows)
    if "\\" in out or '"""' in out:
        raise SystemExit("the page block must not hold backslashes or triple quotes")
    return out


def py_block(folder):
    return fill(PY).replace("@IDS@", "\n".join(f'    "{r[0]}",' for r in others(folder)))


def html_block(folder):
    rows = "\n".join(f"<li>{r[1]}</li>" for r in others(folder))
    return (f"<!-- {START}{NOTE} -->\n<details style=\"margin-top:18px\"><summary style=\"cursor:pointer\">"
            f"🧩 __MORE__</summary>\n<p style=\"margin:8px 0\">__MORE_WHERE__</p><ul style=\"margin:0\">\n{rows}\n</ul></details>\n"
            f"<!-- {END} -->\n")


def put_js(page, folder):
    block = js_block(folder)
    if JS_RE.search(page):
        return JS_RE.sub(lambda m: block, page, count=1)
    i = page.rfind("</script>")
    if i < 0:
        raise SystemExit(f"{folder}: no script in the page")
    i += len("</script>")
    return page[:i] + "\n" + block.rstrip("\n") + page[i:]


def read(path):
    raw = path.read_bytes()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw[:4096]


def save(path, old, new, crlf):
    if new != old:
        path.write_bytes((new.replace("\n", "\r\n") if crlf else new).encode("utf-8"))
    print(("updated  " if new != old else "current  ") + str(path.relative_to(ROOT)))


def apply(folder):
    if folder == "MagForge":
        src = ROOT / folder / "src" / "magforge"
        old, crlf = read(src / "ui" / "app.html")
        save(src / "ui" / "app.html", old, put_js(old, folder), crlf)
        mod = src / "moreplugins.py"
        old, crlf = read(mod) if mod.is_file() else ("", False)
        save(mod, old, '"""The More plugins list: opens one of JaCaL\'s other plugins in the web browser."""\n' + py_block(folder), crlf)
        return
    files = list((ROOT / folder).glob("*_any_any.py"))
    if len(files) != 1:
        raise SystemExit(f"{folder}: expected one *_any_any.py, found {len(files)}")
    old, crlf = read(files[0])
    if folder == "Holiday Pop-ups":
        if not HTML_RE.search(old):
            raise SystemExit("Holiday Pop-ups: no More plugins block in CONFIG_HTML")
        save(files[0], old, HTML_RE.sub(lambda m: html_block(folder), old, count=1), crlf)
        return
    new = old
    if PY_RE.search(new):
        new = PY_RE.sub(lambda m: py_block(folder), new, count=1)
    else:
        m = re.search(r'^VERSION = "[^"]*"\n', new, re.M) or re.search(r"^    orca = None\n", new, re.M)
        if m:
            new = new[:m.end()] + "\n\n" + py_block(folder) + new[m.end():]
        else:  # Cloud Uploader: no VERSION line, so just before its languages section
            i = new.find("# " + "-" * 57 + "\n# LANGUAGES")
            if i < 0:
                raise SystemExit(f"{folder}: no VERSION line")
            new = new[:i] + py_block(folder) + "\n\n" + new[i:]
    page = PAGE_RE.search(new)
    new = new[:page.start(1)] + put_js(page.group(1), folder) + new[page.end(1):]
    save(files[0], old, new, crlf)


if __name__ == "__main__":
    for item in ITEMS:
        if item[0]:
            apply(item[0])
    if (ROOT / "JKS Orca Sync").is_dir():  # not published yet, so it isn't in the list itself
        apply("JKS Orca Sync")
