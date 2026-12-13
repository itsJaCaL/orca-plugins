"""G-code post-processing: put each magnet pause before the first layer that covers its cavity.

Works on Orca's own markers (";LAYER_CHANGE", ";Z:", ";HEIGHT:"). Reads the settings from the
CONFIG block Orca writes at the end of the file. Never runs twice on one file.
"""
from __future__ import annotations

import re

MARK = "; MAGFORGE_PROCESSED"
Z_RE = re.compile(r"^;Z:([-\d.]+)")
H_RE = re.compile(r"^;HEIGHT:([-\d.]+)")
CFG_RE = re.compile(r"^; ([a-z0-9_]+) = (.*)$")
OBJ_RE = re.compile(r"^; printing object (.+?) id:(\d+) copy (\d+)")
MOVE_RE = re.compile(r"^G[01]\s")
AXIS_RE = re.compile(r"([XYZEF])(-?\d*\.?\d+)")

PAUSE_PRESETS = {
    "klipper": [("PAUSE", "Klipper PAUSE macro (needs [pause_resume])"),
                ("M600", "M600 (only if your config has an M600 macro)")],
    "marlin": [("M0", "M0: stop and wait for the button"), ("M601", "M601: pause print"),
               ("M600", "M600: filament change (needs ADVANCED_PAUSE_FEATURE)")],
    "marlin2": [("M0", "M0: stop and wait for the button"), ("M601", "M601: pause print"),
                ("M600", "M600: filament change (needs ADVANCED_PAUSE_FEATURE)")],
    "bambu": [("M400 U1", "Bambu pause (M400 U1)")],
    "reprapfirmware": [("M226", "M226: pause")],
}


def read_config(lines) -> dict:
    cfg = {}
    inside = False
    for ln in lines[-4000:]:
        if ln.startswith("; CONFIG_BLOCK_START"):
            inside = True
            continue
        if ln.startswith("; CONFIG_BLOCK_END"):
            break
        if inside:
            m = CFG_RE.match(ln.rstrip("\n"))
            if m:
                cfg[m.group(1)] = m.group(2)
    if not cfg:  # older files: config comments anywhere at the end
        for ln in lines[-3000:]:
            m = CFG_RE.match(ln.rstrip("\n"))
            if m:
                cfg[m.group(1)] = m.group(2)
    return cfg


def layer_tops(lines) -> list[float]:
    out = []
    for i, ln in enumerate(lines):
        if ln.startswith(";LAYER_CHANGE"):
            for j in range(i + 1, min(i + 4, len(lines))):
                m = Z_RE.match(lines[j])
                if m:
                    out.append(float(m.group(1)))
                    break
    return out


def objects_in(lines) -> set[str]:
    names = set()
    for ln in lines:
        m = OBJ_RE.match(ln)
        if m:
            names.add(m.group(1).strip())
    return names


def _unescape(gcode: str) -> str:
    return gcode.replace("\\n", "\n").strip()


def ascii_text(text: str) -> str:
    """G-code stays plain ASCII: some firmware and viewers choke on anything else."""
    t = str(text).replace("×", "x").replace("–", "-").replace("Ø", "D").replace("°", " deg").replace("±", "+/-")
    return t.encode("ascii", "replace").decode("ascii")


def message_lines(flavor: str, text: str) -> list[str]:
    safe = text.replace("×", "x").replace("–", "-").replace('"', "'").replace(";", ",")
    safe = safe.encode("ascii", "replace").decode("ascii")[:120]
    out = [f"M117 {safe[:60]}"]
    if flavor == "klipper":
        out.append(f'RESPOND TYPE=echo MSG="{safe}"')
    return out


