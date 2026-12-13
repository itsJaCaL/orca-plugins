"""Apply the shared header / docstring / tab-icon / version standard to every plugin.

    python apply_standard.py

Only touches:
  * the PEP 723 header block (name, description, author, version)
  * the module docstring right after it
  * TAB_ICON_SVG (replaced by branding/mini_logo.svg)
  * version labels like "(v1.2.1)" that repeat the old version
No plugin logic is changed. Re-running it is safe (idempotent).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTHOR = "JaCaL"

PLUGINS = [
    dict(folder="Creality Cloud Browser", name="Model Browser for Creality Cloud", version="1.4.0", kind="Pages tab",
         description="Browse and search Creality Cloud models in a full OrcaSlicer tab and put them on the build plate in one click. Unofficial, not affiliated with Creality.",
         summary="Full-tab Creality Cloud model browser: keyword search, categories, model details\n"
                 "and print-profile inspection, Creality Cloud sign-in, and one-click Download &\n"
                 "Open straight onto the active build plate."),
    dict(folder="Creality Cloud Uploader", name="Cloud Uploader for Creality", version="1.8.0", kind="Pages tab + slicing pipeline",
         description="Upload sliced G-code to Creality Cloud and start prints on your Creality printers without leaving OrcaSlicer. Unofficial, not affiliated with Creality.",
         summary="Signs in to Creality Cloud, finds your bound printers, names files from slicer\n"
                 "metadata, uploads the finished (post-processed) G-code and starts the print."),
    dict(folder="Creality Print Profile Bridge", name="Profile Bridge for Creality Print", version="1.1.0", kind="Pages tab",
         description="Convert your Creality Print machine, filament and process profiles into native OrcaSlicer presets. Unofficial, not affiliated with Creality.",
         summary="Finds Creality Print's profile folders, resolves inherited base profiles, maps\n"
                 "Creality settings to OrcaSlicer equivalents, lets you review and edit them in\n"
                 "memory, and only writes presets when you click Save & Import."),
    dict(folder="Dynamic Flow Temp", name="Dynamic Flow Temp", version="1.4.2", kind="Slicing pipeline",
         description="Raise and lower nozzle temperature automatically with volumetric flow: fast prints without under-extrusion.",
         summary="Reads the sliced G-code, works out the volumetric flow of every move and adds\n"
                 "M104 temperature changes ahead of time (with lookahead, peak hold and a\n"
                 "first-layer bypass). Runs automatically on export / print."),
    dict(folder="Local Model Library", name="Local Model Library", version="1.3.0", kind="Pages tab",
         description="Browse every 3D model on your PC by folder and put it on the OrcaSlicer build plate in one click.",
         summary=None),  # keeps its existing, longer docstring body
    dict(folder="Orca Mega Debugger", name="Orca Mega Debugger", version="1.3.0", kind="Pages tab + slicing pipeline probe",
         description="Plugin developer toolkit: explore the orca API, watch events and slicing steps, see plugin output, errors and Orca's log.",
         summary="A developer toolkit for writing OrcaSlicer plugins: API explorer, live state,\n"
                 "lifecycle event feed, slicing-pipeline probe, captured plugin output and\n"
                 "crashes, Orca's log (permission blocks), a Python console, a bridge timing\n"
                 "test and a one-click Markdown debug report."),
    dict(folder="Listing Exporter", name="Listing Exporter", version="1.1.0", kind="Pages tab",
         description="Write your model listing from the sliced plate, post it to Thingiverse, and fill the upload forms on every other site.",
         summary="Reads the sliced plate (preview picture, print time, filament, settings) and writes\n"
                 "the title, summary, description, print settings and tags for each model site.\n"
                 "Upload to all: posts to Thingiverse through its official API after you confirm; an\n"
                 "optional browser helper fills the Printables, MakerWorld, Creality Cloud and Cults3D forms."),
    dict(folder="Workbench for Creality Cloud", name="Creality Cloud Workbench", version="1.3.0", kind="Pages tab",
         description="All your Creality Cloud printers in one OrcaSlicer tab: live status, CFS colours, printer files, history, controls, macro buttons and G-code. Unofficial, not affiliated with Creality.",
         summary=None),
]

HEADER_RE = re.compile(r"\A# /// script\n.*?# ///\n", re.S)
DOC_RE = re.compile(r'\A"""(.*?)"""\n', re.S)
TAB_RE = re.compile(r'TAB_ICON_SVG = """.*?"""', re.S)


def header(p):
    return ("# /// script\n"
            '# requires-python = ">=3.12"\n'
            "# dependencies = []\n"
            "#\n"
            "# [tool.orcaslicer.plugin]\n"
            f'# name = "{p["name"]}"\n'
            f'# description = "{p["description"]}"\n'
            f'# author = "{AUTHOR}"\n'
            f'# version = "{p["version"]}"\n'
            "# ///\n")


def apply(p):
    folder = ROOT / p["folder"]
    path = next(folder.glob("*_any_any.py"))
    src = path.read_text(encoding="utf-8")
    m = HEADER_RE.match(src)
    assert m, f"{path.name}: no PEP 723 header"
    old_version = re.search(r'# version = "([^"]+)"', m.group(0)).group(1)
    rest = src[m.end():]

    d = DOC_RE.match(rest)
    old_body = d.group(1) if d else ""
    if d:
        rest = rest[d.end():]
    if p["summary"] is None and old_body:
        body = old_body.split("\n", 1)[1].strip("\n") if "\n" in old_body else ""
    else:
        body = p["summary"]
    doc = (f'"""{p["name"]} for OrcaSlicer (v{p["version"]}).\n\n{body}\n\n'
           f'Plugin type: {p["kind"]}. Author: {AUTHOR}.\n'
           f'See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.\n"""\n')
    if not rest.startswith("\n"):
        rest = "\n" + rest
    out = header(p) + doc + rest

    mini = (folder / "branding" / "mini_logo.svg").read_text(encoding="utf-8").strip()
    out, n_icon = TAB_RE.subn(lambda _: f'TAB_ICON_SVG = """{mini}"""', out, count=1)

    n_ver = 0
    if old_version != p["version"]:
        out, n_ver = re.subn(rf"\(v{re.escape(old_version)}\)", f"(v{p['version']})", out)
        out = out.replace(f'VERSION = "{old_version}"', f'VERSION = "{p["version"]}"')

    path.write_text(out, encoding="utf-8", newline="\n")
    print(f"{path.name}: {old_version} -> {p['version']}, tab icon {'updated' if n_icon else 'none'}, "
          f"{n_ver} version label(s)")


if __name__ == "__main__":
    for plugin in PLUGINS:
        apply(plugin)
