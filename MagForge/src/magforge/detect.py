"""Find magnet cavities in a mesh.

Steps
1. weld, then split the mesh into flat facets (adjacent triangles within PLANAR_DEG);
2. link neighbouring facets across shared edges; a prism wall (round, hex or rect hole, at any angle)
   is a ring of facets linked across edges that are all parallel to one axis;
3. fit each ring: circle (with the low-poly inscribed correction), rectangle or hexagon;
   keep only rings whose normals point towards the axis (a hole, not a peg);
4. cast rays along the axis from inside the hole to see which ends are closed:
   blind (one), through (none) or enclosed (both, a sealed void);
5. separate inward-facing shells (voids) that have no prism walls are fitted as spheres.

Units are the mesh's (mm). Works in any frame; callers pass object or world coordinates.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from .meshio import Mesh, ray_hits

PLANAR_DEG = 0.35
MAX_WALL_DIHEDRAL_DEG = 91.0
AXIS_PARALLEL_COS = math.cos(math.radians(2.0))
MIN_D, MAX_D = 0.8, 80.0


# ---- small numeric tools ------------------------------------------------------------

def components(n: int, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Connected-component labels for n nodes joined by edges (a[i], b[i]). Vectorised."""
    lab = np.arange(n)
    if len(a) == 0:
        return lab
    while True:
        la, lb = lab[a], lab[b]
        m = np.minimum(la, lb)
        new = lab.copy()
        np.minimum.at(new, la, m)
        np.minimum.at(new, lb, m)
        new = new[new]
        new = new[new]
        if np.array_equal(new, lab):
            break
        lab = new
    # compress to 0..k-1
    _, inv = np.unique(lab, return_inverse=True)
    return inv.reshape(-1)


def fit_circle(pts: np.ndarray):
    """Kasa algebraic fit, refined with Gauss-Newton on geometric distance. pts (N, 2).
    Returns (cx, cy, r, rms)."""
    x, y = pts[:, 0], pts[:, 1]
    A = np.column_stack([x, y, np.ones_like(x)])
    sol, *_ = np.linalg.lstsq(A, x * x + y * y, rcond=None)
    cx, cy = sol[0] / 2, sol[1] / 2
    r = math.sqrt(max(sol[2] + cx * cx + cy * cy, 1e-12))
    for _ in range(10):
        dx, dy = x - cx, y - cy
        d = np.sqrt(dx * dx + dy * dy)
        d[d == 0] = 1e-12
        res = d - r
        J = np.column_stack([-dx / d, -dy / d, -np.ones_like(d)])
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        cx, cy, r = cx + step[0], cy + step[1], r + step[2]
        if np.abs(step).max() < 1e-9:
            break
    d = np.hypot(x - cx, y - cy)
    rms = float(np.sqrt(np.mean((d - r) ** 2)))
    return float(cx), float(cy), float(abs(r)), rms


def fit_sphere(pts: np.ndarray):
    A = np.column_stack([2 * pts, np.ones(len(pts))])
    sol, *_ = np.linalg.lstsq(A, (pts ** 2).sum(axis=1), rcond=None)
    c = sol[:3]
    r = math.sqrt(max(sol[3] + c @ c, 1e-12))
    rms = float(np.sqrt(np.mean((np.linalg.norm(pts - c, axis=1) - r) ** 2)))
    return c, r, rms


def basis(axis):
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    ref = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
    u = ref - a * (ref @ a)
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    return u, v, a


def canonical(axis):
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    i = int(np.argmax(np.abs(a)))
    return a if a[i] > 0 else -a


# ---- mesh structure -------------------------------------------------------------------

