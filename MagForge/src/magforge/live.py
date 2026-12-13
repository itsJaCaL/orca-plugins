"""Read Orca's live model (read-only) into plain numpy data, and match negative parts to planned pockets."""
from __future__ import annotations

import math
import re

import numpy as np

from .meshio import Mesh, merge

NAME_RE = re.compile(r"MagForge #(\d+)")


def _mat(m):
    a = np.asarray(m, dtype=np.float64)
    if a.shape == (4, 4):
        return a
    return np.eye(4)


def _vtype(vol) -> str:
    try:
        if vol.is_negative_volume():
            return "negative"
        if vol.is_modifier():
            return "modifier"
        if vol.is_model_part():
            return "model"
    except Exception:
        pass
    t = str(getattr(vol, "type", lambda: "")() if callable(getattr(vol, "type", None)) else "")
    t = t.lower()
    for k in ("negative", "modifier", "support", "model"):
        if k in t:
            return "negative" if k == "negative" else k
    return "other"


def snapshot(model, full: bool = True) -> list[dict]:
    """[{id, name, instances: [4x4], volumes: [{id, name, type, matrix, V, F}]}].
    full=False reads only the (small) negative-part meshes, for quick re-checks."""
    out = []
    for oi, obj in enumerate(model.objects()):
        try:
            name = obj.name
        except Exception:
            name = f"Object {oi + 1}"
        insts = []
        for inst in obj.instances():
            try:
                insts.append(_mat(inst.matrix()))
            except Exception:
                insts.append(np.eye(4))
        vols = []
        for vi, vol in enumerate(obj.volumes()):
            vtype = _vtype(vol)
            try:
                if not full and vtype != "negative":
                    raise LookupError
                mesh = vol.mesh()
                V = np.array(mesh.vertices(), dtype=np.float64).reshape(-1, 3)
                F = np.array(mesh.triangles(), dtype=np.int64).reshape(-1, 3)
            except Exception:
                V, F = np.zeros((0, 3)), np.zeros((0, 3), np.int64)
            try:
                vid = int(vol.id())
            except Exception:
                vid = vi
            vols.append({"index": vi, "id": vid, "name": getattr(vol, "name", f"Part {vi + 1}"), "type": vtype, "loaded": full or vtype == "negative",
                         "matrix": _mat(vol.matrix()), "V": V, "F": F})
        try:
            oid = int(obj.id())
        except Exception:
            oid = oi
        out.append({"index": oi, "id": oid, "name": name, "instances": insts or [np.eye(4)], "volumes": vols})
    return out


def object_mesh(obj: dict, types=("model",), frame="object") -> Mesh:
    """Merge the object's volumes of the given types, in object or world (first instance) frame."""
    parts = []
    for v in obj["volumes"]:
        if v["type"] not in types or len(v["F"]) == 0:
            continue
        parts.append(Mesh(v["V"], v["F"]).transformed(v["matrix"]))
    m = merge(parts)
    if frame == "world":
        m = m.transformed(obj["instances"][0])
    return m


def volume_mesh(obj: dict, vol: dict, frame="object") -> Mesh:
    m = Mesh(vol["V"], vol["F"]).transformed(vol["matrix"])
    if frame == "world":
        m = m.transformed(obj["instances"][0])
    return m


def measure_negative(obj: dict, vol: dict) -> dict:
    """Size and placement of a negative part in world (first instance) coordinates, by PCA of its
    vertices: works for Orca's Cylinder/Box primitives and loaded STLs."""
    m = volume_mesh(obj, vol, "world")
    V = m.V
    if len(V) < 4:
        return {}
    c = V.mean(axis=0)
    lo, hi = V.min(axis=0), V.max(axis=0)
    centre = (lo + hi) / 2
    # principal axes from the part matrix (columns) if it is a primitive; fall back to PCA
    R = (obj["instances"][0][:3, :3] @ vol["matrix"][:3, :3])
    axes = R / np.maximum(np.linalg.norm(R, axis=0), 1e-12)
    loc = (V - centre) @ axes
    size = loc.max(axis=0) - loc.min(axis=0)
    centre = centre + axes @ ((loc.max(axis=0) + loc.min(axis=0)) / 2)
    return {"centre": centre, "axes": axes, "size": size, "lo": lo, "hi": hi, "mesh": m}


def check_parts(pockets: list[dict], objects: list[dict], tol=0.06) -> dict:
    """Match each planned pocket to a negative part in its object. Sets pocket["status"]:
    "ok", "size" (wrong size), "moved", "missing". Returns {"unmatched": [negative parts not in the plan]}."""
    by_obj = {o["id"]: o for o in objects}
    used = set()
    for p in pockets:
        if p.get("source") == "existing":
            continue  # uses a hole that is already in the model: nothing to find
        p["status"], p["status_detail"], p["part"] = "missing", "", None
    unmatched = []
    for o in objects:
        negs = [v for v in o["volumes"] if v["type"] == "negative"]
        mine = [p for p in pockets if p["object_id"] == o["id"] and p.get("source") != "existing"]
        for v in negs:
            m = NAME_RE.search(v.get("name") or "")
            target = None
            if m:
                target = next((p for p in mine if p["n"] == int(m.group(1)) and p["part"] is None), None)
            meas = measure_negative(o, v)
            if not meas:
                continue
            if target is None:
                best, bd = None, 1e9
                for p in mine:
                    if p["part"] is not None:
                        continue
                    want = np.asarray(p["card"].get("world_centre") or p["point"], float)
                    d = float(np.linalg.norm(meas["centre"] - want))
                    if d < bd:
                        best, bd = p, d
                if best is not None and bd < max(2.0, 0.5 * max(best["footprint"] or [1])):
                    target = best
            if target is None:
                unmatched.append({"object_id": o["id"], "object_name": o["name"], "part": v["name"],
                                  "centre": meas["centre"].round(3).tolist(),
                                  "size": np.sort(meas["size"]).round(3).tolist()})
                continue
            target["part"] = v["name"]
            used.add((o["id"], v["index"]))
            _compare(target, meas, tol)
    for p in pockets:
        if p["object_id"] not in by_obj:
            p["status"], p["status_detail"] = "missing", "object not on the plate"
        elif p.get("source") == "existing":
            p["status"], p["status_detail"] = "ok", "the hole is already in the model"
    return {"unmatched": unmatched}


def _compare(p, meas, tol):
    card = p["card"]
    if card.get("primitive"):
        want_c = np.asarray(card["world_centre"], float) if card.get("world_centre") else None
        want_size = card.get("world_size")
    else:  # loaded STL: compare the bounding box in the object's axes
        want_c = np.asarray(card["stl_world_centre"], float) if card.get("stl_world_centre") else None
        want_size = card.get("stl_world_size")
    got = np.sort(meas["size"])
    detail = []
    status = "ok"
    if want_size:
        ws = np.sort(np.asarray(want_size, float))
        diff = got - ws
        worst = float(diff[np.argmax(np.abs(diff))])
        if abs(worst) > tol:
            status = "size"
            detail.append(f"{'too small' if worst < 0 else 'too big'} by {abs(worst):.2f} mm")
    if want_c is not None:
        d = float(np.linalg.norm(meas["centre"] - want_c))
        if d > max(0.1, tol * 2):
            status = "moved" if status == "ok" else status
            detail.append(f"off by {d:.2f} mm")
    p["status"] = status
    p["status_detail"] = "; ".join(detail) if detail else "matches"
