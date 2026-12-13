"""Magnet library: the generated catalogue plus the user's own magnets (My Magnets)."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import time
import uuid

from . import assets
from .match import magnet_footprint, magnet_label

SHAPES = {
    "disc": ("d", "t"),
    "rod": ("d", "t"),
    "block": ("l", "w", "h"),
    "cube": ("a",),
    "ring": ("od", "id", "t"),
    "cs_ring": ("od", "t", "cs_angle", "screw"),
    "cs_block": ("l", "w", "h", "cs_angle", "screw"),
    "sphere": ("d",),
    "arc": ("ro", "ri", "angle", "h"),
    "pot": ("d", "h", "mount"),
}
TEXT_DIMS = {"screw", "mount"}
SHAPE_ORDER = {"disc": 0, "block": 1, "ring": 2, "cs_ring": 3, "cube": 4, "rod": 5, "sphere": 6, "cs_block": 7,
               "pot": 8, "arc": 9}
SHAPE_LABELS = {
    "disc": "Disc", "rod": "Rod", "block": "Block", "cube": "Cube", "ring": "Ring",
    "cs_ring": "Countersunk ring", "cs_block": "Countersunk block", "sphere": "Sphere",
    "arc": "Arc / segment", "pot": "Pot / cup",
}
MATERIALS = ("NdFeB", "Ferrite", "SmCo")
MAGNETISATION = ("axial", "diametric", "through_thickness")
CSV_FIELDS = ["id", "name", "shape", "d", "t", "l", "w", "h", "a", "od", "id_mm", "cs_angle", "screw", "ro", "ri",
              "angle", "mount", "tol", "material", "grade", "coating", "magnetisation", "pull_kg_est", "tags",
              "favourite", "notes"]


class ValidationError(ValueError):
    pass


def _num(v, name):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be a number")
    if not (0 < x <= 500):
        raise ValidationError(f"{name} must be between 0 and 500 mm")
    return round(x, 4)


def validate(m: dict, user: bool = True) -> dict:
    """Clean one magnet entry; raises ValidationError with a plain message."""
    if not isinstance(m, dict):
        raise ValidationError("not an object")
    shape = str(m.get("shape", "")).strip().lower()
    if shape not in SHAPES:
        raise ValidationError(f"unknown shape {shape!r}")
    dims_in = m.get("dims") or {}
    dims = {}
    for k in SHAPES[shape]:
        v = dims_in.get(k, m.get("id_mm") if k == "id" else m.get(k))
        if k in TEXT_DIMS:
            dims[k] = str(v or "").strip()[:20]
        elif k == "cs_angle":
            dims[k] = float(v or 90)
        elif k == "angle":
            a = float(v or 0)
            if not 1 <= a <= 360:
                raise ValidationError("arc angle must be 1-360°")
            dims[k] = a
        else:
            dims[k] = _num(v, k)
    if shape == "ring" and dims["id"] >= dims["od"]:
        raise ValidationError("ring inner diameter must be smaller than the outer")
    if shape == "arc" and dims["ri"] >= dims["ro"]:
        raise ValidationError("arc inner radius must be smaller than the outer")
    if shape == "disc" and dims["t"] > dims["d"]:
        shape = "rod"
    out = {
        "id": str(m.get("id") or "")[:60],
        "shape": shape,
        "dims": dims,
        "tol": max(0.0, min(1.0, float(m.get("tol", 0.05) or 0.0))),
        "material": m.get("material") if m.get("material") in MATERIALS else "NdFeB",
        "grade": str(m.get("grade") or ("N52" if m.get("material", "NdFeB") == "NdFeB" else "Y30"))[:12],
        "coating": str(m.get("coating") or "NiCuNi")[:20],
        "magnetisation": m.get("magnetisation") if m.get("magnetisation") in MAGNETISATION else "axial",
        "tags": [str(t).strip().lower()[:24] for t in (m.get("tags") or []) if str(t).strip()][:12],
        "name": str(m.get("name") or "")[:80],
        "notes": str(m.get("notes") or "")[:300],
        "favourite": bool(m.get("favourite")),
    }
    if m.get("pull_kg_est") not in (None, ""):
        try:
            out["pull_kg_est"] = round(max(0.0, float(m["pull_kg_est"])), 3)
            out["pull_is_estimate"] = True
        except (TypeError, ValueError):
            pass
    if m.get("grades"):
        out["grades"] = list(m["grades"])[:12]
    out["source"] = "user" if user else "catalogue"
    if user and not out["id"].startswith("u-"):
        out["id"] = "u-" + uuid.uuid4().hex[:10]
    magnet_footprint(out)  # final shape check
    return out


def text_key(m: dict) -> str:
    d = m["dims"]
    nums = "x".join(f"{d[k]:g}" for k in SHAPES[m["shape"]] if k in d and not isinstance(d[k], str)
                    and k not in ("cs_angle", "angle"))
    return " ".join([nums, m["shape"], SHAPE_LABELS[m["shape"]].lower(), m.get("grade", ""), m.get("material", ""),
                     m.get("name", ""), " ".join(m.get("tags", [])), m.get("dims", {}).get("screw", "")]).lower()


def main_size(m: dict) -> float:
    _, sizes, _ = magnet_footprint(m)
    return sizes[0]


class Library:
    def __init__(self, storage_dir: str | None):
        cat = json.loads(assets.text("data/magnets.json"))
        self.catalogue_version = cat.get("version", "?")
        self.catalogue = cat["magnets"]
        for m in self.catalogue:
            m["source"] = "catalogue"
        self.path = os.path.join(storage_dir, "my_magnets.json") if storage_dir else None
        self._lock = threading.Lock()
        self.user: list[dict] = []
        self.pins: set[str] = set()   # catalogue favourites
        self.load_user()

    # ---- persistence -------------------------------------------------
    def load_user(self):
        if not self.path or not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
            self.user = [validate(m) for m in d.get("magnets", []) if isinstance(m, dict)]
            self.pins = set(d.get("pinned_catalogue", []))
        except (OSError, ValueError):
            # keep a copy of an unreadable file rather than losing it
            try:
                os.replace(self.path, self.path + f".broken-{int(time.time())}")
            except OSError:
                pass

    def save_user(self):
        if not self.path:
            return
        with self._lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"format": "magforge-my-magnets/1", "magnets": self.user,
                           "pinned_catalogue": sorted(self.pins)}, fh, indent=1)
            os.replace(tmp, self.path)

    # ---- queries -------------------------------------------------------
    def all(self) -> list[dict]:
        out = []
        for m in self.user:
            out.append(m)
        for m in self.catalogue:
            if m["id"] in self.pins:
                m = dict(m, favourite=True)
            out.append(m)
        return out

    def get(self, mid: str) -> dict | None:
        for m in self.user:
            if m["id"] == mid:
                return m
        for m in self.catalogue:
            if m["id"] == mid:
                return dict(m, favourite=m["id"] in self.pins)
        return None

    def search(self, text="", shapes=None, size_min=None, size_max=None, grade=None, material=None, tag=None,
               source=None, favourites_only=False, offset=0, limit=200) -> dict:
        terms = [t for t in re.split(r"\s+", (text or "").lower().replace("×", "x").replace("*", "x")) if t]
        res = []
        for m in self.all():
            if shapes and m["shape"] not in shapes:
                continue
            if source and m.get("source") != source:
                continue
            if favourites_only and not m.get("favourite"):
                continue
            if grade and m.get("grade", "").upper() != grade.upper() and grade.upper() not in [g.upper() for g in m.get("grades", [])]:
                continue
            if material and m.get("material") != material:
                continue
            if tag and tag not in m.get("tags", []):
                continue
            ms = main_size(m)
            if size_min not in (None, "") and ms < float(size_min):
                continue
            if size_max not in (None, "") and ms > float(size_max):
                continue
            if terms:
                key = text_key(m)
                if not all(t in key for t in terms):
                    continue
            res.append(m)
        res.sort(key=lambda m: (not m.get("favourite"), m.get("source") != "user", "popular" not in m.get("tags", []),
                                SHAPE_ORDER.get(m["shape"], 99), main_size(m), magnet_footprint(m)[2]))
        total = len(res)
        page = [dict(m, label=(f"{m['name']} ({magnet_label(m)})" if m.get("name") else magnet_label(m)))
                for m in res[offset:offset + limit]]
        return {"total": total, "items": page}

    # ---- edits ---------------------------------------------------------
    def add(self, m: dict) -> dict:
        m = dict(m)
        m["id"] = ""
        v = validate(m)
        self.user.append(v)
        self.save_user()
        return v

    def update(self, mid: str, m: dict) -> dict:
        for i, old in enumerate(self.user):
            if old["id"] == mid:
                m = dict(m, id=mid)
                v = validate(m)
                v["id"] = mid
                self.user[i] = v
                self.save_user()
                return v
        raise ValidationError("only your own magnets can be edited; duplicate a catalogue magnet first")

    def duplicate(self, mid: str) -> dict:
        src = self.get(mid)
        if not src:
            raise ValidationError("magnet not found")
        copy = dict(src, id="", name=(src.get("name") or magnet_label(src)) + " (copy)", favourite=False)
        copy["tags"] = [t for t in src.get("tags", []) if t != "popular"]
        return self.add(copy)

    def delete(self, mid: str):
        before = len(self.user)
        self.user = [m for m in self.user if m["id"] != mid]
        if len(self.user) == before:
            raise ValidationError("only your own magnets can be deleted")
        self.save_user()

    def set_favourite(self, mid: str, on: bool):
        for m in self.user:
            if m["id"] == mid:
                m["favourite"] = bool(on)
                self.save_user()
                return
        if any(m["id"] == mid for m in self.catalogue):
            (self.pins.add if on else self.pins.discard)(mid)
            self.save_user()
            return
        raise ValidationError("magnet not found")

    # ---- import / export -----------------------------------------------
    def export_json(self) -> str:
        return json.dumps({"format": "magforge-my-magnets/1", "magnets": self.user}, indent=1)

    def export_csv(self) -> str:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
        w.writeheader()
        for m in self.user:
            row = {k: "" for k in CSV_FIELDS}
            row.update({k: m.get(k, "") for k in ("id", "name", "shape", "tol", "material", "grade", "coating",
                                                    "magnetisation", "notes")})
            for k, v in m["dims"].items():
                row["id_mm" if k == "id" else k] = v
            row["pull_kg_est"] = m.get("pull_kg_est", "")
            row["tags"] = ";".join(m.get("tags", []))
            row["favourite"] = "yes" if m.get("favourite") else ""
            w.writerow(row)
        return buf.getvalue()

    def import_text(self, text: str, filename: str = "") -> dict:
        """JSON or CSV. Returns {"added": n, "errors": ["row 3: ...", ...]}. Never replaces existing magnets."""
        rows = []
        t = text.lstrip("﻿").strip()
        if filename.lower().endswith(".json") or t.startswith("{") or t.startswith("["):
            d = json.loads(t)
            rows = d.get("magnets", []) if isinstance(d, dict) else d
        else:
            for r in csv.DictReader(io.StringIO(t)):
                r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
                r["tags"] = [x for x in re.split(r"[;,]", r.get("tags", "")) if x]
                r["favourite"] = r.get("favourite", "").lower() in ("1", "yes", "true", "y")
                rows.append({k: v for k, v in r.items() if v not in ("", None)})
        added, errors = 0, []
        for i, r in enumerate(rows, start=1):
            try:
                v = validate(dict(r, id=""))
                self.user.append(v)
                added += 1
            except (ValidationError, ValueError, KeyError, TypeError) as exc:
                errors.append(f"row {i}: {exc}")
        if added:
            self.save_user()
        return {"added": added, "errors": errors[:50]}
