"""Fit types, clearance defaults, calibration storage and Orca's hole compensation.

All clearances are per side, in mm. A round pocket's diameter is magnet + 2 x clear_xy (+ 2 x tolerance).
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, asdict

FIT_TYPES = ("press", "glue", "sealed", "side_slot")

FIT_LABELS = {
    "press": "Press-fit (open recess)",
    "glue": "Glue-in (open recess)",
    "sealed": "Sealed inside (auto pause)",
    "side_slot": "Side slot (slides in, no pause)",
}

# Defaults for PLA, per side.
# A 6.2 mm hole for a 6 mm magnet (0.1 per side) is the classic press-fit; these are tuned around that.
DEFAULTS = {
    "press":     {"round": 0.08, "rect": 0.06, "z": 0.10},
    "glue":      {"round": 0.18, "rect": 0.15, "z": 0.15},
    "sealed":    {"round": 0.12, "rect": 0.10, "z": 0.20},
    "side_slot": {"round": 0.18, "rect": 0.15, "z": 0.20},
}

# Filament families shrink and ooze differently: added per side.
FILAMENT_ADJUST = {
    "PLA": 0.0, "PLA+": 0.0, "PETG": 0.05, "PCTG": 0.05, "ABS": 0.03, "ASA": 0.03,
    "TPU": 0.10, "PA": 0.05, "PC": 0.04, "HIPS": 0.03,
}

# Window either side of the target clearance for the "snug" verdict, per fit.
SNUG_WINDOW = {"press": (-0.07, 0.08), "glue": (-0.10, 0.12), "sealed": (-0.07, 0.15), "side_slot": (-0.07, 0.15)}
LOOSE_LIMIT = 0.6


def family(filament_type: str | None) -> str:
    t = (filament_type or "PLA").upper().strip()
    for key in sorted(FILAMENT_ADJUST, key=len, reverse=True):
        if t.startswith(key):
            return key
    return t


@dataclass
class Clearance:
    xy: float        # per side
    z: float
    source: str      # "calibrated", "calibrated (type)", "override", "default"

    def to_dict(self):
        return asdict(self)


class ClearanceStore:
    """calibration.json:
    {"printers": {"<printer>": {"override": {fit: {round, rect, z}},
                                "filaments": {"<filament preset>": {fit: {...}}},
                                "types": {"PETG": {fit: {...}}}}},
     "history": [...]}"""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self.data = {"printers": {}, "history": []}
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                d.setdefault("printers", {})
                d.setdefault("history", [])
                self.data = d
        except (OSError, ValueError):
            pass

    def save(self):
        with self._lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=1)
            os.replace(tmp, self.path)

    def lookup(self, printer: str, filament: str, filament_type: str, fit: str, kind: str) -> Clearance:
        """kind: "round" or "rect"."""
        kind = "rect" if kind == "rect" else "round"
        p = self.data["printers"].get(printer or "", {})
        fam = family(filament_type)
        for src, table in (("calibrated", p.get("filaments", {}).get(filament or "", {})),
                           ("calibrated (type)", p.get("types", {}).get(fam, {})),
                           ("override", p.get("override", {}))):
            entry = table.get(fit)
            if entry and kind in entry:
                return Clearance(float(entry[kind]), float(entry.get("z", DEFAULTS[fit]["z"])), src)
        d = DEFAULTS.get(fit, DEFAULTS["press"])
        adj = FILAMENT_ADJUST.get(fam, 0.03)
        return Clearance(round(d[kind] + adj, 3), d["z"], "default")

    def set_calibrated(self, printer, filament, filament_type, fit, kind, xy, z=None):
        kind = "rect" if kind == "rect" else "round"
        p = self.data["printers"].setdefault(printer or "", {})
        for table in (p.setdefault("filaments", {}).setdefault(filament or "", {}),
                      p.setdefault("types", {}).setdefault(family(filament_type), {})):
            e = table.setdefault(fit, {})
            e[kind] = round(float(xy), 3)
            if z is not None:
                e["z"] = round(float(z), 3)
        self.data["history"].append({"t": time.strftime("%Y-%m-%d %H:%M"), "printer": printer, "filament": filament,
                                     "fit": fit, "kind": kind, "xy": xy, "z": z})
        self.data["history"] = self.data["history"][-200:]
        self.save()

    def set_override(self, printer, fit, values: dict):
        p = self.data["printers"].setdefault(printer or "", {})
        p.setdefault("override", {})[fit] = {k: float(v) for k, v in values.items() if k in ("round", "rect", "z")}
        self.save()

    def clear_printer(self, printer):
        self.data["printers"].pop(printer or "", None)
        self.save()


def modelled_clearance(wanted_xy: float, xy_hole_compensation: float | None) -> float:
    """Orca grows every hole in the sliced layer by xy_hole_compensation (per side). A pocket's
    negative part becomes such a hole, so model it smaller by that amount to avoid counting it twice."""
    return round(wanted_xy - float(xy_hole_compensation or 0.0), 4)


def coupon_steps(target: float, count: int = 9, step: float = 0.05) -> list[float]:
    """Clearances for a calibration coupon, centred on the current target."""
    start = target - step * (count // 2)
    return [round(start + i * step, 3) for i in range(count)]
