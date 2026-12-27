"""OrcaSlicer glue: the only module that imports `orca`.

Capabilities
- MagForgePage (Pages tab): the main UI. Also opens the small dock panel (BOM and pause checklist).
- MagForgePauses (slicing pipeline, psGCodePostProcess): adds the magnet pauses to the exported G-code.

Threads
- Host reads (model snapshot, presets) happen on the UI thread (on_message and lifecycle events).
- Heavy work (detection, planning, STL writing) runs on a worker thread and posts its reply.
- The slicing step reads only plain data the session already holds.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import traceback

try:
    import orca
except ImportError:  # tests
    orca = None

from . import assets, gcode_post, i18n, live, moreplugins
from .session import Session, safe_call, VERSION, CommandError

i18n.orca = orca
PLUGIN_NAME = "MagForge"
TAB_ICON_SVG = assets.EMBEDDED.get("ui/icon.svg") or ""

_SESSION_LOCK = threading.Lock()
_PAGES = []      # live page capabilities (to push events)
_DOCK = {"panel": None}
_LAST_GCODE = {"report": None, "time": None}


_LOG_PATH = {"p": None}


def log(msg):
    """stderr (Orca's Python log) and <storage>/magforge.log (kept under 1 MB)."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    try:
        sys.stderr.write(f"[MagForge] {line}\n")
    except Exception:
        pass
    try:
        if _LOG_PATH["p"] is None:
            _LOG_PATH["p"] = os.path.join(OrcaHost().storage(), "magforge.log") if orca is not None else ""
        p = _LOG_PATH["p"]
        if p:
            if os.path.exists(p) and os.path.getsize(p) > 1_000_000:
                os.replace(p, p + ".old")
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Host adapter
# ---------------------------------------------------------------------------

def _guess_storage():
    try:
        here = os.path.abspath(__file__)
    except NameError:
        return None
    parts = here.replace("\\", "/").split("/")
    if "orca_plugins" in parts:
        i = parts.index("orca_plugins")
        root = "/".join(parts[:i + 1])
        return os.path.join(root, "plugin_data", "MagForge")
    return None


class OrcaHost:
    def storage(self):
        path = None
        try:
            path = orca.host.plugin.storage()
        except Exception:
            path = _guess_storage()
        if not path:
            path = os.path.join(os.path.expanduser("~"), ".magforge")
        os.makedirs(path, exist_ok=True)
        return path

    def model_snapshot(self, full):
        return live.snapshot(orca.host.model(), full)

    def config(self, key):
        try:
            v = orca.host.preset_bundle().full_config_value(key)
        except Exception:
            return None
        if isinstance(v, (list, tuple)):
            v = v[0] if v else None
        return None if v is None else str(v)

    def config_raw(self, key):
        try:
            return orca.host.preset_bundle().full_config_value(key)
        except Exception:
            return None

    def printer_name(self):
        try:
            p = orca.host.preset_bundle().current_printer_preset()
            return p.name
        except Exception:
            return ""

    def filament_names(self):
        try:
            return list(orca.host.preset_bundle().current_filament_preset_names())
        except Exception:
            return []

    def project_path(self):
        try:
            return orca.host.plater().project_path() or ""
        except Exception:
            return ""

    def notify(self, level, text):
        try:
            lv = {"error": "ErrorNotificationLevel", "warning": "WarningNotificationLevel"}.get(
                level, "RegularNotificationLevel")
            orca.host.ui.push_notification(getattr(orca.host.ui.NotificationLevel, lv,
                                                   getattr(orca.host.ui, lv)), f"MagForge: {i18n.tr(text)}")
        except Exception:
            log(f"{level}: {text}")

    def open_in_orca(self, paths):
        return False, ""  # the user drags the file onto the plate

    def reveal(self, path):
        reveal_in_file_manager(path)

    def set_printer_setting(self, key, value):
        """Stage a change in the selected printer preset (Orca marks it changed; you save it)."""
        try:
            editor = orca.host.preset.printer
        except Exception:
            return False, "This OrcaSlicer has no preset editor API. Paste the command into Printer settings > " \
                          "Machine G-code > Pause G-code yourself."
        result = {}

        def work():
            try:
                editor.update(key, value)
                result["ok"] = True
            except Exception as exc:
                result["err"] = str(exc)
        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(30)
        if result.get("ok"):
            return True, "Staged in your printer preset. Save the printer preset to keep it."
        return False, ("Orca refused the change (" + result.get("err", "timeout") + "). Paste it into Printer "
                       "settings > Machine G-code > Pause G-code yourself.")


def _explorer_exe():
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe")


def _xdg_open_exe():
    import shutil
    return shutil.which("xdg-open") or "/usr/bin/xdg-open"


def open_folder_process():
    """The one program MagForge may start (File Explorer / Finder / the desktop's file
    manager, for Open folder). Declared when the plugin loads so it is part of the one
    approval instead of a prompt the first time Open folder is clicked."""
    if os.name == "nt":
        return [_explorer_exe()]
    if sys.platform == "darwin":
        return ["/usr/bin/open"]
    return [_xdg_open_exe()]


def reveal_in_file_manager(path):
    """Show one of MagForge's own folders in the file manager (only when you click Open folder)."""
    try:
        if os.name == "nt":
            exe = _explorer_exe()
            if os.path.isdir(path):
                subprocess.Popen([exe, path])
            else:
                subprocess.Popen([exe, "/select,", path])
        elif sys.platform == "darwin":
            subprocess.Popen(["/usr/bin/open", "-R", path])
        else:
            subprocess.Popen([_xdg_open_exe(), path if os.path.isdir(path) else os.path.dirname(path)])
    except Exception as exc:
        log(f"reveal failed: {exc}")


# ---------------------------------------------------------------------------
# Session and command dispatch
# ---------------------------------------------------------------------------

_HOLD = {}


def session(host=None) -> Session:
    with _SESSION_LOCK:
        if _HOLD.get("s") is None:
            _HOLD["s"] = Session(host or OrcaHost())
        return _HOLD["s"]


# commands that read the live model first (on the UI thread), then run on a worker
NEEDS_MODEL = {"scene.load": True, "detect.run": True, "parts.check": False}
WORKER = {"scene.load", "detect.run", "pocket.preview", "pocket.add", "pocket.update", "hole.use", "pocket.pattern",
          "pocket.mate", "calibrate.coupon", "pocket.stl_many", "pocket.adopt", "parts.check"}


def command_table(s: Session, host):
    lib = s.library

    def hello(a):
        pr = s.printer()
        return {"version": VERSION, "settings": s.settings, "printer": pr, "catalogue": {
            "count": len(lib.catalogue), "version": lib.catalogue_version, "user": len(lib.user)},
            "clearances": s.clearance_table(), "pockets": s.pocket_rows(), "project": s.project_key(),
            "storage": s.dir, "last_gcode": _LAST_GCODE}

    def export_mine(a):
        fmt = a.get("format", "json")
        text = lib.export_csv() if fmt == "csv" else lib.export_json()
        name = f"my-magnets-{time.strftime('%Y%m%d-%H%M%S')}.{fmt}"
        path = os.path.join(s.dir, "exports", name)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        return {"path": path, "name": name, "text": text}

    def save_settings(a):
        new = a.get("settings") or {}
        for k, v in new.items():
            if k in s.settings:
                s.settings[k] = type(s.settings[k])(v) if not isinstance(s.settings[k], bool) else bool(v)
        s._save_json("settings.json", s.settings)
        return {"settings": s.settings}

    def open_folder(a):
        which = a.get("which", "")
        path = a.get("path") or os.path.join(s.dir, which)
        real = os.path.realpath(path)
        if not real.startswith(os.path.realpath(s.dir)):
            raise CommandError("bad_path", "MagForge only opens its own folder.")
        host.reveal(real)
        return {"opened": real}

    def dock_toggle(a):
        s.settings["dock_panel"] = bool(a.get("on", True))
        s._save_json("settings.json", s.settings)
        if s.settings["dock_panel"]:
            open_dock()
        elif _DOCK.get("panel") is not None:
            try:
                _DOCK["panel"].close()
            except Exception:
                pass
        return {"on": s.settings["dock_panel"]}

    def check(a):
        s.refresh(full=False)
        return {"pockets": s.pocket_rows(), "unmatched": s.unmatched}

    return {
        "hello": hello,
        "scene.load": lambda a: s.scene(refresh=False),
        "mesh.chunk": lambda a: s.chunk(a["key"], int(a["i"])),
        "detect.run": lambda a: s.detect(a.get("object_id")),
        "detect.matches": lambda a: s.matches(a["object_id"], a["cavity_id"], a.get("fit"), a.get("limit", 12)),
        "hole.use": s.use_hole,
        "pocket.preview": s.preview,
        "pocket.add": s.add,
        "pocket.update": lambda a: s.update(a["n"], a.get("changes") or {}),
        "pocket.delete": lambda a: s.delete(a["ns"] if "ns" in a else a["n"]),
        "pocket.list": lambda a: {"pockets": s.pocket_rows(), "unmatched": s.unmatched},
        "pocket.pattern": s.pattern,
        "pocket.mate": s.mate,
        "pocket.adopt": s.adopt,
        "pocket.stl_many": lambda a: s.pattern_stl(a["ns"]),
        "parts.check": check,
        "library.search": lambda a: lib.search(**{k: a[k] for k in ("text", "shapes", "size_min", "size_max", "grade",
                                                                    "material", "tag", "source", "favourites_only",
                                                                    "offset", "limit") if k in a}),
        "library.get": lambda a: lib.get(a["id"]),
        "library.favourite": lambda a: lib.set_favourite(a["id"], a.get("on", True)) or {"ok": True},
        "mine.add": lambda a: lib.add(a["magnet"]),
        "mine.update": lambda a: lib.update(a["id"], a["magnet"]),
        "mine.duplicate": lambda a: lib.duplicate(a["id"]),
        "mine.delete": lambda a: lib.delete(a["id"]) or {"ok": True},
        "mine.import": lambda a: lib.import_text(a["text"], a.get("filename", "")),
        "mine.export": export_mine,
        "calibrate.coupon": s.make_coupon,
        "calibrate.save": s.save_calibration,
        "calibrate.table": lambda a: s.clearance_table(),
        "calibrate.override": lambda a: s.clear.set_override(s.printer()["printer"], a["fit"], a["values"]) or
        {"clearances": s.clearance_table()},
        "calibrate.reset": lambda a: s.clear.clear_printer(s.printer()["printer"]) or {"clearances": s.clearance_table()},
        "bom.get": lambda a: s.bom(),
        "bom.export": lambda a: s.export_bom(a.get("format", "csv")),
        "pauses.presets": lambda a: s.pause_presets(),
        "pauses.set_gcode": lambda a: s.set_pause_gcode(a.get("value")),
        "settings.save": save_settings,
        "folder.open": open_folder,
        "printer.get": lambda a: s.printer(),
        "dock.toggle": dock_toggle,
        "voids.restore": lambda a: s.restore_dismissed(),
    }


def jsonable(x):
    import numpy as np
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [jsonable(v) for v in x]
    if isinstance(x, np.ndarray):
        return x.tolist()
    if isinstance(x, (np.floating,)):
        return float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    return x


def dispatch(post, data, host=None):
    """Handle one page message. post(obj) sends to the page."""
    if isinstance(data, (str, bytes)):
        try:
            data = json.loads(data)
        except ValueError:
            return
    if not isinstance(data, dict) or data.get("type") != "cmd":
        return
    rid, cmd, args = data.get("id"), data.get("cmd"), data.get("args") or {}
    try:
        s = session(host)
    except Exception as exc:
        post({"type": "reply", "id": rid, "error": {"code": "start_failed", "detail": str(exc)}})
        log(traceback.format_exc())
        return
    table = command_table(s, s.host)
    fn = table.get(cmd)
    if fn is None:
        post({"type": "reply", "id": rid, "error": {"code": "unknown_command", "detail": cmd}})
        return

    def reply(result, err):
        if err and err.get("trace"):
            log(err.pop("trace"))
        try:
            post(jsonable({"type": "reply", "id": rid, "result": result} if err is None else
                          {"type": "reply", "id": rid, "error": err}))
        except Exception:
            log(traceback.format_exc())

    if cmd in NEEDS_MODEL:
        _, err = safe_call(s.refresh, full=NEEDS_MODEL[cmd])
        if err:
            reply(None, err)
            return
    if cmd in WORKER:
        def work():
            result, err = safe_call(fn, args)
            reply(result, err)
            push_dock()
        threading.Thread(target=work, daemon=True, name=f"MagForge {cmd}").start()
    else:
        result, err = safe_call(fn, args)
        reply(result, err)
        if cmd.startswith(("pocket.", "hole.", "settings.")):
            push_dock()


_AUTO = {"busy": False, "again": False}


def _auto_voids_later(s):
    """Run automatic void planning on a worker; collapse bursts of events into one run."""
    if _AUTO["busy"]:
        _AUTO["again"] = True
        return

    def work():
        try:
            while True:
                _AUTO["again"] = False
                added = s.auto_voids()
                if added:
                    names = sorted({p["object_name"] for p in added})
                    log(f"auto-planned {len(added)} sealed void(s): {', '.join(names)}")
                    s.host.notify("info", f"Planned {len(added)} sealed void(s) automatically "
                                          f"({', '.join(names)[:120]}). Delete any that are not for magnets.")
                    push_event("model_changed", {"event": "auto_voids", "pockets": s.pocket_rows(),
                                                 "unmatched": s.unmatched})
                    push_dock()
                if not _AUTO["again"]:
                    break
        except Exception:
            log("auto voids failed: " + traceback.format_exc())
        finally:
            _AUTO["busy"] = False
    _AUTO["busy"] = True
    threading.Thread(target=work, daemon=True, name="MagForge auto voids").start()


def push_event(name, data):
    for page in list(_PAGES):
        try:
            page.post_message(jsonable({"type": "event", "name": name, "data": data}))
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Dock panel: BOM + pause checklist for Prepare/Preview
# ---------------------------------------------------------------------------

def dock_state():
    s = _HOLD.get("s")
    if s is None:
        return {"ready": False}
    try:
        b = s.bom()
        pr = s.printer()
        return {"ready": True, "bom": b, "warnings": pr["warnings"], "last_gcode": _LAST_GCODE,  # plan incl. not-yet-added
                "pockets": [{"n": p["n"], "label": p["label"], "status": p.get("status", ""), "auto": p.get("auto", False),
                             "sealed": p.get("fit") == "sealed",
                             "detail": p.get("status_detail", ""), "object": p["object_name"]} for p in s.on_plate()],
                "mode": s.settings["pause_mode"]}
    except Exception as exc:
        return {"ready": False, "error": str(exc)}


def push_dock():
    panel = _DOCK.get("panel")
    if panel is None:
        return
    try:
        panel.post({"type": "rl_language", "lang": i18n.UI_LANG, "setting": i18n._RL_LANG_SETTING or "auto"})
    except Exception:
        pass
    try:
        st = dock_state()
        if not st.get("ready"):
            log(f"dock state not ready: {st.get('error', 'no session')}")
        panel.post(jsonable({"type": "state", "state": st}))
    except Exception:
        log("dock post failed: " + traceback.format_exc())


def open_dock():
    if orca is None:
        return
    panel = _DOCK.get("panel")
    try:
        if panel is not None and panel.is_open():
            panel.show()
            return
    except Exception:
        pass

    def on_msg(msg):
        try:
            log(f"dock message: {str(msg)[:200]}")
            if isinstance(msg, (str, bytes)):
                msg = json.loads(msg)
            if not isinstance(msg, dict):
                return
            if msg.get("rl_i18n") or msg.get("type") == "hello":
                if _HOLD.get("s") is not None:
                    _HOLD["s"].refresh(full=False)
                push_dock()
            elif msg.get("type") == "delete":
                s = session()
                s.delete([int(msg.get("n"))])
                push_event("model_changed", {"event": "deleted", "pockets": s.pocket_rows(), "unmatched": s.unmatched})
                push_dock()
            elif msg.get("type") == "check":
                s = session()
                s.refresh(full=False)
                push_dock()
        except Exception:
            log(traceback.format_exc())

    def on_close(*_):
        _DOCK["panel"] = None

    log("opening dock panel")
    try:
        _DOCK["panel"] = orca.host.ui.create_dock_panel(html=i18n.i18n_page(assets.text("ui/dock.html")), title="MagForge",
                                                        width=300, height=460, on_message=on_msg,
                                                        on_close=on_close, dock="right")
    except Exception:
        log("dock panel unavailable: " + traceback.format_exc())


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------

LIVE_EVENTS = ("ObjectAdded", "ObjectDeleted", "ObjectChanged", "ObjectTransformed", "ObjectRenamed",
               "ProjectOpened", "NewProject", "PresetSelected", "PlateSelected")

if orca is not None:
    class MagForgePage(orca.pages.PagesPluginCapabilityBase):
        def get_name(self):
            return PLUGIN_NAME

        def get_icon(self):
            try:
                path = os.path.join(OrcaHost().storage(), "magforge_tab.svg")
                data = assets.text("ui/icon.svg").encode("utf-8")
                if not os.path.exists(path) or open(path, "rb").read() != data:
                    with open(path, "wb") as fh:
                        fh.write(data)
                return path
            except Exception:
                return "menu_obj_cube"

        def has_config_ui(self):
            return False

        def get_ui(self):
            return i18n.i18n_page(assets.text("ui/app.html"))

        def on_load(self):
            log(f"MagForge {VERSION} loading (Python {sys.version.split()[0]})")
            if self not in _PAGES:
                _PAGES.append(self)
            try:  # the saved Language setting, so the side panel opens in the right language
                i18n._set_ui_lang(i18n.resolve_language(i18n._rl_read_setting(self)))
            except Exception:
                log(traceback.format_exc())
            try:
                s = session()
                if s.settings.get("dock_panel", True):
                    open_dock()
            except Exception:
                log(traceback.format_exc())

        def on_unload(self):
            if self in _PAGES:
                _PAGES.remove(self)

        def on_message(self, data):
            try:
                if isinstance(data, str) and '"rl_i18n"' in data:
                    data = json.loads(data)
                if moreplugins.more_plugins_on_message(data):
                    return
                if i18n.i18n_on_message(self, data):
                    push_dock()  # the side panel follows the tab's language
                    return
                dispatch(self.post_message, data)
            except Exception:
                log(traceback.format_exc())

        def on_lifecycle_event(self, event, ctx):
            try:
                name = getattr(event, "name", str(event))
                if _HOLD.get("s") is None or name not in LIVE_EVENTS + ("SliceStarted",):
                    return
                s = _HOLD.get("s")
                s.project_key()
                geometry = name in ("ObjectTransformed", "ObjectChanged", "ObjectAdded", "ObjectDeleted",
                                    "ProjectOpened", "NewProject")
                if geometry and s.settings.get("auto_voids", True):
                    s.refresh(full=True)       # host reads stay on the UI thread
                    _auto_voids_later(s)       # detection runs on a worker
                else:
                    s.refresh(full=False)
                    if geometry:
                        s.world = {}  # geometry may have changed: the 3D view reloads on the page's request
                push_event("model_changed", {"event": name, "pockets": s.pocket_rows(), "unmatched": s.unmatched})
                if name == "SliceStarted":
                    pr = s.printer()
                    if pr["sequential"] and any(p["fit"] == "sealed" for p in s.pockets):
                        s.host.notify("warning", "Print sequence is 'by object', so magnet pauses are not added.")
                    if not pr["pause_gcode"].strip() and any(p["fit"] == "sealed" for p in s.pockets):
                        s.host.notify("warning", "Your printer profile has no pause G-code. Sealed magnets "
                                                 "will not get a pause. Open MagForge > BOM > Fix pause G-code.")
                    if not pr["pipeline_on"] and any(p["fit"] == "sealed" for p in s.pockets):
                        s.host.notify("warning", "The 'MagForge pauses' step is not switched on for this process "
                                                 "preset, so no magnet pauses will be added. Process > Others > "
                                                 "Slicing Pipeline Plugin > Add plugin > MagForge pauses.")
                    missing = [p["n"] for p in s.pockets if p.get("status") == "missing"]
                    if missing:
                        s.host.notify("warning", f"Pocket(s) {', '.join(map(str, missing))} have no negative part in "
                                                 f"Orca yet. Add them, or they will not be cut.")
                push_dock()
            except Exception:
                log(traceback.format_exc())

    class MagForgePauses(orca.slicing.SlicingPipelineCapabilityBase):
        def get_name(self):
            return "MagForge pauses"

        def has_config_ui(self):
            return False

        def execute(self, ctx):
            try:
                step = getattr(ctx, "step", None)
                if step != orca.slicing.Step.psGCodePostProcess:
                    return orca.ExecutionResult.skipped("")
                log(f"G-code step: {getattr(ctx, 'gcode_path', None)}")
                s = _HOLD.get("s")
                if s is None:
                    try:
                        s = session()
                    except Exception:
                        return orca.ExecutionResult.skipped("MagForge not started")
                plan = s.gcode_plan()
                log(f"G-code plan: {len(plan['pauses'])} pause(s), {len(plan['bom_lines'])} BOM line(s)")
                if not plan["pauses"] and not plan["bom_lines"]:
                    return orca.ExecutionResult.skipped("No MagForge pockets")
                path = getattr(ctx, "gcode_path", None)
                if not path or not os.path.exists(path):
                    return orca.ExecutionResult.skipped("No G-code file")
                report = gcode_post.process_file(path, plan)
                log(f"G-code result: {json.dumps(report)[:600]}")
                _LAST_GCODE["report"] = report
                _LAST_GCODE["time"] = time.strftime("%H:%M:%S")
                if report["errors"]:
                    return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError,
                                                        "MagForge: " + " ".join(report["errors"]))
                n = len(report["inserted"])
                return orca.ExecutionResult.success(f"MagForge added {n} pause(s)." if n else "MagForge: no pauses.")
            except Exception as exc:
                log(traceback.format_exc())
                return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError, f"MagForge failed: {exc}")