class Structure:
    def __init__(self, mesh: Mesh):
        m = mesh.welded(1e-4)
        self.mesh = m
        self.V, self.F = m.V, m.F
        self.N = m.normals()
        self.A = m.areas()
        M = len(self.F)
        e = np.concatenate([self.F[:, [0, 1]], self.F[:, [1, 2]], self.F[:, [2, 0]]])
        fid = np.concatenate([np.arange(M)] * 3)
        lo, hi = np.minimum(e[:, 0], e[:, 1]), np.maximum(e[:, 0], e[:, 1])
        key = lo * (len(self.V) + 1) + hi
        order = np.argsort(key, kind="stable")
        key, lo, hi, fid = key[order], lo[order], hi[order], fid[order]
        same = np.nonzero(key[1:] == key[:-1])[0]
        # manifold pairs only: key appears exactly twice
        if len(key):
            counts = np.bincount(np.unique(key, return_inverse=True)[1].reshape(-1))
            ukey_idx = np.unique(key, return_inverse=True)[1].reshape(-1)
            twice = counts[ukey_idx] == 2
        else:
            twice = np.zeros(0, bool)
        same = same[twice[same]]
        self.ea, self.eb = fid[same], fid[same + 1]
        self.ev0, self.ev1 = lo[same], hi[same]
        # shells (connected through any shared edge)
        self.shell = components(M, self.ea, self.eb)
        # flat facets
        cosp = math.cos(math.radians(PLANAR_DEG))
        dots = np.einsum("ij,ij->i", self.N[self.ea], self.N[self.eb])
        flat = dots > cosp
        self.facet = components(M, self.ea[flat], self.eb[flat])
        K = int(self.facet.max()) + 1 if M else 0
        self.K = K
        fa = np.zeros(K)
        np.add.at(fa, self.facet, self.A)
        fn = np.zeros((K, 3))
        np.add.at(fn, self.facet, self.N * self.A[:, None])
        ln = np.linalg.norm(fn, axis=1, keepdims=True)
        ln[ln == 0] = 1
        self.fnorm = fn / ln
        self.farea = fa
        cent = self.mesh.tris.mean(axis=1)
        fc = np.zeros((K, 3))
        np.add.at(fc, self.facet, cent * self.A[:, None])
        self.fcent = fc / np.maximum(fa, 1e-15)[:, None]
        # facet links across non-flat edges
        nf = ~flat
        la, lb = self.facet[self.ea[nf]], self.facet[self.eb[nf]]
        d = self.V[self.ev1[nf]] - self.V[self.ev0[nf]]
        dl = np.linalg.norm(d, axis=1, keepdims=True)
        dl[dl == 0] = 1
        d = d / dl
        cosw = math.cos(math.radians(MAX_WALL_DIHEDRAL_DEG))
        ang_ok = dots[nf] > cosw
        self.links = defaultdict(list)  # facet -> [(other, dir)]
        for x, y, dd, ok in zip(la.tolist(), lb.tolist(), d, ang_ok):
            if ok and x != y:
                self.links[x].append((y, dd))
                self.links[y].append((x, dd))
        # vertices per facet (lazily)
        self._fverts = None

    def facet_vertices(self, k):
        if self._fverts is None:
            fv = defaultdict(set)
            for f, lab in enumerate(self.facet.tolist()):
                fv[lab].update(self.F[f].tolist())
            self._fverts = {k2: np.fromiter(v, dtype=np.int64) for k2, v in fv.items()}
        return self._fverts.get(k, np.zeros(0, np.int64))


# ---- ring growing ----------------------------------------------------------------------

def _candidate_axes(st: Structure, k):
    dirs = [canonical(d) for _, d in st.links.get(k, [])]
    out = []
    for i, a in enumerate(dirs):
        if any(abs(a @ b) > AXIS_PARALLEL_COS for b in out):
            continue
        if sum(1 for b in dirs if abs(a @ b) > AXIS_PARALLEL_COS) >= 2:
            out.append(a)
    return out


def _grow(st: Structure, seed, axis):
    group = {seed}
    stack = [seed]
    while stack:
        k = stack.pop()
        if abs(st.fnorm[k] @ axis) > 0.05:
            continue
        for other, d in st.links.get(k, []):
            if other in group:
                continue
            if abs(d @ axis) < AXIS_PARALLEL_COS:
                continue
            if abs(st.fnorm[other] @ axis) > 0.05:
                continue
            group.add(other)
            stack.append(other)
    return group


