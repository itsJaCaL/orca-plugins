"""Pocket solids.

A pocket is described in its own frame: local z is the face's outward normal, z = 0 is the surface,
the pocket goes into -z. Every shape is a star-shaped 2D outline (polar r(theta), corners included
exactly) extruded through a list of rings, so one pocket is always one closed, non-self-overlapping solid.
That matters: one negative part that overlaps itself can slice wrongly.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .meshio import Mesh

TAU = 2 * math.pi
BASE_SAMPLES = 192


# ---- outlines ---------------------------------------------------------------

class Outline:
    """A star-shaped outline around the origin: a sum of primitives combined by max (union)
    and adjusted by subtractive ribs."""

    def __init__(self):
        self.parts = []      # (kind, params)
        self.ribs = None     # (count, depth, half_angle)

    # primitives ------------------------------------------------------------
    def circle(self, radius):
        self.parts.append(("circle", (float(radius),)))
        return self

    def rect(self, length, width):
        self.parts.append(("rect", (float(length), float(width))))
        return self

    def hexagon(self, across_flats):
        self.parts.append(("hex", (float(across_flats),)))
        return self

    def strip(self, angle_rad, half_width, length):
        self.parts.append(("strip", (float(angle_rad), float(half_width), float(length))))
        return self

    def disc_at(self, cx, cy, radius):
        self.parts.append(("disc_at", (float(cx), float(cy), float(radius))))
        return self

    def with_ribs(self, count, depth, half_angle_deg=6.0):
        self.ribs = (int(count), float(depth), math.radians(half_angle_deg))
        return self

    # sampling -------------------------------------------------------------
    def angles(self, samples=BASE_SAMPLES) -> np.ndarray:
        th = list(np.linspace(0, TAU, samples, endpoint=False))
        for kind, p in self.parts:
            if kind == "rect":
                a = math.atan2(p[1], p[0])
                th += [a, math.pi - a, math.pi + a, TAU - a]
            elif kind == "hex":
                th += [k * math.pi / 3 for k in range(6)]
            elif kind == "strip":
                phi, hw, ln = p
                a = math.atan2(hw, ln)
                th += [(phi + a) % TAU, (phi - a) % TAU, (phi + math.pi / 2) % TAU, (phi - math.pi / 2) % TAU]
        th = np.unique(np.round(np.mod(th, TAU), 10))
        return th

    def radii(self, th: np.ndarray, grow: float = 0.0) -> np.ndarray:
        r = np.zeros_like(th)
        n = len(th)
        # a polygon through samples on a circle of radius R lies inside the circle;
        # widen by the worst chord sag so the outline is never undersized.
        gaps = np.diff(np.concatenate([th, th[:1] + TAU]))
        sag = 1.0 / np.cos(min(gaps.max(), math.pi / 3) / 2)
        for kind, p in self.parts:
            if kind == "circle":
                rr = np.full(n, p[0] * sag)
            elif kind == "rect":
                c = np.abs(np.cos(th))
                s = np.abs(np.sin(th))
                with np.errstate(divide="ignore"):
                    rr = np.minimum(np.where(c > 1e-12, p[0] / 2 / c, np.inf),
                                    np.where(s > 1e-12, p[1] / 2 / s, np.inf))
            elif kind == "hex":
                a = p[0] / 2
                local = np.mod(th, math.pi / 3) - math.pi / 6
                rr = a / np.cos(local)
            elif kind == "strip":
                phi, hw, ln = p
                t = th - phi
                c = np.cos(t)
                s = np.abs(np.sin(t))
                with np.errstate(divide="ignore"):
                    rr = np.where(c > 1e-9, np.minimum(ln / np.maximum(c, 1e-12), np.where(s > 1e-12, hw / s, np.inf)), 0.0)
                rr = np.where(np.abs(np.abs(t % TAU - math.pi) - math.pi / 2) < 1e-9, hw, rr)
            elif kind == "disc_at":
                cx, cy, rad = p
                rad *= sag
                dx, dy = np.cos(th), np.sin(th)
                b = dx * cx + dy * cy
                disc = b * b - (cx * cx + cy * cy) + rad * rad
                rr = np.where(disc >= 0, b + np.sqrt(np.maximum(disc, 0)), 0.0)
            else:
                raise ValueError(kind)
            r = np.maximum(r, rr)
        if self.ribs:
            count, depth, half = self.ribs
            ang = np.mod(th, TAU / count)
            ang = np.minimum(ang, TAU / count - ang)
            bump = np.clip(1 - ang / half, 0, 1) * depth
            r = r - bump
        return r + grow


# ---- lofting ------------------------------------------------------------------

def loft(outline: Outline, rings, samples=BASE_SAMPLES) -> Mesh:
    """rings: list of (z, grow) bottom to top. Returns a closed solid (outward normals)."""
    th = outline.angles(samples)
    n = len(th)
    c, s = np.cos(th), np.sin(th)
    V, F = [], []
    for z, grow in rings:
        r = outline.radii(th, grow)
        V.append(np.column_stack([r * c, r * s, np.full(n, z)]))
    V = np.concatenate(V)
    k = len(rings)
    for i in range(k - 1):
        a = i * n
        b = (i + 1) * n
        for j in range(n):
            j2 = (j + 1) % n
            F.append((a + j, a + j2, b + j2))
            F.append((a + j, b + j2, b + j))
    bot = len(V)
    top = bot + 1
    V = np.vstack([V, [0, 0, rings[0][0]], [0, 0, rings[-1][0]]])
    last = (k - 1) * n
    for j in range(n):
        j2 = (j + 1) % n
        F.append((bot, j2, j))
        F.append((top, last + j, last + j2))
    return Mesh(V, np.array(F))


def box(size, center=(0, 0, 0)) -> Mesh:
    sx, sy, sz = (np.asarray(size, float) / 2)
    cx, cy, cz = center
    v = np.array([[cx + x, cy + y, cz + z] for x in (-sx, sx) for y in (-sy, sy) for z in (-sz, sz)])
    f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
         (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return Mesh(v, np.array(f))


def cylinder(d, h, segments=64, z0=0.0) -> Mesh:
    o = Outline().circle(d / 2)
    return loft(o, [(z0, 0.0), (z0 + h, 0.0)], samples=segments)


# ---- pocket spec ----------------------------------------------------------------

FITS = ("press", "glue", "sealed", "side_slot")


@dataclass
class PocketSpec:
    """What the user asked for. Sizes are the magnet's; clearance is added here."""
    shape: str                 # "round", "rect", "hex"
    size: tuple                # round/hex: (d,), rect: (l, w)
    thickness: float           # magnet height along the pocket axis
    fit: str = "press"
    clear_xy: float = 0.15     # per side
    clear_z: float = 0.15
    cover: float = 1.0         # sealed: material over the magnet
    depth_offset: float = 0.0  # open: extra depth (+) or less (-)
    chamfer: float = 0.0       # open: entry chamfer
    ribs: int = 0              # press-fit crush ribs (round/hex)
    rib_depth: float = 0.15
    glue_channel: bool = False
    vents: bool = False        # rect: corner relief
    spin: float = 0.0          # degrees about the axis
    slot_angle: float = 0.0    # side slot: direction of the mouth in the local XY plane (radians)
    slot_length: float = 0.0   # side slot: centre to the wall + overshoot
    extra: dict = field(default_factory=dict)

    @property
    def cavity_height(self) -> float:
        return self.thickness + self.clear_z

    def footprint(self) -> tuple:
        c = 2 * self.clear_xy
        if self.shape == "rect":
            return (self.size[0] + c, self.size[1] + c)
        return (self.size[0] + c,)


