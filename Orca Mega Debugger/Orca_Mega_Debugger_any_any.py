# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Orca Mega Debugger"
# description = "Plugin developer toolkit: explore the orca API, watch events and slicing steps, see plugin output, errors and Orca's log."
# author = "JaCaL"
# version = "1.3.1"
# ///
"""Orca Mega Debugger for OrcaSlicer (v1.3.1).

A developer toolkit for writing OrcaSlicer plugins: API explorer, live state,
lifecycle event feed, slicing-pipeline probe, captured plugin output and
crashes, Orca's log (permission blocks), a Python console, a bridge timing
test and a one-click Markdown debug report.

Plugin type: Pages tab + slicing pipeline probe. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import collections
import inspect
import json
import os
import platform
import re
import sys
import threading
import time
import traceback
import types
from pathlib import Path

try:
    import orca
except ImportError:  # lets the toolkit be tested outside OrcaSlicer
    orca = None

VERSION = "1.3.1"


# ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
RL_MORE_URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"
RL_MORE_IDS = (
    "56485060-8704-482c-bc19-b7a6ab3368df",
    "58125aac-0db4-4f11-891a-692891cb2708",
    "52f6c3bb-a15e-40a9-9d78-bc07eaa9778f",
    "547349b5-7598-40ba-80dc-bc7ed65e0aad",
    "5e8d3425-234e-488e-8a09-c62d048597db",
    "55759785-848b-4abe-8942-3d4d456f3f01",
    "56775fdc-ead0-45b8-84ab-c7bf9d11f8e8",
    "5f958c86-6a2e-4998-b31f-57b3d1ced411",
    "5601bbc9-04cb-4a22-84bc-4c0c2a5bd0ce",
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
# ==== 3D RoyaL Lab more plugins: end ====
PLUGIN_NAME = "Orca Mega Debugger"

TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><path d="M370 520H250M654 520H774" stroke="#19b3a3" stroke-width="62" stroke-linecap="round"/><path d="M370 620H232M654 620H792" stroke="#19b3a3" stroke-width="62" stroke-linecap="round"/><path d="M370 720H250M654 720H774" stroke="#19b3a3" stroke-width="62" stroke-linecap="round"/><path d="M440 300L380 220M584 300L644 220" stroke="#19b3a3" stroke-width="62" stroke-linecap="round"/><ellipse cx="512" cy="620" rx="150" ry="200" fill="#19b3a3"/><circle cx="512" cy="380" r="92" fill="#7ff0dc"/><path d="M512 450V810" stroke="#00796b" stroke-width="43.4"/><path d="M420 560h184M430 680h164" stroke="#00796b" stroke-width="31.0" stroke-linecap="round" opacity="0.7"/></svg>"""

MAX_REPR = 400
MAX_MEMBERS = 400
DEFAULT_CONFIG_KEYS = ["layer_height", "nozzle_diameter", "filament_diameter",
                       "nozzle_temperature", "slicing_pipeline_plugin", "plugins", "post_process"]
DEFAULT_PROBE_KEYS = ["layer_height", "filament_diameter", "nozzle_temperature"]


# ------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------

def safe_repr(value, limit=MAX_REPR):
    try:
        text = repr(value)
    except Exception as exc:
        text = f"<repr failed: {exc!r}>"
    if len(text) > limit:
        text = text[:limit] + f"… ({len(text)} chars)"
    return text


def jsonable(value, depth=0):
    """Convert anything into something json.dumps accepts."""
    if value is None or isinstance(value, (bool, int, float, str)):
        if isinstance(value, str) and len(value) > 20000:
            return value[:20000] + "…"
        return value
    if depth > 6:
        return safe_repr(value)
    if isinstance(value, dict):
        return {str(k): jsonable(v, depth + 1) for k, v in list(value.items())[:500]}
    if isinstance(value, (list, tuple, set, collections.deque)):
        return [jsonable(v, depth + 1) for v in list(value)[:500]]
    if isinstance(value, Path):
        return str(value)
    return safe_repr(value)


def attempt(fn, *args):
    """Call fn and return {"value": ...} or {"error": "..."}."""
    try:
        return {"value": jsonable(fn(*args))}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def call_attr(obj, name, *args):
    """attempt(obj.name(*args)), or the attribute itself when it is not callable.
    Missing attributes become an error entry instead of an exception, so newer or
    older OrcaSlicer builds with a different API never break the page."""
    if obj is None or not hasattr(obj, name):
        return {"missing": True, "error": "not in this OrcaSlicer build"}

    def run():
        value = getattr(obj, name)
        return value(*args) if callable(value) else value
    return attempt(run)


def plain(result):
    """The value of an attempt()/call_attr() result, or None."""
    return result.get("value") if isinstance(result, dict) else None


def doc_line(value):
    doc = getattr(value, "__doc__", None)
    if not isinstance(doc, str):
        return ""
    for line in doc.strip().splitlines():
        if line.strip():
            return line.strip()[:300]
    return ""


def signature_of(value):
    try:
        return str(inspect.signature(value))
    except (TypeError, ValueError):
        pass
    # pybind11 puts the signature in the first doc line: "name(self: X, a: int) -> T"
    m = re.match(r"^[\w.]+(\(.*?\))(\s*->\s*.+)?$", doc_line(value))
    return (m.group(1) + (m.group(2) or "")) if m else ""


def kind_of(value):
    if isinstance(value, types.ModuleType):
        return "module"
    if inspect.isclass(value):
        return "class"
    if callable(value):
        return "callable"
    if isinstance(value, (str, bytes, int, float, bool, type(None))):
        return "value"
    if isinstance(value, (list, tuple, dict, set)):
        return "collection"
    return "object"


def enum_members(enum_obj):
    if enum_obj is None:
        return []
    members = getattr(enum_obj, "__members__", None)
    try:
        names = list(members.keys()) if members is not None else []
    except Exception:
        names = []
    if names:
        return names
    skip = {"name", "value", "values", "names"}
    return [n for n in dir(enum_obj) if not n.startswith("_") and n not in skip
            and not callable(getattr(enum_obj, n, None))]


def enum_name(value):
    name = getattr(value, "name", None)
    if isinstance(name, str):
        return name
    return str(value).split(".")[-1]


def object_snapshot(obj, limit=60):
    """Public attributes of an object (methods listed by name, not called)."""
    data, methods = {}, []
    for name in dir(obj)[:400]:
        if name.startswith("_"):
            continue
        try:
            value = getattr(obj, name)
        except Exception as exc:
            data[name] = f"<error: {exc}>"
            continue
        if callable(value):
            methods.append(name)
        else:
            data[name] = jsonable(value)
        if len(data) >= limit:
            break
    return {"attributes": data, "methods": methods}


def _guess_orca_storage():
    """Where Orca keeps this plugin's data (orca.host.plugin.storage() is not available
    while plugins register)."""
    try:
        here = Path(__file__).resolve()
    except NameError:
        return None
    for parent in here.parents:
        if parent.name == "orca_plugins":
            parts = list(here.parent.relative_to(parent).parts)
            if parts and parts[-1].lower().endswith(".py"):
                parts[-1] = parts[-1][:-3]
            return parent.joinpath("plugin_data", *parts) if parts else None
    return None


def storage_dir(create=True):
    path = None
    if orca is not None:
        try:
            path = Path(orca.host.plugin.storage())
        except Exception:
            path = _guess_orca_storage()
    if path is not None and create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def orca_data_dir():
    """OrcaSlicer's data folder (the one holding orca_plugins, log, user, ...)."""
    starts = []
    try:
        starts.append(Path(__file__).resolve())
    except NameError:
        pass
    try:
        starts.append(storage_dir(create=False))
    except Exception:
        pass
    for start in starts:
        for parent in start.parents:
            if parent.name == "orca_plugins":
                return parent.parent
    return None


# ------------------------------------------------------------------
# Shared state (the page and the pipeline probe both write here)
# ------------------------------------------------------------------

class Ring:
    """Ring buffer with increasing sequence numbers, so the page can ask "since N"."""

    def __init__(self, size):
        self.items = collections.deque(maxlen=size)
        self.seq = 0
        self.lock = threading.Lock()

    def add(self, item):
        with self.lock:
            self.seq += 1
            item["seq"] = self.seq
            item.setdefault("t", time.time())
            self.items.append(item)
            return self.seq

    def since(self, seq, limit=400):
        with self.lock:
            out = [i for i in self.items if i["seq"] > seq]
        return out[-limit:]

    def clear(self):
        with self.lock:
            self.items.clear()


EVENTS = Ring(1000)
PIPELINE = Ring(400)
ERRORS = Ring(300)
EVENT_COUNTS = collections.Counter()
PROBE_KEYS = list(DEFAULT_PROBE_KEYS)


_STDLIB_DIRS = tuple({str(Path(p).resolve()).replace("\\", "/").lower()
                      for p in (sys.prefix, sys.base_prefix, sys.exec_prefix) if p})


def _is_stdlib(path):
    p = str(path).replace("\\", "/").lower()
    return p.startswith(_STDLIB_DIRS) and "/orca_plugins/" not in p


def _label_from_files(files):
    """Pick the most useful label from a list of file names (innermost last):
    a plugin file first, then any non-standard-library file, else "python"."""
    this_file = str(globals().get("__file__", ""))
    for f in reversed(files):
        if "/orca_plugins/" in str(f).replace("\\", "/") and f != this_file:
            return plugin_label(f)
    for f in reversed(files):
        if f and f != this_file and not str(f).startswith("<") and not _is_stdlib(f):
            return plugin_label(f)
    return "python"


_NICE_NAMES = {}  # normalised plugin file path -> display name (filled by loaded_plugins())


def _norm(path):
    return str(path).replace("\\", "/").lower()


