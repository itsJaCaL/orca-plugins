# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Dynamic Flow Temp"
# description = "Raise and lower nozzle temperature automatically with volumetric flow: fast prints without under-extrusion."
# author = "JaCaL"
# version = "1.4.4"
# ///
"""Dynamic Flow Temp for OrcaSlicer (v1.4.4).

Reads the sliced G-code, works out the volumetric flow of every move and adds
M104 temperature changes ahead of time (with lookahead, peak hold and a
first-layer bypass). Runs automatically on export / print.

Plugin type: Slicing pipeline. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import os
import re
import sys
import math
import subprocess
import tempfile
import threading
import json
import hashlib
import shutil
import time
import traceback
from array import array
from bisect import bisect_right
from collections import deque

import orca

VERSION = "1.4.4"
FIRST_LAYER_Z = 0.4

DEFAULTS = {
    "TEMP_MODE": "filament",   # "filament" = follow the filament preset, "fixed" = numbers below
    "BASE_TEMP": 0.0,          # 0 = blank: use the filament preset's nozzle temperature
    "MAX_BOOST": 40.0,         # filament mode: max temp = filament temp + this
    "BASE_FLOW": 10.0,
    "MAX_TEMP": 0.0,           # 0 = blank: no cap, base + MAX_BOOST
    "MAX_FLOW": 65.0,          # 0 = use the filament's "max volumetric speed"
    "DEADBAND": 1.0,
    "LOOKAHEAD_HEAT": 2.0,
    "LOOKAHEAD_COOL": 4.5,
    "WINDOW_SIZE": 0.5,
    "PEAK_HOLD": 10.0,         # s; 0 = off (cool down as soon as flow drops)
    "MIN_TEMP": 0.0,           # fixed mode: coolest for slow sections; 0 = never below base
    "MAX_DROP": 0.0,           # filament mode: min temp = filament temp - this; 0 = off
    "MIN_FLOW": 2.0,           # at or below this flow the nozzle is at the minimum temperature
}

# Settings a filament type (PLA, PETG, PC...) may override; blank = use the main value.
MATERIAL_KEYS = ("BASE_TEMP", "MAX_TEMP", "MAX_BOOST", "MIN_TEMP", "MAX_DROP", "BASE_FLOW", "MAX_FLOW", "MIN_FLOW", "PEAK_HOLD")
MATERIAL_TYPES = ("PLA", "PETG", "ABS", "ASA", "PC", "PA", "TPU")


DEFAULT_MATERIALS = [{"name": t} for t in MATERIAL_TYPES]
PIPELINE_NAME = "Dynamic Flow Temp Adjuster"

TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><defs><linearGradient id="ft" gradientUnits="userSpaceOnUse" x1="230" y1="0" x2="794" y2="0"><stop offset="0" stop-color="#38bdf8"/><stop offset="1" stop-color="#fb923c"/></linearGradient></defs><path d="M282 650A260 260 0 1 1 742 650" fill="none" stroke="url(#ft)" stroke-width="80.6" stroke-linecap="round"/><path d="M512 520L652 380" stroke="#f1f5f9" stroke-width="58.9" stroke-linecap="round"/><circle cx="512" cy="520" r="78" fill="#f1f5f9"/><path d="M232 800c46-56 94-56 140 0s94 56 140 0 94-56 140 0 94 56 140 0" fill="none" stroke="url(#ft)" stroke-width="62" stroke-linecap="round"/></svg>"""


def config_page():
    """Configure... in the process sidebar: everything now lives in the tab."""
    return r"""<!doctype html><html lang="en"><meta charset="utf-8">
<style>:root{color-scheme:dark;font:14px system-ui,sans-serif}:root[data-orca-theme="light"]{color-scheme:light}body{padding:16px 20px;line-height:1.5}
b{color:light-dark(#c2410c,#fb923c)}</style>
<h3>Settings are in the <b>Flow Temp</b> tab</h3>
<p>Open the <b>Flow Temp</b> tab at the top of OrcaSlicer to change temperatures, add your own materials and check the last export.</p>
<p>Those settings are shared by every process preset, so switching process or filament never loses them.</p>
</html>"""


TAB_HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<style>
/* rl: no-look */
/* Light or dark follows OrcaSlicer's theme: the shared theme block at the end sets color-scheme
   from Orca's data-orca-theme, so light-dark() below picks the right side. */
