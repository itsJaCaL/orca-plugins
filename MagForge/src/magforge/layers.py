"""Layer grid, sealed-cavity snapping and the pause rule.

Orca prints layer k (1-based) with its top at first + (k-1) * h and slices it at the middle of the
layer. A cavity whose top is T is still open in a layer if that layer's slice plane is below T, so the
first layer that covers the magnet is the first one whose middle is above T. The pause goes right
before that layer.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

EPS = 1e-6


@dataclass
class Grid:
    first: float = 0.2     # initial layer height
    h: float = 0.2         # layer height
    z_offset: float = 0.0  # raft or z offset added under the object (0 when none)

    def top(self, k: int) -> float:
        """Top of layer k (1-based)."""
        return self.z_offset + self.first + (k - 1) * self.h

    def index_at_or_below(self, z: float) -> int:
        return max(0, math.floor((z - self.z_offset - self.first) / self.h + EPS) + 1)

    def snap_down(self, z: float) -> float:
        k = self.index_at_or_below(z)
        return self.z_offset if k <= 0 else self.top(k)

    def snap_up(self, z: float) -> float:
        k = math.ceil((z - self.z_offset - self.first) / self.h - EPS) + 1
        return self.top(max(1, k))


@dataclass
class Cavity:
    bottom: float
    top: float
    cover: float      # actual material over (or under) the magnet after snapping
    warnings: list


def sealed_cavity(grid: Grid, surface_z: float, faces_up: bool, height: float, cover: float) -> Cavity:
    """Cavity in world Z for a magnet sealed under a top face (faces_up) or over a bottom face.

    Ends are snapped to layer tops so the cover is never thinner than asked and the cavity is never
    shorter than the magnet."""
    warnings = []
    if faces_up:
        top = grid.snap_down(surface_z - cover)
        bottom = grid.snap_down(top - height)
        if top - bottom < height - EPS:
            bottom = grid.snap_down(bottom - grid.h)
        real_cover = surface_z - top
    else:
        bottom = grid.snap_up(surface_z + cover)
        top = grid.snap_up(bottom + height)
        real_cover = bottom - surface_z
    if real_cover < 2 * grid.h - EPS:
        warnings.append("thin_cover")
    if bottom < grid.top(1) - EPS:
        warnings.append("no_floor")
    return Cavity(round(bottom, 5), round(top, 5), round(real_cover, 4), warnings)


def pause_layer_z(cavity_top: float, layer_tops: list[float] | None = None, grid: Grid | None = None) -> float | None:
    """Z (layer top) of the first layer that covers the cavity, i.e. where the pause goes.

    With real layer tops from G-code (any heights, variable layers too), it is the first layer whose
    slice plane (middle) is above the cavity top. With only a grid, it is cavity top + one layer."""
    if layer_tops:
        prev = 0.0
        for z in layer_tops:
            mid = (prev + z) / 2
            if mid > cavity_top + EPS:
                return z
            prev = z
        return None
    if grid is None:
        grid = Grid()
    n = grid.index_at_or_below(cavity_top) + 3
    tops = [grid.z_offset] + [grid.top(k) for k in range(1, n + 1)]
    for a, b in zip(tops, tops[1:]):
        if (a + b) / 2 > cavity_top + EPS:
            return round(b, 5)
    return None


def group_pauses(items: list[dict], key="pause_z", tol=1e-4) -> list[dict]:
    """Group items that pause on the same layer. Returns [{"z": z, "items": [...]}] sorted by z."""
    out = []
    for it in sorted(items, key=lambda x: x[key]):
        if out and abs(out[-1]["z"] - it[key]) < tol:
            out[-1]["items"].append(it)
        else:
            out.append({"z": it[key], "items": [it]})
    return out
