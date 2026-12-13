"""Arrays (linear, circular, mirror) and mating pairs. All in world coordinates."""
from __future__ import annotations

import math

import numpy as np

from .meshio import frame_from_normal


def linear(point, normal, count, spacing, angle_deg=0.0, centred=False):
    R = frame_from_normal(normal)
    a = math.radians(angle_deg)
    d = R[:, 0] * math.cos(a) + R[:, 1] * math.sin(a)
    start = -(count - 1) / 2 * spacing if centred else 0.0
    return [np.asarray(point, float) + d * (start + i * spacing) for i in range(int(count))]


def circular(centre, normal, count, radius, start_deg=0.0):
    R = frame_from_normal(normal)
    out = []
    for i in range(int(count)):
        a = math.radians(start_deg) + 2 * math.pi * i / count
        out.append(np.asarray(centre, float) + radius * (R[:, 0] * math.cos(a) + R[:, 1] * math.sin(a)))
    return out


def grid(point, normal, nx, ny, sx, sy, angle_deg=0.0):
    R = frame_from_normal(normal)
    a = math.radians(angle_deg)
    u = R[:, 0] * math.cos(a) + R[:, 1] * math.sin(a)
    v = np.cross(R[:, 2], u)
    p0 = np.asarray(point, float) - u * (nx - 1) / 2 * sx - v * (ny - 1) / 2 * sy
    return [p0 + u * i * sx + v * j * sy for j in range(int(ny)) for i in range(int(nx))]


def mirror(points_normals, plane_point, plane_normal):
    c = np.asarray(plane_point, float)
    m = np.asarray(plane_normal, float)
    m /= np.linalg.norm(m)
    out = []
    for p, n in points_normals:
        p = np.asarray(p, float)
        n = np.asarray(n, float)
        out.append((p - 2 * ((p - c) @ m) * m, n - 2 * (n @ m) * m))
    return out


def mate_points(points_normals, src_bbox, dst_bbox, flip="x", dst_face="top"):
    """Map pockets from part A to its mate B. The mate is assumed to be printed with its mating face
    `dst_face` (top: facing up, bottom: on the bed), turned over about the given axis when assembled.
    XY positions are taken relative to each part's bounding-box centre."""
    sa = (np.asarray(src_bbox[0]) + np.asarray(src_bbox[1])) / 2
    sb = (np.asarray(dst_bbox[0]) + np.asarray(dst_bbox[1])) / 2
    out = []
    for p, n in points_normals:
        r = np.asarray(p, float) - sa
        if flip == "x":
            r[0] = -r[0]
        elif flip == "y":
            r[1] = -r[1]
        q = sb + r
        q[2] = dst_bbox[1][2] + 5 if dst_face == "top" else dst_bbox[0][2] - 5
        nn = np.array([0, 0, 1.0]) if dst_face == "top" else np.array([0, 0, -1.0])
        out.append((q, nn))
    return out


def opposite(pole: str) -> str:
    return {"N": "S", "S": "N"}.get(pole, "")
