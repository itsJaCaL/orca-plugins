"""MagForge's state and commands. No `orca` import: the host is an adapter object (see plugin.py and
tests/fake_host.py) so all of this runs in tests.

Host adapter methods used:
  storage() -> str                 plugin data folder
  model_snapshot(full: bool) -> list[dict]   (live.snapshot)
  config(key) -> str|None          resolved preset value
  printer_name() -> str ; filament_names() -> [str]
  project_path() -> str
  notify(level, text)              level: "info"|"warning"|"error"
  open_in_orca(paths) -> (ok, msg) ; reveal(path)
  set_printer_setting(key, value) -> (ok, msg)
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import threading
import time
import traceback

import numpy as np

from . import bom as bom_mod
from . import detect as detect_mod
from . import live, patterns
from .clearance import ClearanceStore, FIT_LABELS, coupon_steps, family
from .coupon import coupon as make_coupon
from .gcode_post import PAUSE_PRESETS
from .layers import Grid
from .library import Library, ValidationError
from .match import magnet_label, match as match_magnets, magnet_footprint
from .meshio import Mesh, write_stl
from .plan import Pocket, plan as plan_pocket, warning_text, snap_to_surface

VERSION = "1.1.1"
CHUNK = 192 * 1024

DEFAULT_SETTINGS = {
    "pause_mode": "auto",          # "auto": MagForge adds pauses to the G-code; "layer_only": tell me the layer
    "message": True,
    "park": False, "park_x": 10.0, "park_y": 10.0, "zhop": 5.0, "purge_mm": 0.0, "retract_mm": 1.0,
    "bom_comments": True,
    "cover": 1.0,
    "min_wall": 0.8,
    "default_fit": "press",
    "show_screw_holes": False,
    "dock_panel": True,
    "auto_voids": True,            # plan sealed voids found in models automatically
}


class CommandError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail or code


def _b64(a: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode("ascii")


def _num(x, default=None):
    try:
        if x is None or x == "":
            return default
        if isinstance(x, (list, tuple)):
            x = x[0]
        s = str(x).split(",")[0].split(";")[0].strip().rstrip("%")
        return float(s)
    except (TypeError, ValueError):
        return default


class Session:
    def __init__(self, host):
        self.host = host
        self.dir = host.storage()
        for sub in ("pockets", "exports", "coupons"):
            os.makedirs(os.path.join(self.dir, sub), exist_ok=True)
        self.lock = threading.RLock()
        self.library = Library(self.dir)
        self.clear = ClearanceStore(os.path.join(self.dir, "calibration.json"))
        self.settings = dict(DEFAULT_SETTINGS)
        self._load_json("settings.json", self.settings)
        self.plans = {}
        self._load_json("plan.json", self.plans)
        self.objects = []          # last snapshot
        self.world = {}            # object id -> world Mesh (model parts)
        self.cavities = {}         # object id -> [cavity dicts]
        self.unmatched = []
        self.blobs = {}            # mesh key -> bytes for chunked transfer
        self.last_report = None
        self.plan_version = 0

    # ---- persistence ---------------------------------------------------------
    def _load_json(self, name, target):
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                target.update(d)
        except (OSError, ValueError):
            pass

    def _save_json(self, name, data):
        path = os.path.join(self.dir, name)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, default=float)
        os.replace(tmp, path)

    def project_key(self):
        if threading.current_thread() is not threading.main_thread() and getattr(self, "_key", None):
            return self._key
        try:
            p = self.host.project_path() or ""
        except Exception:
            p = ""
        self._key = p or "(unsaved project)"
        return self._key

    @property
    def pockets(self) -> list[dict]:
        return self.plans.setdefault(self.project_key(), {"pockets": [], "next": 1})["pockets"]

    def _plan_rec(self):
        return self.plans.setdefault(self.project_key(), {"pockets": [], "next": 1})

    def save_plan(self):
        with self.lock:
            self.plan_version += 1
            # keep the 50 most recent projects
            if len(self.plans) > 50:
                for k in list(self.plans)[:-50]:
                    self.plans.pop(k, None)
            self._save_json("plan.json", self.plans)

    # ---- printer facts -----------------------------------------------------------
    def printer(self) -> dict:
        h = self.host
        fil_names = []
        try:
            fil_names = list(h.filament_names() or [])
        except Exception:
            pass
        ftype = str(h.config("filament_type") or "PLA").split(";")[0].strip('"[] ')
        pause = h.config("machine_pause_gcode") or ""
        flavor = str(h.config("gcode_flavor") or "marlin").lower()
        seq = str(h.config("print_sequence") or "by layer").lower()
        out = {
            "printer": h.printer_name() or "(no printer)",
            "filament": fil_names[0] if fil_names else "",
            "filament_type": ftype,
            "filament_family": family(ftype),
            "pause_gcode": str(pause).replace("\\n", "\n"),
            "gcode_flavor": flavor,
            "print_sequence": seq,
            "sequential": seq.startswith("by object"),
            "layer_height": _num(h.config("layer_height"), 0.2),
            "first_layer": _num(h.config("initial_layer_print_height"), _num(h.config("layer_height"), 0.2)),
            "xy_hole_compensation": _num(h.config("xy_hole_compensation"), 0.0),
            "xy_contour_compensation": _num(h.config("xy_contour_compensation"), 0.0),
            "hole_to_polyhole": str(h.config("hole_to_polyhole") or "0").strip() in ("1", "true"),
            "pipeline_on": _pipeline_on(h),
            "raft_layers": int(_num(h.config("raft_layers"), 0) or 0),
            "line_width": _num(h.config("line_width"), 0.42) or 0.42,
            "bed": h.config("printable_area") or "",
        }
        out["warnings"] = []
        if not out["pause_gcode"].strip():
            out["warnings"].append({"code": "no_pause_gcode",
                                    "text": "Your printer profile has no pause G-code, so sealed magnets would not "
                                            "stop the printer. Use Fix pause G-code."})
        if out["sequential"]:
            out["warnings"].append({"code": "by_object",
                                    "text": "Print sequence is 'by object'. Sealed pockets are blocked because a "
                                            "layer pause would stop the wrong object."})
        if out["raft_layers"]:
            out["warnings"].append({"code": "raft", "text": "A raft is on. Sealed pockets are blocked (the raft "
                                                            "moves every layer up)."})
        if not out["pipeline_on"]:
            out["warnings"].append({"code": "pipeline_off",
                                    "text": "MagForge's pause step is off for this process preset, so sealed magnets "
                                            "get no pause. Turn it on once: Prepare > Process (Global) > Others > "
                                            "Slicing Pipeline Plugin > + Add plugin > MagForge pauses, then save the "
                                            "process preset."})
        if out["hole_to_polyhole"]:
            out["warnings"].append({"code": "polyhole", "text": "'Convert holes to polyholes' is on. Round pockets "
                                                                "will print as polygons; calibrate with it on."})
        return out

    def grid(self, obj=None) -> Grid:
        pr = self.printer()
        return Grid(first=pr["first_layer"] or 0.2, h=pr["layer_height"] or 0.2)

    def clearance_for(self, fit, kind):
        pr = self.printer()
        return self.clear.lookup(pr["printer"], pr["filament"], pr["filament_type"], fit, kind)

    # ---- scene -------------------------------------------------------------------
    def refresh(self, full=False):
        objs = self.host.model_snapshot(full)
        with self.lock:
            self.objects = objs
            if full:
                self.world = {}
                for o in objs:
                    self.world[o["id"]] = live.object_mesh(o, ("model",), "world")
            self._rebind_objects()
            if full:
                self._replan_moved()
                self._update_existing()
            res = live.check_parts(self.pockets, objs)
            self.unmatched = res["unmatched"]
        return objs

    def _replan_moved(self):
        """An object was moved or turned on the bed: re-plan its pockets from their object-frame anchor."""
        ids = {o["id"]: o for o in self.objects}
        changed = False
        for i, p in enumerate(list(self.pockets)):
            o = ids.get(p["object_id"])
            a = p.get("anchor")
            if not o or not a or p.get("source") == "adopted":
                continue
            inst = o["instances"][0]
            if np.allclose(np.asarray(a["inst"]), inst, atol=1e-5) and p.get("v") == VERSION:
                continue  # not moved, and planned by this version
            pt = inst[:3, :3] @ np.asarray(a["point"]) + inst[:3, 3]
            nrm = _unit(np.linalg.inv(inst[:3, :3]).T @ np.asarray(a["normal"]))
            try:
                m = self.library.get(p["magnet_id"])
                q, _, _ = self._new_pocket(o["id"], p["magnet_id"], p["fit"], pt, nrm, p.get("options"),
                                           p.get("pole_out", ""), p.get("source", "added"), p.get("detected_id"),
                                           p.get("pair", ""))
                q.n = p["n"]
                d, world, obj = self._compute(q, m, o)
                for k in ("status", "status_detail", "part", "stl", "filler", "resize", "note"):
                    if k in p:
                        d[k] = p[k]
                self._write_stl(d, obj)
                self.pockets[i] = d
                changed = True
            except Exception:
                p["warnings"] = list(p.get("warnings", [])) + ["replan_failed"]
        if changed:
            self.save_plan()
        return changed

    def _rebind_objects(self):
        """Object ids change between Orca sessions: rebind pockets by name when needed."""
        ids = {o["id"]: o for o in self.objects}
        by_name = {}
        for o in self.objects:
            by_name.setdefault(o["name"], o)
        for p in self.pockets:
            if p["object_id"] not in ids and p["object_name"] in by_name:
                p["object_id"] = by_name[p["object_name"]]["id"]
            o = ids.get(p["object_id"]) or by_name.get(p["object_name"])
            p["instances"] = len(o["instances"]) if o else 1

    def _obj(self, oid):
        for o in self.objects:
            if o["id"] == oid:
                return o
        raise CommandError("no_object", "That object is not on the plate any more. Press Reload.")

    def _world(self, oid) -> Mesh:
        if oid not in self.world or len(self.world[oid].F) == 0:
            o = self._obj(oid)
            self.world[oid] = live.object_mesh(o, ("model",), "world")
        return self.world[oid]

    def scene(self, refresh=True):
        objs = self.refresh(full=True) if refresh else self.objects
        self.blobs = {}
        try:
            self.auto_voids()
        except Exception:
            traceback.print_exc()
        out = []
        for o in objs:
            wm = self.world.get(o["id"])
            entry = {"id": o["id"], "name": o["name"], "instances": len(o["instances"]), "meshes": []}
            if wm is not None and len(wm.F):
                key = f"o{o['id']}"
                self._blob(key, wm)
                lo, hi = wm.bbox()
                entry["meshes"].append({"key": key, "kind": "model", "chunks": self._chunks(key),
                                        "tris": int(len(wm.F))})
                entry["bbox"] = [lo.round(3).tolist(), hi.round(3).tolist()]
            for v in o["volumes"]:
                if v["type"] == "negative" and len(v["F"]):
                    key = f"n{o['id']}_{v['index']}"
                    self._blob(key, live.volume_mesh(o, v, "world"))
                    entry["meshes"].append({"key": key, "kind": "negative", "name": v["name"],
                                            "chunks": self._chunks(key)})
            out.append(entry)
        return {"objects": out, "pockets": self.pocket_rows(), "unmatched": self.unmatched}

    def _blob(self, key, mesh: Mesh):
        V = mesh.V.astype(np.float32)
        F = mesh.F.astype(np.uint32)
        self.blobs[key] = (struct_pack(len(V), len(F)) + V.tobytes() + F.tobytes())

    def _chunks(self, key):
        return max(1, math.ceil(len(self.blobs[key]) / CHUNK))

    def chunk(self, key, i):
        b = self.blobs.get(key)
        if b is None:
            raise CommandError("stale", "The 3D data is out of date. Press Reload.")
        part = b[i * CHUNK:(i + 1) * CHUNK]
        return {"key": key, "i": i, "chunks": self._chunks(key), "data": base64.b64encode(part).decode("ascii")}

    # ---- detection -----------------------------------------------------------------
    def detect(self, object_id=None, progress=None):
        if not self.world:
            self.refresh(full=True)
        targets = [o for o in self.objects if object_id in (None, "all", o["id"])]
        pr = self.printer()
        all_res = []
        mags = self.library.all()
        for o in targets:
            wm = self._world(o["id"])
            cavs = detect_mod.detect(wm, progress=progress)
            if not self.settings.get("show_screw_holes"):
                cavs = [c for c in cavs if not c.get("maybe_screw_hole")]
            for c in cavs:
                c["object_id"] = o["id"]
                c["object_name"] = o["name"]
                c["label"] = detect_mod.describe(c)
                res = match_magnets(c, mags, self.clearance_for, pr["xy_hole_compensation"])
                c["best"] = _best(res)
                c["fit"] = res["fit"]
                c["counts"] = {k: len(res[k]) for k in ("snug", "loose", "tight")}
            # group identical holes
            groups = {}
            for c in cavs:
                gkey = (c["kind"], c["ends"], round(c.get("size_key", 0), 1), round(c["depth"], 1))
                groups.setdefault(gkey, []).append(c["id"])
            for c in cavs:
                gkey = (c["kind"], c["ends"], round(c.get("size_key", 0), 1), round(c["depth"], 1))
                c["group"] = groups[gkey]
            self.cavities[o["id"]] = cavs
            all_res.append({"object_id": o["id"], "object_name": o["name"], "cavities": cavs})
        auto = self.auto_voids()
        return {"objects": all_res, "printer": pr, "auto_added": [p["n"] for p in auto]}

    def matches(self, object_id, cavity_id, fit=None, limit=12):
        c = self._cavity(object_id, cavity_id)
        pr = self.printer()
        res = match_magnets(c, self.library.all(), self.clearance_for, pr["xy_hole_compensation"], fit=fit,
                            limit=limit)
        for k in ("snug", "loose", "tight"):
            for r in res[k]:
                r["magnet_id"] = r["magnet"]["id"]
                r["magnet"] = {"id": r["magnet"]["id"], "shape": r["magnet"]["shape"], "grade": r["magnet"].get("grade"),
                               "pull_kg_est": r["magnet"].get("pull_kg_est")}
        return res

    def _cavity(self, object_id, cavity_id):
        for c in self.cavities.get(object_id, []):
            if c["id"] == cavity_id:
                return c
        raise CommandError("no_cavity", "Run Detect again: that hole is no longer in the list.")

    # ---- pockets ---------------------------------------------------------------------
    def _new_pocket(self, object_id, magnet_id, fit, point, normal, options=None, pole="", source="added",
                    detected_id=None, pair=""):
        m = self.library.get(magnet_id)
        if not m:
            raise CommandError("no_magnet", "Pick a magnet first.")
        if fit not in FIT_LABELS:
            raise CommandError("bad_fit", f"Unknown fit {fit!r}.")
        o = self._obj(object_id)
        rec = self._plan_rec()
        opts = dict(options or {})
        opts.setdefault("cover", self.settings["cover"])
        p = Pocket(n=rec["next"], object_id=o["id"], object_name=o["name"], magnet_id=m["id"],
                   label=_short_label(m), fit=fit, shape="", point=[float(x) for x in point],
                   normal=[float(x) for x in normal], options=opts, pole_out=pole or "", source=source,
                   detected_id=detected_id, pair=pair)
        return p, m, o

    def _compute(self, p: Pocket, m, o):
        pr = self.printer()
        inst = o["instances"][0]
        inv = np.linalg.inv(inst)
        anchor = {"point": (inv[:3, :3] @ np.asarray(p.point) + inv[:3, 3]).tolist(),
                  # normals map with the inverse transpose; object -> world uses inv(A).T, so back is A.T
                  "normal": _unit(inst[:3, :3].T @ np.asarray(p.normal)).tolist(),
                  "inst": np.asarray(inst).round(6).tolist()}
        kind = magnet_footprint(m)[0]
        cl = self.clearance_for(p.fit, kind)
        p, world, obj = plan_pocket(p, m, cl, self.grid(o), o["instances"][0], self._world(o["id"]),
                                    hole_comp=pr["xy_hole_compensation"],
                                    min_wall=self.settings["min_wall"], sequential=pr["sequential"])
        if p.fit == "sealed" and pr["raft_layers"]:
            p.blocked = p.blocked or "raft"
        d = p.to_dict()
        d["v"] = VERSION
        d["anchor"] = anchor
        d["pole_up"] = p.pole_up
        d["clearance"] = cl.to_dict()
        d["instances"] = len(o["instances"])
        d["warning_text"] = [warning_text(w) for w in p.warnings]
        d.setdefault("status", "missing")
        d.setdefault("status_detail", "not added in Orca yet")
        d["blocked_text"] = warning_text(p.blocked) if p.blocked else ""
        if p.blocked == "raft":
            d["blocked_text"] = "A raft is on: sealed pockets need it off."
        return d, world, obj

    def preview(self, a):
        p, m, o = self._new_pocket(a["object_id"], a["magnet_id"], a.get("fit", "press"), a["point"], a["normal"],
                                   a.get("options"), a.get("pole", ""))
        d, world, _ = self._compute(p, m, o)
        if world is not None:
            d["mesh"] = {"v": _b64(world.V.astype(np.float32)), "f": _b64(world.F.astype(np.uint32))}
        return d

    def add(self, a):
        p, m, o = self._new_pocket(a["object_id"], a["magnet_id"], a.get("fit", "press"), a["point"], a["normal"],
                                   a.get("options"), a.get("pole", ""), a.get("source", "added"),
                                   a.get("detected_id"), a.get("pair", ""))
        d, world, obj = self._compute(p, m, o)
        if p.blocked:
            raise CommandError("blocked", d["blocked_text"])
        with self.lock:
            rec = self._plan_rec()
            rec["next"] += 1
            self.pockets.append(d)
        self._write_stl(d, obj)
        self.save_plan()
        return d

    def _write_stl(self, d, obj_mesh: Mesh):
        """The STL is in object coordinates, moved so its bounding-box centre is the origin: load it as a
        negative part and set its position to card.stl_position."""
        if obj_mesh is None:
            return
        lo, hi = obj_mesh.bbox()
        path = os.path.join(self.dir, "pockets", f"pocket-{d['n']:03d}.stl")
        write_stl(path, obj_mesh.translated(-(lo + hi) / 2), d["card"]["name"])
        d["stl"] = path

    def update(self, n, changes):
        old = self._pocket(n)
        merged = dict(old)
        for k in ("magnet_id", "fit", "point", "normal", "pole_out", "pair"):
            if k in changes:
                merged[k] = changes[k]
        opts = dict(old.get("options", {}))
        opts.update(changes.get("options") or {})
        p, m, o = self._new_pocket(merged["object_id"], merged["magnet_id"], merged["fit"], merged["point"],
                                   merged["normal"], opts, merged.get("pole_out", ""), old.get("source", "added"),
                                   old.get("detected_id"), merged.get("pair", ""))
        p.n = n
        d, world, obj = self._compute(p, m, o)
        if p.blocked:
            raise CommandError("blocked", d["blocked_text"])
        with self.lock:
            lst = self.pockets
            lst[[i for i, q in enumerate(lst) if q["n"] == n][0]] = d
        self._write_stl(d, obj)
        self.save_plan()
        return d

    def delete(self, ns):
        ns = set(ns if isinstance(ns, list) else [ns])
        with self.lock:
            rec = self._plan_rec()
            for p in rec["pockets"]:
                if p["n"] in ns and p.get("obj_cavity") and p.get("fit") == "sealed":
                    # remember it, so automatic planning does not add it again
                    rec.setdefault("dismissed", []).append({"object": p["object_name"],
                                                            "centre": p["obj_cavity"]["centre"]})
            rec["pockets"] = [p for p in rec["pockets"] if p["n"] not in ns]
        self.save_plan()
        return {"deleted": sorted(ns)}

    def _pocket(self, n):
        for p in self.pockets:
            if p["n"] == n:
                return p
        raise CommandError("no_pocket", f"Pocket {n} is not in the plan.")

    def pocket_rows(self):
        return [{k: v for k, v in p.items() if k != "mesh"} for p in self.pockets]

    # ---- from detection: use or resize a detected hole ----------------------------------
    def use_hole(self, a):
        """Put a magnet into detected hole(s). Bigger than the hole: a negative part of the new size.
        Smaller: a filler (normal part, the old hole + 0.05 mm) plus the new negative part.
        Same size: nothing to cut; the hole is listed so it gets a pause (sealed) and shows in the BOM."""
        oid = a["object_id"]
        ids = a.get("cavity_ids") or [a["cavity_id"]]
        if a.get("all_matching"):
            c0 = self._cavity(oid, ids[0])
            ids = list(c0["group"])
        out = []
        for cid in ids:
            c = self._cavity(oid, cid)
            fit = a.get("fit") or ("sealed" if c["ends"] == "enclosed" else self.settings["default_fit"])
            od = np.asarray(c["open_dir"], float)
            if c["ends"] == "enclosed":
                # sealed void: the "surface" is the model's top above the void
                wm = self._world(oid)
                hit, n = snap_to_surface(wm, np.asarray(c["centre"]) + od * 200, od, reach=0.0)
                point = hit if hit is not None else np.asarray(c["opening"])
                normal = np.array([0, 0, 1.0])
                fit = "sealed"
            else:
                point, normal = np.asarray(c["opening"]), od
            m = self.library.get(a["magnet_id"])
            if not m:
                raise CommandError("no_magnet", "Pick a magnet first.")
            pr = self.printer()
            # same judgement as Detect: snug = use the hole as it is, too tight = enlarge, loose = shrink
            res = match_magnets(c, [m], self.clearance_for, pr["xy_hole_compensation"], fit=fit, limit=1)
            verdict = next((k for k in ("snug", "loose", "tight") if res[k]), "tight")
            action = {"snug": "fits", "tight": "enlarge", "loose": "shrink"}[verdict]
            if action == "fits":
                out.append(self._existing_hole(oid, c, m, fit, a.get("pole", ""), res["snug"][0]))
                continue
            opts = dict(a.get("options") or {})
            if action in ("shrink", "fits"):
                # the old hole will be filled (or is the pocket): the wall check treats it as material
                opts["_old_hole"] = {"centre": c["centre"], "axis": c["axis"], "half": c["depth"] / 2,
                                     "r": (c.get("d_fit") or c.get("d_usable") or max(c.get("length", 0), c.get("width", 0))) / 2}
            if fit == "sealed" and c["ends"] == "enclosed":
                # keep the existing void height position: cover = distance from void top to surface
                opts["cover"] = max(0.4, float(point[2]) - (float(c["centre"][2]) + c["depth"] / 2))
            d = self.add({"object_id": oid, "magnet_id": a["magnet_id"], "fit": fit, "point": point.tolist(),
                          "normal": np.asarray(normal).tolist(), "options": opts, "pole": a.get("pole", ""),
                          "source": "resize", "detected_id": cid})
            d["resize"] = action
            if action == "shrink":
                d["filler"] = self._filler_card(oid, c)
            self._replace(d)
            out.append(d)
        return {"pockets": out}

    def _existing_hole(self, oid, c, m, fit, pole, match_row, auto=False):
        """The magnet fits a hole that is already in the model: nothing to add in Orca. The pocket is
        planned straight away (status ok) so it counts in the BOM and, when sealed, gets its pause.
        `c` is the cavity in world coordinates; it is also kept in object coordinates so the pocket
        follows the object when it is moved or turned."""
        from .layers import pause_layer_z
        o = self._obj(oid)
        sealed = c["ends"] == "enclosed"
        fit = "sealed" if sealed else (fit if fit in ("press", "glue") else "press")
        bottom, top = _span_z(c)
        flip = {"N": "S", "S": "N"}
        pole_up = pole if (pole and float(c["open_dir"][2]) >= 0) else flip.get(pole, "")
        pocket = {"n": self._plan_rec()["next"], "object_id": o["id"], "object_name": o["name"], "magnet_id": m["id"],
                  "label": _short_label(m), "fit": fit, "shape": c["kind"], "point": list(c["opening"]),
                  "normal": list(c["open_dir"]), "options": {}, "pole_out": pole, "pair": "", "source": "existing",
                  "detected_id": c["id"], "face": "top", "warnings": [], "blocked": "",
                  "card": {"existing": True, "name": f"hole {c['id']} in {o['name']}"},
                  "footprint": [round(c.get("d_usable") or c.get("length", 0), 3)], "depth": round(c["depth"], 3),
                  "instances": len(o["instances"]), "pole_up": pole_up, "warning_text": [], "blocked_text": "",
                  "status": "ok", "status_detail": "the hole is already in the model", "resize": "fits",
                  "clearance": {"xy": match_row["clear"], "z": 0, "source": "measured"},
                  "cavity_world": [round(bottom, 4), round(top, 4)] if sealed else None, "pause_z": None,
                  "cover": None, "v": VERSION, "auto": bool(auto), "obj_cavity": _cavity_to(c, np.linalg.inv(o["instances"][0]))}
        if auto:
            pocket["card"]["name"] = f"sealed void in {o['name']}"
            if match_row.get("verdict") != "snug":
                pocket["warning_text"] = [f"Best magnet found is {match_row.get('verdict', 'not a snug fit')} "
                                          f"({match_row['clear']:+.2f} mm per side). Check it, or pick another magnet."]
        if sealed:
            if self.printer()["sequential"]:
                pocket["blocked"], pocket["blocked_text"] = "by_object", warning_text("by_object")
            pocket["pause_z"] = pause_layer_z(top, grid=self.grid(o))
        with self.lock:
            self._plan_rec()["next"] += 1
            self.pockets.append(pocket)
        self.save_plan()
        return pocket

    def _update_existing(self):
        """Pockets that use a hole already in the model: recompute their world cavity and pause from the
        object-frame cavity, so turning or moving the object keeps the pause right."""
        from .layers import pause_layer_z
        ids = {o["id"]: o for o in self.objects}
        for p in self.pockets:
            co = p.get("obj_cavity")
            o = ids.get(p["object_id"])
            if p.get("source") != "existing" or not co or not o:
                continue
            cw = _cavity_to(co, o["instances"][0])
            p["point"], p["normal"] = cw["opening"], cw["open_dir"]
            p["instances"] = len(o["instances"])
            if p["fit"] == "sealed":
                bottom, top = _span_z(cw)
                p["cavity_world"] = [round(bottom, 4), round(top, 4)]
                p["pause_z"] = pause_layer_z(top, grid=self.grid(o))

    def auto_voids(self, progress=None) -> list:
        """Plan every sealed void found in the models on the plate (setting "auto_voids"). Voids that are
        already planned, or that the user deleted, are left alone. Returns the new pockets."""
        if not self.settings.get("auto_voids", True):
            return []
        rec = self._plan_rec()
        dismissed = rec.setdefault("dismissed", [])
        if not hasattr(self, "_void_cache"):
            self._void_cache = {}
        pr = self.printer()
        mags = self.library.all()
        added = []
        for o in self.objects:
            mesh = live.object_mesh(o, ("model",), "object")
            if len(mesh.F) == 0:
                continue
            key = (len(mesh.V), len(mesh.F), round(float(mesh.V.sum()), 2))
            cav_obj = self._void_cache.get(key)
            if cav_obj is None:
                cav_obj = [c for c in detect_mod.detect(mesh) if c["ends"] == "enclosed"]
                self._void_cache[key] = cav_obj
                if len(self._void_cache) > 200:
                    self._void_cache.pop(next(iter(self._void_cache)))
            inst = o["instances"][0]
            for c in cav_obj:
                centre = np.asarray(c["centre"], float)
                taken = any(p["object_id"] == o["id"] and p.get("obj_cavity") and
                            np.linalg.norm(np.asarray(p["obj_cavity"]["centre"]) - centre) < 1.0 for p in self.pockets)
                gone = any(d.get("object") == o["name"] and np.linalg.norm(np.asarray(d["centre"]) - centre) < 1.0
                           for d in dismissed)
                cw = _cavity_to(c, inst)
                if not taken:
                    # also any sealed pocket already at this spot (older plans, or one placed by hand)
                    lo_w, hi_w = _span_z(cw)
                    for p in self.pockets:
                        cv = p.get("cavity_world")
                        if p["object_id"] != o["id"] or not cv:
                            continue
                        near = np.linalg.norm(np.asarray(p["point"][:2], float) - np.asarray(cw["centre"][:2])) < \
                            max(2.0, (cw.get("d_fit") or cw.get("length") or 4) / 2)
                        if near and cv[0] < hi_w + 0.2 and cv[1] > lo_w - 0.2:
                            taken = True
                            break
                if taken or gone:
                    continue
                cw["object_id"], cw["object_name"] = o["id"], o["name"]
                res = match_magnets(cw, mags, self.clearance_for, pr["xy_hole_compensation"], fit="sealed", limit=3)
                best = _best(res)
                if not best:
                    continue
                row = next(r for k in ("snug", "loose", "tight") for r in res[k] if r["magnet"]["id"] == best["magnet_id"])
                m = self.library.get(best["magnet_id"])
                added.append(self._existing_hole(o["id"], cw, m, "sealed", "", row, auto=True))
        return added

    def restore_dismissed(self):
        self._plan_rec()["dismissed"] = []
        self.save_plan()
        return {"added": len(self.auto_voids())}

    def _filler_card(self, oid, c):
        o = self._obj(oid)
        inv = np.linalg.inv(o["instances"][0])
        centre = inv[:3, :3] @ np.asarray(c["centre"]) + inv[:3, 3]
        axis_obj = inv[:3, :3] @ np.asarray(c["axis"])
        axis_obj /= np.linalg.norm(axis_obj)
        from .meshio import rotation_between
        from .plan import euler_xyz
        R = rotation_between([0, 0, 1], axis_obj)
        if c["kind"] in ("round", "hex", "sphere"):
            d = (c.get("d_fit") or c["d_usable"]) + 0.1
            size = [d, d, c["depth"] - 0.02]
            prim = "Cylinder"
        else:
            size = [c.get("length", 0) + 0.1, c.get("width", 0) + 0.1, c["depth"] - 0.02]
            prim = "Cube"
        return {"primitive": prim, "type": "Part", "size": [round(x, 3) for x in size],
                "position": [round(float(x), 3) for x in centre], "rotation": list(euler_xyz(R)),
                "name": f"MagForge filler #{c['id']}"}

    def _replace(self, d):
        lst = self.pockets
        for i, q in enumerate(lst):
            if q["n"] == d["n"]:
                lst[i] = d
        self.save_plan()

    def adopt(self, a):
        """Use a negative part the user made themselves as a magnet pocket."""
        o = self._obj(a["object_id"])
        vol = next((v for v in o["volumes"] if v["type"] == "negative" and v["name"] == a["part"]), None)
        if vol is None:
            raise CommandError("no_part", "That negative part is gone. Press Reload.")
        meas = live.measure_negative(o, vol)
        wm = self._world(o["id"])
        top = float(meas["hi"][2])
        c = meas["centre"]
        hit, n = snap_to_surface(wm, [c[0], c[1], top + 200], [0, 0, 1], reach=0.0)
        enclosed = hit is not None and float(hit[2]) > top + 0.05
        m = self.library.get(a["magnet_id"])
        pocket = {"n": self._plan_rec()["next"], "object_id": o["id"], "object_name": o["name"], "magnet_id": m["id"],
                  "label": _short_label(m), "fit": "sealed" if enclosed else "press", "shape": "custom",
                  "point": c.tolist(), "normal": [0, 0, 1.0], "options": {}, "pole_out": a.get("pole", ""),
                  "pair": "", "source": "adopted", "detected_id": None, "face": "top",
                  "cavity_world": [float(meas["lo"][2]), top] if enclosed else None, "pause_z": None,
                  "cover": (float(hit[2]) - top) if enclosed else None, "warnings": [], "blocked": "",
                  "card": {"name": vol["name"], "adopted": True}, "footprint": np.sort(meas["size"])[::-1][:2].round(3).tolist(),
                  "depth": float(meas["hi"][2] - meas["lo"][2]), "instances": len(o["instances"]),
                  "pole_up": a.get("pole", ""), "warning_text": [], "blocked_text": "", "part": vol["name"],
                  "status": "ok", "status_detail": "your own negative part"}
        if enclosed:
            from .layers import pause_layer_z
            pocket["pause_z"] = pause_layer_z(top, grid=self.grid(o))
        with self.lock:
            self._plan_rec()["next"] += 1
            self.pockets.append(pocket)
        self.save_plan()
        return pocket

    # ---- patterns and mates -------------------------------------------------------------
    def pattern(self, a):
        base = self._pocket(a["n"])
        wm = self._world(base["object_id"])
        pt, nrm = np.asarray(base["point"]), np.asarray(base["normal"])
        kind = a["type"]
        if kind == "linear":
            pts = patterns.linear(pt, nrm, int(a["count"]), float(a["spacing"]), float(a.get("angle", 0)))[1:]
            pn = [(q, nrm) for q in pts]
        elif kind == "grid":
            pts = patterns.grid(pt, nrm, int(a["nx"]), int(a["ny"]), float(a["sx"]), float(a["sy"]), float(a.get("angle", 0)))
            pn = [(q, nrm) for q in pts if np.linalg.norm(q - pt) > 1e-6]
        elif kind == "circular":
            centre = np.asarray(a.get("centre") or self._face_centre(base), float)
            r = float(a.get("radius") or np.linalg.norm((pt - centre) - nrm * ((pt - centre) @ nrm)))
            pts = patterns.circular(centre, nrm, int(a["count"]), r, float(a.get("start", 0)))
            pn = [(q, nrm) for q in pts if np.linalg.norm(q - pt) > 0.05]
        elif kind == "mirror":
            o = self._obj(base["object_id"])
            lo, hi = wm.bbox()
            c = (lo + hi) / 2
            axis = {"x": [1, 0, 0], "y": [0, 1, 0]}[a.get("axis", "x")]
            pn = patterns.mirror([(pt, nrm)], c, axis)
        else:
            raise CommandError("bad_pattern", kind)
        made, skipped = [], 0
        for q, n in pn:
            hit, hn = snap_to_surface(wm, q, n, reach=3.0)
            if hit is None or hn @ n < math.cos(math.radians(5)):
                skipped += 1
                continue
            pole = base.get("pole_out", "")
            if a.get("alternate") and pole:
                pole = pole if len(made) % 2 else patterns.opposite(pole)
            try:
                made.append(self.add({"object_id": base["object_id"], "magnet_id": base["magnet_id"], "fit": base["fit"],
                                      "point": hit.tolist(), "normal": n.tolist() if hasattr(n, "tolist") else list(n),
                                      "options": base.get("options"), "pole": pole, "source": "pattern"}))
            except CommandError:
                skipped += 1
        return {"pockets": made, "skipped": skipped}

    def _face_centre(self, p):
        wm = self._world(p["object_id"])
        lo, hi = wm.bbox()
        c = (lo + hi) / 2
        n = np.asarray(p["normal"])
        pt = np.asarray(p["point"])
        return c + n * ((pt - c) @ n)

    def mate(self, a):
        src = [self._pocket(n) for n in a["ns"]] if a.get("ns") else [p for p in self.pockets
                                                                      if p["object_id"] == a["src"]]
        if not src:
            raise CommandError("nothing", "Add pockets to the first part first.")
        wa, wb = self._world(src[0]["object_id"]), self._world(a["dst"])
        pairs = patterns.mate_points([(p["point"], p["normal"]) for p in src], wa.bbox(), wb.bbox(),
                                     a.get("flip", "x"), a.get("face", "top"))
        group = a.get("pair") or f"pair-{int(time.time()) % 100000}"
        made, skipped = [], 0
        for p, (q, n) in zip(src, pairs):
            hit, hn = snap_to_surface(wb, q, n, reach=0.0)
            if hit is None:
                skipped += 1
                continue
            if not p.get("pole_out"):
                p["pole_out"] = "N"
            p["pair"] = group
            pole = patterns.opposite(p["pole_out"]) if a.get("attract", True) else p["pole_out"]
            try:
                made.append(self.add({"object_id": a["dst"], "magnet_id": p["magnet_id"], "fit": a.get("fit") or p["fit"],
                                      "point": hit.tolist(), "normal": list(n), "options": p.get("options"),
                                      "pole": pole, "source": "mate", "pair": group}))
            except CommandError:
                skipped += 1
        for p in src:
            self.update(p["n"], {"pole_out": p["pole_out"], "pair": group})
        return {"pockets": made, "skipped": skipped, "pair": group}

    # ---- pauses, BOM ---------------------------------------------------------------------
    def pause_groups(self, include_missing=False):
        live_pockets = [dict(p, pole_up=p.get("pole_up", "")) for p in self.pockets]
        return bom_mod.pause_groups(live_pockets, include_missing)

    def gcode_plan(self) -> dict:
        """What the G-code step needs. Called from the slicing thread: plain data only."""
        with self.lock:
            groups = self.pause_groups()
            rows = bom_mod.bom(self.pockets, {m["id"]: m for m in self.library.all()})
            s = dict(self.settings)
        return {
            "version": self.plan_version,
            "pauses": [{"cavity_top": g["cavity_top"], "message": g["message"], "objects": g["objects"],
                        "items": [p["n"] for p in g["items"]]} for g in groups],
            "options": {"mode": s["pause_mode"], "park": s["park"], "park_x": s["park_x"], "park_y": s["park_y"],
                        "zhop": s["zhop"], "purge_mm": s["purge_mm"], "retract_mm": s["retract_mm"],
                        "message": s["message"], "bom_comments": s["bom_comments"]},
            "bom_lines": bom_mod.gcode_comment_lines(rows, groups) if rows else [],
        }

    def on_plate(self):
        """Pockets whose object is on the plate (all of them before the plate has been read)."""
        ids = {o["id"] for o in self.objects}
        return [p for p in self.pockets if not ids or p["object_id"] in ids]

    def bom(self):
        """The plan for this plate (pockets not yet added in Orca included, and flagged)."""
        here = self.on_plate()
        live_pockets = [dict(p, pole_up=p.get("pole_up", "")) for p in here]
        groups = bom_mod.pause_groups(live_pockets, True)
        rows = bom_mod.bom(here, {m["id"]: m for m in self.library.all()}, include_missing=True)
        return {"rows": rows, "pauses": [{"number": g["number"], "z": g["z"], "message": g["message"],
                                          "layer": self._layer_no(g["z"]), "objects": g["objects"],
                                          "pending": g["pending"]} for g in groups],
                "missing": [p["n"] for p in here if p.get("status") == "missing"],
                "total": sum(r["qty"] for r in rows)}

    def _layer_no(self, z):
        g = self.grid()
        return int(round((z - g.first) / g.h)) + 1

    def export_bom(self, fmt):
        b = self.bom()
        groups = self.pause_groups(include_missing=True)
        text = bom_mod.to_csv(b["rows"]) if fmt == "csv" else bom_mod.to_text(b["rows"], groups)
        name = f"magforge-bom-{time.strftime('%Y%m%d-%H%M%S')}.{'csv' if fmt == 'csv' else 'txt'}"
        path = os.path.join(self.dir, "exports", name)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        return {"path": path, "text": text, "name": name}

    # ---- calibration ----------------------------------------------------------------------
    def make_coupon(self, a):
        m = self.library.get(a["magnet_id"])
        if not m:
            raise CommandError("no_magnet", "Pick a magnet first.")
        fit = a.get("fit", "press")
        kind = magnet_footprint(m)[0]
        cl = self.clearance_for(fit, kind)
        pr = self.printer()
        steps = coupon_steps(cl.xy, int(a.get("count", 9)), float(a.get("step", 0.05)))
        model_steps = [s - pr["xy_hole_compensation"] for s in steps]
        mesh, layout = make_coupon(m, model_steps, fit, cl.z)
        for row, s in zip(layout, steps):
            row["clear"] = s
        name = f"MagForge coupon {_short_label(m).replace('×', 'x')} {fit}.stl"
        path = os.path.join(self.dir, "coupons", name)
        write_stl(path, mesh, "MagForge coupon")
        loaded, msg = (False, "")
        if a.get("load", True):
            try:
                loaded, msg = self.host.open_in_orca([path])
            except Exception as exc:  # never fatal
                loaded, msg = False, str(exc)
        return {"path": path, "layout": layout, "loaded": loaded, "load_msg": msg, "fit": fit, "kind": kind,
                "magnet": _short_label(m), "target": cl.to_dict()}

    def save_calibration(self, a):
        pr = self.printer()
        self.clear.set_calibrated(pr["printer"], pr["filament"], pr["filament_type"], a["fit"], a["kind"],
                                  float(a["clear"]), a.get("z"))
        return {"saved": True, "clearances": self.clearance_table()}

    def clearance_table(self):
        out = {}
        for fit in FIT_LABELS:
            out[fit] = {k: self.clearance_for(fit, k).to_dict() for k in ("round", "rect")}
        return out

    # ---- pause G-code fix -----------------------------------------------------------------
    def pause_presets(self):
        pr = self.printer()
        fl = pr["gcode_flavor"]
        key = "klipper" if "klipper" in fl else "bambu" if "bambu" in fl or "bbl" in fl else \
            "reprapfirmware" if "reprap" in fl else "marlin"
        return {"flavor": fl, "suggested": key, "presets": PAUSE_PRESETS, "current": pr["pause_gcode"]}

    def set_pause_gcode(self, value):
        value = (value or "").strip()
        if not value:
            raise CommandError("empty", "Pick or type a pause command.")
        ok, msg = self.host.set_printer_setting("machine_pause_gcode", value)
        return {"ok": ok, "message": msg}

    # ---- STL helpers ------------------------------------------------------------------------
    def pattern_stl(self, ns):
        """One STL with several pockets (same object), for a single Load."""
        ps = [self._pocket(n) for n in ns]
        oid = ps[0]["object_id"]
        if any(p["object_id"] != oid for p in ps):
            raise CommandError("mixed", "Pick pockets on one object.")
        from .meshio import read_stl, merge as mmerge
        meshes = []
        for p in ps:
            if not p.get("stl") or not os.path.exists(p["stl"]):
                raise CommandError("no_stl", f"Pocket {p['n']} has no STL. Edit it once to make one.")
            c = np.asarray(p["card"]["stl_position"], float)
            meshes.append(read_stl(p["stl"]).translated(c))
        m = mmerge(meshes)
        lo, hi = m.bbox()
        path = os.path.join(self.dir, "pockets", f"pockets-{'-'.join(str(n) for n in ns[:6])}.stl")
        write_stl(path, m.translated(-(lo + hi) / 2), "MagForge pockets")
        return {"path": path, "position": [round(float(x), 3) for x in (lo + hi) / 2]}


def _span_z(c) -> tuple:
    """Lowest and highest Z a cavity reaches (world frame)."""
    cz = float(c["centre"][2])
    az = abs(float(c["axis"][2]))
    if c["kind"] == "sphere":
        r_side, half = (c.get("d_fit") or c["d_usable"]) / 2, 0.0
    elif c["kind"] in ("round", "hex"):
        r_side, half = (c.get("d_fit") or c["d_usable"]) / 2, c["depth"] / 2
    else:
        r_side, half = math.hypot(c.get("length", 0), c.get("width", 0)) / 2, c["depth"] / 2
    reach = az * half + r_side * math.sqrt(max(0.0, 1 - az * az))
    return cz - reach, cz + reach


def _cavity_to(c, M) -> dict:
    """A cavity dict moved by a 4x4 matrix (points moved, directions turned). Sizes are kept."""
    M = np.asarray(M, float)
    R = M[:3, :3] / np.cbrt(max(abs(np.linalg.det(M[:3, :3])), 1e-12))
    out = dict(c)
    for k in ("centre", "opening", "floor"):
        if k in c:
            out[k] = (M[:3, :3] @ np.asarray(c[k], float) + M[:3, 3]).round(5).tolist()
    for k in ("axis", "open_dir", "u", "v", "xdir"):
        if k in c:
            d = R @ np.asarray(c[k], float)
            out[k] = (d / max(np.linalg.norm(d), 1e-12)).round(6).tolist()
    out.pop("best", None)
    out.pop("group", None)
    return out


def _pipeline_on(host) -> bool:
    """Is 'MagForge pauses' in the process preset's slicing pipeline plugins? (Orca runs only those.)"""
    getter = getattr(host, "config_raw", None)
    v = getter("slicing_pipeline_plugin") if getter else host.config("slicing_pipeline_plugin")
    if v is None:
        return True  # unknown (older Orca): do not nag
    items = v if isinstance(v, (list, tuple)) else re.split(r"[;,\s]+", str(v).replace("MagForge pauses", "MagForge_pauses"))
    return any("MagForge pauses" in str(x) or "MagForge_pauses" in str(x) for x in items)