def plugin_label(path):
    p = str(path).replace("\\", "/")
    nice = _NICE_NAMES.get(_norm(p))
    if nice:
        return nice
    if "/orca_plugins/" in p:
        tail = p.split("/orca_plugins/", 1)[1]
        name = Path(tail).stem
        if name == "__init__":
            name = Path(tail).parent.name
        return re.sub(r"_any(_any)?$", "", name)
    return Path(p).name


def plugin_identity(mod, caps):
    """(name, version) for a loaded plugin module, from its docstring or VERSION constant."""
    doc = (getattr(mod, "__doc__", None) or "").strip().splitlines()
    first = doc[0].strip() if doc else ""
    name, version = None, getattr(mod, "VERSION", None) or getattr(mod, "__version__", None)
    m = re.match(r"^(.+?)\s+for OrcaSlicer\b(?:.*?\(v([^)]+)\))?", first)
    if m:
        name = m.group(1).strip()
        version = version or m.group(2)
    if not name and caps:
        name = caps[0]["class"]
    if not name:
        name = plugin_label(getattr(mod, "__file__", "") or mod.__name__)
    return str(name), (str(version) if version else None)


def record_event(event, ctx):
    name = enum_name(event)
    EVENT_COUNTS[name] += 1
    EVENTS.add({"event": name, "ctx": object_snapshot(ctx) if ctx is not None else {}})


def record_error(source, exc_type, exc, tb, thread=""):
    frames = traceback.extract_tb(tb) if tb else []
    where = _label_from_files([f.filename for f in frames]) if frames else ""
    ERRORS.add({"source": source, "thread": thread, "plugin": where,
                "error": f"{getattr(exc_type, '__name__', exc_type)}: {exc}",
                "traceback": "".join(traceback.format_exception(exc_type, exc, tb))[-8000:]})


# ------------------------------------------------------------------
# Tool implementations
# ------------------------------------------------------------------

# (orca.PluginType member, module, base class) - the Python base class for each plugin type
CAPABILITY_BASES = (("Pages", "pages", "PagesPluginCapabilityBase"),
                    ("SlicingPipeline", "slicing", "SlicingPipelineCapabilityBase"),
                    ("Script", "script", "ScriptPluginCapabilityBase"),
                    ("ResourceTexture", "resource_texture", "ResourceTexturePluginCapabilityBase"),
                    ("PrinterConnection", "printer_agent", "PrinterAgentBase"))


def capability_types():
    """Every orca.PluginType, with the Python base class to subclass (if this build has one)."""
    known = {t: (ns, cls) for t, ns, cls in CAPABILITY_BASES}
    names = enum_members(getattr(orca, "PluginType", None)) or [t for t, _, _ in CAPABILITY_BASES]
    out = []
    for name in names:
        ns, cls = known.get(name, (None, None))
        base = getattr(getattr(orca, ns, None), cls, None) if ns else None
        out.append({"type": name, "available": base is not None,
                    "path": f"orca.{ns}.{cls}" if base is not None else "no Python base class in this build"})
    return out


def overview():
    host = getattr(orca, "host", None)
    lifecycle = getattr(orca, "LifecycleEvent", None)
    step_enum = getattr(getattr(orca, "slicing", None), "Step", None)
    ui = getattr(host, "ui", None)
    return {
        "debugger": VERSION,
        "orca": {
            "app_info": call_attr(host, "app_info"),
            "gl_info": call_attr(host, "gl_info"),
            "selected_printer": call_attr(host, "selected_printer"),
            "plugin_storage": attempt(lambda: str(storage_dir(create=False))),
            "data_folder": str(orca_data_dir() or "-"),
            "module_members": [n for n in dir(orca) if not n.startswith("_")] if orca else [],
            "host_members": [n for n in dir(host) if not n.startswith("_")] if host else [],
            "capability_types": capability_types(),
            "lifecycle_events": enum_members(lifecycle),
            "pipeline_steps": enum_members(step_enum),
            "notification_levels": [n for n in dir(ui) if n.endswith("NotificationLevel") and n != "NotificationLevel"]
            if ui else [],
        },
        "python": {
            "version": sys.version,
            "executable": sys.executable,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "prefix": sys.prefix,
            "modules_loaded": len(sys.modules),
            "path": sys.path[:30],
            "encoding": sys.getdefaultencoding(),
        },
        "threads": [{"name": t.name, "daemon": t.daemon, "alive": t.is_alive()} for t in threading.enumerate()],
        "plugins": loaded_plugins(),
    }


def loaded_plugins():
    bases = [(getattr(getattr(orca, ns, None), cls, None), label) for label, ns, cls in CAPABILITY_BASES]
    out = []
    for mod_name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None) or ""
        if "orca_plugins" not in f.replace("\\", "/"):
            continue
        caps = []
        for value in list(vars(mod).values()):
            if not inspect.isclass(value) or getattr(value, "__module__", None) != mod.__name__:
                continue
            for base, label in bases:
                try:
                    if base is not None and value is not base and issubclass(value, base):
                        caps.append({"class": value.__name__, "type": label})
                except TypeError:
                    pass
        name, version = plugin_identity(mod, caps)
        _NICE_NAMES[_norm(f)] = name
        first_doc = (mod.__doc__ or "").strip().splitlines()[0] if mod.__doc__ else ""
        out.append({"plugin": name, "module": mod_name, "title": first_doc[:160], "version": version,
                    "capabilities": caps,
                    "file": f.replace("\\", "/").split("/orca_plugins/", 1)[-1]})
    out.sort(key=lambda p: p["plugin"].lower())
    return out


def resolve(path):
    """Resolve ["orca", "host", "plater()", "[0]"] step by step (calls only on "()")."""
    if not path or path[0] != "orca":
        raise ValueError("Paths start at orca")
    obj = orca
    for token in path[1:]:
        if token.startswith("[") and token.endswith("]"):
            obj = list(obj)[int(token[1:-1])]
            continue
        call = token.endswith("()")
        name = token[:-2] if call else token
        if name:
            obj = getattr(obj, name)
        if call:
            obj = obj()
    return obj


def path_expression(path):
    expr = path[0]
    for token in path[1:]:
        expr += token if token.startswith("[") else "." + token
    return expr


def explore(path, show_private=False):
    obj = resolve(path)
    node = {"path": path, "expr": path_expression(path), "kind": kind_of(obj),
            "type": type(obj).__name__, "repr": safe_repr(obj, 1200), "doc": doc_line(obj),
            "members": []}
    if isinstance(obj, (list, tuple)):
        for i, value in enumerate(list(obj)[:200]):
            node["members"].append(_member(f"[{i}]", value))
        return node
    if isinstance(obj, (str, bytes, int, float, bool, type(None))):
        return node
    for name in dir(obj):
        if name.startswith("_") and not show_private:
            continue
        if len(node["members"]) >= MAX_MEMBERS:
            node["truncated"] = True
            break
        try:
            value = getattr(obj, name)
        except Exception as exc:
            node["members"].append({"name": name, "kind": "error", "type": "",
                                    "repr": f"{type(exc).__name__}: {exc}", "doc": "", "sig": ""})
            continue
        node["members"].append(_member(name, value))
    return node


def _doc_text(obj):
    """__doc__ as text; some pybind11 objects expose a descriptor there instead of a string."""
    d = getattr(obj, "__doc__", None)
    return d.strip() if isinstance(d, str) else ""


def full_doc(path):
    """Complete documentation of one API object: signature, full doc string, and the full doc of
    each public member (classes such as PresetTransaction explain their usage only past line one)."""
    obj = resolve(path)
    out = {"expr": path_expression(path), "type": type(obj).__name__, "sig": "", "doc": "", "members": []}
    if kind_of(obj) == "callable":
        out["sig"] = signature_of(obj)
    out["doc"] = _doc_text(obj) if not isinstance(obj, (str, int, float, bool)) else ""
    if isinstance(obj, (str, bytes, int, float, bool, type(None), list, tuple, dict)):
        return out
    for name in dir(obj):
        if name.startswith("_"):
            continue
        try:
            value = getattr(obj, name)
        except Exception:
            continue
        doc = _doc_text(value)
        if isinstance(value, (str, int, float, bool)) or doc == _doc_text(type(value)) and kind_of(value) == "value":
            doc = ""
        out["members"].append({"name": name, "kind": kind_of(value),
                               "sig": signature_of(value) if kind_of(value) == "callable" else "", "doc": doc})
    return out


def walk_api(root=("orca",), limit=2000):
    """Every module and class reachable from orca, breadth first, each object once.
    Nothing is called: only attributes are read, so the walk is safe at any time."""
    seen, out, queue = set(), [], [list(root)]
    while queue and len(out) < limit:
        path = queue.pop(0)
        try:
            obj = resolve(path)
        except Exception as exc:
            out.append((path, exc))
            continue
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        out.append((path, None))
        for name in sorted(dir(obj)):
            if name.startswith("_"):
                continue
            try:
                value = getattr(obj, name)
            except Exception:
                continue
            kind = kind_of(value)
            if kind == "module" and not getattr(value, "__name__", "").startswith("orca"):
                continue  # don't wander into os, json and the like
            if kind == "class" and not (getattr(value, "__module__", "") or "").startswith("orca"):
                continue  # builtins such as int or str
            if kind in ("module", "class") and id(value) not in seen:
                queue.append(path + [name])
    return out


