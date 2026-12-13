"""Calibration coupon: a strip of cells, each with one pocket at a stepped clearance, numbered with
raised 7-segment digits so you can tell which one fitted best."""
from __future__ import annotations

import numpy as np

from .match import magnet_footprint
from .meshio import Mesh, merge
from .pocket import box
from .solids import cell, rect_polygon, regular_polygon

SEGMENTS = {  # a b c d e f g
    "0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc",
    "8": "abcdefg", "9": "abcdfg",
}


def digit(ch, w=2.4, h=4.0, t=0.5, z=0.0, raise_=0.6, origin=(0, 0)) -> Mesh:
    ox, oy = origin
    segs = {
        "a": ((0, h), (w, h)), "b": ((w, h / 2), (w, h)), "c": ((w, 0), (w, h / 2)), "d": ((0, 0), (w, 0)),
        "e": ((0, 0), (0, h / 2)), "f": ((0, h / 2), (0, h)), "g": ((0, h / 2), (w, h / 2)),
    }
    parts = []
    for s in SEGMENTS[ch]:
        (x0, y0), (x1, y1) = segs[s]
        sx = abs(x1 - x0) + t
        sy = abs(y1 - y0) + t
        parts.append(box((sx, sy, raise_ + 0.02), (ox + (x0 + x1) / 2, oy + (y0 + y1) / 2, z + raise_ / 2 - 0.01)))
    return merge(parts)


def number(text, z, origin, w=2.4, h=4.0, gap=1.0):
    parts = []
    x = origin[0]
    for ch in text:
        parts.append(digit(ch, w, h, z=z, origin=(x, origin[1])))
        x += w + gap
    return merge(parts)


def coupon(magnet: dict, steps: list[float], fit: str = "press", clear_z: float = 0.15, sides: int = 96):
    """Returns (mesh, layout). layout: [{"n": 1, "clear": 0.05, "x": ...}, ...]."""
    kind, sizes, height = magnet_footprint(magnet)
    tol = float(magnet.get("tol", 0.05) or 0)
    depth = height + clear_z
    base = 1.2 if fit != "sealed" else 1.2
    H = depth + base
    big = max(sizes) + 2 * max(steps) + tol
    wall = max(2.0, 0.15 * big)
    cw = big + 2 * wall
    label = 6.0
    cd = big + 2 * wall + label
    parts, layout = [], []
    for i, c in enumerate(steps):
        cx = i * (cw - 0.02)
        if kind == "round":
            r = (sizes[0] + tol) / 2 + c
            hole = regular_polygon(r / np.cos(np.pi / sides), sides)
        else:
            hole = rect_polygon(sizes[0] + tol + 2 * c, sizes[1] + tol + 2 * c)
        outer = rect_polygon(cw, cd)
        # hole sits towards the back; the label strip is at the front (-y)
        hole = hole + np.array([0, label / 2])
        m = cell(outer, hole, H, depth, "blind", centre=(cx, 0))
        parts.append(m)
        txt = str(i + 1)
        tw = len(txt) * 2.4 + (len(txt) - 1) * 1.0
        parts.append(number(txt, H, (cx - tw / 2, -cd / 2 + 1.0)))
        layout.append({"n": i + 1, "clear": round(c, 3), "x": round(cx, 3)})
    return merge(parts), layout
