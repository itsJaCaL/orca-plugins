"""Generate src/magforge/data/magnets.json from the standard retail size series (see SOURCES.md).

Run:  python tools/build_catalogue.py
The output is deterministic, so a diff shows exactly what changed.
"""
from __future__ import annotations

import json
import math
import os

OUT = os.path.join(os.path.dirname(__file__), "..", "src", "magforge", "data", "magnets.json")
VERSION = "2026.11.1"

NDFEB_GRADES = ["N35", "N38", "N42", "N45", "N48", "N50", "N52"]
BR = {"N35": 1.19, "N38": 1.24, "N42": 1.30, "N45": 1.34, "N48": 1.39, "N50": 1.42, "N52": 1.45,
      "Y30": 0.39, "Y35": 0.42, "C8": 0.39, "SmCo 2:17": 1.08}
MU0 = 4e-7 * math.pi
K_EMPIRICAL = 3.8   # fitted to typical published pull figures for 6x3, 10x3, 20x5 N52 discs on 10 mm steel

POPULAR_DISCS = {(2, 1), (3, 1), (3, 1.5), (3, 2), (4, 1), (4, 2), (4, 3), (5, 1), (5, 2), (5, 3), (6, 1), (6, 2),
                 (6, 3), (8, 1), (8, 2), (8, 3), (8, 4), (10, 1), (10, 2), (10, 3), (10, 5), (12, 2), (12, 3),
                 (12, 5), (15, 2), (15, 3), (15, 5), (20, 2), (20, 3), (20, 5), (25, 3), (25, 5), (6, 4), (6, 5),
                 (10, 4), (12, 4), (5, 4), (5, 5), (4, 4)}
TABLETOP_DISCS = {(2, 1), (3, 1), (3, 2), (4, 2), (5, 1), (5, 2), (5, 3), (6, 2), (6, 3), (8, 3), (8, 2), (10, 2)}
POPULAR_BLOCKS = {(10, 5, 2), (10, 5, 3), (10, 10, 3), (20, 10, 2), (20, 10, 3), (20, 10, 5), (15, 10, 3),
                  (25, 10, 5), (10, 3, 2), (5, 5, 2), (40, 10, 5)}
POPULAR_CUBES = {5, 10}
POPULAR_RINGS = {(10, 3, 2), (10, 5, 3), (12, 6, 3), (15, 5, 3)}
POPULAR_CS = {(10, 3, "M3"), (12, 4, "M3"), (15, 4, "M3"), (20, 5, "M4")}


def disc_pull_kg(d, t, br):
    r = d / 2
    bs = br / 2 * (t / math.sqrt(r * r + t * t))
    area = math.pi * (r / 1000) ** 2
    return bs * bs * area / (2 * MU0) * K_EMPIRICAL / 9.81


def entry(id_, shape, dims, material="NdFeB", grade="N52", magnetisation="axial", tags=(), tol=None,
          coating=None, pull=None, grades=None):
    if tol is None:
        biggest = max(v for v in dims.values() if isinstance(v, (int, float)) and v < 400)
        tol = 0.05 if biggest <= 25 else 0.1
    e = {"id": id_, "shape": shape, "dims": dims, "tol": tol, "material": material, "grade": grade,
         "coating": coating or ("NiCuNi" if material == "NdFeB" else "none" if material == "Ferrite" else "none"),
         "magnetisation": magnetisation, "tags": sorted(set(tags))}
    if grades:
        e["grades"] = grades
    if pull is not None:
        e["pull_kg_est"] = round(pull, 2)
        e["pull_is_estimate"] = True
    return e


def g(x):
    return f"{x:g}".replace(".", "p")


