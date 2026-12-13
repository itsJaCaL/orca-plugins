"""Plan one pocket: from a clicked face and a magnet to a solid, a cavity, a pause height, the values
to type into Orca for a negative Cylinder/Box, and warnings.

Frames
- world: plate frame of the object's first instance (what MagForge's 3D view shows, Z up from the bed)
- object: the ModelObject frame Orca uses for part positions (world = instance_matrix @ object)
- local: the pocket frame, z = outward face normal, origin on the surface
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict

import numpy as np

from .layers import Grid, sealed_cavity, pause_layer_z
from .match import magnet_footprint, magnet_label
from .meshio import Mesh, frame_from_normal, ray_hits
from .pocket import PocketSpec, pocket_mesh, simple_primitive

FLAT_DEG = 5.0


@dataclass
class Pocket:
    """A planned pocket. Coordinates are lists so it serialises straight to JSON."""
    n: int
    object_id: int
    object_name: str
    magnet_id: str
    label: str
    fit: str
    shape: str
    point: list            # world, on the surface
    normal: list           # world, outward
    spin: float = 0.0
    options: dict = field(default_factory=dict)
    pole_out: str = ""     # "N"/"S": the pole facing out of the face ("" = not tracked)
    pair: str = ""         # pair group name
    source: str = "added"  # "added", "resize", "pattern", "mate"
    detected_id: int | None = None
    # computed
    face: str = ""
    cavity_world: list | None = None   # [z_bottom, z_top] for sealed
    pause_z: float | None = None
    cover: float | None = None
    warnings: list = field(default_factory=list)
    blocked: str = ""
    card: dict = field(default_factory=dict)
    footprint: list = field(default_factory=list)
    depth: float = 0.0

    def to_dict(self):
        return asdict(self)

    @property
    def pole_up(self) -> str:
        """Pole facing up as printed."""
        if not self.pole_out:
            return ""
        nz = self.normal[2]
        if self.face == "side":
            return ""
        return self.pole_out if nz > 0 else {"N": "S", "S": "N"}[self.pole_out]


def face_class(normal_world) -> str:
    nz = float(normal_world[2])
    if nz > math.cos(math.radians(FLAT_DEG)):
        return "top"
    if nz < -math.cos(math.radians(FLAT_DEG)):
        return "bottom"
    if abs(nz) < math.sin(math.radians(FLAT_DEG)):
        return "side"
    return "tilted"


def spec_for(magnet: dict, fit: str, clear_xy: float, clear_z: float, opts: dict) -> PocketSpec:
    kind, sizes, height = magnet_footprint(magnet)
    shape = opts.get("pocket_shape") or ("rect" if kind == "rect" else "round")
    if shape == "hex" and kind == "rect":
        shape = "rect"
    size = sizes if shape == "rect" else (sizes[0],)
    return PocketSpec(
        shape=shape, size=tuple(size), thickness=height, fit=fit, clear_xy=clear_xy + magnet.get("tol", 0) / 2,
        clear_z=clear_z, cover=float(opts.get("cover", 1.0)), depth_offset=float(opts.get("depth_offset", 0.0)),
        chamfer=float(opts.get("chamfer", 0.0)) if fit in ("press", "glue") else 0.0,
        ribs=int(opts.get("ribs", 0)) if fit == "press" else 0, rib_depth=float(opts.get("rib_depth", 0.15)),
        glue_channel=bool(opts.get("glue_channel")) and fit == "glue", vents=bool(opts.get("vents")),
        spin=float(opts.get("spin", 0.0)),
    )


def euler_xyz(R: np.ndarray) -> tuple:
    """Angles (deg) with R = Rz(c) @ Ry(b) @ Rx(a), the order Orca's rotation fields use."""
    b = -math.asin(max(-1.0, min(1.0, R[2, 0])))
    if abs(math.cos(b)) > 1e-6:
        a = math.atan2(R[2, 1], R[2, 2])
        c = math.atan2(R[1, 0], R[0, 0])
    else:
        a = math.atan2(-R[1, 2], R[1, 1])
        c = 0.0
    out = []
    for x in (a, b, c):
        d = math.degrees(x)
        d = round(d, 2) + 0.0
        if abs(d) < 0.005:
            d = 0.0
        out.append(d)
    return tuple(out)