def _angles_about(normals2d):
    return np.sort(np.mod(np.arctan2(normals2d[:, 1], normals2d[:, 0]), 2 * math.pi))


def _analyse_ring(st: Structure, group, axis):
    g = np.fromiter(group, dtype=np.int64)
    if len(g) < 3:
        return None
    u, v, a = basis(axis)
    vid = np.unique(np.concatenate([st.facet_vertices(k) for k in g]))
    P = st.V[vid]
    p2 = np.column_stack([P @ u, P @ v])
    s = P @ a
    n2 = np.column_stack([st.fnorm[g] @ u, st.fnorm[g] @ v])
    n2 /= np.maximum(np.linalg.norm(n2, axis=1, keepdims=True), 1e-12)
    ang = _angles_about(n2)
    gaps = np.diff(np.concatenate([ang, ang[:1] + 2 * math.pi]))
    max_gap = float(gaps.max())
    coverage = 2 * math.pi - max_gap if len(ang) > 1 else 0.0
    if coverage < math.radians(150):
        return None
    cx, cy, R, rms = fit_circle(p2)
    c2 = np.array([cx, cy])
    fc2 = np.column_stack([st.fcent[g] @ u, st.fcent[g] @ v])
    inward = np.einsum("ij,ij->i", n2, c2 - fc2)
    if not np.all(inward > 0):
        return None  # a boss / peg / outer wall, not a hole
    full = max_gap < math.radians(100)
    K = len(g)
    res = {"axis": a, "u": u, "v": v, "facets": K, "full": full, "coverage_deg": round(math.degrees(coverage), 1),
           "s0": float(s.min()), "s1": float(s.max()), "c2": c2, "group": g, "p2": p2}
    # classify
    steps = np.degrees(gaps)
    if full and K == 4 and np.all(np.abs(steps - 90) < 3):
        res["kind"] = "rect"
        res.update(_rect_dims(st, g, c2, u, v))
    elif full and K == 6 and np.all(np.abs(steps - 60) < 3):
        res["kind"] = "hex"
        res["across_flats"] = 2 * float(np.mean(inward))
        res["d_fit"] = 2 * R
        res["d_usable"] = res["across_flats"]
    elif K >= 7 or not full:
        # Fit to the facet planes, not the vertices: n_i . c - r = n_i . p_i. For a polygon this
        # gives the inscribed radius (what a magnet actually touches), for a fine mesh ~ the circle.
        A = np.column_stack([n2, -np.ones(len(n2))])
        b = np.einsum("ij,ij->i", n2, fc2)
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
        pc, r_in = sol[:2], float(sol[2])
        plane_rms = float(np.sqrt(np.mean((A @ sol - b) ** 2)))
        n_est = K if full else max(7, round(K * 2 * math.pi / max(coverage, 1e-6)))
        regular = full and np.std(steps) < 2.0
        rel = min(rms / max(R, 1e-9), plane_rms / max(abs(r_in), 1e-9))
        if full and rel > 0.03:
            res["kind"] = "irregular"
            res.update(_obb2d(p2))
        else:
            res["kind"] = "round"
            if regular or not full:
                if full:
                    res["c2"] = pc
                res["d_usable"] = 2 * abs(r_in) if full else 2 * R * math.cos(math.pi / n_est)
                res["d_fit"] = res["d_usable"] / math.cos(math.pi / n_est) if full else 2 * R
            else:
                res["d_fit"] = 2 * R
                res["d_usable"] = 2 * R * math.cos(math.pi / n_est) if n_est < 400 else 2 * R
            res["sides"] = int(n_est)
            res["rms"] = min(rms, plane_rms)
    else:
        res["kind"] = "irregular"
        res.update(_obb2d(p2))
    if res["kind"] in ("rect", "irregular"):
        c2 = np.array(res.pop("c2_new", c2))
        res["c2"] = c2
    d_char = res.get("d_usable") or min(res.get("length", 0), res.get("width", 0)) or 0
    if not (MIN_D <= d_char <= MAX_D):
        return None
    # a magnet hole has depth: thin bands (e.g. the equator of a round void) are not holes
    if res["s1"] - res["s0"] < max(0.4, (0.1 if full else 0.3) * d_char):
        return None
    return res


