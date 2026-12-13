"""Make STL test models for trying MagForge in OrcaSlicer (not meant for printing).

    python tools/make_test_models.py

Writes into test_models/. Each file name says what MagForge should find.
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

from magforge.detect import describe, detect  # noqa: E402
from magforge.meshio import Mesh, merge, write_stl  # noqa: E402
from magforge.pocket import box  # noqa: E402
from magforge.solids import cell, rect_polygon, regular_polygon  # noqa: E402

OUT = os.path.join(ROOT, "test_models")


def uv_sphere(r, c, n=24):
    V = [[0, 0, r]]
    for i in range(1, n):
        th = math.pi * i / n
        for j in range(2 * n):
            ph = math.pi * j / n
            V.append([r * math.sin(th) * math.cos(ph), r * math.sin(th) * math.sin(ph), r * math.cos(th)])
    V.append([0, 0, -r])
    m, F = 2 * n, []
    for j in range(m):
        F.append((0, 1 + j, 1 + (j + 1) % m))
    for i in range(n - 2):
        a, b = 1 + i * m, 1 + (i + 1) * m
        for j in range(m):
            k = (j + 1) % m
            F += [(a + j, b + j, b + k), (a + j, b + k, a + k)]
    last, base = len(V) - 1, 1 + (n - 2) * m
    for j in range(m):
        F.append((last, base + (j + 1) % m, base + j))
    return Mesh(np.array(V) + np.asarray(c, float), np.array(F))


def tilt(m, deg):
    a = math.radians(deg)
    M = np.eye(4)
    M[:3, :3] = [[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]]
    m = m.transformed(M)
    return m.translated([0, 0, -m.bbox()[0][2]])


def tiles(hole, n=4, size=16, h=6, depth=3.1, gap=2.0):
    """n separate tiles in a row, each with one hole (tiles do not touch)."""
    step = size + gap
    return merge([cell(rect_polygon(size, size), hole, h, depth, centre=(i * step, 0)) for i in range(n)])


MODELS = {
    # name: (mesh, what MagForge should say)
    "01_blind_6x3_snug": (cell(rect_polygon(30, 30), regular_polygon(3.1, 64), 8, 3.1),
                          "one Ø6.2 x 3.1 blind hole: 6x3 disc fits snug"),
    "02_blind_lowpoly_8_sided": (cell(rect_polygon(30, 30), regular_polygon(3.1, 8, math.pi / 8), 8, 3.1),
                                 "8-sided hole, 6.2 across corners but only 5.7 across flats: 6x3 does NOT fit"),
    "03_rect_pocket_10x5x2": (cell(rect_polygon(30, 20), rect_polygon(10.2, 5.2), 6, 2.2),
                              "rectangular pocket: 10x5x2 block fits snug"),
    "04_hex_pocket_8AF": (cell(rect_polygon(30, 30), regular_polygon(4.1 / math.cos(math.pi / 6), 6), 8, 3.1),
                          "hex pocket 8.2 across flats: 8x3 disc"),
    "05_through_hole_10mm": (cell(rect_polygon(30, 30), regular_polygon(5.1, 64), 5, 5, "through"),
                             "Ø10.2 through hole: 10x5 / 10x3 disc (needs glue)"),
    "06_sealed_void_6x3": (cell(rect_polygon(40, 30), regular_polygon(3.1, 64), 12, (6.0, 9.2), "enclosed"),
                           "hidden Ø6.2 x 3.2 void inside: sealed 6x3, pause before Z 9.4"),
    "07_tilted_30deg_hole": (tilt(cell(rect_polygon(30, 30), regular_polygon(4.1, 64), 10, 3.1), 30),
                             "Ø8.2 hole tilted 30 degrees: 8x3 disc, open pocket only"),
    "08_sphere_void_10mm": (merge([box((30, 30, 20), (0, 0, 10)), uv_sphere(5.1, (0, 0, 10)).flipped()]),
                            "hidden Ø10.2 spherical void: 10 mm sphere magnet"),
    "09_lid_4x_6x2_tiles": (tiles(regular_polygon(3.1, 64), depth=2.1),
                            "4 separate tiles, each Ø6.2 x 2.1: 'all 4 matching holes', 6x2 disc"),
    "10_blank_block_40x30x12": (box((40, 30, 12), (0, 0, 6)),
                                "no holes: use it to add pockets, sealed, side slots, patterns"),
    "11_blank_lid_40x30x4": (box((40, 30, 4), (0, 0, 2)),
                             "no holes: the mate for 10 (try Mate... with opposite poles)"),
}


def main():
    os.makedirs(OUT, exist_ok=True)
    lines = ["# MagForge test models (for testing only, not for printing)", "",
             "| File | What MagForge should find |", "|---|---|"]
    for name, (mesh, expect) in MODELS.items():
        path = os.path.join(OUT, name + ".stl")
        write_stl(path, mesh, "MagForge test " + name)
        found = [describe(c) for c in detect(mesh)]
        print(f"{name:28s} {'; '.join(found) or 'no holes'}")
        lines.append(f"| `{name}.stl` | {expect} |")
    with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
