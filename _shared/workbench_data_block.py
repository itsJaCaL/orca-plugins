# >>> shared: workbench_data  (edit _shared/workbench_data_block.py, then run: python _shared/build_shared.py)
# ---------------------------------------------------------
# WORKBENCH DATA: the print queue and the log of prints sent, shared by Workbench and the Uploader.
# orca.host.plugin.storage() is the plugin's INSTALL folder, which an update or reinstall can replace, so these
# files live in <OrcaSlicer data>/orca_plugins/creality_workbench_data instead (like JKS Orca Sync's data).
# Both plugins can write the queue, so every change takes a small lock file first.
# Needs: json, os, re, sys, time, uuid, Path. Uses orca.host.plugin.storage() when it's there.
# ---------------------------------------------------------
WB_DATA_FOLDER = "creality_workbench_data"
WB_QUEUE_FILE = "queue.json"
WB_PRINTS_LOG_FILE = "prints_log.json"
WB_QUEUE_MAX = 50               # per printer
WB_LOCK_WAIT_S = 3.0
WB_LOCK_STALE_S = 15.0          # a lock older than this was left behind by a crash: take it over
_WB_FOLDER_OK = re.compile(r"/[A-Za-z0-9_./-]{0,200}")
_WB_ID_OK = re.compile(r"[A-Za-z0-9_-]{1,64}")


def _wb_log(msg: str) -> None:
    try:
        log(msg)
    except Exception:
        print(msg, file=sys.stderr)


def _wb_num(v, default=None):
    try:
        return default if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return default


def _wb_int(v, default=0):
    n = _wb_num(v)
    return default if n is None else int(n)


def wb_data_dir(storage: str | None = None) -> Path:
    """<...>/orca_plugins/creality_workbench_data: the same folder for every plugin, installed or subscribed."""
    if storage is None:
        try:
            storage = orca.host.plugin.storage()
        except Exception:
            storage = ""
    here = Path(storage) if storage else None
    if here is None:
        try:
            here = Path(__file__).resolve().parent
        except NameError:
            return Path.home() / ".creality_workbench"
    for parent in (here, *here.parents):
        if parent.name.lower() == "orca_plugins":
            return parent / WB_DATA_FOLDER
    return here.parent / WB_DATA_FOLDER


def wb_read_json(path: Path, default):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except Exception:
        return default


def wb_write_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


