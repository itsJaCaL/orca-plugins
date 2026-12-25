"""Shared logo generator for JaCaL's OrcaSlicer plugins.

Every plugin gets the same look: a dark rounded tile with one symbol drawn in the
plugin's own colours (line art plus three-tone isometric fills).

    python make_logos.py            -> writes every plugin's branding/ folder
    python make_logos.py "Dynamic Flow Temp"

Per plugin this writes:
    branding/logo.svg       512 px source for the Orca Cloud page logo
    branding/logo.png       512 x 512 render to upload on the Orca Cloud page
    branding/mini_logo.svg  32 px tab icon (also embedded as TAB_ICON_SVG in the .py)

Rules for the mini logo: no <text>, no filters; explicit width/height (Orca draws
SVGs without them at zero size).

To add a plugin: add an entry to PLUGINS with a palette and a symbol function.
PNG rendering uses Microsoft Edge in headless mode.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

# light / mid / dark tones per palette
PALETTES = {
    "teal":   ("#7ff0dc", "#19b3a3", "#00796b"),
    "green":  ("#86efac", "#22c55e", "#15803d"),
    "blue":   ("#93c5fd", "#3b82f6", "#1d4ed8"),
    "aqua":   ("#a5f3fc", "#22d3ee", "#0e7490"),
    "orange": ("#fdba74", "#fb923c", "#c2410c"),
    "purple": ("#d8b4fe", "#a855f7", "#7e22ce"),
    "red":    ("#fca5a5", "#ef4444", "#b91c1c"),
}
TILE_BG = "#1a1d21"


def cube(cx, cy, r, pal, edge=None):
    """Isometric cube centred on (cx, cy); r = half width."""
    lt, md, dk = PALETTES[pal]
    h = r * 0.58  # iso rise
    top = f"M{cx} {cy-2*h} L{cx+r} {cy-h} L{cx} {cy} L{cx-r} {cy-h} Z"
    left = f"M{cx-r} {cy-h} L{cx} {cy} L{cx} {cy+r*1.15} L{cx-r} {cy+r*1.15-h} Z"
    right = f"M{cx} {cy} L{cx+r} {cy-h} L{cx+r} {cy+r*1.15-h} L{cx} {cy+r*1.15} Z"
    out = (f'<path d="{top}" fill="{lt}"/><path d="{left}" fill="{md}"/>'
           f'<path d="{right}" fill="{dk}"/>')
    if edge:
        out += (f'<path d="M{cx} {cy-2*h} L{cx+r} {cy-h} L{cx+r} {cy+r*1.15-h} L{cx} {cy+r*1.15} '
                f'L{cx-r} {cy+r*1.15-h} L{cx-r} {cy-h} Z" fill="none" stroke="{edge}" '
                f'stroke-width="10" stroke-linejoin="round" opacity="0.45"/>')
    return out


CLOUD = ("M320 640h384c96 0 168-68 168-154 0-76-56-138-130-150-24-112-122-194-242-194"
         "-112 0-206 72-238 174-82 14-144 84-144 170 0 86 68 154 202 154z")


# ---------------------------------------------------------------- symbols
def sym_library(w, mini):
    lt, md, dk = PALETTES["teal"]
    fill = "none" if mini else "#0e3532"
    return (f'<path d="M168 312a64 64 0 0 1 64-64h176c18 0 35 8 47 21l45 51h292a64 64 0 0 1 64 64'
            f'v380a64 64 0 0 1-64 64H232a64 64 0 0 1-64-64z" fill="{fill}" stroke="{md}" '
            f'stroke-width="{w}" stroke-linejoin="round"/>' + cube(512, 588, 150, "teal", edge="#0a2624"))


def sym_browser(w, mini):
    lt, md, dk = PALETTES["green"]
    return (f'<path d="{CLOUD}" fill="{"none" if mini else "#0f2a1a"}" stroke="{md}" stroke-width="{w}" '
            f'stroke-linejoin="round"/>'
            + cube(512, 470, 112, "green")
            # download arrow under the cloud
            + f'<path d="M512 700v150M448 790l64 64 64-64" fill="none" stroke="{lt}" '
              f'stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>')


def sym_uploader(w, mini):
    lt, md, dk = PALETTES["blue"]
    return (f'<path d="{CLOUD}" fill="{"none" if mini else "#0f1d36"}" stroke="{md}" stroke-width="{w}" '
            f'stroke-linejoin="round"/>'
            # gap in the cloud outline where the arrow passes
            + f'<path d="M512 880V400" stroke="{TILE_BG}" stroke-width="{w*2.6}" stroke-linecap="round"/>'
            + f'<path d="M512 880V380M412 480l100-100 100 100" fill="none" stroke="{lt}" '
              f'stroke-width="{w*1.1}" stroke-linecap="round" stroke-linejoin="round"/>')


def _card(x, pal, w, mini):
    lt, md, dk = PALETTES[pal]
    y0, y1, x1 = 410, 800, x + 270
    out = (f'<rect x="{x}" y="{y0}" width="270" height="{y1-y0}" rx="44" '
           f'fill="{"none" if mini else "#14171b"}" stroke="{md}" stroke-width="{w}"/>')
    # three settings sliders = a profile
    for i, (yy, kx) in enumerate(((510, 0.62), (605, 0.32), (700, 0.75))):
        out += (f'<path d="M{x+60} {yy}H{x1-60}" stroke="{dk if not mini else md}" '
                f'stroke-width="{w*0.6}" stroke-linecap="round"/>'
                f'<circle cx="{x+60+(270-120)*kx:.0f}" cy="{yy}" r="{w*0.85:.0f}" fill="{lt}"/>')
    return out


def sym_bridge(w, mini):
    g1, g2 = PALETTES["green"][1], PALETTES["aqua"][1]
    return (f'<defs><linearGradient id="br" gradientUnits="userSpaceOnUse" x1="230" y1="0" x2="794" y2="0">'
            f'<stop offset="0" stop-color="{g1}"/><stop offset="1" stop-color="{g2}"/></linearGradient></defs>'
            + _card(150, "green", w, mini) + _card(604, "aqua", w, mini)
            # bridge arc from the Creality card (green) to the Orca card (aqua)
            + f'<path d="M285 330C350 170 674 170 739 330" fill="none" stroke="url(#br)" '
              f'stroke-width="{w*1.1}" stroke-linecap="round"/>'
              f'<path d="M680 300l59 30 18-64" fill="none" stroke="{g2}" stroke-width="{w*1.1}" '
              f'stroke-linecap="round" stroke-linejoin="round"/>')


def sym_flowtemp(w, mini):
    cold, hot = PALETTES["blue"][1], PALETTES["orange"][1]
    return (f'<defs><linearGradient id="ft" gradientUnits="userSpaceOnUse" x1="230" y1="0" x2="794" y2="0">'
            f'<stop offset="0" stop-color="#38bdf8"/><stop offset="1" stop-color="{hot}"/></linearGradient></defs>'
            # gauge
            f'<path d="M282 650A260 260 0 1 1 742 650" fill="none" stroke="url(#ft)" '
            f'stroke-width="{w*1.3}" stroke-linecap="round"/>'
            f'<path d="M512 520L652 380" stroke="#f1f5f9" stroke-width="{w*0.95}" stroke-linecap="round"/>'
            f'<circle cx="512" cy="520" r="{w*1.25:.0f}" fill="#f1f5f9"/>'
            # flow wave
            f'<path d="M232 800c46-56 94-56 140 0s94 56 140 0 94-56 140 0 94 56 140 0" fill="none" '
            f'stroke="url(#ft)" stroke-width="{w}" stroke-linecap="round"/>')


def sym_debugger(w, mini):
    lt, md, dk = PALETTES["teal"]  # OrcaSlicer's own teal
    legs = ""
    for y, dx in ((520, 0), (620, 18), (720, 0)):
        legs += (f'<path d="M370 {y}H{250-dx}M654 {y}H{774+dx}" stroke="{md}" stroke-width="{w}" '
                 f'stroke-linecap="round"/>')
    return (legs
            + f'<path d="M440 300L380 220M584 300L644 220" stroke="{md}" stroke-width="{w}" stroke-linecap="round"/>'
            + f'<ellipse cx="512" cy="620" rx="150" ry="200" fill="{md}"/>'
            + f'<circle cx="512" cy="380" r="92" fill="{lt}"/>'
            + f'<path d="M512 450V810" stroke="{dk}" stroke-width="{w*0.7}"/>'
            + f'<path d="M420 560h184M430 680h164" stroke="{dk}" stroke-width="{w*0.5}" stroke-linecap="round" opacity="0.7"/>')


def sym_magforge(w, mini):
    red_lt, red, red_dk = PALETTES["red"]
    lt, md, dk = PALETTES["teal"]
    sw = w * 2.6
    # print layers under the magnet
    layers = "".join(f'<rect x="{232 + i * 14}" y="{700 + i * 64}" width="{560 - i * 28}" height="{w * 0.95:.0f}" rx="{w * 0.45:.0f}" '
                     f'fill="{(md, dk, dk)[i]}" opacity="{(1, 0.85, 0.65)[i]}"/>' for i in range(3))
    # horseshoe magnet: red body, light pole tips
    u = f'M382 210V430A130 130 0 0 0 642 430V210'
    body = f'<path d="{u}" fill="none" stroke="{red}" stroke-width="{sw:.0f}"/>'
    tips = (f'<path d="M382 210V300M642 210V300" stroke="#e5e7eb" stroke-width="{sw:.0f}"/>'
            f'<path d="M382 210V232M642 210V232" stroke="#ffffff" stroke-width="{sw:.0f}" opacity="0.6"/>')
    return layers + body + tips


def sym_listing(w, mini):
    lt, md, dk = PALETTES["orange"]
    # a listing page: picture box, text lines, and a tick
    page = (f'<rect x="232" y="150" width="560" height="724" rx="70" fill="{"none" if mini else "#2a1708"}" '
            f'stroke="{md}" stroke-width="{w}"/>')
    pic = cube(512, 380, 120, "orange") if not mini else ""
    lines = "".join(f'<path d="M340 {y}H{x}" stroke="{lt if mini else dk}" stroke-width="{w*(1 if mini else 0.8):.0f}" '
                    f'stroke-linecap="round"/>' for y, x in (((330, 684), (450, 684), (570, 560)) if mini
                                                           else ((560, 684), (650, 684), (740, 540))))
    tick = (f'<path d="M{560 if mini else 590} {700 if mini else 720}l70 70 130-150" fill="none" stroke="{lt}" '
            f'stroke-width="{w*(1 if mini else 1.3):.0f}" stroke-linecap="round" stroke-linejoin="round"/>')
    return page + pic + lines + tick


def sym_workbench(w, mini):
    lt, md, dk = PALETTES["purple"]
    fill = "none" if mini else "#1e1030"
    out = ""
    # 2 x 2 grid of printer tiles: one printer per tile, like a print farm
    for i, (x, y) in enumerate(((172, 172), (548, 172), (172, 548), (548, 548))):
        out += (f'<rect x="{x}" y="{y}" width="304" height="304" rx="64" fill="{fill}" '
                f'stroke="{md if i else lt}" stroke-width="{w}"/>')
        if i:  # progress bar on the other three tiles
            out += (f'<path d="M{x+70} {y+214}H{x+234}" stroke="{dk if not mini else md}" stroke-width="{w*0.7:.0f}" '
                    f'stroke-linecap="round"/><path d="M{x+70} {y+214}H{x+70+[0,120,60,150][i]}" stroke="{lt}" '
                    f'stroke-width="{w*0.7:.0f}" stroke-linecap="round"/>')
    return out + cube(324, 330, 92, "purple")


def sym_holiday(w, mini):
    lt, md, dk = PALETTES["green"]
    fill = "none" if mini else "#0f2e1b"
    r = 40 if mini else 32
    balls = "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>' for x, y, c in
                    ((530, 440, "#fbbf24"), (440, 606, "#ef4444"), (590, 672, "#60a5fa")))
    return (f'<path d="M512 790v96" stroke="#b45309" stroke-width="{w * 1.4:.0f}" stroke-linecap="round"/>'
            f'<path d="M512 196L342 420h84L292 600h104L236 790h552L628 600h104L598 420h84z" fill="{fill}" stroke="{md}" '
            f'stroke-width="{w}" stroke-linejoin="round"/>{balls}<circle cx="512" cy="186" r="{r * 1.35:.0f}" fill="#fbbf24"/>')


PLUGINS = {
    "Local Model Library": sym_library,
    "Creality Cloud Browser": sym_browser,
    "Creality Cloud Uploader": sym_uploader,
    "Creality Print Profile Bridge": sym_bridge,
    "Dynamic Flow Temp": sym_flowtemp,
    "Orca Mega Debugger": sym_debugger,
    "MagForge": sym_magforge,
    "Listing Exporter": sym_listing,
    "Holiday Pop-ups": sym_holiday,
    "Workbench for Creality Cloud": sym_workbench,
}


# ---------------------------------------------------------------- output
def logo_svg(symbol):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 1024 1024">
  <defs>
    <linearGradient id="tile" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#22272e"/>
      <stop offset="1" stop-color="#14171b"/>
    </linearGradient>
  </defs>
  <rect width="1024" height="1024" rx="224" fill="url(#tile)"/>
  <rect x="6" y="6" width="1012" height="1012" rx="219" fill="none" stroke="#ffffff" stroke-opacity="0.07" stroke-width="12"/>
  {symbol(40, False)}
</svg>
"""


