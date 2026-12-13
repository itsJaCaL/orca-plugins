"""A minimal fake `orca` module with the API surface MagForge uses (OrcaSlicer 2.5.x names)."""
from __future__ import annotations

import enum
import os
import sys
import tempfile
import types

import numpy as np

REGISTERED = {"plugins": [], "capabilities": [], "permissions": None, "notes": [], "docks": []}


def install(storage=None, meshes=None, config=None):
    """meshes: list of (name, V, F, instance_matrix, [(neg_name, V, F, matrix)])."""
    orca = types.ModuleType("orca")
    storage = storage or tempfile.mkdtemp(prefix="magforge-orca-")

    class base:  # noqa: N801
        pass

    def plugin(cls):
        REGISTERED["plugins"].append(cls)
        return cls

    orca.base = base
    orca.plugin = plugin
    orca.register_capability = lambda c: REGISTERED["capabilities"].append(c)

    def request_permissions(**kw):
        REGISTERED["permissions"] = kw
    orca.request_permissions = request_permissions

    class PluginResult(enum.Enum):
        Success = 0
        Skipped = 1
        RecoverableError = 2
        FatalError = 3
    orca.PluginResult = PluginResult

    class ExecutionResult:
        def __init__(self, status, message="", data=""):
            self.status, self.message, self.data = status, message, data

        @staticmethod
        def success(message="", data=""):
            return ExecutionResult(PluginResult.Success, message, data)

        @staticmethod
        def skipped(message=""):
            return ExecutionResult(PluginResult.Skipped, message)

        @staticmethod
        def failure(status, message, data=""):
            return ExecutionResult(status, message, data)
    orca.ExecutionResult = ExecutionResult

    class PythonPluginBase:
        pass

    pages = types.ModuleType("orca.pages")

    class PagesPluginCapabilityBase(PythonPluginBase):
        def __init__(self):
            self.sent = []

        def post_message(self, data):
            self.sent.append(data)
    pages.PagesPluginCapabilityBase = PagesPluginCapabilityBase
    orca.pages = pages

    slicing = types.ModuleType("orca.slicing")

    class Step(enum.Enum):
        posSlice = 0
        psGCodePostProcess = 10
    slicing.Step = Step
    slicing.SlicingPipelineCapabilityBase = type("SlicingPipelineCapabilityBase", (PythonPluginBase,), {})
    orca.slicing = slicing

    # ---- host ----
    host = types.ModuleType("orca.host")

    class TriangleMesh:
        def __init__(self, V, F):
            self._V = np.asarray(V, np.float32)
            self._F = np.asarray(F, np.int32)

        def vertices(self):
            return self._V

        def triangles(self):
            return self._F

    class Volume:
        def __init__(self, name, V, F, M, neg=False, vid=0):
            self.name, self._mesh, self._M, self._neg, self._id = name, TriangleMesh(V, F), M, neg, vid

        def mesh(self):
            return self._mesh

        def matrix(self):
            return self._M

        def is_negative_volume(self):
            return self._neg

        def is_modifier(self):
            return False

        def is_model_part(self):
            return not self._neg

        def id(self):
            return self._id

    class Instance:
        def __init__(self, M):
            self._M = M

        def matrix(self):
            return self._M

    class Obj:
        def __init__(self, i, name, vols, insts):
            self._i, self.name, self._v, self._inst = i, name, vols, insts

        def volumes(self):
            return self._v

        def instances(self):
            return self._inst

        def id(self):
            return 1000 + self._i

    class Model:
        def __init__(self):
            self.objs = []

        def objects(self):
            return self.objs

    model = Model()
    for i, (name, V, F, M, negs) in enumerate(meshes or []):
        vols = [Volume(name, V, F, np.eye(4), vid=i * 10)]
        for j, (nn, nv, nf, nm) in enumerate(negs or []):
            vols.append(Volume(nn, nv, nf, nm, True, i * 10 + j + 1))
        model.objs.append(Obj(i, name, vols, [Instance(M)]))
    host.model = lambda: model
    host._model = model

    cfg = {"layer_height": 0.2, "initial_layer_print_height": 0.2, "machine_pause_gcode": "PAUSE",
           "gcode_flavor": "klipper", "print_sequence": "by layer", "xy_hole_compensation": 0.0,
           "filament_type": ["PLA"], "raft_layers": 0}
    cfg.update(config or {})

    class Preset:
        name = "Fake Printer"

    class Bundle:
        def full_config_value(self, key):
            return cfg.get(key)

        def current_printer_preset(self):
            return Preset()

        def current_filament_preset_names(self):
            return ["Fake PLA"]
    host.preset_bundle = lambda: Bundle()

    class Plater:
        def project_path(self):
            return "C:/fake/project.3mf"
    host.plater = lambda: Plater()

    plugmod = types.ModuleType("orca.host.plugin")
    plugmod.storage = lambda: storage
    host.plugin = plugmod

    ui = types.ModuleType("orca.host.ui")

    class NotificationLevel(enum.Enum):
        RegularNotificationLevel = 0
        WarningNotificationLevel = 1
        ErrorNotificationLevel = 2
    ui.NotificationLevel = NotificationLevel
    for n in NotificationLevel:
        setattr(ui, n.name, n)
    ui.push_notification = lambda level, text, hyper_text="", on_click=None: REGISTERED["notes"].append((level, text))

    class Dock:
        def __init__(self, **kw):
            self.kw, self.sent, self.open = kw, [], True

        def post(self, o):
            self.sent.append(o)

        def is_open(self):
            return self.open

        def show(self):
            self.open = True

        def close(self):
            self.open = False

    def create_dock_panel(**kw):
        d = Dock(**kw)
        REGISTERED["docks"].append(d)
        return d
    ui.create_dock_panel = create_dock_panel
    host.ui = ui
    orca.host = host

    sys.modules["orca"] = orca
    for k, v in (("orca.pages", pages), ("orca.slicing", slicing), ("orca.host", host), ("orca.host.ui", ui),
                 ("orca.host.plugin", plugmod)):
        sys.modules[k] = v
    return orca, storage