class WbFileLock:
    """A lock file next to the data file. Works between plugins (each has its own copy of this code)."""

    def __init__(self, path: Path, wait: float = WB_LOCK_WAIT_S, stale: float = WB_LOCK_STALE_S):
        self.lock = Path(str(path) + ".lock")
        self.wait, self.stale = wait, stale

    def __enter__(self):
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        end = time.time() + self.wait
        while True:
            try:
                os.close(os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if time.time() - self.lock.stat().st_mtime > self.stale:
                        self.lock.unlink()
                        continue
                except OSError:
                    continue
                if time.time() > end:
                    raise TimeoutError("Another plugin is saving the print queue. Try again in a moment.")
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            self.lock.unlink()
        except OSError:
            pass


def wb_update_json(path: Path, default, change):
    """Read, change and save a data file under the lock. change(data) returns the new data."""
    with WbFileLock(path):
        new = change(wb_read_json(path, default))
        wb_write_json(path, new)
        return new


def wb_migrate(old_dir, new_dir, names=(WB_QUEUE_FILE, WB_PRINTS_LOG_FILE)) -> list[str]:
    """Move files saved by older versions (in the install folder) to the data folder. A file already in the data
    folder wins; the old one is renamed *.moved so it's never read again. Returns the names moved."""
    moved = []
    if not old_dir or not new_dir or Path(old_dir).resolve() == Path(new_dir).resolve():
        return moved
    for name in names:
        old, new = Path(old_dir) / name, Path(new_dir) / name
        try:
            if not old.is_file():
                continue
            if not new.exists():
                Path(new_dir).mkdir(parents=True, exist_ok=True)
                with WbFileLock(new):
                    if not new.exists():
                        wb_write_json(new, json.loads(old.read_text(encoding="utf-8")))
                        moved.append(name)
            os.replace(old, old.with_name(name + ".moved"))
        except Exception as exc:
            _wb_log(f"[Workbench data] Couldn't move {name}: {exc}")
    return moved


def wb_clean_name(v) -> str:
    name = str(v or "").strip()[:255]
    return "" if not name or any(ord(c) < 32 for c in name) or "/" in name or "\\" in name else name


def wb_clean_filaments(raw) -> list[dict]:
    out = []
    for f in (raw if isinstance(raw, list) else [])[:16]:
        if not isinstance(f, dict):
            continue
        col = str(f.get("color") or "")
        out.append({"index": max(0, min(63, _wb_int(f.get("index"), 0))), "type": str(f.get("type") or "")[:20],
                    "color": col.upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", col) else "#FFFFFF"})
    return out


def wb_clean_usage(raw) -> dict:
    """Filament the file uses, as the slicer worked it out: grams, names, types and price per kg per filament."""
    if not isinstance(raw, dict):
        return {}
    lst = lambda k: (raw.get(k) if isinstance(raw.get(k), list) else [])[:16]
    out = {"grams": [round(max(0.0, _wb_num(x, 0.0)), 3) for x in lst("grams")],
           "mm": [round(max(0.0, _wb_num(x, 0.0)), 3) for x in lst("mm")],
           "names": [str(x)[:80] for x in lst("names")], "types": [str(x)[:80] for x in lst("types")],
           "costs": [round(max(0.0, _wb_num(x, 0.0)), 3) for x in lst("costs")]}
    return out if any(out["grams"]) else {}


def wb_clean_queue_item(e) -> dict | None:
    if not isinstance(e, dict):
        return None
    kind, name = str(e.get("kind") or ""), wb_clean_name(e.get("name"))
    if not name:
        return None
    item = {"id": str(e.get("id") or "")[:16] or uuid.uuid4().hex[:10], "kind": kind, "name": name,
            "added": _wb_int(e.get("added"), 0) or int(time.time())}
    src = str(e.get("from") or "")
    if src in ("workbench", "uploader"):
        item["from"] = src
    if kind == "printer_file":
        folder = str(e.get("folder") or "").strip()
        if not _WB_FOLDER_OK.fullmatch(folder) or ".." in folder or ".." in name \
                or not re.search(r"\.(gcode|3mf)$", name, re.I):
            return None
        item["folder"] = folder
    elif kind == "cloud":
        gid = str(e.get("gcodeId") or "")
        if not _WB_ID_OK.fullmatch(gid):
            return None
        item["gcodeId"] = gid
        fils = wb_clean_filaments(e.get("filaments"))
        if fils:
            item["filaments"] = fils
        use = wb_clean_usage(e.get("usage"))
        if use:
            item["usage"] = use
    else:
        return None
    return item


def wb_clean_queue(raw) -> dict:
    """deviceName -> [items], re-checked so a bad file can't make the plugin print something odd."""
    out = {}
    for dn, items in (raw.items() if isinstance(raw, dict) else []):
        if not isinstance(dn, str) or not 0 < len(dn) <= 64 or not isinstance(items, list):
            continue
        clean, seen = [], set()
        for e in items[:WB_QUEUE_MAX]:
            e = wb_clean_queue_item(e)
            if e and e["id"] not in seen:
                seen.add(e["id"])
                clean.append(e)
        if clean:
            out[dn] = clean
    return out


def wb_queue_add(q: dict, dn: str, item: dict) -> dict:
    """Add to the end of a printer's queue. Raises ValueError when the item isn't valid or the queue is full."""
    q = wb_clean_queue(q)
    e = wb_clean_queue_item({**item, "id": uuid.uuid4().hex[:10], "added": int(time.time())})
    if not e or not isinstance(dn, str) or not 0 < len(dn) <= 64:
        raise ValueError("That can't go in the queue.")
    if len(q.get(dn, [])) >= WB_QUEUE_MAX:
        raise ValueError(f"The queue is full ({WB_QUEUE_MAX} prints).")
    q.setdefault(dn, []).append(e)
    return q


def wb_queue_move(q: dict, dn: str, item_id: str, delta: int) -> dict:
    q = wb_clean_queue(q)
    items = q.get(dn, [])
    i = next((i for i, e in enumerate(items) if e["id"] == item_id), None)
    if i is not None:
        j = max(0, min(len(items) - 1, i + (1 if delta > 0 else -1)))
        items.insert(j, items.pop(i))
    return q


def wb_queue_remove(q: dict, dn: str, item_id: str) -> dict:
    q = wb_clean_queue(q)
    if dn in q:
        q[dn] = [e for e in q[dn] if e["id"] != item_id]
        if not q[dn]:
            del q[dn]
    return q


def wb_queue_find(q: dict, dn: str, item_id: str) -> dict | None:
    return next((e for e in wb_clean_queue(q).get(dn, []) if e["id"] == item_id), None)


def wb_queue_add_saved(dn: str, item: dict, folder: Path | None = None) -> dict:
    """Add one print to the saved queue (what the Uploader's "Add to queue" calls). Returns the new queue."""
    path = (folder or wb_data_dir()) / WB_QUEUE_FILE
    return wb_update_json(path, {}, lambda q: wb_queue_add(q, dn, item))
# <<< shared: workbench_data
