# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Local Model Library"
# description = "Browse every 3D model on your PC by folder and put it on the OrcaSlicer build plate in one click."
# author = "JaCaL"
# version = "1.6.1"
# ///
"""Local Model Library for OrcaSlicer (v1.6.1).

A full-tab browser for the 3D model files already on your computer.

* Scan the whole PC (every fixed drive) or only the folders you pick.
* Files are grouped by the folders they live in (a folder tree on the left).
* A SQLite index in the plugin's storage folder makes refreshes fast: a
  directory whose modified time has not changed is not listed again.
* Models inside .zip archives are listed too, and extracted on load.
* Thumbnails: embedded 3MF previews, or a small render of STL / OBJ / 3MF / PLY / AMF meshes and STEP files.
* One click (or a multi-select) puts the files on the build plate.

Standard library only, so it runs on OrcaSlicer's bundled Python.

Plugin type: Pages tab. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import base64
import collections
import hashlib
import io
import json
import math
import os
import queue
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import zipfile
import xml.etree.ElementTree as ET
from array import array
from pathlib import Path

try:
    import orca
except ImportError:  # lets the indexer be tested outside OrcaSlicer
    orca = None


VERSION = "1.6.1"


# ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
RL_MORE_URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"
RL_MORE_IDS = (
    "56485060-8704-482c-bc19-b7a6ab3368df",
    "58125aac-0db4-4f11-891a-692891cb2708",
    "52f6c3bb-a15e-40a9-9d78-bc07eaa9778f",
    "5e8d3425-234e-488e-8a09-c62d048597db",
    "55759785-848b-4abe-8942-3d4d456f3f01",
    "58199527-b821-47ba-abe8-401b34c98155",
    "56775fdc-ead0-45b8-84ab-c7bf9d11f8e8",
    "5f958c86-6a2e-4998-b31f-57b3d1ced411",
    "5601bbc9-04cb-4a22-84bc-4c0c2a5bd0ce",
)


def more_plugins_on_message(data) -> bool:
    """Call at the top of the page's on_message. True when the message was the More plugins list's own.
    Opens only the pages above, in the web browser."""
    if isinstance(data, str) and '"rl_more"' in data:
        try:
            import json as _json
            data = _json.loads(data)
        except ValueError:
            return False
    if not isinstance(data, dict) or "rl_more" not in data:
        return False
    if data["rl_more"] in RL_MORE_IDS:
        try:
            import webbrowser as _browser
            _browser.open_new_tab(RL_MORE_URL + data["rl_more"])
        except Exception:
            pass
    return True
# ==== 3D RoyaL Lab more plugins: end ====


# ==== 3D RoyaL Lab languages: start (copied from _shared/i18n_block.py by _shared/apply_i18n.py; keep identical) ====
# English is written in the code. PT_BR (each plugin's own table, just below this block) holds Portuguese
# (Brazil): English line -> Portuguese line, where "{name}" stands for a part that changes (a number, a file
# name, an error). The page gets the same table and translates itself as text appears (see the page's
# language block), so the plugin's own code keeps sending English. Orca pop-ups go through tr().
# The work the plugin does and its log stay in English.
import json as _rl_json
import os as _rl_os
import re as _rl_re

LANGUAGES = ("auto", "en", "pt")
UI_LANG = "en"           # the language in use now: "en" or "pt"
_RL_LANG_SETTING = None  # the saved Language setting, once read: "auto", "en" or "pt"
_RL_FIELD = _rl_re.compile(r"\{(\w+)\}")
_RL_SENTENCE = _rl_re.compile(r"(?<=[.!?])\s+")
_RL_PATTERNS = None


def _rl_patterns():
    """Table lines that have changing parts, as anchored regexes, longest fixed text first."""
    global _RL_PATTERNS
    if _RL_PATTERNS is None:
        found = []
        for en, pt in PT_BR.items():
            if not _RL_FIELD.search(en):
                continue
            parts, names, pos = [], [], 0
            for m in _RL_FIELD.finditer(en):
                parts.append(_rl_re.escape(en[pos:m.start()]))
                name = m.group(1)
                parts.append(f"(?P={name})" if name in names else f"(?P<{name}>.+?)")
                if name not in names:
                    names.append(name)
                pos = m.end()
            parts.append(_rl_re.escape(en[pos:]))
            found.append((len(_RL_FIELD.sub("", en)), _rl_re.compile("".join(parts), _rl_re.S), pt, names))
        found.sort(key=lambda r: -r[0])
        _RL_PATTERNS = [r[1:] for r in found]
    return _RL_PATTERNS


def _rl_tr(text, depth=0):
    core = text.strip()
    if not core:
        return text
    lead, trail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
    hit = PT_BR.get(core)
    if hit is not None:
        return lead + hit + trail
    for rx, pt, names in _rl_patterns():
        m = rx.fullmatch(core)
        if m:
            out = pt
            for name in names:
                part = m.group(name)
                out = out.replace("{" + name + "}", _rl_tr(part, depth + 1) if depth < 2 else part)
            return lead + out + trail
    if depth < 2:
        bits = _RL_SENTENCE.split(core)
        if len(bits) > 1:
            done = [_rl_tr(b, depth + 1) for b in bits]
            if done != bits:
                return lead + " ".join(done) + trail
    return text


def tr(text, lang=None):
    """Text in the chosen language. English, and anything not in the table, comes back unchanged."""
    lang = lang or UI_LANG
    if lang != "pt" or not isinstance(text, str):
        return text
    try:
        return _rl_tr(text)
    except Exception:
        return text


def _rl_lang_of(name) -> str:
    """'pt_BR', 'pt-PT', 'Portuguese_Brazil' -> 'pt'; any other language -> 'en'; nothing usable -> ''."""
    name = str(name or "").strip().lower()
    if not name or name in ("c", "posix") or name.startswith("c."):
        return ""
    return "pt" if name.startswith(("pt", "portuguese", "portugu")) else "en"


_RL_DETECTED: dict = {}


def detect_language(hint: str = "") -> str:
    """OrcaSlicer's own language if the host tells us, else the page's (the system's) language, else the
    system locale. Only Portuguese has a translation, so everything else is English."""
    if hint in _RL_DETECTED:
        return _RL_DETECTED[hint]
    found = ""
    try:
        info = orca.host.app_info()
        for key in ("language", "lang", "locale", "ui_language"):
            val = info.get(key) if isinstance(info, dict) else getattr(info, key, None)
            if isinstance(val, str) and val:
                found = _rl_lang_of(val)
                break
    except Exception:
        pass
    if not found:
        found = _rl_lang_of(hint)
    if not found:
        try:
            import locale
            found = _rl_lang_of(locale.getlocale()[0] or "")
        except Exception:
            pass
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        if not found:
            found = _rl_lang_of(_rl_os.environ.get(var, ""))
    _RL_DETECTED[hint] = found or "en"
    return _RL_DETECTED[hint]


def resolve_language(setting, hint: str = "") -> str:
    """The Language setting (Auto / English / Português) -> "en" or "pt"."""
    setting = str(setting or "auto")
    return setting if setting in ("en", "pt") else detect_language(hint)


def _set_ui_lang(lang: str) -> None:
    global UI_LANG
    UI_LANG = "pt" if lang == "pt" else "en"


def _rl_read_setting(page) -> str:
    """The Language setting saved in the page's own settings (key LANGUAGE), "auto" if none."""
    global _RL_LANG_SETTING
    try:
        cfg = _rl_json.loads(page.get_config() or "{}")
        val = cfg.get("LANGUAGE", "auto") if isinstance(cfg, dict) else "auto"
        _RL_LANG_SETTING = val if val in LANGUAGES else "auto"
    except Exception:
        if _RL_LANG_SETTING is None:
            _RL_LANG_SETTING = "auto"
    return _RL_LANG_SETTING


def _rl_save_setting(page, setting: str) -> None:
    """Saves LANGUAGE next to the plugin's other settings, keeping everything else as it is."""
    global _RL_LANG_SETTING
    _RL_LANG_SETTING = setting
    try:
        cfg = _rl_json.loads(page.get_config() or "{}")
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception:
        cfg = {}
    cfg["LANGUAGE"] = setting
    try:
        page.save_config(_rl_json.dumps(cfg))
    except Exception:
        pass


def i18n_on_message(page, data) -> bool:
    """Call at the top of the page's on_message. Handles the language box and the page's hello, and keeps
    UI_LANG up to date. Returns True when the message was the language block's own (nothing else to do)."""
    if not isinstance(data, dict):
        return False
    hint = data.get("lang_hint")
    if isinstance(hint, str) and hint:
        page._rl_lang_hint = hint
    hint = getattr(page, "_rl_lang_hint", "")
    what = data.get("rl_i18n")
    if what == "set_language":
        setting = str(data.get("language") or "auto")
        setting = setting if setting in LANGUAGES else "auto"
        _rl_save_setting(page, setting)
    else:
        setting = _rl_read_setting(page)
    _set_ui_lang(resolve_language(setting, hint))
    if what:
        try:
            page.post_message({"type": "rl_language", "lang": UI_LANG, "setting": setting})
        except Exception:
            pass
        return True
    return False


def i18n_page(html: str) -> str:
    """The page with the translation table filled in."""
    table = _rl_json.dumps({"pt": PT_BR, "html": PT_HTML}, ensure_ascii=False).replace("</", "<\\/")
    return html.replace("__RL_I18N__", table)
# ==== 3D RoyaL Lab languages: end ====

# Portuguese (Brazil). English as written in the code or page -> Portuguese. Keep technical names
# (G-code, CFS, file and printer names) as they are. tests/test_language.py checks nothing is missing.
PT_BR = {
    "Model Library": "Biblioteca de modelos",
    "Search file and folder names…": "Pesquisar nomes de arquivos e pastas…",
    "Sort": "Ordenar",
    "Name": "Nome",
    "Newest file": "Arquivo mais novo",
    "Oldest file": "Arquivo mais antigo",
    "Recently found": "Encontrados recentemente",
    "Largest": "Maiores",
    "Smallest": "Menores",
    "Folder": "Pasta",
    "Recently loaded": "Carregados recentemente",
    "Add selected to plate": "Adicionar selecionados à placa",
    "Add {n} to plate": "Adicionar {n} à placa",
    "Settings": "Configurações",
    "⚙ Settings": "⚙ Configurações",
    "Loading…": "Carregando…",
    "Library": "Biblioteca",
    "All models": "Todos os modelos",
    "Favorites": "Favoritos",
    "Selected": "Selecionados",
    "Folders": "Pastas",
    "Include subfolders": "Incluir subpastas",
    "Clear selection": "Limpar seleção",
    "Library settings": "Configurações da biblioteca",
    "What to scan": "O que escanear",
    "Only the folders I choose": "Só as pastas que eu escolher",
    "Whole PC": "PC inteiro",
    "Paste a folder path, e.g. D:\\3D Prints": "Cole o caminho de uma pasta, ex.: D:\\3D Prints",
    "Add": "Adicionar",
    "Browse…": "Procurar…",
    "Skip folders named (one per line)": "Pular pastas com estes nomes (um por linha)",
    "A plain name skips that folder wherever it is. A full path skips only that folder.": "Um nome simples pula essa pasta onde ela estiver. Um caminho completo pula só aquela pasta.",
    "Look inside .zip files (downloads from Printables, Thingiverse…)": "Olhar dentro de arquivos .zip (downloads do Printables, Thingiverse…)",
    "Skip hidden and system folders": "Pular pastas ocultas e do sistema",
    "Skip program folders (any folder with .dll files, e.g. installed slicers and games)": "Pular pastas de programas (qualquer pasta com arquivos .dll, ex.: fatiadores e jogos instalados)",
    "STEP previews for files up to": "Prévias de STEP para arquivos de até",
    "any size": "qualquer tamanho",
    "(big ones take a while)": "(os grandes demoram)",
    "Check for new files every": "Procurar arquivos novos a cada",
    "minutes while OrcaSlicer is open (0 = off)": "minutos enquanto o OrcaSlicer está aberto (0 = desligado)",
    "Clear library": "Limpar biblioteca",
    "Full rescan": "Escanear tudo de novo",
    "Cancel": "Cancelar",
    "Save": "Salvar",
    "never": "nunca",
    "just now": "agora mesmo",
    "{n} min ago": "há {n} min",
    "{n} h ago": "há {n} h",
    "{n} d ago": "há {n} d",
    "No folders yet. Open Settings to add some.": "Nenhuma pasta ainda. Abra as Configurações para adicionar.",
    "Expand / collapse": "Expandir / recolher",
    "Scanning… models will appear here as they are found.": "Escaneando… os modelos aparecem aqui conforme são encontrados.",
    "No models match your search or filter.": "Nenhum modelo corresponde à sua pesquisa ou filtro.",
    "No favorites yet. Click the ★ on a model to add it.": "Nenhum favorito ainda. Clique na ★ de um modelo para adicioná-lo.",
    "Nothing loaded yet.": "Nada carregado ainda.",
    "Nothing selected. Tick models to collect them here.": "Nada selecionado. Marque modelos para juntá-los aqui.",
    "No models found here.": "Nenhum modelo encontrado aqui.",
    "Select": "Selecionar",
    "Favorite": "Favorito",
    "☁ Cloud": "☁ Nuvem",
    "Add to plate": "Adicionar à placa",
    "Show in folder": "Mostrar na pasta",
    "Sending {n} model(s) to the plate…": "Enviando {n} modelo(s) para a placa…",
    "Previews are made one at a time and kept, so this only happens once per file.": "As prévias são feitas uma de cada vez e guardadas, então isso só acontece uma vez por arquivo.",
    "Making previews: {done} of {total}": "Gerando prévias: {done} de {total}",
    "Full scan": "Escaneamento completo",
    "Checking for new files": "Procurando arquivos novos",
    "Scanning": "Escaneando",
    "{label}… {dirs} folders, {files} models": "{label}… {dirs} pastas, {files} modelos",
    "{n} models indexed · updated {when}": "{n} modelos indexados · atualizado {when}",
    "(last scan was cancelled)": "(o último escaneamento foi cancelado)",
    "· offline: {drives}": "· desconectado: {drives}",
    "↻ Restart OrcaSlicer once to scan {what}. When it starts, it asks one question to let the plugin read that folder: click Allow, then Refresh.": "↻ Reinicie o OrcaSlicer uma vez para escanear {what}. Ao abrir, ele faz uma pergunta para deixar o plugin ler essa pasta: clique em Permitir e depois em Atualizar.",
    "⚠ OrcaSlicer blocked {n} folder(s) (hover to see which). Orca always protects some paths; their models are skipped.": "⚠ O OrcaSlicer bloqueou {n} pasta(s) (passe o mouse para ver quais). O Orca sempre protege alguns caminhos; os modelos deles são pulados.",
    "⚠ OrcaSlicer protects {n} system folders (hover to see some). They hold no models, so they're skipped and won't be tried again.": "⚠ O OrcaSlicer protege {n} pastas do sistema (passe o mouse para ver algumas). Elas não têm modelos, então são puladas e não serão tentadas de novo.",
    "Refresh": "Atualizar",
    "Look for new, moved and deleted files": "Procurar arquivos novos, movidos e apagados",
    "All your 3D models in one place": "Todos os seus modelos 3D num só lugar",
    "Choose where to look. Models are grouped by the folders they are saved in, and one click puts them on the plate.": "Escolha onde procurar. Os modelos são agrupados pelas pastas onde estão salvos, e um clique os coloca na placa.",
    "📁 Choose folders": "📁 Escolher pastas",
    "Fastest. Pick the folders where you keep your models. You can add more later.": "O mais rápido. Escolha as pastas onde você guarda seus modelos. Dá para adicionar mais depois.",
    "Paste a folder path": "Cole o caminho de uma pasta",
    "💻 Scan whole PC": "💻 Escanear o PC inteiro",
    "your drives": "seus discos",
    "Finds everything on {drives}, skipping Windows, program and game folders.": "Encontra tudo em {drives}, pulando as pastas do Windows, de programas e de jogos.",
    "Scan whole PC": "Escanear o PC inteiro",
    "The first scan can take a while, from a few seconds for one folder to 10–30 minutes for a whole PC. You can browse while it runs. After that, refreshes only look at folders that changed, so they take seconds.": "O primeiro escaneamento pode demorar, de alguns segundos para uma pasta a 10–30 minutos para um PC inteiro. Você pode navegar enquanto ele roda. Depois disso, as atualizações só olham as pastas que mudaram, então levam segundos.",
    "Index and thumbnails are stored in:": "O índice e as miniaturas ficam em:",
    "No folders added yet.": "Nenhuma pasta adicionada ainda.",
    "not scanned yet": "ainda não escaneada",
    "Remove": "Remover",
    "Saved. Scanning…": "Salvo. Escaneando…",
    "Settings saved.": "Configurações salvas.",
    "Click again to clear": "Clique de novo para limpar",
    "Scan cancelled. What was found so far is kept.": "Escaneamento cancelado. O que foi encontrado até agora fica guardado.",
    "Scan finished: {n} models in {s}s.": "Escaneamento concluído: {n} modelos em {s}s.",
    "Library cleared. Run a scan to rebuild it.": "Biblioteca limpa. Faça um escaneamento para refazê-la.",
    "Folder picker is Windows-only for now: paste the path instead.": "O seletor de pastas por enquanto só funciona no Windows: cole o caminho.",
    "A scan is already running.": "Já há um escaneamento em andamento.",
    "{action} failed: {err}": "{action} falhou: {err}",
}
# Whole paragraphs with links or code inside, for page elements marked data-i18n="key".
PT_HTML = {
}
PLUGIN_NAME = "Local Model Library"

MODEL_EXTS = (".stl", ".3mf", ".obj", ".step", ".stp", ".amf", ".ply")
MESH_THUMB_EXTS = (".stl", ".obj", ".3mf", ".ply", ".amf", ".step", ".stp")
ZIP_SEP = "::"  # path of a model inside a zip: C:\x\pack.zip::folder/part.stl

MAX_THUMB_TRIS = 120000        # triangles sent to the page for a thumbnail render
STEP_READER = 9              # bump when the STEP reader changes (redoes STEP previews once)
THUMB_RENDERER = 3             # bump when the preview renderer changes
MAX_MEM_BYTES = 200 * 1024**2  # biggest file we read fully into memory (zip members, OBJ, ASCII STL)
MAX_IMG_BYTES = 6 * 1024**2

# Windows file attributes: cloud placeholders (OneDrive etc.) and hidden/system
_ATTR_HIDDEN = 0x2
_ATTR_SYSTEM = 0x4
_ATTR_OFFLINE = 0x1000
_ATTR_RECALL_ON_OPEN = 0x40000
_ATTR_RECALL_ON_DATA_ACCESS = 0x400000
_CLOUD_ATTRS = _ATTR_OFFLINE | _ATTR_RECALL_ON_OPEN | _ATTR_RECALL_ON_DATA_ACCESS

if os.name == "nt":
    _PLATFORM_EXCLUDES = [
        "windows", "program files", "program files (x86)", "programdata", "appdata",
        "$recycle.bin", "system volume information", "$windows.~bt", "$windows.~ws",
        "$winreagent", "recovery", "perflogs", "msocache", "config.msi", "windowsapps",
        "xboxgames", "steamapps", "steamlibrary", "epic games", "riot games", "ea games",
    ]
elif sys.platform == "darwin":
    _PLATFORM_EXCLUDES = ["library", "applications", "system", "private", "cores", ".trash"]
else:
    _PLATFORM_EXCLUDES = ["proc", "sys", "dev", "run", "snap", "usr", "var", "boot", "lib",
                          "lib64", "opt", "bin", "sbin", "etc", "tmp", ".local", ".cache"]

# Skipped even if the user's saved exclude list is older and lacks them: Windows
# system folders that never hold models. Orca blocks them anyway, and each block
# can stall a scan for ~18 s (seen on D:\\DeliveryOptimization\\Cache).
ALWAYS_SKIP = {"deliveryoptimization", "system volume information", "$recycle.bin",
               "$sysreset", "$getcurrent", "$windows.~bt", "$windows.~ws", "windows.old",
               "config.msi", "recovery", "$winreagent", "onedrivetemp"} if os.name == "nt" else set()

DEFAULT_EXCLUDES = _PLATFORM_EXCLUDES + [
    "node_modules", "__pycache__", "site-packages", ".git", ".svn", "venv", ".venv",
]

DEFAULT_SETTINGS = {
    "mode": "folders",          # "folders" or "pc"
    "excludes": DEFAULT_EXCLUDES,
    "scan_zips": True,
    "skip_hidden": True,
    "skip_programs": True,      # folders holding .dll files are installed programs (slicers, games)
    "auto_refresh_min": 10,     # 0 = off; only runs while OrcaSlicer is open
    "step_max_mb": 40,          # STEP files bigger than this get no preview (0 = no limit)
    "last_scan_end": 0,
    "last_scan_stats": None,
}
_USER_SETTING_KEYS = ("mode", "excludes", "scan_zips", "skip_hidden", "skip_programs", "auto_refresh_min",
                      "step_max_mb")


def _log(msg):
    try:
        print(f"[LocalModelLibrary] {msg}", file=sys.stderr, flush=True)
    except Exception:
        pass


def _guess_orca_storage():
    """Where Orca keeps a plugin's data, mirroring its install folder:
    orca_plugins/Local_Model_Library_any_any.py/<file>  -> plugin_data/Local_Model_Library_any_any
    orca_plugins/_subscribed/<user>/<plugin>/<file> -> plugin_data/_subscribed/<user>/<plugin>
    Only used when orca.host.plugin.storage() is not available yet."""
    try:
        here = Path(__file__).resolve()
    except NameError:
        return None
    for parent in here.parents:
        if parent.name == "orca_plugins":
            parts = list(here.parent.relative_to(parent).parts)
            if parts and parts[-1].lower().endswith(".py"):
                parts[-1] = parts[-1][:-3]
            return parent.joinpath("plugin_data", *parts) if parts else None
    return None


def storage_dir(create=True) -> Path:
    path = None
    if orca is not None:
        try:
            path = Path(orca.host.plugin.storage())
        except Exception:
            path = _guess_orca_storage()
    if path is None:
        path = Path(os.environ.get("LML_STORAGE") or (Path.home() / ".local_model_library"))
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def _win_dll(name):
    import ctypes
    return ctypes.WinDLL(name, use_last_error=True, winmode=0x00000800)


def list_drives() -> list[str]:
    """Roots used by "Whole PC" mode: fixed drives on Windows, home + volumes elsewhere."""
    if os.name == "nt":
        try:
            k32 = _win_dll("kernel32")
            mask = k32.GetLogicalDrives()
            out = []
            for i in range(26):
                if mask >> i & 1:
                    root = f"{chr(65 + i)}:\\"
                    if k32.GetDriveTypeW(root) == 3:  # DRIVE_FIXED
                        out.append(root)
            return out
        except Exception as exc:
            _log(f"drive listing failed: {exc}")
            return ["C:\\"]
    roots = [str(Path.home())]
    for extra in ("/Volumes", "/media", "/mnt"):
        if os.path.isdir(extra):
            roots.append(extra)
    return roots


_DECLARED_ROOTS: set = set()   # library folders Orca was given "<folder>\\*" for at start-up


def _star(root: str) -> str:
    """'D:\\Models' -> 'D:\\Models\\*'. Tested in Orca 2.5: this one entry covers the
    folder, every sub-folder at any depth and every file in them. ('**', a
    trailing slash or the bare folder do NOT cover sub-folders.)"""
    return os.path.normpath(root).rstrip("\\/") + os.sep + "*"


def library_roots() -> list[str]:
    """The library folders from the index (or every fixed drive in Whole PC
    mode), read straight from the database while the plugin loads."""
    db = storage_dir(create=False) / "library.sqlite3"
    if not db.is_file():
        return []
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        row = conn.execute("SELECT value FROM settings WHERE key='mode'").fetchone()
        mode = json.loads(row[0]) if row else "folders"
        roots = [r[0] for r in conn.execute("SELECT path FROM roots") if r[0]]
    finally:
        conn.close()
    return list_drives() if mode == "pc" else roots


def root_declared(root: str) -> bool:
    return os.path.normcase(os.path.abspath(root)) in _DECLARED_ROOTS


def has_deep_access(root: str) -> bool:
    """Can we read inside sub-folders of `root` right now? True with Full
    access, or when Orca was given '<root>\\*' at start-up. Looks at most at
    two folders, so at worst Orca asks once or twice, never per folder."""
    try:
        with os.scandir(root) as it:
            sub = next((e.path for e in it if e.is_dir(follow_symlinks=False)), None)
        if sub is None:
            return True
        with os.scandir(sub):
            pass
        return True
    except PermissionError:
        return False
    except OSError:
        return True   # missing / offline drives are handled by the scan itself


def _under(path: str, root: str) -> bool:
    p, r = os.path.normcase(path), os.path.normcase(root)
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


# ------------------------------------------------------------------
# SQLite index
# ------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS roots(path TEXT PRIMARY KEY, added REAL, last_scan REAL);
CREATE TABLE IF NOT EXISTS dirs(
    path TEXT PRIMARY KEY, root TEXT, mtime_ns INTEGER, listing TEXT, scan_id INTEGER);
CREATE TABLE IF NOT EXISTS files(
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    folder TEXT NOT NULL,
    root TEXT NOT NULL,
    name TEXT NOT NULL,
    ext TEXT NOT NULL,
    size INTEGER, mtime REAL, added REAL, scan_id INTEGER,
    archive TEXT, member TEXT,
    cloud INTEGER DEFAULT 0,
    favorite INTEGER DEFAULT 0,
    thumb INTEGER DEFAULT 0,          -- 0 unknown, 1 3MF picture, 2 page-drawn preview, -1 none
    tris INTEGER, dx REAL, dy REAL, dz REAL,
    last_loaded REAL);
CREATE INDEX IF NOT EXISTS ix_files_folder ON files(folder);
CREATE INDEX IF NOT EXISTS ix_files_root ON files(root);
CREATE INDEX IF NOT EXISTS ix_files_archive ON files(archive);
CREATE INDEX IF NOT EXISTS ix_files_name ON files(name COLLATE NOCASE);
"""

UPSERT_FILE = """
INSERT INTO files(path, folder, root, name, ext, size, mtime, added, scan_id, archive, member, cloud)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
ON CONFLICT(path) DO UPDATE SET
    folder=excluded.folder, root=excluded.root, scan_id=excluded.scan_id, cloud=excluded.cloud,
    thumb=CASE WHEN files.size IS NOT excluded.size OR files.mtime IS NOT excluded.mtime
                    OR (files.cloud=1 AND excluded.cloud=0) THEN 0 ELSE files.thumb END,
    tris=CASE WHEN files.size IS NOT excluded.size OR files.mtime IS NOT excluded.mtime
                   THEN NULL ELSE files.tris END,
    size=excluded.size, mtime=excluded.mtime
"""

UPSERT_DIR = """
INSERT INTO dirs(path, root, mtime_ns, listing, scan_id) VALUES(?,?,?,?,?)
ON CONFLICT(path) DO UPDATE SET root=excluded.root, mtime_ns=excluded.mtime_ns,
    listing=excluded.listing, scan_id=excluded.scan_id
"""

FILE_COLS = ("id, path, folder, root, name, ext, size, mtime, archive, member, cloud, "
             "favorite, thumb, tris, dx, dy, dz, last_loaded")

SORTS = {
    "name": "name COLLATE NOCASE ASC, id ASC",
    "newest": "mtime DESC, id DESC",
    "oldest": "mtime ASC, id ASC",
    "largest": "size DESC, id ASC",
    "smallest": "size ASC, id ASC",
    "added": "added DESC, id DESC",
    "loaded": "last_loaded DESC, id DESC",
    "folder": "folder COLLATE NOCASE ASC, name COLLATE NOCASE ASC",
}


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class Library:
    def __init__(self, folder: Path):
        self.folder = folder
        self.db_path = folder / "library.sqlite3"
        self.thumb_dir = folder / "thumbs"
        self.extract_dir = folder / "extracted"
        self.thumb_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = self.connect()
        with self.lock:
            self.conn.executescript(SCHEMA)
        # Mesh previews rendered by an older renderer are drawn again once.
        if self.settings().get("thumb_renderer") != THUMB_RENDERER:
            with self.lock:
                self.conn.execute("UPDATE files SET thumb=0 WHERE thumb=1 AND ext IN ('.stl','.obj')")
            self.put_settings({"thumb_renderer": THUMB_RENDERER})
        # Types that had no preview before 1.4.0 were marked "none": try them once.
        if self.settings().get("thumb_exts") != ",".join(MESH_THUMB_EXTS):
            with self.lock:
                self.conn.execute("UPDATE files SET thumb=0 WHERE thumb=-1 AND ext IN ('.ply','.amf','.step','.stp')")
            self.put_settings({"thumb_exts": ",".join(MESH_THUMB_EXTS)})
        # STEP previews made by an older STEP reader are made again once.
        if self.settings().get("step_reader") != STEP_READER:
            with self.lock:
                self.conn.execute("UPDATE files SET thumb=0 WHERE ext IN ('.step','.stp')")
            self.put_settings({"step_reader": STEP_READER})

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30, check_same_thread=False,
                               isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    # ---- settings -------------------------------------------------
    def settings(self) -> dict:
        out = json.loads(json.dumps(DEFAULT_SETTINGS))
        with self.lock:
            for row in self.conn.execute("SELECT key, value FROM settings"):
                try:
                    out[row["key"]] = json.loads(row["value"])
                except (TypeError, ValueError):
                    pass
        return out

    def put_settings(self, values: dict):
        with self.lock:
            self.conn.executemany(
                "INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)",
                [(k, json.dumps(v)) for k, v in values.items()])

    def save_user_settings(self, incoming: dict) -> dict:
        current = self.settings()
        clean = {}
        for key in _USER_SETTING_KEYS:
            if key not in incoming:
                continue
            val = incoming[key]
            if key == "mode":
                val = "pc" if val == "pc" else "folders"
            elif key == "excludes":
                if isinstance(val, str):
                    val = val.splitlines()
                val = sorted({str(v).strip().lower() for v in val if str(v).strip()})
            elif key in ("scan_zips", "skip_hidden", "skip_programs"):
                val = bool(val)
            elif key == "step_max_mb":
                try:
                    val = int(val) if int(val) in (0, 40, 100, 250) else 40
                except (TypeError, ValueError):
                    val = 40
            elif key == "auto_refresh_min":
                try:
                    val = max(0, min(24 * 60, int(val)))
                except (TypeError, ValueError):
                    val = current[key]
            clean[key] = val
        # Cached directory listings were filtered with the old rules: drop them so
        # the next refresh re-lists everything once.
        if any(k in clean and clean[k] != current.get(k)
               for k in ("excludes", "scan_zips", "skip_hidden", "skip_programs")):
            with self.lock:
                self.conn.execute("DELETE FROM dirs")
        if "step_max_mb" in clean and clean["step_max_mb"] != current.get("step_max_mb"):
            with self.lock:      # STEP files skipped for size get another try
                self.conn.execute("UPDATE files SET thumb=0 WHERE thumb=-1 AND ext IN ('.step','.stp')")
        self.put_settings(clean)
        return self.settings()

    # ---- roots ----------------------------------------------------
    def folder_roots(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(
                "SELECT path, added, last_scan FROM roots ORDER BY path COLLATE NOCASE")]

    def active_roots(self, settings=None) -> list[str]:
        settings = settings or self.settings()
        if settings.get("mode") == "pc":
            return list_drives()
        return [r["path"] for r in self.folder_roots()]

    def add_root(self, raw: str) -> tuple[bool, str]:
        path = os.path.abspath(os.path.expanduser(str(raw or "").strip().strip('"')))
        if not raw or not os.path.isdir(path):
            return False, f"Folder not found: {raw}"
        existing = [r["path"] for r in self.folder_roots()]
        for root in existing:
            if _under(path, root):
                return False, f"Already included in {root}"
        nested = [r for r in existing if _under(r, path)]
        with self.lock:
            for r in nested:
                self.conn.execute("DELETE FROM roots WHERE path=?", (r,))
            self.conn.execute("INSERT INTO roots(path, added) VALUES(?,?)", (path, time.time()))
        msg = f"Added {path}"
        if nested:
            msg += f" (it replaces {len(nested)} folder(s) inside it)"
        return True, msg

    def remove_root(self, path: str):
        with self.lock:
            self.conn.execute("DELETE FROM roots WHERE path=?", (path,))
            if self.settings().get("mode") != "pc":
                self.conn.execute("DELETE FROM files WHERE root=?", (path,))
                self.conn.execute("DELETE FROM dirs WHERE root=?", (path,))

    def clear(self):
        with self.lock:
            self.conn.execute("DELETE FROM files")
            self.conn.execute("DELETE FROM dirs")
            self.put_settings({"last_scan_end": 0, "last_scan_stats": None})
        shutil.rmtree(self.thumb_dir, ignore_errors=True)
        shutil.rmtree(self.extract_dir, ignore_errors=True)
        self.thumb_dir.mkdir(parents=True, exist_ok=True)

    # ---- queries --------------------------------------------------
    def counts(self) -> dict:
        with self.lock:
            row = self.conn.execute(
                "SELECT COUNT(*) total, SUM(favorite=1) fav, SUM(last_loaded IS NOT NULL) recent "
                "FROM files").fetchone()
            by_ext = {r["ext"]: r["c"] for r in self.conn.execute(
                "SELECT ext, COUNT(*) c FROM files GROUP BY ext")}
        return {"total": row["total"] or 0, "favorites": row["fav"] or 0,
                "recent": row["recent"] or 0, "by_ext": by_ext}

    def tree(self) -> list:
        with self.lock:
            return [[r["folder"], r["c"]] for r in self.conn.execute(
                "SELECT folder, COUNT(*) c FROM files GROUP BY folder")]

    def query(self, q: dict) -> dict:
        where, args = [], []
        view = q.get("view") or "all"
        if view == "favorites":
            where.append("favorite=1")
        elif view == "recent":
            where.append("last_loaded IS NOT NULL")
        elif view == "selected":
            ids = [int(i) for i in (q.get("ids") or [])[:5000] if str(i).lstrip("-").isdigit()]
            if ids:
                where.append(f"id IN ({','.join('?' * len(ids))})")
                args += ids
            else:
                where.append("0")
        folder = q.get("folder")
        if folder:
            if q.get("recursive", True):
                prefix = folder.rstrip(os.sep) + os.sep
                where.append("(folder=? OR substr(folder, 1, ?)=?)")
                args += [folder, len(prefix), prefix]
            else:
                where.append("folder=?")
                args.append(folder)
        exts = [e for e in (q.get("exts") or []) if e in MODEL_EXTS]
        if exts:
            where.append(f"ext IN ({','.join('?' * len(exts))})")
            args += exts
        for term in str(q.get("search") or "").split()[:8]:
            pat = f"%{_like_escape(term)}%"
            where.append("(name LIKE ? ESCAPE '\\' OR folder LIKE ? ESCAPE '\\')")
            args += [pat, pat]
        sql_where = ("WHERE " + " AND ".join(where)) if where else ""
        sort = SORTS.get(q.get("sort") or "", SORTS["loaded" if view == "recent" else "name"])
        limit = max(1, min(500, int(q.get("limit") or 120)))
        offset = max(0, int(q.get("offset") or 0))
        with self.lock:
            total = self.conn.execute(f"SELECT COUNT(*) FROM files {sql_where}", args).fetchone()[0]
            rows = self.conn.execute(
                f"SELECT {FILE_COLS} FROM files {sql_where} ORDER BY {sort} LIMIT ? OFFSET ?",
                args + [limit, offset]).fetchall()
        return {"total": total, "offset": offset, "items": [dict(r) for r in rows]}

    def get(self, fid: int):
        with self.lock:
            row = self.conn.execute(f"SELECT {FILE_COLS} FROM files WHERE id=?", (fid,)).fetchone()
        return dict(row) if row else None

    def set_favorite(self, fid: int, value: bool):
        with self.lock:
            self.conn.execute("UPDATE files SET favorite=? WHERE id=?", (1 if value else 0, fid))

    def mark_loaded(self, ids):
        now = time.time()
        with self.lock:
            self.conn.executemany("UPDATE files SET last_loaded=? WHERE id=?",
                                  [(now, i) for i in ids])

    def set_thumb(self, fid: int, state: int, tris=None, dims=None):
        with self.lock:
            if dims:
                self.conn.execute("UPDATE files SET thumb=?, tris=?, dx=?, dy=?, dz=? WHERE id=?",
                                  (state, tris, dims[0], dims[1], dims[2], fid))
            else:
                self.conn.execute("UPDATE files SET thumb=? WHERE id=?", (state, fid))

    def thumb_path(self, fid: int) -> Path:
        return self.thumb_dir / f"{fid}.img"


# ------------------------------------------------------------------
# Scanner
# ------------------------------------------------------------------

class Scanner:
    """Walks the active roots in a background thread and keeps the index current.

    Fast refresh: each directory's modified time is stored. When it has not changed,
    its files and sub-folders are taken from the index instead of listing it again.
    (NTFS updates a folder's modified time when entries are added, removed or renamed
    in it. A file edited in place is picked up by "Full rescan".)
    """

    def __init__(self, lib: Library, notify):
        self.lib = lib
        self.notify = notify
        self.cancel = threading.Event()
        self.thread = None
        self.stats = {}

    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self, full=False, reason="manual") -> bool:
        if self.running():
            return False
        self.cancel.clear()
        self.thread = threading.Thread(target=self._run, args=(full, reason),
                                       name="lml-scan", daemon=True)
        self.thread.start()
        return True

    def stop(self):
        self.cancel.set()

    def _run(self, full, reason):
        settings = self.lib.settings()
        roots = self.lib.active_roots(settings)
        excludes = [e.strip().lower() for e in settings.get("excludes") or [] if e.strip()]
        names = {e for e in excludes if os.sep not in e and "/" not in e and ":" not in e}
        paths = {os.path.normcase(os.path.abspath(e)) for e in excludes if e not in names}
        stats = {"dirs": 0, "files": 0, "reused_dirs": 0, "zips": 0, "current": "",
                 "full": bool(full), "reason": reason, "roots": roots, "offline": [],
                 "started": time.time(), "errors": 0, "denied": 0, "denied_paths": [],
                 "needs_restart": []}
        self.stats = stats
        self.notify("scan_started", {"progress": stats})
        conn = None
        scan_id = int(time.time() * 1000)
        try:
            conn = self.lib.connect()
            completed_all = True
            for root in roots:
                if self.cancel.is_set():
                    completed_all = False
                    break
                try:
                    os.stat(root)
                except PermissionError as exc:
                    self._fail(stats, root, exc)
                    completed_all = False
                    continue
                except OSError:
                    pass
                if not os.path.isdir(root):
                    stats["offline"].append(root)  # unplugged drive / NAS: keep its entries
                    continue
                if not root_declared(root) and not has_deep_access(root):
                    # Added since OrcaSlicer started: Orca only accepts the
                    # "<folder>\\*" permission while the plugin loads.
                    stats["needs_restart"].append(root)
                    completed_all = False
                    continue
                denied_before = stats["denied"]
                finished = self._walk(conn, root, scan_id, full, settings, names, paths, stats)
                # Folders we were not allowed to read were skipped, not found empty:
                # keep what the index already has for them.
                if finished and stats["denied"] == denied_before:
                    conn.execute("DELETE FROM files WHERE root=? AND scan_id<>?", (root, scan_id))
                    conn.execute("DELETE FROM dirs WHERE root=? AND scan_id<>?", (root, scan_id))
                    conn.execute("UPDATE roots SET last_scan=? WHERE path=?", (time.time(), root))
                else:
                    completed_all = False
            if completed_all and roots:
                marks = ",".join("?" * len(roots))
                conn.execute(f"DELETE FROM files WHERE root NOT IN ({marks})", roots)
                conn.execute(f"DELETE FROM dirs WHERE root NOT IN ({marks})", roots)
        except Exception as exc:
            _log(f"scan failed: {exc!r}")
            stats["error"] = str(exc)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            stats["cancelled"] = self.cancel.is_set()
            stats["elapsed"] = round(time.time() - stats["started"], 1)
            stats["current"] = ""
            summary = {k: stats[k] for k in ("dirs", "files", "reused_dirs", "zips", "full",
                                             "elapsed", "cancelled", "offline", "errors",
                                             "denied", "denied_paths", "needs_restart")}
            self.lib.put_settings({"last_scan_end": time.time(), "last_scan_stats": summary})
            self.notify("scan_done", {"progress": stats})

    @staticmethod
    def _remember_blocked(conn, path, root, scan_id, exc):
        """Store a folder OrcaSlicer refused, so later scans skip it instead of
        asking again (a full rescan retries it)."""
        if isinstance(exc, PermissionError):
            conn.execute(UPSERT_DIR, (path, root, -1, json.dumps({"d": [], "z": [], "blocked": 1}), scan_id))

    @staticmethod
    def _fail(stats, path, exc):
        stats["errors"] += 1
        if isinstance(exc, PermissionError):
            stats["denied"] += 1
            if len(stats["denied_paths"]) < 5:
                stats["denied_paths"].append(path)

    def _walk(self, conn, root, scan_id, full, settings, ex_names, ex_paths, stats) -> bool:
        scan_zips = bool(settings.get("scan_zips", True))
        skip_hidden = bool(settings.get("skip_hidden", True))
        skip_programs = bool(settings.get("skip_programs", True))
        stack = [root]
        last_commit = last_note = time.time()
        conn.execute("BEGIN")
        try:
            while stack:
                if self.cancel.is_set():
                    return False
                d = stack.pop()
                if not full:
                    prev = conn.execute("SELECT listing FROM dirs WHERE path=?", (d,)).fetchone()
                    if prev is not None and '"blocked"' in (prev["listing"] or ""):
                        # Orca blocked it last time; retrying costs ~18 s each.
                        conn.execute("UPDATE dirs SET scan_id=?, root=? WHERE path=?", (scan_id, root, d))
                        stats["skipped_blocked"] = stats.get("skipped_blocked", 0) + 1
                        continue
                try:
                    st = os.stat(d)
                except OSError as exc:
                    self._fail(stats, d, exc)
                    self._remember_blocked(conn, d, root, scan_id, exc)
                    continue
                stats["dirs"] += 1
                row = None if full else conn.execute(
                    "SELECT mtime_ns, listing FROM dirs WHERE path=?", (d,)).fetchone()

                if row is not None and row["mtime_ns"] == st.st_mtime_ns:
                    # Unchanged folder: reuse the stored listing.
                    listing = json.loads(row["listing"] or "{}")
                    subdirs, zips = listing.get("d", []), listing.get("z", [])
                    conn.execute("UPDATE dirs SET scan_id=?, root=? WHERE path=?", (scan_id, root, d))
                    stats["files"] += conn.execute(
                        "UPDATE files SET scan_id=?, root=? WHERE folder=? AND archive IS NULL",
                        (scan_id, root, d)).rowcount
                    stats["reused_dirs"] += 1
                else:
                    subdirs, zips = [], []
                    try:
                        entries = os.scandir(d)
                    except OSError as exc:
                        self._fail(stats, d, exc)
                        self._remember_blocked(conn, d, root, scan_id, exc)
                        continue
                    now = time.time()
                    with entries:
                        entries = list(entries)
                    if skip_programs and d != root and any(
                            e.name.lower().endswith(".dll") for e in entries):
                        # An installed program (a slicer's calibration models, a game...):
                        # remember it as empty so it is not listed again.
                        stats["program_dirs"] = stats.get("program_dirs", 0) + 1
                        conn.execute(UPSERT_DIR, (d, root, st.st_mtime_ns, json.dumps({"d": [], "z": []}), scan_id))
                        continue
                    if True:
                        for e in entries:
                            try:
                                name = e.name
                                if e.is_dir(follow_symlinks=False):
                                    if e.is_symlink() or e.is_junction():
                                        continue  # avoids loops and double counting
                                    if name.lower() in ex_names or name.lower() in ALWAYS_SKIP:
                                        continue
                                    if skip_hidden:
                                        if name.startswith("."):
                                            continue
                                        attrs = getattr(e.stat(follow_symlinks=False),
                                                        "st_file_attributes", 0)
                                        if attrs & (_ATTR_HIDDEN | _ATTR_SYSTEM):
                                            continue
                                    if ex_paths and os.path.normcase(e.path) in ex_paths:
                                        continue
                                    subdirs.append(name)
                                elif e.is_file(follow_symlinks=False):
                                    ext = os.path.splitext(name)[1].lower()
                                    if ext in MODEL_EXTS:
                                        est = e.stat(follow_symlinks=False)
                                        cloud = 1 if getattr(est, "st_file_attributes", 0) & _CLOUD_ATTRS else 0
                                        conn.execute(UPSERT_FILE, (
                                            e.path, d, root, name, ext, est.st_size, est.st_mtime,
                                            now, scan_id, None, None, cloud))
                                        stats["files"] += 1
                                    elif ext == ".zip" and scan_zips:
                                        zips.append(name)
                            except OSError:
                                stats["errors"] += 1
                    conn.execute(UPSERT_DIR, (d, root, st.st_mtime_ns,
                                              json.dumps({"d": subdirs, "z": zips}), scan_id))

                if scan_zips:
                    for z in zips:
                        self._zip(conn, os.path.join(d, z), d, root, scan_id, full, stats)
                stack.extend(os.path.join(d, s) for s in reversed(subdirs))

                now = time.time()
                if now - last_commit > 1.0:
                    conn.execute("COMMIT")
                    conn.execute("BEGIN")
                    last_commit = now
                if now - last_note > 0.4:
                    stats["current"] = d
                    self.notify("scan_progress", {"progress": stats})
                    last_note = now
            return True
        finally:
            conn.execute("COMMIT")

    def _zip(self, conn, zpath, parent, root, scan_id, full, stats):
        try:
            st = os.stat(zpath)
        except OSError:
            return
        if not full:
            row = conn.execute("SELECT mtime_ns FROM dirs WHERE path=?", (zpath,)).fetchone()
            if row is not None and row["mtime_ns"] == st.st_mtime_ns:
                conn.execute("UPDATE dirs SET scan_id=?, root=? WHERE path=?", (scan_id, root, zpath))
                stats["files"] += conn.execute(
                    "UPDATE files SET scan_id=?, root=? WHERE archive=?",
                    (scan_id, root, zpath)).rowcount
                return
        stats["zips"] += 1
        cloud = getattr(st, "st_file_attributes", 0) & _CLOUD_ATTRS
        if not cloud:  # never pull a cloud-only zip down just to look inside it
            try:
                with zipfile.ZipFile(zpath) as zf:
                    now = time.time()
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        ext = os.path.splitext(info.filename)[1].lower()
                        if ext not in MODEL_EXTS:
                            continue
                        name = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
                        conn.execute(UPSERT_FILE, (
                            zpath + ZIP_SEP + info.filename, zpath, root, name, ext,
                            info.file_size, st.st_mtime, now, scan_id, zpath, info.filename, 0))
                        stats["files"] += 1
            except (zipfile.BadZipFile, OSError, ValueError, RuntimeError, NotImplementedError):
                stats["errors"] += 1
        conn.execute(UPSERT_DIR, (zpath, root, st.st_mtime_ns, "{}", scan_id))


# ------------------------------------------------------------------
# Thumbnails and mesh sampling
# ------------------------------------------------------------------

_STL_VERTEX = re.compile(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)")
_IMG_CANDIDATES = ("metadata/plate_1.png", "metadata/thumbnail.png", "metadata/plate_1_small.png",
                   "metadata/top_1.png", "metadata/thumbnail.jpg", "metadata/thumbnail.jpeg")


def _sample(n: int, cap: int):
    if n <= cap:
        return range(n)
    step = n / cap
    return (int(i * step) for i in range(cap))


def _finite(t) -> bool:
    return all(math.isfinite(v) for v in t)


def _tris_from_indexed(verts: array, faces: array) -> list:
    n = len(faces) // 3
    out = []
    nv = len(verts) // 3
    for i in _sample(n, MAX_THUMB_TRIS):
        a, b, c = faces[3 * i], faces[3 * i + 1], faces[3 * i + 2]
        if 0 <= a < nv and 0 <= b < nv and 0 <= c < nv:
            out.append((verts[3 * a], verts[3 * a + 1], verts[3 * a + 2],
                        verts[3 * b], verts[3 * b + 1], verts[3 * b + 2],
                        verts[3 * c], verts[3 * c + 1], verts[3 * c + 2]))
    return out


def mesh_from_stl(fh, size: int):
    head = fh.read(84)
    if len(head) < 84:
        return None
    n = struct.unpack_from("<I", head, 80)[0]
    expected = 84 + 50 * n
    if n > 0 and (size == expected or (not head[:5].lower() == b"solid" and size >= expected)):
        tris = []
        if n <= MAX_THUMB_TRIS:
            data = fh.read(50 * n)
            for rec in struct.iter_unpack("<12fH", data[: 50 * (len(data) // 50)]):
                tris.append(rec[3:12])
        else:  # read through the file, keeping every step-th triangle
            step = -(-n // MAX_THUMB_TRIS)
            chunk = 50 * step * 4096
            while True:
                data = fh.read(chunk)
                if len(data) < 50:
                    break
                for off in range(0, len(data) - 49, 50 * step):
                    tris.append(struct.unpack_from("<9f", data, off + 12))
        return n, tris
    fh.seek(0)
    raw = fh.read(MAX_MEM_BYTES)
    pts = _STL_VERTEX.findall(raw)
    n = len(pts) // 3
    tris = []
    try:
        for i in _sample(n, MAX_THUMB_TRIS):
            a, b, c = pts[3 * i], pts[3 * i + 1], pts[3 * i + 2]
            tris.append(tuple(float(v) for v in (*a, *b, *c)))
    except ValueError:
        return None
    return n, tris


def mesh_from_obj(data: bytes):
    verts, faces = array("f"), array("i")
    for line in data.splitlines():
        if line.startswith(b"v "):
            p = line.split()
            if len(p) >= 4:
                try:
                    verts.extend((float(p[1]), float(p[2]), float(p[3])))
                except ValueError:
                    pass
        elif line.startswith(b"f "):
            nv = len(verts) // 3
            idx = []
            for tok in line.split()[1:]:
                try:
                    i = int(tok.split(b"/")[0])
                except ValueError:
                    continue
                idx.append(i - 1 if i > 0 else nv + i)
            for k in range(1, len(idx) - 1):  # triangle fan
                faces.extend((idx[0], idx[k], idx[k + 1]))
    return len(faces) // 3, _tris_from_indexed(verts, faces)


_PLY_TYPES = {"char": "b", "int8": "b", "uchar": "B", "uint8": "B", "short": "h", "int16": "h",
              "ushort": "H", "uint16": "H", "int": "i", "int32": "i", "uint": "I", "uint32": "I",
              "float": "f", "float32": "f", "double": "d", "float64": "d"}


def mesh_from_ply(data: bytes):
    """PLY (ASCII or binary): vertex x/y/z and face index lists; other elements skipped."""
    end = data.find(b"end_header")
    if not data.startswith(b"ply") or end < 0:
        return None
    body = data.index(b"\n", end) + 1
    fmt, elements = None, []          # elements: [name, count, [(name, type, list_count_type)]]
    for line in data[:end].decode("ascii", "replace").splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "format":
            fmt = p[1]
        elif p[0] == "element" and len(p) >= 3:
            elements.append([p[1], int(p[2]), []])
        elif p[0] == "property" and elements:
            if p[1] == "list" and len(p) >= 5:
                elements[-1][2].append((p[4], p[3], p[2]))
            elif len(p) >= 3:
                elements[-1][2].append((p[2], p[1], None))
    verts, faces = array("f"), array("i")

    def add_face(idx):
        for k in range(1, len(idx) - 1):   # triangle fan
            faces.extend((idx[0], idx[k], idx[k + 1]))

    if fmt == "ascii":
        lines = iter(data[body:].splitlines())
        for name, count, props in elements:
            for _ in range(count):
                vals = next(lines).split()
                if name == "vertex":
                    pos, row = 0, {}
                    for pname, _t, lc in props:
                        if lc:
                            pos += 1 + int(vals[pos])
                        else:
                            row[pname] = float(vals[pos])
                            pos += 1
                    verts.extend((row.get("x", 0.0), row.get("y", 0.0), row.get("z", 0.0)))
                elif name == "face":
                    pos = 0
                    for pname, _t, lc in props:
                        if lc:
                            n = int(vals[pos])
                            if pname in ("vertex_indices", "vertex_index"):
                                add_face([int(v) for v in vals[pos + 1:pos + 1 + n]])
                            pos += 1 + n
                        else:
                            pos += 1
    elif fmt in ("binary_little_endian", "binary_big_endian"):
        bo = "<" if fmt == "binary_little_endian" else ">"
        off = body
        for name, count, props in elements:
            if all(lc is None for _n, _t, lc in props):     # fixed-size rows: one struct per row
                row_fmt = bo + "".join(_PLY_TYPES[t] for _n, t, _l in props)
                size = struct.calcsize(row_fmt)
                if name == "vertex":
                    names = [n for n, _t, _l in props]
                    ix, iy, iz = (names.index(a) if a in names else None for a in ("x", "y", "z"))
                    for row in struct.iter_unpack(row_fmt, data[off:off + size * count]):
                        verts.extend((row[ix] if ix is not None else 0.0,
                                      row[iy] if iy is not None else 0.0,
                                      row[iz] if iz is not None else 0.0))
                off += size * count
                continue
            for _ in range(count):
                for pname, t, lc in props:
                    if lc:
                        n = struct.unpack_from(bo + _PLY_TYPES[lc], data, off)[0]
                        off += struct.calcsize(_PLY_TYPES[lc])
                        item = bo + _PLY_TYPES[t]
                        isz = struct.calcsize(item)
                        if name == "face" and pname in ("vertex_indices", "vertex_index"):
                            add_face(list(struct.unpack_from(bo + str(n) + _PLY_TYPES[t], data, off)))
                        off += isz * n
                    else:
                        off += struct.calcsize(_PLY_TYPES[t])
    else:
        return None
    return len(faces) // 3, _tris_from_indexed(verts, faces)


def mesh_from_amf(data: bytes):
    """AMF (plain XML or zipped): <vertex><coordinates><x/><y/><z/> and <triangle><v1/><v2/><v3/>."""
    if data[:2] == b"PK":
        # zipped AMF: parse the XML as a stream (it can unpack to several hundred MB)
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            name = next((n for n in zf.namelist() if not n.endswith("/")), None)
            if not name:
                return None
            with zf.open(name) as fh:
                return _amf_mesh(fh)
    return _amf_mesh(io.BytesIO(data))


def _amf_mesh(fh):
    verts, faces = array("f"), array("i")
    base, xyz, tri = 0, {}, {}
    stack = []      # open elements: finished vertices/triangles are removed from their parent
    for event, elem in ET.iterparse(fh, events=("start", "end")):
        tag = elem.tag.rsplit("}", 1)[-1]
        if event == "start":
            stack.append(elem)
            if tag == "vertices":
                base = len(verts) // 3
            continue
        stack.pop()
        if tag in ("x", "y", "z"):
            xyz[tag] = float(elem.text or 0)
        elif tag in ("v1", "v2", "v3"):
            tri[tag] = int(elem.text or 0)
        elif tag == "vertex":
            verts.extend((xyz.get("x", 0.0), xyz.get("y", 0.0), xyz.get("z", 0.0)))
            xyz = {}
        elif tag == "triangle":
            faces.extend((base + tri.get("v1", 0), base + tri.get("v2", 0), base + tri.get("v3", 0)))
            tri = {}
        else:
            continue
        if stack:
            stack[-1].remove(elem)
    return len(faces) // 3, _tris_from_indexed(verts, faces)


# ---- STEP previews (B-rep faces skinned in plain Python; see dev/step_mesh.py) ----
STEP_SEG = 40            # segments for a full circle
MAX_LOOP_PTS = 1500      # loops longer than this are thinned before filling
FLAT_MAX_PTS = 600       # points per flat face at most (filling cost grows fast)

_ENT = re.compile(rb"#(\d+)\s*=\s*([A-Z0-9_]*)\s*(\(.*?\))\s*;\s*(?=#\d|ENDSEC)", re.S)
_WANT = {b"CARTESIAN_POINT", b"DIRECTION", b"AXIS2_PLACEMENT_3D", b"LINE", b"CIRCLE", b"ELLIPSE",
         b"VERTEX_POINT", b"EDGE_CURVE", b"ORIENTED_EDGE", b"EDGE_LOOP", b"FACE_BOUND",
         b"FACE_OUTER_BOUND", b"ADVANCED_FACE", b"FACE_SURFACE", b"PLANE", b"CYLINDRICAL_SURFACE",
         b"CONICAL_SURFACE", b"TOROIDAL_SURFACE", b"DEGENERATE_TOROIDAL_SURFACE", b"SPHERICAL_SURFACE", b"SURFACE_OF_LINEAR_EXTRUSION", b"VECTOR", b"B_SPLINE_SURFACE_WITH_KNOTS", b"B_SPLINE_CURVE_WITH_KNOTS", b"SURFACE_CURVE", b"SEAM_CURVE",
         b"TRIMMED_CURVE", b"POLYLINE",
         # assembly structure
         b"MANIFOLD_SOLID_BREP", b"BREP_WITH_VOIDS", b"CLOSED_SHELL", b"OPEN_SHELL",
         b"SHELL_BASED_SURFACE_MODEL", b"ADVANCED_BREP_SHAPE_REPRESENTATION", b"SHAPE_REPRESENTATION",
         b"MANIFOLD_SURFACE_SHAPE_REPRESENTATION", b"SHAPE_REPRESENTATION_RELATIONSHIP",
         b"ITEM_DEFINED_TRANSFORMATION", b"MAPPED_ITEM", b"REPRESENTATION_MAP"}
_RRWT = re.compile(rb"REPRESENTATION_RELATIONSHIP\s*\(\s*[^,]*,\s*[^,]*,\s*#(\d+)\s*,\s*#(\d+)\s*\).*?"
                   rb"REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION\s*\(\s*#(\d+)", re.S)
_TOK = re.compile(r"#\d+|'(?:[^']|'')*'|\.[A-Z_]+\.|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|\$|\*|[(),]|[A-Z_][A-Z0-9_]*")


def _parse_args(s: str):
    """'(a,#1,(1.,2.),.T.)' -> ['a', ('#',1), [1.0, 2.0], True]"""
    stack, cur = [], None
    for t in _TOK.findall(s):
        if t == "(":
            nxt = []
            if cur is not None:
                cur.append(nxt)
                stack.append(cur)
            cur = nxt
        elif t == ")":
            if stack:
                cur = stack.pop()
        elif t == ",":
            continue
        elif t[0] == "#":
            cur.append(int(t[1:]))
        elif t[0] == "'":
            cur.append(t[1:-1])
        elif t[0] == ".":
            cur.append(t == ".T.")
        elif t in ("$", "*"):
            cur.append(None)
        elif t[0].isalpha() or t[0] == "_":
            cur.append(t)
        else:
            try:
                cur.append(float(t))
            except ValueError:
                cur.append(None)
    return cur


# ---- small vector helpers ------------------------------------------------
def _sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def _add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def _mul(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def _dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    n = math.sqrt(_dot(a, a))
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-12 else (0.0, 0.0, 1.0)


def _apply(m, p):
    x, y, z, o = m
    return (o[0] + x[0] * p[0] + y[0] * p[1] + z[0] * p[2],
            o[1] + x[1] * p[0] + y[1] * p[1] + z[1] * p[2],
            o[2] + x[2] * p[0] + y[2] * p[1] + z[2] * p[2])


def _compose(a, b):
    """a after b"""
    ox = (0.0, 0.0, 0.0)
    cols = tuple(_sub(_apply(a, c), _apply(a, ox)) for c in b[:3])
    return cols + (_apply(a, b[3]),)


def _invert(m):
    x, y, z, o = m                               # orthonormal: transpose
    rx, ry, rz = (x[0], y[0], z[0]), (x[1], y[1], z[1]), (x[2], y[2], z[2])
    return (rx, ry, rz, (-_dot(x, o), -_dot(y, o), -_dot(z, o)))


def _loop_size(loop):
    """Diagonal of the loop's bounding box (finds the outline among a face's loops)."""
    return sum((max(p[a] for p in loop) - min(p[a] for p in loop)) ** 2 for a in range(3))


_UNIT = re.compile(rb"LENGTH_UNIT\s*\(\s*\)[^;]*?SI_UNIT\s*\(\s*(\$|\.[A-Z]+\.)\s*,\s*\.METRE\.|"
                   rb"SI_UNIT\s*\(\s*(\$|\.[A-Z]+\.)\s*,\s*\.METRE\.\s*\)[^;]*?LENGTH_UNIT|"
                   rb"CONVERSION_BASED_UNIT\s*\(\s*'([A-Za-z ]+)'", re.S)
_PREFIX = {b"$": 1000.0, b".MILLI.": 1.0, b".CENTI.": 10.0, b".DECI.": 100.0, b".MICRO.": 0.001, b".KILO.": 1e6}
_NAMED = {b"INCH": 25.4, b"FOOT": 304.8, b"MILLIMETRE": 1.0, b"MILLIMETER": 1.0, b"CENTIMETRE": 10.0, b"METRE": 1000.0}


def _unit_scale(data: bytes) -> float:
    """Millimetres per model unit, from the file's LENGTH_UNIT (default mm)."""
    for m in _UNIT.finditer(data):
        if m.group(3):
            n = m.group(3).strip().upper()
            if n in _NAMED:
                return _NAMED[n]
            continue
        return _PREFIX.get(m.group(1) or m.group(2), 1.0)
    return 1.0