def _unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def struct_pack(nv, nf):
    import struct
    return struct.pack("<II", nv, nf)


def _short_label(m):
    lab = magnet_label(m)
    if m.get("source") == "user" and m.get("name"):
        return m["name"]
    return lab


def _best(res):
    """Best suggestion: a snug fit; else a loose fit of the right shape; else the closest same-shape magnet
    that is a little tight (so the user can enlarge the hole); else anything that goes in."""
    odd = lambda r: "touches at the corners" in r["note"] or "can move" in r["note"]
    order = [("snug", lambda r: True), ("loose", lambda r: not odd(r) and r["clear"] <= r["target"] + 0.25),
             ("tight", lambda r: not odd(r) and r["clear"] >= -0.05), ("loose", lambda r: not odd(r)),
             ("loose", lambda r: True), ("tight", lambda r: True)]
    for k, ok in order:
        for r in res[k]:
            if ok(r):
                return {"verdict": k, "label": r["label"], "clear": r["clear"], "magnet_id": r["magnet"]["id"],
                        "spare_depth": r["spare_depth"], "note": r["note"]}
    return None


def safe_call(fn, *a, **kw):
    """Run fn; turn any exception into (None, {code, detail}) and keep the traceback for the log."""
    try:
        return fn(*a, **kw), None
    except CommandError as exc:
        return None, {"code": exc.code, "detail": exc.detail}
    except ValidationError as exc:
        return None, {"code": "invalid", "detail": str(exc)}
    except Exception as exc:
        return None, {"code": "internal", "detail": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