:root{font:14px var(--rl-font);--line:var(--rl-border);--muted:var(--rl-muted);--card:var(--rl-card);--acc:#147c60;--warn:light-dark(#c2410c,#fb923c);--okc:light-dark(#15803d,#4ade80)}
html,body{background:var(--rl-canvas);color:var(--rl-fg)}
*{box-sizing:border-box}
body{margin:0;padding:18px 24px 90px;max-width:1100px}
header{display:flex;align-items:center;gap:12px;margin-bottom:14px}
header svg{width:40px;height:40px}
h1{font-size:20px;margin:0}
h2{font-size:15px;margin:0 0 8px}
.ver{color:var(--muted);font-size:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.ok{color:var(--okc);font-weight:600}.bad{color:var(--warn);font-weight:600}
.muted{color:var(--muted);font-size:12px;line-height:1.45}
.kv{display:grid;grid-template-columns:auto 1fr;gap:3px 12px;font-size:13px;margin:6px 0}
.kv span:nth-child(odd){color:var(--muted)}
button{padding:8px 14px;border:0;border-radius:6px;background:var(--acc);color:#fff;cursor:pointer;font:inherit}
button.ghost{background:transparent;color:inherit;border:1px solid var(--line)}
button:disabled{opacity:.45;cursor:default}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
section{margin-top:22px}
.setting{display:grid;grid-template-columns:240px 200px 1fr;gap:14px;align-items:center;padding:10px 0;border-bottom:1px solid var(--line)}
.setting label{font-weight:600}
input[type=number],input[type=text],select{width:100%;padding:7px;border:1px solid var(--rl-border-strong);border-radius:6px;font:inherit;background:transparent;color:inherit}
.unit{display:flex;align-items:center;gap:6px}.unit input{flex:1}
table{border-collapse:collapse;width:100%;margin-top:8px}
th{font-size:12px;font-weight:600;text-align:left;padding:6px;color:var(--muted);border-bottom:1px solid var(--line)}
td{padding:4px 6px;border-bottom:1px solid var(--rl-border)}
td input{padding:5px}
td.name input{font-weight:600}
tr.match td{background:light-dark(#e7f6ef,#12301f)}
.x{background:transparent;color:var(--muted);padding:4px 8px;border:0;font-size:16px}
.hidden{display:none}
#fixMe{border:2px solid var(--warn);margin:0 0 14px}#fixMe h2{color:var(--warn);margin:0 0 6px}#fixMe li{margin:6px 0}#fixMe button{margin-left:8px;padding:2px 10px}
input.needfix{border:2px solid var(--warn)!important;background:light-dark(#fff1e6,#3a1d0e)!important}
label.needfix{color:var(--warn)}
.chip{display:inline-block;padding:2px 8px;border-radius:99px;background:var(--rl-card2);font-size:12px;margin:2px 4px 2px 0}
footer{position:fixed;left:0;right:0;bottom:0;padding:12px 24px;background:var(--rl-panel);border-top:1px solid var(--line);display:flex;align-items:center;gap:14px}
#toast{font-weight:600}
@media (forced-colors:active){button:not(.x){border:1px solid ButtonText}}
/* ==== 3D RoyaL Lab theme: start (copied from _shared/theme.css by apply_theme.py; edit it there) ==== */
/* Follows OrcaSlicer's light / dark theme and Windows contrast themes.
   Orca injects --orca-bg/fg/muted/border/accent/accent-fg/font and sets
   <html data-orca-theme="dark|light">, and updates both live when the theme changes.
   Plugins use only the --rl-* names below, never fixed colours. */
:root{
  color-scheme:dark;
  --rl-bg:var(--orca-bg,#16181c);
  --rl-fg:var(--orca-fg,#eef1f4);
  --rl-muted:var(--orca-muted,#98a1ad);
  --rl-font:var(--orca-font,system-ui,-apple-system,"Segoe UI",sans-serif);
  /* surfaces (dark fallbacks; mixed from Orca's colours below when supported) */
  --rl-canvas:#16181c; --rl-panel:#1c2025; --rl-card:#23282f; --rl-card2:#2b3139; --rl-hover:#2f353e;
  --rl-field:#16181c; --rl-well:#111418; --rl-faint:#3b434d;
  --rl-border:#343942; --rl-border-strong:#4a525e; --rl-scroll:#3a414c;
  /* brand + status */
  --rl-accent:#19b3a3; --rl-accent-2:#64d8cb; --rl-accent-text:#4fd1c1;
  --rl-accent-soft:rgba(25,179,163,.18); --rl-accent-glow:rgba(25,179,163,.22);
  --rl-on-accent:#04110a;
  --rl-grad:linear-gradient(135deg,#19b3a3,#64d8cb);
  --rl-grad-text:linear-gradient(90deg,#19b3a3,#64d8cb);
  --rl-halo:rgba(25,179,163,.13);
  --rl-sheen:rgba(255,255,255,.035);
  --rl-danger:#ff7b72; --rl-warn:#f0b429; --rl-ok:#37c871; --rl-info:#8ec5ff;
  --rl-shadow:rgba(0,0,0,.35); --rl-overlay:rgba(0,0,0,.55);
}
@supports (color:color-mix(in srgb,red,blue)){
  :root{
    --rl-canvas:var(--rl-bg);
    --rl-field:var(--rl-bg);
    --rl-panel:color-mix(in srgb,var(--rl-bg) 95%,var(--rl-fg));
    --rl-card:color-mix(in srgb,var(--rl-bg) 91%,var(--rl-fg));
    --rl-card2:color-mix(in srgb,var(--rl-bg) 87%,var(--rl-fg));
    --rl-hover:color-mix(in srgb,var(--rl-bg) 84%,var(--rl-fg));
    --rl-well:color-mix(in srgb,var(--rl-bg) 72%,#000);
    --rl-faint:color-mix(in srgb,var(--rl-bg) 78%,var(--rl-fg));
    --rl-border:color-mix(in srgb,var(--rl-bg) 80%,var(--rl-fg));
    --rl-border-strong:color-mix(in srgb,var(--rl-bg) 66%,var(--rl-fg));
    --rl-scroll:color-mix(in srgb,var(--rl-bg) 76%,var(--rl-fg));
  }
}
:root[data-orca-theme="light"]{
  color-scheme:light;
  --rl-bg:var(--orca-bg,#ffffff);
  --rl-fg:var(--orca-fg,#262e30);
  --rl-muted:var(--orca-muted,#5f6b76);
  --rl-canvas:#f3f4f6; --rl-panel:#ffffff; --rl-card:#ffffff; --rl-card2:#f6f7f9; --rl-hover:#eef0f3;
  --rl-field:#ffffff; --rl-well:#eef0f3; --rl-faint:#b9c0c8;
  --rl-border:#d5d9de; --rl-border-strong:#aab2bc; --rl-scroll:#c3c9d0;
  --rl-accent:#00796b; --rl-accent-2:#00a392; --rl-accent-text:#00695c;
  --rl-accent-soft:rgba(0,137,123,.12); --rl-accent-glow:rgba(0,137,123,.20);
  --rl-on-accent:#ffffff;
  --rl-grad:linear-gradient(135deg,#00695c,#00796b);
  --rl-grad-text:linear-gradient(90deg,#00796b,#00a392);
  --rl-halo:rgba(0,137,123,.08);
  --rl-sheen:rgba(255,255,255,0);
  --rl-danger:#b42318; --rl-warn:#a15c00; --rl-ok:#137333; --rl-info:#2563aa;
  --rl-shadow:rgba(16,24,40,.10); --rl-overlay:rgba(16,24,40,.40);
}
@supports (color:color-mix(in srgb,red,blue)){
  :root[data-orca-theme="light"]{
    --rl-canvas:color-mix(in srgb,var(--rl-bg) 96%,var(--rl-fg));
    --rl-panel:var(--rl-bg);
    --rl-card:var(--rl-bg);
    --rl-field:var(--rl-bg);
    --rl-card2:color-mix(in srgb,var(--rl-bg) 96%,var(--rl-fg));
    --rl-hover:color-mix(in srgb,var(--rl-bg) 93%,var(--rl-fg));
    --rl-well:color-mix(in srgb,var(--rl-bg) 94%,var(--rl-fg));
    --rl-faint:color-mix(in srgb,var(--rl-bg) 70%,var(--rl-fg));
    --rl-border:color-mix(in srgb,var(--rl-bg) 82%,var(--rl-fg));
    --rl-border-strong:color-mix(in srgb,var(--rl-bg) 62%,var(--rl-fg));
    --rl-scroll:color-mix(in srgb,var(--rl-bg) 74%,var(--rl-fg));
  }
}
/* "Increase contrast" without a full contrast theme: stronger lines and grey text */
@media (prefers-contrast:more){
  :root{--rl-border:var(--rl-border-strong);}
  @supports (color:color-mix(in srgb,red,blue)){
    :root{--rl-muted:color-mix(in srgb,var(--orca-muted,#98a1ad) 40%,var(--rl-fg));}
  }
}

/* ---- always on: scrollbars and keyboard focus ---- */
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-track{background:transparent}::-webkit-scrollbar-thumb{background:var(--rl-scroll);border-radius:8px}::-webkit-scrollbar-thumb:hover{background:var(--rl-accent)}
:focus-visible{outline:2px solid var(--rl-accent);outline-offset:1px;}


/* ---- Windows contrast themes ----
   The browser swaps every colour for the user's contrast colours. Undo the effects that
   would hide things (gradient text, background-only selection) and mark state with
   system colours, which are kept as written. */
@media (forced-colors:active){
  html,body{background:Canvas !important;}
  .topbar,.top{background:Canvas !important;border-image:none !important;border-bottom:1px solid CanvasText !important;box-shadow:none;}
  .brand .bt{background:none;-webkit-background-clip:border-box;background-clip:border-box;color:CanvasText;}
  .btn-primary,.primary-btn,.btn.primary,.search-wrap button{background:ButtonFace !important;color:ButtonText !important;border:2px solid ButtonText !important;box-shadow:none;}
  button:disabled,.btn:disabled{color:GrayText !important;border-color:GrayText !important;}
  /* Only controls (buttons, links, list rows, tabs...): pages and panels shown with .on/.active stay
     normal. Add class rl-sel to any other element whose selected state should show.
     :root lifts these above the look rules (.chip.on etc.). forced-color-adjust:none stops the
     browser drawing a Canvas box behind the HighlightText; every colour set here is a system one. */
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]){forced-color-adjust:none;background:Highlight !important;color:HighlightText !important;border-color:Highlight !important;box-shadow:none !important;}
  .sel{outline:3px solid Highlight !important;outline-offset:-1px;border-color:Highlight !important;box-shadow:none !important;}
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]) *:not(input,select,textarea,option){forced-color-adjust:none;color:HighlightText !important;}
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]) :is(input,select,textarea){forced-color-adjust:auto;}
  /* Colour data (filament swatches, colour pickers) keeps its real colour. Give such elements
     class "sw" or "swatch" (or a data-colour attribute). */
  .sw,.swatch,[data-colour]{forced-color-adjust:none;border:1px solid CanvasText !important;}
  .card:hover,.model-card:hover,.lib-card:hover{border-color:Highlight !important;box-shadow:none;}
  input:focus,select:focus,textarea:focus,.search:focus-within,.search-wrap:focus-within,:focus-visible{outline:2px solid Highlight !important;outline-offset:1px;box-shadow:none !important;}
  ::-webkit-scrollbar-thumb{background:CanvasText}
}
/* ==== 3D RoyaL Lab theme: end ==== */
</style></head><body>
<header>__ICON__<div><h1>Dynamic Flow Temp</h1><div class="ver">Raises and lowers nozzle temperature with volumetric flow · v__VERSION__</div></div></header>

<div id="fixMe" class="card hidden"><h2>⚠ Check these settings (changed in 1.4.4)</h2><ul id="fixList"></ul><div class="muted">The red boxes stay red until you change them or press Keep, then Save.</div></div>
<div class="cards">
  <div class="card">
    <h2>This process</h2>
    <div id="procState" class="muted">Loading…</div>
    <div id="filaments" class="muted" style="margin-top:8px"></div>
    <div class="row"><button id="enable" class="hidden">Turn on for this process</button><button class="ghost" id="refresh">Refresh</button></div>
  </div>
  <div class="card">
    <h2>Check before printing</h2>
    <div class="muted">Runs Dynamic Flow Temp on the plate you just sliced and opens the result in a separate OrcaSlicer viewer window. No export needed, and your project stays as it is. The preview copy is deleted when you close the viewer. In the viewer, search the G-code for <code>FlowTemp</code> to see every change.</div>
    <div class="row"><button id="check">Check current slice</button></div>
    <div id="checkResult" class="muted"></div>
    <h2 style="margin-top:14px">Last export</h2>
    <div id="lastRun" class="muted">Nothing exported yet. It runs by itself when you export or print.</div>
  </div>
</div>

<section>
  <h2>Temperature</h2>
  <div class="setting"><label for="TEMP_MODE">Temperature source</label>
    <select id="TEMP_MODE"><option value="filament">Follow filament preset</option><option value="fixed">Fixed values</option></select>
    <span class="muted">Follow filament preset: the base temperature is the nozzle temperature of the filament you slice with. Fixed values: the base and maximum below, for every filament.</span></div>
  <div class="setting fixed-only"><label for="BASE_TEMP">Base temperature</label><span class="unit"><input id="BASE_TEMP" type="number" step="any"> °C</span>
    <span class="muted">Used when printing slowly (your normal temperature). Blank = the filament preset's nozzle temperature.</span></div>
  <div class="setting"><label for="MAX_TEMP">Maximum temperature</label><span class="unit"><input id="MAX_TEMP" type="number" step="any"> °C</span>
    <span class="muted">The hottest the nozzle may get, in both modes. With Follow filament preset it caps the boost. Blank = no cap: base + Maximum boost.</span></div>
  <div class="setting fixed-only"><label for="MIN_TEMP">Minimum temperature</label><span class="unit"><input id="MIN_TEMP" type="number" step="any" min="0"> °C</span>
    <span class="muted">Coolest it will ever go. Below the base: cooler for slow printing (overhangs, bridges, small layers). Above the base: the base is raised to it. 0 = off.</span></div>
  <div class="setting filament-only"><label for="MAX_DROP">Maximum drop</label><span class="unit"><input id="MAX_DROP" type="number" step="any" min="0"> °C</span>
    <span class="muted">How far below the filament's temperature it may go when printing slowly (220 °C − 10 = 210 °C). 0 = never below.</span></div>
  <div class="setting"><label for="MAX_BOOST">Maximum boost</label><span class="unit"><input id="MAX_BOOST" type="number" step="any"> °C</span>
    <span class="muted">How far above the base temperature it may go at maximum flow (220 °C + 40 = 260 °C), never above the Maximum temperature if one is set.</span></div>
</section>

<section>
  <h2>Flow</h2>
  <div class="setting"><label for="BASE_FLOW">Base volumetric flow</label><span class="unit"><input id="BASE_FLOW" type="number" step="any"> mm³/s</span>
    <span class="muted">At this flow the nozzle is at the base temperature. Above it heats up; below it cools down if a minimum temperature or drop is set.</span></div>
  <div class="setting"><label for="MIN_FLOW">Minimum flow rate</label><span class="unit"><input id="MIN_FLOW" type="number" step="any" min="0"> mm³/s</span>
    <span class="muted">At or below this flow the nozzle reaches the minimum temperature. Only used when lowering is on.</span></div>
  <div class="setting"><label for="MAX_FLOW">Maximum flow rate</label><span class="unit"><input id="MAX_FLOW" type="number" step="any"> mm³/s</span>
    <span class="muted">At this flow the nozzle reaches the maximum temperature. 0 = use the filament's Max volumetric speed.</span></div>
  <div class="setting"><label for="WINDOW_SIZE">Flow averaging window</label><span class="unit"><input id="WINDOW_SIZE" type="number" step="any"> s</span>
    <span class="muted">Averages flow over this time so tiny corners don't make the temperature jump.</span></div>
</section>

<section>
  <h2>Timing</h2>
  <div class="setting"><label for="LOOKAHEAD_HEAT">Heating lookahead</label><span class="unit"><input id="LOOKAHEAD_HEAT" type="number" step="any"> s</span>
    <span class="muted">Start heating this long before a fast section.</span></div>
  <div class="setting"><label for="LOOKAHEAD_COOL">Cooling lookahead</label><span class="unit"><input id="LOOKAHEAD_COOL" type="number" step="any"> s</span>
    <span class="muted">Start cooling this long before a slow section. Cooling usually takes longer.</span></div>
  <div class="setting"><label for="PEAK_HOLD">Peak hold window</label><span class="unit"><input id="PEAK_HOLD" type="number" step="any" min="0"> s</span>
    <span class="muted">Before cooling, look this far ahead: if another fast section is coming, stay hot. 0 = off. Fast ceramic hotends 0–5 s, big heater blocks 15–30 s.</span></div>
  <div class="setting"><label for="DEADBAND">Temperature deadband</label><span class="unit"><input id="DEADBAND" type="number" step="any"> °C</span>
    <span class="muted">Only write a new command when the target changes by at least this much.</span></div>
</section>

<section>
  <h2>Materials</h2>
  <div class="muted">Different values per filament type. Each filament you slice with uses one row: first a row whose name is part of the <b>filament preset name</b> (a "Silk" row matches "Bambu PLA Silk"), otherwise its <b>Filament type</b> (PLA-CF and PLA+ use the PLA row). Add any name you like. Blank cells use the settings above. Highlighted rows match the filaments on your plate.</div>
  <table id="materials"><thead><tr><th>Filament type</th><th class="fixed-only">Base °C</th><th>Max °C</th><th class="fixed-only">Min °C</th><th>Boost °C</th><th class="filament-only">Drop °C</th><th>Base flow</th><th>Max flow</th><th>Min flow</th><th>Peak hold s</th><th></th></tr></thead><tbody></tbody></table>
  <div class="row"><button class="ghost" id="addMat">+ Add material</button><button class="ghost" id="addMine">+ Add my current filament types</button></div>
</section>

<footer><button id="save">Save settings</button><span id="toast"></span><span class="muted" style="margin-left:auto">Shared by every process preset.</span></footer>

<script>
const $ = id => document.getElementById(id);
const BLANK0 = {BASE_TEMP:"filament temp", MAX_TEMP:"no cap"};  // blank = no built-in temperature
const FIELDS = ["TEMP_MODE","BASE_TEMP","MAX_TEMP","MAX_BOOST","MIN_TEMP","MAX_DROP","BASE_FLOW","MAX_FLOW","MIN_FLOW","WINDOW_SIZE","LOOKAHEAD_HEAT","LOOKAHEAD_COOL","PEAK_HOLD","DEADBAND"];
const MKEYS = [["BASE_TEMP","fixed-only"],["MAX_TEMP",""],["MIN_TEMP","fixed-only"],["MAX_BOOST",""],["MAX_DROP","filament-only"],["BASE_FLOW",""],["MAX_FLOW",""],["MIN_FLOW",""],["PEAK_HOLD",""]];
let S = {settings:{}, filaments:[], dirty:false};
function send(o){ try{ orca.postMessage(o); }catch(e){ console.error(e); } }
function toast(t, err){ const el=$("toast"); el.textContent=t; el.style.color=err?"var(--warn)":""; clearTimeout(toast.t); toast.t=setTimeout(()=>el.textContent="",4000); }
function esc(s){ return String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }

function showMode(){
  const f = $("TEMP_MODE").value === "filament";
  document.querySelectorAll(".fixed-only").forEach(e=>e.classList.toggle("hidden", f));
  document.querySelectorAll(".filament-only").forEach(e=>e.classList.toggle("hidden", !f));
}
$("TEMP_MODE").onchange = ()=>{ showMode(); S.dirty=true; };

function matchRow(names, ft, presetName){
  const up=names.map(n=>(n||"").trim().toUpperCase());
  const pn=(presetName||"").toUpperCase();
  if(pn){
    let hit=-1;
    up.forEach((n,k)=>{ if(!n) return; const re=new RegExp("(?<![A-Z0-9])"+n.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+"(?![A-Z0-9])");
      if(re.test(pn) && (hit<0 || n.length>up[hit].length)) hit=k; });
    if(hit>=0) return hit;
  }
  ft=(ft||"").trim().toUpperCase(); if(!ft) return -1;
  let i=up.indexOf(ft); if(i>=0) return i;
  let best=-1;
  up.forEach((n,k)=>{ if(n && ft.startsWith(n) && (ft.length===n.length || !/[A-Z]/.test(ft[n.length])) && (best<0 || n.length>up[best].length)) best=k; });
  return best;
}

function addRow(m){
  const tr=document.createElement("tr");
  tr.innerHTML='<td class="name"><input type="text" placeholder="e.g. PLA Silk" data-k="name"></td>'+
    MKEYS.map(([k,c])=>'<td class="'+c+'"><input type="number" step="any" min="0" placeholder="main" data-k="'+k+'"></td>').join("")+
    '<td><button class="x" title="Remove">✕</button></td>';
  tr.querySelectorAll("input").forEach(el=>{ const v=m[el.dataset.k]; if(v!==undefined&&v!==null) el.value=v; el.oninput=()=>{S.dirty=true; markMatches();}; });
  tr.querySelector(".x").onclick=()=>{ tr.remove(); S.dirty=true; markMatches(); checkFix(); };
  $("materials").querySelector("tbody").appendChild(tr);
  showMode();   // hide the columns of the other temperature mode in the new row too
}
function readRows(){
  return [...$("materials").querySelectorAll("tbody tr")].map(tr=>{
    const m={}; tr.querySelectorAll("input").forEach(el=>{
      if(el.dataset.k==="name") m.name=el.value.trim();
      else if(el.value.trim()!=="" && isFinite(Number(el.value))) m[el.dataset.k]=Number(el.value);
    }); return m; }).filter(m=>m.name);
}
function markMatches(){
  const rows=[...$("materials").querySelectorAll("tbody tr")];
  const names=rows.map(tr=>tr.querySelector('[data-k="name"]').value);
  rows.forEach(tr=>tr.classList.remove("match"));
  const used=new Set(); S.filaments.forEach(f=>{ const i=matchRow(names,f.type,f.name); if(i>=0) used.add(i); });
  used.forEach(i=>rows[i].classList.add("match"));
  renderFilaments(names);
}
function renderFilaments(names){
  if(!S.filaments.length){ $("filaments").textContent=""; return; }
  names = names || readRows().map(m=>m.name);
  $("filaments").innerHTML="Filaments on the plate: "+S.filaments.map(f=>{
    const i=matchRow(names,f.type,f.name);
    return '<span class="chip">'+esc(f.name)+' · '+esc(f.type||"?")+' → '+(i>=0?esc(names[i])+' row':'main settings')+'</span>'; }).join("");
}

// 1.4.4 dropped the built-in 220 °C base / 260 °C maximum and treats a minimum above the
// base as a floor. Flag saved settings that this changes until the user fixes or keeps them.
const OLD_DEFAULT = {BASE_TEMP:220, MAX_TEMP:260};
function num(id){ const el=$(id); const v=el.value.trim(); return v!=="" && isFinite(Number(v)) ? Number(v) : null; }
function checkFix(){
  const kept=S.settings.KEPT||{}, fixed=$("TEMP_MODE").value==="fixed", items=[];
  document.querySelectorAll(".needfix").forEach(e=>e.classList.remove("needfix"));
  const flag=(el,text,key,val)=>{ el.classList.add("needfix"); const l=document.querySelector('label[for="'+el.id+'"]'); if(l) l.classList.add("needfix");
    items.push({text,key,val}); };
  const base=num("BASE_TEMP"), max=num("MAX_TEMP"), min=num("MIN_TEMP");
  if(fixed && base===OLD_DEFAULT.BASE_TEMP && kept.BASE_TEMP!==base)
    flag($("BASE_TEMP"),"<b>Base temperature is 220 °C</b>, the old built-in default, not your filament's temperature. Clear it to follow the filament preset, type your own, or keep 220.","BASE_TEMP",base);
  if(max===OLD_DEFAULT.MAX_TEMP && kept.MAX_TEMP!==max)
    flag($("MAX_TEMP"),"<b>Maximum temperature is 260 °C</b>, the old built-in default. Clear it for no cap (base + boost), type your hotend's limit, or keep 260.","MAX_TEMP",max);
  if(fixed && base!==null && min!==null && min>base)
    flag($("MIN_TEMP"),"<b>Minimum ("+min+" °C) is above Base ("+base+" °C).</b> It now prints at "+min+" °C as the base. Set Base to "+min+" °C or lower the minimum.");
  if(fixed) $("materials").querySelectorAll("tbody tr").forEach(tr=>{
    const g=k=>{ const el=tr.querySelector('[data-k="'+k+'"]'); const v=el.value.trim(); return v!==""&&isFinite(Number(v))?Number(v):null; };
    const rb=g("BASE_TEMP")??base, rm=g("MIN_TEMP");
    if(rb!==null && rm!==null && rm>rb){ const el=tr.querySelector('[data-k="MIN_TEMP"]'); el.classList.add("needfix");
      items.push({text:"<b>"+esc(tr.querySelector('[data-k="name"]').value||"A material")+" row: Min °C ("+rm+") is above its base ("+rb+").</b> It now prints at "+rm+" °C as the base."}); }
  });
  $("fixList").innerHTML=items.map((it,i)=>"<li>"+it.text+(it.key?'<button data-i="'+i+'">Keep '+it.val+' °C</button>':"")+"</li>").join("");
  $("fixList").querySelectorAll("button").forEach(b=>b.onclick=()=>{ const it=items[b.dataset.i];
    S.settings.KEPT={...(S.settings.KEPT||{}),[it.key]:it.val}; S.dirty=true; checkFix(); toast("Kept. Press Save settings."); });
  $("fixMe").classList.toggle("hidden", !items.length);
}
document.addEventListener("input", ()=>checkFix());
document.addEventListener("change", ()=>checkFix());

function fill(st){
  S.settings=st.settings||{}; S.filaments=st.filaments||[];
  const D=st.defaults||{};
  for(const k of FIELDS){ const el=$(k); const v=S.settings[k]; el.value = (v===undefined||v===null||(BLANK0[k]&&v===0)) ? "" : v;
    if(el.tagName!=="SELECT" && D[k]!==undefined) el.placeholder = BLANK0[k] || (D[k] + " (default)"); }
  const tb=$("materials").querySelector("tbody"); tb.innerHTML="";
  (S.settings.MATERIALS||[]).forEach(addRow);
  showMode(); markMatches(); S.dirty=false; checkFix();
}
function renderStatus(st){
  const p=st.process||{};
  if(!p.name){ $("procState").textContent="Could not read the current process preset."; $("enable").classList.add("hidden"); return; }
  if(p.active){ $("procState").innerHTML='<span class="ok">✓ On</span> for <b>'+esc(p.name)+'</b>. It runs every time you export or print.'; $("enable").classList.add("hidden"); }
  else{
    $("procState").innerHTML='<span class="bad">✗ Off</span> for <b>'+esc(p.name)+'</b>, so exports are not changed.'+
      (p.can_enable ? '' : '<br>To turn it on: Process settings → <b>Others</b> → Slicing pipeline → <b>Add plugin</b> → Dynamic Flow Temp Adjuster.');
    $("enable").classList.toggle("hidden", !p.can_enable);
  }
}
function summary(r){
  return '<div class="kv">'+
    '<span>When</span><span>'+esc(r.when)+'</span>'+
    '<span>Changes added</span><span>'+esc(r.count)+(r.count? ' (from '+esc(r.min)+' to '+esc(r.max)+' °C)':'')+'</span>'+
    '<span>Filament</span><span>'+esc(r.filament||"?")+' → '+esc(r.row||"main settings")+'</span>'+
    '<span>Base / max</span><span>'+esc(r.base)+' / '+esc(r.max_temp)+' °C</span>'+
    '<span>Took</span><span>'+esc(r.seconds)+' s for '+esc(r.mb)+' MB</span></div>';
}
function renderLast(r, viewerOpen){
  const b=$("check"); b.disabled=!!viewerOpen; b.textContent=viewerOpen?"Viewer open…":"Check current slice";
  if(!r) return;
  if(r.error){ $("lastRun").innerHTML='<span class="bad">Failed:</span> '+esc(r.error)+'<div class="muted">'+esc(r.when)+'</div>'; return; }
  $("lastRun").innerHTML=summary(r);
}

$("addMat").onclick=()=>{ addRow({}); S.dirty=true; const ins=$("materials").querySelectorAll('tbody tr:last-child input'); if(ins[0]) ins[0].focus(); };
$("addMine").onclick=()=>{
  const names=readRows().map(m=>m.name); let n=0;
  S.filaments.forEach(f=>{ if(f.type && matchRow(names,f.type,f.name)<0 && !names.includes(f.type)){ addRow({name:f.type}); names.push(f.type); n++; } });
  S.dirty = S.dirty || n>0; markMatches(); toast(n? "Added "+n+" row(s). Fill them in, then Save." : "Every filament on the plate already has a row.");
};
$("save").onclick=()=>{
  const s={};
  for(const k of FIELDS){ const el=$(k);
    if(el.tagName==="SELECT") s[k]=el.value;
    else if(el.value.trim()!=="" && isFinite(Number(el.value))) s[k]=Number(el.value); }
  s.MATERIALS=readRows();
  if(S.settings.KEPT) s.KEPT=S.settings.KEPT;
  send({action:"save", settings:s});
};
$("enable").onclick=()=>send({action:"enable"});
$("refresh").onclick=()=>send({action:"load"});
$("check").onclick=()=>{ const b=$("check"); b.disabled=true; b.textContent="Checking…"; send({action:"check"}); };

orca.onMessage(msg=>{
  if(!msg||!msg.type) return;
  if(msg.type==="state"){
    if(msg.settings && (!S.dirty || msg.saved)) fill(msg); else { S.filaments=msg.filaments||S.filaments; markMatches(); }
    renderStatus(msg); renderLast(msg.last_run, msg.viewer_open);
    if(msg.check) $("checkResult").innerHTML=summary(msg.check);
    if(msg.viewer_note) toast(msg.viewer_note, true);
    if(msg.saved) toast("Saved. Used from the next export.");
  } else if(msg.type==="toast") toast(msg.text, msg.error);
});
document.addEventListener("visibilitychange",()=>{ if(!document.hidden) send({action:"load"}); });
send({action:"load"});
</script></body></html>"""


def tab_html():
    return TAB_HTML.replace("__ICON__", TAB_ICON_SVG).replace("__VERSION__", VERSION)


# --------------------------------------------------------------------------
# Helpers (no orca dependency, so they can be tested outside OrcaSlicer)
# --------------------------------------------------------------------------

def read_gcode_settings(lines, max_scan=20000):
    """Return the `; key = value` pairs from Orca's CONFIG_BLOCK at the end of the file."""
    out = {}
    n = len(lines)
    for k in range(n - 1, max(-1, n - 1 - max_scan), -1):
        s = lines[k].strip()
        if s.startswith("; CONFIG_BLOCK_START"):
            break
        if s.startswith(";") and " = " in s:
            key, _, val = s[1:].partition(" = ")
            out[key.strip()] = val.strip()
    return out


def first_number(value, index=0):
    """'220,230' -> 220.0 (index 0) or 230.0 (index 1); falls back to the first value."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        items = str(value).replace(";", ",").split(",")
    if not items:
        return None
    s = (items[index] if 0 <= index < len(items) else items[0]).strip().strip('"')
    try:
        return float(s)
    except ValueError:
        return None


def _open_text(path, mode):
    # surrogateescape + newline="": every byte and line ending round-trips unchanged.
    return open(path, mode, encoding="utf-8", errors="surrogateescape", newline="")


def read_tail_settings(path, tail_bytes=4 * 1024 * 1024):
    """Orca's CONFIG_BLOCK sits at the end of the file; read only the tail."""
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        fh.seek(max(0, size - tail_bytes))
        tail = fh.read().decode("utf-8", errors="replace")
    return read_gcode_settings(tail.splitlines())


def scan_head(path, n_tools, max_lines=500000):
    """One cheap pass over the start of the file.

    Returns (tool, has_layer_markers, newline):
    - tool: first real tool select (T<n> with n < n_tools; skips placeholders
      such as T255 / T1000), else 0
    - has_layer_markers: Orca's ';LAYER_CHANGE' comments are present
    - newline: the file's line ending, reused for injected lines
    """
    tool, markers, newline = None, False, None
    with _open_text(path, "r") as fh:
        for k, line in enumerate(fh):
            if newline is None and line.endswith("\n"):
                newline = "\r\n" if line.endswith("\r\n") else "\n"
            if line.startswith(";LAYER_CHANGE"):
                markers = True
            elif tool is None and line[:1] in ("T", "t"):
                tok = line.split(";", 1)[0].split()
                if tok and tok[0][1:].isdigit() and int(tok[0][1:]) < max(1, n_tools):
                    tool = int(tok[0][1:])
            elif line.startswith("; CONFIG_BLOCK_START"):
                break
            if (markers and tool is not None) or k >= max_lines:
                break
    return tool or 0, markers, newline or "\n"


def _count_values(value):
    if value is None:
        return 1
    return max(1, len(str(value).replace(";", ",").split(",")))


def nth_text(value, index=0):
    """'PLA;PETG' -> 'PLA' (index 0) or 'PETG' (index 1); falls back to the first."""
    if value is None:
        return ""
    items = str(value).replace(";", ",").split(",")
    s = items[index] if 0 <= index < len(items) else items[0]
    return s.strip().strip('"')


def material_row(materials, filament_type, preset_name=""):
    """Pick the override row for the sliced filament. In order:
    1. a row whose name is in the filament preset's name ("Silk" -> "Bambu PLA Silk"),
       longest first, so a custom row beats a plain type row;
    2. the exact filament type;
    3. its family (PLA-CF / PLA+ / PETG HF -> PLA / PETG).
    Returns (row_name, values)."""
    if isinstance(materials, list):   # tab format: [{"name": "PLA", ...}, ...]
        materials = {m.get("name"): m for m in materials if isinstance(m, dict) and m.get("name")}
    if not isinstance(materials, dict):
        return None, {}
    shown = {str(k).strip().upper(): str(k).strip() for k in materials}
    rows = {str(k).strip().upper(): v for k, v in materials.items() if isinstance(v, dict)}
    best, row = _pick_row(rows, filament_type, preset_name)
    return (shown.get(best, best), row) if best else (None, {})


def _pick_row(rows, filament_type, preset_name):
    pn = (preset_name or "").upper()
    if pn:
        hits = [n for n in rows if n and re.search(r"(?<![A-Z0-9])" + re.escape(n) + r"(?![A-Z0-9])", pn)]
        if hits:
            best = max(hits, key=len)
            return best, rows[best]
    if not filament_type:
        return None, {}
    ft = filament_type.strip().upper()
    if ft in rows:
        return ft, rows[ft]
    best = None
    for name in rows:
        if name and ft.startswith(name) and (len(ft) == len(name) or not ft[len(name)].isalpha()):
            if best is None or len(name) > len(best):
                best = name   # longest match: "PETG-CF" -> PETG, not PET
    return (best, rows[best]) if best else (None, {})


def resolve_settings(config, gcode_cfg, host_diameter=None, tool=0):
    """Merge user config with values read from the sliced filament preset."""
    config = dict(config or {})
    if config and "TEMP_MODE" not in config:
        config["TEMP_MODE"] = "fixed"          # settings saved by 1.1.x
    s = {k: config.get(k, v) for k, v in DEFAULTS.items()}
    notes = []

    fil_type = nth_text(gcode_cfg.get("filament_type"), tool)
    fil_name = nth_text(gcode_cfg.get("filament_settings_id"), tool)
    row_name, row = material_row(config.get("MATERIALS"), fil_type, fil_name)
    if fil_name:
        fil_type = f"{fil_type} ({fil_name})" if fil_type else fil_name
    s["FILAMENT_TYPE"], s["MATERIAL_ROW"] = fil_type, row_name
    if row_name:
        used = {k: row[k] for k in MATERIAL_KEYS if row.get(k) is not None}
        s.update(used)
        notes.append(f"filament type {fil_type}: using the {row_name} overrides {used}")
    elif fil_type:
        notes.append(f"filament type {fil_type}: no overrides, main settings")
    for k, v in DEFAULTS.items():
        if k != "TEMP_MODE":
            try:
                s[k] = float(s[k])
                if not math.isfinite(s[k]):
                    raise ValueError
            except (TypeError, ValueError):
                s[k] = v

    # Guard against values that would break the maths (blank boxes save as 0).
    for k in ("DEADBAND", "WINDOW_SIZE"):
        if s[k] <= 0:
            notes.append(f"{k} must be above 0; using {DEFAULTS[k]}")
            s[k] = DEFAULTS[k]
    for k in ("LOOKAHEAD_HEAT", "LOOKAHEAD_COOL", "MAX_BOOST", "MAX_DROP", "MIN_TEMP", "MIN_FLOW", "BASE_FLOW", "PEAK_HOLD"):
        if s[k] < 0:
            notes.append(f"{k} can't be negative; using 0")
            s[k] = 0.0

    s["FIRST_LAYER_HEIGHT"] = first_number(gcode_cfg.get("initial_layer_print_height")) or 0.0
    dia = first_number(gcode_cfg.get("filament_diameter"), tool) or host_diameter or 1.75
    s["FILAMENT_DIAMETER"] = dia

    fil_temp = first_number(gcode_cfg.get("nozzle_temperature"), tool)
    if s["TEMP_MODE"] == "filament":
        if fil_temp:
            s["BASE_TEMP"] = fil_temp
            # Maximum temperature is a ceiling in both modes (1.4.0 ignored it here,
            # so max was always filament temp + boost). 0 = no ceiling.
            boosted = fil_temp + s["MAX_BOOST"]
            s["MAX_TEMP"] = min(boosted, s["MAX_TEMP"]) if s["MAX_TEMP"] > 0 else boosted
            s["MIN_TEMP"] = fil_temp - s["MAX_DROP"]
            notes.append(f"filament mode (T{tool}): base {fil_temp}C, max {s['MAX_TEMP']}C")
        else:
            notes.append("filament mode: nozzle_temperature not found in G-code, using fixed values")
    if s["BASE_TEMP"] <= 0:
        # No built-in default temperature: a blank base follows the filament.
        if fil_temp:
            s["BASE_TEMP"] = fil_temp
            notes.append(f"base temperature blank: using the filament's {fil_temp}C")
        else:
            s["SKIP"] = "no base temperature set and none in the filament preset; file left unchanged"
            notes.append(s["SKIP"])
            return s, notes
    if s["MAX_TEMP"] <= 0:
        # Fixed mode, blank max: base + boost (old 1.1.x settings had no max saved).
        s["MAX_TEMP"] = s["BASE_TEMP"] + s["MAX_BOOST"]
        notes.append(f"maximum temperature blank: base + boost = {s['MAX_TEMP']}C")

    # A minimum above the base is a floor, not "off" (1.4.3 and older dropped it,
    # so a 230 minimum with the 220 default base printed at 220).
    if s["MIN_TEMP"] > s["BASE_TEMP"]:
        notes.append(f"minimum {s['MIN_TEMP']}C is above base {s['BASE_TEMP']}C; base raised to it")
        s["BASE_TEMP"] = s["MIN_TEMP"]
    # Never go below the filament preset's own lowest nozzle temperature.
    fil_low = first_number(gcode_cfg.get("nozzle_temperature_range_low"), tool)
    if fil_low and fil_low > s["BASE_TEMP"]:
        notes.append(f"base {s['BASE_TEMP']}C is below the filament's lowest {fil_low}C; raised")
        s["BASE_TEMP"] = fil_low
    if fil_low and 0 < s["MIN_TEMP"] < fil_low:
        notes.append(f"minimum raised to the filament's lowest {fil_low}C")
        s["MIN_TEMP"] = fil_low

    if s["MAX_TEMP"] < s["BASE_TEMP"]:
        notes.append("max temperature was below base temperature; no boosting")
        s["MAX_TEMP"] = s["BASE_TEMP"]

    if s["MIN_TEMP"] <= 0 or s["MIN_TEMP"] > s["BASE_TEMP"]:
        s["MIN_TEMP"] = s["BASE_TEMP"]          # lowering off
    if s["MIN_TEMP"] < s["BASE_TEMP"]:
        if s["MIN_FLOW"] >= s["BASE_FLOW"]:
            s["MIN_FLOW"] = max(0.0, s["BASE_FLOW"] - 1.0)
            notes.append("min flow was not below base flow; clamped")
        notes.append(f"lowering on: {s['MIN_TEMP']}C at {s['MIN_FLOW']} mm3/s or less")

    if s["MAX_FLOW"] <= 0:
        mvs = first_number(gcode_cfg.get("filament_max_volumetric_speed"), tool)
        s["MAX_FLOW"] = mvs if mvs and mvs > 0 else DEFAULTS["MAX_FLOW"]
        notes.append(f"max flow from filament: {s['MAX_FLOW']} mm3/s")

    if s["MAX_FLOW"] <= s["BASE_FLOW"]:
        s["MAX_FLOW"] = s["BASE_FLOW"] + 1.0
        notes.append("max flow was not above base flow; clamped")
    return s, notes


def _arc_length(cx, cy, x, y, i, j, clockwise):
    ccx, ccy = cx + i, cy + j
    r = math.hypot(i, j)
    a0 = math.atan2(cy - ccy, cx - ccx)
    a1 = math.atan2(y - ccy, x - ccx)
    sweep = (a0 - a1) if clockwise else (a1 - a0)
    if sweep <= 0:
        sweep += 2 * math.pi
    return r * sweep


_MOVES = ("G0", "G1", "G00", "G01", "G2", "G3", "G02", "G03")
_ARCS = ("G2", "G3", "G02", "G03")
BYPASS = -1.0  # ideal value meaning "first layer: don't touch"


def compute_injections(lines, s, has_layer_markers=False, tool=0, n_tools=1):
    """Return {line_index: (target_temp, lookahead_s)}.

    `lines` may be any iterable (a file object streams with flat memory use).
    Linear time.
    """
    BASE_TEMP, MAX_TEMP = s["BASE_TEMP"], s["MAX_TEMP"]
    BASE_FLOW, MAX_FLOW = s["BASE_FLOW"], s["MAX_FLOW"]
    DEADBAND, WINDOW = s["DEADBAND"], s["WINDOW_SIZE"]
    LA_HEAT, LA_COOL = s["LOOKAHEAD_HEAT"], s["LOOKAHEAD_COOL"]
    area = math.pi * (s["FILAMENT_DIAMETER"] / 2.0) ** 2
    coef = (MAX_TEMP - BASE_TEMP) / (MAX_FLOW - BASE_FLOW)
    MIN_TEMP = s.get("MIN_TEMP", BASE_TEMP)
    MIN_FLOW = s.get("MIN_FLOW", 0.0)
    lowering = MIN_TEMP < BASE_TEMP and BASE_FLOW > MIN_FLOW
    low_coef = (BASE_TEMP - MIN_TEMP) / (BASE_FLOW - MIN_FLOW) if lowering else 0.0
    ebuf = deque()           # extruding moves only: travel never counts as "slow printing"
    ebuf_t = ebuf_v = 0.0

    times = array("d")
    ideals = array("d")
    slicer_temps = {}        # line -> S value of the slicer's own M104/M109
    last_extrude = -1

    cx = cy = cz = ce = 0.0
    print_z = 0.0            # Z of the last extruding move (ignores Z-hop travel)
    layer_no = 0
    cf = 3000.0
    rel_e = True
    total = 0.0
    buf = deque()
    buf_t = buf_v = 0.0
    ideal = BASE_TEMP
    active_tool = tool
    first_z = max(FIRST_LAYER_Z, s.get("FIRST_LAYER_HEIGHT", 0.0) + 0.01)

    for idx, line in enumerate(lines):
        c0 = line[:1]
        if c0 == ";":
            if line.startswith(";LAYER_CHANGE"):
                layer_no += 1
        elif c0 in ("T", "t"):
            tok = line.split(";", 1)[0].split()
            if tok and tok[0][1:].isdigit() and int(tok[0][1:]) < n_tools:
                active_tool = int(tok[0][1:])   # placeholders like T255/T1000 ignored
        elif c0 in ("G", "M", "g", "m"):
            code = line.split(";", 1)[0].split()
            if code:
                cmd = code[0].upper()
                if cmd in _MOVES:
                    x = y = z = e = f = ii = jj = None
                    for p in code[1:]:
                        k = p[:1].upper()
                        try:
                            v = float(p[1:])
                        except ValueError:
                            continue
                        if k == "X": x = v
                        elif k == "Y": y = v
                        elif k == "Z": z = v
                        elif k == "E": e = v
                        elif k == "F": f = v
                        elif k == "I": ii = v
                        elif k == "J": jj = v
                    if f is not None:
                        cf = f
                    if z is not None:
                        cz = z
                    mx = cx if x is None else x
                    my = cy if y is None else y
                    if cmd in _ARCS and (ii is not None or jj is not None):
                        dist = _arc_length(cx, cy, mx, my, ii or 0.0, jj or 0.0,
                                           cmd in ("G2", "G02"))
                    else:
                        dist = math.hypot(mx - cx, my - cy)
                    move_time = dist / (cf / 60.0) if cf > 0 else 0.0
                    vol = 0.0
                    if e is not None:
                        pushed = e if rel_e else e - ce
                        if not rel_e:
                            ce = e
                        if pushed > 0 and dist > 0:
                            vol = pushed * area
                            print_z = cz
                            last_extrude = idx
                    cx, cy = mx, my

                    if move_time > 0:
                        total += move_time
                        buf.append((move_time, vol))
                        buf_t += move_time
                        buf_v += vol
                        while buf_t > WINDOW and len(buf) > 1:
                            t, v = buf.popleft()
                            buf_t -= t
                            buf_v -= v
                        if lowering and vol > 0:
                            ebuf.append((move_time, vol))
                            ebuf_t += move_time
                            ebuf_v += vol
                            while ebuf_t > WINDOW and len(ebuf) > 1:
                                t, v = ebuf.popleft()
                                ebuf_t -= t
                                ebuf_v -= v
                        flow = buf_v / buf_t if buf_t > 0 else 0.0
                        if flow > BASE_FLOW:
                            ideal = min(BASE_TEMP + (flow - BASE_FLOW) * coef, MAX_TEMP)
                        elif not lowering:
                            ideal = BASE_TEMP
                        elif vol > 0:   # slow printing: cool below base (travel keeps the last target)
                            eflow = ebuf_v / ebuf_t if ebuf_t > 0 else BASE_FLOW
                            ideal = BASE_TEMP if eflow >= BASE_FLOW else max(
                                MIN_TEMP, BASE_TEMP - (BASE_FLOW - eflow) * low_coef)
                elif cmd == "M82":
                    rel_e = False
                elif cmd == "M83":
                    rel_e = True
                elif cmd == "G92":
                    for p in code[1:]:
                        if p[:1] in ("E", "e"):
                            try:
                                ce = float(p[1:])
                            except ValueError:
                                pass
                elif cmd in ("M104", "M109"):
                    sv, tv = None, None
                    for p in code[1:]:
                        k = p[:1].upper()
                        try:
                            if k == "S": sv = float(p[1:])
                            elif k == "T": tv = int(float(p[1:]))
                        except ValueError:
                            pass
                    if sv is not None and (tv is None or tv == tool):
                        slicer_temps[idx] = sv
        times.append(total)
        # First layer (by marker, or by Z for print-by-object), or another
        # filament is printing whose temperatures we don't manage.
        bypass = (print_z <= first_z
                  or (has_layer_markers and layer_no <= 1)
                  or active_tool != tool)
        ideals.append(BYPASS if bypass else ideal)

    n = len(times)
    stop = last_extrude + 1   # nothing after the last extrusion (end G-code, M104 S0)

    # future_max[i] = highest ideal in (i, time_i + PEAK_HOLD] -- monotonic deque, O(n)
    peak_hold = s.get("PEAK_HOLD", DEFAULTS["PEAK_HOLD"])
    future_max = array("d", bytes(8 * n))
    dq = deque()  # indices, ideals decreasing
    for i in range(n - 1 if peak_hold > 0 else -1, -1, -1):   # 0 = off: skip entirely
        limit = times[i] + peak_hold
        while dq and times[dq[0]] > limit:
            dq.popleft()
        future_max[i] = ideals[dq[0]] if dq else -1e9
        while dq and ideals[dq[-1]] <= ideals[i]:
            dq.pop()
        dq.append(i)

    injections = {}
    current = BASE_TEMP
    max_delta = max(MAX_TEMP - BASE_TEMP, BASE_TEMP - MIN_TEMP, 1.0)
    last_idx = 0
    for i in range(stop):
        sv = slicer_temps.get(i)
        if sv is not None:
            # The slicer set a temperature itself: follow it, never jump before it.
            if sv > 0:
                current = sv
            last_idx = i + 1
        target = ideals[i]
        if target == BYPASS:
            last_idx = max(last_idx, i + 1)   # lookahead never reaches into layer 1
            continue
        diff = target - current
        if abs(diff) < DEADBAND:
            continue
        if diff < 0 and peak_hold > 0 and future_max[i] >= current - DEADBAND:
            continue  # peak hold: a fast section is coming, don't cool yet
        new_target = round(target, 1)
        ratio = max(0.2, min(1.0, abs(new_target - current) / max_delta))
        lookahead = (LA_HEAT if diff > 0 else LA_COOL) * ratio
        inj_time = times[i] - lookahead
        j = bisect_right(times, inj_time, 0, i + 1) - 1
        insert_idx = j if j >= 0 else i
        insert_idx = max(insert_idx, last_idx)   # keep commands in order
        injections[insert_idx] = (new_target, round(lookahead, 1))
        last_idx = insert_idx
        current = new_target
    return injections


def _md5_file(path, chunk=1 << 20):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def _md5_candidates(gcode_file):
    """MD5 files that may describe this G-code.

    Always: <file>.md5 (e.g. Metadata/plate_1.gcode.md5 for a .gcode.3mf).
    Only if they hold the old hash: any other small *.md5 in the same folder
    or its parent (including <stem>.md5).
    """
    folder = os.path.dirname(os.path.abspath(gcode_file))
    named = [gcode_file + ".md5"]
    found = []
    for d in (folder, os.path.dirname(folder)):
        try:
            for name in os.listdir(d):
                if name.lower().endswith(".md5"):
                    found.append(os.path.join(d, name))
        except OSError:
            pass
    return named, found


def update_md5_sidecars(gcode_file, old_hex, new_hex):
    """Point every checksum that described the old G-code at the new one.

    - <file>.md5 next to the G-code is always rewritten.
    - Any other *.md5 nearby is rewritten only if it held the OLD file's hash,
      so checksums of unrelated files are never touched.
    """
    named, found = _md5_candidates(gcode_file)
    named_set = {os.path.normcase(os.path.abspath(p)) for p in named}
    updated = []
    seen = set()
    for path in named + found:
        key = os.path.normcase(os.path.abspath(path))
        if key in seen or not os.path.isfile(path):
            continue
        seen.add(key)
        try:
            if os.path.getsize(path) > 4096:
                continue
            with open(path, "rb") as fh:
                old = fh.read().decode("ascii", errors="ignore")
        except OSError:
            continue
        if key not in named_set and old_hex not in old.lower():
            continue
        token = old.strip()[:32]
        upper = token.isupper()
        new_val = new_hex.upper() if upper else new_hex
        if old_hex in old.lower():
            # keep any surrounding format ("<hash>  plate_1.gcode" etc.)
            idx = old.lower().index(old_hex)
            text = old[:idx] + new_val + old[idx + 32:]
        else:
            text = new_val
        with open(path, "w", encoding="ascii", newline="") as fh:
            fh.write(text)
        updated.append(path)
    return updated


_MD5_HEADER = b"; MD5:"


def _md5_header(path):
    """Hex of a '; MD5:<hash>' first line (Forge-X addMD5 for Flashforge AD5M), else None."""
    with open(path, "rb") as fh:
        first = fh.readline(256)
    if not first.startswith(_MD5_HEADER):
        return None
    hex_ = first[len(_MD5_HEADER):len(_MD5_HEADER) + 32]
    try:
        int(hex_, 16)
    except ValueError:
        return None
    return hex_.decode("ascii") if len(hex_) == 32 else None


def update_md5_header(path):
    """Rewrite the '; MD5:' first line with the hash of everything after it.

    Forge-X hashes the file from the second line on, so after we add
    temperature commands the stored hash must be recalculated. The hash is
    the same length, so only those 32 characters change.
    """
    old = _md5_header(path)
    if old is None:
        return None
    h = hashlib.md5()
    with open(path, "rb") as fh:
        fh.readline()
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    new = h.hexdigest()   # lowercase: Forge-X compares the text exactly
    with open(path, "r+b") as fh:
        fh.seek(len(_MD5_HEADER))
        fh.write(new.encode("ascii"))
    return new


def _replace_file(tmp, dst, log):
    """os.replace with retries; falls back to copying in place (Windows file locks)."""
    last = None
    for _ in range(10):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError as e:
            last = e
            time.sleep(0.3)
    log(f"Atomic replace failed ({last}); writing in place instead")
    try:
        with open(tmp, "rb") as src, open(dst, "wb") as out:
            shutil.copyfileobj(src, out, 1 << 20)
    except Exception:
        log(f"In-place write failed; the complete file is kept at {tmp}")
        raise _KeepTemp(tmp)
    try:
        os.remove(tmp)
    except OSError:
        pass


class _KeepTemp(Exception):
    pass


class BinaryGcode(Exception):
    pass


def process_file(gcode_file, config, host_diameter=None, log=lambda m: None, stats=None):
    """Returns the number of commands added; `stats` (a dict) gets a summary for the tab."""
    stats = {} if stats is None else stats
    with open(gcode_file, "rb") as fh:
        magic = fh.read(4)
    if magic == b"GCDE":
        # Binary G-code (.bgcode) has its own CRCs; editing it as text would corrupt it.
        raise BinaryGcode()

    gcode_cfg = read_tail_settings(gcode_file)
    n_tools = _count_values(gcode_cfg.get("nozzle_temperature"))
    tool, markers, newline = scan_head(gcode_file, n_tools)
    s, notes = resolve_settings(config, gcode_cfg, host_diameter, tool)
    for note in notes:
        log(note)
    if s.get("SKIP"):
        stats.update(count=0, min=None, max=None, base="?", max_temp="?",
                     filament=s.get("FILAMENT_TYPE") or "", row=s.get("MATERIAL_ROW") or "")
        return 0
    log(f"Settings used: {s} (layer markers: {markers}, tool T{tool} of {n_tools})")
    log("Step 1/4: reading moves and working out temperatures...")

    with _open_text(gcode_file, "r") as fh:
        injections = compute_injections(fh, s, markers, tool, n_tools)
    log(f"Step 1/4 done: {len(injections)} temperature changes planned")
    temps = [t for t, _ in injections.values()]
    stats.update(count=len(injections), min=min(temps) if temps else None,
                 max=max(temps) if temps else None, base=s["BASE_TEMP"], max_temp=s["MAX_TEMP"],
                 filament=s.get("FILAMENT_TYPE") or "", row=s.get("MATERIAL_ROW") or "")
    if not injections:
        return 0  # nothing to add: leave the file (and its checksum) untouched

    header_md5 = _md5_header(gcode_file)
    if header_md5 and 0 in injections:
        # keep the '; MD5:' line first: Forge-X only looks at line 1
        injections.setdefault(1, injections.pop(0))
    log("Step 2/4: checksum of the original file...")
    old_hex = _md5_file(gcode_file)
    log("Step 3/4: writing the new G-code...")
    tmp = gcode_file + ".flowtemp.tmp"
    keep_tmp = False
    try:
        with _open_text(gcode_file, "r") as src, _open_text(tmp, "w") as out:
            idx = -1
            for idx, line in enumerate(src):
                inj = injections.get(idx)
                if inj:
                    t, la = inj
                    out.write(f"M104 S{t} ; FlowTemp: {t}C (Lookahead: {la}s){newline}")
                out.write(line)
            inj = injections.get(idx + 1)   # an injection after the last line
            if inj:
                t, la = inj
                if idx >= 0 and not line.endswith("\n"):
                    out.write(newline)
                out.write(f"M104 S{t} ; FlowTemp: {t}C (Lookahead: {la}s){newline}")
        if header_md5:
            log(f"MD5 line at the top (Forge-X addMD5): updated to {update_md5_header(tmp)}")
        new_hex = _md5_file(tmp)
        log("Step 4/4: replacing the file and updating checksums...")
        _replace_file(tmp, gcode_file, log)
    except _KeepTemp:
        keep_tmp = True   # the original may be truncated; this is the only good copy
        raise RuntimeError(f"Could not write the G-code; the processed copy is at {tmp}")
    finally:
        if not keep_tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

    sidecars = update_md5_sidecars(gcode_file, old_hex, new_hex)
    log(f"MD5 {new_hex}; updated sidecars: {sidecars or 'none'}")
    return len(injections)


# --------------------------------------------------------------------------
# Optional: open the result in a separate OrcaSlicer viewer window
# --------------------------------------------------------------------------

def orca_executable():
    """Full path of the running OrcaSlicer program (Python is embedded in it)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
            k32.GetModuleFileNameW.restype = wintypes.DWORD
            buf = ctypes.create_unicode_buffer(4096)
            if k32.GetModuleFileNameW(None, buf, len(buf)):
                return buf.value
        except Exception:
            pass
    elif sys.platform.startswith("linux"):
        try:
            return os.path.realpath("/proc/self/exe")
        except OSError:
            pass
    return sys.executable or "orca-slicer"


def viewer_command(gcode_copy):
    """Command that opens `gcode_copy` in a new OrcaSlicer window.
    (Orca 2.5 quits at once if given --no-single-instance, so it isn't used;
    _clean_after() tells the user if "Single instance" seems to be on.)"""
    exe = orca_executable()
    if sys.platform == "darwin":
        bundle = exe
        for _ in range(3):   # <bundle>.app/Contents/MacOS/<exe>
            bundle = os.path.dirname(bundle)
        return ["/usr/bin/open", "-n", "-a", bundle, gcode_copy]
    return [exe, gcode_copy]


def process_permission():
    """The one program this plugin may start (declared to Orca's review):
    OrcaSlicer, plus the exact viewer command, so Orca doesn't have to ask."""
    perms = ["/usr/bin/open"] if sys.platform == "darwin" else [orca_executable()]
    folder = storage_dir()
    if folder:
        cmd = viewer_command(viewer_path(os.path.join(folder, "viewer")))
        perms.append(" ".join(f'"{c}"' if " " in c else c for c in cmd))
    return perms


def storage_dir():
    try:
        path = orca.host.plugin.storage()
        if path:
            return str(path)
    except Exception:
        pass
    return None


VIEWER_FILE = "check_flow_temp.gcode"


def viewer_path(folder):
    return os.path.join(folder, VIEWER_FILE)


def copy_for_viewer(gcode_file, folder):
    """Copy the processed G-code to our own folder (Orca renames/deletes the
    original). Always the same file name: Orca approves a program by its exact
    command line, so a fixed name means the user is asked once, not every export."""
    os.makedirs(folder, exist_ok=True)
    dst = viewer_path(folder)
    shutil.copyfile(gcode_file, dst)
    return dst


# --------------------------------------------------------------------------
# Settings shared by every process preset (kept by the Flow Temp tab)
# --------------------------------------------------------------------------

def _data_file(name):
    folder = storage_dir()
    return os.path.join(folder, name) if folder else None


def load_settings():
    """The tab's settings, or None if the tab was never saved (then the old
    per-process Configure... values are used, so upgrades change nothing)."""
    path = _data_file("settings.json")
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def clean_settings(data, base=None):
    """Keep only known keys with sensible values (the tab sends what it has)."""
    out = dict(base or {})
    data = data if isinstance(data, dict) else {}
    if data.get("TEMP_MODE") in ("filament", "fixed"):
        out["TEMP_MODE"] = data["TEMP_MODE"]
    for k in DEFAULTS:
        if k == "TEMP_MODE":
            continue
        v = data.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out[k] = float(v)
        else:
            out.pop(k, None)        # blank box = default
    kept = data.get("KEPT")
    if isinstance(kept, dict):
        out["KEPT"] = {k: float(v) for k, v in kept.items()
                       if k in ("BASE_TEMP", "MAX_TEMP") and isinstance(v, (int, float)) and not isinstance(v, bool)}
    else:
        out.pop("KEPT", None)
    mats, seen = [], set()
    for m in data.get("MATERIALS") or []:
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or "").strip()[:40]
        if not name or name.upper() in seen:
            continue
        seen.add(name.upper())
        row = {"name": name}
        for k in MATERIAL_KEYS:
            v = m.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0:
                row[k] = float(v)
        mats.append(row)
    out["MATERIALS"] = mats
    return out


def save_settings(data):
    path = _data_file("settings.json")
    if not path:
        raise RuntimeError("OrcaSlicer did not give the plugin a data folder.")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def save_last_run(info):
    path = _data_file("last_run.json")
    if path:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(info, fh)
        except OSError:
            pass


def load_last_run():
    path = _data_file("last_run.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, TypeError):
        return None


def split_pipeline(value):
    """Orca's slicing_pipeline_plugin: '"A";"B"' or 'A;B' or a list -> ['A', 'B']."""
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    out = []
    for part in re.findall(r'"(?:\\.|[^"\\])*"|[^;]+', str(value or "")):
        part = part.strip()
        if part.startswith('"'):
            try:
                part = json.loads(part)
            except ValueError:
                part = part.strip('"')
        if part:
            out.append(part)
    return out


def join_pipeline(names):
    return ";".join(json.dumps(n, ensure_ascii=False) for n in names)


# --------------------------------------------------------------------------
# Orca integration
# --------------------------------------------------------------------------

_pipeline = None     # the pipeline capability, so the tab can read old per-process values


class FlowTempAdjuster(orca.slicing.SlicingPipelineCapabilityBase):

    def get_name(self):
        return PIPELINE_NAME

    def on_load(self):
        global _pipeline
        _pipeline = self

    def has_config_ui(self):
        return True

    def get_config_ui(self):
        return config_page()

    def process_config(self):
        raw = self.get_config() or "{}"
        try:
            cfg = raw if isinstance(raw, dict) else json.loads(raw)
        except ValueError:
            cfg = {}
        return cfg if isinstance(cfg, dict) else {}

    def execute(self, ctx):
        global _pipeline
        _pipeline = self
        if ctx.step != orca.slicing.Step.psGCodePostProcess:
            return orca.ExecutionResult.skipped("Not post-processing step")

        gcode_file = ctx.gcode_path
        if not gcode_file or not os.path.exists(gcode_file):
            return orca.ExecutionResult.failure(orca.PluginResult.error, "G-code not found")

        log_file = gcode_file + ".flow_log.txt"
        t0 = time.perf_counter()
        when = time.strftime("%Y-%m-%d %H:%M:%S")

        def write_log(msg):
            # Written straight away with elapsed time, so a slow or stuck run
            # shows exactly which step it reached.
            try:
                with open(log_file, "a", encoding="utf-8") as lf:
                    lf.write(f"[{time.perf_counter() - t0:7.2f}s] {msg}\n")
            except OSError:
                pass

        try:
            write_log(f"--- NEW RUN (v{VERSION}) {when} ---")
            size_mb = os.path.getsize(gcode_file) / 1e6
            write_log(f"G-code: {gcode_file} ({size_mb:.1f} MB)")
            config = load_settings()
            if config is not None:
                write_log(f"Settings from the Flow Temp tab: {config}")
            else:
                config = self.process_config()
                write_log(f"Settings from this process (Configure...): {config}")

            host_dia = None
            try:
                if hasattr(orca.host, "preset_bundle"):
                    pb = orca.host.preset_bundle()
                    fils = pb.current_filament_presets() if hasattr(pb, "current_filament_presets") else []
                    if fils and hasattr(fils[0], "config_value"):
                        host_dia = first_number(fils[0].config_value("filament_diameter"))
            except Exception as e:
                write_log(f"Host filament lookup failed (using G-code values): {e}")

            stats = {}
            count = process_file(gcode_file, config, host_dia, write_log, stats)
            write_log(f"SUCCESS: Injected {count} commands into G-code.")
            stats.update(when=when, seconds=round(time.perf_counter() - t0, 1), mb=round(size_mb, 1))
            save_last_run(stats)
            return orca.ExecutionResult.success(f"Injected {count} dynamic temperature commands.")

        except BinaryGcode:
            write_log("Binary G-code detected; left unchanged.")
            save_last_run({"when": when, "error": "Binary G-code is on. Turn it off in Printer settings."})
            return orca.ExecutionResult.skipped(
                "Binary G-code is on: turn it off in Printer settings to use Dynamic Flow Temp.")
        except Exception as e:
            write_log("CRASHED! Python traceback below:")
            write_log(traceback.format_exc())
            save_last_run({"when": when, "error": f"{e} (log: {log_file})"})
            return orca.ExecutionResult.failure(orca.PluginResult.error, "Python script crashed. See log.")


# --------------------------------------------------------------------------
# The Flow Temp tab
# --------------------------------------------------------------------------

_viewer = None   # the viewer window we started, so only one is open at a time


def slice_root():
    """Where OrcaSlicer keeps the current project's sliced G-code."""
    return os.path.join(tempfile.gettempdir(), "orcaslicer_model")


def find_current_slice(root=None, pid=None):
    """Newest '.<pid>.<plate>.gcode' this OrcaSlicer wrote: the plate you
    sliced last. Returns (path, mtime) or (None, None)."""
    root = root or slice_root()
    tag = f".{pid or os.getpid()}."
    best = (None, None)
    for dirpath, _dirs, files in os.walk(root):
        if os.path.basename(dirpath) != "Metadata":
            continue
        for f in files:
            if f.startswith(tag) and f.endswith(".gcode"):
                full = os.path.join(dirpath, f)
                try:
                    mt = os.path.getmtime(full)
                except OSError:
                    continue
                if best[1] is None or mt > best[1]:
                    best = (full, mt)
    return best


_viewer_note = None   # shown in the tab when the viewer closed straight away


def _orca_notify_warning(text):
    """Orca pop-up on the Prepare page; older builds without it get nothing, never an error."""
    try:
        ui = orca.host.ui
        lv = (getattr(getattr(ui, "NotificationLevel", None), "WarningNotificationLevel", None)
              or getattr(ui, "WarningNotificationLevel", None))
        if lv is not None:
            ui.push_notification(lv, text)
    except Exception:
        pass


def _clean_after(proc, path):
    """Delete the check copy once the viewer window is closed. A window that
    closes within seconds most likely handed the file to this OrcaSlicer
    because "Single instance" is on in Preferences: tell the user."""
    global _viewer_note
    started = time.monotonic()
    try:
        proc.wait()
    except Exception:
        pass
    if time.monotonic() - started < 8:
        # "Single instance" handed the file to the main OrcaSlicer, which is
        # still loading it: deleting it now crashed Orca (1.4.2). Keep the copy;
        # the next check overwrites it and remove_check_copy() clears it later.
        _viewer_note = ('"Single instance" is ticked in OrcaSlicer Preferences, so the check opened '
                        'in this window. Untick it so Check can open its own window.')
        _orca_notify_warning(_viewer_note)
        return
    for _ in range(10):
        try:
            if os.path.exists(path):
                os.remove(path)
            return
        except OSError:
            time.sleep(1)


def remove_check_copy():
    folder = storage_dir()
    if folder and (_viewer is None or _viewer.poll() is not None):
        try:
            os.remove(viewer_path(os.path.join(folder, "viewer")))
        except OSError:
            pass


ASK_PERMISSION = " If OrcaSlicer asked for permission, allow it and click Check again."


def check_current_slice():
    """Process a copy of the current slice with the tab's settings and open
    it in a viewer window, without exporting. Returns (ok, text, stats)."""
    global _viewer, _viewer_note
    if _viewer is not None and _viewer.poll() is None:
        return False, "The G-code viewer is already open. Close it, then check again.", None
    _viewer_note = None
    folder = storage_dir()
    if not folder:
        return False, "OrcaSlicer did not give the plugin a data folder.", None
    try:
        src, mtime = find_current_slice()
    except Exception as e:
        return False, f"Could not look for the sliced G-code ({e})." + ASK_PERMISSION, None
    if not src:
        return False, "Slice the plate first, then click Check again.", None
    dst = viewer_path(os.path.join(folder, "viewer"))
    try:
        copy_for_viewer(src, os.path.dirname(dst))
    except Exception as e:
        return False, f"Could not copy the sliced G-code ({e})." + ASK_PERMISSION, None
    config = load_settings()
    if config is None:
        config = _pipeline.process_config() if _pipeline is not None else {}
    t0 = time.perf_counter()
    stats = {}
    try:
        process_file(dst, config, None, lambda m: None, stats)
    except BinaryGcode:
        remove_check_copy()
        return False, "Binary G-code is on: turn it off in Printer settings to use Dynamic Flow Temp.", None
    stats.update(when="slice from " + time.strftime("%H:%M", time.localtime(mtime)),
                 seconds=round(time.perf_counter() - t0, 1),
                 mb=round(os.path.getsize(dst) / 1e6, 1), check=True)
    _viewer = subprocess.Popen(viewer_command(dst), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    threading.Thread(target=_clean_after, args=(_viewer, dst), daemon=True).start()
    return True, (f"Opening the viewer: {stats.get('count', 0)} temperature changes. "
                  "It's a preview copy, deleted when you close the viewer."), stats


def process_status():
    """Current process preset, whether the plugin is in its slicing pipeline,
    and whether the tab can switch it on."""
    host = getattr(orca, "host", None)
    try:
        preset = host.preset_bundle().current_process_preset()
        names = split_pipeline(preset.config_value("slicing_pipeline_plugin"))
        editor = getattr(getattr(getattr(host, "preset", None), "process", None), "update", None)
        return {"name": preset.name, "active": PIPELINE_NAME in names, "can_enable": callable(editor),
                "pipeline": names}
    except Exception:
        return {}


def enable_for_process():
    st = process_status()
    if not st.get("name"):
        raise RuntimeError("Could not read the current process preset.")
    if st["active"]:
        return
    orca.host.preset.process.update("slicing_pipeline_plugin", join_pipeline(st["pipeline"] + [PIPELINE_NAME]))
    if not process_status().get("active"):
        raise RuntimeError("OrcaSlicer didn't accept the change. Add it in Process → Others → Add plugin.")


def filaments_in_use():
    out = []
    try:
        for p in orca.host.preset_bundle().current_filament_presets():
            out.append({"name": p.name, "type": nth_text(p.config_value("filament_type"))})
    except Exception:
        pass
    return out


def tab_state():
    settings = load_settings()
    if settings is None:   # first open: start from this process's old values
        old = _pipeline.process_config() if _pipeline is not None else {}
        if old and "TEMP_MODE" not in old:
            old["TEMP_MODE"] = "fixed"        # settings saved by 1.1.x
        settings = {**{k: v for k, v in DEFAULTS.items()}, **clean_settings(old)}
        if not settings.get("MATERIALS"):
            settings["MATERIALS"] = [dict(m) for m in DEFAULT_MATERIALS]
    remove_check_copy()   # tidy up if the viewer was closed while Orca kept running
    return {"type": "state", "settings": settings, "defaults": DEFAULTS, "process": process_status(),
            "filaments": filaments_in_use(), "last_run": load_last_run(),
            "viewer_open": _viewer is not None and _viewer.poll() is None,
            "viewer_note": _viewer_note}


class FlowTempTab(orca.pages.PagesPluginCapabilityBase):
    def get_name(self):
        return "Flow Temp"

    def get_icon(self):
        try:
            icon = _data_file("flow_temp_tab_v1.svg")
            os.makedirs(os.path.dirname(icon), exist_ok=True)
            if not os.path.isfile(icon):
                with open(icon, "w", encoding="utf-8") as fh:
                    fh.write(TAB_ICON_SVG)
            return icon
        except Exception:
            return "menu_obj_cube"

    def has_config_ui(self):
        return False

    def get_ui(self):
        return tab_html()

    def reply(self, msg):
        try:
            self.post_message(msg)
        except Exception:
            pass

    def on_message(self, data):
        action = data.get("action") if isinstance(data, dict) else None
        try:
            if action == "save":
                save_settings(clean_settings(data.get("settings"), {"TEMP_MODE": "filament"}))
                self.reply({**tab_state(), "saved": True})
            elif action == "enable":
                enable_for_process()
                self.reply(tab_state())
                self.reply({"type": "toast", "text": "Turned on. Save the process preset to keep it."})
            elif action == "check":
                ok, text, stats = check_current_slice()
                self.reply({**tab_state(), "check": stats})
                self.reply({"type": "toast", "text": text, "error": not ok})
            else:
                self.reply(tab_state())
        except Exception as e:
            self.reply({"type": "toast", "text": f"Error: {e}", "error": True})


# --- REGISTRATION ---
@orca.plugin
class DynamicFlowTempPlugin(orca.base):
    def register_capabilities(self):
        # process: only OrcaSlicer itself, to open the tab's "Open in G-code
        # viewer" window. Nothing is started unless the user clicks it.
        # fs_read: OrcaSlicer's own temp folder, where the current slice is kept
        # (for "Check current slice"). threading: one waiting thread that deletes
        # the preview copy when the viewer window is closed.
        root = slice_root().replace("\\", "/")
        perms = {"fs_readwrite": ["*"], "fs_read": [root, root + "/*"], "threading": True}
        try:
            perms["process"] = process_permission()
        except Exception:
            pass
        orca.request_permissions(**perms)
        orca.register_capability(FlowTempAdjuster)
        orca.register_capability(FlowTempTab)
