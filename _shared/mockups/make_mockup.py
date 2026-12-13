"""Render a how-to mock-up of a plugin page with fake data and numbered callouts.

Loads the plugin's real HTML (a string constant in its .py file), swaps the
`orca` bridge for a stub driven by a scenario script, and screenshots it with
headless Edge. The numbered steps are listed in a strip under the page.

    python make_mockup.py <scenario.json>

Scenario JSON:
  plugin   path to the plugin .py (relative to the repo root)
  var      name of the HTML constant, e.g. PAGE_HTML
  js       scenario script (relative to the scenario file): defines
           MOCK.onSend(msg) and uses emit(msg) to answer the page
  shots    list of {out, theme, title, setup (JS run after load), wait (ms),
           width, height, callouts:[{sel, n, text, pos, pad}]}
"""
import ast, json, os, subprocess, sys, tempfile, html

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def page_html(py_path, var):
    src = open(py_path, encoding="utf-8").read()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == var for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit(f"{var} not found in {py_path}")


STUB = r"""<script>
window.__lis=[]; window.MOCK={onSend(){}};
function emit(m){ setTimeout(()=>window.__lis.forEach(f=>f(m)),0); }
window.orca={ postMessage(o){ try{ MOCK.onSend(o); }catch(e){ console.error(e); } },
  onMessage(f){ window.__lis.push(f); }, send(o){ this.postMessage(o); } };
</script>"""

CALLOUT_JS = r"""<script>
window.__callouts=function(list){
  const css=document.createElement("style");
  css.textContent=`.mk-box{position:fixed;border:2.5px solid #ff7a1a;border-radius:9px;box-shadow:0 0 0 3px rgba(255,122,26,.25);pointer-events:none;z-index:99998}
  .mk-n{position:fixed;width:28px;height:28px;border-radius:50%;background:#ff7a1a;color:#fff;font:700 15px/28px "Segoe UI",sans-serif;text-align:center;box-shadow:0 2px 6px rgba(0,0,0,.45);z-index:99999;border:2px solid #fff}`;
  document.head.append(css);
  for(const c of list){
    const e=document.querySelector(c.sel); if(!e){ console.error("no "+c.sel); continue; }
    const r=e.getBoundingClientRect(), p=c.pad==null?4:c.pad;
    const b=document.createElement("div"); b.className="mk-box";
    Object.assign(b.style,{left:(r.left-p)+"px",top:(r.top-p)+"px",width:(r.width+2*p)+"px",height:(r.height+2*p)+"px"});
    const n=document.createElement("div"); n.className="mk-n"; n.textContent=c.n;
    const pos=c.pos||"tl"; let x=r.left-p-14, y=r.top-p-14;
    if(pos.includes("r")) x=r.right+p-14; if(pos.includes("b")) y=r.bottom+p-14;
    if(pos==="l") { x=r.left-p-34; y=r.top+r.height/2-14; }
    x=Math.max(2,Math.min(innerWidth-30,x)); y=Math.max(2,Math.min(innerHeight-30,y));
    Object.assign(n.style,{left:x+"px",top:y+"px"});
    document.body.append(b,n);
  }
};
</script>"""


