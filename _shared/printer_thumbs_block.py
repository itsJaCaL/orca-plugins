# >>> shared: printer_thumbs  (edit _shared/printer_thumbs_block.py, then run: python _shared/build_shared.py)
# ---------------------------------------------------------
# PICTURES OF THE FILES ON A KLIPPER PRINTER, read on your own network.
# 1. Moonraker: /server/files/metadata lists the slicer's pictures (.thumbs/<name>-300x300.png next to the file).
# 2. CrealityBridge's picture server: http://<printer>/downloads/thumbnail/<stock path>/<file>.png, the address
#    Creality's own printers use (needs CrealityBridge with its nginx rule).
# getter(url, max_bytes) -> (content type, bytes); it must refuse anything not on your own network.
# Needs: base64, json, urllib.parse.
# ---------------------------------------------------------
PT_STOCK_DIR = "/mnt/UDISK/creality/local_gcode/original"
PT_MAX_BYTES = 600_000
PT_BEST_SIZE = 300          # the picture closest to this width is used


def pt_clean_file(name) -> str:
    """A printer file path relative to the gcodes folder, or "" when it isn't safe to ask for."""
    name = str(name or "").replace("\\", "/").lstrip("/")
    for prefix in ("usr/data/printer_data/gcodes/", "home/pi/printer_data/gcodes/", "gcodes/"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    if not name or len(name) > 400 or "\x00" in name or any(p in ("", ".", "..") for p in name.split("/")):
        return ""
    return name


def pt_pick_thumb(meta: dict) -> str:
    """The relative path of the best picture in Moonraker's file metadata (closest to 300 px wide), or ""."""
    thumbs = [t for t in (meta.get("thumbnails") or []) if isinstance(t, dict) and t.get("relative_path")]
    if not thumbs:
        return ""
    best = min(thumbs, key=lambda t: abs(int(t.get("width") or 0) - PT_BEST_SIZE))
    rel = str(best["relative_path"]).replace("\\", "/")
    return "" if ".." in rel.split("/") or rel.startswith("/") else rel


def pt_moonraker_url(moon: str, name: str, rel: str) -> str:
    folder = name.rsplit("/", 1)[0] + "/" if "/" in name else ""
    return f"{moon}/server/files/gcodes/" + urllib.parse.quote(folder + rel)


def pt_bridge_url(web: str, name: str) -> str:
    return f"{web}/downloads/thumbnail" + urllib.parse.quote(f"{PT_STOCK_DIR}/{name}.png")


def pt_is_picture(ctype: str, data: bytes) -> str:
    """"image/png" / "image/jpeg" when the bytes are a picture, else ""."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    return ""


def pt_file_picture(moon: str, web: str, name: str, getter) -> str:
    """Data URL of a printer file's picture, or "" when the printer has none. moon/web may be ""."""
    name = pt_clean_file(name)
    if not name:
        return ""
    urls = []
    if moon:
        try:
            _, raw = getter(f"{moon}/server/files/metadata?filename=" + urllib.parse.quote(name), 200_000)
            meta = json.loads(raw.decode("utf-8", "replace"))
            meta = meta.get("result", meta) if isinstance(meta, dict) else {}
            rel = pt_pick_thumb(meta if isinstance(meta, dict) else {})
            if rel:
                urls.append(pt_moonraker_url(moon, name, rel))
        except Exception:
            pass
    if web:
        urls.append(pt_bridge_url(web, name))
    for url in urls:
        try:
            ctype, data = getter(url, PT_MAX_BYTES)
        except Exception:
            continue
        mime = pt_is_picture(ctype, data)
        if mime:
            return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
    return ""
# <<< shared: printer_thumbs
