"""Join src/magforge into ONE plain, readable Python file (no exec, no importer, nothing packed).

Each module's source is placed, as written, inside a function `_module_<name>()` that returns its names
as a namespace; `<name> = _module_<name>()` then stands in for the module. Relative imports become plain
assignments from those namespaces. The page, dock panel, icon and catalogue are plain text strings.
"""
from __future__ import annotations

import os
import re

ORDER = ["assets", "meshio", "pocket", "solids", "clearance", "layers", "match", "library", "detect", "live",
         "plan", "patterns", "bom", "coupon", "gcode_post", "session", "plugin"]
FROM_DOT = re.compile(r"^(\s*)from \.(\w*) import (.+)$")


def _names(spec):
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if " as " in part:
            a, b = [x.strip() for x in part.split(" as ")]
        else:
            a = b = part
        out.append((a, b))
    return out


def convert(src: str) -> str:
    lines = []
    for ln in src.splitlines():
        if ln.strip() == "from __future__ import annotations":
            continue
        m = FROM_DOT.match(ln)
        if m:
            ind, mod, spec = m.groups()
            spec = spec.split("#")[0]
            pairs = _names(spec)
            if mod == "":  # from . import a, b as c
                ln = ind + ", ".join(b for _, b in pairs) + " = " + ", ".join(f"_mod_{a}" for a, _ in pairs)
            else:
                lhs = ", ".join(b for _, b in pairs)
                rhs = ", ".join(f"_mod_{mod}.{a}" for a, _ in pairs)
                ln = f"{ind}{lhs} = {rhs}"
        lines.append(ln)
    return "\n".join(lines)


def raw(text: str) -> str:
    assert "'''" not in text, "asset contains '''"
    if not text.endswith("\n"):
        text += "\n"
    return "r'''" + text + "'''"


def build(src_dir: str, header: str, assets: list[str], footer: str) -> str:
    out = [header.rstrip(), "", "from __future__ import annotations", "", "import types as _types", ""]
    for name in ORDER:
        code = open(os.path.join(src_dir, name + ".py"), encoding="utf-8").read()
        body = convert(code)
        out.append(f"# {'=' * 98}\n# magforge/{name}.py\n# {'=' * 98}\n")
        out.append(f"def _module_{name}():")
        for ln in body.splitlines():
            out.append(("    " + ln) if ln.strip() else "")
        out.append("    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})")
        out.append("")
        out.append("")
        out.append(f"_mod_{name} = _module_{name}()")
        if name == "assets":
            for a in assets:
                text = open(os.path.join(src_dir, *a.split("/")), encoding="utf-8").read()
                out.append(f"_mod_assets.EMBEDDED[{a!r}] = {raw(text)}")
        out.append("")
    out.append(footer.strip())
    return "\n".join(out) + "\n"
