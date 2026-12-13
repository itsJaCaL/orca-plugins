"""Closed solids with holes, without booleans. Used for the calibration coupon and the test models.

A "cell" is a convex outer prism with one star-shaped hole through its top face. The hole may be
blind (with a floor), through, or the cell may carry a fully enclosed cavity instead.
"""
from __future__ import annotations

import math

import numpy as np

from .meshio import Mesh, merge


def regular_polygon(radius, sides, phase=0.0):
    a = phase + np.arange(sides) * 2 * math.pi / sides
    return np.column_stack([radius * np.cos(a), radius * np.sin(a)])


def rect_polygon(length, width):
    x, y = length / 2, width / 2
    return np.array([[x, -y], [x, y], [-x, y], [-x, -y]], float)


def _ray_poly(poly, ang):
    """Distance from the origin along angle ang to a star-shaped polygon."""
    d = np.array([math.cos(ang), math.sin(ang)])
    best = None
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        e = q - p
        den = d[0] * (-e[1]) - d[1] * (-e[0])
        if abs(den) < 1e-14:
            continue
        t = (p[0] * (-e[1]) - p[1] * (-e[0])) / den
        s = (d[0] * p[1] - d[1] * p[0]) / den
        if t > 1e-12 and -1e-9 <= s <= 1 + 1e-9:
            best = t if best is None else min(best, t)
    return best if best is not None else 0.0


def _rings(inner, outer):
    angs = np.concatenate([np.arctan2(inner[:, 1], inner[:, 0]), np.arctan2(outer[:, 1], outer[:, 0])])
    angs = np.unique(np.round(np.mod(angs, 2 * math.pi), 10))
    ri = np.array([_ray_poly(inner, a) for a in angs])
    ro = np.array([_ray_poly(outer, a) for a in angs])
    c, s = np.cos(angs), np.sin(angs)
    return np.column_stack([ri * c, ri * s]), np.column_stack([ro * c, ro * s])


def cell(outer_poly, hole_poly, height, depth, mode="blind", centre=(0.0, 0.0)) -> Mesh:
    """mode: "blind" (hole from the top, `depth` deep), "through", or "enclosed" (cavity of height
    `depth` whose top is 1 x `centre`-free cover below the surface: give depth=(z0, z1))."""
    if mode == "enclosed":
        z0, z1 = depth
        outer = _prism(outer_poly, 0.0, height)
        void = _prism(hole_poly, z0, z1).flipped()
        m = merge([outer, void])
        return m.translated([centre[0], centre[1], 0])
    hi, ho = _rings(hole_poly, outer_poly)
    n = len(hi)
    V, F = [], []

    def add(pts2, z):
        V.append(np.column_stack([pts2, np.full(len(pts2), z)]))
        return sum(len(v) for v in V) - len(pts2)

    o_top = add(ho, height)
    i_top = add(hi, height)
    o_bot = add(ho, 0.0)
    floor_z = height - depth if mode == "blind" else 0.0
    i_bot = add(hi, floor_z)
    for j in range(n):
        k = (j + 1) % n
        # top annulus (normal +z): outer -> inner
        F += [(o_top + j, o_top + k, i_top + k), (o_top + j, i_top + k, i_top + j)]
        # outer wall (normal out)
        F += [(o_bot + j, o_bot + k, o_top + k), (o_bot + j, o_top + k, o_top + j)]
        # hole wall (normal towards the axis)
        F += [(i_top + j, i_top + k, i_bot + k), (i_top + j, i_bot + k, i_bot + j)]
    Vs = np.concatenate(V)
    if mode == "blind":
        cfl = len(Vs)
        cbo = cfl + 1
        Vs = np.vstack([Vs, [0, 0, floor_z], [0, 0, 0]])
        for j in range(n):
            k = (j + 1) % n
            F.append((cfl, i_bot + j, i_bot + k))        # floor faces up (+z, into the hole)
            F.append((cbo, o_bot + k, o_bot + j))        # bottom faces down
    else:
        for j in range(n):
            k = (j + 1) % n
            F += [(o_bot + j, i_bot + k, o_bot + k), (o_bot + j, i_bot + j, i_bot + k)]
    m = Mesh(Vs, np.array(F))
    return m.translated([centre[0], centre[1], 0])


def _prism(poly, z0, z1) -> Mesh:
    n = len(poly)
    V = np.vstack([np.column_stack([poly, np.full(n, z0)]), np.column_stack([poly, np.full(n, z1)]),
                   [[0, 0, z0], [0, 0, z1]]])
    F = []
    for j in range(n):
        k = (j + 1) % n
        F += [(j, k, n + k), (j, n + k, n + j)]
        F += [(2 * n, k, j), (2 * n + 1, n + j, n + k)]
    m = Mesh(V, np.array(F))
    if m.volume() < 0:
        m = m.flipped()
    return m


def plain_box(size, centre=(0, 0, 0)) -> Mesh:
    from .pocket import box
    return box(size, centre)
