"""Bill of materials and pause groups from the planned (and checked) pockets."""
from __future__ import annotations

import csv
import io

from .layers import group_pauses


def pause_groups(pockets: list[dict], include_missing: bool = False) -> list[dict]:
    """Sealed, unblocked pockets grouped by pause Z. Each group gets a number and a message.
    Pockets whose negative part is not in Orca yet are left out unless include_missing."""
    items = [p for p in pockets if p.get("fit") == "sealed" and p.get("pause_z") is not None and not p.get("blocked")
             and (include_missing or p.get("status", "ok") != "missing")]
    groups = group_pauses(items, key="pause_z")
    total = len(groups)
    for i, g in enumerate(groups, start=1):
        g["number"] = i
        g["message"] = pause_message(g["items"], i, total)
        g["cavity_top"] = max(p["cavity_world"][1] for p in g["items"])
        g["objects"] = sorted({p["object_name"] for p in g["items"]})
        g["pending"] = [p["n"] for p in g["items"] if p.get("status") == "missing"]
    return groups


def _count_by_label(items):
    out = {}
    for p in items:
        k = p["label"]
        out.setdefault(k, {"n": 0, "N": 0, "S": 0, "ids": []})
        q = p.get("instances", 1)
        out[k]["n"] += q
        up = p.get("pole_up", "")
        if up in ("N", "S"):
            out[k][up] += q
        out[k]["ids"].append(p["n"])
    return out


def _ids(ids):
    ids = sorted(ids)
    if len(ids) > 2 and ids == list(range(ids[0], ids[-1] + 1)):
        return f"{ids[0]}–{ids[-1]}"
    return ", ".join(str(i) for i in ids)


def pause_message(items, number, total) -> str:
    parts = []
    for label, c in _count_by_label(items).items():
        pol = []
        if c["N"]:
            pol.append(f"{c['N']} N side UP")
        if c["S"]:
            pol.append(f"{c['S']} S side UP")
        s = f"{c['n']} x {label}"
        if pol:
            s += " (" + ", ".join(pol) + ")"
        s += f" - magnet {_ids(c['ids'])}" if len(c["ids"]) == 1 else f" - magnets {_ids(c['ids'])}"
        parts.append(s)
    return f"MagForge pause {number}/{total}: insert " + "; ".join(parts)


def bom(pockets: list[dict], magnets_by_id: dict, include_missing: bool = False) -> list[dict]:
    groups = pause_groups(pockets, include_missing)
    pause_of = {}
    for g in groups:
        for p in g["items"]:
            pause_of[p["n"]] = g
    rows = {}
    for p in pockets:
        if p.get("blocked") or (p.get("status") == "missing" and not include_missing):
            continue
        m = magnets_by_id.get(p["magnet_id"], {})
        key = (p["magnet_id"], p["fit"])
        r = rows.setdefault(key, {"magnet": p["label"], "shape": m.get("shape", ""), "grade": m.get("grade", ""),
                                  "material": m.get("material", ""), "fit": p["fit"], "qty": 0, "n_up": 0, "s_up": 0,
                                  "pockets": [], "pauses": set(), "objects": set(),
                                  "pull_kg_est": m.get("pull_kg_est")})
        q = p.get("instances", 1)
        r["qty"] += q
        if p.get("pole_up") == "N":
            r["n_up"] += q
        elif p.get("pole_up") == "S":
            r["s_up"] += q
        r["pockets"].append(p["n"])
        r["objects"].add(p["object_name"])
        g = pause_of.get(p["n"])
        if g:
            r["pauses"].add(f"#{g['number']} @ Z{g['z']:g}")
    out = []
    for r in rows.values():
        r["pockets"] = _ids(r["pockets"])
        r["pauses"] = ", ".join(sorted(r["pauses"])) or ("none (open)" if r["fit"] != "sealed" else "")
        r["objects"] = ", ".join(sorted(r["objects"]))
        pol = []
        if r["n_up"]:
            pol.append(f"{r['n_up']} N up")
        if r["s_up"]:
            pol.append(f"{r['s_up']} S up")
        r["polarity"] = ", ".join(pol)
        out.append(r)
    out.sort(key=lambda r: (r["fit"] != "sealed", r["magnet"]))
    return out


FIELDS = ["magnet", "shape", "grade", "material", "qty", "fit", "polarity", "pauses", "pockets", "objects"]


def to_csv(rows) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def to_text(rows, groups) -> str:
    L = ["MagForge bill of materials", ""]
    total = sum(r["qty"] for r in rows)
    for r in rows:
        line = f"{r['qty']:>3} x {r['magnet']}  [{r['grade']} {r['material']}]  {r['fit']}"
        if r["polarity"]:
            line += f"  ({r['polarity']})"
        if r["pauses"]:
            line += f"  pause {r['pauses']}"
        L.append(line)
    L += ["", f"Total magnets: {total}", ""]
    if groups:
        L.append("Pauses:")
        for g in groups:
            L.append(f"  #{g['number']} at Z {g['z']:g} mm: {g['message']}")
    return "\n".join(L) + "\n"


def gcode_comment_lines(rows, groups) -> list[str]:
    return ["MAGFORGE BOM: " + ln for ln in to_text(rows, groups).splitlines() if ln.strip()]