def _sub_entity(text: bytes, name: bytes):
    """Balanced '(...)' after NAME in a complex entity (NAME not followed by more letters)."""
    for m in re.finditer(re.escape(name) + rb"\s*\(", text):
        if m.start() > 0 and (text[m.start() - 1:m.start()].isalnum() or text[m.start() - 1:m.start()] == b"_"):
            continue
        i, depth = m.end() - 1, 0
        for j in range(i, len(text)):
            c = text[j:j + 1]
            if c == b"(":
                depth += 1
            elif c == b")":
                depth -= 1
                if depth == 0:
                    return text[i:j + 1]
        return None
    return None


class _Step:
    def __init__(self, data: bytes):
        start = data.find(b"DATA;")
        body = data[start:] if start >= 0 else data
        self.raw = {}
        self.placements = []          # (child rep, parent rep, ITEM_DEFINED_TRANSFORMATION)
        for m in _ENT.finditer(body):
            typ = m.group(2)
            if typ in _WANT:
                self.raw[int(m.group(1))] = (typ.decode(), m.group(3))
            elif not typ and b"B_SPLINE_CURVE" in m.group(3):
                # complex entity: ( BOUNDED_CURVE() B_SPLINE_CURVE(3,(#..),...) ... )
                mm = re.search(rb"B_SPLINE_CURVE\s*\((.*?\(.*?\).*?)\)", m.group(3), re.S)
                if mm:
                    self.raw[int(m.group(1))] = ("B_SPLINE_CURVE_COMPLEX", b"(''," + mm.group(1) + b")")
            elif not typ and b"B_SPLINE_SURFACE" in m.group(3):
                # complex entity: ( B_SPLINE_SURFACE(du,dv,cps,...) B_SPLINE_SURFACE_WITH_KNOTS(...)
                #                   RATIONAL_B_SPLINE_SURFACE(weights) ... )
                body_ = m.group(3)
                bs, kn = _sub_entity(body_, b"B_SPLINE_SURFACE"), _sub_entity(body_, b"B_SPLINE_SURFACE_WITH_KNOTS")
                if bs is not None and kn is not None:
                    w = _sub_entity(body_, b"RATIONAL_B_SPLINE_SURFACE")
                    self.raw[int(m.group(1))] = ("B_SPLINE_SURFACE_COMPLEX", (bs, kn, w))
            elif not typ and b"WITH_TRANSFORMATION" in m.group(3):
                # complex entity: ( REPRESENTATION_RELATIONSHIP(,,child,parent)
                #                   REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(#t) ... )
                mm = _RRWT.search(m.group(3))
                if mm:
                    self.placements.append(tuple(int(g) for g in mm.groups()))
        self._args = {}
        self._pts = {}

    def typ(self, i):
        r = self.raw.get(i)
        return r[0] if r else None

    def args(self, i):
        a = self._args.get(i)
        if a is None:
            r = self.raw.get(i)
            if r and r[0] == "B_SPLINE_SURFACE_COMPLEX":
                bs, kn, w = r[1]
                a = [""] + _parse_args(bs.decode("latin-1")) + _parse_args(kn.decode("latin-1"))
                a.append(_parse_args(w.decode("latin-1"))[0] if w else None)
            else:
                a = _parse_args(r[1].decode("latin-1")) if r else []
            self._args[i] = a
        return a

    def point(self, i):
        p = self._pts.get(i)
        if p is None:
            t = self.typ(i)
            if t == "VERTEX_POINT":
                p = self.point(self.args(i)[1])
            else:
                c = self.args(i)[1]
                p = (float(c[0]), float(c[1]), float(c[2]) if len(c) > 2 else 0.0)
            self._pts[i] = p
        return p

    def direction(self, i, default):
        if i is None or self.typ(i) != "DIRECTION":
            return default
        c = self.args(i)[1]
        return _norm((c[0], c[1], c[2] if len(c) > 2 else 0.0))

    def frame(self, i):
        """AXIS2_PLACEMENT_3D -> (origin, x, y, z)"""
        a = self.args(i)
        o = self.point(a[1])
        z = self.direction(a[2] if len(a) > 2 else None, (0.0, 0.0, 1.0))
        x = self.direction(a[3] if len(a) > 3 else None, None)
        if x is None or abs(_dot(x, z)) > 0.999:
            x = (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0)
        x = _norm(_sub(x, _mul(z, _dot(x, z))))
        return o, x, _cross(z, x), z

    # ---- edges ----
    def curve_points(self, cid, p1, p2, sense):
        """Points along the curve from p1 to p2 (edge direction)."""
        t = self.typ(cid)
        if t in ("SURFACE_CURVE", "SEAM_CURVE"):
            return self.curve_points(self.args(cid)[1], p1, p2, sense)
        if t in ("CIRCLE", "ELLIPSE"):
            a = self.args(cid)
            o, x, y, z = self.frame(a[1])
            r1 = float(a[2])
            r2 = float(a[3]) if t == "ELLIPSE" else r1

            def ang(p):
                d = _sub(p, o)
                return math.atan2(_dot(d, y) / r2, _dot(d, x) / r1)
            a1, a2 = ang(p1), ang(p2)
            if not sense:
                a1, a2 = a2, a1
            span = (a2 - a1) % (2 * math.pi)
            if span < 1e-9:
                span = 2 * math.pi
            n = max(2, int(math.ceil(span / (2 * math.pi) * STEP_SEG)))
            pts = [_add(o, _add(_mul(x, r1 * math.cos(a1 + span * k / n)), _mul(y, r2 * math.sin(a1 + span * k / n))))
                   for k in range(n + 1)]
            if not sense:
                pts.reverse()
            pts[0], pts[-1] = p1, p2
            return pts
        if t in ("B_SPLINE_CURVE_WITH_KNOTS", "B_SPLINE_CURVE_COMPLEX", "POLYLINE"):
            a = self.args(cid)
            ids = a[2] if t != "POLYLINE" else a[1]
            cps = [self.point(j) for j in ids if isinstance(j, int)]
            if len(cps) >= 2:
                d1 = _dot(_sub(cps[0], p1), _sub(cps[0], p1))
                d2 = _dot(_sub(cps[-1], p1), _sub(cps[-1], p1))
                if d2 < d1:
                    cps.reverse()
                return [p1] + cps[1:-1] + [p2]
        if t == "TRIMMED_CURVE":
            return self.curve_points(self.args(cid)[1], p1, p2, sense)
        return [p1, p2]

    def profile_points(self, cid):
        """Points along a whole (unbounded) curve, for extrusion profiles."""
        t = self.typ(cid)
        if t == "TRIMMED_CURVE":
            return self.profile_points(self.args(cid)[1])
        if t in ("CIRCLE", "ELLIPSE"):
            a = self.args(cid)
            o, x, y, z = self.frame(a[1])
            r1 = float(a[2]); r2 = float(a[3]) if t == "ELLIPSE" else r1
            return [_add(o, _add(_mul(x, r1 * math.cos(2 * math.pi * k / STEP_SEG)),
                                 _mul(y, r2 * math.sin(2 * math.pi * k / STEP_SEG)))) for k in range(STEP_SEG + 1)]
        if t == "LINE":
            a = self.args(cid)
            p = self.point(a[1]); va = self.args(a[2])
            d = self.direction(va[1], (1.0, 0.0, 0.0)); L = abs(float(va[2])) or 1.0
            return [_sub(p, _mul(d, 1e3 * L)), _add(p, _mul(d, 1e3 * L))]
        if t in ("B_SPLINE_CURVE_WITH_KNOTS", "B_SPLINE_CURVE_COMPLEX", "POLYLINE"):
            a = self.args(cid)
            ids = a[2] if t != "POLYLINE" else a[1]
            return [self.point(j) for j in ids if isinstance(j, int)]
        return None

    def edge_points(self, oeid):
        a = self.args(oeid)                    # ORIENTED_EDGE('',*,*,edge,orient)
        ec = self.args(a[3])                   # EDGE_CURVE('',v1,v2,curve,same_sense)
        p1, p2 = self.point(ec[1]), self.point(ec[2])
        pts = self.curve_points(ec[3], p1, p2, ec[4] is not False)
        if a[4] is False:
            pts = pts[::-1]
        return pts

    def loop_points(self, lid):
        if self.typ(lid) != "EDGE_LOOP":
            return []
        out = []
        for oe in self.args(lid)[1]:
            try:
                pts = self.edge_points(oe)
            except (TypeError, IndexError, ValueError, KeyError):
                continue
            if out and pts and _dot(_sub(out[-1], pts[0]), _sub(out[-1], pts[0])) < 1e-12:
                pts = pts[1:]
            out.extend(pts)
        if len(out) > 1 and _dot(_sub(out[0], out[-1]), _sub(out[0], out[-1])) < 1e-12:
            out.pop()
        if len(out) > MAX_LOOP_PTS:
            step = len(out) / MAX_LOOP_PTS
            out = [out[int(k * step)] for k in range(MAX_LOOP_PTS)]
        return out


    # ---- assemblies: where each face goes (a part used twice shows twice) ----
    def _matrix(self, axis_id):
        o, x, y, z = self.frame(axis_id)
        return (x, y, z, o)                       # columns + translation

    def _shell_faces(self, item, depth=0):
        t = self.typ(item)
        a = self.args(item) if t else []
        if t in ("CLOSED_SHELL", "OPEN_SHELL"):
            return [f for f in a[1] if isinstance(f, int)]
        if t == "MANIFOLD_SOLID_BREP":
            return self._shell_faces(a[1], depth + 1)
        if t == "BREP_WITH_VOIDS":
            out = self._shell_faces(a[1], depth + 1)
            for v in a[2] or []:
                out += self._shell_faces(v, depth + 1)
            return out
        if t == "SHELL_BASED_SURFACE_MODEL":
            out = []
            for sh in a[1]:
                out += self._shell_faces(sh, depth + 1)
            return out
        return []

    def face_instances(self):
        """{face id: [matrix, ...]}, or None when the file has no assembly placements."""
        maps = [i for i, (t, _) in self.raw.items() if t == "MAPPED_ITEM"]
        if not self.placements and not maps:
            return None
        REPS = ("ADVANCED_BREP_SHAPE_REPRESENTATION", "SHAPE_REPRESENTATION",
                "MANIFOLD_SURFACE_SHAPE_REPRESENTATION")
        parent = {}                                # union-find over SHAPE_REPRESENTATION_RELATIONSHIP

        def find(r):
            while parent.get(r, r) != r:
                r = parent[r]
            return r
        for i, (t, _) in self.raw.items():
            if t == "SHAPE_REPRESENTATION_RELATIONSHIP":
                a = self.args(i)
                if len(a) >= 4 and isinstance(a[2], int) and isinstance(a[3], int):
                    parent[find(a[2])] = find(a[3])
        group_items = {}
        for i, (t, _) in self.raw.items():
            if t in REPS:
                group_items.setdefault(find(i), []).extend(x for x in self.args(i)[1] if isinstance(x, int))
        children = {}                              # group -> [(child group, matrix)]
        is_child = set()
        # most exporters write (child, parent), SolidWorks writes (parent, child):
        # the side with fewer distinct reps is the assemblies (parents)
        flip = len({find(p[0]) for p in self.placements}) < len({find(p[1]) for p in self.placements})
        for child, par, tr in self.placements:
            try:
                ta = self.args(tr)
                i1, i2 = (ta[3], ta[2]) if flip else (ta[2], ta[3])
                if flip:
                    child, par = par, child
                m = _compose(self._matrix(i2), _invert(self._matrix(i1)))
            except (TypeError, IndexError, ValueError, KeyError):
                continue
            children.setdefault(find(par), []).append((find(child), m))
            is_child.add(find(child))
        for i in maps:                             # MAPPED_ITEM('',REPRESENTATION_MAP(origin, rep), target)
            try:
                a = self.args(i)
                rm = self.args(a[1])
                m = _compose(self._matrix(a[2]), _invert(self._matrix(rm[1])))
                owner = next(g for g, items in group_items.items() if i in items)
            except (StopIteration, TypeError, IndexError, ValueError, KeyError):
                continue
            children.setdefault(owner, []).append((find(rm[2]), m))
            is_child.add(find(rm[2]))
        roots = [g for g in set(group_items) | set(children) if g not in is_child]
        out, budget = {}, [200000]
        ident = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 0.0))

        def walk(g, m, depth):
            if depth > 30 or budget[0] <= 0:
                return
            for item in group_items.get(g, []):
                for f in self._shell_faces(item):
                    out.setdefault(f, []).append(m)
                    budget[0] -= 1
            for c, cm in children.get(g, []):
                walk(c, _compose(m, cm), depth + 1)
        for r in roots:
            walk(r, ident, 0)
        return out or None

    def faces(self):
        for fid, (t, _) in self.raw.items():
            if t not in ("ADVANCED_FACE", "FACE_SURFACE"):
                continue
            try:
                a = self.args(fid)
                outer, holes = None, []
                for b in a[1]:
                    loop = self.loop_points(self.args(b)[1])
                    if len(loop) < 3:
                        continue
                    if self.typ(b) == "FACE_OUTER_BOUND" and outer is None:
                        outer = loop
                    else:
                        holes.append(loop)
                if outer is None and holes:
                    # no FACE_OUTER_BOUND (Onshape etc.): the outline is the biggest loop
                    holes.sort(key=_loop_size, reverse=True)
                    outer = holes.pop(0)
                if outer:
                    yield fid, a[2], outer, holes
            except (TypeError, IndexError, ValueError, KeyError):
                continue