def build():
    out = []
    # ---- discs and rods (NdFeB) ----
    diam = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 18, 20, 22, 25, 26, 27, 30, 32, 35, 40,
            45, 50]
    thick = [0.5, 0.8, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]
    for d in diam:
        for t in thick:
            if t > d:
                continue
            if t < d / 20 and not (d <= 12 and t >= 0.5):
                continue
            if t == 0.5 and d > 10:
                continue
            if t == 0.8 and d not in (2, 3, 4, 5, 6, 8, 10):
                continue
            if t in (1, 1.5) and d > 30:
                continue
            if t == 2.5 and d not in (5, 8, 10, 12, 15, 20):
                continue
            if t >= 6 and d < 8:
                continue
            if t >= 8 and d < 12:
                continue
            tags = []
            if (d, t) in POPULAR_DISCS:
                tags.append("popular")
            if (d, t) in TABLETOP_DISCS:
                tags.append("tabletop")
            out.append(entry(f"disc-{g(d)}x{g(t)}", "disc", {"d": d, "t": t}, tags=tags,
                             pull=disc_pull_kg(d, t, BR["N52"]), grades=NDFEB_GRADES))
    for d in [1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20]:
        for ln in [2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50]:
            if ln <= d or ln > 12 * d or (d >= 10 and ln < 1.2 * d):
                continue
            if ln > 30 and d < 4:
                continue
            tags = ["popular"] if (d, ln) in {(3, 5), (4, 10), (5, 10), (6, 10), (8, 10), (10, 20), (3, 6)} else []
            out.append(entry(f"rod-{g(d)}x{g(ln)}", "rod", {"d": d, "t": ln}, tags=tags,
                             pull=disc_pull_kg(d, min(ln, 2 * d), BR["N52"]), grades=NDFEB_GRADES))
    # ---- blocks ----
    lengths = [5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60]
    widths = [2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30]
    heights = [1, 1.5, 2, 3, 4, 5, 6, 8, 10]
    for L in lengths:
        for W in widths:
            if W > L or W < L / 6:
                continue
            for H in heights:
                if H > W or H < W / 8 or H > 10:
                    continue
                if H == 1.5 and L > 20:
                    continue
                if L >= 40 and H < 2:
                    continue
                if W == L and H == W:
                    continue  # cubes below
                if (L, W) not in {(5, 2), (5, 3), (5, 5), (6, 3), (8, 4), (10, 2), (10, 3), (10, 4), (10, 5),
                                  (10, 10), (12, 6), (12, 12), (15, 5), (15, 10), (15, 15), (20, 5), (20, 10),
                                  (20, 15), (20, 20), (25, 10), (25, 25), (30, 10), (30, 15), (30, 20), (40, 10),
                                  (40, 20), (50, 10), (50, 25), (60, 10), (8, 8), (6, 6), (12, 4), (25, 5), (30, 5),
                                  (40, 5)}:
                    continue
                tags = ["popular"] if (L, W, H) in POPULAR_BLOCKS else []
                deq = math.sqrt(4 * L * W / math.pi)
                out.append(entry(f"block-{g(L)}x{g(W)}x{g(H)}", "block", {"l": L, "w": W, "h": H}, tags=tags,
                                 magnetisation="through_thickness", pull=disc_pull_kg(deq, H, BR["N52"]),
                                 grades=NDFEB_GRADES))
    for a in [1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30]:
        deq = math.sqrt(4 * a * a / math.pi)
        out.append(entry(f"cube-{g(a)}", "cube", {"a": a}, tags=["popular"] if a in POPULAR_CUBES else [],
                         magnetisation="through_thickness", pull=disc_pull_kg(deq, a, BR["N52"]), grades=NDFEB_GRADES))
    # ---- rings ----
    for od in [5, 6, 8, 10, 12, 14, 15, 16, 18, 20, 22, 25, 30, 40, 50]:
        for id_ in [1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 15, 20, 30]:
            if id_ > od - 2.5 or id_ < od / 6:
                continue
            for t in [1, 1.5, 2, 3, 4, 5, 6, 10]:
                if t > od / 2 or (t <= 1.5 and od > 15) or (t >= 6 and od < 15):
                    continue
                if (od, id_) not in {(5, 2), (6, 2), (6, 3), (8, 3), (8, 4), (10, 3), (10, 4), (10, 5), (12, 4),
                                     (12, 5), (12, 6), (14, 6), (15, 5), (15, 6), (15, 8), (16, 8), (18, 8), (20, 5),
                                     (20, 6), (20, 8), (20, 10), (22, 10), (25, 8), (25, 10), (25, 12), (30, 10),
                                     (30, 15), (40, 20), (50, 30), (8, 2), (10, 2), (6, 2.5)}:
                    continue
                area = math.pi / 4 * (od * od - id_ * id_)
                deq = math.sqrt(4 * area / math.pi)
                out.append(entry(f"ring-{g(od)}x{g(id_)}x{g(t)}", "ring", {"od": od, "id": id_, "t": t},
                                 tags=["popular"] if (od, id_, t) in POPULAR_RINGS else [],
                                 pull=disc_pull_kg(deq, t, BR["N52"]) * 0.8, grades=NDFEB_GRADES))
    # ---- countersunk rings (90 degrees) ----
    cs = {"M2": [(6, 2), (6, 3), (8, 2), (8, 3), (10, 2), (10, 3)],
          "M3": [(8, 3), (10, 3), (10, 4), (12, 3), (12, 4), (15, 3), (15, 4), (15, 5), (20, 3), (20, 4)],
          "M4": [(12, 4), (15, 4), (15, 5), (20, 4), (20, 5), (25, 5), (30, 5)],
          "M5": [(20, 5), (25, 5), (25, 6), (30, 6)],
          "M6": [(25, 6), (30, 6), (40, 8), (40, 10)]}
    for screw, sizes in cs.items():
        for od, t in sizes:
            tags = ["popular"] if (od, t, screw) in POPULAR_CS else []
            out.append(entry(f"csring-{g(od)}x{g(t)}-{screw.lower()}", "cs_ring",
                             {"od": od, "t": t, "cs_angle": 90, "screw": screw}, tags=tags,
                             pull=disc_pull_kg(od, t, BR["N52"]) * 0.75, grades=NDFEB_GRADES))
    for L, W, H, screw in [(10, 10, 3, "M3"), (15, 10, 3, "M3"), (20, 10, 3, "M3"), (20, 10, 4, "M4"),
                           (20, 10, 5, "M4"), (25, 10, 5, "M4"), (30, 10, 5, "M4"), (40, 10, 4, "M4"),
                           (40, 10, 5, "M4"), (40, 20, 5, "M5"), (50, 10, 5, "M4"), (60, 10, 5, "M4")]:
        deq = math.sqrt(4 * L * W / math.pi)
        out.append(entry(f"csblock-{g(L)}x{g(W)}x{g(H)}-{screw.lower()}", "cs_block",
                         {"l": L, "w": W, "h": H, "cs_angle": 90, "screw": screw},
                         magnetisation="through_thickness", pull=disc_pull_kg(deq, H, BR["N52"]) * 0.8,
                         grades=NDFEB_GRADES))
    # ---- spheres ----
    for d in [3, 4, 5, 6, 8, 10, 12, 12.7, 15, 19, 20, 25]:
        out.append(entry(f"sphere-{g(d)}", "sphere", {"d": d}, magnetisation="diametric", grade="N42",
                         tags=["popular"] if d in (5, 10) else [], pull=disc_pull_kg(d, d * 0.8, BR["N42"]) * 0.4,
                         grades=["N35", "N38", "N42", "N45", "N52"]))
    # ---- pots (steel cup, NdFeB core) ----
    for d, h, mounts in [(10, 4.5, ("cs", "thread_m3")), (12, 4.5, ("cs", "thread_m3")), (13, 4.5, ("cs", "thread_m3")),
                         (16, 5, ("cs", "thread_m3")), (20, 7, ("cs", "thread_m4")), (25, 8, ("cs", "thread_m4")),
                         (32, 8, ("cs", "thread_m5")), (36, 8, ("cs", "thread_m5")), (42, 9, ("cs", "thread_m6")),
                         (48, 11.5, ("cs", "thread_m8")), (60, 15, ("cs", "thread_m8")), (16, 4.5, ("through",)),
                         (20, 6, ("through",)), (25, 7, ("through",))]:
        for mnt in mounts:
            out.append(entry(f"pot-{g(d)}x{g(h)}-{mnt}", "pot", {"d": d, "h": h, "mount": mnt}, grade="N38",
                             coating="NiCuNi", pull=disc_pull_kg(d, h, BR["N38"]) * 2.5,
                             tags=["popular"] if (d, mnt) in {(16, "cs"), (20, "cs"), (25, "cs")} else []))
    # ---- arcs ----
    for ro, ri, ang, h in [(10, 7, 45, 5), (15, 11, 30, 5), (20, 15, 45, 10), (25, 20, 30, 10), (30, 25, 45, 10)]:
        out.append(entry(f"arc-r{g(ro)}-{g(ri)}-{g(ang)}x{g(h)}", "arc", {"ro": ro, "ri": ri, "angle": ang, "h": h},
                         magnetisation="diametric", grades=NDFEB_GRADES))
    # ---- ferrite ----
    for d, t in [(10, 3), (10, 5), (12, 4), (15, 3), (15, 5), (18, 5), (20, 5), (20, 10), (22, 5), (25, 5), (25, 6),
                 (30, 5), (30, 10), (40, 10), (45, 10), (50, 10)]:
        out.append(entry(f"ferrite-disc-{g(d)}x{g(t)}", "disc", {"d": d, "t": t}, material="Ferrite", grade="Y30",
                         pull=disc_pull_kg(d, t, BR["Y30"]), tol=0.2, grades=["Y30", "Y35", "C8"]))
    for L, W, H in [(10, 5, 3), (20, 10, 5), (25, 15, 5), (30, 20, 5), (40, 20, 10), (40, 25, 10), (50, 25, 10),
                    (60, 20, 10), (100, 20, 10)]:
        deq = math.sqrt(4 * L * W / math.pi)
        out.append(entry(f"ferrite-block-{g(L)}x{g(W)}x{g(H)}", "block", {"l": L, "w": W, "h": H}, material="Ferrite",
                         grade="Y30", magnetisation="through_thickness", tol=0.3,
                         pull=disc_pull_kg(deq, H, BR["Y30"]), grades=["Y30", "Y35", "C8"]))
    for od, id_, t in [(15, 6, 5), (20, 8, 5), (25, 10, 5), (30, 15, 5), (40, 20, 8), (60, 32, 10)]:
        out.append(entry(f"ferrite-ring-{g(od)}x{g(id_)}x{g(t)}", "ring", {"od": od, "id": id_, "t": t},
                         material="Ferrite", grade="Y30", tol=0.3, grades=["Y30", "Y35", "C8"]))
    # ---- SmCo (high temperature) ----
    for d, t in [(3, 1), (5, 2), (6, 3), (8, 3), (10, 3), (10, 5), (12, 5), (15, 5), (20, 5)]:
        out.append(entry(f"smco-disc-{g(d)}x{g(t)}", "disc", {"d": d, "t": t}, material="SmCo", grade="SmCo 2:17",
                         coating="none", pull=disc_pull_kg(d, t, BR["SmCo 2:17"]), tags=["high-temp"]))
    ids = [e["id"] for e in out]
    assert len(ids) == len(set(ids)), "duplicate ids"
    return out


def main():
    mags = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"format": "magforge-catalogue/1", "version": VERSION,
                   "note": "Generated by tools/build_catalogue.py. Pull forces are rough estimates.",
                   "magnets": mags}, fh, indent=0, separators=(",", ":"))
    pop = sum("popular" in m["tags"] for m in mags)
    by = {}
    for m in mags:
        by[m["shape"] + ("" if m["material"] == "NdFeB" else f" ({m['material']})")] = by.get(
            m["shape"] + ("" if m["material"] == "NdFeB" else f" ({m['material']})"), 0) + 1
    print(f"{len(mags)} magnets, {pop} popular -> {os.path.relpath(OUT)}")
    for k, v in sorted(by.items()):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