def outline_for(spec: PocketSpec) -> Outline:
    o = Outline()
    fp = spec.footprint()
    if spec.shape == "round":
        o.circle(fp[0] / 2)
    elif spec.shape == "hex":
        o.hexagon(fp[0])
    elif spec.shape == "rect":
        o.rect(fp[0], fp[1])
        if spec.vents:
            vr = min(0.5, 0.45 * min(fp))
            for sx in (-1, 1):
                for sy in (-1, 1):
                    o.disc_at(sx * fp[0] / 2, sy * fp[1] / 2, vr)
    else:
        raise ValueError(f"unknown pocket shape {spec.shape!r}")
    if spec.ribs and spec.shape in ("round", "hex") and spec.fit == "press":
        o.with_ribs(spec.ribs, spec.rib_depth + spec.clear_xy)
    if spec.glue_channel:
        half = 0.4
        reach = (max(fp) / 2) + 1.2
        o.strip(math.pi / 4, half, reach)
    if spec.fit == "side_slot":
        half = (fp[1] if spec.shape == "rect" else fp[0]) / 2
        o.strip(spec.slot_angle, half, max(spec.slot_length, max(fp) / 2 + 0.5))
    return o


def rings_for(spec: PocketSpec, cavity=None):
    """Rings (z, grow) in the local frame. cavity=(z_bottom, z_top) overrides for sealed/slot pockets."""
    if spec.fit in ("sealed", "side_slot"):
        if cavity is None:
            top = -spec.cover
            cavity = (top - spec.cavity_height, top)
        return [(cavity[0], 0.0), (cavity[1], 0.0)]
    depth = spec.cavity_height + spec.depth_offset
    over = 1.0  # reach out of the surface so the cut is clean
    if spec.chamfer > 0:
        ch = min(spec.chamfer, depth * 0.5)
        return [(-depth, 0.0), (-ch, 0.0), (0.0, ch), (over, ch + over)]
    return [(-depth, 0.0), (over, 0.0)]


def pocket_mesh(spec: PocketSpec, cavity=None, samples=BASE_SAMPLES) -> Mesh:
    """The pocket solid in its local frame (z = outward normal, z = 0 at the surface)."""
    o = outline_for(spec)
    m = loft(o, rings_for(spec, cavity), samples=samples)
    if spec.spin:
        a = math.radians(spec.spin)
        R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        m = Mesh(m.V @ R.T, m.F)
    return m


def simple_primitive(spec: PocketSpec, cavity=None):
    """If Orca's own negative Cylinder/Cube can make this pocket, return ("Cylinder"|"Cube", size, local
    centre z). Otherwise None (the pocket needs the STL)."""
    if spec.chamfer > 0 or spec.ribs or spec.glue_channel or spec.vents or spec.fit == "side_slot":
        return None
    if spec.shape == "hex":
        return None
    rings = rings_for(spec, cavity)
    z0, z1 = rings[0][0], rings[-1][0]
    fp = spec.footprint()
    if spec.shape == "round":
        # Orca's cylinder primitive is finely faceted; give the footprint as-is.
        return ("Cylinder", (fp[0], fp[0], z1 - z0), (z0 + z1) / 2)
    return ("Cube", (fp[0], fp[1], z1 - z0), (z0 + z1) / 2)