def mini_svg(symbol):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024">'
            f'<rect width="1024" height="1024" rx="224" fill="{TILE_BG}"/>{symbol(62, True)}</svg>')


def render_png(svg_path: Path, png_path: Path, size: int):
    edge = next((p for p in EDGE_PATHS if os.path.exists(p)), None)
    if not edge:
        print("  (Edge not found: skipped PNG)")
        return
    html = Path(tempfile.mkdtemp()) / "render.html"
    html.write_text(f'<!doctype html><body style="margin:0;background:transparent">'
                    f'<img src="{svg_path.as_uri()}" width="{size}" height="{size}" style="display:block">',
                    encoding="utf-8")
    subprocess.run([edge, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                    "--default-background-color=00000000", f"--window-size={size},{size}",
                    f"--screenshot={png_path}", html.as_uri()],
                   check=False, capture_output=True, timeout=60)


def build(name):
    folder = ROOT / name / "branding"
    folder.mkdir(parents=True, exist_ok=True)
    sym = PLUGINS[name]
    (folder / "logo.svg").write_text(logo_svg(sym), encoding="utf-8")
    (folder / "mini_logo.svg").write_text(mini_svg(sym), encoding="utf-8")
    render_png(folder / "logo.svg", folder / "logo.png", 512)
    print(f"  {name}: logo.svg, logo.png, mini_logo.svg")


if __name__ == "__main__":
    names = sys.argv[1:] or list(PLUGINS)
    for n in names:
        build(n)