def build(scn_path):
    scn = json.load(open(scn_path, encoding="utf-8"))
    base = os.path.dirname(os.path.abspath(scn_path))
    url = scn.get("url")  # live page from a preview server instead of the .py constant
    raw = "" if url else page_html(os.path.join(ROOT, scn["plugin"]), scn["var"])
    py = os.path.join(ROOT, scn["plugin"])
    try:
        ver = scn.get("version") or page_html(py, "VERSION")
    except SystemExit:
        ver = "1.0.0"
    raw = raw.replace("__VERSION__", ver)
    # "replace": {"__ICON__": "text"} or {"__ICON__": {"var": "TAB_ICON_SVG"}}
    for k, v in scn.get("replace", {}).items():
        raw = raw.replace(k, page_html(py, v["var"]) if isinstance(v, dict) else v)
    mock_js = (open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "helpers.js"), encoding="utf-8").read()
               + "\n{\n" + (open(os.path.join(base, scn["js"]), encoding="utf-8").read() if scn.get("js") else "") + "\n}")
    tmp = tempfile.mkdtemp(prefix="mockup_")
    for shot in scn["shots"]:
        w, h = shot.get("width", 1366), shot.get("height", 768)
        theme = shot.get("theme", "dark")
        if url:
            import urllib.request
            u = url.rstrip("/") + shot.get("path", "/")
            doc = urllib.request.urlopen(u).read().decode("utf-8").replace("__VERSION__", ver)
            head_inject = f'<base href="{url.rstrip("/")}/">' + CALLOUT_JS
        else:
            doc = raw
            head_inject = STUB + CALLOUT_JS
        head_inject += "<script>\n" + mock_js + "\n" + shot.get("pre", "") + "\n</script>"
        i =doc.lower().find("<script")
        doc = doc[:i] + head_inject + doc[i:] if i >= 0 else doc + head_inject
        doc = doc.replace("<html", f'<html data-orca-theme="{theme}"', 1)
        tail = ("<script>setTimeout(()=>{ try{ " + shot.get("setup", "") + " }catch(e){console.error(e)}"
                " setTimeout(()=>__callouts(" + json.dumps(shot.get("callouts", [])) + "),"
                + str(shot.get("calloutDelay", 600)) + "); }," + str(shot.get("wait", 400)) + ");</script>")
        j = doc.lower().rfind("</body>")
        doc = doc[:j] + tail + doc[j:] if j >= 0 else doc + tail
        inner = os.path.join(tmp, "inner_" + os.path.basename(shot["out"]) + ".html")
        open(inner, "w", encoding="utf-8").write(doc)

        steps = "".join(
            f'<div class="s"><b>{c["n"]}</b><span>{html.escape(c["text"])}</span></div>'
            for c in shot.get("callouts", []) if c.get("text"))
        dark = theme == "dark"
        n_c = len([c for c in shot.get("callouts", []) if c.get("text")])
        legend_h = shot.get("legend", (52 + 42 * -(-n_c // 3)) if steps else 0)
        outer = f"""<!doctype html><html><head><meta charset="utf-8"><style>
body{{margin:0;background:{'#0d0f12' if dark else '#e9ecef'};font:14px "Segoe UI",sans-serif;color:{'#eef1f4' if dark else '#1b1f24'}}}
iframe{{display:block;border:0;width:{w}px;height:{h}px}}
.lg{{height:{legend_h}px;box-sizing:border-box;padding:12px 18px;display:flex;flex-direction:column;gap:8px}}
.t{{font-weight:700;font-size:15px}} .t i{{font-style:normal;color:#ff7a1a}}
.ss{{display:grid;grid-template-columns:repeat({min(3, max(1, len(shot.get("callouts", []))))},1fr);gap:6px 22px}}
.s{{display:flex;gap:9px;align-items:flex-start;line-height:1.3}}
.s b{{flex:0 0 22px;height:22px;border-radius:50%;background:#ff7a1a;color:#fff;text-align:center;line-height:22px;font-size:13px}}
</style></head><body><iframe src="{os.path.basename(inner)}"></iframe>
<div class="lg"><div class="t"><i>{html.escape(scn.get('name',''))}</i> &nbsp;·&nbsp; {html.escape(shot.get('title',''))}</div><div class="ss">{steps}</div></div></body></html>"""
        outer_p = os.path.join(tmp, "outer_" + os.path.basename(shot["out"]) + ".html")
        open(outer_p, "w", encoding="utf-8").write(outer)
        out = os.path.join(ROOT, shot["out"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        r = subprocess.run([EDGE, "--headless=new", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--hide-scrollbars",
                        "--allow-file-access-from-files",
                        *(["--disable-web-security", "--user-data-dir=" + os.path.join(tmp, "prof")] if url else []), f"--window-size={w},{h + legend_h}",
                        f"--virtual-time-budget={shot.get('budget', 8000)}",
                        f"--screenshot={out}", "file:///" + outer_p.replace(os.sep, "/")]
                       + (["--enable-logging=stderr", "--v=0"] if os.environ.get("MOCK_DEBUG") else []),
                       check=True, capture_output=True, timeout=120, text=True, errors="replace")
        if os.environ.get("MOCK_DEBUG"):
            print("\n".join(l for l in r.stderr.splitlines() if "CONSOLE" in l))
        print("wrote", out)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        build(p)