def export_api_docs():
    """Write the full docs of every orca module and class to a Markdown file in the plugin's storage."""
    found = walk_api()
    info = plain(call_attr(getattr(orca, "host", None), "app_info"))
    orca_version = info.get("version", "?") if isinstance(info, dict) else "?"
    lines = ["# OrcaSlicer plugin API: everything under orca", "",
             f"Exported by Orca Mega Debugger {VERSION} on {time.strftime('%Y-%m-%d %H:%M')}, "
             f"OrcaSlicer {orca_version}. "
             f"{len(found)} modules and classes.", "", "## Contents", ""]
    lines += [f"- `{path_expression(p)}`" for p, _ in found]
    lines.append("")
    for path, err in found:
        if err is not None:
            lines += [f"## `{path_expression(path)}`", "", f"_not available: {type(err).__name__}: {err}_", ""]
            continue
        try:
            d = full_doc(path)
        except Exception as exc:
            lines += [f"## `{path_expression(path)}`", "", f"_not available: {type(exc).__name__}: {exc}_", ""]
            continue
        lines += [f"## `{d['expr']}` ({d['type']})", ""]
        if d["sig"]:
            lines += [f"`{d['sig']}`", ""]
        if d["doc"]:
            lines += ["```", d["doc"], "```", ""]
        members = getattr(resolve(path), "__members__", None)
        if hasattr(members, "keys") and len(members):
            lines += ["Values: " + ", ".join(f"`{e}`" for e in members), ""]
        owner = resolve(path)
        for m in d["members"]:
            outside = ""
            if m["kind"] in ("module", "class"):
                value = getattr(owner, m["name"], None)
                home = getattr(value, "__name__" if m["kind"] == "module" else "__module__", "") or ""
                if not home.startswith("orca"):
                    outside, m["doc"] = f", from {home or 'Python'}", ""
            lines.append(f"- **{m['name']}** ({m['kind']}{outside}){(' `' + m['sig'] + '`') if m['sig'] else ''}")
            if m["doc"]:
                lines += ["  ```", "  " + m["doc"].replace("\n", "\n  "), "  ```"]
        lines.append("")
    text = "\n".join(lines) + "\n"
    saved = None
    try:
        folder = storage_dir() / "reports"
        folder.mkdir(parents=True, exist_ok=True)
        saved = folder / f"orca-api-docs-{time.strftime('%Y%m%d-%H%M%S')}.md"
        saved.write_text(text, encoding="utf-8")
    except Exception:
        saved = None
    return {"markdown": text, "saved": str(saved) if saved else None}


def _member(name, value):
    kind = kind_of(value)
    entry = {"name": name, "kind": kind, "type": type(value).__name__, "doc": doc_line(value), "sig": ""}
    if kind == "callable":
        entry["sig"] = signature_of(value)
    elif kind in ("value", "collection", "object"):
        entry["repr"] = safe_repr(value, 300)
        if kind == "collection":
            try:
                entry["len"] = len(value)
            except TypeError:
                pass
    return entry


def bbox_size(bb_result):
    """Size of an orca.host.BoundingBox as [x, y, z] (mm), or None."""
    bb = bb_result
    try:
        size = getattr(bb, "size", None)
        size = size() if callable(size) else size
        return [round(float(v), 2) for v in list(size)[:3]]
    except Exception:
        return None


def preset_info(preset):
    info = {"name": plain(call_attr(preset, "name"))}
    for flag in ("is_system", "is_user", "is_default", "is_dirty", "is_external", "is_project_embedded",
                 "is_compatible"):
        value = plain(call_attr(preset, flag))
        if value is not None:
            info[flag] = value
    return info


def live_state(config_keys):
    host = orca.host
    state = {"t": time.time()}

    plater = None
    try:
        plater = host.plater()
    except Exception as exc:
        state["plater_error"] = f"{type(exc).__name__}: {exc}"
    state["project"] = {
        "project_path": call_attr(plater, "project_path"),
        "is_project_dirty": call_attr(plater, "is_project_dirty"),
        "is_presets_dirty": call_attr(plater, "is_presets_dirty"),
    }

    model = None
    try:
        model = host.model()
    except Exception as exc:
        state["model_error"] = f"{type(exc).__name__}: {exc}"
    state["model"] = {name: call_attr(model, name) for name in
                      ("current_plate_index", "object_count", "material_count", "max_z", "designer", "design_id",
                       "is_mm_painted", "is_seam_painted", "is_fdm_support_painted", "is_fuzzy_skin_painted")}
    try:
        state["model"]["size_mm"] = {"value": bbox_size(model.bounding_box())}
    except Exception as exc:
        state["model"]["size_mm"] = {"error": f"{type(exc).__name__}: {exc}"}

    objects = []
    if model is not None:
        try:
            for i, obj in enumerate(list(model.objects())[:300]):
                row = {"index": i, "name": plain(call_attr(obj, "name"))}
                inp = plain(call_attr(obj, "input_file"))
                row["file"] = Path(str(inp)).name if inp else ""
                for name in ("instance_count", "volume_count", "parts_count", "facets_count",
                             "mesh_errors_count", "printable", "is_multiparts", "is_cut"):
                    row[name] = plain(call_attr(obj, name))
                try:
                    row["size_mm"] = bbox_size(obj.bounding_box())
                except Exception:
                    row["size_mm"] = None
                objects.append(row)
        except Exception as exc:
            state["objects_error"] = f"{type(exc).__name__}: {exc}"
    state["objects"] = objects

    presets, config = {}, {}
    try:
        pb = host.preset_bundle()
        for label, method in (("Printer", "current_printer_preset"), ("Process", "current_process_preset"),
                              ("Print", "current_print_preset")):
            fn = getattr(pb, method, None)
            if callable(fn):
                try:
                    presets[label] = preset_info(fn())
                except Exception as exc:
                    presets[label] = {"name": f"<error: {exc}>"}
        names = plain(call_attr(pb, "current_filament_preset_names"))
        if names:
            presets["Filaments"] = {"name": ", ".join(map(str, names))}
        for key in config_keys[:60]:
            config[key] = attempt(pb.full_config_value, key)
        state["config_key_count"] = len(plain(call_attr(pb, "full_config_keys")) or [])
    except Exception as exc:
        state["preset_error"] = f"{type(exc).__name__}: {exc}"
    state["presets"] = presets
    state["config"] = config
    state["selected_printer"] = call_attr(host, "selected_printer")
    return state


def config_search(text, limit=200):
    """All config keys matching text (in the key name), with their current values."""
    pb = orca.host.preset_bundle()
    keys = list(pb.full_config_keys())
    q = (text or "").strip().lower()
    hits = [k for k in sorted(keys) if q in k.lower()] if q else sorted(keys)
    return {"total": len(keys), "matched": len(hits),
            "rows": [[k, plain(attempt(pb.full_config_value, k))] for k in hits[:limit]]}


def log_tail(mode="audit", query="", max_lines=500):
    data = orca_data_dir()
    if data is None:
        return {"folder": None, "lines": [], "file": None, "error": "OrcaSlicer's data folder was not found."}
    folder = data / "log"
    result = {"folder": str(folder), "lines": [], "file": None}
    try:
        files = sorted((p for p in folder.iterdir() if p.name.startswith("debug_") and ".log" in p.name
                        and not p.name.endswith(".enc")), key=lambda p: p.stat().st_mtime, reverse=True)
    except PermissionError:
        result["error"] = ("OrcaSlicer blocked reading its log folder. Allow it when Orca asks, or turn on "
                           "Full access for this plugin (Plugins → Orca Mega Debugger → Permissions).")
        return result
    except OSError as exc:
        result["error"] = f"Could not open the log folder: {exc}"
        return result
    if not files:
        result["error"] = "No OrcaSlicer debug log found."
        return result
    log = files[0]
    result["file"] = log.name
    try:
        with open(log, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 600_000))
            text = fh.read().decode("utf-8", "replace")
    except PermissionError:
        result["error"] = "OrcaSlicer blocked reading the log file (it protects some of its own paths)."
        return result
    lines = text.splitlines()[1:] if size > 600_000 else text.splitlines()
    q = (query or "").lower()

    def keep(line):
        low = line.lower()
        if mode == "audit" and "[audit]" not in low:
            return False
        if mode == "errors" and not ("[error]" in low or "[warning]" in low or "fatal" in low):
            return False
        if mode == "plugins" and "plugin" not in low and "python" not in low:
            return False
        return not q or q in low

    picked = [ln[:2000] for ln in lines if keep(ln)]
    result["lines"] = picked[-max_lines:]
    result["matched"] = len(picked)
    return result


def redact(text):
    """Make a report safe to post publicly: the user's home folder becomes "~"."""
    home = str(Path.home())
    for variant in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        if variant and len(variant) > 3:
            text = re.sub(re.escape(variant), "~", text, flags=re.IGNORECASE)
    return text


