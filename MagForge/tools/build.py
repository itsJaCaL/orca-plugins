"""Build MagForge.

    python tools/build.py

Writes
  MagForge_any_any.py                        the single-file plugin (house style; what you install/upload)
  dist/magforge-<version>-py3-none-any.whl   the same code as a pure-Python wheel
  dist/SHA256SUMS

The single file carries every module of src/magforge as compressed text plus a small importer, and
the page, dock panel, icon and catalogue as embedded assets.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import sys
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "magforge")
sys.path.insert(0, os.path.join(ROOT, "src"))

NAME = "MagForge"
AUTHOR = "JaCaL"
DESCRIPTION = ("Find magnet holes, match magnets to your printer's clearance, plan pockets and add the pause "
               "to seal magnets in.")
SUMMARY = ("Detects magnet holes and sealed voids in your models, ranks magnets from an 800+ size library\n"
           "(plus your own) against your printer's calibrated clearance, plans new or resized pockets\n"
           "as negative parts, and adds the magnet pauses, park and messages to the G-code.")
KIND = "Pages tab + slicing pipeline"
ASSETS = ["data/magnets.json", "ui/app.html", "ui/dock.html", "ui/icon.svg"]


def version():
    src = open(os.path.join(SRC, "session.py"), encoding="utf-8").read()
    return re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)


def modules():
    out = {}
    for fn in sorted(os.listdir(SRC)):
        if fn.endswith(".py"):
            name = "magforge" if fn == "__init__.py" else "magforge." + fn[:-3]
            out[name] = open(os.path.join(SRC, fn), encoding="utf-8").read()
    return out


def pack(text: str) -> str:
    return base64.b64encode(zlib.compress(text.encode("utf-8"), 9)).decode("ascii")


def wrap(s: str, width=100) -> str:
    return "\n".join(s[i:i + width] for i in range(0, len(s), width))


TEMPLATE = '''# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
#
# [tool.orcaslicer.plugin]
# name = "{name}"
# description = "{description}"
# author = "{author}"
# version = "{version}"
# ///
"""{name} for OrcaSlicer (v{version}).

{summary}

Plugin type: {kind}. Author: {author}.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
Built from the modules in src/magforge by tools/build.py.
"""

import base64 as _b64
import importlib.abc as _abc
import importlib.util as _util
import sys as _sys
import zlib as _zlib

_MODULES = {{
{modules}
}}

_ASSETS = {{
{assets}
}}


def _text(blob):
    return _zlib.decompress(_b64.b64decode("".join(blob.split()))).decode("utf-8")


class _MagForgeImporter(_abc.MetaPathFinder, _abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in _MODULES:
            return _util.spec_from_loader(fullname, self, is_package=(fullname == "magforge"))
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        name = module.__name__
        module.__file__ = __file__ + "/" + name.replace(".", "/") + ".py"
        if name == "magforge":
            module.__path__ = []
        exec(compile(_text(_MODULES[name]), module.__file__, "exec"), module.__dict__)


# a reload of the plugin must not reuse an older copy of the modules
for _k in [k for k in _sys.modules if k == "magforge" or k.startswith("magforge.")]:
    del _sys.modules[_k]
_sys.meta_path[:] = [f for f in _sys.meta_path if type(f).__name__ != "_MagForgeImporter"]
_sys.meta_path.insert(0, _MagForgeImporter())

import magforge.assets as _assets  # noqa: E402

_assets.EMBEDDED.update({{k: _text(v) for k, v in _ASSETS.items()}})

from magforge import plugin as _mf  # noqa: E402

try:
    import orca
except ImportError:  # outside OrcaSlicer
    orca = None

if orca is not None:
    @orca.plugin
    class MagForgePlugin(orca.base):
        def register_capabilities(self):
            try:
                orca.request_permissions(threading=True, process=_mf.open_folder_process())
            except Exception:
                pass
            orca.register_capability(_mf.MagForgePage)
            orca.register_capability(_mf.MagForgePauses)
'''


def build_single(ver):
    """One plain, readable Python file (see tools/amalgamate.py)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import amalgamate
    head = TEMPLATE.split("import base64 as _b64")[0].format(name=NAME, description=DESCRIPTION, author=AUTHOR,
                                                            version=ver, summary=SUMMARY, kind=KIND)
    foot = """
try:
    import orca
except ImportError:  # outside OrcaSlicer
    orca = None

if orca is not None:
    @orca.plugin
    class MagForgePlugin(orca.base):
        def register_capabilities(self):
            try:
                orca.request_permissions(threading=True, process=_mod_plugin.open_folder_process())
            except Exception:
                pass
            orca.register_capability(_mod_plugin.MagForgePage)
            orca.register_capability(_mod_plugin.MagForgePauses)
"""
    out = amalgamate.build(SRC, head, ASSETS, foot)
    path = os.path.join(ROOT, f"{NAME}_any_any.py")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(out)
    return path


