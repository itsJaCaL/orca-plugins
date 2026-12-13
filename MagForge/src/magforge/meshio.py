"""Small triangle-mesh helpers: STL read/write, merge, transform, weld, normals, volume, ray casts.

Everything is numpy: vertices are (N, 3) float64, triangles are (M, 3) int64.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np


@dataclass
class Mesh:
    V: np.ndarray
    F: np.ndarray

    def __post_init__(self):
        self.V = np.asarray(self.V, dtype=np.float64).reshape(-1, 3)
        self.F = np.asarray(self.F, dtype=np.int64).reshape(-1, 3)

    # ---- basic facts -------------------------------------------------
    @property
    def tris(self) -> np.ndarray:
        """(M, 3, 3) triangle corner coordinates."""
        return self.V[self.F]

    def normals(self) -> np.ndarray:
        t = self.tris
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        ln[ln == 0] = 1.0
        return n / ln

    def areas(self) -> np.ndarray:
        t = self.tris
        return 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)

    def volume(self) -> float:
        t = self.tris
        return float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6.0)

    def bbox(self) -> tuple[np.ndarray, np.ndarray]:
        if len(self.V) == 0:
            z = np.zeros(3)
            return z, z
        return self.V.min(axis=0), self.V.max(axis=0)

    def is_watertight(self) -> bool:
        """Every edge used exactly twice, in opposite directions."""
        e = np.concatenate([self.F[:, [0, 1]], self.F[:, [1, 2]], self.F[:, [2, 0]]])
        fwd = {tuple(x) for x in e.tolist()}
        if len(fwd) != len(e):
            return False
        return all((b, a) in fwd for a, b in fwd)

    # ---- edits ---------------------------------------------------------
    def transformed(self, M: np.ndarray) -> "Mesh":
        M = np.asarray(M, dtype=np.float64)
        V = self.V @ M[:3, :3].T + M[:3, 3]
        F = self.F if np.linalg.det(M[:3, :3]) >= 0 else self.F[:, ::-1]
        return Mesh(V, F.copy())

    def translated(self, d) -> "Mesh":
        return Mesh(self.V + np.asarray(d, dtype=np.float64), self.F.copy())

    def flipped(self) -> "Mesh":
        return Mesh(self.V.copy(), self.F[:, ::-1].copy())

    def welded(self, tol: float = 1e-5) -> "Mesh":
        key = np.round(self.V / tol).astype(np.int64)
        _, idx, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inv = inv.reshape(-1)
        F = inv[self.F]
        keep = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0])
        return Mesh(self.V[idx], F[keep])


def merge(meshes) -> Mesh:
    Vs, Fs, off = [], [], 0
    for m in meshes:
        Vs.append(m.V)
        Fs.append(m.F + off)
        off += len(m.V)
    if not Vs:
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
    return Mesh(np.concatenate(Vs), np.concatenate(Fs))


# ---- STL ----------------------------------------------------------------

def write_stl(path, mesh: Mesh, name: str = "MagForge") -> None:
    n = mesh.normals().astype(np.float32)
    t = mesh.tris.astype(np.float32)
    rec = np.zeros(len(mesh.F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"] = n
    rec["v"] = t
    head = name.encode("ascii", "replace")[:80].ljust(80, b" ")
    with open(path, "wb") as fh:
        fh.write(head)
        fh.write(struct.pack("<I", len(mesh.F)))
        fh.write(rec.tobytes())


def read_stl(path) -> Mesh:
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if 84 + count * 50 == len(data):
            rec = np.frombuffer(data, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")],
                                count=count, offset=84)
            V = rec["v"].reshape(-1, 3).astype(np.float64)
            F = np.arange(len(V)).reshape(-1, 3)
            return Mesh(V, F).welded()
    # ASCII
    pts = []
    for line in data.decode("ascii", "replace").splitlines():
        s = line.strip().split()
        if len(s) == 4 and s[0] == "vertex":
            pts.append([float(s[1]), float(s[2]), float(s[3])])
    V = np.array(pts, dtype=np.float64).reshape(-1, 3)
    return Mesh(V, np.arange(len(V)).reshape(-1, 3)).welded()


# ---- ray casting ---------------------------------------------------------

def ray_hits(mesh: Mesh, origin, direction, tris: np.ndarray | None = None, eps: float = 1e-9):
    """All hit distances t > eps of one ray against the mesh (Moller-Trumbore, vectorised).

    Returns (t, face_index) sorted by t.
    """
    o = np.asarray(origin, dtype=np.float64)
    d = np.asarray(direction, dtype=np.float64)
    d = d / np.linalg.norm(d)
    T = mesh.tris if tris is None else tris
    if len(T) == 0:
        return np.zeros(0), np.zeros(0, dtype=np.int64)
    v0 = T[:, 0]
    e1 = T[:, 1] - v0
    e2 = T[:, 2] - v0
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.zeros_like(det)
    inv[ok] = 1.0 / det[ok]
    s = o - v0
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > eps)
    idx = np.nonzero(hit)[0]
    order = np.argsort(t[idx])
    return t[idx][order], idx[order]


def point_inside(mesh: Mesh, point, direction=(0.5773, 0.5774, 0.5775)) -> bool:
    """Parity test. A slightly skewed ray avoids hitting edges exactly."""
    t, _ = ray_hits(mesh, point, direction)
    if len(t) == 0:
        return False
    # merge duplicate hits on shared edges
    uniq = 1 + int(np.count_nonzero(np.diff(t) > 1e-7))
    return uniq % 2 == 1


def rotation_between(a, b) -> np.ndarray:
    """3x3 rotation taking unit vector a onto unit vector b."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c > 1 - 1e-12:
        return np.eye(3)
    if c < -1 + 1e-12:
        axis = np.cross(a, [1.0, 0, 0])
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, [0, 1.0, 0])
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * (1.0 / (1.0 + c))


def frame_from_normal(n, spin_deg: float = 0.0) -> np.ndarray:
    """3x3 matrix whose columns are (x, y, z) with z = n. x prefers world X projected on the plane."""
    z = np.asarray(n, float)
    z = z / np.linalg.norm(z)
    ref = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    x = ref - z * np.dot(ref, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    if spin_deg:
        a = np.radians(spin_deg)
        x, y = np.cos(a) * x + np.sin(a) * y, -np.sin(a) * x + np.cos(a) * y
    return np.column_stack([x, y, z])