def build_report(config_keys):
    ov = overview()
    lines = [f"# OrcaSlicer plugin debug report", "",
             f"Generated {time.strftime('%Y-%m-%d %H:%M:%S')} by Orca Mega Debugger v{VERSION}.", "",
             "## Environment", "",
             "| | |", "| :--- | :--- |"]
    info = ov["orca"]["app_info"].get("value")
    if isinstance(info, dict):
        orca_line = f"{info.get('version', '?')} (build {info.get('build', '?')}, {info.get('mode', '?')} mode)"
        language = info.get("language", "?")
    else:
        orca_line, language = safe_repr(ov["orca"]["app_info"].get("error"), 300), "?"
    gl = ov["orca"]["gl_info"].get("value")
    gpu = f"{gl.get('renderer', '?')} (OpenGL {gl.get('version', '?')})" if isinstance(gl, dict) else "?"
    lines += [f"| OrcaSlicer | `{orca_line}` |",
              f"| Language | `{language}` |",
              f"| GPU | `{gpu}` |",
              f"| Python | `{ov['python']['version'].splitlines()[0]}` |",
              f"| Platform | `{ov['python']['platform']}` |", ""]
    lines += ["## Loaded plugins", "", "| Plugin | Version | Capabilities |", "| :--- | :--- | :--- |"]
    for p in ov["plugins"]:
        caps = ", ".join(f"{c['type']} ({c['class']})" for c in p["capabilities"]) or "-"
        lines.append(f"| {p['plugin']} | {p['version'] or '-'} | {caps} |")
    lines += ["", "## Runtime API", "",
              f"- Lifecycle events: {', '.join(ov['orca']['lifecycle_events']) or 'none found'}",
              f"- Pipeline steps: {', '.join(ov['orca']['pipeline_steps']) or 'none found'}", ""]
    try:
        st = live_state(config_keys)
        lines += ["## Current state", "", f"- Project: `{plain(st['project']['project_path']) or '(unsaved)'}`",
                  f"- Objects on plate: {len(st['objects'])}",
                  "- Presets: " + ", ".join(f"{k} = `{v.get('name')}`" for k, v in st["presets"].items()),
                  ""]
    except Exception as exc:
        lines += ["## Current state", "", f"Unavailable: {exc}", ""]
    errs = ERRORS.since(0, 20)
    lines += ["## Recent errors", ""] + ([f"- **{e.get('plugin') or '?'}** ({e['source']}): `{e['error']}`"
                                         for e in errs] or ["None captured."]) + [""]
    if errs:
        lines += ["Last traceback:", "", "```", errs[-1]["traceback"].strip()[-3000:], "```", ""]
    evs = EVENTS.since(0, 25)
    lines += ["## Recent lifecycle events", ""] + ([f"- {time.strftime('%H:%M:%S', time.localtime(e['t']))} "
                                                    f"`{e['event']}`" for e in evs] or ["None recorded."]) + [""]
    steps = PIPELINE.since(0, 25)
    if steps:
        lines += ["## Pipeline probe", ""] + [f"- `{s['step']}` ({s.get('gcode_size', '-')} bytes)" for s in steps]
    text = redact("\n".join(lines) + "\n")
    saved = None
    try:
        folder = storage_dir() / "reports" if storage_dir(create=False) is not None else None
        if folder is None:
            raise OSError("no plugin storage")
        folder.mkdir(parents=True, exist_ok=True)
        saved = folder / f"mega-debugger-report-{time.strftime('%Y%m%d-%H%M%S')}.md"
        saved.write_text(text, encoding="utf-8")
    except Exception:
        saved = None
    return {"markdown": text, "saved": str(saved) if saved else None}


# ------------------------------------------------------------------
# Message handling
# ------------------------------------------------------------------

def _load_config(page):
    try:
        cfg = json.loads(page.get_config() or "{}")
        return cfg if isinstance(cfg, dict) else {}
    except Exception:
        return {}


def _save_config(page, cfg):
    try:
        page.save_config(json.dumps(cfg))
    except Exception:
        pass


def handle(page, data):
    if isinstance(data, (str, bytes)):  # Orca declares on_message(str); accept JSON text too
        try:
            data = json.loads(data)
        except ValueError:
            return
    if not isinstance(data, dict):
        return
    action = data.get("action")
    req = data.get("req")
    cfg = _load_config(page)

    def reply(kind, payload):
        msg = {"type": kind, "req": req}
        msg.update(payload)
        page.post_message(jsonable(msg))

    try:
        if action == "ready":
            PROBE_KEYS[:] = cfg.get("probe_keys") or DEFAULT_PROBE_KEYS
            reply("config", {"config_keys": cfg.get("config_keys") or DEFAULT_CONFIG_KEYS,
                             "probe_keys": PROBE_KEYS, "version": VERSION})
            reply("overview", overview())
        elif action == "overview":
            reply("overview", overview())
        elif action == "explore":
            reply("explore", {"node": explore(list(data.get("path") or ["orca"]), bool(data.get("private")))})
        elif action == "full_doc":
            reply("full_doc", {"doc": full_doc(list(data.get("path") or ["orca"]))})
        elif action == "export_api_docs":
            reply("export_api_docs", export_api_docs())
        elif action == "state":
            keys = [k.strip() for k in (data.get("keys") or []) if str(k).strip()]
            if keys:
                cfg["config_keys"] = keys
                _save_config(page, cfg)
            reply("state", live_state(keys or cfg.get("config_keys") or DEFAULT_CONFIG_KEYS))
        elif action == "config_search":
            reply("config_search", config_search(str(data.get("q") or "")))
        elif action == "poll":
            since = data.get("since") or {}
            reply("poll", {"events": EVENTS.since(int(since.get("events", 0))),
                           "pipeline": PIPELINE.since(int(since.get("pipeline", 0))),
                           "errors": ERRORS.since(int(since.get("errors", 0))),
                           "event_counts": dict(EVENT_COUNTS)})
        elif action == "clear":
            for name in data.get("what") or []:
                {"events": EVENTS, "pipeline": PIPELINE, "errors": ERRORS}[name].clear()
                if name == "events":
                    EVENT_COUNTS.clear()
            reply("cleared", {"what": data.get("what")})
        elif action == "probe_keys":
            PROBE_KEYS[:] = [k.strip() for k in (data.get("keys") or []) if str(k).strip()][:30]
            cfg["probe_keys"] = PROBE_KEYS
            _save_config(page, cfg)
            reply("probe_keys", {"probe_keys": PROBE_KEYS})
        elif action == "log":
            reply("log", log_tail(data.get("mode") or "audit", data.get("query") or ""))
        elif action == "ping":
            reply("pong", {"t": data.get("t"), "bytes": len(str(data.get("pad") or ""))})
        elif action == "report":
            reply("report", build_report(cfg.get("config_keys") or DEFAULT_CONFIG_KEYS))
        else:
            reply("error", {"error": f"Unknown action {action!r}"})
    except Exception as exc:
        reply("error", {"action": action, "error": f"{type(exc).__name__}: {exc}",
                        "traceback": traceback.format_exc()[-6000:]})


# ------------------------------------------------------------------
# Page UI
# ------------------------------------------------------------------

PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orca Mega Debugger</title>
<style>
:root{
  /* colours come from the shared theme block (_shared/theme.css) at the end of this style */
  --bg: var(--rl-field); --panel:var(--rl-panel); --card:var(--rl-card); --card2:var(--rl-card2);
  --border: var(--rl-border); --fg: var(--rl-fg); --muted: var(--rl-muted);
  --accent:var(--rl-accent); --accent-hi:var(--rl-accent-text); --accent-soft:var(--rl-accent-soft);
  --danger:var(--rl-danger); --warn:var(--rl-warn); --ok:var(--rl-ok); --mono: ui-monospace,"Cascadia Mono",Consolas,monospace;
  --md-err-text:#ff8a80; --md-line:color-mix(in srgb,var(--rl-fg) 6%,transparent);
  --k-module:#c4b5fd; --k-class:#fbbf24; --k-callable:#60a5fa; --k-object:#5eead4; --k-value:#a3e635; --k-collection:#f472b6;
}
:root[data-orca-theme="light"]{
  --md-err-text:#b42318;
  --k-module:#6d28d9; --k-class:#a15c00; --k-callable:#1d4ed8; --k-object:#0f766e; --k-value:#4d7c0f; --k-collection:#be185d;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);font:13px/1.45 var(--rl-font)}
/* "html" makes these win over Orca's own plugin defaults (button{color:white}), which can load after this
   sheet and left white words on white buttons in light mode. Classes like .btn.primary still win over these. */
html button,html input,html select,html textarea{font:inherit;color:inherit}
button{cursor:pointer}
.app{display:flex;flex-direction:column;height:100vh;overflow:hidden}
.top{display:flex;align-items:center;gap:12px;padding:9px 16px;background:var(--panel);border-bottom:1px solid var(--border)}
.brand{display:flex;align-items:center;gap:9px;font-weight:700;font-size:14.5px}
.brand small{color:var(--muted);font-weight:500}
.spacer{flex:1}
.pill{font-size:11.5px;color:var(--muted);border:1px solid var(--border);border-radius:999px;padding:3px 10px;display:flex;gap:6px;align-items:center}
.dot{width:8px;height:8px;border-radius:50%;background:var(--muted)}
.dot.ok{background:var(--ok)}.dot.bad{background:var(--danger)}.dot.warn{background:var(--warn)}
.body{display:flex;flex:1;min-height:0}
nav{width:190px;flex-shrink:0;background:var(--panel);border-right:1px solid var(--border);padding:10px 8px;overflow:auto}
nav button{display:flex;align-items:center;gap:9px;width:100%;text-align:left;background:transparent;border:0;border-radius:7px;padding:8px 10px;color:var(--fg)}
nav button:hover{background:var(--card)}
nav button.on{background:var(--accent-soft);color:var(--accent-hi);font-weight:600}
nav .n{margin-left:auto;font-size:11px;color:var(--muted);background:var(--card);border-radius:999px;padding:0 7px;min-width:20px;text-align:center}
nav .n.hot{background:var(--danger);color:#fff}
nav .sep{height:1px;background:var(--border);margin:8px 6px}
main{flex:1;overflow:auto;padding:16px 20px 40px;min-width:0}
section{display:none}section.on{display:block}
h2{margin:0 0 4px;font-size:17px}
.sub{color:var(--muted);margin:0 0 14px}
.bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
.btn{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:5px 12px;font-weight:600}
.btn:hover{border-color:var(--accent)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn.small{padding:2px 8px;font-size:11.5px}
.inp{background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:5px 10px;outline:none;min-width:0}
.inp:focus{border-color:var(--accent)}
label.chk{display:flex;gap:6px;align-items:center;color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 14px;min-width:0;overflow:hidden}
.card h3{margin:0 0 8px;font-size:13px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)}
table{width:100%;border-collapse:collapse;table-layout:fixed}
td,th{text-align:left;padding:4px 8px 4px 0;vertical-align:top;border-bottom:1px solid var(--md-line);overflow-wrap:anywhere;word-break:break-word}
th{color:var(--muted);font-weight:600;font-size:12px}
td.k{color:var(--muted);width:38%}
.mono,code,pre{font-family:var(--mono);font-size:12px}
pre{margin:0;white-space:pre-wrap;word-break:break-word}
.chips{display:flex;flex-wrap:wrap;gap:5px}
.chip{background:var(--card2);border:1px solid var(--border);border-radius:6px;padding:1px 7px;font-family:var(--mono);font-size:11.5px}
.chip.ok{border-color:var(--accent);color:var(--accent-hi)}.chip.no{opacity:.45}
.muted{color:var(--muted)}.err{color:var(--danger)}.warnc{color:var(--warn)}
.tree .row{display:flex;gap:8px;align-items:baseline;padding:3px 6px;border-radius:6px;font-family:var(--mono);font-size:12px;min-width:0}
.tree .row:hover{background:var(--card)}
.tree .tg{width:14px;color:var(--muted);cursor:pointer;flex-shrink:0;user-select:none}
.tree .nm{color:var(--fg);white-space:nowrap}
.tree .kd{font-size:10.5px;border-radius:4px;padding:0 5px;background:var(--card2);color:var(--muted);flex-shrink:0;font-family:system-ui}
.kd.module{color:var(--k-module)}.kd.class{color:var(--k-class)}.kd.callable{color:var(--k-callable)}.kd.object{color:var(--k-object)}.kd.value{color:var(--k-value)}.kd.collection{color:var(--k-collection)}.kd.error{color:var(--danger)}
.tree .ds{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;flex:1}
.tree .kids{margin-left:18px;border-left:1px dashed var(--rl-border);padding-left:4px}
.feed{display:flex;flex-direction:column;gap:6px}
.item{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:7px 10px}
.item .hd{display:flex;gap:10px;align-items:baseline;cursor:pointer}
.item .tm{color:var(--muted);font-family:var(--mono);font-size:11.5px}
.item .bd{display:none;margin-top:6px}
.item.open .bd{display:block}
.tag{font-size:11px;font-weight:700;border-radius:4px;padding:0 6px;background:var(--accent-soft);color:var(--accent-hi)}
.tag.stderr,.tag.err{background:color-mix(in srgb,var(--rl-danger) 16%,transparent);color:var(--md-err-text)}
.lines{background:var(--rl-well);border:1px solid var(--border);border-radius:8px;padding:8px 10px;max-height:62vh;overflow:auto}
.lines div{font-family:var(--mono);font-size:11.5px;white-space:pre-wrap;word-break:break-all;padding:1px 0;border-bottom:1px solid var(--md-line)}
.lines .audit{color:var(--warn)}.lines .error{color:var(--md-err-text)}
textarea.code{width:100%;min-height:120px;background:var(--rl-well);border:1px solid var(--border);border-radius:8px;padding:10px;font-family:var(--mono);font-size:12.5px;outline:none;resize:vertical}
textarea.code:focus{border-color:var(--accent)}
.note{background:var(--accent-soft);border:1px solid color-mix(in srgb,var(--rl-accent) 40%,transparent);border-radius:8px;padding:9px 12px;margin-bottom:12px}
.note.warn{background:color-mix(in srgb,var(--rl-warn) 10%,transparent);border-color:color-mix(in srgb,var(--rl-warn) 40%,transparent)}
ol.steps{margin:4px 0 0;padding-left:20px}
.toast{position:fixed;right:16px;bottom:16px;background:var(--card2);border:1px solid var(--border);border-left:4px solid var(--accent);border-radius:8px;padding:9px 14px;opacity:0;transition:opacity .2s;pointer-events:none;max-width:420px}
.toast.show{opacity:1}.toast.err{border-left-color:var(--danger)}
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

/* ---- 3D RoyaL Lab look: start (left out for a page that has the comment rl: no-look) ---- */
html,body{font-family:var(--rl-font);background:radial-gradient(1100px 460px at 50% -220px,var(--rl-halo) 0%,var(--rl-canvas) 62%) fixed !important;color:var(--rl-fg);}
.topbar,.top{background:linear-gradient(180deg,var(--rl-sheen),transparent),var(--rl-panel) !important;border-bottom:1px solid transparent !important;
  border-image:linear-gradient(90deg,transparent,var(--rl-accent) 30%,var(--rl-accent-2) 70%,transparent) 1 !important;box-shadow:0 6px 24px var(--rl-shadow);}
.brand{font-size:16px !important;letter-spacing:.2px;}
.brand svg{color:var(--rl-accent);}
.brand .bt{background:var(--rl-grad-text);-webkit-background-clip:text;background-clip:text;color:transparent;font-weight:800;}
.unoff{font-size:10.5px;color:var(--rl-muted);border:1px solid var(--rl-border);border-radius:999px;padding:2px 8px;font-weight:600;}
.card,.panel,.modal,.lib-card,.model-card,.grid-card,section{border-radius:12px !important;}
.card:hover,.model-card:hover,.lib-card:hover{border-color:var(--rl-accent) !important;box-shadow:0 8px 22px var(--rl-shadow),0 0 0 1px var(--rl-accent-glow);}
.btn-primary,.primary-btn,.btn.primary,.search-wrap button{background:var(--rl-grad) !important;color:var(--rl-on-accent) !important;border:0 !important;box-shadow:0 4px 14px var(--rl-accent-glow);}
.btn-primary:hover,.primary-btn:hover,.btn.primary:hover{transform:translateY(-1px);filter:brightness(1.08);}
input:focus,select:focus,textarea:focus,.search:focus-within,.search-wrap:focus-within{box-shadow:0 0 0 3px var(--rl-accent-glow) !important;border-color:var(--rl-accent) !important;}
nav button.on,nav button.active,.cat-tab.on,.cat-tab.active,.tab.on,.tab.active{background:linear-gradient(90deg,var(--rl-accent-soft),transparent) !important;box-shadow:inset 3px 0 0 var(--rl-accent);}
.pill.on,.chip.on,.pill.active{background:var(--rl-grad) !important;color:var(--rl-on-accent) !important;border-color:transparent !important;}
/* ---- 3D RoyaL Lab look: end ---- */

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
</style>
</head>
<body>
<div class="app">
  <div class="top">
    <div class="brand"><svg width="22" height="22" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><ellipse cx="512" cy="620" rx="150" ry="200" fill="#19b3a3"/><circle cx="512" cy="380" r="92" fill="#7ff0dc"/><path d="M370 520H250M654 520H774M370 620H232M654 620H792M370 720H250M654 720H774M440 300L380 220M584 300L644 220" stroke="#19b3a3" stroke-width="62" stroke-linecap="round"/></svg><span class="bt">Orca Mega Debugger</span><small id="ver"></small></div>
    <div class="spacer"></div>
    <span id="rlMoreBox"></span>
    <div class="pill" title="Round trip page → Python → page"><span class="dot" id="pingDot"></span><span id="pingTxt">bridge</span></div>
  </div>
  <div class="body">
    <nav id="nav">
      <button data-tab="overview" class="on">🧭 Overview</button>
      <button data-tab="explorer">🔎 API Explorer</button>
      <button data-tab="state">📋 Live State</button>
      <div class="sep"></div>
      <button data-tab="events">⚡ Events <span class="n" id="nEvents">0</span></button>
      <button data-tab="pipeline">🧪 Pipeline Probe <span class="n" id="nPipe">0</span></button>
      <button data-tab="log">🗂️ Orca Log</button>
      <div class="sep"></div>
      <button data-tab="bridge">📡 Bridge Test</button>
      <button data-tab="report">📝 Report</button>
    </nav>
    <main>
      <section id="overview" class="on">
        <h2>Overview</h2><p class="sub">What this OrcaSlicer exposes to plugins, and which plugins are loaded right now.</p>
        <div class="bar"><button class="btn" id="ovRefresh">Refresh</button><button class="btn" id="ovCopy">Copy as JSON</button></div>
        <div class="grid" id="ovGrid"></div>
      </section>

      <section id="explorer">
        <h2>API Explorer</h2><p class="sub">Browse the live <code>orca</code> module. Expand to look inside; <b>Call</b> calls a function with no arguments, e.g. getters like <code>plater()</code>.</p>
        <div class="bar">
          <input class="inp" id="exFilter" placeholder="Filter loaded names…" style="width:240px">
          <label class="chk"><input type="checkbox" id="exPrivate"> show _private</label>
          <button class="btn" id="exReload">Reload</button>
          <button class="btn" id="exExport" title="Saves the full documentation of every orca module and class to a Markdown file">📄 Export API docs</button>
          <span class="muted mono" id="exPath"></span>
        </div>
        <div class="bar" id="exJumps"><span class="muted">Jump to:</span></div>
        <div id="exDoc" style="display:none;border:1px solid var(--rl-border-strong);border-radius:8px;padding:10px;margin:6px 0;max-height:320px;overflow:auto;">
          <div style="display:flex;justify-content:space-between;align-items:center;"><b class="mono" id="exDocTitle"></b><button class="btn small" id="exDocClose">✕</button></div>
          <pre class="mono" id="exDocBody" style="white-space:pre-wrap;margin:6px 0 0;"></pre>
        </div>
        <div class="tree" id="exTree"></div>
      </section>

      <section id="state">
        <h2>Live State</h2><p class="sub">The current project, plate, objects and presets, read through the plugin API.</p>
        <div class="bar">
          <button class="btn primary" id="stRefresh">Refresh</button>
          <label class="chk"><input type="checkbox" id="stAuto"> auto-refresh every 2 s</label>
          <input class="inp" id="stKeys" style="flex:1;min-width:240px" title="Config keys to read (comma separated)">
          <button class="btn" id="stKeysSave">Read keys</button>
        </div>
        <div class="grid" id="stGrid"></div>
        <div class="card" style="margin-top:12px"><h3>Search every config key</h3>
          <div class="bar"><input class="inp" id="cfQuery" placeholder="e.g. retraction, temperature, speed…" style="width:300px"><button class="btn" id="cfGo">Search</button><span class="muted" id="cfCount"></span></div>
          <p class="muted" style="margin:0 0 8px">Click a key to add it to the watched list above.</p>
          <table id="cfTable"></table></div>
      </section>

      <section id="events">
        <h2>Lifecycle Events</h2><p class="sub">Every <code>orca.LifecycleEvent</code> OrcaSlicer sends to plugins, with the context it carries. Click an event to see its context.</p>
        <div class="bar">
          <button class="btn" id="evPause">Pause</button><button class="btn" id="evClear">Clear</button>
          <input class="inp" id="evFilter" placeholder="Filter events…" style="width:220px">
        </div>
        <div class="card" style="margin-bottom:12px"><h3>Known events (count)</h3><div class="chips" id="evKnown"></div></div>
        <div class="feed" id="evFeed"></div>
      </section>

      <section id="pipeline">
        <h2>Pipeline Probe</h2><p class="sub">Records every slicing-pipeline step OrcaSlicer runs and what it hands a pipeline plugin. Each step is shown with the context OrcaSlicer passes in.</p>
        <div class="note"><b>Turn it on for a process:</b>
          <ol class="steps"><li>Process settings → <b>Others</b> → Slicing Pipeline → <b>Add plugin</b>.</li>
          <li>Choose <b>Mega Debugger Pipeline Probe</b>.</li><li>Slice and export. Each step shows up below.</li></ol></div>
        <div class="bar">
          <span class="muted">Config keys to sample in each step:</span>
          <input class="inp" id="pkKeys" style="flex:1;min-width:220px"><button class="btn" id="pkSave">Save</button>
          <button class="btn" id="pkClear">Clear</button>
        </div>
        <div class="feed" id="pkFeed"></div>
      </section>

      <section id="log">
        <h2>Orca Log</h2><p class="sub">OrcaSlicer's own debug log. <b>Permission blocks</b> (<code>[AUDIT] block path=…</code>) show exactly which file or folder the sandbox refused, and to which plugin.</p>
        <div class="bar">
          <select class="inp" id="lgMode"><option value="audit">Permission blocks</option><option value="errors">Errors &amp; warnings</option><option value="plugins">Plugin lines (errors from any plugin)</option><option value="all">Everything</option></select>
          <input class="inp" id="lgQuery" placeholder="Search…" style="width:220px">
          <button class="btn primary" id="lgRefresh">Refresh</button>
          <span class="muted mono" id="lgFile"></span>
        </div>
        <div class="lines" id="lgLines"><div class="muted">Press Refresh to read OrcaSlicer's log.</div></div>
      </section>

      <section id="bridge">
        <h2>Bridge Test</h2><p class="sub">Times the page ⇄ Python message bridge (<code>orca.postMessage</code> / <code>post_message</code>), with growing payloads.</p>
        <div class="bar"><button class="btn primary" id="brRun">Run test</button></div>
        <div class="card"><table id="brTable"><tr><th>Payload</th><th>Round trip</th></tr></table></div>
      </section>

      <section id="report">
        <h2>Report</h2><p class="sub">One Markdown report with the environment, loaded plugins, recent errors, events and pipeline steps, ready to paste into a bug report. A copy is also saved in the plugin's storage folder.</p>
        <div class="bar"><button class="btn primary" id="rpMake">Generate report</button><button class="btn" id="rpCopy">Copy</button><span class="muted mono" id="rpSaved"></span></div>
        <textarea class="code" id="rpText" style="min-height:420px" spellcheck="false"></textarea>
      </section>
    </main>
  </div>
</div>
<div class="toast" id="toast"></div>

<script>
"use strict";
const $=id=>document.getElementById(id);
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
let reqN=0; const waits=new Map();
function send(o){ try{ orca.postMessage(o); }catch(e){ console.error(e); } }
function call(action,extra){ const req=++reqN; return new Promise(res=>{ waits.set(req,res); send(Object.assign({action,req},extra||{})); }); }
let toastT=0; function toast(t,err){const x=$("toast");x.textContent=t;x.className="toast show"+(err?" err":"");clearTimeout(toastT);toastT=setTimeout(()=>x.className="toast",err?6000:2500);}
function fmtT(t){const d=new Date(t*1000);return d.toLocaleTimeString([], {hour12:false})+"."+String(d.getMilliseconds()).padStart(3,"0");}
function jsonPre(o){return el("pre",null,JSON.stringify(o,null,2));}
async function copyText(t){ try{ await navigator.clipboard.writeText(t); toast("Copied."); }catch(e){ const ta=el("textarea");ta.value=t;document.body.append(ta);ta.select();try{document.execCommand("copy");toast("Copied.");}catch(_){toast("Copy failed: select and press Ctrl+C.",true);}ta.remove(); } }

/* ---------- tabs ---------- */
let tab="overview";
document.querySelectorAll("#nav button").forEach(b=>b.onclick=()=>{ tab=b.dataset.tab;
  document.querySelectorAll("#nav button").forEach(x=>x.classList.toggle("on",x===b));
  document.querySelectorAll("main section").forEach(s=>s.classList.toggle("on",s.id===tab));
  if(tab==="explorer" && !$("exTree").childElementCount) loadRoot();
  if(tab==="state") refreshState();
});

/* ---------- messages ---------- */
orca.onMessage(m=>{
  if(!m||!m.type) return;
  if(m.req && waits.has(m.req)){ const r=waits.get(m.req); waits.delete(m.req); r(m); }
  if(m.type==="error" && !m.req) toast(m.error,true);
  if(m.type==="config") applyConfig(m);
  if(m.type==="overview" && !m.req) renderOverview(m);
});
function applyConfig(m){ $("ver").textContent="v"+m.version; $("stKeys").value=(m.config_keys||[]).join(", "); $("pkKeys").value=(m.probe_keys||[]).join(", "); }
function check(m){ if(m.type==="error"){ toast(m.error,true); console.error(m.traceback); return false;} return true; }

/* ---------- overview ---------- */
let lastOverview=null;
function kvTable(rows){ const t=el("table"); for(const [k,v] of rows){ const tr=el("tr"); tr.append(el("td","k",k)); const td=el("td","mono"); if(v instanceof Node) td.append(v); else td.textContent=(v==null?"-":String(v)); tr.append(td); t.append(tr);} return t; }
function card(title, body){ const c=el("div","card"); c.append(el("h3",null,title)); if(body) c.append(body); return c; }
function chips(list, cls){ const d=el("div","chips"); (list||[]).forEach(x=>d.append(el("span","chip "+(cls||""),x))); if(!(list||[]).length) d.append(el("span","muted","none found")); return d; }
function val(r){ return r==null?"-":(r.missing?"n/a":(r.error?("⚠ "+r.error):(typeof r.value==="object"?JSON.stringify(r.value):String(r.value)))); }
function renderOverview(m){
  lastOverview=m; const g=$("ovGrid"); g.textContent="";
  const o=m.orca, p=m.python;
  const ai=(o.app_info&&o.app_info.value&&typeof o.app_info.value==="object")?o.app_info.value:null;
  g.append(card("OrcaSlicer", ai?kvTable(Object.entries(ai).concat([["data folder", o.data_folder],["plugin storage", val(o.plugin_storage)]])):kvTable([["App info", val(o.app_info)],["Data folder", o.data_folder]])));
  g.append(card("Python", kvTable([["Version", p.version.split("\n")[0]],["Platform", p.platform],["Executable", p.executable],["Modules loaded", p.modules_loaded]])));
  const gl=(o.gl_info&&typeof o.gl_info.value==="object")?o.gl_info.value:null;
  g.append(card("Graphics (gl_info)", gl?kvTable(Object.entries(gl)):el("div","muted",val(o.gl_info))));
  const sp=(o.selected_printer&&typeof o.selected_printer.value==="object")?o.selected_printer.value:null;
  g.append(card("Selected printer", sp?kvTable(Object.entries(sp)):el("div","muted",val(o.selected_printer))));
  const ct=el("table"); ct.append(Object.assign(el("tr"),{innerHTML:"<th>orca.PluginType</th><th>Python base class</th>"}));
  o.capability_types.forEach(c=>{ const tr=el("tr"); tr.append(el("td",null,(c.available?"✅ ":"▫️ ")+c.type), el("td","mono "+(c.available?"":"muted"),c.path)); ct.append(tr); });
  g.append(card("Plugin types", ct));
  g.append(card("Notification levels (orca.host.ui)", chips(o.notification_levels)));
  g.append(card("Lifecycle events ("+o.lifecycle_events.length+")", chips(o.lifecycle_events)));
  g.append(card("Pipeline steps ("+o.pipeline_steps.length+")", chips(o.pipeline_steps)));
  const pt=el("table"); pt.append(Object.assign(el("tr"),{innerHTML:"<th>Plugin</th><th>Version</th><th>Capabilities</th>"}));
  m.plugins.forEach(x=>{ const tr=el("tr"); const a=el("td",null,x.plugin); a.title=x.file+"\n"+(x.title||""); tr.append(a, el("td","mono",x.version||"-"), el("td",null,x.capabilities.map(c=>c.type+" · "+c.class).join(", ")||"-")); pt.append(tr); });
  const pc=card("Loaded plugins ("+m.plugins.length+")", pt); pc.style.gridColumn="1/-1"; g.append(pc);
  const tt=el("div","chips"); m.threads.forEach(t=>{const s=el("span","chip",t.name+(t.daemon?" ·d":"")); tt.append(s);});
  g.append(card("Threads ("+m.threads.length+")", tt));
  g.append(card("Python path", el("pre",null,p.path.join("\n"))));
}
$("ovRefresh").onclick=async()=>{ const m=await call("overview"); if(check(m)) renderOverview(m); };
$("ovCopy").onclick=()=>lastOverview&&copyText(JSON.stringify(lastOverview,null,2));

/* ---------- explorer ---------- */
function loadRoot(){ $("exTree").textContent=""; expandInto($("exTree"), ["orca"], true); }
async function showDoc(path){
  const m=await call("full_doc",{path}); if(!check(m)) return;
  const d=m.doc; $("exDocTitle").textContent=d.expr+"  ·  "+d.type;
  $("exDocBody").textContent=[d.sig, d.doc].filter(Boolean).join("\n\n")
    + (d.members.length ? "\n\n" + d.members.map(x=>"• "+x.name+(x.sig?"  "+x.sig:"")+(x.doc?"\n    "+x.doc.replace(/\n/g,"\n    "):"")).join("\n") : "");
  $("exDoc").style.display="";
}
[["Printer agents",["orca","printer_agent"]],["PrinterAgentBase",["orca","printer_agent","PrinterAgentBase"]],
 ["Preset editing",["orca","host","preset"]],["PresetTransaction",["orca","host","preset","PresetTransaction"]],
 ["Preset bundle",["orca","host","preset_bundle()"]]].forEach(([label,path])=>{
  const b=el("button","btn small",label); b.title=path.join(".");
  b.onclick=()=>{ $("exPath").textContent=path.join("."); showDoc(path); const box=$("exTree"); box.textContent=""; expandInto(box,path,true); };
  $("exJumps").append(b);
});
$("exDocClose").onclick=()=>{ $("exDoc").style.display="none"; };
$("exExport").onclick=async()=>{
  const m=await call("export_api_docs",{}); if(!check(m)) return;
  $("exDocTitle").textContent=m.saved?("Saved: "+m.saved):"Export (could not save a file; copied below)";
  $("exDocBody").textContent=m.markdown; $("exDoc").style.display="";
  copyText(m.markdown);
};
async function expandInto(box, path, isRoot){
  const m=await call("explore",{path, private:$("exPrivate").checked});
  if(!check(m)) return;
  const n=m.node; box.textContent="";
  if(isRoot){ $("exPath").textContent=n.expr+"  ·  "+n.type; }
  if(n.kind==="value"||!n.members.length){ box.append(el("div","muted mono","= "+n.repr)); return; }
  n.members.forEach(mem=>box.append(memberRow(path, mem)));
  if(n.truncated) box.append(el("div","muted","… more members not shown"));
  applyFilter();
}
function memberRow(parent, mem){
  const wrap=el("div"); const row=el("div","row"); row.dataset.name=mem.name.toLowerCase();
  const expandable=["module","class","object","collection"].includes(mem.kind);
  const tg=el("span","tg",expandable?"▸":""); const nm=el("span","nm",mem.name);
  const kd=el("span","kd "+mem.kind,mem.kind==="callable"?"fn":mem.kind);
  const ds=el("span","ds",(mem.sig?mem.sig+"  ":"")+(mem.repr!=null?"= "+mem.repr:"")+(mem.doc&&!mem.sig?mem.doc:"")+(mem.len!=null?"  ("+mem.len+" items)":""));
  ds.title=[mem.type, mem.sig, mem.doc, mem.repr].filter(Boolean).join("\n");
  row.append(tg,nm,kd,ds);
  const kids=el("div","kids"); kids.style.display="none";
  const path=parent.concat([mem.name]);
  if(expandable){ tg.onclick=nm.onclick=()=>{ const open=kids.style.display!=="none"; kids.style.display=open?"none":""; tg.textContent=open?"▸":"▾"; if(!open&&!kids.childElementCount){ kids.append(el("div","muted","loading…")); expandInto(kids,path); } $("exPath").textContent=path.join(".").replace(/\.\[/g,"["); }; }
  if(mem.kind==="callable"){ const b=el("button","btn small","Call ▶"); b.title="Calls "+mem.name+"() with no arguments.";
    b.onclick=()=>{ kids.style.display=""; kids.textContent=""; kids.append(el("div","muted","calling…")); expandInto(kids, parent.concat([mem.name+"()"])); };
    row.append(b); }
  const cp=el("button","btn small","⧉"); cp.title="Copy as Python expression"; cp.onclick=()=>copyText(path.join(".").replace(/\.\[/g,"["));
  const dc=el("button","btn small","📖"); dc.title="Show the full documentation"; dc.onclick=()=>showDoc(path);
  row.append(dc, cp);
  wrap.append(row,kids); return wrap;
}
function applyFilter(){ const q=$("exFilter").value.trim().toLowerCase(); document.querySelectorAll("#exTree .row").forEach(r=>{ r.parentElement.style.display=(!q||r.dataset.name.includes(q)||r.parentElement.querySelector(".kids").textContent.toLowerCase().includes(q))?"":"none"; }); }
$("exFilter").oninput=applyFilter; $("exReload").onclick=loadRoot; $("exPrivate").onchange=loadRoot;

/* ---------- live state ---------- */
let stTimer=0;
async function refreshState(keys){
  const m=await call("state", keys?{keys}:{}); if(!check(m)) return;
  const g=$("stGrid"); g.textContent="";
  const pj=m.project||{}, md=m.model||{};
  const yes=v=>v===true?"yes":v===false?"no":v;
  g.append(card("Project (plater)", kvTable([["Project file", val(pj.project_path)||"(unsaved)"],["Unsaved changes", yes(pj.is_project_dirty&&pj.is_project_dirty.value)],["Presets edited", yes(pj.is_presets_dirty&&pj.is_presets_dirty.value)]].concat(m.plater_error?[["Plater","⚠ "+m.plater_error]]:[]))));
  const mdRows=Object.entries(md).map(([k,v])=>[k, v&&v.value!=null&&typeof v.value==="object"?JSON.stringify(v.value):(v&&v.missing?"n/a":(v&&v.error?"⚠ "+v.error:yes(v&&v.value)))]);
  if(m.model_error) mdRows.push(["model()", "⚠ "+m.model_error]);
  g.append(card("Model", kvTable(mdRows)));
  const pt=el("table"); pt.append(Object.assign(el("tr"),{innerHTML:"<th></th><th>Preset</th><th>Flags</th>"}));
  Object.entries(m.presets||{}).forEach(([k,v])=>{ const flags=Object.entries(v).filter(([f,x])=>f!=="name"&&x===true).map(([f])=>f.replace("is_","")).join(", "); const tr=el("tr"); tr.append(el("td","k",k), el("td","mono",v.name??"-"), el("td","muted",flags)); pt.append(tr); });
  g.append(card("Active presets", Object.keys(m.presets||{}).length?pt:el("div","muted",m.preset_error||"none")));
  const sp=m.selected_printer&&typeof m.selected_printer.value==="object"?m.selected_printer.value:null;
  g.append(card("Selected printer", sp?kvTable(Object.entries(sp).map(([k,v])=>[k,yes(v)])):el("div","muted",val(m.selected_printer))));
  const ct=el("table"); ct.append(Object.assign(el("tr"),{innerHTML:"<th>Key</th><th>Value</th>"}));
  Object.entries(m.config||{}).forEach(([k,v])=>{ const tr=el("tr"); tr.append(el("td","k mono",k), el("td","mono "+(v.error?"err":""), val(v))); ct.append(tr); });
  const cc=card("Watched config values ("+(m.config_key_count||"?")+" keys exist; search them all below)", ct); cc.style.gridColumn="1/-1"; g.append(cc);
  const ot=el("table"); ot.append(Object.assign(el("tr"),{innerHTML:"<th>#</th><th>Name</th><th>File</th><th>Size (mm)</th><th>Inst.</th><th>Parts</th><th>Facets</th><th>Mesh errors</th><th>Printable</th>"}));
  m.objects.forEach(o=>{ const tr=el("tr"); tr.append(el("td","mono",o.index), el("td",null,o.name??"-"), el("td","muted",o.file||""), el("td","mono",o.size_mm?o.size_mm.join(" × "):"-"), el("td","mono",o.instance_count??"-"), el("td","mono",o.parts_count??o.volume_count??"-"), el("td","mono",o.facets_count??"-"), el("td","mono "+(o.mesh_errors_count?"warnc":""),o.mesh_errors_count??"-"), el("td",null,yes(o.printable)??"-")); ot.append(tr); });
  const oc=card("Objects ("+m.objects.length+")", m.objects.length?ot:el("div","muted",m.objects_error||"No objects on the plate.")); oc.style.gridColumn="1/-1"; g.append(oc);
}
async function searchConfig(){
  const m=await call("config_search",{q:$("cfQuery").value}); if(!check(m)) return;
  $("cfCount").textContent=m.matched+" of "+m.total+" keys"+(m.matched>m.rows.length?" (first "+m.rows.length+" shown)":"");
  const t=$("cfTable"); t.innerHTML="<tr><th>Key</th><th>Value</th></tr>";
  m.rows.forEach(([k,v])=>{ const tr=el("tr"); const kk=el("td","k mono",k); kk.title="Click to watch this key"; kk.style.cursor="pointer";
    kk.onclick=()=>{ const cur=$("stKeys").value.split(",").map(s=>s.trim()).filter(Boolean); if(!cur.includes(k)){cur.push(k); $("stKeys").value=cur.join(", "); refreshState(cur); toast("Watching "+k);} };
    tr.append(kk, el("td","mono",typeof v==="object"?JSON.stringify(v):String(v))); t.append(tr); });
}
$("stRefresh").onclick=()=>refreshState();
$("cfGo").onclick=searchConfig; $("cfQuery").onkeydown=e=>{ if(e.key==="Enter") searchConfig(); };
$("stKeysSave").onclick=()=>refreshState($("stKeys").value.split(",").map(s=>s.trim()).filter(Boolean));
$("stAuto").onchange=e=>{ clearInterval(stTimer); if(e.target.checked) stTimer=setInterval(()=>{ if(tab==="state") refreshState(); },2000); };

/* ---------- polling: events, pipeline, output, errors ---------- */
const since={events:0,pipeline:0}; let evPaused=false;
function feedItem(time, tagText, tagCls, title, detail){
  const it=el("div","item"); const hd=el("div","hd"); hd.append(el("span","tm",fmtT(time)), el("span","tag "+(tagCls||""),tagText), el("span",null,title||""));
  const bd=el("div","bd"); if(detail instanceof Node) bd.append(detail); else if(detail!=null) bd.append(jsonPre(detail));
  hd.onclick=()=>it.classList.toggle("open"); it.append(hd,bd); return it;
}
function prepend(box, node, max){ if(box.firstChild && box.firstChild.classList && box.firstChild.classList.contains("muted")) box.textContent=""; box.prepend(node); while(box.children.length>max) box.lastChild.remove(); }
async function poll(){
  const m=await call("poll",{since}); if(!m||m.type!=="poll") return;
  const known=$("evKnown"); known.textContent="";
  const names=new Set([...(lastOverview?lastOverview.orca.lifecycle_events:[]), ...Object.keys(m.event_counts)]);
  names.forEach(n=>{ const c=m.event_counts[n]||0; const s=el("span","chip "+(c?"ok":""),n+(c?" · "+c:"")); known.append(s); });
  $("nEvents").textContent=Object.values(m.event_counts).reduce((a,b)=>a+b,0);
  if(!evPaused){ m.events.forEach(e=>{ const f=$("evFilter").value.trim().toLowerCase(); const it=feedItem(e.t, e.event, "", "", e.ctx); if(f && !e.event.toLowerCase().includes(f)) it.style.display="none"; it.dataset.ev=e.event.toLowerCase(); prepend($("evFeed"), it, 400); }); }
  if(m.events.length) since.events=m.events[m.events.length-1].seq;
  m.pipeline.forEach(p=>{ prepend($("pkFeed"), feedItem(p.t, p.step, "", (p.gcode_size!=null?p.gcode_size+" bytes":"")+(p.ms!=null?"  ·  "+p.ms+" ms":""), {context:p.ctx, config:p.config, gcode_path:p.gcode_path, error:p.error}), 300); });
  if(m.pipeline.length){ since.pipeline=m.pipeline[m.pipeline.length-1].seq; $("nPipe").textContent=since.pipeline; }
}
setInterval(poll, 1000);
$("evPause").onclick=()=>{ evPaused=!evPaused; $("evPause").textContent=evPaused?"Resume":"Pause"; };
$("evClear").onclick=async()=>{ await call("clear",{what:["events"]}); $("evFeed").textContent=""; };
$("evFilter").oninput=()=>{ const f=$("evFilter").value.trim().toLowerCase(); document.querySelectorAll("#evFeed .item").forEach(i=>i.style.display=(!f||i.dataset.ev.includes(f))?"":"none"); };
$("pkSave").onclick=async()=>{ const m=await call("probe_keys",{keys:$("pkKeys").value.split(",")}); if(check(m)) toast("Probe keys saved."); };
$("pkClear").onclick=async()=>{ await call("clear",{what:["pipeline"]}); $("pkFeed").textContent=""; };

/* ---------- orca log ---------- */
async function refreshLog(){
  const m=await call("log",{mode:$("lgMode").value, query:$("lgQuery").value}); if(!check(m)) return;
  const box=$("lgLines"); box.textContent="";
  $("lgFile").textContent=m.file?(m.file+"  ·  "+(m.matched||0)+" matching lines"):"";
  if(m.error){ box.append(el("div","err",m.error)); return; }
  if(!m.lines.length){ box.append(el("div","muted","No matching lines.")); return; }
  m.lines.forEach(l=>{ const low=l.toLowerCase(); box.append(el("div", low.includes("[audit]")?"audit":(low.includes("[error]")?"error":""), l)); });
  box.scrollTop=box.scrollHeight;
}
$("lgRefresh").onclick=refreshLog; $("lgQuery").onkeydown=e=>{ if(e.key==="Enter") refreshLog(); };

/* ---------- bridge test ---------- */
async function ping(pad){ const t0=performance.now(); const m=await call("ping",{t:t0, pad}); return {ms:performance.now()-t0, bytes:m.bytes}; }
async function heartbeat(){ try{ const r=await Promise.race([ping(""), new Promise(r=>setTimeout(()=>r(null),3000))]);
  $("pingDot").className="dot "+(r?(r.ms<50?"ok":"warn"):"bad"); $("pingTxt").textContent=r?("bridge "+r.ms.toFixed(1)+" ms"):"bridge: no reply"; }catch(e){} }
setInterval(heartbeat, 5000);
$("brRun").onclick=async()=>{ const t=$("brTable"); t.innerHTML="<tr><th>Payload</th><th>Round trip</th></tr>";
  for(const size of [0,1024,65536,1048576,4194304]){ const r=await ping("x".repeat(size)); const tr=el("tr"); tr.append(el("td","mono",size>=1048576?(size/1048576)+" MB":size>=1024?(size/1024)+" KB":size+" B"), el("td","mono",r.ms.toFixed(1)+" ms")); t.append(tr); } };

/* ---------- report ---------- */
$("rpMake").onclick=async()=>{ const m=await call("report"); if(!check(m)) return; $("rpText").value=m.markdown; $("rpSaved").textContent=m.saved?("Saved: "+m.saved):""; };
$("rpCopy").onclick=()=>copyText($("rpText").value);

send({action:"ready", req:0});
heartbeat();
</script>
<script>
// ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
// The button in <span id="rlMoreBox">. The page sends only a plugin id; the plugin's Python opens its page.
(function () {
    const LIST = [
        ["56485060-8704-482c-bc19-b7a6ab3368df", "Cloud Uploader for Creality", "Send sliced G-code to Creality Cloud and start the print.", "Envie o G-code fatiado para a Creality Cloud e inicie a impressão."],
        ["58125aac-0db4-4f11-891a-692891cb2708", "Model Browser for Creality Cloud", "Search Creality Cloud and put models on your plate.", "Pesquise na Creality Cloud e coloque modelos na placa."],
        ["52f6c3bb-a15e-40a9-9d78-bc07eaa9778f", "Profile Bridge for Creality Print", "Bring your Creality Print profiles into OrcaSlicer.", "Traga seus perfis do Creality Print para o OrcaSlicer."],
        ["547349b5-7598-40ba-80dc-bc7ed65e0aad", "Local Model Library", "Every 3D model on your PC, one click from the plate.", "Todos os modelos 3D do seu PC, a um clique da placa."],
        ["5e8d3425-234e-488e-8a09-c62d048597db", "Dynamic Flow Temp", "Nozzle temperature that follows your flow.", "Temperatura do bico que acompanha o fluxo."],
        ["55759785-848b-4abe-8942-3d4d456f3f01", "MagForge", "Find magnet holes, match magnets and add the pauses.", "Encontre furos para ímãs, escolha os ímãs e adicione as pausas."],
        ["56775fdc-ead0-45b8-84ab-c7bf9d11f8e8", "Listing Exporter", "Write your model listing from the sliced plate.", "Escreva o anúncio do modelo a partir da placa fatiada."],
        ["5f958c86-6a2e-4998-b31f-57b3d1ced411", "Creality Cloud Workbench", "All your Creality Cloud printers in one tab.", "Todas as suas impressoras da Creality Cloud em uma aba."],
        ["5601bbc9-04cb-4a22-84bc-4c0c2a5bd0ce", "Holiday Pop-ups", "A small greeting on your country’s holidays.", "Uma pequena saudação nos feriados do seu país."]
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
// ==== 3D RoyaL Lab more plugins: end ====
</script>
</body>
</html>
"""


# ------------------------------------------------------------------
# OrcaSlicer plugin capabilities
# ------------------------------------------------------------------

if orca is not None:
    class MegaDebuggerPage(orca.pages.PagesPluginCapabilityBase):
        def get_name(self):
            return "Mega Debugger"

        def get_icon(self):
            try:
                icon = storage_dir() / "orca_mega_debugger_tab_v2.svg"
                if not icon.exists() or icon.read_bytes() != TAB_ICON_SVG.encode("utf-8"):
                    icon.write_bytes(TAB_ICON_SVG.encode("utf-8"))
                return str(icon)
            except OSError:
                return "menu_obj_cube"

        def has_config_ui(self):
            return False

        def get_ui(self):
            return PAGE_HTML

        def on_message(self, data):
            if more_plugins_on_message(data):
                return
            handle(self, data)

        def on_lifecycle_event(self, event, ctx):
            try:
                record_event(event, ctx)
            except Exception:
                record_error("debugger", *sys.exc_info())

    class MegaDebuggerPipelineProbe(orca.slicing.SlicingPipelineCapabilityBase):
        """Records each slicing step and its context."""

        def get_name(self):
            return "Mega Debugger Pipeline Probe"

        def has_config_ui(self):
            return False

        def execute(self, ctx):
            t0 = time.perf_counter()
            entry = {"step": enum_name(getattr(ctx, "step", "?")), "ctx": {}, "config": {}}
            try:
                entry["ctx"] = object_snapshot(ctx)
                gcode = getattr(ctx, "gcode_path", None)
                if gcode:
                    entry["gcode_path"] = str(gcode)
                    try:
                        entry["gcode_size"] = os.path.getsize(gcode)
                    except OSError as exc:
                        entry["gcode_size_error"] = str(exc)
                getter = getattr(ctx, "config_value", None)
                if callable(getter):
                    for key in PROBE_KEYS:
                        entry["config"][key] = attempt(getter, key)
            except Exception as exc:
                entry["error"] = f"{type(exc).__name__}: {exc}"
            entry["ms"] = round((time.perf_counter() - t0) * 1000, 2)
            PIPELINE.add(entry)
            return orca.ExecutionResult.skipped("Mega Debugger probe: step recorded")

    @orca.plugin
    class MegaDebuggerPlugin(orca.base):
        def register_capabilities(self):
            data = orca_data_dir()
            perms = {"fs_read": [str(data / "log")]} if data is not None else {}
            store = storage_dir(create=False)
            if store is not None:
                perms["fs_readwrite"] = [str(store)]
            try:
                orca.request_permissions(**perms)
            except Exception:
                pass
            orca.register_capability(MegaDebuggerPage)
            orca.register_capability(MegaDebuggerPipelineProbe)
