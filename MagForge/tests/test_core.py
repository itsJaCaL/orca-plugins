"""MagForge unit tests (standard library unittest).  Run:  python -m unittest discover -s tests"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

from fake_host import FakeHost  # noqa: E402
from magforge import bom, clearance, coupon, detect, gcode_post, layers, library, match, pocket  # noqa: E402
from magforge.meshio import Mesh, merge, read_stl, write_stl, ray_hits  # noqa: E402
from magforge.session import Session, safe_call  # noqa: E402
from magforge.solids import cell, rect_polygon, regular_polygon  # noqa: E402

OUTER = rect_polygon(20, 20)


def rotx(m, deg):
    a = math.radians(deg)
    M = np.eye(4)
    M[:3, :3] = [[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]]
    return m.transformed(M)


def uv_sphere(r, c=(0, 0, 0), n=24):
    V = [[0, 0, r]]
    for i in range(1, n):
        th = math.pi * i / n
        for j in range(2 * n):
            ph = math.pi * j / n
            V.append([r * math.sin(th) * math.cos(ph), r * math.sin(th) * math.sin(ph), r * math.cos(th)])
    V.append([0, 0, -r])
    F = []
    m = 2 * n
    for j in range(m):
        F.append((0, 1 + j, 1 + (j + 1) % m))
    for i in range(n - 2):
        a, b = 1 + i * m, 1 + (i + 1) * m
        for j in range(m):
            k = (j + 1) % m
            F += [(a + j, b + j, b + k), (a + j, b + k, a + k)]
    last = len(V) - 1
    base = 1 + (n - 2) * m
    for j in range(m):
        F.append((last, base + (j + 1) % m, base + j))
    return Mesh(np.array(V) + np.asarray(c, float), np.array(F))


class Geometry(unittest.TestCase):
    def test_circle_fit_noise(self):
        rng = np.random.default_rng(1)
        a = rng.uniform(0, 2 * math.pi, 400)
        pts = np.column_stack([3 + 5 * np.cos(a), -2 + 5 * np.sin(a)]) + rng.normal(0, 0.01, (400, 2))
        cx, cy, r, rms = detect.fit_circle(pts)
        self.assertAlmostEqual(cx, 3, places=2)
        self.assertAlmostEqual(cy, -2, places=2)
        self.assertAlmostEqual(r, 5, places=2)
        self.assertLess(rms, 0.02)

    def test_sphere_fit(self):
        s = uv_sphere(4, (1, 2, 3))
        c, r, rms = detect.fit_sphere(s.V)
        self.assertTrue(np.allclose(c, [1, 2, 3], atol=1e-6))
        self.assertAlmostEqual(r, 4, places=6)

    def test_pocket_meshes_closed(self):
        specs = [pocket.PocketSpec("round", (6,), 3), pocket.PocketSpec("rect", (10, 5), 2, vents=True),
                 pocket.PocketSpec("hex", (8,), 3, chamfer=0.5), pocket.PocketSpec("round", (6,), 3, ribs=4),
                 pocket.PocketSpec("round", (6,), 3, fit="side_slot", slot_length=10),
                 pocket.PocketSpec("round", (6,), 3, fit="glue", glue_channel=True),
                 pocket.PocketSpec("rect", (10, 5), 2, fit="sealed")]
        for sp in specs:
            m = pocket.pocket_mesh(sp)
            self.assertTrue(m.is_watertight(), sp)
            self.assertGreater(m.volume(), 0, sp)

    def test_pocket_never_undersized(self):
        sp = pocket.PocketSpec("round", (6,), 3, clear_xy=0.1)
        m = pocket.pocket_mesh(sp)
        # every point of the inscribed outline is at least the footprint radius from the axis
        r = np.hypot(m.V[:, 0], m.V[:, 1])
        ring = r[r > 1.0]
        self.assertGreaterEqual(ring.min() + 1e-9, 6.2 / 2 * math.cos(math.pi / 192) * (1 / math.cos(math.pi / 192)) - 1e-6)

    def test_stl_roundtrip(self):
        d = tempfile.mkdtemp()
        try:
            m = pocket.cylinder(6, 3)
            p = os.path.join(d, "a.stl")
            write_stl(p, m)
            m2 = read_stl(p)
            self.assertEqual(len(m2.F), len(m.F))
            self.assertAlmostEqual(m2.volume(), m.volume(), places=3)
        finally:
            shutil.rmtree(d)


class Detection(unittest.TestCase):
    def one(self, mesh):
        r = detect.detect(mesh)
        self.assertEqual(len(r), 1, r)
        return r[0]

    def test_blind_round(self):
        c = self.one(cell(OUTER, regular_polygon(3.1, 64), 10, 3.1))
        self.assertEqual((c["kind"], c["ends"]), ("round", "blind"))
        self.assertAlmostEqual(c["d_usable"], 6.2 * math.cos(math.pi / 64), places=3)
        self.assertAlmostEqual(c["depth"], 3.1, places=3)
        self.assertTrue(np.allclose(c["open_dir"], [0, 0, 1]))

    def test_low_poly_uses_inscribed(self):
        c = self.one(cell(OUTER, regular_polygon(3.1, 8, math.pi / 8), 10, 3.1))
        self.assertEqual(c["kind"], "round")
        self.assertEqual(c["sides"], 8)
        self.assertAlmostEqual(c["d_usable"], 6.2 * math.cos(math.pi / 8), places=3)
        self.assertAlmostEqual(c["d_fit"], 6.2, places=3)

    def test_through(self):
        c = self.one(cell(OUTER, regular_polygon(2.5, 48), 10, 10, "through"))
        self.assertEqual(c["ends"], "through")

    def test_rect(self):
        c = self.one(cell(OUTER, rect_polygon(10.2, 5.2), 10, 2.2))
        self.assertEqual((c["kind"], c["ends"]), ("rect", "blind"))
        self.assertAlmostEqual(c["length"], 10.2, places=3)
        self.assertAlmostEqual(c["width"], 5.2, places=3)

    def test_hex(self):
        c = self.one(cell(OUTER, regular_polygon(4 / math.cos(math.pi / 6), 6), 10, 3))
        self.assertEqual(c["kind"], "hex")
        self.assertAlmostEqual(c["across_flats"], 8.0, places=3)

    def test_enclosed(self):
        c = self.one(cell(OUTER, regular_polygon(3.1, 64), 10, (4, 7.2), "enclosed"))
        self.assertEqual(c["ends"], "enclosed")
        self.assertAlmostEqual(c["depth"], 3.2, places=3)

    def test_tilted(self):
        c = self.one(rotx(cell(OUTER, regular_polygon(3.1, 64), 10, 3.1), 30))
        self.assertTrue(np.allclose(np.abs(c["axis"]), [0, 0.5, math.sqrt(3) / 2], atol=1e-4))
        self.assertEqual(c["ends"], "blind")

    def test_sphere_void(self):
        box = pocket.box((20, 20, 20), (0, 0, 10))
        m = merge([box, uv_sphere(3, (0, 0, 10)).flipped()])
        c = self.one(m)
        self.assertEqual((c["kind"], c["ends"]), ("sphere", "enclosed"))
        self.assertAlmostEqual(c["d_fit"], 6.0, places=2)

    def test_peg_is_not_a_hole(self):
        self.assertEqual(detect.detect(pocket.cylinder(6, 10)), [])

    def test_touching_bodies_make_no_fake_voids(self):
        cells = [cell(rect_polygon(16, 16), regular_polygon(3.1, 64), 6, 3.1, centre=(sx * 8, 0)) for sx in (-1, 1)]
        r = detect.detect(merge(cells))
        self.assertTrue(all(c["kind"] == "round" for c in r), r)


class Clearance(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.st = clearance.ClearanceStore(os.path.join(self.d, "c.json"))

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_defaults_and_filament(self):
        pla = self.st.lookup("P", "F", "PLA", "press", "round")
        petg = self.st.lookup("P", "F2", "PETG", "press", "round")
        self.assertEqual(pla.source, "default")
        self.assertAlmostEqual(petg.xy - pla.xy, 0.05)

    def test_lookup_order(self):
        self.st.set_override("P", "press", {"round": 0.3})
        self.assertEqual(self.st.lookup("P", "F", "PLA", "press", "round").source, "override")
        self.st.set_calibrated("P", "Other PLA", "PLA", "press", "round", 0.12)
        self.assertEqual(self.st.lookup("P", "F", "PLA", "press", "round").source, "calibrated (type)")
        self.st.set_calibrated("P", "F", "PLA", "press", "round", 0.11)
        c = self.st.lookup("P", "F", "PLA", "press", "round")
        self.assertEqual((c.source, c.xy), ("calibrated", 0.11))
        st2 = clearance.ClearanceStore(os.path.join(self.d, "c.json"))
        self.assertEqual(st2.lookup("P", "F", "PLA", "press", "round").xy, 0.11)

    def test_compensation_not_twice(self):
        self.assertAlmostEqual(clearance.modelled_clearance(0.15, 0.05), 0.10)
        self.assertAlmostEqual(clearance.modelled_clearance(0.15, None), 0.15)

    def test_coupon_steps(self):
        s = clearance.coupon_steps(0.1, 5, 0.05)
        self.assertEqual(s, [0.0, 0.05, 0.1, 0.15, 0.2])


class Layers(unittest.TestCase):
    def test_snap(self):
        g = layers.Grid(0.2, 0.2)
        self.assertAlmostEqual(g.snap_down(5.31), 5.2)
        self.assertAlmostEqual(g.snap_up(5.21), 5.4)
        self.assertAlmostEqual(g.snap_up(5.4), 5.4)

    def test_sealed_top_face(self):
        g = layers.Grid(0.2, 0.2)
        c = layers.sealed_cavity(g, 10.0, True, 3.2, 1.0)
        self.assertEqual((c.bottom, c.top), (5.8, 9.0))
        self.assertGreaterEqual(c.cover, 1.0)
        self.assertGreaterEqual(c.top - c.bottom, 3.2 - 1e-9)

    def test_sealed_bottom_face(self):
        g = layers.Grid(0.3, 0.2)
        c = layers.sealed_cavity(g, 0.0, False, 2.1, 0.9)
        self.assertGreaterEqual(c.bottom, 0.9 - 1e-9)
        self.assertGreaterEqual(c.top - c.bottom, 2.1 - 1e-9)

    def test_pause_rule(self):
        g = layers.Grid(0.2, 0.2)
        self.assertAlmostEqual(layers.pause_layer_z(9.2, grid=g), 9.4)
        self.assertAlmostEqual(layers.pause_layer_z(9.3, grid=g), 9.6)  # cavity top mid-layer
        tops = [0.2, 0.4, 0.6, 0.8, 0.9, 1.0, 1.1]  # variable layers from G-code
        self.assertAlmostEqual(layers.pause_layer_z(0.8, layer_tops=tops), 0.9)

    def test_grouping(self):
        g = layers.group_pauses([{"pause_z": 5.4}, {"pause_z": 9.2}, {"pause_z": 5.4000001}])
        self.assertEqual([len(x["items"]) for x in g], [2, 1])


GCODE = """; HEADER_BLOCK_START
; generated by OrcaSlicer
; HEADER_BLOCK_END
M83
;LAYER_CHANGE
;Z:0.2
;HEIGHT:0.2
; printing object Base id:0 copy 0
G1 X10 Y10 E1
;LAYER_CHANGE
;Z:0.4
;HEIGHT:0.2
G1 X11 Y10 E1
;LAYER_CHANGE
;Z:0.6
;HEIGHT:0.2
G1 X12 Y10 E1
; CONFIG_BLOCK_START
; gcode_flavor = klipper
; machine_pause_gcode = PAUSE
; print_sequence = by layer
; CONFIG_BLOCK_END
"""


class GcodePost(unittest.TestCase):
    def plan(self, top=0.4, objs=("Base",)):
        return {"pauses": [{"cavity_top": top, "message": "MagForge pause 1/1: insert 2 x 6×3 disc", "objects": list(objs)}],
                "options": {"mode": "auto", "message": True, "park": False, "bom_comments": True},
                "bom_lines": ["MAGFORGE BOM: 2 x 6x3"]}

    def test_insert_before_layer(self):
        lines = GCODE.splitlines(True)
        new, rep = gcode_post.process(lines, self.plan())
        text = "".join(new)
        self.assertEqual(len(rep["inserted"]), 1)
        self.assertEqual(rep["inserted"][0]["z"], 0.6)
        i_pause = text.index("PAUSE\n")
        self.assertLess(i_pause, text.index(";Z:0.6"))
        self.assertGreater(i_pause, text.index(";Z:0.4"))
        self.assertIn("M117 MagForge pause 1/1: insert 2 x 6x3 disc", text)  # ASCII on the printer
        self.assertIn("; MAGFORGE BOM: 2 x 6x3", text)
        new2, rep2 = gcode_post.process(new, self.plan())
        self.assertTrue(rep2["already"])

    def test_by_object_refused(self):
        lines = GCODE.replace("by layer", "by object").splitlines(True)
        _, rep = gcode_post.process(lines, self.plan())
        self.assertFalse(rep["inserted"])
        self.assertTrue(rep["errors"])

    def test_other_plate_skipped(self):
        _, rep = gcode_post.process(GCODE.splitlines(True), self.plan(objs=("Lid",)))
        self.assertFalse(rep["inserted"])
        self.assertEqual(rep["skipped"][0]["why"], "object not in this plate")

    def test_park_restores_position(self):
        p = self.plan()
        p["options"].update(park=True, park_x=5, park_y=6, zhop=4, purge_mm=2, retract_mm=1)
        new, _ = gcode_post.process(GCODE.splitlines(True), p)
        text = "".join(new)
        self.assertIn("G1 X5.000 Y6.000", text)
        self.assertIn("G1 X11.000 Y10.000", text)

    def test_existing_pause_only_message(self):
        g = GCODE.replace(";LAYER_CHANGE\n;Z:0.6", ";LAYER_CHANGE\n;Z:0.6\n; PAUSE_PRINTING\nPAUSE")
        new, rep = gcode_post.process(g.splitlines(True), self.plan())
        self.assertTrue(rep["inserted"][0]["message_only"])
        self.assertEqual("".join(new).count("\nPAUSE\n"), 1)


class Library(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.lib = library.Library(self.d)

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_catalogue(self):
        cat = self.lib.catalogue
        self.assertGreater(len(cat), 500)
        self.assertEqual(len({m["id"] for m in cat}), len(cat))
        for m in cat:
            library.validate(dict(m), user=False)
            if "pull_kg_est" in m:
                self.assertTrue(m.get("pull_is_estimate"))
        pop = [m for m in cat if "popular" in m["tags"]]
        self.assertGreater(len(pop), 40)

    def test_search_popular_first(self):
        r = self.lib.search(text="6x3")
        self.assertEqual(r["items"][0]["id"], "disc-6x3")

    def test_user_crud_and_files(self):
        m = self.lib.add({"shape": "disc", "dims": {"d": 6.35, "t": 3.18}, "name": "1/4 x 1/8", "grade": "N42"})
        self.assertTrue(m["id"].startswith("u-"))
        dup = self.lib.duplicate(m["id"])
        self.lib.update(dup["id"], dict(dup, dims={"d": 7, "t": 2}))
        self.lib.set_favourite(m["id"], True)
        self.lib.set_favourite("disc-6x3", True)
        lib2 = library.Library(self.d)
        self.assertEqual(len(lib2.user), 2)
        self.assertTrue(lib2.get("disc-6x3")["favourite"])
        self.assertEqual(lib2.search()["items"][0]["favourite"], True)
        csv_text = self.lib.export_csv()
        js = self.lib.export_json()
        self.lib.delete(m["id"])
        self.assertRaises(library.ValidationError, self.lib.delete, "disc-6x3")
        r = self.lib.import_text(csv_text, "x.csv")
        self.assertEqual(r["added"], 2, r)
        r = self.lib.import_text(js, "x.json")
        self.assertEqual(r["added"], 2)
        r = self.lib.import_text("shape,d,t\ndisc,abc,2\nring,10,3\n", "bad.csv")
        self.assertEqual(r["added"], 0)
        self.assertEqual(len(r["errors"]), 2)

    def test_ring_inner_diameter_survives_csv(self):
        self.lib.add({"shape": "ring", "dims": {"od": 10, "id": 4, "t": 3}})
        r = self.lib.import_text(self.lib.export_csv(), "r.csv")
        self.assertEqual(r["added"], 1, r)
        self.assertEqual(self.lib.user[-1]["dims"]["id"], 4)


class Matching(unittest.TestCase):
    def test_6x3_snug_in_6p2_hole(self):
        lib = library.Library(None)
        cav = {"kind": "round", "ends": "blind", "d_usable": 6.2, "depth": 3.1}
        st = clearance.ClearanceStore(os.path.join(tempfile.mkdtemp(), "c.json"))
        res = match.match(cav, lib.all(), lambda f, k: st.lookup("P", "F", "PLA", f, k))
        self.assertEqual(res["snug"][0]["magnet"]["id"], "disc-6x3")
        self.assertTrue(all(r["clear"] < 0.05 or r["verdict"] != "tight" for r in res["tight"]))

    def test_compensation_counts(self):
        lib = library.Library(None)
        cav = {"kind": "round", "ends": "blind", "d_usable": 6.0, "depth": 3.1}
        st = clearance.ClearanceStore(os.path.join(tempfile.mkdtemp(), "c.json"))
        f = lambda fit, k: st.lookup("P", "F", "PLA", fit, k)
        without = match.match(cav, lib.all(), f)
        with_c = match.match(cav, lib.all(), f, hole_comp=0.1)
        self.assertNotIn("disc-6x3", [r["magnet"]["id"] for r in without["snug"]])
        self.assertIn("disc-6x3", [r["magnet"]["id"] for r in with_c["snug"]])


class SessionFlow(unittest.TestCase):
    def setUp(self):
        self.h = FakeHost()
        self.oid = self.h.add_object("Base", cell(rect_polygon(30, 30), regular_polygon(3.1, 64), 10, 3.1))
        self.s = Session(self.h)
        self.s.refresh(True)

    def tearDown(self):
        shutil.rmtree(self.h.dir, ignore_errors=True)

    def test_sealed_pocket_card_and_pause(self):
        d = self.s.add({"object_id": self.oid, "magnet_id": "disc-6x3", "fit": "sealed", "point": [7, 7, 10],
                        "normal": [0, 0, 1], "pole": "S"})
        self.assertEqual(d["cavity_world"], [5.8, 9.0])
        self.assertAlmostEqual(d["pause_z"], 9.2)
        self.assertEqual(d["card"]["primitive"], "Cylinder")
        self.assertEqual(d["card"]["rotation"], [0.0, 0.0, 0.0])
        self.assertEqual(d["pole_up"], "S")
        self.assertTrue(os.path.exists(d["stl"]))
        json.dumps(d)  # page-safe
        self.assertEqual(self.s.gcode_plan()["pauses"], [])  # no part in Orca yet: no pause
        self.assertEqual(len(self.s.bom()["pauses"]), 1)       # but the plan shows it
        c = d["card"]
        M = np.eye(4)
        M[:3, 3] = c["position"]
        self.h.add_negative(self.oid, c["name"], pocket.cylinder(c["size"][0], c["size"][2], 128, -c["size"][2] / 2), M)
        self.s.refresh(False)
        g = self.s.gcode_plan()
        self.assertEqual(g["pauses"][0]["cavity_top"], 9.0)
        self.assertIn("S side UP", g["pauses"][0]["message"])

    def test_negative_part_is_found(self):
        d = self.s.add({"object_id": self.oid, "magnet_id": "disc-6x3", "fit": "press", "point": [-8, 8, 10],
                        "normal": [0, 0, 1]})
        self.assertEqual(self.s.pockets[0]["status"], "missing") if "status" in self.s.pockets[0] else None
        # the user adds the part in Orca with the card values (object frame)
        c = d["card"]
        cyl = pocket.cylinder(c["size"][0], c["size"][2], segments=128, z0=-c["size"][2] / 2)
        M = np.eye(4)
        M[:3, 3] = c["position"]
        self.h.add_negative(self.oid, c["name"], cyl, M)
        self.s.refresh(False)
        p = self.s.pockets[0]
        self.assertEqual(p["status"], "ok", p.get("status_detail"))
        # a wrong size is reported
        self.h.objects[0]["volumes"].pop()
        self.h.add_negative(self.oid, c["name"], pocket.cylinder(5.5, c["size"][2], 128, -c["size"][2] / 2), M)
        self.s.refresh(False)
        self.assertEqual(self.s.pockets[0]["status"], "size")

    def test_side_slot_and_upright(self):
        d = self.s.add({"object_id": self.oid, "magnet_id": "disc-6x3", "fit": "side_slot", "point": [15, 0, 5],
                        "normal": [1, 0, 0]})
        self.assertNotIn("breaks_surface", d["warnings"])
        self.assertIsNone(d["card"].get("primitive"))
        d = self.s.add({"object_id": self.oid, "magnet_id": "disc-10x3", "fit": "sealed", "point": [15, -8, 5],
                        "normal": [1, 0, 0]})
        self.assertIn("breaks_surface", d["warnings"])  # a 10 mm magnet on edge does not fit in 10 mm

    def test_edge_pocket_breaks(self):
        d = self.s.add({"object_id": self.oid, "magnet_id": "disc-6x3", "fit": "press", "point": [-13, 8, 10],
                        "normal": [0, 0, 1]})
        self.assertIn("breaks_surface", d["warnings"])

    def test_detect_use_and_resize(self):
        self.s.detect()
        c = self.s.cavities[self.oid][0]
        self.assertEqual(c["best"]["magnet_id"], "disc-6x3")
        big = self.s.use_hole({"object_id": self.oid, "cavity_id": c["id"], "magnet_id": "disc-8x3"})["pockets"][0]
        self.assertEqual(big["resize"], "enlarge")
        self.assertEqual(big["warnings"], [])
        small = self.s.use_hole({"object_id": self.oid, "cavity_id": c["id"], "magnet_id": "disc-5x3"})["pockets"][0]
        self.assertEqual(small["resize"], "shrink")
        self.assertEqual(small["filler"]["type"], "Part")
        self.assertNotIn("breaks_surface", small["warnings"])  # the filler fills the old hole

    def test_moved_object_replans(self):
        d = self.s.add({"object_id": self.oid, "magnet_id": "disc-6x3", "fit": "sealed", "point": [7, 7, 10],
                        "normal": [0, 0, 1]})
        o = self.h.objects[0]
        M = o["instances"][0].copy()
        M[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
        M[0, 3] += 20
        o["instances"][0] = M
        self.s.refresh(True)
        p = self.s.pockets[0]
        self.assertEqual(p["card"]["position"], d["card"]["position"])
        self.assertTrue(np.allclose(p["point"], [13, 7, 10], atol=1e-6))

    def test_existing_holes_need_no_part(self):
        self.s.detect()
        c = self.s.cavities[self.oid][0]
        d = self.s.use_hole({"object_id": self.oid, "cavity_id": c["id"], "magnet_id": "disc-6x3"})["pockets"][0]
        self.assertEqual((d["source"], d["status"]), ("existing", "ok"))
        self.s.refresh(False)
        self.assertEqual(self.s.pockets[0]["status"], "ok")
        self.assertEqual(self.s.bom()["total"], 1)

    def test_sealed_void_gets_its_pause(self):
        h = FakeHost()
        oid = h.add_object("Void", cell(rect_polygon(40, 30), regular_polygon(3.1, 64), 12, (6.0, 9.2), "enclosed"))
        s = Session(h)
        s.refresh(True)
        s.detect()
        c = s.cavities[oid][0]
        d = s.use_hole({"object_id": oid, "cavity_id": c["id"], "magnet_id": "disc-6x3"})["pockets"][0]
        self.assertEqual(d["fit"], "sealed")
        self.assertAlmostEqual(d["cavity_world"][1], 9.2, places=2)
        self.assertAlmostEqual(d["pause_z"], 9.4)
        g = s.gcode_plan()
        self.assertEqual([round(p["cavity_top"], 2) for p in g["pauses"]], [9.2])

    def test_auto_voids(self):
        h = FakeHost()
        a = h.add_object("Void A", cell(rect_polygon(40, 30), regular_polygon(3.1, 64), 12, (6.0, 9.2), "enclosed"))
        s = Session(h)
        s.refresh(True)
        added = s.auto_voids()
        self.assertEqual(len(added), 1)
        self.assertTrue(added[0]["auto"])
        self.assertAlmostEqual(added[0]["pause_z"], 9.4)
        self.assertEqual(s.auto_voids(), [])                       # not twice
        b = h.add_object("Void B", cell(rect_polygon(40, 30), regular_polygon(3.1, 64), 12, (2.0, 5.2), "enclosed"),
                         offset=(60, 0, 0))
        s.refresh(True)
        self.assertEqual(len(s.auto_voids()), 1)                   # a new object gets its own
        self.assertEqual(sorted(g["z"] for g in s.pause_groups()), [5.4, 9.4])
        s.delete([added[0]["n"]])                                  # deleted stays deleted
        s.refresh(True)
        self.assertEqual(s.auto_voids(), [])
        self.assertEqual(s.restore_dismissed()["added"], 1)        # until brought back
        s.settings["auto_voids"] = False
        s.delete([p["n"] for p in s.pockets])
        self.assertEqual(s.auto_voids(), [])

    def test_auto_skips_void_planned_by_hand(self):
        h = FakeHost()
        oid = h.add_object("Void", cell(rect_polygon(40, 30), regular_polygon(3.1, 64), 12, (6.0, 9.2), "enclosed"))
        s = Session(h)
        s.refresh(True)
        s.detect()  # runs auto too
        self.assertEqual(len(s.pockets), 1)
        p = s.pockets[0]
        p.pop("obj_cavity")          # like a pocket from an older version
        p["auto"] = False
        self.assertEqual(s.auto_voids(), [])

    def test_existing_void_follows_a_flip(self):
        h = FakeHost()
        oid = h.add_object("Void", cell(rect_polygon(40, 30), regular_polygon(3.1, 64), 12, (2.0, 5.2), "enclosed"))
        s = Session(h)
        s.refresh(True)
        p = s.auto_voids()[0]
        self.assertAlmostEqual(p["cavity_world"][1], 5.2, places=2)
        o = h.objects[0]
        M = o["instances"][0].copy()
        M[:3, :3] = [[1, 0, 0], [0, -1, 0], [0, 0, -1]]           # turned upside down
        o["instances"][0] = M
        s.refresh(True)
        q = s.pockets[0]
        self.assertAlmostEqual(q["cavity_world"][1], 12 - 2.0, places=2)
        self.assertAlmostEqual(q["pause_z"], 10.2)

    def test_old_version_pockets_replanned(self):
        d = self.s.add({"object_id": self.oid, "magnet_id": "disc-6x3", "fit": "press", "point": [-8, 8, 10],
                        "normal": [0, 0, 1]})
        self.s.pockets[0]["v"] = "0.0.1"
        self.s.pockets[0]["warnings"] = ["stale"]
        self.s.refresh(True)
        self.assertEqual(self.s.pockets[0]["warnings"], [])
        self.assertEqual(self.s.pockets[0]["card"]["position"], d["card"]["position"])

    def test_patterns_and_bom(self):
        d = self.s.add({"object_id": self.oid, "magnet_id": "disc-6x3", "fit": "sealed", "point": [-8, -8, 10],
                        "normal": [0, 0, 1], "pole": "N"})
        r = self.s.pattern({"n": d["n"], "type": "linear", "count": 3, "spacing": 8, "angle": 0, "alternate": True})
        self.assertEqual(len(r["pockets"]), 2)
        b = self.s.bom()
        self.assertEqual(b["total"], 3)
        self.assertEqual(len(b["pauses"]), 1)
        self.assertIn("3 x 6×3 disc", b["pauses"][0]["message"])

    def test_pipeline_step_off_is_reported(self):
        self.assertTrue(self.s.printer()["pipeline_on"])
        self.h.cfg["slicing_pipeline_plugin"] = ["Dynamic Flow Temp Adjuster"]
        pr = self.s.printer()
        self.assertFalse(pr["pipeline_on"])
        self.assertIn("pipeline_off", [w["code"] for w in pr["warnings"]])
        self.h.cfg["slicing_pipeline_plugin"] = "Dynamic Flow Temp Adjuster;MagForge pauses"
        self.assertTrue(self.s.printer()["pipeline_on"])

    def test_gcode_is_ascii(self):
        lines = GCODE.splitlines(True)
        new, _ = gcode_post.process(lines, {"pauses": [{"cavity_top": 0.4, "message": "insert 2 × 6×3 Ø disc"}],
                                            "options": {}, "bom_lines": ["MAGFORGE BOM: 2 × 6×3 disc"]})
        "".join(new).encode("ascii")

    def test_by_object_blocks_sealed(self):
        self.h.cfg["print_sequence"] = "by object"
        _, err = safe_call(self.s.add, {"object_id": self.oid, "magnet_id": "disc-6x3", "fit": "sealed",
                                        "point": [7, 7, 10], "normal": [0, 0, 1]})
        self.assertEqual(err["code"], "blocked")

    def test_coupon(self):
        r = self.s.make_coupon({"magnet_id": "disc-6x3", "fit": "press", "count": 7})
        self.assertEqual(len(r["layout"]), 7)
        self.assertTrue(os.path.exists(r["path"]))
        self.assertEqual(self.h.opened, [r["path"]])
        self.s.save_calibration({"fit": "press", "kind": "round", "clear": r["layout"][4]["clear"]})
        self.assertEqual(self.s.clearance_for("press", "round").source, "calibrated")


class Coupon(unittest.TestCase):
    def test_coupon_holes_detectable(self):
        m6 = {"shape": "disc", "dims": {"d": 6, "t": 3}, "tol": 0.05}
        mesh, layout = coupon.coupon(m6, [0.0, 0.1, 0.2], "press", 0.15)
        found = sorted(c["d_usable"] for c in detect.detect(mesh) if c["kind"] == "round")
        self.assertEqual(len(found), 3)
        for got, c in zip(found, [0.0, 0.1, 0.2]):
            self.assertAlmostEqual(got, 6.05 + 2 * c, delta=0.01)


@unittest.skipUnless(os.environ.get("MAGFORGE_CLI"), "set MAGFORGE_CLI=1 to slice with orca-slicer")
class OrcaCli(unittest.TestCase):
    EXE = os.environ.get("ORCA_EXE", r"C:\Program Files\OrcaSlicer\orca-slicer.exe")

    def test_pause_over_real_void(self):
        d = tempfile.mkdtemp()
        try:
            write_stl(os.path.join(d, "b.stl"), cell(rect_polygon(40, 30), regular_polygon(3.1, 64), 12, (6, 9.2), "enclosed"))
            with open(os.path.join(d, "m.json"), "w") as fh:
                json.dump({"type": "machine", "name": "t", "from": "User", "instantiation": "true",
                           "layer_gcode": "G92 E0", "machine_pause_gcode": "PAUSE", "gcode_flavor": "klipper"}, fh)
            subprocess.run([self.EXE, "--load-settings", "m.json", "--slice", "0", "--outputdir", "out", "b.stl"],
                           cwd=d, check=True, timeout=300, capture_output=True)
            path = os.path.join(d, "out", "plate_1.gcode")
            rep = gcode_post.process_file(path, {"pauses": [{"cavity_top": 9.2, "message": "m", "objects": ["b.stl"]}],
                                                 "options": {}, "bom_lines": []})
            self.assertEqual([i["z"] for i in rep["inserted"]], [9.4])
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            after = text[text.index("; MAGFORGE PAUSE"):]
            layer = after[:after.index(";LAYER_CHANGE", after.index(";Z:9.4"))]
            self.assertIn(";TYPE:Bridge", layer)  # the layer right after the pause closes the void
            before = text[text.index(";Z:9.2"):text.index("; MAGFORGE PAUSE")]
            self.assertNotIn(";TYPE:Bridge", before)  # and the void is still open before it
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