def plan(p: Pocket, magnet: dict, clearance, grid: Grid, inst_matrix: np.ndarray, world_mesh: Mesh,
         hole_comp: float = 0.0, min_wall: float = 0.8, slot_wall_dir=None, sequential: bool = False) -> tuple:
    """Fill the computed fields of p. Returns (p, world_solid Mesh, object_solid Mesh)."""
    p.warnings, p.blocked = [], ""
    n = np.asarray(p.normal, float)
    n /= np.linalg.norm(n)
    pt = np.asarray(p.point, float)
    p.face = face_class(n)
    from .clearance import modelled_clearance
    kind = magnet_footprint(magnet)[0]
    model_xy = modelled_clearance(clearance.xy, hole_comp)
    spec = spec_for(magnet, p.fit, model_xy, clearance.z, p.options)
    p.shape = spec.shape
    p.footprint = [round(x, 3) for x in spec.footprint()]
    cavity_local = None
    R = frame_from_normal(n, spec.spin if p.fit not in ("sealed", "side_slot") else 0.0)
    if p.fit == "sealed":
        if sequential:
            p.blocked = "by_object"
        if p.face in ("top", "bottom"):
            cav = sealed_cavity(grid, float(pt[2]), p.face == "top", spec.cavity_height, spec.cover)
            p.warnings += cav.warnings
            p.cavity_world = [cav.bottom, cav.top]
            p.cover = cav.cover
            # world z -> local z along the outward normal (+z or -z)
            s = 1.0 if p.face == "top" else -1.0
            lz = sorted([(cav.bottom - pt[2]) * s, (cav.top - pt[2]) * s])
            cavity_local = (lz[0], lz[1])
            R = frame_from_normal(n, spec.spin)
        elif p.face == "side":
            # upright slot behind the wall: magnet stands on edge, dropped in from above
            up = np.array([0, 0, 1.0])
            depth_axis = -n
            width_axis = np.cross(up, n)
            mag_d = spec.size[0]
            slot_l = (mag_d if spec.shape != "rect" else spec.size[0]) + 2 * model_xy
            slot_w = spec.thickness + spec.clear_z
            slot_h = (mag_d if spec.shape != "rect" else spec.size[1]) + spec.clear_z
            cov = spec.cover
            zc = pt[2]
            bottom = grid.snap_down(zc - slot_h / 2)
            top = grid.snap_up(bottom + slot_h)
            spec = PocketSpec(shape="rect", size=(slot_l - 2 * model_xy, slot_w - 2 * model_xy), thickness=top - bottom,
                              fit="sealed", clear_xy=model_xy, clear_z=0.0, cover=cov)
            centre = pt + depth_axis * (cov + slot_w / 2)
            R = np.column_stack([width_axis, np.cross(up, width_axis), up])
            pt_local_origin = np.array([centre[0], centre[1], 0.0])
            p.cavity_world = [round(bottom, 5), round(top, 5)]
            p.cover = cov
            cavity_local = (bottom, top)
            pt = pt_local_origin
            if bottom < grid.top(1) - 1e-6:
                p.warnings.append("no_floor")
            if cov < 0.8:
                p.warnings.append("thin_cover")
            p.footprint = [round(slot_l, 3), round(slot_w, 3)]
        else:
            p.blocked = "tilted_face"
    elif p.fit == "side_slot":
        # magnet lies flat (axis vertical) at the clicked height, slides in through the wall
        if p.face != "side":
            p.blocked = "side_slot_needs_side_face"
        else:
            up = np.array([0, 0, 1.0])
            h = spec.cavity_height
            bottom = grid.snap_down(pt[2] - h / 2)
            top = grid.snap_up(bottom + h)
            inset = spec.footprint()[0] / 2 + float(p.options.get("slot_inset", 0.6))
            centre = pt - n * inset
            # slot mouth direction in the local XY frame
            R = np.column_stack([np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), up])
            ang = math.atan2(n[1], n[0])
            spec.fit = "side_slot"
            spec.slot_angle = ang
            spec.slot_length = inset + 1.0
            spec.spin = 0.0
            pt = np.array([centre[0], centre[1], 0.0])
            cavity_local = (bottom, top)
            p.cavity_world = None
    else:
        if p.face == "tilted":
            p.warnings.append("tilted_face")
    if p.blocked:
        return p, None, None
    local = pocket_mesh(spec, cavity=cavity_local)
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = pt
    world = local.transformed(M)
    inv = np.linalg.inv(inst_matrix)
    obj = world.transformed(inv)
    p.depth = round(spec.cavity_height + spec.depth_offset, 3) if p.fit in ("press", "glue") else round(
        (cavity_local[1] - cavity_local[0]) if cavity_local else 0, 3)
    # pause
    if p.fit == "sealed" and p.cavity_world:
        p.pause_z = pause_layer_z(p.cavity_world[1], grid=grid)
        if p.pause_z is not None and p.pause_z <= grid.top(1) + 1e-6:
            p.blocked = "pause_too_low"
    # card
    p.card = make_card(p, spec, cavity_local, M, inst_matrix, obj)
    llo, lhi = local.bbox()
    p.card["world_centre"] = [round(float(x), 4) for x in M[:3, :3] @ ((llo + lhi) / 2) + M[:3, 3]]
    p.card["world_size"] = [round(float(x), 4) for x in (lhi - llo)]
    sc = np.linalg.norm(inst_matrix[:3, :3], axis=0)
    olo, ohi = obj.bbox()
    p.card["stl_world_centre"] = [round(float(x), 4) for x in inst_matrix[:3, :3] @ ((olo + ohi) / 2) + inst_matrix[:3, 3]]
    p.card["stl_world_size"] = [round(float(x), 4) for x in (ohi - olo) * sc]
    # wall check
    if world_mesh is not None and len(world_mesh.F):
        thin, breaks = wall_check(world_mesh, world, M, p.fit, ignore=p.options.get("_old_hole"))
        if breaks:
            p.warnings.append("breaks_surface")
        elif thin is not None and thin < min_wall:
            p.warnings.append(f"thin_wall:{thin:.2f}")
    return p, world, obj