# ---- 2D polygon filling ------------------------------------------------------
def _area2(p):
    s = 0.0
    for i in range(len(p)):
        x1, y1 = p[i]
        x2, y2 = p[(i + 1) % len(p)]
        s += x1 * y2 - x2 * y1
    return s


def _seg_cross(a, b, c, d):
    def o(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return (o(a, b, c) * o(a, b, d) < 0) and (o(c, d, a) * o(c, d, b) < 0)




def _inside_poly(p, poly):
    x, y, ins = p[0], p[1], False
    for i in range(len(poly)):
        a, b = poly[i], poly[i - 1]
        if (a[1] > y) != (b[1] > y) and x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            ins = not ins
    return ins


def _tri_area(pts2, tris):
    return sum(abs((pts2[b][0] - pts2[a][0]) * (pts2[c][1] - pts2[a][1])
                   - (pts2[b][1] - pts2[a][1]) * (pts2[c][0] - pts2[a][0])) for a, b, c in tris) / 2


def _fill(pts2, outer_idx, holes_idx):
    """Ear-clip with holes, then check the area: if the triangles overlap (a bad
    hole join), fill again without the holes (they're usually small screw holes)."""
    want = abs(_area2([pts2[i] for i in outer_idx])) / 2
    hole_area = {id(h): abs(_area2([pts2[i] for i in h])) / 2 for h in holes_idx}

    def good(tris, holes):
        w = want - sum(hole_area[id(h)] for h in holes)
        return _tri_area(pts2, tris) <= max(w, 0) * 1.02 + 1e-18

    tris = _fill_once(pts2, outer_idx, holes_idx)
    if not holes_idx or good(tris, holes_idx):
        return tris
    # a join went wrong: add the holes back one at a time, biggest first, keeping
    # each one only if the fill stays right (a bad hole no longer costs all the others)
    kept = []
    best = _fill_once(pts2, outer_idx, [])
    if not good(best, []):
        return tris
    if len(holes_idx) > 24 or len(pts2) > 1500:
        return best                 # too many to retry one by one: plain face
    for h in sorted(holes_idx, key=lambda h: -hole_area[id(h)]):
        t = _fill_once(pts2, outer_idx, kept + [h])
        if good(t, kept + [h]):
            kept.append(h)
            best = t
    return best


def _fill_once(pts2, outer_idx, holes_idx):
    """Ear-clip a polygon with holes. pts2: list of (x,y). Returns index triples."""
    poly = list(outer_idx)
    if _area2([pts2[i] for i in poly]) < 0:
        poly.reverse()
    holes = []
    for h in holes_idx:
        h = list(h)
        if _area2([pts2[i] for i in h]) > 0:
            h.reverse()
        holes.append(h)
    holes.sort(key=lambda h: -max(pts2[i][0] for i in h))
    for hi, h in enumerate(holes):
        hm = max(range(len(h)), key=lambda k: pts2[h[k]][0])
        rest = [(pts2[g[j]], pts2[g[(j + 1) % len(g)]]) for g in holes[hi:] for j in range(len(g))]
        M = pts2[h[hm]]
        best = None
        cands = sorted(range(len(poly)), key=lambda k: (pts2[poly[k]][0] - M[0]) ** 2 + (pts2[poly[k]][1] - M[1]) ** 2)
        for k in cands[:60]:
            P = pts2[poly[k]]
            ok = True
            for j in range(len(poly)):
                a, b = pts2[poly[j]], pts2[poly[(j + 1) % len(poly)]]
                if _seg_cross(M, P, a, b):
                    ok = False
                    break
            if ok:
                for a, b in rest:              # don't cut through this hole or one not joined yet
                    if _seg_cross(M, P, a, b):
                        ok = False
                        break
            if ok and _inside_poly(((M[0] + P[0]) / 2, (M[1] + P[1]) / 2), [pts2[i] for i in poly]):
                best = k
                break
        if best is None:
            best = cands[0]
        ring = h[hm:] + h[:hm]
        poly = poly[:best + 1] + ring + [ring[0], poly[best]] + poly[best + 1:]

    tris = []
    idx = poly[:]

    def convex(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) > 1e-12

    def inside(p, a, b, c):
        d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
        d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
        return d1 >= 0 and d2 >= 0 and d3 >= 0

    guard = 0
    i = 0
    while len(idx) > 3 and guard < len(idx) * 2 + 10:
        n = len(idx)
        ia, ib, ic = idx[(i - 1) % n], idx[i % n], idx[(i + 1) % n]
        a, b, c = pts2[ia], pts2[ib], pts2[ic]
        ear = convex(a, b, c)
        if ear:
            for j in idx:
                if j in (ia, ib, ic):
                    continue
                p = pts2[j]
                if p != a and p != b and p != c and inside(p, a, b, c):
                    ear = False
                    break
        if ear:
            tris.append((ia, ib, ic))
            idx.pop(i % n)
            guard = 0
        else:
            i += 1
            guard += 1
    if len(idx) >= 3:   # leftovers (bad geometry): fan them
        for k in range(1, len(idx) - 1):
            tris.append((idx[0], idx[k], idx[k + 1]))
    return tris


# ---- face skinning -----------------------------------------------------------
def _skin_flat(loops3, normal_hint=None):
    """Fill loops lying (roughly) on one plane."""
    total = sum(len(l) for l in loops3)
    if total > FLAT_MAX_PTS:      # filling slows down fast with long outlines: thin them
        k = FLAT_MAX_PTS / total
        loops3 = [l if len(l) * k < 3 else [l[int(i / k)] for i in range(int(len(l) * k))] for l in loops3]
    outer = loops3[0]
    if normal_hint is None:
        n = [0.0, 0.0, 0.0]
        for i in range(len(outer)):
            p, q = outer[i], outer[(i + 1) % len(outer)]
            n[0] += (p[1] - q[1]) * (p[2] + q[2])
            n[1] += (p[2] - q[2]) * (p[0] + q[0])
            n[2] += (p[0] - q[0]) * (p[1] + q[1])
        normal_hint = _norm(n)
    z = normal_hint
    x = _norm(_cross((0.0, 0.0, 1.0) if abs(z[2]) < 0.9 else (1.0, 0.0, 0.0), z))
    y = _cross(z, x)
    pts3, pts2, groups = [], [], []
    for loop in loops3:
        g = []
        for p in loop:
            g.append(len(pts3))
            pts3.append(p)
            pts2.append((_dot(p, x), _dot(p, y)))
        groups.append(g)
    return [(pts3[a], pts3[b], pts3[c]) for a, b, c in _fill(pts2, groups[0], groups[1:])]


def _skin_revolved(loops3, o, x, y, z, radius_at):
    """Cylinder/cone: fill in (arc length, height) space, then wrap onto the surface."""
    r0 = max(radius_at(0.0), 1e-6)
    params = []
    for loop in loops3:
        uv, prev = [], None
        for p in loop:
            d = _sub(p, o)
            u = math.atan2(_dot(d, y), _dot(d, x))
            if prev is not None:
                while u - prev > math.pi:
                    u -= 2 * math.pi
                while u - prev < -math.pi:
                    u += 2 * math.pi
            prev = u
            uv.append((u, _dot(d, z)))
        params.append(uv)
    def wrap(u, v):
        r = radius_at(v)
        return _add(o, _add(_add(_mul(x, r * math.cos(u)), _mul(y, r * math.sin(u))), _mul(z, v)))

    return _fill_uv(params, wrap)


def _skin_torus(loops3, o, x, y, z, R, r):
    """Torus: u = angle round the axis, w = angle round the tube."""
    params = []
    for loop in loops3:
        uv, pu, pw = [], None, None
        for p in loop:
            d = _sub(p, o)
            a, b, h = _dot(d, x), _dot(d, y), _dot(d, z)
            u = math.atan2(b, a)
            w = math.atan2(h, math.hypot(a, b) - R)
            if pu is not None:
                while u - pu > math.pi:
                    u -= 2 * math.pi
                while u - pu < -math.pi:
                    u += 2 * math.pi
                while w - pw > math.pi:
                    w -= 2 * math.pi
                while w - pw < -math.pi:
                    w += 2 * math.pi
            pu, pw = u, w
            uv.append((u, w))
        if len(uv) > 1 and abs(uv[-1][1] + (uv[1][1] - uv[0][1]) - uv[0][1]) > math.pi:
            raise ValueError("loop goes round the tube")      # caller fills it flat
        params.append(uv)

    def wrap(u, w):
        k = R + r * math.cos(w)
        return _add(o, _add(_add(_mul(x, k * math.cos(u)), _mul(y, k * math.sin(u))), _mul(z, r * math.sin(w))))

    return _fill_uv(params, wrap, 2 * math.pi / STEP_SEG)


def _fill_uv(params, wrap, vstep=None):
    """Fill a face given in (angle round the axis, v) space."""
    closes = [abs(uv[-1][0] + (uv[1][0] - uv[0][0] if len(uv) > 1 else 0) - uv[0][0]) > math.pi for uv in params]
    if any(closes):
        # goes all the way round (a band, or a band with windows): unroll onto
        # -pi..pi, dropping the edges that jump across the seam
        edges = []
        for uv in params:
            w = [(((u + math.pi) % (2 * math.pi)) - math.pi, v) for u, v in uv]
            for i in range(len(w)):
                a, b = w[i], w[(i + 1) % len(w)]
                if abs(a[0] - b[0]) < math.pi:
                    edges.append((a, b))
        return _strips(params, wrap, edges, (-math.pi, math.pi), vstep=vstep)
    return _strips(params, wrap, vstep=vstep)


def _cuts(edges, x):
    """Heights where the face outline crosses angle x, paired inside/outside."""
    vs = []
    for (u1, v1), (u2, v2) in edges:
        if (u1 <= x < u2) or (u2 <= x < u1):
            vs.append(v1 + (v2 - v1) * (x - u1) / (u2 - u1))
    vs.sort()
    return [(vs[i], vs[i + 1]) for i in range(0, len(vs) - 1, 2)]


def _strips(params, wrap, edges=None, urange=None, ustep=2 * math.pi / STEP_SEG, vstep=None):
    """Fill a face given in (angle, height) space by cutting it into thin
    strips around the axis (each at most one circle segment wide). Each strip
    becomes quads between the outline's crossings at its two sides, so the
    skin follows the curve, holes stay open, and the count stays linear."""
    if edges is None:
        edges = []
        for uv in params:
            for i in range(len(uv)):
                edges.append((uv[i], uv[(i + 1) % len(uv)]))
    if urange:
        u0, u1 = urange
    else:
        us = [u for uv in params for u, _ in uv]
        u0, u1 = min(us), max(us)
    n = max(1, min(400, int(math.ceil((u1 - u0) / ustep))))
    eps = (u1 - u0) * 1e-6
    out = []
    for k in range(n):
        a = u0 + (u1 - u0) * k / n
        b = u0 + (u1 - u0) * (k + 1) / n
        left, right = _cuts(edges, a + eps), _cuts(edges, b - eps)
        if len(left) != len(right):
            mid = _cuts(edges, (a + b) / 2)
            left = right = mid
        for (l0, l1), (r0_, r1) in zip(left, right):
            m = 1 if not vstep else max(1, min(64, int(math.ceil(max(l1 - l0, r1 - r0_) / vstep))))
            pa, pb = wrap(a, l0), wrap(b, r0_)
            for j in range(1, m + 1):     # split along the curve too (spheres, fillets, freeform)
                qa = wrap(a, l0 + (l1 - l0) * j / m)
                qb = wrap(b, r0_ + (r1 - r0_) * j / m)
                out.append((pa, pb, qb))
                out.append((pa, qb, qa))
                pa, pb = qa, qb
    return out




def _band(o, x, y, z, radius_at, v1, v2):
    out = []
    for k in range(STEP_SEG):
        a, b = 2 * math.pi * k / STEP_SEG, 2 * math.pi * (k + 1) / STEP_SEG

        def P(u, v):
            r = radius_at(v)
            return _add(o, _add(_add(_mul(x, r * math.cos(u)), _mul(y, r * math.sin(u))), _mul(z, v)))
        out.append((P(a, v1), P(b, v1), P(b, v2)))
        out.append((P(a, v1), P(b, v2), P(a, v2)))
    return out


def _polyline_at(pts, cum, s):
    """Point at arc length s along a polyline (cum = running lengths)."""
    if s <= 0:
        return pts[0]
    if s >= cum[-1]:
        return pts[-1]
    lo, hi = 0, len(cum) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if cum[mid] <= s:
            lo = mid
        else:
            hi = mid
    t = (s - cum[lo]) / ((cum[hi] - cum[lo]) or 1)
    return _add(pts[lo], _mul(_sub(pts[hi], pts[lo]), t))


def _skin_extrusion(loops3, prof, d):
    """SURFACE_OF_LINEAR_EXTRUSION: (s along the profile, t along the sweep)."""
    flat = [_sub(p, _mul(d, _dot(p, d))) for p in prof]       # profile seen down the sweep
    cum = [0.0]
    for i in range(1, len(flat)):
        q = _sub(flat[i], flat[i - 1])
        cum.append(cum[-1] + math.sqrt(_dot(q, q)))
    if cum[-1] <= 0:
        raise ValueError("flat profile")
    params = []
    for loop in loops3:
        uv = []
        for p in loop:
            pf = _sub(p, _mul(d, _dot(p, d)))
            best, bs = 1e300, 0.0
            for i in range(1, len(flat)):
                a, b = flat[i - 1], flat[i]
                ab = _sub(b, a)
                L2 = _dot(ab, ab) or 1e-30
                t = max(0.0, min(1.0, _dot(_sub(pf, a), ab) / L2))
                q = _sub(pf, _add(a, _mul(ab, t)))
                dd = _dot(q, q)
                if dd < best:
                    best, bs = dd, cum[i - 1] + (cum[i] - cum[i - 1]) * t
            uv.append((bs, _dot(p, d)))
        params.append(uv)

    def wrap(s_, t):
        return _add(_polyline_at(flat, cum, s_), _mul(d, t))
    return _strips(params, wrap, ustep=cum[-1] / max(4, min(64, len(flat) * 2)))


# ---- B-spline surfaces -----------------------------------------------------
def _knots(mults, vals):
    out = []
    for m, v in zip(mults, vals):
        out.extend([float(v)] * int(m))
    return out


def _basis(U, p, n, t):
    """Non-zero basis functions at t: (span, [N_span-p .. N_span])."""
    t = min(max(t, U[p]), U[n + 1])
    if t >= U[n + 1]:
        span = n
    else:
        lo, hi = p, n + 1
        span = (lo + hi) // 2
        while t < U[span] or t >= U[span + 1]:
            if t < U[span]:
                hi = span
            else:
                lo = span
            span = (lo + hi) // 2
    N = [1.0] + [0.0] * p
    left, right = [0.0] * (p + 1), [0.0] * (p + 1)
    for j in range(1, p + 1):
        left[j] = t - U[span + 1 - j]
        right[j] = U[span + j] - t
        saved = 0.0
        for r in range(j):
            den = right[r + 1] + left[j - r]
            tmp = N[r] / den if den else 0.0
            N[r] = saved + right[r + 1] * tmp
            saved = left[j - r] * tmp
        N[j] = saved
    return span, N


class _BSurf:
    def __init__(self, st, sid):
        a = st.args(sid)
        # ('', du, dv, cps, form, uclosed, vclosed, selfint, umults, vmults, uknots, vknots, spec[, weights])
        self.p, self.q = int(a[1]), int(a[2])
        self.P = [[st.point(j) for j in row] for row in a[3]]
        self.U = _knots(a[8], a[10])
        self.V = _knots(a[9], a[11])
        self.W = a[13] if len(a) > 13 and a[13] else None
        self.n, self.m = len(self.P) - 1, len(self.P[0]) - 1
        if len(self.U) != self.n + self.p + 2 or len(self.V) != self.m + self.q + 2:
            raise ValueError("bad knots")
        self.u0, self.u1 = self.U[self.p], self.U[self.n + 1]
        self.v0, self.v1 = self.V[self.q], self.V[self.m + 1]

    def at(self, u, v):
        su, Nu = _basis(self.U, self.p, self.n, u)
        sv, Nv = _basis(self.V, self.q, self.m, v)
        x = y = z = w = 0.0
        for i in range(self.p + 1):
            row = self.P[su - self.p + i]
            wr = self.W[su - self.p + i] if self.W else None
            for j in range(self.q + 1):
                k = Nu[i] * Nv[j]
                if wr:
                    k *= float(wr[sv - self.q + j])
                c = row[sv - self.q + j]
                x += k * c[0]
                y += k * c[1]
                z += k * c[2]
                w += k
        w = w or 1.0
        return (x / w, y / w, z / w)

    def invert(self, pts, grid):
        """(u, v) of each point: nearest grid sample, then a few Newton steps."""
        Gu, Gv = len(grid) - 1, len(grid[0]) - 1
        out = []
        du, dv = (self.u1 - self.u0), (self.v1 - self.v0)
        hu, hv = du * 1e-4, dv * 1e-4
        for p in pts:
            best, bi, bj = 1e300, 0, 0
            for i in range(Gu + 1):
                row = grid[i]
                for j in range(Gv + 1):
                    c = row[j]
                    dd = (c[0] - p[0]) ** 2 + (c[1] - p[1]) ** 2 + (c[2] - p[2]) ** 2
                    if dd < best:
                        best, bi, bj = dd, i, j
            u, v = self.u0 + du * bi / Gu, self.v0 + dv * bj / Gv
            for _ in range(4):
                S = self.at(u, v)
                Su = _mul(_sub(self.at(min(u + hu, self.u1), v), S), 1 / hu)
                Sv = _mul(_sub(self.at(u, min(v + hv, self.v1)), S), 1 / hv)
                r = _sub(p, S)
                a11, a12, a22 = _dot(Su, Su), _dot(Su, Sv), _dot(Sv, Sv)
                b1, b2 = _dot(Su, r), _dot(Sv, r)
                det = a11 * a22 - a12 * a12
                if abs(det) < 1e-30:
                    break
                u = min(max(u + (a22 * b1 - a12 * b2) / det, self.u0), self.u1)
                v = min(max(v + (a11 * b2 - a12 * b1) / det, self.v0), self.v1)
            out.append((u, v))
        return out


BSPLINE_INV_PTS = 160      # loop points looked up per B-spline face (more are thinned)
BSPLINE_GRID = 12
BSPLINE_GRID_CELLS = 6000  # lookup grid points per face at most
BSPLINE_GRID_MAX = 800    # lookup grid cap each way (long thread ribbons)


def _skin_bspline(loops3, st, sid, seg_len):
    S = _BSurf(st, sid)
    # lookup grid: at least 12 each way, more for long surfaces (thread ribbons)
    Gu = max(BSPLINE_GRID, min(BSPLINE_GRID_MAX, 2 * len(S.P)))
    Gv = max(BSPLINE_GRID, min(BSPLINE_GRID_MAX, 2 * len(S.P[0])))
    while Gu * Gv > BSPLINE_GRID_CELLS and max(Gu, Gv) > BSPLINE_GRID:     # keep the lookup quick
        if Gu >= Gv:
            Gu = max(BSPLINE_GRID, Gu * 3 // 4)
        else:
            Gv = max(BSPLINE_GRID, Gv * 3 // 4)
    grid = [[S.at(S.u0 + (S.u1 - S.u0) * i / Gu, S.v0 + (S.v1 - S.v0) * j / Gv) for j in range(Gv + 1)]
            for i in range(Gu + 1)]
    # how long the patch is each way -> how finely to split it
    lu = max(sum(math.sqrt(_dot(_sub(grid[i + 1][j], grid[i][j]), _sub(grid[i + 1][j], grid[i][j]))) for i in range(Gu))
             for j in (0, Gv // 2, Gv))
    lv = max(sum(math.sqrt(_dot(_sub(grid[i][j + 1], grid[i][j]), _sub(grid[i][j + 1], grid[i][j]))) for j in range(Gv))
             for i in (0, Gu // 2, Gu))
    nu = max(1 if S.p == 1 else 2, min(max(24, len(S.P)), 400, int(lu / seg_len)))
    nv = max(1 if S.q == 1 else 2, min(max(24, len(S.P[0])), 400, int(lv / seg_len)))
    params = []
    err, size = 0.0, max(lu, lv) or 1.0
    for loop in loops3:
        pts = loop
        if len(pts) > BSPLINE_INV_PTS:
            step = len(pts) / BSPLINE_INV_PTS
            pts = [pts[int(k * step)] for k in range(BSPLINE_INV_PTS)]
        uv = S.invert(pts, grid)
        for p, (u, v) in zip(pts[::7], uv[::7]):
            q = _sub(p, S.at(u, v))
            err = max(err, math.sqrt(_dot(q, q)))
        params.append(uv)
    if err > size * 0.05:
        raise ValueError("loop doesn't sit on the surface")   # caller fills it flat
    if nv > nu:      # run the strips along the long way (rows are capped lower than columns)
        params = [[(v, u) for u, v in uv] for uv in params]
        return _strips(params, lambda a, b: S.at(b, a), ustep=(S.v1 - S.v0) / nv, vstep=(S.u1 - S.u0) / nu)
    return _strips(params, S.at, ustep=(S.u1 - S.u0) / nu, vstep=(S.v1 - S.v0) / nv)


def _tri_a2(t):
    a, b, c = t
    u, v = _sub(b, a), _sub(c, a)
    n = _cross(u, v)
    return _dot(n, n)


def mesh_from_step(data: bytes, max_tris=None):
    """(count, flat triangles in mm). With max_tris, only the biggest triangles
    are kept, picked before parts used many times are copied into place."""
    st = _Step(data)
    seg_len = 2.0 / _unit_scale(data)              # split freeform faces about every 2 mm
    placed = st.face_instances()
    tris = []
    for fid, sid, outer, holes in st.faces():
        mats = placed.get(fid) if placed is not None else None
        if placed is not None and not mats:
            continue                     # face not used by the assembly tree
        loops = [outer] + holes
        t = st.typ(sid)
        try:
            if t == "PLANE":
                o, x, y, z = st.frame(st.args(sid)[1])
                ft = _skin_flat(loops, z)
            elif t == "CYLINDRICAL_SURFACE":
                a = st.args(sid)
                o, x, y, z = st.frame(a[1])
                r = float(a[2])
                ft = _skin_revolved(loops, o, x, y, z, lambda v, r=r: r)
            elif t == "CONICAL_SURFACE":
                a = st.args(sid)
                o, x, y, z = st.frame(a[1])
                r, ang = float(a[2]), float(a[3])
                if ang > math.pi / 2:          # some exporters write degrees
                    ang = math.radians(ang)
                tn = math.tan(ang)
                ft = _skin_revolved(loops, o, x, y, z, lambda v, r=r, tn=tn: r + v * tn)
            elif t in ("TOROIDAL_SURFACE", "DEGENERATE_TOROIDAL_SURFACE", "SPHERICAL_SURFACE"):
                a = st.args(sid)
                o, x, y, z = st.frame(a[1])
                R, r = (0.0, float(a[2])) if t == "SPHERICAL_SURFACE" else (float(a[2]), float(a[3]))
                try:
                    ft = _skin_torus(loops, o, x, y, z, R, r)
                except ValueError:
                    ft = _skin_flat(loops)
            elif t == "SURFACE_OF_LINEAR_EXTRUSION":
                a = st.args(sid)
                va = st.args(a[2])                     # VECTOR('', DIRECTION, length)
                d = st.direction(va[1], None)
                prof = st.profile_points(a[1])
                try:
                    ft = _skin_extrusion(loops, prof, d) if d and prof and len(prof) > 1 else _skin_flat(loops)
                except ValueError:
                    ft = _skin_flat(loops)
            elif t in ("B_SPLINE_SURFACE_WITH_KNOTS", "B_SPLINE_SURFACE_COMPLEX"):
                try:
                    ft = _skin_bspline(loops, st, sid, seg_len)
                except (ValueError, IndexError, TypeError, ZeroDivisionError):
                    ft = _skin_flat(loops)
            else:
                ft = _skin_flat(loops)
        except (ValueError, ZeroDivisionError, IndexError, TypeError):
            continue
        if ft:
            tris.append((ft, mats))
    if not tris and placed is not None:          # assembly tree we couldn't follow: show parts unplaced
        return _mesh_unplaced(st)
    total = sum(len(ft) * (len(m) if m else 1) for ft, m in tris)
    cut = -1.0
    if max_tris and total > max_tris:
        # area doesn't change when a part is moved into place, so pick the
        # size cut-off first and only copy what passes it
        sizes = sorted(((_tri_a2(t), len(m) if m else 1) for ft, m in tris for t in ft), reverse=True)
        kept = 0
        for a2, cnt in sizes:
            kept += cnt
            if kept >= max_tris:
                cut = a2
                break
        del sizes
    placed_tris = []
    for ft, mats in tris:
        if cut >= 0:
            ft = [t for t in ft if _tri_a2(t) > cut]
            if not ft:
                continue
        if mats:
            for m in mats:
                placed_tris.extend((_apply(m, a), _apply(m, b), _apply(m, c)) for a, b, c in ft)
        else:
            placed_tris.extend(ft)
    tris = placed_tris
    k = _unit_scale(data)
    flat = [(a[0] * k, a[1] * k, a[2] * k, b[0] * k, b[1] * k, b[2] * k, c[0] * k, c[1] * k, c[2] * k)
            for a, b, c in tris]
    return len(flat), flat


def _mesh_unplaced(st):
    st.face_instances = lambda: None
    tris = []
    for fid, sid, outer, holes in st.faces():
        try:
            tris.extend(_skin_flat([outer] + holes))
        except (ValueError, ZeroDivisionError, IndexError, TypeError):
            continue
    flat = [(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]) for a, b, c in tris]
    return len(flat), flat


def mesh_from_3mf(zf: zipfile.ZipFile):
    verts, faces = array("f"), array("i")
    for name in zf.namelist():
        if not name.lower().endswith(".model"):
            continue
        with zf.open(name) as fh:
            base = 0
            for event, elem in ET.iterparse(fh, events=("start", "end")):
                tag = elem.tag.rsplit("}", 1)[-1]
                if event == "start":
                    if tag == "vertices":
                        base = len(verts) // 3
                    continue
                if tag == "vertex":
                    verts.extend((float(elem.get("x", 0)), float(elem.get("y", 0)),
                                  float(elem.get("z", 0))))
                    elem.clear()
                elif tag == "triangle":
                    faces.extend((base + int(elem.get("v1", 0)), base + int(elem.get("v2", 0)),
                                  base + int(elem.get("v3", 0))))
                    elem.clear()
                elif tag in ("mesh", "object"):
                    elem.clear()
    return len(faces) // 3, _tris_from_indexed(verts, faces)


def image_from_3mf(zf: zipfile.ZipFile):
    names = {n.lower().lstrip("/"): n for n in zf.namelist()}
    for cand in _IMG_CANDIDATES:
        if cand in names:
            return zf.read(names[cand])
    for low, real in names.items():
        leaf = low.rsplit("/", 1)[-1]
        if low.startswith("metadata/") and leaf.endswith((".png", ".jpg", ".jpeg")) \
                and not leaf.startswith("pick"):
            return zf.read(real)
    return None


def encode_mesh(tris: list):
    tris = [t for t in tris if _finite(t)]
    if not tris:
        return None
    mn = [min(t[a + 3 * k] for t in tris for k in range(3)) for a in range(3)]
    mx = [max(t[a + 3 * k] for t in tris for k in range(3)) for a in range(3)]
    rng = [max(mx[a] - mn[a], 1e-9) for a in range(3)]
    out = array("H")
    for t in tris:
        for k in range(9):
            a = k % 3
            out.append(max(0, min(65535, int((t[k] - mn[a]) / rng[a] * 65535 + 0.5))))
    if sys.byteorder != "little":
        out.byteswap()
    dims = [round(mx[a] - mn[a], 2) for a in range(3)]
    return base64.b64encode(out.tobytes()).decode("ascii"), dims


def _img_data_url(data: bytes) -> str:
    mime = "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _open_source(row):
    """File object for a model, reading zip members into memory."""
    if row["archive"]:
        with zipfile.ZipFile(row["archive"]) as zf:
            info = zf.getinfo(row["member"])
            if info.file_size > MAX_MEM_BYTES:
                raise ValueError("archive member too large for a preview")
            data = zf.read(info)
        return io.BytesIO(data), len(data)
    fh = open(row["path"], "rb")
    return fh, os.fstat(fh.fileno()).st_size


class ThumbWorker:
    """Makes previews one at a time. The newest request (what is on screen now)
    goes first, in page order; progress is sent to the page as it goes."""

    def __init__(self, lib: Library, notify):
        self.lib = lib
        self.notify = notify
        self.q = collections.deque()
        self.pending = set()
        self.lock = threading.Lock()
        self.wake = threading.Condition(self.lock)
        self.done = 0                 # finished since the queue was last empty
        self.last_note = 0.0
        self.thread = threading.Thread(target=self._loop, name="lml-thumbs", daemon=True)
        self.thread.start()

    def request(self, ids):
        batch = []
        for fid in ids:
            try:
                batch.append(int(fid))
            except (TypeError, ValueError):
                continue
        with self.lock:
            for fid in reversed(batch):          # this batch goes first, in page order
                if fid in self.pending:
                    try:
                        self.q.remove(fid)
                    except ValueError:
                        pass
                self.pending.add(fid)
                self.q.appendleft(fid)
            self.wake.notify()
        self._progress(force=True)

    def _progress(self, force=False):
        now = time.monotonic()
        with self.lock:
            left = len(self.q)
            if left == 0:
                done, self.done = self.done, 0
            else:
                done = self.done
        if force or left == 0 or now - self.last_note > 0.5:
            self.last_note = now
            self.notify("thumb_progress", {"left": left, "done": done})

    def _loop(self):
        while True:
            with self.lock:
                while not self.q:
                    self.wake.wait()
                fid = self.q.popleft()
                self.pending.discard(fid)
            try:
                self._make(fid)
            except Exception as exc:
                _log(f"thumbnail {fid} failed: {exc!r}")
                self.lib.set_thumb(fid, -1)
                self.notify("thumb", {"id": fid, "none": True})
            with self.lock:
                self.done += 1
            self._progress()

    def _make(self, fid: int):
        row = self.lib.get(fid)
        if not row:
            return
        cache = self.lib.thumb_path(fid)
        # 2 = drawn by the page; 1 = picture from a 3MF. Older page drawings were
        # saved as 1 too: redraw those (smooth shading, colour per file type).
        if (row["thumb"] == 2 or (row["thumb"] == 1 and row["ext"] == ".3mf")) and cache.exists():
            self.notify("thumb", {"id": fid, "url": _img_data_url(cache.read_bytes())})
            return
        if row["thumb"] == -1 or row["cloud"] or row["ext"] not in MESH_THUMB_EXTS:
            if row["thumb"] != -1:
                self.lib.set_thumb(fid, -1)
            self.notify("thumb", {"id": fid, "none": True})
            return

        fh, size = _open_source(row)
        with fh:
            if row["ext"] == ".stl":
                mesh = mesh_from_stl(fh, size)
            elif row["ext"] in (".step", ".stp"):
                limit_mb = self.lib.settings().get("step_max_mb", 40)
                if limit_mb and size > limit_mb * 1024 ** 2:
                    raise ValueError("STEP too large for a preview")
                n, tris = mesh_from_step(fh.read(), MAX_THUMB_TRIS)
                if len(tris) > MAX_THUMB_TRIS:
                    # keep the biggest triangles: tiny details go, big faces stay whole
                    def area2(t):
                        ux, uy, uz = t[3] - t[0], t[4] - t[1], t[5] - t[2]
                        vx, vy, vz = t[6] - t[0], t[7] - t[1], t[8] - t[2]
                        return ((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2 + (ux * vy - uy * vx) ** 2)
                    tris.sort(key=area2, reverse=True)
                    del tris[MAX_THUMB_TRIS:]
                mesh = (len(tris), tris)      # no gaps to close, so the page doesn't grow them
            elif row["ext"] in (".obj", ".ply", ".amf"):
                if size > MAX_MEM_BYTES:
                    raise ValueError(f"{row['ext']} too large for a preview")
                reader = {".obj": mesh_from_obj, ".ply": mesh_from_ply, ".amf": mesh_from_amf}[row["ext"]]
                mesh = reader(fh.read())
            else:
                with zipfile.ZipFile(fh) as zf:
                    img = image_from_3mf(zf)
                    if img and len(img) <= MAX_IMG_BYTES:
                        cache.write_bytes(img)
                        self.lib.set_thumb(fid, 1)
                        self.notify("thumb", {"id": fid, "url": _img_data_url(img)})
                        return
                    mesh = mesh_from_3mf(zf)
        encoded = encode_mesh(mesh[1]) if mesh else None
        if not encoded:
            self.lib.set_thumb(fid, -1)
            self.notify("thumb", {"id": fid, "none": True})
            return
        b64, dims = encoded
        # thumb stays 0 until the page sends back the rendered PNG (save_rendered)
        self.lib.set_thumb(fid, 0, tris=mesh[0], dims=dims)
        self.notify("thumb", {"id": fid, "mesh": b64, "dims": dims, "tris": mesh[0]})

    def save_rendered(self, fid: int, data_url: str):
        try:
            head, b64 = data_url.split(",", 1)
            data = base64.b64decode(b64)
            if not data.startswith(b"\x89PNG") or len(data) > MAX_IMG_BYTES:
                return
            self.lib.thumb_path(fid).write_bytes(data)
            self.lib.set_thumb(fid, 2)
        except (ValueError, OSError) as exc:
            _log(f"could not cache thumbnail {fid}: {exc!r}")


# ------------------------------------------------------------------
# Handing files to OrcaSlicer (same transport a second Orca launch uses)
# Adapted from the Creality Cloud Browser plugin.
# ------------------------------------------------------------------

def _orca_executable() -> str:
    if sys.platform == "darwin":
        import ctypes
        buf = ctypes.create_string_buffer(4096)
        size = ctypes.c_uint32(len(buf))
        if ctypes.CDLL(None)._NSGetExecutablePath(buf, ctypes.byref(size)) == 0:
            return os.path.realpath(buf.value.decode())
    elif os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = _win_dll("kernel32")
        k32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
        k32.GetModuleFileNameW.restype = wintypes.DWORD
        buf = ctypes.create_unicode_buffer(4096)
        if k32.GetModuleFileNameW(None, buf, len(buf)):
            return buf.value
    else:
        try:
            return os.path.realpath("/proc/self/exe")
        except OSError:
            pass
    return sys.executable or "orca-slicer"


def _encode_cstyle_args(paths) -> str:
    argv = [_orca_executable()] + list(paths)
    return ";".join('"' + str(a).replace("\\", "\\\\").replace('"', '\\"') + '"' for a in argv)


def _find_main_window():
    """HWND of OrcaSlicer's main window in this process (Windows), or None."""
    import ctypes
    from ctypes import wintypes
    user32 = _win_dll("user32")
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetPropW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    user32.GetPropW.restype = wintypes.HANDLE
    our_pid = os.getpid()
    found = []

    @callback_type
    def _collect(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == our_pid:
            cname = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cname, len(cname))
            if (cname.value == "wxWindowNR" and user32.GetPropW(hwnd, "Instance_Hash_Minor")
                    and user32.GetPropW(hwnd, "Instance_Hash_Major")):
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(_collect, 0)
    return found[0] if found else None


def _ascii_path(path: str) -> str:
    """8.3 short path when the real one has non-ASCII characters (Orca's IPC wants ASCII)."""
    if path.isascii():
        return path
    import ctypes
    from ctypes import wintypes
    k32 = _win_dll("kernel32")
    k32.GetShortPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    k32.GetShortPathNameW.restype = wintypes.DWORD
    buf = ctypes.create_unicode_buffer(32768)
    n = k32.GetShortPathNameW(path, buf, len(buf))
    if n and n < len(buf) and buf.value.isascii():
        return buf.value
    return path


def _handoff_windows(paths) -> tuple[bool, str]:
    import ctypes
    from ctypes import wintypes
    user32 = _win_dll("user32")

    class COPYDATASTRUCT(ctypes.Structure):
        _fields_ = [("dwData", ctypes.c_size_t), ("cbData", wintypes.DWORD),
                    ("lpData", ctypes.c_void_p)]

    user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.POINTER(COPYDATASTRUCT),
        wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    hwnd = _find_main_window()
    if not hwnd:
        return False, "Could not find the OrcaSlicer main window."
    payload = ctypes.create_unicode_buffer(_encode_cstyle_args([_ascii_path(p) for p in paths]))
    packet = COPYDATASTRUCT(1, ctypes.sizeof(payload), ctypes.cast(payload, ctypes.c_void_p))
    resp = ctypes.c_size_t()
    ok = user32.SendMessageTimeoutW(hwnd, 0x004A, 0, ctypes.byref(packet), 0x0003, 5000,
                                    ctypes.byref(resp))
    if not ok:
        return False, f"Windows IPC timeout/error ({ctypes.get_last_error()})."
    return True, ""


def _handoff_macos(paths) -> tuple[bool, str]:
    bundle = _orca_executable()
    for _ in range(3):  # <bundle>.app/Contents/MacOS/<exe>
        bundle = os.path.dirname(bundle)
    if not bundle.endswith(".app"):
        return False, "Could not find the OrcaSlicer .app bundle."
    subprocess.Popen(["/usr/bin/open", "-a", bundle, *paths],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True, ""


def _handoff_linux(paths) -> tuple[bool, str]:
    iface = f"com.orcaslicer.OrcaSlicer.InstanceCheck.Object{os.getpid()}"
    obj_path = "/" + iface.replace(".", "/")
    proc = subprocess.run(
        ["dbus-send", "--session", "--type=method_call", f"--dest={iface}", obj_path,
         f"{iface}.AnotherInstance", f"string:{_encode_cstyle_args(paths)}"],
        capture_output=True, text=True, timeout=15)
    if proc.returncode != 0:
        return False, (proc.stderr or "D-Bus import failed").strip()[:200]
    return True, ""


def load_in_orca(paths) -> tuple[bool, str]:
    """Put files on the running Orca's plate. Call from a worker thread: on Windows the
    SendMessage would deadlock if made from the GUI thread."""
    if os.name == "nt":
        return _handoff_windows(paths)
    if sys.platform == "darwin":
        return _handoff_macos(paths)
    return _handoff_linux(paths)


def _explorer_exe() -> str:
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe")


def reveal_in_file_manager(path: str):
    if os.name == "nt":
        subprocess.Popen([_explorer_exe(), "/select,", path])
    elif sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


def pick_folder_windows(title="Choose a folder with 3D models"):
    """Native folder picker (SHBrowseForFolder). Run it on a worker thread."""
    import ctypes
    from ctypes import wintypes
    shell32, ole32 = _win_dll("shell32"), _win_dll("ole32")

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [("hwndOwner", wintypes.HWND), ("pidlRoot", ctypes.c_void_p),
                    ("pszDisplayName", wintypes.LPWSTR), ("lpszTitle", wintypes.LPCWSTR),
                    ("ulFlags", wintypes.UINT), ("lpfn", ctypes.c_void_p),
                    ("lParam", wintypes.LPARAM), ("iImage", ctypes.c_int)]

    ole32.CoInitializeEx(None, 0x2)  # apartment threaded, needed by the shell dialog
    try:
        shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
        shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
        shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
        shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        name_buf = ctypes.create_unicode_buffer(260)
        info = BROWSEINFOW(_find_main_window(), None, ctypes.cast(name_buf, wintypes.LPWSTR),
                           title, 0x0001 | 0x0040, None, 0, 0)  # RETURNONLYFSDIRS | NEWDIALOGSTYLE
        pidl = shell32.SHBrowseForFolderW(ctypes.byref(info))
        if not pidl:
            return None
        path_buf = ctypes.create_unicode_buffer(32768)
        ok = shell32.SHGetPathFromIDListW(pidl, path_buf)
        ole32.CoTaskMemFree(pidl)
        return path_buf.value if ok else None
    finally:
        ole32.CoUninitialize()


def resolve_load_path(lib: Library, row: dict) -> str:
    """Real file path for a model; zip members are extracted to plugin storage first."""
    if not row["archive"]:
        return row["path"]
    digest = hashlib.sha1(row["path"].encode("utf-8")).hexdigest()[:12]
    out_dir = lib.extract_dir / digest
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", row["name"]).strip(" .") or "model" + row["ext"]
    out = out_dir / safe
    if not out.exists() or out.stat().st_size != row["size"]:
        with zipfile.ZipFile(row["archive"]) as zf, zf.open(row["member"]) as src, \
                open(out, "wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
    return str(out)


# ------------------------------------------------------------------
# Application: message handling shared by the page and worker threads
# ------------------------------------------------------------------

class App:
    _instance = None
    _instance_lock = threading.Lock()

    @classmethod
    def get(cls) -> "App":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = App()
            return cls._instance

    def __init__(self):
        self.lib = Library(storage_dir())
        self.page = None
        self.scanner = Scanner(self.lib, self.notify)
        self.thumbs = ThumbWorker(self.lib, self.notify)
        self.stop_evt = threading.Event()
        self.auto_thread = None

    def ensure_auto_refresh(self):
        if self.auto_thread is not None and self.auto_thread.is_alive():
            return
        self.stop_evt.clear()
        self.auto_thread = threading.Thread(target=self._auto_loop, name="lml-auto", daemon=True)
        self.auto_thread.start()

    def shutdown(self):
        self.stop_evt.set()
        self.scanner.stop()

    def _auto_loop(self):
        while not self.stop_evt.wait(30):
            try:
                s = self.lib.settings()
                minutes = int(s.get("auto_refresh_min") or 0)
                if minutes <= 0 or self.scanner.running() or not s.get("last_scan_end"):
                    continue
                if time.time() - float(s["last_scan_end"]) >= minutes * 60 and self.lib.active_roots(s):
                    self.scanner.start(full=False, reason="auto")
            except Exception as exc:
                _log(f"auto refresh: {exc!r}")

    def notify(self, kind: str, payload=None):
        page = self.page
        if page is None:
            return
        msg = {"type": kind}
        if payload:
            msg.update(payload)
        try:
            page.post_message(msg)
        except Exception as exc:
            _log(f"post_message failed: {exc!r}")

    def state(self) -> dict:
        s = self.lib.settings()
        return {
            "version": VERSION,
            "sep": os.sep,
            "platform": "windows" if os.name == "nt" else sys.platform,
            "settings": s,
            "roots": self.lib.folder_roots(),
            "drives": list_drives(),
            "tree_roots": self.lib.active_roots(s),
            "scanning": self.scanner.running(),
            "progress": self.scanner.stats if self.scanner.running() else None,
            "counts": self.lib.counts(),
            "storage": str(self.lib.folder),
        }

    def send_state(self):
        self.notify("state", self.state())

    def send_tree(self):
        s = self.lib.settings()
        self.notify("tree", {"roots": self.lib.active_roots(s), "folders": self.lib.tree(),
                             "counts": self.lib.counts()})

    def _bg(self, fn, *args):
        threading.Thread(target=fn, args=args, daemon=True).start()

    # ---- actions --------------------------------------------------
    def handle(self, page, data):
        self.page = page
        if not isinstance(data, dict):
            return
        action = data.get("action")
        try:
            handler = getattr(self, f"do_{action}", None)
            if handler is None:
                _log(f"unknown action {action!r}")
                return
            handler(data)
        except Exception as exc:
            _log(f"{action} failed: {exc!r}")
            self.notify("toast", {"error": True, "text": f"{action} failed: {exc}"})

    def do_ready(self, data):
        self.ensure_auto_refresh()
        self.send_state()
        self.send_tree()
        s = self.lib.settings()
        # The tab was opened: pick up anything added since the last scan.
        if s.get("last_scan_end") and self.lib.active_roots(s) and not self.scanner.running():
            self.scanner.start(full=False, reason="open")

    def do_ready_state(self, data):
        self.send_state()

    def do_get_tree(self, data):
        self.send_tree()

    def do_query(self, data):
        result = self.lib.query(data.get("q") or {})
        result["req"] = data.get("req")
        self.notify("results", result)

    def do_thumbs(self, data):
        self.thumbs.request((data.get("ids") or [])[:200])

    def do_thumb_png(self, data):
        self.thumbs.save_rendered(int(data.get("id")), str(data.get("png") or ""))

    def do_favorite(self, data):
        self.lib.set_favorite(int(data.get("id")), bool(data.get("value")))
        self.notify("favorite", {"id": int(data.get("id")), "value": bool(data.get("value")),
                                 "counts": self.lib.counts()})

    def do_load(self, data):
        ids = [int(i) for i in (data.get("ids") or [])][:50]

        def work():
            rows = [r for r in (self.lib.get(i) for i in ids) if r]
            paths, failed = [], []
            for r in rows:
                try:
                    p = resolve_load_path(self.lib, r)
                    if os.path.exists(p):
                        paths.append(p)
                    else:
                        failed.append(f"{r['name']} (missing)")
                except Exception as exc:
                    failed.append(f"{r['name']} ({exc})")
            ok, err = (load_in_orca(paths) if paths else (False, "nothing to load"))
            if ok:
                self.lib.mark_loaded([r["id"] for r in rows])
            text = (f"Sent {len(paths)} model(s) to the plate." if ok
                    else f"Could not load: {err}")
            if failed:
                text += " Skipped: " + ", ".join(failed[:5])
            self.notify("toast", {"error": not ok, "text": text})
            self.notify("loaded", {"ids": ids, "ok": ok, "counts": self.lib.counts()})

        self._bg(work)

    def do_reveal(self, data):
        row = self.lib.get(int(data.get("id")))
        if row:
            reveal_in_file_manager(row["archive"] or row["path"])

    def do_add_root(self, data):
        ok, msg = self.lib.add_root(data.get("path") or "")
        self.notify("toast", {"error": not ok, "text": msg})
        if ok:
            self.send_state()
            self.scanner.stop()
            self._bg(self._restart_scan)

    def _restart_scan(self):
        t = self.scanner.thread
        if t is not None:
            t.join(timeout=30)
        self.scanner.start(full=False, reason="root_added")
        self.send_state()

    def do_browse_root(self, data):
        if os.name != "nt":
            self.notify("toast", {"error": True,
                                  "text": "Folder picker is Windows-only for now: paste the path instead."})
            return

        def work():
            path = pick_folder_windows()
            if path:
                self.do_add_root({"path": path})

        self._bg(work)

    def do_remove_root(self, data):
        self.lib.remove_root(str(data.get("path") or ""))
        self.send_state()
        self.send_tree()

    def do_set_settings(self, data):
        before = self.lib.settings()
        after = self.lib.save_user_settings(data.get("settings") or {})
        self.send_state()
        if after.get("mode") != before.get("mode"):
            self.send_tree()
        if data.get("scan"):
            self.scanner.stop()
            self._bg(self._restart_scan)

    def do_scan(self, data):
        if not self.scanner.start(full=bool(data.get("full")), reason="manual"):
            self.notify("toast", {"text": "A scan is already running."})

    def do_cancel_scan(self, data):
        self.scanner.stop()

    def do_clear(self, data):
        self.scanner.stop()
        if self.scanner.thread is not None:
            self.scanner.thread.join(timeout=30)
        self.lib.clear()
        self.send_state()
        self.send_tree()
        self.notify("toast", {"text": "Library cleared. Run a scan to rebuild it."})


# ------------------------------------------------------------------
# Page UI
# ------------------------------------------------------------------

TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><path d="M168 312a64 64 0 0 1 64-64h176c18 0 35 8 47 21l45 51h292a64 64 0 0 1 64 64v380a64 64 0 0 1-64 64H232a64 64 0 0 1-64-64z" fill="none" stroke="#19b3a3" stroke-width="62" stroke-linejoin="round"/><path d="M512 414.0 L662 501.0 L512 588 L362 501.0 Z" fill="#7ff0dc"/><path d="M362 501.0 L512 588 L512 760.5 L362 673.5 Z" fill="#19b3a3"/><path d="M512 588 L662 501.0 L662 673.5 L512 760.5 Z" fill="#00796b"/><path d="M512 414.0 L662 501.0 L662 673.5 L512 760.5 L362 673.5 L362 501.0 Z" fill="none" stroke="#0a2624" stroke-width="10" stroke-linejoin="round" opacity="0.45"/></svg>"""

PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Local Model Library</title>
<style>
:root{
  /* every colour comes from the shared theme block (_shared/theme.css) at the end */
  --bg: var(--rl-field);
  --panel: var(--rl-panel);
  --card: var(--rl-card);
  --card2: var(--rl-card2);
  --border: var(--rl-border);
  --fg: var(--rl-fg);
  --muted: var(--rl-muted);
  --accent: var(--rl-accent);
  --accent-hi: var(--rl-accent-text);
  --accent-soft: var(--rl-accent-soft);
  --danger: var(--rl-danger);
  --warn: var(--rl-warn);
}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--rl-canvas);color:var(--fg);font:13px/1.45 var(--rl-font)}
/* "html" makes these win over Orca's own plugin defaults (button{color:white}), which can load after this
   sheet and left white words on white buttons in light mode. Classes like .btn.primary still win over these. */
html button,html input,html select,html textarea{font:inherit;color:inherit}
button{cursor:pointer}
.app{display:flex;flex-direction:column;height:100vh;overflow:hidden}

.topbar{display:flex;align-items:center;gap:12px;padding:10px 16px;background:var(--panel);border-bottom:1px solid var(--border);flex-shrink:0;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:8px;font-weight:700;font-size:14.5px;white-space:nowrap}
.brand svg{width:20px;height:20px}
.search{display:flex;align-items:center;flex:1;min-width:200px;max-width:520px;background:var(--bg);border:1px solid var(--border);border-radius:999px;padding:5px 12px;gap:8px}
.search:focus-within{border-color:var(--accent)}
.search input{flex:1;background:transparent;border:0;outline:none}
.chips{display:flex;gap:5px;flex-wrap:wrap}
.chip{background:var(--card);border:1px solid var(--border);color:var(--muted);border-radius:999px;padding:4px 11px;font-size:12px;font-weight:600}
.chip.on{background:var(--accent-soft);border-color:var(--accent);color:var(--accent-hi)}
select.sel{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:5px 8px}
.spacer{flex:1}
.btn{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:6px 12px;font-weight:600;white-space:nowrap}
.btn:hover{border-color:var(--accent)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:var(--rl-on-accent)}
.btn.primary:hover{background:var(--accent-hi)}
.btn.danger{color:var(--danger)}
.btn:disabled{opacity:.45;cursor:default}
.icon-btn{background:transparent;border:1px solid transparent;border-radius:8px;padding:5px 8px;color:var(--muted)}
.icon-btn:hover{color:var(--fg);border-color:var(--border)}

.status{display:flex;align-items:center;gap:10px;padding:6px 16px;font-size:12px;color:var(--muted);border-bottom:1px solid var(--border);background:var(--panel);min-height:32px;flex-shrink:0}
.status .cur{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0}
.tprog{display:flex;align-items:center;gap:8px;flex-shrink:0;white-space:nowrap}
.tbar{width:120px;height:6px;border-radius:3px;background:var(--border);overflow:hidden}
.tfill{height:100%;background:var(--accent);transition:width .3s}
.spin{width:12px;height:12px;border:2px solid var(--border);border-top-color:var(--accent);border-radius:50%;animation:sp 0.8s linear infinite;flex-shrink:0}
@keyframes sp{to{transform:rotate(360deg)}}
.status .btn{padding:2px 10px;font-size:12px}

.workspace{display:flex;flex:1;min-height:0}
.sidebar{width:270px;flex-shrink:0;background:var(--panel);border-right:1px solid var(--border);overflow:auto;padding:10px 8px 20px}
.side-title{font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);padding:10px 10px 4px;font-weight:700}
.nav{display:flex;align-items:center;gap:8px;width:100%;text-align:left;background:transparent;border:0;color:inherit;border-radius:7px;padding:6px 10px}
.nav:hover{background:var(--rl-hover)}
.nav.on{background:var(--accent-soft);color:var(--accent-hi);font-weight:600}
.nav .n{margin-left:auto;color:var(--muted);font-size:11.5px;font-weight:500}
.tree ul{list-style:none;margin:0;padding:0 0 0 14px}
.tree>ul{padding-left:0}
.trow{display:flex;align-items:center;gap:2px;border-radius:6px;padding:2px 4px 2px 0;cursor:pointer;white-space:nowrap}
.trow:hover{background:var(--rl-hover)}
.trow.on{background:var(--accent-soft);color:var(--accent-hi)}
.caret{width:18px;height:18px;flex-shrink:0;border:0;background:transparent;padding:0;position:relative}
.caret::before{content:"";position:absolute;left:6px;top:6px;width:5px;height:5px;border-right:1.6px solid var(--muted);border-bottom:1.6px solid var(--muted);transform:rotate(-45deg);transition:transform .12s}
.caret.open::before{transform:rotate(45deg);top:4px}
.caret:hover::before{border-color:var(--fg)}
.caret.leaf{visibility:hidden}
.tlabel{overflow:hidden;text-overflow:ellipsis;flex:1;min-width:0}
.tcount{color:var(--muted);font-size:11px;padding-left:6px}
.zip-ico{color:var(--warn)}

.content{flex:1;overflow-y:auto;padding:14px 18px 30px;min-width:0}
.content-head{display:flex;align-items:center;gap:12px;margin-bottom:12px;flex-wrap:wrap}
.content-head h2{margin:0;font-size:16px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%}
.content-head .sub{color:var(--muted);font-size:12.5px}
.chk{display:flex;align-items:center;gap:6px;color:var(--muted);font-size:12.5px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(185px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;display:flex;flex-direction:column;cursor:pointer;user-select:none;transition:border-color .1s}
.card:hover{border-color:var(--rl-border-strong)}
.card.sel{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
.thumb{position:relative;aspect-ratio:4/3;background:var(--rl-well);display:flex;align-items:center;justify-content:center;overflow:hidden}
.thumb img{width:100%;height:100%;object-fit:contain;display:none}
.thumb.has img{display:block}
.thumb.has .ph{display:none}
.ph{font-size:20px;font-weight:800;color:var(--rl-faint);letter-spacing:1px}
.ck{position:absolute;top:7px;left:7px;width:20px;height:20px;border-radius:5px;border:1.5px solid #6b7480;background:rgba(0,0,0,.45);color:#fff;font-size:12px;line-height:16px;padding:0;opacity:0;transition:opacity .1s}
.card:hover .ck,.card.sel .ck,.grid.selecting .ck{opacity:1}
.card.sel .ck{background:var(--accent);border-color:var(--accent)}
.star{position:absolute;top:5px;right:6px;background:transparent;border:0;font-size:17px;color:var(--muted);padding:0 2px;opacity:0}
.card:hover .star,.star.on{opacity:1}
.star.on{color:var(--warn)}
.badges{position:absolute;left:7px;bottom:7px;display:flex;gap:4px}
.badge{font-size:10px;font-weight:700;padding:2px 6px;border-radius:4px;background:rgba(0,0,0,.6);color:#d6dbe1}
.badge.cloud{color:#8ec5ff}.badge.zip{color:#f0b429}
.cbody{padding:8px 10px 9px;display:flex;flex-direction:column;gap:2px;min-width:0}
.cname{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cmeta{color:var(--muted);font-size:11.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cact{display:flex;gap:6px;margin-top:6px}
.cact .btn{flex:1;padding:4px 8px;font-size:12px}
.cact .icon-btn{padding:3px 7px}
.empty{color:var(--muted);text-align:center;padding:60px 20px}
.more{height:40px}

.welcome{max-width:760px;margin:30px auto;text-align:center}
.welcome h1{font-size:22px;margin:0 0 6px}
.welcome p{color:var(--muted);margin:0 0 22px}
.wcards{display:grid;grid-template-columns:1fr 1fr;gap:14px;text-align:left}
.wcard{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:18px}
.wcard h3{margin:0 0 6px;font-size:15px}
.wcard p{text-align:left;margin:0 0 14px;font-size:12.5px}
.row{display:flex;gap:8px;align-items:center}
.inp{flex:1;min-width:0;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:6px 10px;outline:none}
.inp:focus{border-color:var(--accent)}
.note{margin-top:18px;font-size:12px;color:var(--muted)}

.modal-bg{position:fixed;inset:0;background:var(--rl-overlay);display:none;align-items:center;justify-content:center;z-index:20}
.modal-bg.open{display:flex}
.modal{background:var(--panel);border:1px solid var(--border);border-radius:12px;width:min(640px,94vw);max-height:90vh;overflow:auto;padding:18px 20px}
.modal h2{margin:0 0 12px;font-size:16px}
.field{margin:14px 0}
.field>label.t{display:block;font-weight:700;margin-bottom:6px}
.radio{display:flex;gap:8px;align-items:flex-start;margin:6px 0}
.roots{border:1px solid var(--border);border-radius:8px;margin:8px 0}
.rootrow{display:flex;align-items:center;gap:8px;padding:6px 10px;border-bottom:1px solid var(--border)}
.rootrow:last-child{border-bottom:0}
.rootrow span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
textarea.inp{width:100%;min-height:110px;resize:vertical;font-family:ui-monospace,Consolas,monospace;font-size:12px}
.mfoot{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end;margin-top:18px}
.small{font-size:11.5px;color:var(--muted)}

.toast{position:fixed;right:18px;bottom:18px;background:var(--card2);border:1px solid var(--border);border-left:4px solid var(--accent);border-radius:8px;padding:10px 14px;max-width:420px;box-shadow:0 6px 20px var(--rl-shadow);z-index:30;opacity:0;transform:translateY(8px);transition:all .2s;pointer-events:none}
.toast.show{opacity:1;transform:none}
.toast.err{border-left-color:var(--danger)}
@media (max-width:760px){.sidebar{display:none}.wcards{grid-template-columns:1fr}}
/* ==== 3D RoyaL Lab theme: start (copied from _shared/theme.css by apply_theme.py; edit it there) ==== */
/* Follows OrcaSlicer's light / dark theme and Windows contrast themes.
   Orca injects --orca-bg/fg/muted/border/accent/accent-fg/font and sets
   <html data-orca-theme="dark|light">, and updates both live when the theme changes.
   Plugins use only the --rl-* names below, never fixed colours. */
:root{
  color-scheme:dark;
  --rl-bg:var(--orca-bg,#16181c);
  --rl-fg:var(--orca-fg,#eef1f4);
  --rl-muted:var(--orca-muted,#98a1ad);
  --rl-font:var(--orca-font,system-ui,-apple-system,"Segoe UI",sans-serif);
  /* surfaces (dark fallbacks; mixed from Orca's colours below when supported) */
  --rl-canvas:#16181c; --rl-panel:#1c2025; --rl-card:#23282f; --rl-card2:#2b3139; --rl-hover:#2f353e;
  --rl-field:#16181c; --rl-well:#111418; --rl-faint:#3b434d;
  --rl-border:#343942; --rl-border-strong:#4a525e; --rl-scroll:#3a414c;
  /* brand + status */
  --rl-accent:#19b3a3; --rl-accent-2:#64d8cb; --rl-accent-text:#4fd1c1;
  --rl-accent-soft:rgba(25,179,163,.18); --rl-accent-glow:rgba(25,179,163,.22);
  --rl-on-accent:#04110a;
  --rl-grad:linear-gradient(135deg,#19b3a3,#64d8cb);
  --rl-grad-text:linear-gradient(90deg,#19b3a3,#64d8cb);
  --rl-halo:rgba(25,179,163,.13);
  --rl-sheen:rgba(255,255,255,.035);
  --rl-danger:#ff7b72; --rl-warn:#f0b429; --rl-ok:#37c871; --rl-info:#8ec5ff;
  --rl-shadow:rgba(0,0,0,.35); --rl-overlay:rgba(0,0,0,.55);
}
@supports (color:color-mix(in srgb,red,blue)){
  :root{
    --rl-canvas:var(--rl-bg);
    --rl-field:var(--rl-bg);
    --rl-panel:color-mix(in srgb,var(--rl-bg) 95%,var(--rl-fg));
    --rl-card:color-mix(in srgb,var(--rl-bg) 91%,var(--rl-fg));
    --rl-card2:color-mix(in srgb,var(--rl-bg) 87%,var(--rl-fg));
    --rl-hover:color-mix(in srgb,var(--rl-bg) 84%,var(--rl-fg));
    --rl-well:color-mix(in srgb,var(--rl-bg) 72%,#000);
    --rl-faint:color-mix(in srgb,var(--rl-bg) 78%,var(--rl-fg));
    --rl-border:color-mix(in srgb,var(--rl-bg) 80%,var(--rl-fg));
    --rl-border-strong:color-mix(in srgb,var(--rl-bg) 66%,var(--rl-fg));
    --rl-scroll:color-mix(in srgb,var(--rl-bg) 76%,var(--rl-fg));
  }
}
:root[data-orca-theme="light"]{
  color-scheme:light;
  --rl-bg:var(--orca-bg,#ffffff);
  --rl-fg:var(--orca-fg,#262e30);
  --rl-muted:var(--orca-muted,#5f6b76);
  --rl-canvas:#f3f4f6; --rl-panel:#ffffff; --rl-card:#ffffff; --rl-card2:#f6f7f9; --rl-hover:#eef0f3;
  --rl-field:#ffffff; --rl-well:#eef0f3; --rl-faint:#b9c0c8;
  --rl-border:#d5d9de; --rl-border-strong:#aab2bc; --rl-scroll:#c3c9d0;
  --rl-accent:#00796b; --rl-accent-2:#00a392; --rl-accent-text:#00695c;
  --rl-accent-soft:rgba(0,137,123,.12); --rl-accent-glow:rgba(0,137,123,.20);
  --rl-on-accent:#ffffff;
  --rl-grad:linear-gradient(135deg,#00695c,#00796b);
  --rl-grad-text:linear-gradient(90deg,#00796b,#00a392);
  --rl-halo:rgba(0,137,123,.08);
  --rl-sheen:rgba(255,255,255,0);
  --rl-danger:#b42318; --rl-warn:#a15c00; --rl-ok:#137333; --rl-info:#2563aa;
  --rl-shadow:rgba(16,24,40,.10); --rl-overlay:rgba(16,24,40,.40);
}
@supports (color:color-mix(in srgb,red,blue)){
  :root[data-orca-theme="light"]{
    --rl-canvas:color-mix(in srgb,var(--rl-bg) 96%,var(--rl-fg));
    --rl-panel:var(--rl-bg);
    --rl-card:var(--rl-bg);
    --rl-field:var(--rl-bg);
    --rl-card2:color-mix(in srgb,var(--rl-bg) 96%,var(--rl-fg));
    --rl-hover:color-mix(in srgb,var(--rl-bg) 93%,var(--rl-fg));
    --rl-well:color-mix(in srgb,var(--rl-bg) 94%,var(--rl-fg));
    --rl-faint:color-mix(in srgb,var(--rl-bg) 70%,var(--rl-fg));
    --rl-border:color-mix(in srgb,var(--rl-bg) 82%,var(--rl-fg));
    --rl-border-strong:color-mix(in srgb,var(--rl-bg) 62%,var(--rl-fg));
    --rl-scroll:color-mix(in srgb,var(--rl-bg) 74%,var(--rl-fg));
  }
}
/* "Increase contrast" without a full contrast theme: stronger lines and grey text */
@media (prefers-contrast:more){
  :root{--rl-border:var(--rl-border-strong);}
  @supports (color:color-mix(in srgb,red,blue)){
    :root{--rl-muted:color-mix(in srgb,var(--orca-muted,#98a1ad) 40%,var(--rl-fg));}
  }
}

/* ---- always on: scrollbars and keyboard focus ---- */
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-track{background:transparent}::-webkit-scrollbar-thumb{background:var(--rl-scroll);border-radius:8px}::-webkit-scrollbar-thumb:hover{background:var(--rl-accent)}
:focus-visible{outline:2px solid var(--rl-accent);outline-offset:1px;}

/* ---- 3D RoyaL Lab look: start (left out for a page that has the comment rl: no-look) ---- */
html,body{font-family:var(--rl-font);background:radial-gradient(1100px 460px at 50% -220px,var(--rl-halo) 0%,var(--rl-canvas) 62%) fixed !important;color:var(--rl-fg);}
.topbar,.top{background:linear-gradient(180deg,var(--rl-sheen),transparent),var(--rl-panel) !important;border-bottom:1px solid transparent !important;
  border-image:linear-gradient(90deg,transparent,var(--rl-accent) 30%,var(--rl-accent-2) 70%,transparent) 1 !important;box-shadow:0 6px 24px var(--rl-shadow);}
.brand{font-size:16px !important;letter-spacing:.2px;}
.brand svg{color:var(--rl-accent);}
.brand .bv{font-size:11px;font-weight:600;opacity:.6;margin-left:6px;align-self:flex-end;padding-bottom:2px;}
.brand .bt{background:var(--rl-grad-text);-webkit-background-clip:text;background-clip:text;color:transparent;font-weight:800;}
.unoff{font-size:10.5px;color:var(--rl-muted);border:1px solid var(--rl-border);border-radius:999px;padding:2px 8px;font-weight:600;}
.card,.panel,.modal,.lib-card,.model-card,.grid-card,section{border-radius:12px !important;}
.card:hover,.model-card:hover,.lib-card:hover{border-color:var(--rl-accent) !important;box-shadow:0 8px 22px var(--rl-shadow),0 0 0 1px var(--rl-accent-glow);}
.btn-primary,.primary-btn,.btn.primary,.search-wrap button{background:var(--rl-grad) !important;color:var(--rl-on-accent) !important;border:0 !important;box-shadow:0 4px 14px var(--rl-accent-glow);}
.btn-primary:hover,.primary-btn:hover,.btn.primary:hover{transform:translateY(-1px);filter:brightness(1.08);}
input:focus,select:focus,textarea:focus,.search:focus-within,.search-wrap:focus-within{box-shadow:0 0 0 3px var(--rl-accent-glow) !important;border-color:var(--rl-accent) !important;}
nav button.on,nav button.active,.cat-tab.on,.cat-tab.active,.tab.on,.tab.active{background:linear-gradient(90deg,var(--rl-accent-soft),transparent) !important;box-shadow:inset 3px 0 0 var(--rl-accent);}
.pill.on,.chip.on,.pill.active{background:var(--rl-grad) !important;color:var(--rl-on-accent) !important;border-color:transparent !important;}
/* ---- 3D RoyaL Lab look: end ---- */

/* ---- Windows contrast themes ----
   The browser swaps every colour for the user's contrast colours. Undo the effects that
   would hide things (gradient text, background-only selection) and mark state with
   system colours, which are kept as written. */
@media (forced-colors:active){
  html,body{background:Canvas !important;}
  .topbar,.top{background:Canvas !important;border-image:none !important;border-bottom:1px solid CanvasText !important;box-shadow:none;}
  .brand .bt{background:none;-webkit-background-clip:border-box;background-clip:border-box;color:CanvasText;}
  .btn-primary,.primary-btn,.btn.primary,.search-wrap button{background:ButtonFace !important;color:ButtonText !important;border:2px solid ButtonText !important;box-shadow:none;}
  button:disabled,.btn:disabled{color:GrayText !important;border-color:GrayText !important;}
  /* Only controls (buttons, links, list rows, tabs...): pages and panels shown with .on/.active stay
     normal. Add class rl-sel to any other element whose selected state should show.
     :root lifts these above the look rules (.chip.on etc.). forced-color-adjust:none stops the
     browser drawing a Canvas box behind the HighlightText; every colour set here is a system one. */
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]){forced-color-adjust:none;background:Highlight !important;color:HighlightText !important;border-color:Highlight !important;box-shadow:none !important;}
  .sel{outline:3px solid Highlight !important;outline-offset:-1px;border-color:Highlight !important;box-shadow:none !important;}
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]) *:not(input,select,textarea,option){forced-color-adjust:none;color:HighlightText !important;}
  :root :is(button,a,li,label,option,summary,[role="tab"],[role="option"],.rl-sel,.chip,.pill,.trow,.cfs-row,.cat-btn,.tag-chip,.prof-item,.lib-row,.file-opt):is(.on,.active,[aria-selected="true"],[aria-pressed="true"]) :is(input,select,textarea){forced-color-adjust:auto;}
  /* Colour data (filament swatches, colour pickers) keeps its real colour. Give such elements
     class "sw" or "swatch" (or a data-colour attribute). */
  .sw,.swatch,[data-colour]{forced-color-adjust:none;border:1px solid CanvasText !important;}
  .card:hover,.model-card:hover,.lib-card:hover{border-color:Highlight !important;box-shadow:none;}
  input:focus,select:focus,textarea:focus,.search:focus-within,.search-wrap:focus-within,:focus-visible{outline:2px solid Highlight !important;outline-offset:1px;box-shadow:none !important;}
  ::-webkit-scrollbar-thumb{background:CanvasText}
}
/* ==== 3D RoyaL Lab theme: end ==== */
</style>
</head>
<body>
<div class="app">
  <div class="topbar">
    <div class="brand"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 10.2l3 1.7v3.4l-3 1.7-3-1.7v-3.4z"/></svg><span class="bt">Model Library</span><span class="bv">v__VERSION__</span></div>
    <div class="search"><span style="color:var(--muted)">&#128269;</span><input id="search" placeholder="Search file and folder names&hellip;" autocomplete="off"></div>
    <div class="chips" id="chips"></div>
    <select class="sel" id="sort" title="Sort">
      <option value="name">Name</option>
      <option value="newest">Newest file</option>
      <option value="oldest">Oldest file</option>
      <option value="added">Recently found</option>
      <option value="largest">Largest</option>
      <option value="smallest">Smallest</option>
      <option value="folder">Folder</option>
      <option value="loaded">Recently loaded</option>
    </select>
    <div class="spacer"></div>
    <button class="btn primary" id="loadSel" disabled>Add selected to plate</button>
    <span id="rlMoreBox" class="rl-more-short"></span>
    <span id="rlLangBox"></span>
    <button class="icon-btn" id="openSettings" title="Settings">&#9881; Settings</button>
  </div>
  <div class="status" id="status"><span class="cur" id="statusText">Loading&hellip;</span></div>
  <div class="workspace" id="workspace">
    <aside class="sidebar">
      <div class="side-title">Library</div>
      <button class="nav on" data-view="all"><span>&#128230;</span>All models<span class="n" id="nAll">0</span></button>
      <button class="nav" data-view="favorites"><span>&#9733;</span>Favorites<span class="n" id="nFav">0</span></button>
      <button class="nav" data-view="recent"><span>&#128337;</span>Recently loaded<span class="n" id="nRecent">0</span></button>
      <button class="nav" data-view="selected"><span>&#10003;</span>Selected<span class="n" id="nSel">0</span></button>
      <div class="side-title">Folders</div>
      <div class="tree" id="tree"></div>
    </aside>
    <main class="content" id="content">
      <div class="content-head">
        <h2 id="title">All models</h2>
        <span class="sub" id="count"></span>
        <label class="chk" id="recWrap" style="display:none"><input type="checkbox" id="recursive" checked> Include subfolders</label>
        <div class="spacer"></div>
        <button class="btn" id="clearSel" style="display:none">Clear selection</button>
      </div>
      <div class="grid" id="grid"></div>
      <div class="empty" id="empty" style="display:none"></div>
      <div class="more" id="more"></div>
    </main>
  </div>
  <div id="welcome" class="content" style="display:none"></div>
</div>

<div class="modal-bg" id="modalBg">
  <div class="modal">
    <h2>Library settings</h2>
    <div class="field">
      <label class="t">What to scan</label>
      <label class="radio"><input type="radio" name="mode" value="folders"><span>Only the folders I choose</span></label>
      <label class="radio"><input type="radio" name="mode" value="pc"><span>Whole PC <span class="small" id="driveList"></span></span></label>
    </div>
    <div class="field" id="rootsField">
      <label class="t">Folders</label>
      <div class="roots" id="rootList"></div>
      <div class="row"><input class="inp" id="rootInput" placeholder="Paste a folder path, e.g. D:\3D Prints"><button class="btn" id="rootAdd">Add</button><button class="btn" id="rootBrowse">Browse&hellip;</button></div>
    </div>
    <div class="field">
      <label class="t">Skip folders named (one per line)</label>
      <textarea class="inp" id="excludes" spellcheck="false"></textarea>
      <div class="small">A plain name skips that folder wherever it is. A full path skips only that folder.</div>
    </div>
    <div class="field">
      <label class="radio"><input type="checkbox" id="scanZips"><span>Look inside .zip files (downloads from Printables, Thingiverse&hellip;)</span></label>
      <label class="radio"><input type="checkbox" id="skipHidden"><span>Skip hidden and system folders</span></label>
      <label class="radio"><input type="checkbox" id="skipPrograms"><span>Skip program folders (any folder with .dll files, e.g. installed slicers and games)</span></label>
      <div class="row" style="margin-top:8px"><span>STEP previews for files up to</span><select class="inp" id="stepMax" style="flex:0 0 auto;width:auto"><option value="40">40 MB</option><option value="100">100 MB</option><option value="250">250 MB</option><option value="0">any size</option></select><span>(big ones take a while)</span></div>
      <div class="row" style="margin-top:8px"><span>Check for new files every</span><input class="inp" id="autoMin" type="number" min="0" max="1440" style="flex:0 0 72px;width:72px"><span>minutes while OrcaSlicer is open (0 = off)</span></div>
    </div>
    <div class="small" id="storageInfo"></div>
    <div class="mfoot">
      <button class="btn danger" id="clearDb">Clear library</button>
      <div class="spacer"></div>
      <button class="btn" id="fullScan">Full rescan</button>
      <button class="btn" id="closeSettings">Cancel</button>
      <button class="btn primary" id="saveSettings">Save</button>
    </div>
  </div>
</div>
<div class="toast" id="toast"></div>

<script>
// ==== 3D RoyaL Lab languages: start (copied from _shared/i18n_block.js by _shared/apply_i18n.py; keep identical) ====
// The page is written in English. RL_I18N.pt is the plugin's Portuguese (Brazil) table (PT_BR in the Python
// file): English line -> Portuguese line, "{name}" marks a part that changes. Text is translated as it
// appears on the page, so the page's own code and the plugin keep working in English. Inside elements with
// translate="no" (names, files, codes) nothing is translated. An element with data-i18n="key" gets
// RL_I18N.html[key] whole (paragraphs with links or code inside).
// The Language box (id rlLangBox) shows Auto / English / Português; the plugin saves the choice.
const RL_I18N = __RL_I18N__;
let LANG = /^pt/i.test(navigator.language || "") ? "pt" : "en";
const RL_FIELD = /\{(\w+)\}/g;
const RL_SKIP = "script,style,textarea,code,pre,[translate=no],.notranslate,[contenteditable]";
const RL_ATTRS = ["title", "placeholder", "alt", "aria-label", "label"];
let rlPatterns = null;

function rlEsc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

function rlGetPatterns() {
    if (rlPatterns) return rlPatterns;
    const found = [];
    for (const en in RL_I18N.pt) {
        if (en.indexOf("{") < 0 || !/\{\w+\}/.test(en)) continue;
        let src = "", pos = 0; const names = [];
        en.replace(RL_FIELD, (m, name, at) => {
            src += rlEsc(en.slice(pos, at));
            src += names.includes(name) ? "\\k<" + name + ">" : "(?<" + name + ">[\\s\\S]+?)";
            if (!names.includes(name)) names.push(name);
            pos = at + m.length;
            return m;
        });
        src += rlEsc(en.slice(pos));
        found.push([en.replace(RL_FIELD, "").length, new RegExp("^" + src + "$"), RL_I18N.pt[en], names]);
    }
    found.sort((a, b) => b[0] - a[0]);
    rlPatterns = found.map(f => f.slice(1));
    return rlPatterns;
}

function rlTr(text, depth) {
    depth = depth || 0;
    const core = text.trim();
    if (!core) return text;
    const lead = text.slice(0, text.length - text.trimStart().length);
    const trail = text.slice(text.trimEnd().length);
    if (Object.prototype.hasOwnProperty.call(RL_I18N.pt, core)) return lead + RL_I18N.pt[core] + trail;
    for (const [rx, pt, names] of rlGetPatterns()) {
        const m = rx.exec(core);
        if (m) {
            let out = pt;
            for (const name of names) {
                const part = m.groups[name];
                out = out.split("{" + name + "}").join(depth < 2 ? rlTr(part, depth + 1) : part);
            }
            return lead + out + trail;
        }
    }
    if (depth < 2) {
        const bits = core.split(/(?<=[.!?])\s+/);
        if (bits.length > 1) {
            const done = bits.map(b => rlTr(b, depth + 1));
            if (done.some((d, i) => d !== bits[i])) return lead + done.join(" ") + trail;
        }
    }
    return text;
}

// T("English") -> the text in the language in use. L("Found {n}", {n: 3}) fills in the parts too.
function T(s) { return (LANG === "pt" && typeof s === "string") ? rlTr(s) : s; }
function L(s, vars) {
    let t = T(s);
    if (vars) for (const k in vars) t = t.split("{" + k + "}").join(String(vars[k]));
    return t;
}

const rlText = new WeakMap();   // text node -> {en, out}
const rlAttr = new WeakMap();   // element -> {attr: {en, out}}
const rlHtml = new WeakMap();   // data-i18n element -> {en, out}

function rlSkipped(el) { return !el || !!el.closest(RL_SKIP); }

function rlDoText(n) {
    if (rlSkipped(n.parentElement) || n.parentElement.closest("[data-i18n]")) return;
    const cur = n.nodeValue, rec = rlText.get(n);
    if (!rec && LANG === "en") return;
    const en = (rec && cur === rec.out) ? rec.en : cur;
    const out = LANG === "pt" ? rlTr(en) : en;
    rlText.set(n, {en, out});
    if (out === cur) return;
    // An <option> without a value uses its text as the value: keep the English one for the page's code.
    const opt = n.parentElement;
    if (opt.tagName === "OPTION" && !opt.hasAttribute("value")) opt.setAttribute("value", opt.text.trim());
    n.nodeValue = out;
}

function rlDoAttrs(el) {
    // a text box's own hint (placeholder, title) is translated, its contents are not
    if (el.tagName === "TEXTAREA" ? rlSkipped(el.parentElement) || el.matches("[translate=no],.notranslate")
                                  : rlSkipped(el)) return;
    let recs = rlAttr.get(el);
    for (const a of RL_ATTRS) {
        if (a === "label" && el.tagName !== "OPTGROUP" && el.tagName !== "OPTION") continue;
        const cur = el.getAttribute(a);
        if (cur === null || cur === "") continue;
        const rec = recs && recs[a];
        if (!rec && LANG === "en") continue;
        const en = (rec && cur === rec.out) ? rec.en : cur;
        const out = LANG === "pt" ? rlTr(en) : en;
        if (!recs) { recs = {}; rlAttr.set(el, recs); }
        recs[a] = {en, out};
        if (out !== cur) el.setAttribute(a, out);
    }
}

function rlDoHtml(el) {
    const key = el.getAttribute("data-i18n"), cur = el.innerHTML, rec = rlHtml.get(el);
    if (!rec && LANG === "en") return;
    const en = (rec && cur === rec.out) ? rec.en : cur;
    const out = (LANG === "pt" && RL_I18N.html[key]) ? RL_I18N.html[key] : en;
    rlHtml.set(el, {en, out});
    if (out !== cur) el.innerHTML = out;
}

function rlWalk(root) {
    if (!root) return;
    if (root.nodeType === 3) { rlDoText(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
        if (root.hasAttribute("data-i18n")) rlDoHtml(root);
        rlDoAttrs(root);
    }
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
        if (n.nodeType === 3) rlDoText(n);
        else {
            if (n.hasAttribute("data-i18n")) rlDoHtml(n);
            rlDoAttrs(n);
        }
    }
}

function rlApply(lang) {
    LANG = lang === "pt" ? "pt" : "en";
    document.documentElement.lang = LANG === "pt" ? "pt-BR" : "en";
    rlWalk(document.body);
}

new MutationObserver(list => {
    for (const m of list) {
        if (m.type === "characterData") rlDoText(m.target);
        else if (m.type === "attributes") rlDoAttrs(m.target);
        else m.addedNodes.forEach(rlWalk);
    }
}).observe(document.documentElement, {subtree: true, childList: true, characterData: true,
                                       attributes: true, attributeFilter: RL_ATTRS});

// Browser pop-ups from the page's own code.
(function () {
    const a = window.alert, c = window.confirm, p = window.prompt;
    window.alert = m => a.call(window, T(String(m)));
    window.confirm = m => c.call(window, T(String(m)));
    window.prompt = (m, d) => p.call(window, T(String(m)), d);
})();

function rlLangBox() {
    const box = document.getElementById("rlLangBox");
    if (!box || box.firstChild) return;
    box.innerHTML = '<select id="RL_LANG" translate="no" title="Language / Idioma" '
        + 'style="width:auto;flex:none;padding:3px 6px;font-size:12px;margin:0;">'
        + '<option value="auto">🌐 Auto</option><option value="en">English</option>'
        + '<option value="pt">Português</option></select>';
    document.getElementById("RL_LANG").onchange = e => orca.postMessage(
        {rl_i18n: "set_language", language: e.target.value, lang_hint: navigator.language || ""});
}

// Call first thing in the page's orca.onMessage: true means the message was the language block's.
function rlI18nMessage(msg) {
    if (!msg || msg.type !== "rl_language") return false;
    const sel = document.getElementById("RL_LANG");
    if (sel) sel.value = msg.setting || "auto";
    if ((msg.lang === "pt" ? "pt" : "en") !== LANG) rlApply(msg.lang);
    return true;
}

function rlStart() {
    rlLangBox();
    rlApply(LANG);
    orca.postMessage({rl_i18n: "hello", lang_hint: navigator.language || ""});
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", rlStart);
else setTimeout(rlStart, 0);
// ==== 3D RoyaL Lab languages: end ====

"use strict";
const $ = id => document.getElementById(id);
function el(tag, cls, text){ const e=document.createElement(tag); if(cls) e.className=cls; if(text!=null) e.textContent=text; return e; }
function send(o){ try{ orca.postMessage(o); }catch(e){ console.error(e); } }
function fmtBytes(n){ if(n==null) return ""; const u=["B","KB","MB","GB"]; let i=0; while(n>=1024&&i<u.length-1){n/=1024;i++;} return (i?n.toFixed(n<10?1:0):n)+" "+u[i]; }
function fmtNum(n){ return (n||0).toLocaleString(); }
function ago(t){ if(!t) return "never"; const s=Date.now()/1000-t; if(s<60) return "just now"; if(s<3600) return `${Math.floor(s/60)} min ago`; if(s<86400) return `${Math.floor(s/3600)} h ago`; return `${Math.floor(s/86400)} d ago`; }
function lsGet(k,d){ try{ const v=localStorage.getItem(k); return v==null?d:JSON.parse(v); }catch(e){ return d; } }
function lsSet(k,v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} }

const EXT_FILTERS = [["All",[]],["STL",[".stl"]],["3MF",[".3mf"]],["OBJ",[".obj"]],["STEP",[".step",".stp"]],["Other",[".amf",".ply"]]];
const S = {
  sep:"\\", state:null, settings:{}, treeRoots:[], folders:[], counts:{},
  q:{view:"all", folder:null, search:"", exts:[], sort:lsGet("lml.sort","name"), recursive:true},
  items:[], total:0, req:0, loading:false, done:false,
  selected:new Set(), byId:new Map(), thumbs:new Map(), expanded:new Set(lsGet("lml.expanded",[])),
  scanning:false, lastLive:0
};

/* ---------- toast ---------- */
let toastT=0;
function toast(text, err){ const t=$("toast"); t.textContent=text; t.className="toast show"+(err?" err":""); clearTimeout(toastT); toastT=setTimeout(()=>t.className="toast"+(err?" err":""), err?6000:3200); }

/* ---------- filters ---------- */
function renderChips(){
  const box=$("chips"); box.textContent="";
  for(const [label,exts] of EXT_FILTERS){
    const on = JSON.stringify(exts)===JSON.stringify(S.q.exts);
    const b=el("button","chip"+(on?" on":""),label);
    b.onclick=()=>{ S.q.exts=exts; renderChips(); runQuery(); };
    box.append(b);
  }
}
let searchT=0;
$("search").addEventListener("input", e=>{ clearTimeout(searchT); searchT=setTimeout(()=>{ S.q.search=e.target.value.trim(); runQuery(); }, 220); });
$("sort").value=S.q.sort;
$("sort").onchange=e=>{ S.q.sort=e.target.value; lsSet("lml.sort",S.q.sort); runQuery(); };
$("recursive").onchange=e=>{ S.q.recursive=e.target.checked; runQuery(); };
document.querySelectorAll(".nav").forEach(b=>b.onclick=()=>{ S.q.view=b.dataset.view; S.q.folder=null; if(S.q.view==="recent") { S.q.sort="loaded"; $("sort").value="loaded"; } updateNav(); runQuery(); });

function updateNav(){
  document.querySelectorAll(".nav").forEach(b=>b.classList.toggle("on", !S.q.folder && b.dataset.view===S.q.view));
  document.querySelectorAll(".trow").forEach(r=>r.classList.toggle("on", r.dataset.path===S.q.folder));
  $("recWrap").style.display = S.q.folder ? "" : "none";
  let title = {all:"All models", favorites:"Favorites", recent:"Recently loaded", selected:"Selected"}[S.q.view];
  if(S.q.folder) title = S.q.folder;
  $("title").textContent = title; $("title").title = title;
}

/* ---------- folder tree ---------- */
function buildTree(){
  const sep=S.sep, roots=S.treeRoots.slice().sort((a,b)=>b.length-a.length);
  const nodes=new Map();
  const mk=(path,label)=>{ let n=nodes.get(path); if(!n){ n={path,label,own:0,total:0,kids:new Map(),zip:/\.zip$/i.test(label)}; nodes.set(path,n);} return n; };
  const tops=S.treeRoots.map(r=>mk(r,r));
  for(const [folder,count] of S.folders){
    const root=roots.find(r=>folder===r || folder.startsWith(r.endsWith(sep)?r:r+sep));
    if(!root) continue;
    let node=mk(root,root), path=root;
    const rest=folder.slice(root.length).split(sep).filter(Boolean);
    for(const seg of rest){
      path = path.endsWith(sep) ? path+seg : path+sep+seg;
      let k=node.kids.get(seg); if(!k){ k=mk(path,seg); node.kids.set(seg,k); }
      node=k;
    }
    node.own+=count;
  }
  const tot=n=>{ n.total=n.own; for(const k of n.kids.values()) n.total+=tot(k); return n.total; };
  tops.forEach(tot);
  return tops;
}
function renderTree(){
  const box=$("tree"); box.textContent="";
  const tops=buildTree();
  if(!tops.length){ box.append(el("div","small","No folders yet. Open Settings to add some.")); box.firstChild.style.padding="4px 10px"; return; }
  const ul=el("ul"); tops.forEach(n=>ul.append(treeNode(n,true))); box.append(ul);
  updateNav();
}
function treeNode(n, top){
  const li=el("li");
  const row=el("div","trow"); row.dataset.path=n.path; row.title=n.path;
  const kids=[...n.kids.values()].filter(k=>k.total>0).sort((a,b)=>a.label.localeCompare(b.label,undefined,{numeric:true,sensitivity:"base"}));
  const open=S.expanded.has(n.path) || (top && !lsGet("lml.collapsed."+n.path,false) && S.expanded.size===0);
  const caret=el("button","caret"+(kids.length?"":" leaf")+(open&&kids.length?" open":""));
  caret.title = kids.length ? "Expand / collapse" : "";
  const label=el("span","tlabel"); if(n.zip){ label.append(el("span","zip-ico","\u25A3 ")); } label.append(document.createTextNode(n.label));
  row.append(caret,label,el("span","tcount",fmtNum(n.total)));
  li.append(row);
  let sub=null;
  const draw=()=>{ if(sub) return; sub=el("ul"); kids.forEach(k=>sub.append(treeNode(k,false))); li.append(sub); };
  if(open && kids.length) draw();
  caret.onclick=e=>{ e.stopPropagation(); if(!kids.length) return;
    if(sub){ sub.remove(); sub=null; S.expanded.delete(n.path); caret.classList.remove("open"); if(top) lsSet("lml.collapsed."+n.path,true); }
    else { S.expanded.add(n.path); draw(); caret.classList.add("open"); if(top) lsSet("lml.collapsed."+n.path,false); }
    lsSet("lml.expanded",[...S.expanded].slice(-300)); updateNav(); };
  row.onclick=()=>{ S.q.folder=n.path; S.q.view="all"; updateNav(); runQuery(); };
  return li;
}

/* ---------- results grid ---------- */
function runQuery(append){
  if(!append){ S.items=[]; S.done=false; }
  S.req++; S.loading=true;
  send({action:"query", req:S.req, q:Object.assign({}, S.q, {offset: append?S.items.length:0, limit:120, ids: S.q.view==="selected" ? [...S.selected] : undefined})});
}
function onResults(m){
  if(m.req!==S.req) return;
  S.loading=false; S.total=m.total;
  const grid=$("grid");
  if(m.offset===0){ grid.textContent=""; S.items=[]; S.byId.clear(); $("content").scrollTop=0; }
  for(const it of m.items){ S.items.push(it); S.byId.set(it.id,it); grid.append(card(it)); }
  S.done = S.items.length>=S.total;
  $("count").textContent = fmtNum(S.total)+" model"+(S.total===1?"":"s");
  const empty=$("empty");
  if(!S.total){ empty.style.display=""; empty.textContent = S.scanning ? "Scanning\u2026 models will appear here as they are found." : (S.q.search||S.q.exts.length ? "No models match your search or filter." : (S.q.view==="favorites" ? "No favorites yet. Click the \u2605 on a model to add it." : (S.q.view==="recent" ? "Nothing loaded yet." : S.q.view==="selected" ? "Nothing selected. Tick models to collect them here." : "No models found here."))); }
  else empty.style.display="none";
  setTimeout(checkMore, 50);
}
function card(it){
  const c=el("div","card"+(S.selected.has(it.id)?" sel":"")); c.dataset.id=it.id;
  const th=el("div","thumb");
  th.append(el("div","ph",it.ext.slice(1).toUpperCase()));
  const img=el("img"); img.alt=""; th.append(img);
  const ck=el("button","ck",S.selected.has(it.id)?"\u2713":""); ck.title="Select";
  ck.onclick=e=>{ e.stopPropagation(); toggleSel(it.id, c); };
  const star=el("button","star"+(it.favorite?" on":""),"\u2605"); star.title="Favorite";
  star.onclick=e=>{ e.stopPropagation(); send({action:"favorite", id:it.id, value:!it.favorite}); };
  const badges=el("div","badges"); badges.append(el("span","badge",it.ext.slice(1).toUpperCase()));
  if(it.archive) badges.append(el("span","badge zip","ZIP"));
  if(it.cloud) badges.append(el("span","badge cloud","\u2601 Cloud"));
  th.append(ck,star,badges);
  const body=el("div","cbody");
  const name=el("div","cname",it.name); name.title=it.archive ? it.archive+"\n\u2192 "+it.member : it.path;
  const folderName = (it.folder.split(S.sep).filter(Boolean).pop()||it.folder);
  const bits=[fmtBytes(it.size)];
  if(it.dx!=null) bits.push(Math.round(it.dx)+"\u00D7"+Math.round(it.dy)+"\u00D7"+Math.round(it.dz)+" mm");
  const meta=el("div","cmeta",folderName); meta.title=it.folder;
  const meta2=el("div","cmeta",bits.join(" \u00B7 "));
  const act=el("div","cact");
  const load=el("button","btn","Add to plate"); load.onclick=e=>{ e.stopPropagation(); loadIds([it.id]); };
  const rev=el("button","icon-btn","\uD83D\uDCC2"); rev.title="Show in folder"; rev.onclick=e=>{ e.stopPropagation(); send({action:"reveal", id:it.id}); };
  act.append(load,rev);
  body.append(name,meta,meta2,act);
  c.append(th,body);
  c.onclick=e=>toggleSel(it.id,c,e);
  c.ondblclick=()=>loadIds([it.id]);
  const cached=S.thumbs.get(it.id);
  if(cached) setImg(c,cached); else if(it.thumb!==-1) thumbObs.observe(c);
  return c;
}
function toggleSel(id, c){
  if(S.selected.has(id)) S.selected.delete(id); else S.selected.add(id);
  c.classList.toggle("sel", S.selected.has(id));
  c.querySelector(".ck").textContent = S.selected.has(id)?"\u2713":"";
  updateSel();
}
function updateSel(){
  const n=S.selected.size;
  $("loadSel").disabled=!n; $("loadSel").textContent = n ? `Add ${n} to plate` : "Add selected to plate";
  $("clearSel").style.display = n ? "" : "none";
  $("nSel").textContent = fmtNum(n);
  $("grid").classList.toggle("selecting", n>0);
}
$("loadSel").onclick=()=>loadIds([...S.selected]);
$("clearSel").onclick=()=>{ S.selected.clear(); document.querySelectorAll(".card.sel").forEach(c=>{c.classList.remove("sel"); c.querySelector(".ck").textContent="";}); updateSel(); if(S.q.view==="selected") runQuery(); };
document.addEventListener("keydown", e=>{ if(e.key==="Escape" && !$("modalBg").classList.contains("open")) $("clearSel").click(); });
function loadIds(ids){ if(!ids.length) return; toast(`Sending ${ids.length} model(s) to the plate\u2026`); send({action:"load", ids}); }

/* infinite scroll */
const moreObs = new IntersectionObserver(es=>{ if(es.some(e=>e.isIntersecting)) checkMore(); }, {root:$("content"), rootMargin:"600px"});
moreObs.observe($("more"));
function checkMore(){
  if(S.loading||S.done) return;
  const c=$("content"); if(c.scrollTop+c.clientHeight > c.scrollHeight-700) runQuery(true);
}

/* ---------- thumbnails ---------- */
const pend=new Set(); let pendT=0;
const thumbObs = new IntersectionObserver(es=>{
  for(const e of es){ if(!e.isIntersecting) continue; thumbObs.unobserve(e.target); pend.add(+e.target.dataset.id); }
  clearTimeout(pendT); pendT=setTimeout(()=>{ if(pend.size){ send({action:"thumbs", ids:[...pend]}); pend.clear(); } }, 60);
}, {root:$("content"), rootMargin:"250px"});
function cardEl(id){ return document.querySelector(`.card[data-id="${id}"]`); }
function setImg(c,url){ const img=c.querySelector("img"); img.onload=()=>c.querySelector(".thumb").classList.add("has"); img.src=url; }
const meshQ=[]; let meshBusy=false;
function onThumb(m){
  const it=S.byId.get(m.id);
  if(m.none){ if(it) it.thumb=-1; return; }
  if(m.url){ S.thumbs.set(m.id,m.url); const c=cardEl(m.id); if(c) setImg(c,m.url); return; }
  if(m.mesh){ meshQ.push(m); if(it && m.dims){ it.dx=m.dims[0]; it.dy=m.dims[1]; it.dz=m.dims[2]; } pumpMesh(); }
}
function pumpMesh(){
  if(meshBusy||!meshQ.length) return; meshBusy=true;
  setTimeout(()=>{ const m=meshQ.shift();
    try{ const it0=S.byId.get(m.id); const url=renderMesh(m.mesh,m.dims,m.tris,it0&&it0.ext); S.thumbs.set(m.id,url); const c=cardEl(m.id); if(c){ setImg(c,url); const mt=c.querySelectorAll(".cmeta")[1]; const it=S.byId.get(m.id); if(mt&&it) mt.textContent=[fmtBytes(it.size), Math.round(m.dims[0])+"\u00D7"+Math.round(m.dims[1])+"\u00D7"+Math.round(m.dims[2])+" mm"].join(" \u00B7 "); }
      send({action:"thumb_png", id:m.id, png:url}); }
    catch(e){ console.error(e); }
    meshBusy=false; pumpMesh(); }, 0);
}
/* Smooth-shaded isometric render of the sampled triangles, one colour per file type. */
const TYPE_COL={ /* [dark, light] */
  ".stl":[[40,110,105],[100,215,200]], ".step":[[40,80,140],[110,170,240]], ".stp":[[40,80,140],[110,170,240]],
  ".obj":[[130,85,30],[240,180,90]], ".3mf":[[95,60,135],[190,150,240]],
  ".ply":[[120,50,70],[235,130,150]], ".amf":[[80,110,40],[175,215,110]] };
function renderMesh(b64, dims, tris, ext){
  const [C0,C1]=TYPE_COL[ext]||TYPE_COL[".stl"];
  const bin=atob(b64), u8=new Uint8Array(bin.length);
  for(let i=0;i<bin.length;i++) u8[i]=bin.charCodeAt(i);
  const q=new Uint16Array(u8.buffer), n=(q.length/9)|0;
  const W=320,H=240, az=-Math.PI/4, el_=0.55;
  const ca=Math.cos(az), sa=Math.sin(az), ce=Math.cos(el_), se=Math.sin(el_);
  const sx=new Float32Array(n*3), sy=new Float32Array(n*3), dp=new Float32Array(n*3);
  const [dx,dy,dz]=dims;
  let minX=1e30,maxX=-1e30,minY=1e30,maxY=-1e30;
  for(let v=0; v<n*3; v++){
    const x=q[v*3]/65535*dx-dx/2, y=q[v*3+1]/65535*dy-dy/2, z=q[v*3+2]/65535*dz-dz/2;
    const x1=x*ca-y*sa, y1=x*sa+y*ca;
    const px=x1, py=z*ce+y1*se;
    sx[v]=px; sy[v]=py; dp[v]=y1*ce-z*se;
    if(px<minX)minX=px; if(px>maxX)maxX=px; if(py<minY)minY=py; if(py>maxY)maxY=py;
  }
  // Depth buffer at 2x, then scaled down (smooth edges). Each pixel keeps the
  // nearest triangle, so long thin triangles can't paint over closer ones.
  const K=2, W2=W*K, H2=H*K;
  const s=Math.min(W2*0.86/Math.max(maxX-minX,1e-6), H2*0.86/Math.max(maxY-minY,1e-6));
  const ox=W2/2-(minX+maxX)/2*s, oy=H2/2+(minY+maxY)/2*s;
  const big=document.createElement("canvas"); big.width=W2; big.height=H2;
  const bg=big.getContext("2d"), img=bg.createImageData(W2,H2), px=img.data;
  const zb=new Float32Array(W2*H2).fill(1e30);
  const L=[0.35,0.75,-0.55], ll=Math.hypot(...L); L[0]/=ll; L[1]/=ll; L[2]/=ll;
  // Face normals (turned to face the viewer), then per-corner normals averaged
  // over the faces that share that point and bend less than ~40 degrees, so
  // curves look smooth but box edges stay sharp.
  const fn=new Float32Array(n*3), share=new Map();
  for(let t=0;t<n;t++){
    const a=t*3,b=a+1,c=a+2;
    const ux=sx[b]-sx[a], uy=sy[b]-sy[a], uz=dp[b]-dp[a], vx=sx[c]-sx[a], vy=sy[c]-sy[a], vz=dp[c]-dp[a];
    let nx=uy*vz-uz*vy, ny=uz*vx-ux*vz, nz=ux*vy-uy*vx;
    const nl=Math.hypot(nx,ny,nz)||1, sg=nz>0?-1:1; fn[a]=nx/nl*sg; fn[b]=ny/nl*sg; fn[c]=nz/nl*sg;
    for(let k=0;k<3;k++){ const v=a+k, key=q[v*3]+","+q[v*3+1]+","+q[v*3+2];
      let l=share.get(key); if(!l) share.set(key,l=[]); l.push(t); }
  }
  const vl=new Float32Array(n*3);
  for(let t=0;t<n;t++){
    const a=t*3;
    for(let k=0;k<3;k++){ const v=a+k, l=share.get(q[v*3]+","+q[v*3+1]+","+q[v*3+2]);
      let x=0,y=0,z=0;
      for(const o of l){ const d=fn[a]*fn[o*3]+fn[a+1]*fn[o*3+1]+fn[a+2]*fn[o*3+2]; if(d>0.77){ x+=fn[o*3]; y+=fn[o*3+1]; z+=fn[o*3+2]; } }
      const h=Math.hypot(x,y,z)||1; vl[v]=0.28+0.72*Math.abs((x*L[0]+y*L[1]+z*L[2])/h); }
  }
  // a sampled mesh has gaps between the triangles it kept: grow each one a little
  const grow = (tris && tris>n) ? Math.min(2.5, 0.5*Math.sqrt(tris/n)) : 0;
  for(let t=0;t<n;t++){
    const a=t*3,b=a+1,c=a+2;
    const l0=vl[a], l1=vl[b], l2=vl[c];
    let X0=ox+sx[a]*s, Y0=oy-sy[a]*s, X1=ox+sx[b]*s, Y1=oy-sy[b]*s, X2=ox+sx[c]*s, Y2=oy-sy[c]*s;
    if(grow){ const cx=(X0+X1+X2)/3, cy=(Y0+Y1+Y2)/3;
      const gr=(x,y)=>{ const d=Math.hypot(x-cx,y-cy)||1; return [x+(x-cx)/d*grow, y+(y-cy)/d*grow]; };
      [X0,Y0]=gr(X0,Y0); [X1,Y1]=gr(X1,Y1); [X2,Y2]=gr(X2,Y2); }
    const D0=dp[a], D1=dp[b], D2=dp[c];
    const den=(Y1-Y2)*(X0-X2)+(X2-X1)*(Y0-Y2);
    if(Math.abs(den)<1e-9) continue;
    const xa=Math.max(0,Math.floor(Math.min(X0,X1,X2))), xb=Math.min(W2-1,Math.ceil(Math.max(X0,X1,X2)));
    const ya=Math.max(0,Math.floor(Math.min(Y0,Y1,Y2))), yb=Math.min(H2-1,Math.ceil(Math.max(Y0,Y1,Y2)));
    for(let y=ya;y<=yb;y++){
      const fy=y+0.5;
      for(let x=xa;x<=xb;x++){
        const fx=x+0.5;
        const w0=((Y1-Y2)*(fx-X2)+(X2-X1)*(fy-Y2))/den;
        const w1=((Y2-Y0)*(fx-X2)+(X0-X2)*(fy-Y2))/den;
        const w2=1-w0-w1;
        if(w0<0||w1<0||w2<0) continue;
        const z=w0*D0+w1*D1+w2*D2, i=y*W2+x;
        if(z<zb[i]){ zb[i]=z; const k=i*4, lum=w0*l0+w1*l1+w2*l2;
          px[k]=C0[0]+(C1[0]-C0[0])*lum; px[k+1]=C0[1]+(C1[1]-C0[1])*lum; px[k+2]=C0[2]+(C1[2]-C0[2])*lum; px[k+3]=255; }
      }
    }
  }
  bg.putImageData(img,0,0);
  const cv=document.createElement("canvas"); cv.width=W; cv.height=H;
  const g=cv.getContext("2d"); g.imageSmoothingQuality="high"; g.drawImage(big,0,0,W,H);
  return cv.toDataURL("image/png");
}

/* ---------- status ---------- */
function renderStatus(p){
  if(p) S.progress=p; else p=S.progress;
  const st=$("status"); st.textContent="";
  const s=S.settings||{};
  const tp=S.tp;
  if(tp && tp.left>0){
    const total=tp.left+tp.done, w=el("div","tprog"); w.title="Previews are made one at a time and kept, so this only happens once per file.";
    const bar=el("div","tbar"), fill=el("div","tfill"); fill.style.width=Math.round(100*tp.done/Math.max(1,total))+"%"; bar.append(fill);
    w.append(bar, el("span",null,`Making previews: ${fmtNum(tp.done)} of ${fmtNum(total)}`)); st.append(w);
  }
  if(S.scanning && p){
    st.append(el("div","spin"));
    const label = p.full ? "Full scan" : (p.reason==="auto"||p.reason==="open" ? "Checking for new files" : "Scanning");
    const txt=el("span","cur",`${label}\u2026 ${fmtNum(p.dirs)} folders, ${fmtNum(p.files)} models`);
    if(p.current) txt.append(` \u2014 ${p.current}`);   // its own piece, so the line above translates whole
    txt.title=p.current||""; st.append(txt);
    const b=el("button","btn","Cancel"); b.onclick=()=>send({action:"cancel_scan"}); st.append(b);
  } else {
    const last=s.last_scan_stats;
    // each piece is its own text, so each translates whole
    const t=el("span","cur",`${fmtNum(S.counts.total)} models indexed \u00B7 updated ${ago(s.last_scan_end)}`);
    if(last && last.cancelled) t.append(" (last scan was cancelled)");
    if(last && last.offline && last.offline.length) t.append(` \u00B7 offline: ${last.offline.join(", ")}`);
    st.append(t);
    if(last && last.needs_restart && last.needs_restart.length){
      const w=el("span","cur",`\u21BB Restart OrcaSlicer once to scan ${last.needs_restart.join(", ")}. When it starts, it asks one question to let the plugin read that folder: click Allow, then Refresh.`);
      w.style.color="var(--warn)"; st.append(w);
    }
    if(last && last.denied){
      const few = last.denied <= 3;
      const w=el("span","cur", few
        ? `\u26A0 OrcaSlicer blocked ${fmtNum(last.denied)} folder(s) (hover to see which). Orca always protects some paths; their models are skipped.`
        : `\u26A0 OrcaSlicer protects ${fmtNum(last.denied)} system folders (hover to see some). They hold no models, so they're skipped and won't be tried again.`);
      w.style.color="var(--warn)"; w.title=(last.denied_paths||[]).join("\n"); st.append(w);
    }
    const r=el("button","btn","Refresh"); r.title="Look for new, moved and deleted files"; r.onclick=()=>send({action:"scan", full:false}); st.append(r);
  }
}
function renderCounts(){
  $("nAll").textContent=fmtNum(S.counts.total); $("nFav").textContent=fmtNum(S.counts.favorites); $("nRecent").textContent=fmtNum(S.counts.recent);
}

/* ---------- welcome / first run ---------- */
function needsWelcome(){
  const st=S.state; if(!st) return false;
  return st.settings.mode!=="pc" && !st.roots.length && !S.counts.total && !S.scanning;
}
function renderWelcome(){
  const show=needsWelcome();
  $("workspace").style.display = show?"none":"";
  $("welcome").style.display = show?"":"none";
  if(!show) return;
  const w=$("welcome"); w.textContent="";
  const box=el("div","welcome");
  box.append(el("h1",null,"All your 3D models in one place"), el("p",null,"Choose where to look. Models are grouped by the folders they are saved in, and one click puts them on the plate."));
  const cards=el("div","wcards");
  const c1=el("div","wcard"); c1.append(el("h3",null,"\uD83D\uDCC1 Choose folders"), el("p",null,"Fastest. Pick the folders where you keep your models. You can add more later."));
  const r=el("div","row"); const inp=el("input","inp"); inp.placeholder="Paste a folder path";
  const add=el("button","btn","Add"); add.onclick=()=>{ if(inp.value.trim()) send({action:"add_root", path:inp.value.trim()}); };
  inp.onkeydown=e=>{ if(e.key==="Enter") add.click(); };
  const br=el("button","btn primary","Browse\u2026"); br.onclick=()=>send({action:"browse_root"});
  r.append(inp,add,br); c1.append(r);
  const c2=el("div","wcard"); const drives=(S.state.drives||[]).join("  ");
  c2.append(el("h3",null,"\uD83D\uDCBB Scan whole PC"), el("p",null,`Finds everything on ${drives||"your drives"}, skipping Windows, program and game folders.`));
  const sc=el("button","btn primary","Scan whole PC"); sc.onclick=()=>send({action:"set_settings", settings:{mode:"pc"}, scan:true});
  c2.append(sc);
  cards.append(c1,c2); box.append(cards);
  box.append(el("div","note","The first scan can take a while, from a few seconds for one folder to 10\u201330 minutes for a whole PC. You can browse while it runs. After that, refreshes only look at folders that changed, so they take seconds."));
  w.append(box);
}

/* ---------- settings modal ---------- */
function openSettings(){
  const s=S.settings;
  document.querySelectorAll('input[name=mode]').forEach(r=>r.checked = r.value===s.mode);
  $("driveList").textContent = "(" + (S.state.drives||[]).join(", ") + ")";
  $("excludes").value=(s.excludes||[]).join("\n");
  $("scanZips").checked=!!s.scan_zips; $("skipHidden").checked=!!s.skip_hidden; $("skipPrograms").checked=s.skip_programs!==false;
  $("autoMin").value=s.auto_refresh_min; $("stepMax").value=String(s.step_max_mb ?? 40);
  $("storageInfo").textContent = "Index and thumbnails are stored in: " + S.state.storage + "   \u00B7   v" + S.state.version;
  renderRoots(); syncMode();
  $("clearDb").textContent="Clear library"; $("clearDb").dataset.arm="";
  $("modalBg").classList.add("open");
}
function syncMode(){ const pc=document.querySelector('input[name=mode]:checked')?.value==="pc"; $("rootsField").style.opacity = pc?0.45:1; }
document.querySelectorAll('input[name=mode]').forEach(r=>r.onchange=syncMode);
function renderRoots(){
  const box=$("rootList"); box.textContent="";
  const roots=S.state.roots||[];
  if(!roots.length){ const r=el("div","rootrow"); r.append(el("span","small","No folders added yet.")); box.append(r); }
  for(const r of roots){
    const row=el("div","rootrow"); const sp=el("span",null,r.path); sp.title=r.path;
    const meta=el("span","small",r.last_scan?("scanned "+ago(r.last_scan)):"not scanned yet"); meta.style.flex="0 0 auto";
    const rm=el("button","icon-btn","Remove"); rm.onclick=()=>send({action:"remove_root", path:r.path});
    row.append(sp,meta,rm); box.append(row);
  }
}
$("openSettings").onclick=openSettings;
$("closeSettings").onclick=()=>$("modalBg").classList.remove("open");
$("modalBg").onclick=e=>{ if(e.target===$("modalBg")) $("modalBg").classList.remove("open"); };
$("rootAdd").onclick=()=>{ const v=$("rootInput").value.trim(); if(v){ send({action:"add_root", path:v}); $("rootInput").value=""; } };
$("rootInput").onkeydown=e=>{ if(e.key==="Enter") $("rootAdd").click(); };
$("rootBrowse").onclick=()=>send({action:"browse_root"});
function collectSettings(){
  return { mode: document.querySelector('input[name=mode]:checked')?.value||"folders",
    excludes: $("excludes").value.split(/\r?\n/), scan_zips: $("scanZips").checked,
    skip_hidden: $("skipHidden").checked, skip_programs: $("skipPrograms").checked, auto_refresh_min: +$("autoMin").value||0, step_max_mb: +$("stepMax").value };
}
$("saveSettings").onclick=()=>{ const s=collectSettings(); const changed = s.mode!==S.settings.mode;
  send({action:"set_settings", settings:s, scan:changed}); $("modalBg").classList.remove("open"); toast(changed?"Saved. Scanning\u2026":"Settings saved."); };
$("fullScan").onclick=()=>{ send({action:"set_settings", settings:collectSettings()}); send({action:"scan", full:true}); $("modalBg").classList.remove("open"); };
$("clearDb").onclick=()=>{ const b=$("clearDb"); if(!b.dataset.arm){ b.dataset.arm="1"; b.textContent="Click again to clear"; return; }
  send({action:"clear"}); $("modalBg").classList.remove("open"); };

/* ---------- messages from Python ---------- */
function applyState(st){
  S.state=st; S.sep=st.sep||S.sep; S.settings=st.settings; S.counts=st.counts||S.counts; S.scanning=st.scanning;
  if(st.tree_roots) S.treeRoots=st.tree_roots;
  renderCounts(); renderStatus(st.progress); renderWelcome();
  if($("modalBg").classList.contains("open")) renderRoots();
}
orca.onMessage(msg=>{
  if(rlI18nMessage(msg)) return;
  if(!msg||!msg.type) return;
  switch(msg.type){
    case "state": { const first=!S.state; applyState(msg); if(first) runQuery(); break; }
    case "tree": S.treeRoots=msg.roots; S.folders=msg.folders; S.counts=msg.counts; renderCounts(); renderTree(); renderStatus(); renderWelcome(); break;
    case "results": onResults(msg); break;
    case "thumb": onThumb(msg); break;
    case "thumb_progress": S.tp=msg; renderStatus(); break;
    case "favorite": { const it=S.byId.get(msg.id); if(it) it.favorite=msg.value?1:0; const c=cardEl(msg.id); if(c) c.querySelector(".star").classList.toggle("on",msg.value); S.counts=msg.counts; renderCounts(); break; }
    case "loaded": S.counts=msg.counts; renderCounts(); break;
    case "toast": toast(msg.text, msg.error); break;
    case "scan_started": S.scanning=true; renderStatus(msg.progress); renderWelcome(); break;
    case "scan_progress":
      S.scanning=true; renderStatus(msg.progress);
      if(Date.now()-S.lastLive>4000){ S.lastLive=Date.now(); send({action:"get_tree"}); if($("content").scrollTop<200) runQuery(); }
      break;
    case "scan_done": {
      S.scanning=false; const p=msg.progress||{};
      send({action:"ready_state"}); send({action:"get_tree"}); runQuery();
      if(p.reason==="manual"||p.reason==="root_added"||p.full) toast(p.cancelled ? "Scan cancelled. What was found so far is kept." : `Scan finished: ${fmtNum(p.files)} models in ${p.elapsed}s.`);
      break; }
  }
});

renderChips(); updateNav(); updateSel();
send({action:"ready"});
</script>
<script>
// ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
// The button in <span id="rlMoreBox">. The page sends only a plugin id; the plugin's Python opens its page.
(function () {
    const LIST = [
        ["56485060-8704-482c-bc19-b7a6ab3368df", "Cloud Uploader for Creality", "Send sliced G-code to Creality Cloud and start the print.", "Envie o G-code fatiado para a Creality Cloud e inicie a impressão."],
        ["58125aac-0db4-4f11-891a-692891cb2708", "Model Browser for Creality Cloud", "Search Creality Cloud and put models on your plate.", "Pesquise na Creality Cloud e coloque modelos na placa."],
        ["52f6c3bb-a15e-40a9-9d78-bc07eaa9778f", "Profile Bridge for Creality Print", "Bring your Creality Print profiles into OrcaSlicer.", "Traga seus perfis do Creality Print para o OrcaSlicer."],
        ["5e8d3425-234e-488e-8a09-c62d048597db", "Dynamic Flow Temp", "Nozzle temperature that follows your flow.", "Temperatura do bico que acompanha o fluxo."],
        ["55759785-848b-4abe-8942-3d4d456f3f01", "MagForge", "Find magnet holes, match magnets and add the pauses.", "Encontre furos para ímãs, escolha os ímãs e adicione as pausas."],
        ["58199527-b821-47ba-abe8-401b34c98155", "Orca Mega Debugger", "Tools for people who write OrcaSlicer plugins.", "Ferramentas para quem cria plugins do OrcaSlicer."],
        ["56775fdc-ead0-45b8-84ab-c7bf9d11f8e8", "Listing Exporter", "Write your model listing from the sliced plate.", "Escreva o anúncio do modelo a partir da placa fatiada."],
        ["5f958c86-6a2e-4998-b31f-57b3d1ced411", "Creality Cloud Workbench", "All your Creality Cloud printers in one tab.", "Todas as suas impressoras da Creality Cloud em uma aba."],
        ["5601bbc9-04cb-4a22-84bc-4c0c2a5bd0ce", "Holiday Pop-ups", "A small greeting on your country’s holidays.", "Uma pequena saudação nos feriados do seu país."]
    ];
    const box = document.getElementById("rlMoreBox");
    if (!box) return;
    const pt = () => /^pt/i.test(document.documentElement.lang || "");
    const make = (tag, cls, text) => {
        const e = document.createElement(tag);
        e.className = cls;
        if (text) e.textContent = text;
        return e;
    };
    const style = make("style", "");
    style.textContent = `
html #rlMoreBox button.rl-more-open{flex:none;width:auto;margin:0;padding:3px 8px;border:1px solid transparent !important;border-radius:8px;background:transparent !important;color:var(--rl-muted) !important;font:600 12px/1.4 var(--rl-font);white-space:nowrap;cursor:pointer;box-shadow:none}
html #rlMoreBox button.rl-more-open:hover{color:var(--rl-fg) !important;border-color:var(--rl-border) !important;filter:none}
html #rlMoreBox.rl-more-icon .rl-more-word{display:none}
@media (max-width:1500px){html #rlMoreBox.rl-more-short .rl-more-word{display:none}}
html .rl-more-bg{position:fixed;inset:0;z-index:99999;display:flex;align-items:center;justify-content:center;background:var(--rl-overlay)}
html .rl-more-win{box-sizing:border-box;width:min(520px,94vw);max-height:88vh;overflow:auto;padding:16px;border:1px solid var(--rl-border-strong);border-radius:12px;background:var(--rl-panel);color:var(--rl-fg);font:13px/1.4 var(--rl-font);text-align:left}
html .rl-more-head{display:flex;align-items:center;gap:8px;margin:0 0 4px;font-size:15px;font-weight:700}
html .rl-more-note{margin:0 0 10px;color:var(--rl-muted);font-size:12px}
html .rl-more-win button{box-sizing:border-box;flex:none;margin:0;border:1px solid var(--rl-border);border-radius:8px;background:var(--rl-card);color:var(--rl-fg);font:13px/1.4 var(--rl-font);cursor:pointer;box-shadow:none}
html .rl-more-win button:hover{border-color:var(--rl-accent);filter:none}
html .rl-more-win button.rl-more-x{margin-left:auto;padding:2px 9px}
html .rl-more-win button.rl-more-item{display:block;width:100%;margin-top:6px;padding:8px 11px;text-align:left;white-space:normal}
html .rl-more-item b{display:block;color:var(--rl-accent-text)}
html .rl-more-item span{color:var(--rl-muted);font-size:12px}`;
    document.head.append(style);
    const open = make("button", "rl-more-open");
    open.type = "button";
    let bg = null;
    const close = () => { if (bg) { bg.remove(); bg = null; open.focus(); } };
    const show = () => {
        close();
        const p = pt();
        bg = make("div", "rl-more-bg");
        const win = make("div", "rl-more-win"), head = make("div", "rl-more-head");
        const x = make("button", "rl-more-x", "✕");
        bg.setAttribute("translate", "no");
        win.setAttribute("role", "dialog");
        win.setAttribute("aria-modal", "true");
        win.setAttribute("aria-label", p ? "Mais plugins" : "More plugins");
        x.type = "button";
        x.setAttribute("aria-label", p ? "Fechar" : "Close");
        x.onclick = close;
        head.append(make("span", "", p ? "🧩 Mais plugins de JaCaL" : "🧩 More plugins by JaCaL"), x);
        win.append(head, make("p", "rl-more-note", p ? "Gratuitos na Orca Cloud. Abrem no seu navegador."
                                                      : "Free on Orca Cloud. They open in your web browser."));
        for (const [id, name, en, br] of LIST) {
            const b = make("button", "rl-more-item");
            b.type = "button";
            b.append(make("b", "", name), make("span", "", p ? br : en));
            b.onclick = () => orca.postMessage({rl_more: id});
            win.append(b);
        }
        bg.append(win);
        bg.onclick = e => { if (e.target === bg) close(); };
        document.body.append(bg);
        x.focus();
    };
    open.onclick = show;
    document.addEventListener("keydown", e => { if (bg && e.key === "Escape") { e.stopPropagation(); close(); } }, true);
    const label = () => {
        const word = pt() ? "Mais plugins" : "More plugins";
        open.replaceChildren("🧩", make("span", "rl-more-word", " " + word));
        open.title = word + (pt() ? ": outros plugins gratuitos de JaCaL" : ": other free plugins by JaCaL");
        open.setAttribute("aria-label", word);
        if (bg) show();
    };
    box.setAttribute("translate", "no");
    box.append(open);
    label();
    new MutationObserver(label).observe(document.documentElement, {attributes: true, attributeFilter: ["lang"]});
})();
// ==== 3D RoyaL Lab more plugins: end ====
</script>
</body>
</html>
"""


# ------------------------------------------------------------------
# OrcaSlicer plugin capability
# ------------------------------------------------------------------

if orca is not None:
    class LocalModelLibraryPage(orca.pages.PagesPluginCapabilityBase):
        def get_name(self):
            return "Model Library"

        def get_icon(self):
            try:
                icon = storage_dir() / "local_model_library_tab_v2.svg"
                if not icon.exists() or icon.read_bytes() != TAB_ICON_SVG.encode("utf-8"):
                    icon.write_bytes(TAB_ICON_SVG.encode("utf-8"))
                return str(icon)
            except OSError:
                return "menu_obj_cube"

        def has_config_ui(self):
            return False

        def get_ui(self):
            return i18n_page(PAGE_HTML.replace("__VERSION__", VERSION))

        def on_message(self, data):
            if more_plugins_on_message(data):
                return
            if isinstance(data, dict) and i18n_on_message(self, data):
                return
            App.get().handle(self, data)

        def on_unload(self):
            if App._instance is not None:
                App._instance.shutdown()

    @orca.plugin
    class LocalModelLibraryPlugin(orca.base):
        def register_capabilities(self):
            # Orca checks file access per exact path, and a granted folder does not
            # cover its sub-folders ("*" is stored literally, not as a wildcard), so
            # scanning needs the user to switch on Full access in the plugin's
            # Permissions tab. The page explains this when a scan gets blocked.
            # The plugin itself only ever writes inside its own plugin_data folder.
            perms = {"threading": True}
            try:  # no folders are created before the user grants access
                perms["fs_readwrite"] = [str(storage_dir(create=False))]
            except Exception:
                pass
            # Each library folder plus "<folder>\\*", which Orca treats as the
            # folder and everything below it. Orca shows these few lines in one
            # approval when it starts, instead of a prompt per folder. Orca
            # only accepts this while the plugin loads, so a folder added
            # later needs one OrcaSlicer restart (the tab says so).
            try:
                roots = library_roots()
                if roots:
                    perms["fs_read"] = [x for r in roots for x in (r, _star(r))]
                    _DECLARED_ROOTS.update(os.path.normcase(os.path.abspath(r)) for r in roots)
                _log(f"declaring {len(roots)} library folder(s): {roots}")
            except Exception as exc:
                _log(f"reading library folders failed: {exc!r}")
            if os.name == "nt":
                perms["process"] = [_explorer_exe()]
            elif sys.platform == "darwin":
                perms["process"] = ["/usr/bin/open"]
            else:
                perms["process"] = ["xdg-open", "dbus-send"]
            orca.request_permissions(**perms)
            orca.register_capability(LocalModelLibraryPage)
