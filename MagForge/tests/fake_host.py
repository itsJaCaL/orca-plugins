"""A stand-in for OrcaSlicer: holds objects as plain data, the way live.snapshot returns them."""
from __future__ import annotations

import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from magforge.meshio import Mesh  # noqa: E402

DEFAULT_CONFIG = {
    "layer_height": "0.2", "initial_layer_print_height": "0.2", "machine_pause_gcode": "PAUSE",
    "gcode_flavor": "klipper", "print_sequence": "by layer", "xy_hole_compensation": "0",
    "xy_contour_compensation": "0", "filament_type": "PLA", "raft_layers": "0", "line_width": "0.42",
    "hole_to_polyhole": "0", "slicing_pipeline_plugin": ["MagForge pauses"],
}


class FakeHost:
    def __init__(self, storage=None, config=None):
        self.dir = storage or tempfile.mkdtemp(prefix="magforge-test-")
        self.cfg = dict(DEFAULT_CONFIG)
        self.cfg.update(config or {})
        self.objects = []
        self.notes = []
        self.opened = []
        self.settings_set = []
        self.path = "C:/projects/test.3mf"

    # objects ----------------------------------------------------------------
    def add_object(self, name, mesh: Mesh, offset=(0, 0, 0), instances=1):
        oid = 100 + len(self.objects)
        # Orca keeps the object's mesh centred; the instance puts it on the bed
        lo, hi = mesh.bbox()
        c = (lo + hi) / 2
        local = mesh.translated([-c[0], -c[1], -c[2]])
        insts = []
        for i in range(instances):
            M = np.eye(4)
            M[:3, 3] = [c[0] + offset[0] + i * 40, c[1] + offset[1], c[2] + offset[2]]
            insts.append(M)
        self.objects.append({"index": len(self.objects), "id": oid, "name": name, "instances": insts,
                             "volumes": [{"index": 0, "id": oid * 10, "name": name, "type": "model",
                                          "matrix": np.eye(4), "V": local.V, "F": local.F}]})
        return oid

    def add_negative(self, oid, name, mesh_obj: Mesh, matrix=None):
        o = next(o for o in self.objects if o["id"] == oid)
        o["volumes"].append({"index": len(o["volumes"]), "id": oid * 10 + len(o["volumes"]), "name": name,
                             "type": "negative", "matrix": np.eye(4) if matrix is None else matrix,
                             "V": mesh_obj.V, "F": mesh_obj.F})

    # adapter ------------------------------------------------------------------
    def storage(self):
        return self.dir

    def model_snapshot(self, full):
        return self.objects

    def config(self, key):
        return self.cfg.get(key)

    def config_raw(self, key):
        return self.cfg.get(key)

    def printer_name(self):
        return "Test Printer"

    def filament_names(self):
        return ["Test PLA"]

    def project_path(self):
        return self.path

    def notify(self, level, text):
        self.notes.append((level, text))

    def open_in_orca(self, paths):
        self.opened += list(paths)
        return True, ""

    def reveal(self, path):
        pass

    def set_printer_setting(self, key, value):
        self.settings_set.append((key, value))
        self.cfg[key] = value
        return True, "staged"
