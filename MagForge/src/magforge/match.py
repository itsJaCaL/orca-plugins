"""Rank library magnets against a detected cavity, with the printer's clearance."""
from __future__ import annotations

from .clearance import SNUG_WINDOW, LOOSE_LIMIT

ROUND_SHAPES = ("disc", "rod", "ring", "cs_ring", "pot", "sphere")
RECT_SHAPES = ("block", "cube", "cs_block", "arc")


def magnet_footprint(m: dict):
    """(kind, sizes, height): kind "round" -> sizes (d,), "rect" -> (l, w)."""
    s, d = m["shape"], m["dims"]
    if s in ("disc", "rod"):
        return "round", (d["d"],), d["t"]
    if s == "ring":
        return "round", (d["od"],), d["t"]
    if s == "cs_ring":
        return "round", (d["od"],), d["t"]
    if s == "pot":
        return "round", (d["d"],), d["h"]
    if s == "sphere":
        return "round", (d["d"],), d["d"]
    if s == "cube":
        return "rect", (d["a"], d["a"]), d["a"]
    if s in ("block", "cs_block"):
        return "rect", (max(d["l"], d["w"]), min(d["l"], d["w"])), d["h"]
    if s == "arc":
        import math
        ro, ri, ang = d["ro"], d["ri"], math.radians(d["angle"])
        chord = 2 * ro * math.sin(min(ang, math.pi) / 2)
        sag = ro - ri * math.cos(min(ang, math.pi) / 2)
        return "rect", (max(chord, sag), min(chord, sag)), d["h"]
    raise ValueError(s)


def magnet_label(m: dict) -> str:
    s, d = m["shape"], m["dims"]
    f = lambda x: f"{x:g}"
    if s in ("disc", "rod"):
        return f"{f(d['d'])}×{f(d['t'])} {s}"
    if s == "ring":
        return f"{f(d['od'])}×{f(d['id'])}×{f(d['t'])} ring"
    if s == "cs_ring":
        return f"{f(d['od'])}×{f(d['t'])} countersunk {d.get('screw', '')}".strip()
    if s == "cs_block":
        return f"{f(d['l'])}×{f(d['w'])}×{f(d['h'])} countersunk block {d.get('screw', '')}".strip()
    if s == "block":
        return f"{f(d['l'])}×{f(d['w'])}×{f(d['h'])} block"
    if s == "cube":
        return f"{f(d['a'])} mm cube"
    if s == "sphere":
        return f"Ø{f(d['d'])} sphere"
    if s == "pot":
        return f"Ø{f(d['d'])}×{f(d['h'])} pot ({d.get('mount', '')})"
    if s == "arc":
        return f"arc R{f(d['ro'])}/{f(d['ri'])} {f(d['angle'])}° ×{f(d['h'])}"
    return m.get("id", "?")


def fit_for_cavity(cav: dict) -> str:
    return "sealed" if cav["ends"] == "enclosed" else "press"


def match(cav: dict, magnets: list[dict], clearance_for, hole_comp: float = 0.0, fit: str | None = None,
          limit: int = 8) -> dict:
    """clearance_for(fit, kind) -> Clearance. Returns {"fit": fit, "snug": [...], "loose": [...], "tight": [...]}.

    Each result: {"magnet": m, "clear": per-side mm (as printed), "spare_depth": mm, "verdict": ..., "note": ...}."""
    fit = fit or fit_for_cavity(cav)
    kind = cav["kind"]
    lo_w, hi_w = SNUG_WINDOW.get(fit, (-0.05, 0.1))
    out = {"fit": fit, "snug": [], "loose": [], "tight": []}
    for m in magnets:
        try:
            mk, sizes, height = magnet_footprint(m)
        except (KeyError, ValueError):
            continue
        tol = float(m.get("tol", 0.05) or 0.0) / 2  # half the band: typical, not worst case
        c = None
        slack = None
        note = ""
        if kind == "sphere" and m.get("shape") != "sphere":
            continue  # a round void only takes a sphere
        if kind in ("round", "sphere"):
            if mk == "round":
                c = (cav["d_usable"] - sizes[0] - tol) / 2
                if kind == "sphere" and m["shape"] != "sphere":
                    continue
            else:
                import math
                diag = math.hypot(*sizes)
                c = (cav["d_usable"] - diag - tol) / 2
                note = "block in a round hole (touches at the corners)"
        elif kind == "hex":
            if mk != "round":
                continue
            c = (cav["d_usable"] - sizes[0] - tol) / 2
        elif kind in ("rect", "irregular", "void"):
            L, W = cav.get("length", 0), cav.get("width", 0)
            if mk == "rect":
                c = min(L - sizes[0], W - sizes[1]) / 2 - tol / 2
                slack = max(L - sizes[0], W - sizes[1]) / 2 - tol / 2  # the looser direction
            else:
                c = (min(L, W) - sizes[0] - tol) / 2
                note = "round magnet in a rectangular hole: it can move"
        if c is None:
            continue
        c_print = c + float(hole_comp or 0.0)
        if c_print > LOOSE_LIMIT or c_print < -0.4:
            continue
        if cav["ends"] != "through" and height > cav["depth"] * 1.6 + 0.5:
            continue  # far too tall for this hole
        spare = None
        if cav["ends"] != "through":
            spare = cav["depth"] - height - tol
        target = clearance_for(fit, "rect" if kind in ("rect", "irregular", "void") else "round").xy
        odd_shape = bool(note)  # block in a round hole, or a disc in a rectangle
        if c_print < target + lo_w or (spare is not None and spare < -0.05 and cav["ends"] == "enclosed"):
            verdict = "tight"
        elif c_print <= target + hi_w and not odd_shape:
            verdict = "snug"
        else:
            verdict = "loose"
        if spare is not None and spare < -0.05 and cav["ends"] != "enclosed":
            note = (note + "; " if note else "") + f"sticks out {abs(spare):.2f} mm"
        if cav["ends"] == "through":
            note = (note + "; " if note else "") + "through hole: needs glue or a stop"
        score = abs(c_print - target) + (0.5 if spare is not None and spare < -0.05 else 0) + (0.3 if odd_shape else 0)
        if spare is not None and spare >= -0.05:
            score += 0.04 * spare  # prefer a magnet that fills the depth
        if slack is not None and slack > c + 0.05:
            score += 0.5 * (slack - c)  # a small block in a long pocket rattles along it
            if slack > LOOSE_LIMIT and verdict == "snug":
                verdict = "loose"
        if cav["ends"] == "through":
            score += 0.04 * abs(cav["depth"] - height)  # prefer a magnet as thick as the part
        score -= 0.02 if "popular" in m.get("tags", ()) else 0
        score -= 0.03 if m.get("favourite") else 0
        if m.get("shape") in ("rod",) and kind == "round" and cav["depth"] < height:
            score += 0.2
        out[verdict].append({"magnet": m, "label": magnet_label(m), "clear": round(c_print, 3),
                             "target": round(target, 3),
                             "spare_depth": None if spare is None else round(spare, 3),
                             "verdict": verdict, "note": note, "score": round(score, 4)})
    for k in ("snug", "loose", "tight"):
        out[k].sort(key=lambda r: r["score"])
        if k == "tight":
            # closest to going in first; a magnet that is too tall goes last
            out[k] = sorted(out[k], key=lambda r: ((r["spare_depth"] or 0) < -0.05, r["target"] - r["clear"]))
        out[k] = out[k][:limit]
    return out