def _rect_dims(st, g, c2, u, v):
    n = st.fnorm[g]
    fc = st.fcent[g]
    # pair facets with opposite normals
    used, dims, mids, dirs = set(), [], [], []
    for i in range(len(g)):
        if i in used:
            continue
        j = int(np.argmin(n[i] @ n.T))
        used |= {i, j}
        dist = abs((fc[i] - fc[j]) @ n[i])
        dims.append(dist)
        mids.append((fc[i] + fc[j]) / 2)
        dirs.append(n[i])
    order = np.argsort(dims)[::-1]
    L, W = float(dims[order[0]]), float(dims[order[1]])
    xdir = dirs[order[0]]
    centre3 = (mids[0] + mids[1]) / 2
    return {"length": L, "width": W, "xdir": xdir, "c2_new": [centre3 @ u, centre3 @ v]}


def _obb2d(p2):
    """Minimum-area bounding rectangle via the convex hull's edge directions."""
    pts = np.unique(np.round(p2, 6), axis=0)
    hull = _hull(pts)
    best = None
    for i in range(len(hull)):
        e = hull[(i + 1) % len(hull)] - hull[i]
        ln = np.linalg.norm(e)
        if ln < 1e-9:
            continue
        e /= ln
        nrm = np.array([-e[1], e[0]])
        a = hull @ e
        b = hull @ nrm
        area = (a.max() - a.min()) * (b.max() - b.min())
        if best is None or area < best[0]:
            c = e * (a.max() + a.min()) / 2 + nrm * (b.max() + b.min()) / 2
            best = (area, a.max() - a.min(), b.max() - b.min(), c)
    if best is None:
        return {"length": 0, "width": 0}
    _, L, W, c = best
    return {"length": float(max(L, W)), "width": float(min(L, W)), "c2_new": [float(c[0]), float(c[1])]}


def _hull(p):
    p = p[np.lexsort((p[:, 1], p[:, 0]))]
    if len(p) < 3:
        return p

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for q in p:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
            lower.pop()
        lower.append(q)
    for q in p[::-1]:
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
            upper.pop()
        upper.append(q)
    return np.array(lower[:-1] + upper[:-1])


# ---- ends ------------------------------------------------------------------------------

def _end_closed(st: Structure, origin, direction, expect):
    t, idx = ray_hits(st.mesh, origin, direction)
    if len(t) == 0:
        return False
    tol = 0.35 + 0.03 * expect
    first = t[0]
    if first > expect + tol:
        return False
    return float(st.N[idx[0]] @ direction) < 0 and first >= expect - tol - 0.5


def _countersink(st: Structure, ring, open_sign):
    """Look for a cone ring touching the wall at the open end."""
    a = ring["axis"] * open_sign
    near = set()
    for k in ring["group"].tolist():
        for other, _ in st.links.get(k, []):
            near.add(other)
    # also the facets bordering by any edge
    cands = []
    for k in near:
        c = float(st.fnorm[k] @ a)
        if 0.25 < c < 0.97:
            cands.append(k)
    if len(cands) < 3:
        return None
    cosv = np.array([st.fnorm[k] @ a for k in cands])
    if cosv.std() > 0.05:
        return None
    half = 90 - math.degrees(math.acos(float(cosv.mean())))
    u, v = ring["u"], ring["v"]
    vid = np.unique(np.concatenate([st.facet_vertices(k) for k in cands]))
    P = st.V[vid]
    r = np.hypot(P @ u - ring["c2"][0], P @ v - ring["c2"][1]).max()
    return {"angle": round(2 * half, 1), "outer_d": round(2 * float(r), 3)}


# ---- main entry --------------------------------------------------------------------------