def process(lines: list[str], plan: dict) -> tuple[list[str], dict]:
    """plan = {"pauses": [{"cavity_top": z, "message": str, "objects": [names], "items": [...]}],
               "options": {"mode": "auto"|"layer_only", "park": bool, "park_x", "park_y", "zhop",
                           "purge_mm", "retract_mm", "message": bool, "bom_comments": bool},
               "bom_lines": [str], "pause_gcode_override": str|None}
    Returns (new_lines, report)."""
    report = {"inserted": [], "skipped": [], "errors": [], "already": False}
    if any(ln.startswith(MARK) for ln in lines[:200]):
        report["already"] = True
        return lines, report
    cfg = read_config(lines)
    flavor = cfg.get("gcode_flavor", "marlin").strip().lower()
    seq = cfg.get("print_sequence", "by layer").strip().lower()
    opts = plan.get("options", {})
    pause_gcode = plan.get("pause_gcode_override") or _unescape(cfg.get("machine_pause_gcode", ""))
    pauses = plan.get("pauses", [])
    if pauses and seq.startswith("by object"):
        report["errors"].append("Print sequence is 'by object': MagForge did not add pauses.")
        pauses = []
    present = objects_in(lines)
    tops = layer_tops(lines)
    if pauses and not tops:
        report["errors"].append("No ;LAYER_CHANGE markers in this G-code: MagForge could not place pauses.")
        pauses = []
    if pauses and not pause_gcode:
        report["errors"].append("The printer profile has no pause G-code (Machine G-code > Pause G-code).")
    # resolve each pause to a layer top
    from .layers import pause_layer_z
    wanted = {}
    for p in pauses:
        objs = set(p.get("objects") or [])
        if present and objs and not (objs & present):
            report["skipped"].append({"message": p.get("message"), "why": "object not in this plate"})
            continue
        z = pause_layer_z(float(p["cavity_top"]), layer_tops=tops)
        if z is None:
            report["skipped"].append({"message": p.get("message"), "why": "no layer above the cavity"})
            continue
        wanted.setdefault(round(z, 4), []).append(p)
    # walk the file
    out = []
    x = y = z = None
    e_abs = None
    e_relative = flavor == "bambu"
    i = 0
    n = len(lines)
    header_done = False
    out_layer_z = None
    while i < n:
        ln = lines[i]
        if not header_done and (ln.startswith("; HEADER_BLOCK_END") or (i > 0 and not ln.startswith(";"))):
            out.append(MARK + "\n")
            for b in plan.get("bom_lines", []) if opts.get("bom_comments", True) else []:
                out.append("; " + ascii_text(b.rstrip()) + "\n")
            header_done = True
            if ln.startswith("; HEADER_BLOCK_END"):
                out.append(ln)
                i += 1
                continue
        if ln.startswith("M83"):
            e_relative = True
        elif ln.startswith("M82"):
            e_relative = False
        if MOVE_RE.match(ln) or ln.startswith("G92"):
            for ax, val in AXIS_RE.findall(ln.split(";", 1)[0]):
                v = float(val)
                if ln.startswith("G92"):
                    if ax == "E":
                        e_abs = v
                    continue
                if ax == "X":
                    x = v
                elif ax == "Y":
                    y = v
                elif ax == "Z":
                    z = v
                elif ax == "E" and not e_relative:
                    e_abs = v
        if ln.startswith(";LAYER_CHANGE"):
            # read this layer's Z
            lz = None
            for j in range(i + 1, min(i + 4, n)):
                m = Z_RE.match(lines[j])
                if m:
                    lz = round(float(m.group(1)), 4)
                    break
            group = wanted.pop(lz, None) if lz is not None else None
            if z is None and out_layer_z is not None:
                z = out_layer_z  # no explicit Z move seen: the previous layer's height
            out_layer_z = lz
            if group:
                already_paused = any("PAUSE_PRINTING" in lines[k] for k in range(max(0, i - 3), min(n, i + 12)))
                block = _pause_block(group, lz, pause_gcode, flavor, opts, (x, y, z), e_relative, e_abs,
                                     only_message=already_paused or opts.get("mode") == "layer_only")
                out.extend(block)
                report["inserted"].append({"z": lz, "count": sum(len(p.get("items", [1])) for p in group),
                                           "message": " | ".join(p.get("message", "") for p in group),
                                           "message_only": already_paused})
        out.append(ln)
        i += 1
    for z_left, group in wanted.items():
        for p in group:
            report["skipped"].append({"message": p.get("message"), "why": f"layer {z_left} not found"})
    return out, report


def _pause_block(group, lz, pause_gcode, flavor, opts, pos, e_relative, e_abs, only_message=False):
    msg = " | ".join(p.get("message", "Insert magnets") for p in group)
    L = [f"; MAGFORGE PAUSE at Z={lz:g}: {ascii_text(msg)}\n"]
    if opts.get("message", True):
        L += [s + "\n" for s in message_lines(flavor, msg)]
    if only_message or not pause_gcode:
        return L
    x, y, z = pos
    park = opts.get("park") and x is not None and y is not None and z is not None
    hop = float(opts.get("zhop", 5.0))
    retract = float(opts.get("retract_mm", 1.0))
    if park:
        L += ["; MAGFORGE park\n", "M83\n", f"G1 E-{retract:.3f} F1800\n", f"G1 Z{z + hop:.3f} F900\n",
              f"G1 X{float(opts.get('park_x', 0)):.3f} Y{float(opts.get('park_y', 0)):.3f} F6000\n"]
    L += ["; PAUSE_PRINTING (MagForge)\n"] + [s + "\n" for s in pause_gcode.splitlines() if s.strip()]
    if park:
        purge = float(opts.get("purge_mm", 0.0))
        L += ["; MAGFORGE resume\n", "M83\n"]
        if purge > 0:
            L += [f"G1 E{purge:.3f} F200\n", f"G1 E-{retract:.3f} F1800\n"]
        L += [f"G1 X{x:.3f} Y{y:.3f} F6000\n", f"G1 Z{z:.3f} F900\n", f"G1 E{retract:.3f} F1800\n"]
        if not e_relative:
            L.append("M82\n")
            if e_abs is not None:
                L.append(f"G92 E{e_abs:.5f}\n")
    return L


def process_file(path: str, plan: dict) -> dict:
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as fh:
        lines = fh.readlines()
    new, report = process(lines, plan)
    if new is not lines and not report["already"]:
        tmp = path + ".magforge.tmp"
        with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
            fh.writelines(new)
        import os
        os.replace(tmp, path)
    return report