def build_wheel(ver):
    dist = os.path.join(ROOT, "dist")
    os.makedirs(dist, exist_ok=True)
    tag = "py3-none-any"
    name = f"magforge-{ver}-{tag}.whl"
    path = os.path.join(dist, name)
    di = f"magforge-{ver}.dist-info"
    files = {}
    for k, v in modules().items():
        rel = "magforge/__init__.py" if k == "magforge" else "magforge/" + k.split(".", 1)[1] + ".py"
        files[rel] = v.encode("utf-8")
    for a in ASSETS:
        files["magforge/" + a] = open(os.path.join(SRC, *a.split("/")), "rb").read()
    # top-level entry module holding the @orca.plugin class
    entry = TEMPLATE.split("_MODULES = {{")[0].format(name=NAME, description=DESCRIPTION, author=AUTHOR, version=ver,
                                                      summary=SUMMARY, kind=KIND)
    entry = entry.split('import base64 as _b64')[0] + (
        "from magforge import plugin as _mf\n\n"
        "try:\n    import orca\nexcept ImportError:\n    orca = None\n\n"
        "if orca is not None:\n    @orca.plugin\n    class MagForgePlugin(orca.base):\n"
        "        def register_capabilities(self):\n            try:\n                orca.request_permissions(threading=True, process=_mf.open_folder_process())\n"
        "            except Exception:\n                pass\n            orca.register_capability(_mf.MagForgePage)\n"
        "            orca.register_capability(_mf.MagForgePauses)\n")
    files["magforge_plugin.py"] = entry.encode("utf-8")
    meta = (f"Metadata-Version: 2.1\nName: magforge\nVersion: {ver}\nSummary: {DESCRIPTION}\nAuthor: {AUTHOR}\n"
            f"License: MIT\nRequires-Python: >=3.12\nRequires-Dist: numpy\n\n{SUMMARY}\n")
    files[f"{di}/METADATA"] = meta.encode("utf-8")
    files[f"{di}/WHEEL"] = f"Wheel-Version: 1.0\nGenerator: magforge-build\nRoot-Is-Purelib: true\nTag: {tag}\n".encode()
    files[f"{di}/top_level.txt"] = b"magforge\nmagforge_plugin\n"
    rec = io.StringIO()
    w = csv.writer(rec, lineterminator="\n")
    for rel, data in files.items():
        h = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        w.writerow([rel, f"sha256={h}", len(data)])
    w.writerow([f"{di}/RECORD", "", ""])
    files[f"{di}/RECORD"] = rec.getvalue().encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, data in files.items():
            zi = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
    return path


def main():
    ver = version()
    single = build_single(ver)
    wheel = build_wheel(ver)
    sums = []
    for p in (single, wheel):
        sums.append(f"{hashlib.sha256(open(p, 'rb').read()).hexdigest()}  {os.path.basename(p)}")
        print(f"{os.path.relpath(p, ROOT)}  {os.path.getsize(p) / 1024:.0f} KB")
    with open(os.path.join(ROOT, "dist", "SHA256SUMS"), "w") as fh:
        fh.write("\n".join(sums) + "\n")


if __name__ == "__main__":
    main()