def detect(mesh: Mesh, max_seeds: int = 20000, progress=None) -> list[dict]:
    st = Structure(mesh)
    if len(st.F) == 0:
        return []
    found = []
    taken = set()
    # seeds: facets with at least two parallel link edges, smaller ones first (walls are small)
    seeds = [k for k in st.links if len(st.links[k]) >= 2]
    seeds.sort(key=lambda k: st.farea[k])
    for n, k in enumerate(seeds[:max_seeds]):
        if progress and n % 500 == 0:
            progress(n, len(seeds))
        if k in taken:
            continue
        for axis in _candidate_axes(st, k):
            grp = _grow(st, k, axis)
            if len(grp) < 3 or grp & taken:
                continue
            ring = _analyse_ring(st, grp, axis)
            if ring is None:
                continue
            taken |= grp
            found.append(_finish(st, ring))
            break
    found += _sphere_voids(st, taken)
    found = [c for c in found if c]
    found.sort(key=lambda c: (c["ends"] != "blind", -c["size_key"]))
    for i, c in enumerate(found):
        c["id"] = i + 1
    return found


def _finish(st: Structure, ring):
    a, u, v = ring["axis"], ring["u"], ring["v"]
    s0, s1 = ring["s0"], ring["s1"]
    c2 = ring["c2"]
    mid_s = (s0 + s1) / 2
    centre = u * c2[0] + v * c2[1] + a * mid_s
    half = (s1 - s0) / 2
    if not ring["full"]:
        ends = "side"
        closed_lo = _end_closed(st, centre, -a, half)
        closed_hi = _end_closed(st, centre, a, half)
    else:
        closed_hi = _end_closed(st, centre, a, half)
        closed_lo = _end_closed(st, centre, -a, half)
        ends = {(True, True): "enclosed", (False, False): "through"}.get((closed_lo, closed_hi), "blind")
    open_sign = 1.0
    if ends == "blind" or ends == "side":
        open_sign = 1.0 if not closed_hi else -1.0
    out_dir = a * open_sign
    opening = centre + out_dir * half
    floor = centre - out_dir * half
    kind = ring["kind"]
    d = {
        "kind": kind, "ends": ends,
        "axis": a.round(6).tolist(), "open_dir": out_dir.round(6).tolist(),
        "centre": centre.round(4).tolist(), "opening": opening.round(4).tolist(), "floor": floor.round(4).tolist(),
        "depth": round(s1 - s0, 4), "facets": ring["facets"], "coverage_deg": ring["coverage_deg"],
        "u": u.round(6).tolist(), "v": v.round(6).tolist(),
        "outline": _outline(ring["p2"], c2),
    }
    if kind == "round":
        d.update(d_fit=round(ring["d_fit"], 4), d_usable=round(ring["d_usable"], 4), sides=ring["sides"],
                 rms=round(ring["rms"], 5))
        d["size_key"] = d["d_usable"]
        d["confidence"] = round(max(0.0, 1 - ring["rms"] / max(ring["d_fit"] * 0.05, 1e-9)) *
                                (1.0 if ring["full"] else 0.7), 3)
    elif kind == "hex":
        d.update(across_flats=round(ring["across_flats"], 4), d_usable=round(ring["across_flats"], 4),
                 d_fit=round(ring["d_fit"], 4))
        d["size_key"] = d["d_usable"]
        d["confidence"] = 0.95
    else:
        d.update(length=round(ring["length"], 4), width=round(ring["width"], 4))
        if "xdir" in ring:
            d["xdir"] = np.asarray(ring["xdir"]).round(6).tolist()
        d["size_key"] = d["length"]
        d["confidence"] = 0.9 if kind == "rect" else 0.6
    if kind == "round" and ends in ("blind", "through"):
        cs = _countersink(st, ring, open_sign)
        if cs:
            d["countersink"] = cs
    if ends == "through" and kind == "round" and d["depth"] > 3 * d["d_usable"] and d["d_usable"] < 7:
        d["maybe_screw_hole"] = True
    return d