def make_card(p: Pocket, spec: PocketSpec, cavity_local, M_local_world, inst, obj_mesh: Mesh) -> dict:
    Rinst = inst[:3, :3]
    sc = np.linalg.norm(Rinst, axis=0)
    Rpure = Rinst / sc
    uniform = bool(np.allclose(sc, sc[0], rtol=1e-4))
    prim = simple_primitive(spec, cavity_local)
    inv = np.linalg.inv(inst)
    card = {"uniform_scale": uniform, "scale": [round(float(x), 5) for x in sc]}
    if prim:
        kind, size, zc = prim
        centre_world = M_local_world[:3, :3] @ np.array([0, 0, zc]) + M_local_world[:3, 3]
        centre_obj = inv[:3, :3] @ centre_world + inv[:3, 3]
        R_obj = Rpure.T @ M_local_world[:3, :3]
        rot = euler_xyz(R_obj)
        size_obj = [float(s) / float(sc[0]) for s in size] if uniform else [float(s) for s in size]
        card.update(primitive=kind, size=[round(s, 3) for s in size_obj],
                    position=[round(float(x), 3) for x in centre_obj], rotation=list(rot))
    lo, hi = obj_mesh.bbox()
    card["stl_position"] = [round(float(x), 3) for x in (lo + hi) / 2]
    card["stl_size"] = [round(float(x), 3) for x in hi - lo]
    card["name"] = part_name(p)
    return card


def part_name(p: Pocket) -> str:
    pole = f" {p.pole_up}-up" if p.pole_up else (f" {p.pole_out}-out" if p.pole_out else "")
    return f"MagForge #{p.n} {p.label}{pole}".replace("×", "x")


def _in_old_hole(pt, hole, pad=0.03):
    """Is a point inside a detected hole that a filler part will fill (so it counts as material)?"""
    if not hole:
        return False
    c = np.asarray(hole["centre"], float)
    a = np.asarray(hole["axis"], float)
    d = np.asarray(pt, float) - c
    s = float(d @ a)
    r = float(np.linalg.norm(d - a * s))
    return abs(s) <= hole["half"] + pad and r <= hole["r"] + pad


def _first_real_hit(model, start, d, tris, nrm, hole):
    """First hit outside the old hole (hits on the old hole's own wall are skipped)."""
    t, f = ray_hits(model, start, d, tris=tris)
    for ti, fi in zip(t, f):
        if hole and _in_old_hole(start + d * ti, hole):
            continue
        return ti, fi
    return None, None


