# >>> shared: cfs_match  (edit _shared/cfs_match_block.py, then run: python _shared/build_shared.py)
# ---------------------------------------------------------
# CFS SLOT MATCHING: the same in the Uploader, Workbench and the Model Browser.
# For each filament in the file: a loaded slot with the same material first, then the closest colour
# ("redmean" distance, close to what eyes see). With no slot of that material, the closest colour of any.
# ---------------------------------------------------------
def cfs_hex(c) -> str:
    """CFS and slicer colours come as #AARRGGBB, #0RRGGBB, RRGGBB or #RGB: return #RRGGBB, or "" if unreadable."""
    c = str(c or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9A-Fa-f]{3}", c):
        c = "".join(ch * 2 for ch in c)
    return ("#" + c[-6:].upper()) if len(c) >= 6 and re.fullmatch(r"[0-9A-Fa-f]+", c[-6:]) else ""


def cfs_colour_distance(a, b) -> float:
    def rgb(h):
        h = cfs_hex(h) or "#808080"
        return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
    (r1, g1, b1), (r2, g2, b2) = rgb(a), rgb(b)
    rm = (r1 + r2) / 2
    return ((2 + rm / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + (2 + (255 - rm) / 256) * (b1 - b2) ** 2) ** 0.5


def cfs_pick(filaments: list[dict], slots: list[dict]) -> list[tuple[dict, dict]]:
    """filaments: [{"index", "type", "color"}]; slots: [{"type", "color", ...}] (only loaded ones).
    Returns [(filament, slot)] in filament order; a filament gets no pair only when there are no slots."""
    slots = [s for s in slots if str(s.get("type") or "").strip()]
    out = []
    for f in filaments:
        ftype = str(f.get("type") or "").strip().upper()
        same = [s for s in slots if str(s["type"]).strip().upper() == ftype] or slots
        if same:
            out.append((f, min(same, key=lambda s: cfs_colour_distance(f.get("color"), s.get("color")))))
    return out
# <<< shared: cfs_match