def _outline(p2, c2, max_pts=256):
    """The hole's own outline in its (u, v) plane, relative to the centre: the wall's corner points
    sorted round the axis. Drawn in the 3D view so a marker has the hole's real shape."""
    q = np.unique(np.round(np.asarray(p2) - np.asarray(c2), 4), axis=0)
    if len(q) < 3:
        return []
    ang = np.arctan2(q[:, 1], q[:, 0])
    q = q[np.argsort(ang)]
    # drop points on a straight edge (inserted vertices), keep corners
    keep = []
    n = len(q)
    for i in range(n):
        a, b, c = q[i - 1], q[i], q[(i + 1) % n]
        cr = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        if cr > 1e-3 * max(np.hypot(*(c - a)), 1e-9) ** 2 * 0.5 + 1e-6:
            keep.append(b)
    q = np.array(keep) if len(keep) >= 3 else q
    if len(q) > max_pts:
        q = q[np.linspace(0, len(q) - 1, max_pts).astype(int)]
    return q.round(4).tolist()


def _sphere_voids(st: Structure, taken) -> list[dict]:
    """Inward-facing shells with no prism walls: try a sphere."""
    out = []
    labels = np.unique(st.shell)
    if len(labels) < 2:
        return out
    taken_faces = np.isin(st.facet, np.fromiter(taken, dtype=np.int64)) if taken else np.zeros(len(st.F), bool)
    for lab in labels:
        fm = st.shell == lab
        if fm.sum() < 8:
            continue
        sub = Mesh(st.V, st.F[fm])
        if not sub.is_watertight():
            continue  # pieces of touching bodies are not voids
        vol = sub.volume()
        if vol >= 0 or taken_faces[fm].any():
            continue
        vid = np.unique(st.F[fm])
        c, r, rms = fit_sphere(st.V[vid])
        if not (MIN_D <= 2 * r <= MAX_D):
            continue
        if rms / r < 0.03:
            # low-poly sphere: vertices on the sphere, faces inside; usable radius is a bit smaller
            tri_c = st.mesh.tris[fm].mean(axis=1)
            r_in = float(np.linalg.norm(tri_c - c, axis=1).min())
            out.append({"kind": "sphere", "ends": "enclosed", "axis": [0, 0, 1.0], "open_dir": [0, 0, 1.0],
                        "centre": c.round(4).tolist(), "opening": (c + [0, 0, r]).round(4).tolist(),
                        "floor": (c - [0, 0, r]).round(4).tolist(), "depth": round(2 * r, 4),
                        "d_fit": round(2 * r, 4), "d_usable": round(2 * r_in, 4), "size_key": 2 * r_in,
                        "facets": int(fm.sum()), "coverage_deg": 360.0, "confidence": round(1 - rms / r / 0.03, 3)})
        else:
            lo, hi = st.V[vid].min(axis=0), st.V[vid].max(axis=0)
            size = hi - lo
            out.append({"kind": "void", "ends": "enclosed", "axis": [0, 0, 1.0], "open_dir": [0, 0, 1.0],
                        "centre": ((lo + hi) / 2).round(4).tolist(), "opening": [float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2), float(hi[2])],
                        "floor": [float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2), float(lo[2])],
                        "depth": round(float(size[2]), 4), "length": round(float(max(size[:2])), 4),
                        "width": round(float(min(size[:2])), 4), "size_key": float(max(size[:2])),
                        "facets": int(fm.sum()), "coverage_deg": 360.0, "confidence": 0.4})
    return out


def describe(c: dict) -> str:
    k = c["kind"]
    if k == "round":
        s = f"Ø{c['d_usable']:.2f}"
    elif k == "hex":
        s = f"hex {c['across_flats']:.2f} AF"
    elif k == "sphere":
        s = f"sphere Ø{c['d_usable']:.2f}"
    else:
        s = f"{c['length']:.2f}×{c['width']:.2f}"
    return f"{s} × {c['depth']:.2f} {c['ends']}"