def wall_check(model: Mesh, pocket_world: Mesh, M_local_world, fit, ignore=None) -> tuple:
    """Thinnest material around the pocket (mm), and whether the pocket leaves the part where it
    should not. Rays go outwards from points on the pocket's wall, floor and (sealed) roof."""
    R = M_local_world[:3, :3]
    o = M_local_world[:3, 3]
    V = pocket_world.V
    local_z = (V - o) @ R[:, 2]
    keep = local_z < -0.05
    if fit in ("sealed", "side_slot"):
        keep = np.ones(len(V), bool)
    idx = np.nonzero(keep)[0]
    if len(idx) == 0:
        return None, False
    step = max(1, len(idx) // 40)
    sample = idx[::step]
    centre = V[idx].mean(axis=0)
    # only triangles near the pocket: keeps big models fast. A ray that finds nothing within
    # REACH mm is counted as thick material, not as a break-out.
    REACH = 25.0
    plo, phi = V.min(axis=0) - REACH, V.max(axis=0) + REACH
    allt = model.tris
    near = np.all((allt.max(axis=1) >= plo) & (allt.min(axis=1) <= phi), axis=1)
    tris = allt[near]
    nrm_model = model.normals()[near]
    cropped = not near.all()
    thinnest, breaks = None, False
    if fit == "side_slot":
        # the slot mouth is meant to open through the wall: only test the round/rect seat
        horiz = V[sample] - centre
        horiz[:, 2] = 0
        rad = np.linalg.norm(horiz, axis=1)
        sample = sample[rad <= np.percentile(rad, 60)]
        centre = V[idx][np.linalg.norm((V[idx] - V[idx].mean(axis=0))[:, :2], axis=1) <= np.percentile(rad, 60)].mean(axis=0)
    for vi in sample:
        q = V[vi]
        if fit not in ("sealed", "side_slot"):
            # lift off the floor plane: a ray that grazes an existing hole's floor gives false hits
            q = q + R[:, 2] * min(0.15, max(0.0, -float((q - o) @ R[:, 2]) * 0.5))
        d = q - centre
        # push direction outwards from the pocket, keep it in the face plane for walls
        if fit not in ("sealed", "side_slot"):
            d = d - R[:, 2] * (d @ R[:, 2])
            if np.linalg.norm(d) < 1e-6:
                continue  # the floor centre: the floor ray below covers it
        if np.linalg.norm(d) < 1e-9:
            continue
        d = d / np.linalg.norm(d)
        start = q + d * 1e-3
        t0, f0 = _first_real_hit(model, start, d, tris, nrm_model, ignore)
        if t0 is None:
            if not cropped or _first_real_hit(model, start, d, model.tris, model.normals(), ignore)[0] is None:
                breaks = True
            continue
        if nrm_model[f0] @ d < 0:
            if fit in ("sealed", "side_slot") and t0 < 1e-2:
                continue
            breaks = True
            continue
        thinnest = t0 if thinnest is None else min(thinnest, t0)
    # floor / roof straight along the axis
    for sgn in (-1.0, 1.0) if fit in ("sealed",) else (-1.0,):
        a = R[:, 2] * sgn
        ext = (V - centre) @ a
        q = centre + a * (ext.max() + 1e-3)
        t0, f0 = _first_real_hit(model, q, a, tris, nrm_model, ignore)
        if t0 is None:
            if not cropped or _first_real_hit(model, q, a, model.tris, model.normals(), ignore)[0] is None:
                breaks = True
        elif nrm_model[f0] @ a < 0:
            breaks = True
        else:
            thinnest = t0 if thinnest is None else min(thinnest, t0)
    return (None if thinnest is None else round(float(thinnest), 3)), breaks


WARNING_TEXT = {
    "thin_cover": "The cover over the magnet is under two layers. It may break through.",
    "no_floor": "There is no printed layer under the pocket.",
    "tilted_face": "This face is tilted. An open pocket works, a sealed one does not.",
    "breaks_surface": "The pocket breaks out of the part somewhere. Move it or use a smaller magnet.",
    "by_object": "Print sequence is 'by object': layer pauses would stop the wrong object.",
    "pause_too_low": "The pause would be on the first layer. Raise the pocket.",
    "side_slot_needs_side_face": "Side slots go on an upright side face.",
}


def warning_text(code: str) -> str:
    if code.startswith("thin_wall:"):
        return f"Thinnest wall is {code.split(':', 1)[1]} mm. It may crack or show through."
    return WARNING_TEXT.get(code, code)


def snap_to_surface(world_mesh: Mesh, point, normal, reach=5.0):
    """Project a point onto the mesh along -normal. Returns (point, normal) or (None, None)."""
    n = np.asarray(normal, float)
    start = np.asarray(point, float) + n * reach
    t, f = ray_hits(world_mesh, start, -n)
    if len(t) == 0:
        return None, None
    hit = start - n * t[0]
    return hit, world_mesh.normals()[f[0]]
