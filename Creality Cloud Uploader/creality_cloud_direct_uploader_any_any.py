# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Cloud Uploader for Creality"
# description = "Upload sliced G-code to Creality Cloud and start prints on your Creality printers without leaving OrcaSlicer. Unofficial, not affiliated with Creality."
# author = "JaCaL"
# version = "1.10.1"
# ///
"""Cloud Uploader for Creality for OrcaSlicer (v1.10.1).

Signs in to Creality Cloud, finds your bound printers, names files from slicer
metadata, uploads the finished (post-processed) G-code and starts the print.

Plugin type: Pages tab + slicing pipeline. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import base64
import email.utils
import gzip
import hashlib
import hmac
import http.cookiejar
import http.server
import json
import os
from pathlib import Path
import platform
import re
import socketserver
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser

import orca


def log(text: str) -> None:
    """One line in Orca's log/python_*.log. Orca only keeps stderr there: plain print() lines never arrived,
    so nobody could send us the cloud's replies (found 2026-12-19)."""
    try:
        print(text, file=sys.stderr, flush=True)
    except Exception:
        pass


def orca_notify(level: str, text: str) -> None:
    """Show an Orca pop-up (plater notification). level: "regular", "warning" or "error".
    Older Orca builds without push_notification just get a line in the log, never an error."""
    name = {"error": "ErrorNotificationLevel", "warning": "WarningNotificationLevel"}.get(
        level, "RegularNotificationLevel")
    text = tr(text)
    try:
        ui = orca.host.ui
        lv = getattr(getattr(ui, "NotificationLevel", None), name, None) or getattr(ui, name, None)
        if lv is None:
            raise AttributeError(name)
        ui.push_notification(lv, text)
    except Exception as exc:
        log(f"[Cloud Uploader] {level}: {text} (no Orca pop-up: {exc})")


def _printer_label(presets_json: str, device_id: str, default: str = "Printer") -> str:
    """The name the user gave this printer in the tab (e.g. "Chris"), else the default."""
    try:
        for label, dev in (json.loads(presets_json or "{}") or {}).items():
            if str(dev) == device_id and str(label).strip():
                return str(label).strip()
    except Exception:
        pass
    return default


# ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
RL_MORE_URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"
RL_MORE_IDS = (
    "58125aac-0db4-4f11-891a-692891cb2708",
    "52f6c3bb-a15e-40a9-9d78-bc07eaa9778f",
    "547349b5-7598-40ba-80dc-bc7ed65e0aad",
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


# ---------------------------------------------------------
# LANGUAGES (1.9.0)
# English is written in the code. Portuguese (Brazil) is the table below: every message for the tab
# goes through tr_message() on its way out (see CrealityCloudUploaderPage.on_message), and Orca
# pop-ups through tr(). The upload code and the log stay in English, so nothing else changes.
# "{name}" in a line stands for a part that changes (a file name, a number, an error from the cloud).
# ---------------------------------------------------------
LANGUAGES = ("auto", "en", "pt")
UI_LANG = "en"  # the language in use now: "en" or "pt"

PT_BR = [
    # Signing in
    ("Signed in as {who}!", "Conectado como {who}!"),
    (" + synced {n} printer(s)", " + {n} impressora(s) sincronizada(s)"),
    ("Session verified for {who}!", "Sessão verificada para {who}!"),
    ("Signed out of Creality Cloud.", "Você saiu da Creality Cloud."),
    ("Enter both email and password.", "Digite o e-mail e a senha."),
    ("Network permission declined: {x}", "Permissão de rede negada: {x}"),
    ("Permission declined: {x}", "Permissão negada: {x}"),
    ("Browser sign-in failed: {x}", "Falha ao entrar pelo navegador: {x}"),
    ("Sign in failed: {x}", "Falha ao entrar: {x}"),
    ("{x} Use the email & password boxes instead.", "{x} Use os campos de e-mail e senha."),
    ("Browser sign-in cancelled.", "Login pelo navegador cancelado."),
    ("Browser sign-in timed out. Click the button to try again.",
     "O login pelo navegador demorou demais. Clique no botão para tentar de novo."),
    ("Couldn't open a local sign-in port ({x}).", "Não foi possível abrir uma porta local para o login ({x})."),
    ("Login succeeded but no UID/token was returned.", "O login deu certo, mas nenhum UID/token foi devolvido."),
    ("Login rejected (code {c})", "Login recusado (código {c})"),
    ("Creality rejected the sign-in (code {c})", "A Creality recusou o login (código {c})"),
    ("Creality didn't return a login token.", "A Creality não devolveu um token de login."),
    ("Could not verify Creality Cloud session after OAuth.",
     "Não foi possível verificar a sessão da Creality Cloud depois do login."),
    ("Missing UID or Token — sign in above first.", "Falta o UID ou o token — entre na conta acima primeiro."),
    ("Not signed in — sign in to Creality Cloud above first.",
     "Você não está conectado — entre na Creality Cloud acima primeiro."),
    # Printers and CFS
    ("Sign in to Creality Cloud first to auto-fetch printers.",
     "Entre na Creality Cloud primeiro para buscar as impressoras."),
    ("The printer didn't report any CFS filaments (is the CFS connected and loaded?).",
     "A impressora não informou nenhum filamento no CFS (o CFS está conectado e carregado?)."),
    ("Couldn't read the CFS: {x}", "Não foi possível ler o CFS: {x}"),
    ("Printer not found in your Creality Cloud account.", "Impressora não encontrada na sua conta da Creality Cloud."),
    # Settings
    ("Configuration saved!", "Configurações salvas!"),
    # Plate list
    ("Plate {n} · ", "Placa {n} · "),
    (" more · ", " outros · "),
    ("· sliced ", "· fatiado às "),
    (" · post-processed", " · pós-processado"),
    (" · exported", " · exportado"),
    # Uploading
    ("An upload is already running. Wait for it to finish, or cancel it.",
     "Já há um envio em andamento. Espere terminar ou cancele."),
    ("The chosen plate's G-code is gone (it may have been re-sliced). Press Refresh and pick it again.",
     "O G-code da placa escolhida não existe mais (talvez tenha sido fatiado de novo). "
     "Clique em Atualizar G-code e escolha de novo."),
    ("No active temp G-code found. Please slice a model first.",
     "Nenhum G-code fatiado encontrado. Fatie um modelo primeiro."),
    ("Running active post-processing plugins...", "Executando os plugins de pós-processamento ativos..."),
    ("Compressing & Uploading '{f}' to Creality Cloud...", "Compactando e enviando '{f}' para a Creality Cloud..."),
    ("Creality Cloud wants a short break between uploads. Trying again...",
     "A Creality Cloud pede uma pausa curta entre envios. Tentando de novo..."),
    ("Creality Cloud is limiting how often files can be saved, and still said no after 2 minutes.",
     "A Creality Cloud está limitando a frequência de envios e continuou recusando depois de 2 minutos."),
    ("The file wasn't saved and nothing was sent to the printer.",
     "O arquivo não foi salvo e nada foi enviado para a impressora."),
    ("Wait a few minutes, then press the button once.", "Espere alguns minutos e clique no botão uma vez só."),
    ("Cloud library commit succeeded, but did not return a gcodeId.",
     "O arquivo foi salvo na nuvem, mas a Creality Cloud não devolveu um gcodeId."),
    ("Alibaba OSS PUT failed (HTTP {c}): {x}", "O envio para o Alibaba OSS falhou (HTTP {c}): {x}"),
    ("Incomplete OSS bucket info returned: {x}", "A Creality Cloud devolveu dados incompletos do OSS: {x}"),
    ("Incomplete STS token response: {x}", "A Creality Cloud devolveu um token STS incompleto: {x}"),
    # Creality Cloud's file check
    ("Creality Cloud is checking the file...", "A Creality Cloud está verificando o arquivo..."),
    (" (state {s})", " (estado {s})"),
    (" This can take a few minutes when Creality Cloud is busy.",
     " Isso pode levar alguns minutos quando a Creality Cloud está ocupada."),
    ("Nothing was sent to the printer. ", "Nada foi enviado para a impressora. "),
    ("Creality Cloud still hadn't finished checking the file after 10 minutes.",
     "A Creality Cloud ainda não tinha terminado de verificar o arquivo depois de 10 minutos."),
    ("The file is saved in your Creality Cloud account, so you can start it later from the Creality app or "
     "website, or press the button again to retry.",
     "O arquivo está salvo na sua conta da Creality Cloud, então você pode iniciá-lo depois pelo app ou pelo "
     "site da Creality, ou clicar no botão de novo para tentar outra vez."),
    ("Creality Cloud says it checked the file (state {s}) but didn't give a download link for the printer.",
     "A Creality Cloud diz que verificou o arquivo (estado {s}), mas não deu um link de download para a impressora."),
    ("The file is saved in your Creality Cloud account.", "O arquivo está salvo na sua conta da Creality Cloud."),
    ("Creality Cloud didn't accept the file (check state {s}).",
     "A Creality Cloud não aceitou o arquivo (estado da verificação {s})."),
    ("Please send this message to the plugin author, along with the printer profile you sliced with.",
     "Envie esta mensagem para o autor do plugin, junto com o perfil de impressora que você usou para fatiar."),
    # Printing
    ("Dispatching print command to target printer...", "Enviando o comando de impressão para a impressora..."),
    ("Asking the printer to calibrate before printing...", "Pedindo para a impressora calibrar antes de imprimir..."),
    ("Getting the printer ready...", "Preparando a impressora..."),
    ("Printer is downloading the file (no print)... {p}%",
     "A impressora está baixando o arquivo (sem imprimir)... {p}%"),
    ("Printer is downloading the file... {p}%", "A impressora está baixando o arquivo... {p}%"),
    ("Printer is reading the file...", "A impressora está lendo o arquivo..."),
    ("Sending the print again...", "Enviando a impressão de novo..."),
    ("Sending the print...", "Enviando a impressão..."),
    ("Print sent. Waiting for the printer to start...", "Impressão enviada. Esperando a impressora começar..."),
    ("The printer hasn't started. Waiting for Creality Cloud to finish checking the file, then sending again...",
     "A impressora não começou. Esperando a Creality Cloud terminar de verificar o arquivo para enviar de novo..."),
    ("(Calibrate was not sent: printer not found in your account.)",
     "(A calibração não foi enviada: impressora não encontrada na sua conta.)"),
    ("(Calibrate was not sent: {x})", "(A calibração não foi enviada: {x})"),
    ("(Timelapse not set: printer not found.)", "(Timelapse não ativado: impressora não encontrada.)"),
    ("(This printer has no timelapse option.)", "(Esta impressora não tem a opção de timelapse.)"),
    ("(Timelapse not set: {x})", "(Timelapse não ativado: {x})"),
    ("Uploaded to Cloud Library (Printer is currently offline or busy — start from Creality Cloud when ready).",
     "Enviado para a biblioteca da nuvem (a impressora está offline ou ocupada — inicie pela Creality Cloud "
     "quando ela estiver pronta)."),
    ("Success! The printer has started.", "Pronto! A impressora começou."),
    ("Creality Cloud didn't confirm it got the print, and the printer hasn't started. ",
     "A Creality Cloud não confirmou que recebeu a impressão, e a impressora não começou. "),
    ("The print was sent twice, but the printer hasn't reported starting. ",
     "A impressão foi enviada duas vezes, mas a impressora não informou que começou. "),
    ("Check the printer screen. '{f}' is in your Creality Cloud files, so you can start it from the Creality "
     "app if needed.",
     "Confira a tela da impressora. '{f}' está nos seus arquivos da Creality Cloud, então você pode iniciá-lo "
     "pelo app da Creality se precisar."),
    ("The print was sent, but the plugin couldn't confirm it started (the printer was busy or its status "
     "couldn't be read). Check the printer before sending it again.",
     "A impressão foi enviada, mas o plugin não conseguiu confirmar que ela começou (a impressora estava "
     "ocupada ou não foi possível ler o status). Confira a impressora antes de enviar de novo."),
    ("The print was already sent, so check the printer's screen: it may still start. It won't be sent again.",
     "A impressão já foi enviada, então confira a tela da impressora: ela ainda pode começar. "
     "Ela não será enviada de novo."),
    # Send to Printer (don't print) and Save to Cloud
    ("Sending the file to the printer (no print)...", "Enviando o arquivo para a impressora (sem imprimir)..."),
    ("Sent! '{f}' is in the printer's files. Nothing was started.",
     "Enviado! '{f}' está nos arquivos da impressora. Nada foi iniciado."),
    ("The printer didn't confirm it got '{f}'. It's saved in your Creality Cloud files, so you can print it "
     "from there. Check the printer is online (CrealityBridge printers need the latest bridge).",
     "A impressora não confirmou que recebeu '{f}'. Ele está salvo nos seus arquivos da Creality Cloud, então "
     "você pode imprimi-lo de lá. Confira se a impressora está online (impressoras com CrealityBridge precisam "
     "da versão mais recente do bridge)."),
    ("Upload Complete! '{f}' saved to Cloud Library.", "Envio concluído! '{f}' foi salvo na biblioteca da nuvem."),
    # Cancel
    ("Cancelling...", "Cancelando..."),
    ("Stopped waiting. ", "Parou de esperar. "),
    ("Cancelled. Nothing will print. The printer may still finish downloading '{f}' into its files, and it's in "
     "your Creality Cloud files.",
     "Cancelado. Nada será impresso. A impressora ainda pode terminar de baixar '{f}' para os arquivos dela, "
     "e ele está nos seus arquivos da Creality Cloud."),
    ("Cancelled before anything reached the printer. '{f}' is in your Creality Cloud files; delete it there if "
     "you don't want it.",
     "Cancelado antes de chegar qualquer coisa na impressora. '{f}' está nos seus arquivos da Creality Cloud; "
     "apague lá se não quiser."),
    ("Cancelled. Nothing was uploaded.", "Cancelado. Nada foi enviado."),
    # Orca pop-ups
    ("{p}: print sent twice, but it hasn't started. Check the printer ({f})",
     "{p}: impressão enviada duas vezes, mas não começou. Confira a impressora ({f})"),
    ("{p}: print sent, but it hasn't started. Check the printer ({f})",
     "{p}: impressão enviada, mas não começou. Confira a impressora ({f})"),
    ("{p}: print sent, but the plugin couldn't confirm it started. Check the printer ({f})",
     "{p}: impressão enviada, mas o plugin não conseguiu confirmar que começou. Confira a impressora ({f})"),
    ("{p}: print started ({f})", "{p}: impressão iniciada ({f})"),
    ("{p}: file sent, not started ({f})", "{p}: arquivo enviado, não iniciado ({f})"),
    ("{p}: didn't confirm it got the file. It's in your Creality Cloud files ({f})",
     "{p}: não confirmou que recebeu o arquivo. Ele está nos seus arquivos da Creality Cloud ({f})"),
    ("Cloud Uploader: {p} didn't take the print. {w}", "Cloud Uploader: {p} não aceitou a impressão. {w}"),
    ("Cloud Uploader: sending to {p} failed. {e}", "Cloud Uploader: o envio para {p} falhou. {e}"),
    # The page the browser shows after signing in
    ("Signed in to Creality Cloud", "Conectado à Creality Cloud"),
    ("You can close this tab and go back to OrcaSlicer.", "Você pode fechar esta aba e voltar para o OrcaSlicer."),
    ("Sign-in didn't finish", "O login não terminou"),
    ("Go back to OrcaSlicer and try again.", "Volte para o OrcaSlicer e tente de novo."),
    # Add to Workbench queue (1.10.0)
    ("Queued! '{f}' is number {n} in {p}'s queue. Start it from Creality Cloud Workbench when the bed is clear.",
     "Na fila! '{f}' é o número {n} na fila de {p}. Inicie pelo Creality Cloud Workbench quando a mesa estiver livre."),
    ("'{f}' is in your Creality Cloud files, but it couldn't go in the queue: {x}",
     "'{f}' está nos seus arquivos da Creality Cloud, mas não pôde entrar na fila: {x}"),
    ("That can't go in the queue.", "Isso não pode entrar na fila."),
    ("The queue is full ({n} prints).", "A fila está cheia ({n} impressões)."),
    ("Another plugin is saving the print queue. Try again in a moment.",
     "Outro plugin está salvando a fila de impressão. Tente de novo em instantes."),
]

_TR_FIELD = re.compile(r"\{(\w+)\}")
_TR_RULES: dict[str, list] = {}


def _tr_rules(lang: str) -> list:
    """The table as regex rules, longest English first, so a whole sentence wins over a piece of it."""
    if lang not in _TR_RULES:
        rules = []
        for en, out in (PT_BR if lang == "pt" else []):
            parts, pos = [], 0
            for m in _TR_FIELD.finditer(en):
                parts.append(re.escape(en[pos:m.start()]))
                # A part at the very end takes the rest of the text; anywhere else, as little as it can.
                parts.append(f"(?P<{m.group(1)}>.+)" if m.end() == len(en) else f"(?P<{m.group(1)}>.+?)")
                pos = m.end()
            parts.append(re.escape(en[pos:]))
            repl = _TR_FIELD.sub(lambda m: f"\\g<{m.group(1)}>", out.replace("\\", "\\\\"))
            rules.append((len(_TR_FIELD.sub("", en)), re.compile("".join(parts), re.S), repl))
        rules.sort(key=lambda r: -r[0])
        _TR_RULES[lang] = [(rx, repl) for _, rx, repl in rules]
    return _TR_RULES[lang]


def tr(text, lang: str | None = None):
    """Text in the chosen language. English (and anything not in the table) comes back unchanged."""
    lang = lang or UI_LANG
    if lang == "en" or not isinstance(text, str) or not text:
        return text
    try:
        for rx, repl in _tr_rules(lang):
            text = rx.sub(repl, text)
    except Exception:
        pass
    return text


_TR_KEYS = ("headline", "error", "text", "timer", "suffix", "reason")


def tr_message(msg, lang: str | None = None):
    """A message for the tab, with its words translated. Data (names, paths, slots) is left alone."""
    lang = lang or UI_LANG
    if lang == "en" or not isinstance(msg, dict):
        return msg
    out = dict(msg)
    for k in _TR_KEYS:
        if isinstance(out.get(k), str):
            out[k] = tr(out[k], lang)
    if isinstance(out.get("plates"), list):
        out["plates"] = [dict(p, label=tr(p.get("label"), lang)) if isinstance(p, dict) else p
                         for p in out["plates"]]
    return out


def _lang_of(name: str) -> str:
    """'pt_BR', 'pt-PT', 'Portuguese_Brazil' -> 'pt'; any other language -> 'en'; nothing usable -> ''."""
    name = str(name or "").strip().lower()
    if not name or name in ("c", "posix") or name.startswith("c."):
        return ""
    return "pt" if name.startswith(("pt", "portuguese", "portugu")) else "en"


_DETECTED: dict[str, str] = {}


def detect_language(hint: str = "") -> str:
    """OrcaSlicer's own language if the host tells us, else the tab's (the system's) language, else the
    system locale. Only Portuguese has a translation, so everything else is English."""
    if hint in _DETECTED:
        return _DETECTED[hint]
    found = ""
    try:
        info = orca.host.app_info()
        for key in ("language", "lang", "locale", "ui_language"):
            val = info.get(key) if isinstance(info, dict) else getattr(info, key, None)
            if val:
                found = _lang_of(val)
                break
    except Exception:
        pass
    if not found:
        found = _lang_of(hint)
    if not found:
        try:
            import locale
            found = _lang_of(locale.getlocale()[0] or "")
        except Exception:
            pass
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        if not found:
            found = _lang_of(os.environ.get(var, ""))
    _DETECTED[hint] = found or "en"
    return _DETECTED[hint]


def _set_ui_lang(lang: str) -> None:
    global UI_LANG
    UI_LANG = "pt" if lang == "pt" else "en"


def resolve_language(setting: str, hint: str = "") -> str:
    """The Language setting (Auto / English / Português) -> "en" or "pt"."""
    setting = str(setting or "auto")
    return setting if setting in ("en", "pt") else detect_language(hint)


# ---------------------------------------------------------
# 1. THE TEMP G-CODE SCRAPER & FOOTER CONFIG PARSER
# ---------------------------------------------------------
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

BASE_URL = "https://www.crealitycloud.com"


TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><path d="M320 640h384c96 0 168-68 168-154 0-76-56-138-130-150-24-112-122-194-242-194-112 0-206 72-238 174-82 14-144 84-144 170 0 86 68 154 202 154z" fill="none" stroke="#3b82f6" stroke-width="62" stroke-linejoin="round"/><path d="M512 880V400" stroke="#1a1d21" stroke-width="161.20000000000002" stroke-linecap="round"/><path d="M512 880V380M412 480l100-100 100 100" fill="none" stroke="#93c5fd" stroke-width="68.2" stroke-linecap="round" stroke-linejoin="round"/></svg>"""

DEFAULT_ALLOWED_HOSTS = [
    "https://www.crealitycloud.com",
    "https://id.creality.com",
    "https://file2-creality.oss-accelerate.aliyuncs.com",
    "https://internal-creality-usa.oss-accelerate.aliyuncs.com",
    "https://internal-creality.oss-accelerate.aliyuncs.com",
    "https://creality-usa.oss-accelerate.aliyuncs.com",
    "https://file2-cdn.creality.com",
    "https://pic2-cdn.creality.com",
]


def _scoped_temp_roots() -> list[str]:
    """OrcaSlicer's sliced-plate folder and everything inside it, as declared at load."""
    base = os.path.normpath(os.path.join(tempfile.gettempdir(), "orcaslicer_model"))
    return [base, base + os.sep + "*"]


SESSION_LOOKBACK_DAYS = 31


def find_session_gcodes() -> list[str]:
    base = os.path.join(tempfile.gettempdir(), "orcaslicer_model")

    # Each Orca window has its own session folder named "HH_MM_SS#<process id>#N". With several
    # Orca windows open, use this window's folder so another window's plates don't show up.
    own_ids = set()
    for fn in (os.getpid, getattr(os, "getppid", None)):
        try:
            if fn:
                own_ids.add(str(fn()))
        except Exception:
            pass

    # The day in the path is when Orca made the folder, not when the plate was sliced: a window left open for
    # days keeps writing to its first day's folder. So look back a month for this window's own folders, and
    # only at today and yesterday for anyone else's.
    own, others = [], []
    now = time.localtime(time.time())
    for back in range(SESSION_LOOKBACK_DAYS + 1):
        t = time.localtime(time.mktime((now.tm_year, now.tm_mon, now.tm_mday - back, 12, 0, 0, 0, 0, -1)))
        day_folder = os.path.join(base, f"{_DAYS[t.tm_wday]}_{_MONTHS[t.tm_mon - 1]}_{t.tm_mday:02d}")
        try:
            names = os.listdir(day_folder)
        except OSError:
            continue
        for s_name in names:
            s_path = os.path.join(day_folder, s_name)
            parts = s_name.split("#")
            is_own = len(parts) > 1 and parts[1] in own_ids
            if (is_own or back <= 1) and os.path.isdir(s_path):
                (own if is_own else others).append(s_path)

    candidate_session_dirs = own or others
    if not candidate_session_dirs:
        return []
    candidate_session_dirs.sort(key=os.path.getmtime, reverse=True)

    found = []
    for session_dir in candidate_session_dirs:
        # 1. Check for native post-processed files (.pp.gcode or .pp)
        meta = os.path.join(session_dir, "Metadata")
        for search_folder in (meta, session_dir):
            if os.path.exists(search_folder):
                try:
                    for f in os.listdir(search_folder):
                        if (".pp." in f or f.endswith(".pp")) and not f.endswith(".txt"):
                            found.append(os.path.join(search_folder, f))
                except Exception:
                    pass

        # 2. Check for real exported gcode in session root
        try:
            for f in os.listdir(session_dir):
                if f.endswith(".gcode") and not f.startswith(".") and f != "dispatch_processed.gcode":
                    found.append(os.path.join(session_dir, f))
        except Exception:
            pass

        # 3. Check for raw preview cache in Metadata (.gcode)
        if os.path.exists(meta):
            try:
                for f in os.listdir(meta):
                    if f.endswith(".gcode") and ".pp." not in f and not f.endswith(".pp"):
                        found.append(os.path.join(meta, f))
            except Exception:
                pass

        if found:
            break

    return sorted(found, key=os.path.getmtime, reverse=True)


_PLATE_INFO_CACHE: dict = {}
_OBJ_LINE = re.compile(r"^; printing object (.+?) id:\d+ copy \d+\s*$", re.M)
_OBJ_DEFINE = re.compile(r"^EXCLUDE_OBJECT_DEFINE NAME=(\S+?)(?:_id_\d+_copy_\d+)?\s", re.M)


def describe_gcode(path: str) -> dict:
    """Objects, print time and weight of one sliced plate, read from its G-code.
    Orca writes one temp file per plate, so this is how plates are told apart."""
    try:
        st = os.stat(path)
    except OSError:
        return {}
    key = (path, st.st_mtime, st.st_size)
    if key in _PLATE_INFO_CACHE:
        return _PLATE_INFO_CACHE[key]

    info = {"path": path, "objects": [], "time": "", "weight": "", "sliced": st.st_mtime, "slot": None,
            "thumbnail": False}
    # Orca names each plate's temp G-code ".<process id>.<slot>.gcode". The slot is NOT the plate number:
    # slots are handed out in the order plates are first sliced (slice plate 10 first and it gets slot 0).
    # Post-processed copies add to the end (".pp" etc.), so match the start only.
    m = re.match(r"^\.\d+\.(\d+)\.gcode", os.path.basename(path))
    if m:
        info["slot"] = int(m.group(1))
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(2_000_000)
            f.seek(max(0, st.st_size - 16384))
            tail = f.read()
        names = _OBJ_LINE.findall(head) or [n.replace("_", " ") for n in _OBJ_DEFINE.findall(head)]
        seen = []
        for n in names:
            n = n.strip()
            if n and n not in seen:
                seen.append(n)
        info["objects"] = seen
        info["thumbnail"] = "; thumbnail begin" in head or "; thumbnail_PNG begin" in head or "; thumbnail_JPG begin" in head
        t = re.search(r"estimated printing time[^=\n]*=\s*([0-9dhms ]+)", tail)
        if t:
            info["time"] = t.group(1).strip()
        w = re.search(r"total filament used \[g\]\s*=\s*([0-9.]+)", tail)
        if w:
            info["weight"] = f"{float(w.group(1)):.1f} g"
    except Exception:
        pass

    base = os.path.basename(path)
    if ".pp." in base or base.endswith(".pp"):
        info["kind"] = "post-processed"
    elif not base.startswith("."):
        info["kind"] = "exported"
    else:
        info["kind"] = ""
    _PLATE_INFO_CACHE[key] = info
    return info


# Which Orca plate each slice was for, learnt from Orca's slice events (see on_lifecycle_event).
_SLICE_LOG: list = []        # [(start time, plate number 1-based)], oldest first
_SLOT_PLATE: dict = {}       # temp G-code slot -> plate number, once learnt (slots don't change in a session)


def note_slice_started(plate: int) -> None:
    _SLICE_LOG.append((time.time(), plate))
    del _SLICE_LOG[:-200]


def plate_number_for(info: dict) -> int | None:
    """The real Orca plate number for a temp G-code: the last slice that started before the file was written."""
    slot, written = info.get("slot"), info.get("sliced") or 0
    best = None
    for started, plate in _SLICE_LOG:
        if started <= written + 1:
            best = plate
    if best is not None and slot is not None:
        _SLOT_PLATE[slot] = best
    if best is None and slot is not None:
        best = _SLOT_PLATE.get(slot)
    return best


def list_sliced_plates() -> list[dict]:
    """Every sliced plate found, newest first, with a label for the drop-down."""
    plates = []
    for p in find_session_gcodes():
        info = describe_gcode(p)
        if not info:
            continue
        info = {**info, "plate": plate_number_for(info)}
        objs = info["objects"]
        what = ", ".join(objs[:3]) + (f" +{len(objs) - 3} more" if len(objs) > 3 else "") if objs else os.path.basename(p)
        bits = ([f"Plate {info['plate']}"] if info.get("plate") else []) + [what]
        if info["time"]:
            bits.append(info["time"])
        if info["weight"]:
            bits.append(info["weight"])
        bits.append("sliced " + time.strftime("%H:%M", time.localtime(info["sliced"])))
        if info["kind"]:
            bits.append(info["kind"])
        plates.append({**info, "label": " · ".join(bits)})
    # One entry per plate (slot): its newest file. Older copies of the same plate (an earlier slice, a
    # post-processed file from a previous export) are stale and caused the wrong file to be sent.
    newest_of = {}
    for p in plates:
        n = p.get("slot")
        if n is not None and (n not in newest_of or p["sliced"] > newest_of[n]["sliced"]):
            newest_of[n] = p
    plates = [p for p in plates if p.get("slot") is None or newest_of[p["slot"]] is p]
    # Files without a slot (exported by hand) only if newer than every plate slice.
    newest_plate = max((p["sliced"] for p in newest_of.values()), default=0)
    plates = [p for p in plates if p.get("slot") is not None or p["sliced"] > newest_plate]
    # "Slice all" writes every plate within seconds: list them in plate order so Plate 1 isn't
    # buried under the last one sliced. The newest slice still comes first when slices differ.
    newest = max((p["sliced"] for p in plates), default=0)
    batch = [p for p in plates if newest - p["sliced"] < 120 and p.get("slot") is not None]
    if len(batch) > 1:
        rest = [p for p in plates if p not in batch]
        plates = sorted(batch, key=lambda p: (p["plate"] or 999, p["slot"])) + rest
    return plates


_THUMB_RE = re.compile(r"^; thumbnail(?:_PNG)? begin (\d+)x(\d+) \d+\s*$(.*?)^; thumbnail(?:_PNG)? end", re.M | re.S)


def plate_thumbnail(path: str) -> str:
    """The plate's PNG preview from the G-code header, as a data: URL ("" if none)."""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(2_000_000)
    except OSError:
        return ""
    best = None
    for m in _THUMB_RE.finditer(head):
        w = int(m.group(1))
        if best is None or (w <= 320 and w > best[0]) or best[0] > 320 >= w:
            best = (w, m.group(3))
    if not best:
        return ""
    b64 = "".join(line.lstrip(";").strip() for line in best[1].splitlines())
    return "data:image/png;base64," + b64 if b64 else ""


def plates_for_page(plates: list[dict]) -> list[dict]:
    return [{"path": p["path"], "label": p["label"], "sliced": p["sliced"], "plate": p.get("plate"), "slot": p.get("slot"),
             "thumbnail": p.get("thumbnail", True)} for p in plates]


def parse_gcode_config_block(gcode_path: str) -> dict[str, str]:
    """Parse key=value settings from the G-code CONFIG_BLOCK_START..END footer."""
    cfg_map: dict[str, str] = {}
    if not gcode_path or not os.path.exists(gcode_path):
        return cfg_map
    try:
        with open(gcode_path, "r", encoding="utf-8", errors="ignore") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            read_len = min(size, 131072)
            f.seek(max(0, size - read_len))
            tail = f.read(read_len)

        block_match = re.search(
            r";\s*CONFIG_BLOCK_START(.*?);\s*CONFIG_BLOCK_END",
            tail,
            re.DOTALL | re.IGNORECASE,
        )
        target_text = block_match.group(1) if block_match else tail
        for line in target_text.splitlines():
            line = line.strip()
            if not line.startswith(";"):
                continue
            body = line.lstrip(";").strip()
            if "=" in body:
                k, v = body.split("=", 1)
                cfg_map[k.strip()] = v.strip()
    except Exception:
        pass
    return cfg_map


# ---------------------------------------------------------
# 2. CREALITY CLOUD V2, AUTH & ALIBABA OSS HELPERS
# ---------------------------------------------------------
class _ExactHeaderKey(str):
    def capitalize(self):
        return self

    def title(self):
        return self


def ensure_hosts_approved_on_ui_thread(host_urls: list[str]) -> None:
    for host_url in host_urls:
        clean_host = host_url.strip().rstrip("/")
        if clean_host:
            sys.audit("urllib.Request", clean_host, None, {}, "PUT")


def build_cxy_headers(uid: str, token: str, duid: str) -> dict:
    raw_headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "__CXY_APP_ID_": "creality_model",
        "__CXY_APP_VER_": "7.3.28",
        "__CXY_OS_LANG_": "0",
        "__CXY_DUID_": duid,
        "__CXY_OS_VER_": platform.system(),
        "__CXY_PLATFORM_": "14",
        "__CXY_REQUESTID_": str(uuid.uuid4()),
        "__CXY_UID_": str(uid),
        "__CXY_TOKEN_": token,
        "Origin": BASE_URL,
        "Referer": BASE_URL + "/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }
    if uid and token:
        raw_headers["Cookie"] = f"cre-token={token}; model_token={token}; model_user_id={uid}"
    return {_ExactHeaderKey(k): v for k, v in raw_headers.items()}


def cxy_post_json(base_url: str, path: str, payload: dict, uid: str, token: str, duid: str) -> dict:
    url = f"{base_url.rstrip('/')}{path}"
    body = json.dumps(payload).encode("utf-8")
    headers = build_cxy_headers(uid, token, duid)
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8", "replace")
            data = json.loads(text)
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", "ignore")
        raise RuntimeError(f"HTTP {e.code} on {path}: {err_body[:240]}") from e

    if data.get("code") != 0:
        raise RuntimeError(
            f"API Error on {path} -> Code {data.get('code')}: {data.get('msg')} | Full: {json.dumps(data)}"
        )
    return data


def creality_email_login(email: str, password: str, duid: str) -> tuple[str, str]:
    """Authenticate via id.creality.com loginV2 + oauth2/authorize and return (uid, token)."""
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    id_headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "__cxy_app_ch_": "Chrome 157.0.0.0",
        "__cxy_app_id_": "cxy-gen2",
        "__cxy_app_ver_": "0.0.1",
        "__cxy_duid_": duid,
        "__cxy_os_lang_": "0",
        "__cxy_os_ver_": platform.system(),
        "__cxy_platform_": "2",
        "__cxy_requestid_": str(uuid.uuid4()),
        "__cxy_timezone_": "39600",
        "Origin": "https://id.creality.com",
        "Referer": "https://id.creality.com/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }
    req_headers = {_ExactHeaderKey(k): v for k, v in id_headers.items()}
    login_body = json.dumps({"type": 2, "account": email, "password": password}).encode("utf-8")
    req = urllib.request.Request(
        "https://id.creality.com/api/cxy/account/v2/loginV2",
        data=login_body,
        headers=req_headers,
        method="POST",
    )
    try:
        with opener.open(req, timeout=20) as resp:
            login_data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", "ignore")
        raise RuntimeError(f"Login HTTP {exc.code}: {err_body[:200]}") from exc

    if login_data.get("code") not in (0, None):
        raise RuntimeError(login_data.get("msg") or f"Login rejected (code {login_data.get('code')})")

    res_obj = login_data.get("result") or {}
    uid = str(res_obj.get("userId") or res_obj.get("uid") or "")
    id_token = str(res_obj.get("token") or res_obj.get("accessToken") or "")

    for c in cj:
        if c.name == "id-application":
            try:
                app_obj = json.loads(urllib.parse.unquote(c.value))
                uid = uid or str(app_obj.get("userId") or "")
                id_token = id_token or str(app_obj.get("token") or "")
            except Exception:
                pass

    if not uid or not id_token:
        raise RuntimeError("Login succeeded but no UID/token was returned.")

    auth_qs = urllib.parse.urlencode({
        "lang": "en-US",
        "client_id": "f9c302ecc29c59a0a6e921ff39a073ca",
        "app_id": "cxy-gen2",
        "redirect_uri": "https://www.crealitycloud.com/",
        "platform": "-100",
        "back_url": "https://www.crealitycloud.com/oauth",
        "response_type": "code",
        "timestamp": str(int(time.time() * 1000)),
        "uid": str(uuid.uuid4()),
    })
    auth_headers = dict(id_headers)
    auth_headers["__cxy_uid_"] = uid
    auth_headers["__cxy_token_"] = id_token
    auth_headers["__cxy_requestid_"] = str(uuid.uuid4())
    auth_req = urllib.request.Request(
        f"https://id.creality.com/api/cxy/oauth2/authorize?{auth_qs}",
        headers={_ExactHeaderKey(k): v for k, v in auth_headers.items()},
        method="GET",
    )
    oauth_code = ""
    redirect_target = ""
    try:
        with opener.open(auth_req, timeout=20) as resp:
            raw_auth = resp.read().decode("utf-8", "replace")
            try:
                auth_json = json.loads(raw_auth)
                ar = auth_json.get("result") or {}
                oauth_code = str(ar.get("code") or auth_json.get("code") or "")
                redirect_target = str(ar.get("redirectUri") or ar.get("url") or ar.get("redirectUrl") or "")
            except Exception:
                pass
    except Exception:
        pass

    if redirect_target:
        try:
            with opener.open(urllib.request.Request(redirect_target, headers={"User-Agent": id_headers["User-Agent"]}), timeout=20):
                pass
        except Exception:
            pass
    elif oauth_code and oauth_code != "0":
        try:
            cb_url = f"https://www.crealitycloud.com/oauth?code={urllib.parse.quote(oauth_code)}"
            with opener.open(urllib.request.Request(cb_url, headers={"User-Agent": id_headers["User-Agent"]}), timeout=20):
                pass
        except Exception:
            pass

    model_token = ""
    for c in cj:
        if c.name in ("model_token", "cre-token") and c.value:
            model_token = c.value
        elif c.name == "model_user_id" and c.value:
            uid = c.value

    for candidate_token in (model_token, id_token):
        if not candidate_token:
            continue
        try:
            cxy_post_json(BASE_URL, "/api/cxy/v2/common/getOssInfo", {}, uid, candidate_token, duid)
            return uid, candidate_token
        except Exception:
            continue

    raise RuntimeError("Could not verify Creality Cloud session after OAuth.")


# >>> shared: browser_login  (edit _shared/browser_login_block.py, then run: python _shared/build_shared.py)
# ---------------------------------------------------------
# BROWSER SIGN-IN (Google / Apple / Facebook / X / email)
# Shared by the Uploader, Workbench and the Model Browser. Needs tr() (the plugin's translator).
# The system browser opens Creality's own login page. After sign-in Creality
# sends a one-time code to crealitycloud.com/oauth, which forwards it to a tiny
# listener on this PC (127.0.0.1 only). The code is swapped for a token.
# ---------------------------------------------------------

_BL_CLIENT_ID = "f9c302ecc29c59a0a6e921ff39a073ca"
_BL_PORTS = (18765, 18766, 18767, 28765, 38765)
_BL_TIMEOUT_S = 300
_BL_DONE_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Signed in</title>
<style>body{background:#16181c;color:#e6e6e6;font-family:Segoe UI,Arial,sans-serif;display:flex;
align-items:center;justify-content:center;height:100vh;margin:0}.c{text-align:center;background:#1f2329;
border:1px solid #343942;border-radius:12px;padding:32px 40px}h2{margin:0 0 8px;color:%s}p{margin:0;color:#9aa3af}</style>
</head><body><div class="c"><h2>%s</h2><p>%s</p></div></body></html>"""


def browser_login_url(port: int) -> tuple[str, str]:
    back = "https://www.crealitycloud.com/oauth?back_url=" + urllib.parse.quote(
        f"http://localhost:{port}/login", safe="")
    return "https://id.creality.com/?" + urllib.parse.urlencode({
        "lang": "en-US",
        "client_id": _BL_CLIENT_ID,
        "app_id": "cxy-gen2",
        "redirect_uri": back,
        "platform": "-100",
        "back_url": back,
        "response_type": "code",
    }), back


def exchange_browser_code(code: str, redirect_uri: str) -> tuple[str, str]:
    """Swap the one-time code for (uid, token)."""
    body = json.dumps({
        "clientId": _BL_CLIENT_ID,
        "code": code,
        "redirecturi": redirect_uri,
        "redirectUri": redirect_uri,
    }).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "__CXY_PLATFORM_": "6",
        "__CXY_APP_ID_": "creality_model",
        "__CXY_OS_LANG_": "0",
        "__CXY_TIMEZONE_": "0",
        "__CXY_REQUESTID_": str(uuid.uuid4()),
    }
    req = urllib.request.Request(
        "https://www.crealitycloud.com/api/cxy/account/v2/oauthLogin",
        data=body,
        headers={_ExactHeaderKey(k): v for k, v in headers.items()},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    if data.get("code") not in (0, None):
        raise RuntimeError(data.get("msg") or f"Creality rejected the sign-in (code {data.get('code')})")
    res = data.get("result") or {}
    uid = str(res.get("userId") or (res.get("user_info") or {}).get("userId") or "")
    token = str(res.get("token") or res.get("access_token") or "")
    if not uid or not token:
        raise RuntimeError("Creality didn't return a login token.")
    return uid, token


class BrowserLogin:
    """One sign-in attempt: local listener + timeout. Calls on_code(code, redirect_uri)
    or on_error(message) exactly once, from a worker thread."""

    def __init__(self, on_code, on_error):
        self._on_code = on_code
        self._on_error = on_error
        self._server = None
        self._finished = threading.Event()
        self.url = ""
        self.redirect_uri = ""

    def start(self) -> str:
        outer = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path not in ("/login", "/oauth"):
                    self.send_response(404)
                    self.end_headers()
                    return
                code = (urllib.parse.parse_qs(parsed.query).get("code") or [""])[0]
                ok = bool(code) and not outer._finished.is_set()
                page = _BL_DONE_PAGE % (
                    ("#00e676", tr("Signed in to Creality Cloud"), tr("You can close this tab and go back to OrcaSlicer."))
                    if ok else
                    ("#e74c3c", tr("Sign-in didn't finish"), tr("Go back to OrcaSlicer and try again."))
                )
                data = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                if ok:
                    outer._finish(lambda: outer._on_code(code, outer.redirect_uri))

            def log_message(self, *args):
                pass

        last_exc = None
        for port in _BL_PORTS:
            try:
                srv = socketserver.TCPServer(("127.0.0.1", port), _Handler, bind_and_activate=False)
                srv.allow_reuse_address = False
                srv.server_bind()
                srv.server_activate()
                self._server = srv
                self.url, self.redirect_uri = browser_login_url(port)
                break
            except OSError as exc:
                last_exc = exc
                continue
        if self._server is None:
            raise RuntimeError(f"Couldn't open a local sign-in port ({last_exc}).")

        threading.Thread(target=self._serve, daemon=True).start()
        threading.Thread(target=self._watchdog, daemon=True).start()
        return self.url

    def _serve(self):
        try:
            self._server.serve_forever(poll_interval=0.3)
        except Exception:
            pass

    def _watchdog(self):
        if not self._finished.wait(_BL_TIMEOUT_S):
            self._finish(lambda: self._on_error("Browser sign-in timed out. Click the button to try again."))

    def cancel(self):
        self._finish(None)

    def _finish(self, callback):
        if self._finished.is_set():
            return
        self._finished.set()
        srv = self._server
        if srv is not None:
            threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
        if callback is not None:
            threading.Thread(target=callback, daemon=True).start()


def open_in_system_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open_new_tab(url))
    except Exception:
        return False
# <<< shared: browser_login


def fetch_cxy_user_profile(uid: str, token: str, duid: str) -> tuple[str, str]:
    """Fetch Creality Cloud (nickname, avatar_url) using v3/v2 endpoints."""
    if not uid or not token:
        return "", ""
    for path, payload in (
        ("/api/cxy/v3/user/getInfo", {}),
        ("/api/cxy/v2/user/info", {"userId": uid}),
        ("/api/cxy/v2/user/getInfo", {"userId": uid}),
        ("/api/cxy/account/v2/getUserInfo", {}),
    ):
        try:
            res = cxy_post_json(BASE_URL, path, payload, uid, token, duid)
            r = res.get("result") or {}
            u = r.get("userInfo") or r.get("info") or r
            if isinstance(u, dict):
                nick = str(u.get("nickName") or u.get("nickname") or u.get("userName") or u.get("name") or "").strip()
                avatar = str(u.get("avatar") or u.get("avatarUrl") or u.get("headImg") or u.get("headUrl") or "").strip()
                if nick or avatar:
                    return nick, avatar
        except Exception:
            continue
    return "", ""


_CATALOG_MODEL_NAMES = {
    "CR-10 SE", "CR-10 Smart", "CR-10 Smart Pro", "CR-200B Pro", "CR-M4", "CT-400D",
    "Creality Hi", "Ender-3 V3", "Ender-3 V3 KE", "Ender-3 V3 Mega", "Ender-3 V3 Plus",
    "Ender-3 V4", "Ender-5 Max", "HALOT R6", "HALOT-LITE", "HALOT-MAGE PRO",
    "HALOT-MAGE S", "HALOT-MAX", "HALOT-MAX 2023", "HALOT-ONE", "HALOT-ONE PLUS",
    "HALOT-ONE PRO", "HALOT-RAY", "HALOT-SKY", "HALOT-SKY 2022", "HALOT-X1",
    "K1", "K1 Max", "K1 Max 2025_CFS-C", "K1 Max_CFS-C", "K1 SE", "K1 SE_CFS-C",
    "K1C", "K1C 2025_CFS-C", "K1C_CFS-C", "K1_CFS-C", "K2", "K2 Plus", "K2 Pro",
    "K2 SE", "SPARKX i7", "Sermoon D3", "Sermoon D3 Pro", "Sermoon M500",
    "Sermoon V1", "Sermoon V1 Pro", "SpacePi X4S",
}


def _clean_catalog_pollution(presets: dict) -> dict:
    """Remove any of the 47 generic Creality printer catalog entries that polluted presets."""
    cleaned = {}
    for k, v in (presets or {}).items():
        if k in _CATALOG_MODEL_NAMES:
            continue
        cleaned[k] = v
    return cleaned


def fetch_cloud_printers(uid: str, token: str, duid: str) -> dict[str, str]:
    """Auto-discover personal bound printers from Creality Cloud cluster API."""
    discovered: dict[str, str] = {}
    if not uid or not token:
        return discovered

    # Target the exact print cluster controller endpoint captured in network telemetry
    cluster_endpoint = ("/api/rest/print/cluster/ctl/getAvailableDevices", {"page": 1, "pageSize": 10, "includeMatched": True})
    fallback_endpoints = (
        ("/api/rest/print/cluster/deviceList", {"page": 1, "pageSize": 50}),
        ("/api/cxy/v2/device/user/deviceList", {"page": 1, "pageSize": 50, "userId": uid}),
    )

    for path, payload in [cluster_endpoint] + list(fallback_endpoints):
        try:
            res = cxy_post_json(BASE_URL, path, payload, uid, token, duid)
            r = res.get("result") or {}
            raw_list = (
                r.get("list")
                or r.get("deviceList")
                or r.get("records")
                or r.get("items")
                or (r if isinstance(r, list) else [])
            )
            temp_found: dict[str, str] = {}
            found_items: list[tuple[str, str, str]] = []  # (name, device id, model)
            for item in raw_list:
                if not isinstance(item, dict):
                    continue
                # Cluster endpoint uses 'deviceName' for the unique ID and 'aliasName' / 'name' for the friendly name
                dev_id = str(
                    item.get("deviceName")
                    or item.get("boxId")
                    or item.get("deviceId")
                    or ""
                ).strip()
                if not dev_id:
                    continue
                nick = str(
                    item.get("aliasName")
                    or item.get("nickName")
                    or item.get("customName")
                    or item.get("deviceAlias")
                    or item.get("name")
                    or dev_id
                ).strip()
                if nick in _CATALOG_MODEL_NAMES and dev_id == nick:
                    continue
                dtype = item.get("deviceType") if isinstance(item.get("deviceType"), dict) else {}
                model = str(item.get("model") or dtype.get("name") or "").strip()
                found_items.append((nick, dev_id, model))
            # Printers can share a name (e.g. several "Raspberrypi"): keep them all apart.
            counts: dict[str, int] = {}
            for nick, _, _ in found_items:
                counts[nick] = counts.get(nick, 0) + 1
            for nick, dev_id, model in found_items:
                label = f"{nick} ({model})" if counts[nick] > 1 and model and model != nick else nick
                if label in temp_found and temp_found[label] != dev_id:
                    label = f"{label} #{dev_id[-4:]}"
                temp_found[label] = dev_id
            if temp_found:
                discovered.update(temp_found)
                break
        except Exception:
            continue
    return discovered


def request_creality_sts_bundle(base_url: str, uid: str, token: str, duid: str, gz_md5: str) -> dict:
    oss_res = cxy_post_json(base_url, "/api/cxy/v2/common/getOssInfo", {}, uid, token, duid)
    oss_info = oss_res.get("result", {}).get("info", {})
    file_bucket_info = oss_info.get("file", {})

    endpoint = oss_info.get("endpoint", "").strip().replace("https://", "").replace("http://", "").strip("/")
    bucket = file_bucket_info.get("bucket", "").strip()
    prefix_path = file_bucket_info.get("prefixPath", "model").strip("/")
    cdn_host = str(file_bucket_info.get("cdnHost") or "").strip().rstrip("/")

    if not endpoint or not bucket:
        raise RuntimeError(f"Incomplete OSS bucket info returned: {json.dumps(oss_res)}")

    sts_res = cxy_post_json(base_url, "/api/cxy/account/v2/getAliyunInfo", {}, uid, token, duid)
    aliyun_info = sts_res.get("result", {}).get("aliyunInfo", {})

    access_key_id = aliyun_info.get("accessKeyId", "")
    secret_access_key = aliyun_info.get("secretAccessKey", "")
    session_token = aliyun_info.get("sessionToken", "")

    if not access_key_id or not secret_access_key or not session_token:
        raise RuntimeError(f"Incomplete STS token response: {json.dumps(sts_res)}")

    # Same folder and naming style as Creality Print's own uploads (model/slice/<HASH>.gcode.gz).
    oss_key = f"{prefix_path}/slice/{gz_md5.upper()}.gcode.gz"

    return {
        "AccessKeyId": access_key_id,
        "AccessKeySecret": secret_access_key,
        "SecurityToken": session_token,
        "endpoint": endpoint,
        "bucket": bucket,
        "ossKey": oss_key,
        "cdnHost": cdn_host,
    }


def upload_to_alibaba_oss(sts_bundle: dict, gz_bytes: bytes, file_name: str) -> int:
    bucket = sts_bundle["bucket"]
    endpoint = sts_bundle["endpoint"]
    oss_key = sts_bundle["ossKey"].lstrip("/")

    access_key_id = sts_bundle["AccessKeyId"]
    access_key_secret = sts_bundle["AccessKeySecret"]
    security_token = sts_bundle["SecurityToken"]

    content_type = "application/octet-stream"
    content_md5 = base64.b64encode(hashlib.md5(gz_bytes).digest()).decode("ascii")
    date_gmt = email.utils.formatdate(usegmt=True)

    # Creality Print stores a real Content-Disposition (attachment;filename="name.gcode.gz") and
    # printers name their download from it. HTTP headers are ASCII-only, so filename= gets an
    # ASCII copy and filename*= carries the full UTF-8 name (RFC 5987), accents and all.
    gz_name = file_name + ".gz"
    import unicodedata
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", gz_name) if not unicodedata.combining(ch))
    ascii_name = plain.encode("ascii", "replace").decode("ascii").replace("?", "_").replace('"', "_")
    quoted_name = urllib.parse.quote(gz_name, safe="")
    content_disposition = f"attachment;filename=\"{ascii_name}\";filename*=UTF-8''{quoted_name}"

    canonical_oss_headers = f"x-oss-security-token:{security_token}\n"
    canonical_resource = f"/{bucket}/{oss_key}"

    string_to_sign = (
        f"PUT\n"
        f"{content_md5}\n"
        f"{content_type}\n"
        f"{date_gmt}\n"
        f"{canonical_oss_headers}"
        f"{canonical_resource}"
    )

    signature = base64.b64encode(
        hmac.new(
            access_key_secret.encode("utf-8"),
            string_to_sign.encode("utf-8"),
            hashlib.sha1,
        ).digest()
    ).decode("ascii")

    oss_url = f"https://{bucket}.{endpoint}/{oss_key}"
    raw_headers = {
        "Date": date_gmt,
        "Content-Type": content_type,
        "Content-MD5": content_md5,
        "Content-Length": str(len(gz_bytes)),
        "x-oss-security-token": security_token,
        "Content-Disposition": content_disposition,
        "Authorization": f"OSS {access_key_id}:{signature}",
        "User-Agent": "Mozilla/5.0",
    }
    headers = {_ExactHeaderKey(k): v for k, v in raw_headers.items()}

    req = urllib.request.Request(oss_url, data=gz_bytes, headers=headers, method="PUT")

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", "ignore")
        raise RuntimeError(f"Alibaba OSS PUT failed (HTTP {e.code}): {err_body}") from e


class UploadCancelled(Exception):
    """The user pressed Cancel while an upload was running."""


def _check_cancel(cancel) -> None:
    if cancel is not None and cancel.is_set():
        raise UploadCancelled()


def _sleep_or_cancel(seconds: float, cancel) -> None:
    if cancel is None:
        time.sleep(seconds)
    elif cancel.wait(seconds):
        raise UploadCancelled()


CLOUD_CHECK_TIMEOUT_MSG = ("Nothing was sent to the printer. Creality Cloud still hadn't finished checking the file "
                           "after 10 minutes. The file is saved in your Creality Cloud account, so you can start it "
                           "later from the Creality app or website, or press the button again to retry.")


# parseState values from gcodev2/detail. 0 = not checked yet (2 seconds to many minutes, whatever the file).
# 3 = checked, slicer details found. 4 = checked, no slicer details found (hand-made G-code): NOT a rejection,
# the link works and printers print it (checked 2026-12-19: all 52 such files in one account were hand-made,
# and 36 of the 38 of their print jobs finished). Until 1.8.3 state 4 counted as rejected, so the same file
# passed or failed depending on whether the cloud had got to it yet. Anything else is treated as rejected.
CLOUD_CHECK_READY = 3
CLOUD_CHECK_NO_DETAILS = 4
CLOUD_CHECK_DONE = (CLOUD_CHECK_READY, CLOUD_CHECK_NO_DETAILS)
CLOUD_CHECK_PENDING = (None, 0, 1, 2)
CLOUD_CHECK_NO_LINK_GRACE_S = 30  # ready but no downloadLink yet: give it this long, then report it


PRINT_SENT_ONCE_MSG = ("The print was already sent, so check the printer's screen: it may still start. "
                       "It won't be sent again.")


class CloudCheckFailed(RuntimeError):
    """Creality Cloud finished checking the file and did not accept it."""


def _cloud_check_reason(r: dict) -> str:
    """Any message Creality Cloud gives with the check result (field names vary, so look for likely ones)."""
    for key, val in r.items():
        k = str(key).lower()
        if val not in (None, "", 0) and isinstance(val, (str, int)) and any(
                w in k for w in ("msg", "reason", "err", "fail")):
            return f"{key}: {val}"
    return ""


def _cloud_reply_for_log(res: dict) -> str:
    """The file check reply without the account's details: people paste this log in public comments."""
    r = {k: v for k, v in (res.get("result") or {}).items() if not str(k).lower().startswith("author")}
    return json.dumps({**res, "result": r}, ensure_ascii=False, default=str)[:4000]


def wait_for_cloud_download_link(uid: str, token: str, duid: str, gcode_id: str, timeout: int = 600,
                                 cancel=None, on_wait=None, strict: bool = False) -> str:
    """Creality Cloud checks every uploaded G-code before printers may fetch it. Wait for that, the same
    way Creality Print does (parseState 3 = ready), and return the cloud's own download link.
    The check can take 3 minutes or more when the cloud is busy (seen 2026-12-03), so wait up to 10 and
    report the seconds waited and the parseState through on_wait(secs, state), so the page shows it.
    Stops straight away with CloudCheckFailed if the cloud reports any other state (a rejected file)."""
    start = time.time()
    logged, ready_since = False, None
    while time.time() - start < timeout:
        _check_cancel(cancel)
        res = cxy_post_json(BASE_URL, "/api/cxy/v2/gcodev2/detail", {"id": gcode_id}, uid, token, duid)
        r = res.get("result") or {}
        state = r.get("parseState")
        if not logged:
            # The whole reply, once, so a user can copy it from the Orca log for us.
            log(f"[Cloud Uploader] Cloud file check reply for gcode {gcode_id}: "
                  f"{_cloud_reply_for_log(res)}")
            logged = True
        if not strict and state in CLOUD_CHECK_PENDING and r.get("downloadLink"):
            # Creality Print doesn't wait for the check: the link works straight after the upload, and
            # the check itself can sit at state 0 for minutes (proven 2026-12-08, CP 7.2 sent a cube in ~1 s).
            return str(r["downloadLink"])
        if state in CLOUD_CHECK_DONE:
            if r.get("downloadLink"):
                return str(r["downloadLink"])
            ready_since = ready_since or time.time()
            if time.time() - ready_since > CLOUD_CHECK_NO_LINK_GRACE_S:
                log(f"[Cloud Uploader] Cloud check ready but no downloadLink: {_cloud_reply_for_log(res)}")
                raise CloudCheckFailed("Nothing was sent to the printer. Creality Cloud says it checked the file "
                                       f"(state {state}) but didn't give a download link for the printer. The file is "
                                       "saved in your Creality Cloud account.")
        elif state not in CLOUD_CHECK_PENDING:
            log(f"[Cloud Uploader] Cloud check failed: {_cloud_reply_for_log(res)}")
            reason = _cloud_check_reason(r)
            raise CloudCheckFailed(f"Nothing was sent to the printer. Creality Cloud didn't accept the file "
                                   f"(check state {state}" + (f", {reason}" if reason else "") + "). "
                                   f"Please send this message to the plugin author, along with the printer "
                                   f"profile you sliced with.")
        if on_wait:
            on_wait(int(time.time() - start), state)
        _sleep_or_cancel(2, cancel)
    raise RuntimeError(CLOUD_CHECK_TIMEOUT_MSG)


def cloud_check_progress(post_message, can_stop: bool = False):
    """on_wait callback: "Creality Cloud is checking the file... 1:05" (busy days take a few minutes).
    can_stop: the print was already sent once, so the page offers Stop waiting instead of Cancel."""
    # The page ticks the clock itself every second from "elapsed"; these messages only keep it in step.
    def report(secs: int, state=None):
        note = " This can take a few minutes when Creality Cloud is busy." if secs >= 30 else ""
        suffix = f" (state {state})" if state is not None else ""
        post_message({"type": "upload_progress", "timer": "Creality Cloud is checking the file...",
                      "can_stop": can_stop, "elapsed": secs, "suffix": suffix,
                      "text": f"Creality Cloud is checking the file... {secs // 60}:{secs % 60:02d}{suffix}.{note}"})
    return report


PREPARE_NO_ANSWER_S = 20    # a printer that knows the command answers within seconds
PREPARE_STALLED_S = 300     # Creality Print's own limit without any download progress


def prepare_multicolour_print(uid: str, token: str, duid: str, device_name: str, link: str, cancel=None,
                              on_progress=None) -> str:
    """What Creality Print 7.2 does before a print on any printer with more than one CFS slot (read from its
    sendToPrinterPage code, 2026-12-19): the printer downloads and reads the file first (parseGCode, WITHOUT
    isOnlySend), and the print is only sent once it answers state 2. Single-colour printers skip this.
    Returns "ready", "not needed", or why it couldn't be confirmed (the print is then sent as before 1.8.3)."""
    try:
        info = fetch_device_info(uid, token, duid, device_name)
        if not info.get("tbId") or not info.get("multicolor"):
            return "not needed"
        if count_cfs_slots(fetch_cfs_reply(uid, token, duid, info["tbId"])) < 2:
            return "not needed"
        rpc = f"/api/rest/iotrouter/rpc/twoway/{info['tbId']}"
        _check_cancel(cancel)
        cxy_post_json(BASE_URL, rpc, {"method": "set", "params": {"parseGCode": link}}, uid, token, duid)
    except UploadCancelled:
        raise
    except Exception as exc:
        return f"couldn't ask the printer: {str(exc)[:200]}"
    moved, last, answered, errors = time.time(), None, False, 0
    while True:
        _sleep_or_cancel(2, cancel)
        try:
            res = cxy_post_json(BASE_URL, rpc, {"method": "get", "params": {"queryParseGCode": link}}, uid, token, duid)
            errors = 0
        except Exception as exc:
            errors += 1
            if errors >= 5:
                return f"the printer stopped answering: {str(exc)[:200]}"
            continue
        r = res.get("result") or {}
        if isinstance(r, dict) and isinstance(r.get("result"), dict) and "state" not in r:
            r = r["result"]
        if not isinstance(r, dict):
            r = {}
        state = str(r.get("state"))
        if state == "2":
            return "ready"
        if state == "3":
            return "the printer couldn't download or read the file"
        try:
            progress = float(r.get("progress"))
        except (TypeError, ValueError):
            progress = None
        answered = answered or progress is not None or state != "None"
        if progress is not None and progress != last:
            last, moved = progress, time.time()
            if on_progress:
                on_progress(progress)
        if time.time() - moved > (PREPARE_STALLED_S if answered else PREPARE_NO_ANSWER_S):
            return "no progress from the printer" if answered else "the printer doesn't answer this command"


def send_file_to_printer(uid: str, token: str, duid: str, device_name: str, link: str, on_progress=None,
                         timeout: int = 900, cancel=None) -> bool:
    """Creality Print's "Send" button: the printer downloads the file into its own file list and does NOT
    print it (parseGCode with isOnlySend). Polls queryParseGCode until done (state 2) or failed (state 3)."""
    info = fetch_device_info(uid, token, duid, device_name)
    if not info.get("tbId"):
        raise RuntimeError("Printer not found in your Creality Cloud account.")
    _check_cancel(cancel)
    rpc = f"/api/rest/iotrouter/rpc/twoway/{info['tbId']}"
    cxy_post_json(BASE_URL, rpc, {"method": "set", "params": {"parseGCode": link, "isOnlySend": 1}}, uid, token, duid)
    deadline, last, stalled = time.time() + timeout, None, 0
    while time.time() < deadline:
        _sleep_or_cancel(2, cancel)
        try:
            res = cxy_post_json(BASE_URL, rpc, {"method": "get", "params": {"queryParseGCode": link}}, uid, token, duid)
        except Exception:
            stalled += 1
            if stalled >= 30:
                return False
            continue
        r = res.get("result") or {}
        if isinstance(r.get("result"), dict) and "state" not in r:
            r = r["result"]
        state = r.get("state")
        if state == 2:
            return True
        if state == 3:
            return False
        try:
            progress = float(r.get("progress"))
        except (TypeError, ValueError):
            progress = None
        if progress is not None and on_progress:
            on_progress(progress)
        stalled = 0 if progress != last else stalled + 1
        last = progress
        if stalled >= 90:  # 3 minutes without movement
            return False
    return False


SAVE_LIMIT_CODE = "Code 1088"   # "Please do not repeat the same operation many times. Take a rest..."
SAVE_RETRY_S = 10               # a second save within seconds is refused; about 20 seconds later it works
SAVE_RETRY_FOR_S = 120


def save_to_cloud_files(uid: str, token: str, duid: str, file_name: str, oss_key: str, cancel=None,
                        on_wait=None) -> dict:
    """commit_uploaded_gcode, waiting when Creality Cloud says files are being saved too quickly.
    Only that refusal is retried: it means nothing was saved, so a retry can't make a second copy."""
    start = time.time()
    while True:
        try:
            return commit_uploaded_gcode(BASE_URL, uid, token, duid, file_name, oss_key)
        except RuntimeError as exc:
            if SAVE_LIMIT_CODE not in str(exc):
                raise
            log(f"[Cloud Uploader] Creality Cloud asked us to slow down: {str(exc)[:200]}")
            if time.time() - start >= SAVE_RETRY_FOR_S:
                raise RuntimeError("Creality Cloud is limiting how often files can be saved, and still said no after "
                                   "2 minutes. The file wasn't saved and nothing was sent to the printer. Wait a few "
                                   "minutes, then press the button once.") from exc
        if on_wait:
            on_wait(int(time.time() - start))
        _sleep_or_cancel(SAVE_RETRY_S, cancel)


def commit_uploaded_gcode(base_url: str, uid: str, token: str, duid: str, file_name: str, oss_key: str) -> dict:
    commit_payload = {
        "list": [
            {
                "name": file_name,
                "filekey": oss_key,
            }
        ]
    }
    return cxy_post_json(base_url, "/api/cxy/v2/gcode/uploadGcode", commit_payload, uid, token, duid)


def fetch_device_info(uid: str, token: str, duid: str, device_name: str) -> dict:
    """tbId, model and multi-colour flag of one bound printer (needed to talk to its CFS)."""
    res = cxy_post_json(BASE_URL, "/api/rest/print/cluster/ctl/getAvailableDevices",
                        {"page": 1, "pageSize": 50, "includeMatched": True}, uid, token, duid)
    for item in (res.get("result") or {}).get("list") or []:
        if str(item.get("deviceName")) == device_name:
            dtype = item.get("deviceType") if isinstance(item.get("deviceType"), dict) else {}
            return {"tbId": item.get("tbId") or "", "model": item.get("model") or dtype.get("name") or "",
                    "multicolor": bool(dtype.get("multicolor"))}
    return {}


def _argb_to_hex(c: str) -> str:
    """CFS colours come as #AARRGGBB, #0RRGGBB or #RRGGBB; return #RRGGBB."""
    c = str(c or "").strip().lstrip("#")
    return ("#" + c[-6:].upper()) if len(c) >= 6 else ""


def fetch_cfs_reply(uid: str, token: str, duid: str, tb_id: str) -> dict:
    """The printer's own CFS report (cfsList, rackFilament), asked through the cloud like Creality Print does."""
    res = cxy_post_json(BASE_URL, f"/api/rest/iotrouter/rpc/twoway/{tb_id}",
                        {"method": "get", "params": {"cfsList": 1}}, uid, token, duid)
    r = res.get("result") or {}
    if isinstance(r.get("result"), dict) and "cfsList" not in r:
        r = r["result"]
    return r


def count_cfs_slots(r: dict) -> int:
    """Slots the way Creality Print 7.2 counts them before a print (formatBoxsInfoData): every slot that reports
    a colour, external spool included, even if no filament type is set. Not the same as what's loaded."""
    ports = [p for box in r.get("cfsList") or [] for p in (box or {}).get("portList") or []]
    return sum(1 for p in [*ports, r.get("rackFilament")] if isinstance(p, dict) and p.get("filamentsColor"))


def fetch_cfs_slots(uid: str, token: str, duid: str, tb_id: str) -> list[dict]:
    """What is loaded in the printer's CFS (slots without a filament type are left out)."""
    r = fetch_cfs_reply(uid, token, duid, tb_id)
    slots = []
    for box_no, box in enumerate(r.get("cfsList") or [], start=1):
        for port_no, port in enumerate((box or {}).get("portList") or []):
            m = re.match(r"^T(\d+)([A-Z])$", str(port.get("cId") or ""), re.I)
            slot = f"T{m.group(1)}{m.group(2).upper()}" if m else f"T{box_no}{chr(65 + port_no)}"
            try:
                remaining = float(port.get("remaining_length"))
            except (TypeError, ValueError):
                remaining = None
            slots.append({"slot": slot, "cId": str(port.get("cId") or slot),
                          "type": str(port.get("filamentType") or ""), "color": _argb_to_hex(port.get("filamentsColor")),
                          "name": str(port.get("filamentName") or ""),
                          # Creality Print only trusts the remaining length of RFID-read spools (rfidState 2).
                          "remaining_m": remaining if str(port.get("rfidState")) == "2" else None})
    rack = r.get("rackFilament")
    if isinstance(rack, dict) and rack.get("filamentType"):
        rack_id = str(rack.get("cId") or "")
        rack_slot = rack_id.upper() if re.match(r"^T\d+[A-Z]$", rack_id, re.I) else "T0A"
        slots.append({"slot": rack_slot, "cId": rack_id or rack_slot, "type": str(rack.get("filamentType")),
                      "color": _argb_to_hex(rack.get("filamentsColor")), "name": "External spool"})
    return [s for s in slots if s["type"]]


def gcode_filaments(gcode_path: str) -> list[dict]:
    """Filaments the G-code actually uses: [{index, type, color}] in slicer order."""
    cfg = parse_gcode_config_block(gcode_path)
    split = lambda v: [x.strip().strip('"') for x in re.split(r"[;,]", str(v or "")) if x.strip()]
    colors = split(cfg.get("filament_colour") or cfg.get("extruder_colour"))
    types = split(cfg.get("filament_type"))
    used = None
    used_mm = []
    try:
        with open(gcode_path, "r", encoding="utf-8", errors="ignore") as f:
            f.seek(max(0, os.path.getsize(gcode_path) - 400_000))
            tail = f.read()
        m = re.search(r"^; filament used \[g\] = (.+)$", tail, re.M) or re.search(r"^; filament used \[mm\] = (.+)$", tail, re.M)
        if m:
            used = [float(x) for x in re.findall(r"[0-9.]+", m.group(1))]
        mm = re.search(r"^; filament used \[mm\] = (.+)$", tail, re.M)
        if mm:
            used_mm = [float(x) for x in re.findall(r"[0-9.]+", mm.group(1))]
    except Exception:
        pass
    count = max(len(colors), len(types))
    out = []
    for i in range(count):
        if used is not None and (i >= len(used) or used[i] <= 0):
            continue
        out.append({"index": i, "type": types[i] if i < len(types) else "",
                    "color": _argb_to_hex(colors[i] if i < len(colors) else ""),
                    "used_m": round(used_mm[i] / 1000, 2) if i < len(used_mm) else None})
    return out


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


def auto_match_cfs(filaments: list[dict], slots: list[dict]) -> dict:
    """Pick a slot for each filament: same material type first, then the closest colour (the shared rule,
    the same as Workbench and the Model Browser). Returns {filament index: slot}."""
    return {f["index"]: s["slot"] for f, s in cfs_pick(filaments, slots)}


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


def add_to_workbench_queue(device_name: str, gcode_id: str, file_name: str, filaments: list[dict]) -> int:
    """Line a Creality Cloud file up in Creality Cloud Workbench's queue for this printer. Returns how many
    prints that printer now has queued. Workbench reads the same file (orca_plugins/creality_workbench_data)."""
    q = wb_queue_add_saved(device_name, {"kind": "cloud", "gcodeId": gcode_id, "name": file_name,
                                         "filaments": filaments, "from": "uploader"})
    return len(q.get(device_name) or [])


def gcode_tool_id(index: int) -> str:
    """The G-code's tool number the way Creality Print writes it: T0 -> "T1A", T1 -> "T1B", T4 -> "T2A".
    It looks like a CFS slot but isn't one: it says which filament of the file is meant."""
    return f"T{index // 4 + 1}{'ABCD'[index % 4]}"


def build_filaments_list(cfs_map: list[dict]) -> list[dict]:
    """The slot mapping as Creality Print 7.2 sends it, one entry per used filament: cId is the CFS slot to print
    from, filamentId is the G-code tool it replaces, and type and colour are the slicer filament's."""
    return [{"cId": str(row.get("cId") or row["slot"]),
             "filamentId": gcode_tool_id(int(row.get("index", 0))),
             "filamentType": row.get("type") or "",
             "filamentsColor": "#FF" + str(row.get("color") or "#FFFFFF").lstrip("#")[-6:].upper()}
            for row in sorted(cfs_map, key=lambda r: int(r.get("index", 0))) if row.get("slot")]


def request_self_test(uid: str, token: str, duid: str, device_name: str, on: bool = True) -> str:
    """Set "calibrate before printing" on or off for this print, the way the Creality Cloud website does:
    a separate enableSelfTest command to the printer just before the print task. Sent both ways, because
    Creality printers keep the setting. Returns "" or a warning (only when turning it on)."""
    try:
        info = fetch_device_info(uid, token, duid, device_name)
        if not info.get("tbId"):
            return "(Calibrate was not sent: printer not found in your account.)" if on else ""
        cxy_post_json(BASE_URL, f"/api/rest/iotrouter/rpc/twoway/{info['tbId']}",
                      {"method": "set", "params": {"enableSelfTest": 1 if on else 0}}, uid, token, duid)
        return ""
    except Exception as exc:
        return f"(Calibrate was not sent: {str(exc)[:120]})" if on else ""


def cxy_get_json(path: str, uid: str, token: str, duid: str) -> dict:
    req = urllib.request.Request(f"{BASE_URL}{path}", headers=build_cxy_headers(uid, token, duid), method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def set_timelapse(uid: str, token: str, duid: str, device_name: str, on: bool) -> str:
    """Timelapse on or off for this print, like Creality Print: only on printers whose "features" list
    printSettings.videoElapse (Creality Print hides the option otherwise). Returns "" or a short note."""
    try:
        info = fetch_device_info(uid, token, duid, device_name)
        tb_id = info.get("tbId")
        if not tb_id:
            return "(Timelapse not set: printer not found.)" if on else ""
        attrs = cxy_get_json(f"/api/rest/iotrouter/plugins/telemetry/{tb_id}/values/attributes?keys=features",
                             uid, token, duid)
        items = attrs.get("result") if isinstance(attrs.get("result"), list) else []
        features = next((str(a.get("value")) for a in items if a.get("key") == "features"), "")
        if "printSettings.videoElapse" not in features:
            return "(This printer has no timelapse option.)" if on else ""
        cxy_post_json(BASE_URL, f"/api/rest/iotrouter/rpc/twoway/{tb_id}",
                      {"method": "set", "params": {"videoElapse": 1 if on else 0}}, uid, token, duid)
        return ""
    except Exception as exc:
        return f"(Timelapse not set: {str(exc)[:100]})" if on else ""


class PrintReplyLost(OSError):
    """The cloud's server failed (HTTP 5xx) on the print command: it may or may not have taken the print."""


def dispatch_creality_print(base_url: str, uid: str, token: str, duid: str, device_id: str, file_name: str,
                            gcode_id: str, filaments_list: list | None = None,
                            gcode_file_path: str = "") -> tuple[bool, str]:
    """Dispatch print job to target device. Treat code 2100804 (printer offline/busy) as non-fatal.
    filaments_list (CFS colour mapping) is sent exactly as Creality Print sends it."""
    payload = {
        "taskName": file_name,
        "deviceName": device_id,
        "printCount": 1,
        "gcodeId": gcode_id,
        "modelName": file_name,
        # Creality Print sends the file's CDN address here (cdnHost + "/" + its storage key);
        # an empty one is the likely cause of "G-code download exception" (XD0114) on K-series printers.
        "gcodeFilePath": gcode_file_path,
    }
    if filaments_list:
        payload["filamentsList"] = filaments_list
        payload["enableCfs"] = 1
    try:
        cxy_post_json(base_url, "/api/rest/print/cluster/addSingleTask", payload, uid, token, duid)
        return True, ""
    except RuntimeError as exc:
        msg = str(exc)
        if "2100804" in msg:
            return False, "Uploaded to Cloud Library (Printer is currently offline or busy — start from Creality Cloud when ready)."
        if re.match(r"HTTP 5\d\d on ", msg):
            raise PrintReplyLost(msg) from exc
        raise


SECOND_SEND_WAIT_S = 300     # how long to wait for the cloud check before sending a dropped job again
PRINTER_START_WATCH_S = 90   # how long to watch for the printer to start after a quick send


def printer_live_state(uid: str, token: str, duid: str, device_id: str) -> tuple[int | None, str]:
    """(state, file name) from Creality Cloud's live printer status. state 1 = printing, 5 = paused."""
    poll = cxy_post_json(BASE_URL, "/api/rest/print/cluster/devices/pollState",
                         {"dnList": [device_id]}, uid, token, duid)
    for d in (poll.get("result") or []):
        if not isinstance(d, dict) or d.get("deviceName") != device_id:
            continue
        live, stamp = {}, {}
        for a in list(d.get("iotAttr") or []) + list(d.get("iotTelemetry") or []):
            if isinstance(a, dict) and a.get("key"):
                try:
                    ts = int(a.get("lastUpdateTs") or 0)
                except (TypeError, ValueError):
                    ts = 0
                if a["key"] not in live or ts >= stamp[a["key"]]:
                    live[a["key"]], stamp[a["key"]] = a.get("value"), ts
        try:
            state = int(live.get("state"))
        except (TypeError, ValueError):
            state = None
        return state, str(live.get("printFileName") or live.get("filename") or live.get("print") or "")
    return None, ""


def _names_file(current: str, file_name: str) -> bool:
    """Does the printer's current file name mean file_name? Compared the way CrealityBridge saves names, with
    spaces and symbols as "_", so "Lid v3 (2)" matches "Lid_v3__2_"."""
    def saved(name: str) -> str:
        return re.sub(r"[^\w.\-]", "_", name.strip()).lstrip(".")
    return bool(current) and saved(os.path.splitext(file_name)[0]) in saved(urllib.parse.unquote(current))


def is_our_print(now: tuple, before: tuple, file_name: str) -> bool:
    """Is the printer's (state, file name) our print, given what it reported just before we sent it?
    Finished (2) counts too: a short print can be over before we look, and sending again would print it twice."""
    (state, current), (old_state, old_current) = now, before
    if old_state in (1, 5) and (not current or _names_file(old_current, file_name)):
        return False  # it was already printing, and nothing says this is a new job
    if state in (1, 5):
        return not current or _names_file(current, file_name)
    return (state == 2 and old_state is not None and _names_file(current, file_name)
            and not _names_file(old_current, file_name))


def maybe_our_print(now: tuple, before: tuple, file_name: str) -> bool:
    """Our file shows as finished, but the printer couldn't be read before we sent it: it could be an older print
    of the same file or ours already done. Never call it started, and never send again."""
    return now[0] == 2 and before[0] is None and _names_file(now[1], file_name)


def wait_for_printer_start(uid: str, token: str, duid: str, device_id: str, file_name: str,
                           timeout: int = PRINTER_START_WATCH_S, cancel=None, on_wait=None,
                           before: tuple = (None, "")) -> bool | None:
    """True once the printer reports it's printing (or has printed) this file. False only if it can still be
    read at the end and is sitting idle. None if we can't tell: then never send again, it could print twice.
    before: printer_live_state just before the print was sent."""
    start, last, unclear = time.time(), None, False
    while time.time() - start < timeout:
        _check_cancel(cancel)
        try:
            state, current = printer_live_state(uid, token, duid, device_id)
        except Exception as exc:
            log(f"[Cloud Uploader] Couldn't read printer status: {exc}")
            state, current = None, ""
        last = state
        unclear = maybe_our_print((state, current), before, file_name)
        if state is not None and is_our_print((state, current), before, file_name):
            return True
        if on_wait:
            on_wait(int(time.time() - start))
        _sleep_or_cancel(3, cancel)
    return None if unclear or last in (None, 1, 5) else False


def get_first_scalar(val):
    if val is None:
        return ""
    if isinstance(val, (list, tuple)):
        return str(val[0]).strip() if len(val) > 0 else ""
    s = str(val).strip()
    if "," in s:
        return s.split(",")[0].strip()
    if ";" in s:
        return s.split(";")[0].strip()
    return s


def extract_param_from_sources(gcode_cfg: dict, pb, c_print, c_printer, fils, keys: list[str]) -> str:
    # 1. Prefer G-code footer CONFIG_BLOCK first (zero C++ host friction)
    for k in keys:
        if k in gcode_cfg and gcode_cfg[k]:
            res = get_first_scalar(gcode_cfg[k])
            if res and res != "0":
                return res

    # 2. Fallback to live preset bundle
    for k in keys:
        try:
            if pb and hasattr(pb, "full_config_value"):
                val = pb.full_config_value(k)
                if val is not None:
                    res = get_first_scalar(val)
                    if res and res != "0":
                        return res
        except Exception:
            pass

        for obj in [c_print, c_printer] + list(fils or []):
            try:
                if obj and hasattr(obj, "config_value"):
                    val = obj.config_value(k)
                    if val is not None:
                        res = get_first_scalar(val)
                        if res and res != "0":
                            return res
            except Exception:
                pass
    return ""


# ---------------------------------------------------------
# 2.5 PIPELINE SYNCHRONIZER
# ---------------------------------------------------------
class _PipelineContextMock:
    def __init__(self, gcode_path, pb=None):
        self.step = getattr(orca.slicing.Step, "psGCodePostProcess", 11)
        self.gcode_path = gcode_path
        self.output_name = os.path.basename(gcode_path)
        self.orca_version = "2.5.0"
        self._pb = pb or (orca.host.preset_bundle() if hasattr(orca.host, "preset_bundle") else None)

    def cancelled(self):
        return False

    def config_value(self, key):
        if self._pb and hasattr(self._pb, "full_config_value"):
            try:
                return self._pb.full_config_value(key)
            except Exception:
                pass
        return None


def run_active_pipeline_post_processing(raw_gcode_path):
    if not raw_gcode_path or not os.path.exists(raw_gcode_path):
        return raw_gcode_path

    if ".pp." in raw_gcode_path or raw_gcode_path.endswith(".pp"):
        return raw_gcode_path

    clean_dir = os.path.dirname(os.path.dirname(raw_gcode_path)) if "Metadata" in raw_gcode_path else os.path.dirname(raw_gcode_path)
    working_path = os.path.join(clean_dir, "dispatch_processed.gcode")

    # "wb" overwrites an earlier copy. No os.remove first: Orca asks about every delete
    # outside its own data folder, every time, so a delete here meant a prompt per upload.
    with open(raw_gcode_path, "rb") as src, open(working_path, "wb") as dst:
        dst.write(src.read())

    session_root = os.path.dirname(os.path.dirname(raw_gcode_path)) if os.path.basename(raw_gcode_path).startswith(".") else os.path.dirname(raw_gcode_path)
    temp_cfg_path = os.path.join(session_root, "_temp_1.config")

    active_plugins_val = ""
    overrides_val = ""

    try:
        with open(raw_gcode_path, "r", encoding="utf-8", errors="ignore") as gf:
            head_snippet = gf.read(32768)
            gf.seek(0, os.SEEK_END)
            end_pos = gf.tell()
            tail_snippet = ""
            if end_pos > 32768:
                gf.seek(end_pos - 32768)
                tail_snippet = gf.read(32768)
            combined_txt = head_snippet + "\n" + tail_snippet

        ov_m = re.search(r';\s*print_plugin_config_overrides\s*=\s*(\[.*?\])', combined_txt)
        if ov_m:
            overrides_val = ov_m.group(1).replace(r'\"', '"')

        sp_m = re.search(r';\s*slicing_pipeline_plugin\s*=\s*(.*?)$', combined_txt, re.MULTILINE)
        if sp_m:
            active_plugins_val = sp_m.group(1).strip()
    except Exception:
        pass

    if not overrides_val and os.path.exists(temp_cfg_path):
        try:
            with open(temp_cfg_path, "r", encoding="utf-8", errors="ignore") as cf:
                t_cfg = json.load(cf)
            active_plugins_val = active_plugins_val or json.dumps(t_cfg.get("slicing_pipeline_plugin", []))
            overrides_val = overrides_val or str(t_cfg.get("print_plugin_config_overrides") or "")
        except Exception:
            pass

    pb = None
    try:
        pb = orca.host.preset_bundle() if hasattr(orca.host, "preset_bundle") else None
        if pb and hasattr(pb, "full_config_value"):
            if not active_plugins_val:
                active_plugins_val = str(pb.full_config_value("slicing_pipeline_plugin") or "")
            if not overrides_val:
                overrides_val = str(pb.full_config_value("print_plugin_config_overrides") or "")
    except Exception:
        pass

    overrides_dict = {}
    if overrides_val:
        try:
            clean_ov = overrides_val.strip()
            if clean_ov.startswith('"') and clean_ov.endswith('"'):
                clean_ov = json.loads(clean_ov)
            parsed = json.loads(clean_ov) if isinstance(clean_ov, str) else clean_ov
            if isinstance(parsed, list):
                for item in parsed:
                    c_name = item.get("capability")
                    c_cfg = item.get("cap_config")
                    if c_name and c_cfg is not None and c_name not in overrides_dict:
                        overrides_dict[c_name] = json.dumps(c_cfg)
        except Exception:
            pass

    ctx = _PipelineContextMock(working_path, pb)
    try:
        subclasses = list(orca.slicing.SlicingPipelineCapabilityBase.__subclasses__())
    except Exception:
        subclasses = []

    for cls in subclasses:
        if cls.__name__.endswith("_RunnerProxy"):
            continue
        try:
            probe = cls()
            cap_name = probe.get_name() if hasattr(probe, "get_name") else cls.__name__
            is_active = (not active_plugins_val) or (cap_name in active_plugins_val) or (cls.__name__ in active_plugins_val)
            if not is_active:
                continue

            cfg_json_str = overrides_dict.get(cap_name, "{}")
            if cfg_json_str == "{}":
                try:
                    p_dir = os.path.dirname(orca.host.plugin.storage())
                    for root_d, _, files_d in os.walk(p_dir):
                        for f_d in files_d:
                            if f_d.endswith(".json"):
                                full_j = os.path.join(root_d, f_d)
                                with open(full_j, "r", encoding="utf-8", errors="ignore") as jf:
                                    j_txt = jf.read()
                                if cap_name in j_txt or "BASE_TEMP" in j_txt:
                                    j_obj = json.loads(j_txt)
                                    if isinstance(j_obj, dict):
                                        if cap_name in j_obj and isinstance(j_obj[cap_name], dict):
                                            cfg_json_str = json.dumps(j_obj[cap_name])
                                        else:
                                            cfg_json_str = j_txt
                                    break
                except Exception:
                    pass

            RunnerProxy = type(
                f"{cls.__name__}_RunnerProxy",
                (cls,),
                {
                    "get_config": lambda self, _c=cfg_json_str: _c,
                    "save_config": lambda self, _s: True,
                },
            )
            runner = RunnerProxy()
            runner.execute(ctx)
        except Exception:
            pass

    return working_path


# ---------------------------------------------------------
# 3. NATIVE UI TAB (v1.9.0)
# ---------------------------------------------------------
PAGE_HTML = r"""<!doctype html><html lang="en"><meta charset="utf-8">
<style>
/* Surfaces and text come from the shared theme block (_shared/theme.css) at the end of this style.
   Uploader's own colours (green brand, status colours) are set here for dark and light;
   html:root outranks the shared :root, so the brand overrides of --rl-accent etc. win. */
html:root{
  --up-green:#00c853; --up-on-green:#07130b; --up-ok:#00e676; --up-err:#ff6b5e; --up-warn:#f39c12; --up-info:#61afef;
  --up-title:linear-gradient(90deg,#00e676,#4fc3f7);
  --rl-accent:#00c853; --rl-accent-2:#4fc3f7; --rl-accent-text:#00e676;
  --rl-accent-soft:rgba(0,200,83,.10); --rl-accent-glow:rgba(0,200,83,.18); --rl-halo:rgba(0,200,83,.12);
}
html:root[data-orca-theme="light"]{
  --up-ok:#137333; --up-err:#b42318; --up-warn:#a15c00; --up-info:#1d5fa8;
  --up-title:linear-gradient(90deg,#0b7a35,#0277bd);
  --rl-accent:#1e8e3e; --rl-accent-2:#0288d1; --rl-accent-text:#137333;
  --rl-accent-soft:rgba(30,142,62,.08); --rl-accent-glow:rgba(30,142,62,.18); --rl-halo:rgba(30,142,62,.07);
}
:root{font:13.5px/1.45 var(--rl-font)}
body{padding:20px;margin:0;color:var(--rl-fg);}
.wrap{max-width:640px;margin:0 auto;background:linear-gradient(180deg,var(--rl-card),var(--rl-panel));border:1px solid var(--rl-border);border-radius:16px;padding:22px;box-shadow:0 18px 48px var(--rl-shadow),inset 0 1px 0 var(--rl-sheen);}
.head-row{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px;}
.head-title{display:flex;align-items:center;gap:9px;font-size:18px;letter-spacing:.2px;font-weight:700;margin:0;background:var(--up-title);-webkit-background-clip:text;background-clip:text;color:transparent;}
.ver-pill{background:var(--rl-accent-soft);color:var(--up-ok);-webkit-text-fill-color:var(--up-ok);border:1px solid var(--rl-accent);border-radius:999px;padding:2px 9px;font-size:11px;font-weight:700;}
.user-badge{display:flex;align-items:center;gap:8px;background:var(--rl-field);border:1px solid var(--rl-border);border-radius:999px;padding:4px 12px 4px 6px;font-size:12.5px;font-weight:600;}
.user-badge.signed-in{border-color:var(--rl-accent);color:var(--up-ok);}
.user-avatar{width:24px;height:24px;border-radius:50%;object-fit:cover;background:var(--up-green);color:var(--up-on-green);display:inline-flex;align-items:center;justify-content:center;font-weight:700;font-size:11px;}
.section-card{background:var(--rl-card2);border:1px solid var(--rl-border);border-radius:12px;padding:16px;margin-bottom:14px;transition:border-color .15s;}
.section-card:hover{border-color:var(--rl-border-strong);}
.section-title{font-weight:700;font-size:13.5px;color:var(--rl-fg);margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;gap:10px;}
.section-title>span{display:flex;align-items:center;gap:8px;}
.step{display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;border-radius:50%;background:var(--up-green);color:var(--up-on-green);font-size:11px;font-weight:800;}
.inline-btn{flex:0 0 auto !important;width:auto !important;white-space:nowrap;padding:5px 12px !important;font-size:11.5px !important;}
.field{margin-bottom:11px;}
label{display:block;font-weight:600;margin-bottom:5px;font-size:12px;color:var(--rl-muted);}
input[type=text],input[type=email],input[type=password],select{width:100%;padding:9px 11px;border:1px solid var(--rl-border-strong);border-radius:9px;background-color:var(--rl-field);color:var(--rl-fg);box-sizing:border-box;font:inherit;transition:border-color .12s,box-shadow .12s;}
select{appearance:none;-webkit-appearance:none;background-image:linear-gradient(45deg,transparent 50%,var(--rl-muted) 50%),linear-gradient(135deg,var(--rl-muted) 50%,transparent 50%);background-position:calc(100% - 16px) 50%,calc(100% - 11px) 50%;background-size:5px 5px;background-repeat:no-repeat;padding-right:30px !important;}
input:focus,select:focus{outline:none;border-color:var(--rl-accent);box-shadow:0 0 0 3px var(--rl-accent-glow);}
.agree-row{display:flex;align-items:flex-start;gap:8px;font-size:12px;color:var(--rl-muted);margin:8px 0 10px;}
.agree-row a,a.up-link{color:var(--up-ok);}
.btn-row{display:flex;gap:8px;margin-top:10px;}
button{padding:10px 14px;border:0;border-radius:9px;background:var(--up-green);color:var(--up-on-green);cursor:pointer;font-weight:700;flex:1;font-size:13px;transition:filter .12s;}
button.secondary{background:var(--rl-hover);color:var(--rl-fg);border:1px solid var(--rl-border-strong);}
button.danger{background:#c0392b;color:#fff;}
button:hover{filter:brightness(1.08);}
button:disabled{opacity:0.5;cursor:not-allowed;}
.cloud-btn{background:linear-gradient(135deg,#0277bd,#01579b);color:#fff;box-shadow:0 4px 14px rgba(2,119,189,.30);}
.print-btn{background:linear-gradient(135deg,#00e676,#00a844);color:#04110a;font-size:14px;padding:12px 16px;box-shadow:0 6px 18px var(--rl-accent-glow);}
.print-btn:hover{filter:brightness(1.08);transform:translateY(-1px);}
.calib-row{display:flex !important;align-items:center;gap:6px;margin:6px 0 2px !important;font-size:12.5px;font-weight:600;cursor:pointer;}
.calib-row input{width:auto !important;margin:0 !important;}
#status{margin-top:14px;font-weight:700;text-align:center;display:block;font-size:13px;min-height:20px;white-space:pre-line;}
#status:not(:empty){background:var(--rl-field);border:1px solid var(--rl-border);border-radius:10px;padding:9px 12px;}
.sw{display:inline-block;width:14px;height:14px;border-radius:3px;border:1px solid var(--rl-border-strong);flex:0 0 14px;}
.cfs-loaded{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 8px;}
.cfs-chip{flex:0 0 auto;display:flex;align-items:center;gap:6px;padding:5px 8px;background:var(--rl-field);color:var(--rl-fg);border:1px solid var(--rl-border-strong);border-radius:7px;font-weight:600;font-size:11.5px;}
.cfs-chip .sw{width:18px;height:18px;flex:0 0 18px;}
.cfs-chip small{display:block;font-weight:400;color:var(--rl-muted);font-size:10.5px;line-height:1.2;}
.cfs-chip.used{border-color:var(--rl-accent);}
.cfs-row{border-radius:6px;padding:2px 4px;border:1px solid transparent;}
.cfs-row.active{border-color:var(--rl-accent);background:var(--rl-accent-soft);}
.file-card{background:var(--rl-field);border:1px solid var(--rl-border);border-radius:10px;padding:13px;margin-bottom:14px;font-size:12.5px;line-height:1.5;word-wrap:break-word;}
.browser-login-btn{width:100%;padding:11px;font-size:13.5px;font-weight:600;}
.browser-login-note{font-size:11.5px;color:var(--rl-muted);margin:6px 0 4px;text-align:center;}
.browser-login-wait{background:var(--rl-field);border:1px solid var(--up-warn);border-radius:8px;padding:9px 11px;margin:6px 0;font-size:12px;color:var(--up-warn);}
.browser-login-wait .inline-btn{float:right;}
.browser-login-link{margin-top:8px;color:var(--rl-muted);font-size:11px;}
.browser-login-link input{width:100%;margin-top:4px;font-size:11px;box-sizing:border-box;}
.or-row{display:flex;align-items:center;gap:8px;margin:10px 0;color:var(--rl-muted);font-size:11px;}
.or-row::before,.or-row::after{content:"";flex:1;border-top:1px solid var(--rl-border);}
.guide-box{background:var(--rl-field);border:1px solid var(--rl-border);border-radius:8px;padding:11px;margin-top:12px;font-size:11.5px;line-height:1.5;color:var(--rl-muted);}
.foot{text-align:center;font-size:11px;color:var(--rl-muted);margin-top:6px;}
details summary{cursor:pointer;color:var(--rl-muted);}
details summary:hover{color:var(--rl-fg);}
.fold>summary{font-weight:700;font-size:13px;list-style:none;}
.fold>summary::-webkit-details-marker{display:none;}
.fold>summary::after{content:"▸";float:right;color:var(--rl-muted);}
.fold[open]>summary::after{content:"▾";}
.up-muted{color:var(--rl-muted);}
.up-warn{color:var(--up-warn);}
@media (forced-colors:active){
  .head-title{background:none;color:CanvasText;}
  .ver-pill{-webkit-text-fill-color:CanvasText;}
  button,.cloud-btn,.print-btn{border:1px solid ButtonText;}
  .cfs-chip.used{outline:2px solid Highlight;outline-offset:1px;}
}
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
<div class="wrap">
  <div class="head-row">
    <h3 class="head-title">🚀 Cloud Uploader for Creality <span class="ver-pill">v1.10.1</span></h3>
    <div style="display:flex;align-items:center;gap:8px;">
      <span id="rlMoreBox" class="rl-more-icon"></span>
      <select id="LANG_SELECT" title="Language / Idioma" style="width:auto;flex:none;padding:3px 6px;font-size:12px;margin:0;">
        <option value="auto">🌐 Auto</option>
        <option value="en">English</option>
        <option value="pt">Português</option>
      </select>
      <div id="userBadge" class="user-badge"><span class="user-avatar">?</span><span>Not Signed In</span></div>
    </div>
  </div>

  <!-- 1-Click Creality Cloud Login -->
  <div class="section-card">
    <div class="section-title">
      <span id="signInTitle"><b class="step">1</b>Creality Cloud Sign In</span>
      <span style="display:flex;gap:6px;">
        <button id="uploadOnlyBtn" class="cloud-btn inline-btn" type="button" style="display:none;" title="Saves the chosen plate's G-code to your Creality Cloud files only. It does not go onto the printer: print it later from Cloud Files in the Creality app, the website or the printer screen.">☁️ Save to Cloud</button>
        <button id="logoutBtn" class="secondary inline-btn" type="button">Sign Out</button>
      </span>
    </div>
    <div id="loginForm">
    <button id="browserLoginBtn" type="button" class="browser-login-btn">🌐 Sign in with Google, Apple, Facebook, X or email</button>
    <div class="browser-login-note">Opens Creality's login page in your web browser. Sign in there and come back.</div>
    <div id="browserLoginWait" class="browser-login-wait" style="display:none;">
      <span>Waiting for you to sign in in your browser…</span>
      <button id="browserLoginCancel" class="secondary inline-btn" type="button">Cancel</button>
      <div class="browser-login-link">Browser didn't open? Copy this link into it:<br><input id="browserLoginUrl" type="text" readonly></div>
    </div>
    <div class="or-row"><span>or sign in here</span></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
      <div class="field" style="margin-bottom:0;">
        <label>Creality Cloud Email</label>
        <input id="EMAIL_INPUT" type="email" placeholder="you@example.com">
      </div>
      <div class="field" style="margin-bottom:0;">
        <label>Password</label>
        <input id="PASSWORD_INPUT" type="password" placeholder="Your password">
      </div>
    </div>
    <label class="agree-row">
      <input id="AGREE_CHK" type="checkbox" checked>
      <span>I agree to <a href="https://www.crealitycloud.com/terms-of-service" target="_blank">Creality Cloud's Terms of Service &amp; Privacy Policy</a>.</span>
    </label>
    <div class="btn-row" style="margin-top:4px;">
      <button id="emailLoginBtn" type="button">Sign In &amp; Sync Account</button>
      <button id="tokenBtn" class="secondary" type="button" style="flex:0.45;">Verify Session</button>
    </div>

    <details class="up-muted" style="margin-top:10px;font-size:12px;">
      <summary style="cursor:pointer;">Advanced: Manual UID &amp; Token Override</summary>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px;">
        <div>
          <label>Creality UID (<code>model_user_id</code>)</label>
          <input id="CXY_UID" type="text" placeholder="e.g., 1234567890">
        </div>
        <div>
          <label>Creality Token (<code>model_token</code>)</label>
          <input id="CXY_TOKEN" type="password" placeholder="Paste model_token">
        </div>
      </div>
    </details>
    </div>
  </div>

  <!-- Printer Preset & Auto-Discovery Manager -->
  <div class="section-card">
    <div class="section-title">
      <span><b class="step">2</b>Printer</span>
      <button id="syncPrintersBtn" class="secondary inline-btn" type="button">🔄 Auto-Fetch Cloud Printers</button>
    </div>
    <div class="field">
      <select id="SAVED_PRINTER_SELECT">
        <option value="">-- No printer (Save to Cloud only) --</option>
      </select>
    </div>
    <details id="manualPrinter" class="up-muted" style="font-size:12px;">
    <summary style="cursor:pointer;margin-bottom:8px;">Add or remove a printer by hand</summary>
    <div style="display:flex;gap:8px;margin-bottom:8px;">
      <input id="NEW_PRINTER_NAME" type="text" placeholder="Friendly Name (e.g. My Workshop Printer)">
      <input id="NEW_PRINTER_ID" type="password" placeholder="Device ID (or click Auto-Fetch above)">
    </div>
    <div style="display:flex;gap:8px;">
      <button id="addPrinterBtn" class="secondary" type="button" style="padding:8px;">+ Save Printer Preset</button>
      <button id="deletePrinterBtn" class="danger" type="button" style="padding:8px;flex:0.35;">Delete Selected</button>
    </div>
    <details class="up-muted" style="margin-top:9px;font-size:11.5px;">
      <summary style="cursor:pointer;">💡 How to find your Device ID manually</summary>
      <div data-i18n="deviceHelp" style="margin-top:6px;line-height:1.5;">
        Open <a href="https://www.crealitycloud.com/flowslicer/device" target="_blank" class="up-link">crealitycloud.com/flowslicer/device</a>, select your printer from the top dropdown, open <strong>Device Information</strong> on the right, and copy the <strong>ID</strong> string.
      </div>
    </details>
    </details>
  </div>

  <input id="CXY_DEVICE_ID" type="hidden">
  <input id="CXY_PRINTER_NICKNAME" type="hidden">

  <div class="section-card">
  <div class="section-title"><span><b class="step">3</b>Plate &amp; send</span></div>
  <div class="field" id="plateField" style="display:none;">
    <label>Plate to upload</label>
    <div style="display:flex;gap:10px;align-items:center;">
      <img id="plateThumb" alt="Preview of the chosen plate" style="display:none;width:72px;height:72px;object-fit:contain;border:1px solid var(--rl-border);border-radius:8px;background:var(--rl-field);flex:none;">
      <select id="PLATE_SELECT" style="flex:1;min-width:0;"></select>
    </div>
    <div id="plateNote" class="up-muted" style="font-size:11px;margin-top:4px;">The list updates by itself when you slice. Check the picture before you send.</div>
  </div>

  <div class="file-card" id="cfsBox" style="display:none;">
    <label style="display:flex;align-items:center;gap:6px;margin:0 0 6px;font-weight:600;">
      <input type="checkbox" id="USE_CFS" checked style="width:auto;margin:0;"> 🎨 Use CFS (colour mapping)
    </label>
    <div class="up-muted" style="font-size:11px;margin:0 0 4px;">Loaded in your CFS</div>
    <div id="cfsLoaded" class="cfs-loaded"></div>
    <div id="cfsRows"></div>
    <div id="cfsNote" class="up-muted" style="font-size:11px;margin-top:4px;">Matched by material type and closest colour. To change one, click its filament row, then click a colour above (or use the drop-down).</div>
  </div>
  <div id="cfsMsg" class="up-muted" style="display:none;font-size:11.5px;margin:4px 0;"></div>
  <div id="lowFilWarn" class="up-warn" style="display:none;font-size:11.5px;margin:4px 0;"></div>

  <div id="thumbWarn" data-i18n="thumbWarn" class="up-warn" style="display:none;font-size:11.5px;margin:4px 0;">⚠️ This G-code has no preview picture, so the printer screen will show a blank icon. In Orca: Printer settings → Basic information → G-code thumbnails, e.g. <code>300x300/PNG, 96x96/PNG</code>, then slice again.</div>

  <div class="file-card" id="fileInfo">Active Sliced File:<br><em>Checking temp cache...</em></div>

  <label class="calib-row" title="Same as the calibrate option in Creality Cloud. On Creality printers this runs the printer's own pre-print checks (levelling and more). On CrealityBridge printers it runs the bridge's self_test_gcode.">
    <input type="checkbox" id="CALIBRATE"> 🛠️ Calibrate before printing
  </label>
  <label class="calib-row" title="Records a timelapse of this print, like the Timelapse option in Creality Print. Only on printers that support it (with a camera).">
    <input type="checkbox" id="TIMELAPSE"> 🎞️ Timelapse
  </label>

  <div class="btn-row">
    <button id="refreshSliceBtn" class="secondary" type="button" style="flex:0.45;">🔄 Refresh G-Code</button>
    <button id="saveBtn" class="secondary" type="button" style="flex:0.45;">💾 Save Config</button>
    <button id="uploadBtn" class="print-btn" type="button">🚀 Upload &amp; Print</button>
  </div>
  <div class="btn-row">
    <button id="sendOnlyBtn" class="cloud-btn" type="button" title="Puts the file in the printer's own file list without starting it, so it's safe while another print is running. Same as the Send button in Creality Print. Works on Creality printers and printers running CrealityBridge.">📥 Send to Printer (don't print)</button>
    <button id="queueBtn" class="cloud-btn" type="button" title="Saves the file to your Creality Cloud files and lines it up in Creality Cloud Workbench's queue for this printer. Nothing goes to the printer until you start it in Workbench.">📋 Add to Workbench queue</button>
  </div>
  <span id="status"></span>
  <div class="btn-row" id="cancelRow" style="display:none;justify-content:center;">
    <button id="cancelUploadBtn" class="danger inline-btn" type="button" title="Stops before anything is sent to the printer. Once the print has been sent it can't be called back from here.">✖ Cancel</button>
  </div>
  </div>

  <details class="section-card fold">
  <summary>⚙️ File name template</summary>
  <div class="field" style="margin-top:10px;">
    <input id="FILENAME_FORMAT" type="text" placeholder="{input_filename_base}_{print_time}_{layer_height}mm_{filament_type}_{printer_model}.gcode">
  </div>
  <div class="guide-box" data-i18n="placeholders">
    <strong>Placeholders:</strong><br>
    <code>{input_filename_base}</code>, <code>{print_time}</code>, <code>{layer_height}</code>, <code>{filament_type}</code>, <code>{filament_name}</code>, <code>{filament_weight}</code>, <code>{filament_length}</code>, <code>{total_layers}</code>, <code>{nozzle_diameter}</code>, <code>{infill_density}</code>, <code>{bed_temperature}</code>, <code>{nozzle_temperature}</code>, <code>{printer_model}</code> (the printer you sliced for), <code>{printer_name}</code> (your own name for the printer picked above), <code>{timestamp}</code>.
  </div>
  </details>
  <div class="foot">Unofficial, not affiliated with Creality.</div>
</div>
<script>
window.onerror = function(msg, url, line) {
    document.getElementById('status').textContent = "JS Error: " + msg + " (Line " + line + ")";
    document.getElementById('status').style.color = "var(--up-err)";
    return true;
};

// ---- Languages (1.9.0) ----
// English is written in the page. PT holds Portuguese (Brazil); "{n}" marks a part that changes.
// Messages from the plugin arrive already translated. The plugin decides the language (the Language
// setting, or Auto: Orca's or the system's language); until it answers, the browser's language is used.
let LANG = /^pt/i.test(navigator.language || "") ? "pt" : "en";
const PT = {
  "Not Signed In": "Não conectado",
  "Signed In ✓": "Conectado ✓",
  "Creality Cloud Sign In": "Entrar na Creality Cloud",
  "Creality Cloud account": "Conta da Creality Cloud",
  "☁️ Save to Cloud": "☁️ Salvar na nuvem",
  "Saves the chosen plate's G-code to your Creality Cloud files only. It does not go onto the printer: print it later from Cloud Files in the Creality app, the website or the printer screen.":
    "Salva o G-code da placa escolhida só nos seus arquivos da Creality Cloud. Ele não vai para a impressora: imprima depois pelos arquivos da nuvem no app da Creality, no site ou na tela da impressora.",
  "Sign Out": "Sair",
  "🌐 Sign in with Google, Apple, Facebook, X or email": "🌐 Entrar com Google, Apple, Facebook, X ou e-mail",
  "Opens Creality's login page in your web browser. Sign in there and come back.":
    "Abre a página de login da Creality no seu navegador. Entre lá e volte aqui.",
  "Waiting for you to sign in in your browser…": "Esperando você entrar pelo navegador…",
  "Cancel": "Cancelar",
  "Browser didn't open? Copy this link into it:": "O navegador não abriu? Copie este link nele:",
  "or sign in here": "ou entre aqui",
  "Creality Cloud Email": "E-mail da Creality Cloud",
  "Password": "Senha",
  "Your password": "Sua senha",
  "you@example.com": "voce@exemplo.com",
  "I agree to": "Concordo com os",
  "Creality Cloud's Terms of Service & Privacy Policy": "Termos de Serviço e a Política de Privacidade da Creality Cloud",
  "Sign In & Sync Account": "Entrar e sincronizar a conta",
  "Verify Session": "Verificar sessão",
  "Advanced: Manual UID & Token Override": "Avançado: UID e token manuais",
  "e.g., 1234567890": "ex.: 1234567890",
  "Paste model_token": "Cole o model_token",
  "Printer": "Impressora",
  "🔄 Auto-Fetch Cloud Printers": "🔄 Buscar impressoras da nuvem",
  "-- No printer (Save to Cloud only) --": "-- Sem impressora (só salvar na nuvem) --",
  "Add or remove a printer by hand": "Adicionar ou remover uma impressora manualmente",
  "Friendly Name (e.g. My Workshop Printer)": "Nome (ex.: Impressora da oficina)",
  "Device ID (or click Auto-Fetch above)": "ID do dispositivo (ou clique em Buscar impressoras acima)",
  "+ Save Printer Preset": "+ Salvar impressora",
  "Delete Selected": "Excluir selecionada",
  "💡 How to find your Device ID manually": "💡 Como achar o ID do dispositivo manualmente",
  "Plate & send": "Placa e envio",
  "Plate to upload": "Placa para enviar",
  "Preview of the chosen plate": "Prévia da placa escolhida",
  "The list updates by itself when you slice. Check the picture before you send.":
    "A lista se atualiza sozinha quando você fatia. Confira a imagem antes de enviar.",
  "🎨 Use CFS (colour mapping)": "🎨 Usar CFS (mapeamento de cores)",
  "Loaded in your CFS": "Carregado no seu CFS",
  "Matched by material type and closest colour. To change one, click its filament row, then click a colour above (or use the drop-down).":
    "Combinado pelo tipo de material e pela cor mais parecida. Para trocar, clique na linha do filamento e depois numa cor acima (ou use a lista).",
  "Active Sliced File:": "Arquivo fatiado:",
  "Checking temp cache...": "Procurando arquivos fatiados...",
  "Upload Name Preview:": "Nome no envio:",
  "None detected. Slice a model on the Prepare/Preview tab first.": "Nenhum encontrado. Fatie um modelo na aba Preparar/Pré-visualizar primeiro.",
  "Same as the calibrate option in Creality Cloud. On Creality printers this runs the printer's own pre-print checks (levelling and more). On CrealityBridge printers it runs the bridge's self_test_gcode.":
    "Igual à opção de calibrar da Creality Cloud. Nas impressoras Creality, roda as verificações da própria impressora antes de imprimir (nivelamento e outras). Nas impressoras com CrealityBridge, roda o self_test_gcode do bridge.",
  "🛠️ Calibrate before printing": "🛠️ Calibrar antes de imprimir",
  "Records a timelapse of this print, like the Timelapse option in Creality Print. Only on printers that support it (with a camera).":
    "Grava um timelapse desta impressão, como a opção Timelapse do Creality Print. Só em impressoras compatíveis (com câmera).",
  "🎞️ Timelapse": "🎞️ Timelapse",
  "🔄 Refresh G-Code": "🔄 Atualizar G-code",
  "💾 Save Config": "💾 Salvar configurações",
  "🚀 Upload & Print": "🚀 Enviar e imprimir",
  "Puts the file in the printer's own file list without starting it, so it's safe while another print is running. Same as the Send button in Creality Print. Works on Creality printers and printers running CrealityBridge.":
    "Coloca o arquivo na lista de arquivos da impressora sem iniciar, então é seguro mesmo com outra impressão em andamento. Igual ao botão Enviar do Creality Print. Funciona em impressoras Creality e em impressoras com CrealityBridge.",
  "📥 Send to Printer (don't print)": "📥 Enviar para a impressora (sem imprimir)",
  "📋 Add to Workbench queue": "📋 Pôr na fila do Workbench",
  "Saves the file to your Creality Cloud files and lines it up in Creality Cloud Workbench's queue for this printer. Nothing goes to the printer until you start it in Workbench.": "Salva o arquivo nos seus arquivos da Creality Cloud e o coloca na fila do Creality Cloud Workbench para esta impressora. Nada vai para a impressora até você iniciar pelo Workbench.",
  "✖ Cancel": "✖ Cancelar",
  "Stops before anything is sent to the printer. Once the print has been sent it can't be called back from here.":
    "Para antes de qualquer coisa ir para a impressora. Depois que a impressão foi enviada, não dá para cancelar daqui.",
  "✖ Stop waiting": "✖ Parar de esperar",
  "Stops the plugin waiting and sending the print again. The print already sent can't be called back from here.":
    "O plugin para de esperar e não envia a impressão de novo. A impressão já enviada não pode ser cancelada daqui.",
  "⚙️ File name template": "⚙️ Modelo de nome do arquivo",
  "Unofficial, not affiliated with Creality.": "Não oficial, sem vínculo com a Creality.",
  "Language / Idioma": "Idioma / Language",
  "Your browser opened Creality's login page. Sign in there, then come back here.":
    "Seu navegador abriu a página de login da Creality. Entre lá e depois volte aqui.",
  "Couldn't open your browser automatically. Copy the link below into it.":
    "Não foi possível abrir o navegador automaticamente. Copie o link abaixo nele.",
  "Auto-discovered {n} printer(s) from Creality Cloud!": "{n} impressora(s) encontrada(s) na Creality Cloud!",
  "No bound printers returned by Creality Cloud API — you can still add a Device ID manually below.":
    "A Creality Cloud não devolveu nenhuma impressora vinculada — você ainda pode adicionar um ID do dispositivo manualmente abaixo.",
  "{name} has started printing.": "{name} começou a imprimir.",
  "Error: ": "Erro: ",
  "Success!": "Pronto!",
  "Target printer: ": "Impressora escolhida: ",
  "Error: Provide both a friendly name and a device ID.": "Erro: informe um nome e um ID do dispositivo.",
  "Checking the printer's CFS...": "Verificando o CFS da impressora...",
  "External": "Externo",
  "External spool": "Carretel externo",
  "Filament {n}": "Filamento {n}",
  "{slot} ({type}): {left} m left, this print needs {need} m": "{slot} ({type}): restam {left} m, esta impressão precisa de {need} m",
  "⚠️ Not enough filament: {list}. Swap the spool or pick another slot.": "⚠️ Filamento insuficiente: {list}. Troque o carretel ou escolha outro slot.",
  "Recent slices": "Fatiados recentes",
  "Older slices": "Fatiados antigos",
  "Please tick the Creality Cloud Terms & Privacy agreement first.": "Marque primeiro a concordância com os Termos e a Privacidade da Creality Cloud.",
  "Enter both your Creality Cloud email and password.": "Digite o e-mail e a senha da Creality Cloud.",
  "Signing in to Creality Cloud & syncing printers...": "Entrando na Creality Cloud e sincronizando as impressoras...",
  "Opening Creality's login page in your browser...": "Abrindo a página de login da Creality no seu navegador...",
  "Querying bound printers from Creality Cloud...": "Buscando as impressoras vinculadas na Creality Cloud...",
  "Saving Configuration...": "Salvando configurações...",
  "Verifying Creality Cloud session...": "Verificando a sessão da Creality Cloud...",
  "Pick a printer first, or use Save to Cloud.": "Escolha uma impressora primeiro, ou use Salvar na nuvem.",
  "Preparing G-code & uploading to Creality Cloud...": "Preparando o G-code e enviando para a Creality Cloud...",
  "Uploading to your Creality Cloud library (no print)...": "Enviando para a sua biblioteca da Creality Cloud (sem imprimir)...",
  "Pick a printer first.": "Escolha uma impressora primeiro.",
  "Uploading, then sending to the printer without printing...": "Enviando e depois mandando para a impressora sem imprimir...",
  "Uploading, then adding it to the printer's Workbench queue...": "Enviando e depois pondo na fila do Workbench da impressora...",
  " This can take a few minutes when Creality Cloud is busy.": " Isso pode levar alguns minutos quando a Creality Cloud está ocupada."
};
// Paragraphs with links or code inside, translated whole.
const PT_HTML = {
  deviceHelp: 'Abra <a href="https://www.crealitycloud.com/flowslicer/device" target="_blank" class="up-link">crealitycloud.com/flowslicer/device</a>, escolha sua impressora no menu do topo, abra <strong>Device Information</strong> (Informações do dispositivo) à direita e copie o texto do <strong>ID</strong>.',
  thumbWarn: '⚠️ Este G-code não tem imagem de prévia, então a tela da impressora vai mostrar um ícone em branco. No Orca: configurações da impressora → Informações básicas → Miniaturas do G-code (G-code thumbnails), por exemplo <code>300x300/PNG, 96x96/PNG</code>, e depois fatie de novo.',
  placeholders: '<strong>Campos:</strong><br><code>{input_filename_base}</code>, <code>{print_time}</code>, <code>{layer_height}</code>, <code>{filament_type}</code>, <code>{filament_name}</code>, <code>{filament_weight}</code>, <code>{filament_length}</code>, <code>{total_layers}</code>, <code>{nozzle_diameter}</code>, <code>{infill_density}</code>, <code>{bed_temperature}</code>, <code>{nozzle_temperature}</code>, <code>{printer_model}</code> (a impressora para a qual você fatiou), <code>{printer_name}</code> (o nome que você deu à impressora escolhida acima), <code>{timestamp}</code>.'
};

function L(s, vars) {
    let t = (LANG === "pt" && PT[s]) || s;
    if (vars) for (const k in vars) t = t.split("{" + k + "}").join(String(vars[k]));
    return t;
}

let i18nItems = null;
function collectI18n() {
    // Remember the English of every translatable bit of the page, once, before anything changes it.
    i18nItems = [];
    const walker = document.createTreeWalker(document.querySelector('.wrap'), NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        if (n.parentElement && n.parentElement.closest('[data-i18n]')) continue;
        const key = n.nodeValue.replace(/\s+/g, ' ').trim();
        if (PT[key]) i18nItems.push({node: n, en: n.nodeValue, key});
    }
    document.querySelectorAll('.wrap [title], .wrap [placeholder], .wrap [alt], .wrap optgroup[label]').forEach(el => {
        ['title', 'placeholder', 'alt'].forEach(a => {
            const v = el.getAttribute(a);
            if (v && PT[v]) i18nItems.push({el, attr: a, en: v});
        });
    });
    document.querySelectorAll('.wrap [data-i18n]').forEach(el => i18nItems.push({el, html: el.dataset.i18n, en: el.innerHTML}));
}

function applyLang(lang) {
    LANG = lang === "pt" ? "pt" : "en";
    document.documentElement.lang = LANG === "pt" ? "pt-BR" : "en";
    if (!i18nItems) collectI18n();
    i18nItems.forEach(it => {
        if (it.node) {
            const lead = it.en.match(/^\s*/)[0], trail = it.en.match(/\s*$/)[0];
            it.node.nodeValue = LANG === "pt" ? lead + PT[it.key] + trail : it.en;
        } else if (it.attr) {
            it.el.setAttribute(it.attr, L(it.en));
        } else {
            it.el.innerHTML = LANG === "pt" ? PT_HTML[it.html] : it.en;
        }
    });
}
applyLang(LANG);

document.getElementById('LANG_SELECT').onchange = (e) => {
    orca.postMessage({action: 'set_language', language: e.target.value, lang_hint: navigator.language || ""});
};

let printerPresets = {};

function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function renderUserBadge(signedIn, nickname, avatar) {
    const badge = document.getElementById('userBadge');
    badge.classList.toggle('signed-in', !!signedIn);
    // Signed in: hide the sign-in boxes, show Save to Cloud (it works on the account, no printer).
    document.getElementById('loginForm').style.display = signedIn ? 'none' : '';
    document.getElementById('logoutBtn').style.display = signedIn ? '' : 'none';
    document.getElementById('uploadOnlyBtn').style.display = signedIn ? '' : 'none';
    document.getElementById('signInTitle').textContent = L(signedIn ? 'Creality Cloud account' : 'Creality Cloud Sign In');
    document.getElementById('signInTitle').insertAdjacentHTML('afterbegin', '<b class="step">1</b>');
    if (!signedIn) {
        badge.innerHTML = '<span class="user-avatar">?</span><span>' + L('Not Signed In') + '</span>';
        return;
    }
    const label = escapeHtml(nickname || L('Signed In ✓'));
    if (avatar) {
        badge.innerHTML = `<img class="user-avatar" src="${escapeHtml(avatar)}" alt=""><span>${label}</span>`;
    } else {
        const init = escapeHtml((nickname || 'C').charAt(0).toUpperCase());
        badge.innerHTML = `<span class="user-avatar">${init}</span><span>${label}</span>`;
    }
}

function renderPrinterDropdown(selectedId = "") {
    let sel = document.getElementById('SAVED_PRINTER_SELECT');
    sel.innerHTML = '<option value="">' + L('-- No printer (Save to Cloud only) --') + '</option>';
    let matchedName = "";
    for (let name in printerPresets) {
        let opt = document.createElement('option');
        opt.value = name;
        opt.textContent = name;
        if (printerPresets[name] === selectedId) {
            opt.selected = true;
            matchedName = name;
        }
        sel.appendChild(opt);
    }
    document.getElementById('CXY_PRINTER_NICKNAME').value = matchedName;
}

orca.onMessage(msg => {
    if (msg.type === 'init_data') {
        if (msg.lang && msg.lang !== LANG) applyLang(msg.lang);
        document.getElementById('LANG_SELECT').value = (msg.config || {}).LANGUAGE || 'auto';
        let cardHtml = msg.filename
            ? `${L('Active Sliced File:')}<br><strong style="color:var(--up-ok);">${escapeHtml(msg.filename)}</strong><br><span style="font-size:11.5px;color:var(--up-info);">${L('Upload Name Preview:')} <strong>${escapeHtml(msg.preview_name)}</strong></span><br><span style="font-size:10.5px;color:var(--rl-muted);">${escapeHtml(msg.filepath)}</span>`
            : L("Active Sliced File:") + "<br><em style='color:var(--up-err);'>" + L("None detected. Slice a model on the Prepare/Preview tab first.") + "</em>";
        document.getElementById('fileInfo').innerHTML = cardHtml;

        renderPlates(msg.plates || [], msg.filepath);
        setTimeout(requestCfs, 0);
        updateThumbWarn();

        const cfg = msg.config || {};
        if (cfg.CXY_UID) document.getElementById('CXY_UID').value = cfg.CXY_UID;
        if (cfg.CXY_TOKEN) document.getElementById('CXY_TOKEN').value = cfg.CXY_TOKEN;
        if (cfg.CXY_EMAIL) document.getElementById('EMAIL_INPUT').value = cfg.CXY_EMAIL;

        renderUserBadge(Boolean(cfg.CXY_UID && cfg.CXY_TOKEN), cfg.CXY_NICKNAME, cfg.CXY_AVATAR);

        if (cfg.PRINTER_PRESETS) {
            try { printerPresets = JSON.parse(cfg.PRINTER_PRESETS); } catch(e) { printerPresets = {}; }
        }

        let activeDevId = cfg.CXY_DEVICE_ID || "";
        document.getElementById('CXY_DEVICE_ID').value = activeDevId;
        renderPrinterDropdown(activeDevId);

        document.getElementById('FILENAME_FORMAT').value =
            cfg.FILENAME_FORMAT || "{input_filename_base}_{print_time}_{layer_height}mm_{filament_type}_{printer_model}.gcode";
        document.getElementById('CALIBRATE').checked = Boolean(cfg.CALIBRATE);
        document.getElementById('TIMELAPSE').checked = Boolean(cfg.TIMELAPSE);

    } else if (msg.type === 'cfs_info') {
        renderCfs(msg);

    } else if (msg.type === 'language') {
        // Switched in the Language box: redraw the page, then let the plugin refill it in the new language.
        applyLang(msg.lang);
        document.getElementById('LANG_SELECT').value = msg.setting || 'auto';
        lastCfsKey = "";
        orca.postMessage(getPayload('ready'));

    } else if (msg.type === 'browser_login_started') {
        document.getElementById('browserLoginUrl').value = msg.url || "";
        document.getElementById('browserLoginWait').style.display = "block";
        document.getElementById('status').textContent = msg.opened
            ? L("Your browser opened Creality's login page. Sign in there, then come back here.")
            : L("Couldn't open your browser automatically. Copy the link below into it.");
        document.getElementById('status').style.color = "var(--up-warn)";
    } else if (msg.type === 'auth_update') {
        document.getElementById('emailLoginBtn').disabled = false;
        document.getElementById('browserLoginBtn').disabled = false;
        document.getElementById('browserLoginWait').style.display = "none";
        if (msg.uid) document.getElementById('CXY_UID').value = msg.uid;
        if (msg.token) document.getElementById('CXY_TOKEN').value = msg.token;
        renderUserBadge(msg.signedIn, msg.nickname, msg.avatar);
        if (msg.printers && Object.keys(msg.printers).length > 0) {
            Object.assign(printerPresets, msg.printers);
            let curId = document.getElementById('CXY_DEVICE_ID').value;
            if (!curId) {
                const firstKey = Object.keys(msg.printers)[0];
                curId = msg.printers[firstKey];
                document.getElementById('CXY_DEVICE_ID').value = curId;
            }
            renderPrinterDropdown(curId);
        }
        if (msg.headline) {
            const st = document.getElementById('status');
            st.textContent = msg.headline;
            st.style.color = msg.error ? "var(--up-err)" : "var(--up-ok)";
        }

    } else if (msg.type === 'printers_discovered') {
        document.getElementById('syncPrintersBtn').disabled = false;
        const found = msg.printers || {};
        const count = Object.keys(found).length;
        const st = document.getElementById('status');
        if (count > 0) {
            Object.assign(printerPresets, found);
            let curId = document.getElementById('CXY_DEVICE_ID').value;
            if (!curId) {
                curId = found[Object.keys(found)[0]];
                document.getElementById('CXY_DEVICE_ID').value = curId;
            }
            renderPrinterDropdown(curId);
            st.textContent = L("Auto-discovered {n} printer(s) from Creality Cloud!", {n: count});
            st.style.color = "var(--up-ok)";
        } else {
            st.textContent = msg.error || L("No bound printers returned by Creality Cloud API — you can still add a Device ID manually below.");
            st.style.color = "var(--up-warn)";
        }

    } else if (msg.type === 'plates') {
        const sel = document.getElementById('PLATE_SELECT');
        const before = sel.value;
        const cur = (window._plates || []).find(p => p.path === before);
        const sig = ps => ps.map(p => p.path + '@' + p.sliced).join('|');
        if (sig(msg.plates || []) === sig(window._plates || [])) return;
        // Keep the same plate selected (by its slot) even if Orca wrote it to a new file.
        const same = cur && cur.slot != null ? (msg.plates || []).find(p => p.slot === cur.slot) : null;
        renderPlates(msg.plates || [], same ? same.path : before);
        const after = sel.value;
        const resliced = same && cur && same.sliced !== cur.sliced;
        if (after !== before || resliced) orca.postMessage(getPayload('ready'));  // refresh name, CFS, card

    } else if (msg.type === 'plate_thumb') {
        if (msg.path !== document.getElementById('PLATE_SELECT').value) return;
        const img = document.getElementById('plateThumb');
        img.style.display = msg.data ? '' : 'none';
        if (msg.data) img.src = msg.data; else img.removeAttribute('src');

    } else if (msg.type === 'upload_started') {
        setUploading(true);

    } else if (msg.type === 'upload_progress') {
        if (msg.timer) startWaitTimer(msg.timer, msg.elapsed || 0, msg.suffix || ""); else stopWaitTimer();
        document.getElementById('status').textContent = msg.timer ? waitTimerText() : msg.text;
        document.getElementById('status').style.color = "var(--up-warn)";
        if (msg.no_cancel) document.getElementById('cancelRow').style.display = 'none';
        if (msg.can_cancel) document.getElementById('cancelRow').style.display = '';
        if (msg.can_stop) showStopWaiting();

    } else if (msg.type === 'upload_result') {
        // Messages from settings and sign-in checks must not unlock the buttons of an upload that's running.
        if (!msg.not_upload) { stopWaitTimer(); setUploading(false); }
        let status = document.getElementById('status');
        let headline = msg.headline || "";
        let nickname = document.getElementById('CXY_PRINTER_NICKNAME').value;
        if (nickname && headline.startsWith("Success! Uploaded and Print dispatched.")) {
            headline = headline.replace("Print dispatched.", "Print dispatched to " + nickname + ".");
        } else if (nickname && headline.startsWith("Success! The printer has started.")) {
            headline = headline.replace("The printer has started.", nickname + " has started printing.");
        } else if (nickname && headline.startsWith(PT["Success!"] + " A impressora começou.")) {
            headline = headline.replace("A impressora começou.", L("{name} has started printing.", {name: nickname}));
        }
        status.textContent = msg.error ? (L("Error: ") + msg.error) : (headline || L("Success!"));
        status.style.color = msg.error ? "var(--up-err)" : (msg.warning ? "var(--up-warn)" : "var(--up-ok)");
    }
});

document.getElementById('SAVED_PRINTER_SELECT').onchange = (e) => {
    let name = e.target.value;
    document.getElementById('CXY_PRINTER_NICKNAME').value = name;
    if (name && printerPresets[name]) {
        document.getElementById('CXY_DEVICE_ID').value = printerPresets[name];
        document.getElementById('status').textContent = L("Target printer: ") + name;
        document.getElementById('status').style.color = "var(--up-ok)";
    } else {
        document.getElementById('CXY_DEVICE_ID').value = "";
    }
    requestCfs();
    // The name preview depends on the printer only when the template uses its name.
    if (name && document.getElementById('FILENAME_FORMAT').value.includes('{printer_name}')) orca.postMessage(getPayload('ready'));
};

document.getElementById('addPrinterBtn').onclick = () => {
    let name = document.getElementById('NEW_PRINTER_NAME').value.trim();
    let id = document.getElementById('NEW_PRINTER_ID').value.trim();
    if (!name || !id) {
        document.getElementById('status').textContent = L("Error: Provide both a friendly name and a device ID.");
        document.getElementById('status').style.color = "var(--up-err)";
        return;
    }
    printerPresets[name] = id;
    document.getElementById('CXY_DEVICE_ID').value = id;
    document.getElementById('CXY_PRINTER_NICKNAME').value = name;
    document.getElementById('NEW_PRINTER_NAME').value = "";
    document.getElementById('NEW_PRINTER_ID').value = "";
    renderPrinterDropdown(id);
    orca.postMessage(getPayload('save_template'));
};

document.getElementById('deletePrinterBtn').onclick = () => {
    let sel = document.getElementById('SAVED_PRINTER_SELECT');
    let name = sel.value;
    if (name && printerPresets[name]) {
        delete printerPresets[name];
        renderPrinterDropdown("");
        document.getElementById('CXY_DEVICE_ID').value = "";
        document.getElementById('CXY_PRINTER_NICKNAME').value = "";
        orca.postMessage(getPayload('save_template'));
    }
};

function getPayload(actionName) {
    return {
        action: actionName,
        uid: document.getElementById('CXY_UID').value,
        token: document.getElementById('CXY_TOKEN').value,
        email: document.getElementById('EMAIL_INPUT').value,
        device_id: document.getElementById('CXY_DEVICE_ID').value,
        printer_presets: JSON.stringify(printerPresets),
        filename_format: document.getElementById('FILENAME_FORMAT').value,
        gcode_path: document.getElementById('PLATE_SELECT').value || "",
        use_cfs: cfsState.available && document.getElementById('USE_CFS').checked,
        cfs_map: cfsMapping(),
        lang_hint: navigator.language || "",
        calibrate: document.getElementById('CALIBRATE').checked,
        timelapse: document.getElementById('TIMELAPSE').checked
    };
}

// ---- CFS colour mapping ----
let cfsState = {available: false, slots: [], filaments: []};
let lastCfsKey = "";

function requestCfs(force) {
    const dev = document.getElementById('CXY_DEVICE_ID').value;
    const plate = document.getElementById('PLATE_SELECT').value || "";
    const signedIn = document.getElementById('CXY_UID').value && document.getElementById('CXY_TOKEN').value;
    if (!dev || !signedIn) { renderCfs({available: false}); lastCfsKey = ""; return; }
    const key = dev + "|" + plate;
    if (!force && key === lastCfsKey) return;
    lastCfsKey = key;
    const m = document.getElementById('cfsMsg');
    m.style.display = ''; m.textContent = L("Checking the printer's CFS...");
    orca.postMessage({action: 'cfs_info', device_id: dev, gcode_path: plate});
}

function renderCfs(msg) {
    cfsState = {available: !!msg.available, slots: msg.slots || [], filaments: msg.filaments || []};
    const box = document.getElementById('cfsBox'), m = document.getElementById('cfsMsg');
    if (!msg.available || !cfsState.filaments.length) {
        document.getElementById('lowFilWarn').style.display = 'none';
        box.style.display = 'none';
        m.style.display = msg.reason ? '' : 'none';
        m.textContent = msg.reason || '';
        return;
    }
    m.style.display = 'none';
    box.style.display = '';
    // What's loaded, as colour swatches, before you pick (a drop-down can't show colours).
    const loaded = document.getElementById('cfsLoaded');
    loaded.innerHTML = '';
    cfsState.slots.forEach(s => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'cfs-chip';
        chip.dataset.slot = s.slot;
        const left = (typeof s.remaining_m === 'number') ? ` · ${s.remaining_m.toFixed(0)} m` : '';
        const label = s.name === 'External spool' ? L('External') : s.slot;
        chip.title = `${s.slot} · ${s.type}${s.name ? ' · ' + L(s.name) : ''}${left}`;
        chip.innerHTML = `<span class="sw" style="background:${escapeHtml(s.color || '#888')}"></span>`
            + `<span>${escapeHtml(label)}<small>${escapeHtml(s.type)}${escapeHtml(left)}</small></span>`;
        chip.onclick = () => {
            const sel = document.querySelector('#cfsRows .cfs-row.active select') || document.querySelector('#cfsRows select');
            if (!sel) return;
            sel.value = s.slot;
            sel.onchange();
        };
        loaded.appendChild(chip);
    });
    const rows = document.getElementById('cfsRows');
    rows.innerHTML = '';
    cfsState.filaments.forEach((f, i) => {
        const row = document.createElement('div');
        row.className = 'cfs-row' + (i === 0 ? ' active' : '');
        row.style.cssText = 'display:flex;align-items:center;gap:6px;margin:3px 0;cursor:pointer;';
        row.onclick = () => {
            rows.querySelectorAll('.cfs-row').forEach(r => r.classList.remove('active'));
            row.classList.add('active');
        };
        const pick = (msg.picks || {})[String(f.index)] || '';
        row.innerHTML = `<span class="sw" style="background:${escapeHtml(f.color || '#888')}"></span>`
            + `<span style="flex:0 0 92px;font-size:12px;">${L('Filament {n}', {n: f.index + 1})} <span style="color:var(--rl-muted)">${escapeHtml(f.type)}</span></span>`
            + `<span style="color:var(--rl-muted)">→</span><span class="sw" data-slotsw></span>`;
        const sel = document.createElement('select');
        sel.dataset.index = f.index;
        sel.style.flex = '1';
        cfsState.slots.forEach(s => {
            const o = document.createElement('option');
            o.value = s.slot;
            o.textContent = s.name === 'External spool' ? `${L('External spool')} · ${s.type}` : `${s.slot} · ${s.type} · ${s.name || s.color}`;
            if (s.slot === pick) o.selected = true;
            sel.appendChild(o);
        });
        const paint = () => {
            const s = cfsState.slots.find(x => x.slot === sel.value);
            row.querySelector('[data-slotsw]').style.background = s ? s.color : '#888';
        };
        sel.onchange = () => { paint(); updateLowFilament(); markUsedChips(); };
        sel.onfocus = () => row.onclick();
        row.appendChild(sel);
        rows.appendChild(row);
        paint();
    });
    updateLowFilament();
    markUsedChips();
}

function markUsedChips() {
    const used = new Set(Array.from(document.querySelectorAll('#cfsRows select')).map(s => s.value));
    document.querySelectorAll('#cfsLoaded .cfs-chip').forEach(c => c.classList.toggle('used', used.has(c.dataset.slot)));
}

// Like Creality Print: warn when a spool (RFID-read, so its length is known) has less left than the print needs.
function updateLowFilament() {
    const w = document.getElementById('lowFilWarn');
    const need = {};
    if (cfsState.available) {
        document.querySelectorAll('#cfsRows select').forEach(sel => {
            const f = cfsState.filaments.find(x => String(x.index) === sel.dataset.index) || {};
            if (typeof f.used_m === 'number') need[sel.value] = (need[sel.value] || 0) + f.used_m;
        });
    }
    const short = Object.keys(need).map(slot => {
        const s = cfsState.slots.find(x => x.slot === slot) || {};
        return (typeof s.remaining_m === 'number' && need[slot] > s.remaining_m)
            ? L("{slot} ({type}): {left} m left, this print needs {need} m",
                {slot, type: s.type, left: s.remaining_m.toFixed(1), need: need[slot].toFixed(1)}) : null;
    }).filter(Boolean);
    w.style.display = short.length ? '' : 'none';
    w.textContent = short.length ? L('⚠️ Not enough filament: {list}. Swap the spool or pick another slot.', {list: short.join('; ')}) : '';
}

function cfsMapping() {
    if (!cfsState.available) return [];
    return Array.from(document.querySelectorAll('#cfsRows select')).map(sel => {
        const s = cfsState.slots.find(x => x.slot === sel.value) || {};
        const f = cfsState.filaments.find(x => String(x.index) === sel.dataset.index) || {};
        return {index: Number(sel.dataset.index), slot: s.slot || '', cId: s.cId || '', type: f.type || s.type || '', color: f.color || s.color || ''};
    });
}

function renderPlates(plates, selectedPath) {
    const plateSel = document.getElementById('PLATE_SELECT');
    plateSel.innerHTML = '';
    // Orca keeps old slices in its temp folder; anything over an hour older than the newest goes in "Older".
    const newest = plates.reduce((m, p) => Math.max(m, p.sliced), 0);
    window._plates = plates;
    const recentGrp = document.createElement('optgroup'); recentGrp.label = L('Recent slices');
    const olderGrp = document.createElement('optgroup'); olderGrp.label = L('Older slices');
    plates.forEach(p => {
        const opt = document.createElement('option');
        opt.value = p.path;
        opt.textContent = (p.sliced === newest ? '⭐ ' : '') + p.label;
        if (p.path === selectedPath) opt.selected = true;
        (newest - p.sliced > 3600 ? olderGrp : recentGrp).appendChild(opt);
    });
    plateSel.appendChild(recentGrp);
    if (olderGrp.children.length) plateSel.appendChild(olderGrp);
    // Shown even for one plate, so you always see which plate (and picture) is going.
    document.getElementById('plateField').style.display = plates.length ? '' : 'none';
    requestThumb();
}

function requestThumb() {
    const path = document.getElementById('PLATE_SELECT').value;
    if (path) orca.postMessage({action: 'plate_thumb', gcode_path: path});
    else document.getElementById('plateThumb').style.display = 'none';
}

setInterval(() => {
    if (document.hidden || document.getElementById('uploadBtn').disabled) return;  // not while uploading
    orca.postMessage({action: 'list_plates'});
}, 4000);

function updateThumbWarn() {
    const path = document.getElementById('PLATE_SELECT').value;
    const p = (window._plates || []).find(x => x.path === path) || (window._plates || [])[0];
    document.getElementById('thumbWarn').style.display = (p && p.thumbnail === false) ? '' : 'none';
}
document.getElementById('PLATE_SELECT').onchange = () => {
    updateThumbWarn();
    requestThumb();
    orca.postMessage(getPayload('ready'));
};

document.getElementById('emailLoginBtn').onclick = () => {
    if (!document.getElementById('AGREE_CHK').checked) {
        document.getElementById('status').textContent = L("Please tick the Creality Cloud Terms & Privacy agreement first.");
        document.getElementById('status').style.color = "var(--up-err)";
        return;
    }
    const email = document.getElementById('EMAIL_INPUT').value.trim();
    const password = document.getElementById('PASSWORD_INPUT').value;
    if (!email || !password) {
        document.getElementById('status').textContent = L("Enter both your Creality Cloud email and password.");
        document.getElementById('status').style.color = "var(--up-err)";
        return;
    }
    document.getElementById('emailLoginBtn').disabled = true;
    document.getElementById('status').textContent = L("Signing in to Creality Cloud & syncing printers...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage({...getPayload('email_login'), password});
};

document.getElementById('browserLoginBtn').onclick = () => {
    if (!document.getElementById('AGREE_CHK').checked) {
        document.getElementById('status').textContent = L("Please tick the Creality Cloud Terms & Privacy agreement first.");
        document.getElementById('status').style.color = "var(--up-err)";
        return;
    }
    document.getElementById('browserLoginBtn').disabled = true;
    document.getElementById('status').textContent = L("Opening Creality's login page in your browser...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage({action: 'browser_login'});
};

document.getElementById('browserLoginCancel').onclick = () => {
    orca.postMessage({action: 'cancel_browser_login'});
};

document.getElementById('browserLoginUrl').onclick = (e) => e.target.select();

document.getElementById('logoutBtn').onclick = () => {
    document.getElementById('CXY_UID').value = "";
    document.getElementById('CXY_TOKEN').value = "";
    document.getElementById('PASSWORD_INPUT').value = "";
    orca.postMessage({action: 'logout'});
};

document.getElementById('syncPrintersBtn').onclick = () => {
    document.getElementById('syncPrintersBtn').disabled = true;
    document.getElementById('status').textContent = L("Querying bound printers from Creality Cloud...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage(getPayload('discover_printers'));
};

document.getElementById('refreshSliceBtn').onclick = () => {
    lastCfsKey = "";  // re-read the CFS too (filaments may have been swapped)
    orca.postMessage({...getPayload('ready'), gcode_path: ""});  // jump to the newest slice
};

document.getElementById('saveBtn').onclick = () => {
    document.getElementById('status').textContent = L("Saving Configuration...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage(getPayload('save_template'));
};

document.getElementById('tokenBtn').onclick = () => {
    document.getElementById('status').textContent = L("Verifying Creality Cloud session...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage(getPayload('get_token'));
};

document.getElementById('uploadBtn').onclick = () => {
    if (!document.getElementById('CXY_DEVICE_ID').value) {
        document.getElementById('status').textContent = L("Pick a printer first, or use Save to Cloud.");
        document.getElementById('status').style.color = "var(--up-err)";
        return;
    }
    document.getElementById('status').textContent = L("Preparing G-code & uploading to Creality Cloud...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage(getPayload('upload'));
};

document.getElementById('uploadOnlyBtn').onclick = () => {
    document.getElementById('status').textContent = L("Uploading to your Creality Cloud library (no print)...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage({...getPayload('upload'), upload_only: true});
};

document.getElementById('sendOnlyBtn').onclick = () => {
    if (!document.getElementById('CXY_DEVICE_ID').value) {
        document.getElementById('status').textContent = L("Pick a printer first.");
        document.getElementById('status').style.color = "var(--up-err)";
        return;
    }
    document.getElementById('status').textContent = L("Uploading, then sending to the printer without printing...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage({...getPayload('upload'), send_only: true});
};

document.getElementById('queueBtn').onclick = () => {
    if (!document.getElementById('CXY_DEVICE_ID').value) {
        document.getElementById('status').textContent = L("Pick a printer first.");
        document.getElementById('status').style.color = "var(--up-err)";
        return;
    }
    document.getElementById('status').textContent = L("Uploading, then adding it to the printer's Workbench queue...");
    document.getElementById('status').style.color = "var(--up-warn)";
    orca.postMessage({...getPayload('upload'), queue_only: true});
};

// A clock that ticks every second while Creality Cloud checks the file. The plugin only hears from the
// cloud every 2-3 seconds, so those messages just keep the start time right.
let waitTimer = null, waitStart = 0, waitLabel = "", waitSuffix = "";
function waitTimerText() {
    const s = Math.max(0, Math.floor((Date.now() - waitStart) / 1000));
    const note = s >= 30 ? L(" This can take a few minutes when Creality Cloud is busy.") : "";
    return `${waitLabel} ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}${waitSuffix}.${note}`;
}
function startWaitTimer(label, elapsed, suffix) {
    waitLabel = label;
    waitSuffix = suffix || "";
    const start = Date.now() - elapsed * 1000;
    // Only move the start back (never jump the clock forward and back).
    if (!waitTimer || start < waitStart) waitStart = start;
    if (!waitTimer) waitTimer = setInterval(() => {
        document.getElementById('status').textContent = waitTimerText();
    }, 1000);
}
function stopWaitTimer() {
    if (waitTimer) clearInterval(waitTimer);
    waitTimer = null;
}


// The print has been sent, so it can't be cancelled from here, but the wait for the printer can be stopped.
function showStopWaiting() {
    const c = document.getElementById('cancelUploadBtn');
    c.textContent = L("✖ Stop waiting");
    c.title = L("Stops the plugin waiting and sending the print again. The print already sent can't be called back from here.");
    document.getElementById('cancelRow').style.display = '';
}

// While an upload runs: show Cancel and stop a second upload being started by mistake.
function setUploading(on) {
    document.getElementById('cancelRow').style.display = on ? '' : 'none';
    const c = document.getElementById('cancelUploadBtn');
    c.disabled = false;
    c.textContent = L("✖ Cancel");
    c.title = L("Stops before anything is sent to the printer. Once the print has been sent it can't be called back from here.");
    ['uploadBtn', 'sendOnlyBtn', 'uploadOnlyBtn', 'queueBtn'].forEach(id => {
        const b = document.getElementById(id);
        if (b) b.disabled = on;
    });
}

document.getElementById('cancelUploadBtn').onclick = () => {
    document.getElementById('cancelUploadBtn').disabled = true;
    orca.postMessage({action: 'cancel_upload'});
};

orca.postMessage({action: 'ready', lang_hint: navigator.language || ""});
</script>
<script>
// ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
// The button in <span id="rlMoreBox">. The page sends only a plugin id; the plugin's Python opens its page.
(function () {
    const LIST = [
        ["58125aac-0db4-4f11-891a-692891cb2708", "Model Browser for Creality Cloud", "Search Creality Cloud and put models on your plate.", "Pesquise na Creality Cloud e coloque modelos na placa."],
        ["52f6c3bb-a15e-40a9-9d78-bc07eaa9778f", "Profile Bridge for Creality Print", "Bring your Creality Print profiles into OrcaSlicer.", "Traga seus perfis do Creality Print para o OrcaSlicer."],
        ["547349b5-7598-40ba-80dc-bc7ed65e0aad", "Local Model Library", "Every 3D model on your PC, one click from the plate.", "Todos os modelos 3D do seu PC, a um clique da placa."],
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
</html>"""


def _build_formatted_gcode_name(gcode_path: str | None, template: str, printer_name: str = "") -> str:
    """Resolve all filename placeholders from the G-code footer CONFIG_BLOCK + live presets.
    printer_name: the user's own name for the chosen printer. With none chosen, the sliced-for model is used."""
    gcode_cfg = parse_gcode_config_block(gcode_path) if gcode_path else {}

    input_filename_base = "Print"
    # Name after the first object on the plate being uploaded, not the whole project.
    plate_objs = describe_gcode(gcode_path).get("objects") if gcode_path else None
    if plate_objs:
        input_filename_base = os.path.splitext(plate_objs[0])[0]
    if input_filename_base == "Print":
        try:
            plater = orca.host.plater()
            model = plater.model() if hasattr(plater, "model") else None
            if model and hasattr(model, "object_count") and callable(model.object_count):
                if model.object_count() > 0:
                    first_obj = model.object(0)
                    if hasattr(first_obj, "name"):
                        obj_name = first_obj.name() if callable(first_obj.name) else first_obj.name
                        if obj_name:
                            input_filename_base = os.path.splitext(str(obj_name).strip())[0]
        except Exception:
            pass

    if input_filename_base == "Print":
        try:
            plater = orca.host.plater()
            proj_path = plater.project_path() if hasattr(plater, "project_path") else ""
            if proj_path:
                input_filename_base = os.path.splitext(os.path.basename(proj_path))[0]
        except Exception:
            pass

    pb = None
    c_print = None
    c_printer = None
    fils = []
    try:
        pb = orca.host.preset_bundle() if hasattr(orca.host, "preset_bundle") else None
        if pb:
            c_print = pb.current_print_preset() if hasattr(pb, "current_print_preset") else None
            c_printer = pb.current_printer_preset() if hasattr(pb, "current_printer_preset") else None
            fils = pb.current_filament_presets() if hasattr(pb, "current_filament_presets") else []
    except Exception:
        pass

    printer_model = (
        gcode_cfg.get("printer_model")
        or gcode_cfg.get("printer_settings_id")
        or (c_printer.label(no_alias=True) or c_printer.name if c_printer else "Printer")
    )
    printer_model = str(printer_model).strip('"').replace(" ", "_")

    lh = extract_param_from_sources(gcode_cfg, pb, c_print, c_printer, fils, ["layer_height"])
    layer_height = ""
    if lh:
        try:
            layer_height = f"{float(lh):.2f}"
        except ValueError:
            layer_height = lh

    nozzle_diameter = extract_param_from_sources(gcode_cfg, pb, c_print, c_printer, fils, ["nozzle_diameter"])
    infill_density = extract_param_from_sources(gcode_cfg, pb, c_print, c_printer, fils, ["sparse_infill_density", "infill_density"])
    bed_temperature = extract_param_from_sources(
        gcode_cfg, pb, c_print, c_printer, fils,
        ["bed_temperature", "curr_bed_temperature", "first_layer_bed_temperature", "hot_plate_temp", "hotboard_temp"],
    )
    nozzle_temperature = extract_param_from_sources(
        gcode_cfg, pb, c_print, c_printer, fils,
        ["nozzle_temperature", "first_layer_temperature", "temperature"],
    )

    filament_name = ""
    filament_type = extract_param_from_sources(gcode_cfg, pb, c_print, c_printer, fils, ["filament_type"])
    raw_fil_id = gcode_cfg.get("filament_settings_id") or ""
    if raw_fil_id:
        clean_id = raw_fil_id.strip('"').split(";")[0].split("@")[0].strip()
        filament_name = clean_id.replace(" ", "_")
        if not filament_type:
            filament_type = filament_name.split("_")[0]
    elif fils:
        f_obj = fils[0]
        f_name = f_obj.name if hasattr(f_obj, "name") else ""
        if f_name:
            clean_name = os.path.basename(f_name).split("@")[0].strip()
            filament_name = clean_name.replace(" ", "_")
            if not filament_type:
                filament_type = filament_name.split("_")[0]

    print_time = ""
    total_layers = ""
    filament_weight = ""
    filament_length = ""

    if gcode_path and os.path.exists(gcode_path):
        try:
            with open(gcode_path, "r", encoding="utf-8", errors="ignore") as f:
                header_snippet = f.read(16384)
                f.seek(0, os.SEEK_END)
                file_size = f.tell()
                footer_snippet = ""
                if file_size > 16384:
                    f.seek(file_size - 16384)
                    footer_snippet = f.read(16384)
                full_snippet = header_snippet + "\n" + footer_snippet

            t_match = re.search(r";\s*(?:estimated printing time(?:.*?)?|print_?time)\s*[:=]\s*([0-9dhms\s:]+)", full_snippet, re.IGNORECASE)
            if t_match:
                print_time = t_match.group(1).replace(" ", "")

            l_match = re.search(r";\s*(?:total layer number|total_?layer_?number)\s*[:=]\s*([0-9]+)", full_snippet, re.IGNORECASE)
            if l_match:
                total_layers = l_match.group(1).strip()

            w_match = re.search(r";\s*(?:total filament used \[g\]|filament_?weight|used filament weight|filament used \[g\])\s*[:=]\s*([0-9\.]+)", full_snippet, re.IGNORECASE)
            if w_match:
                filament_weight = f"{float(w_match.group(1)):.1f}g"

            m_match = re.search(r";\s*(?:.*filament used \[m.*?\]|filament_?length|used filament length)\s*[:=]\s*([0-9\.]+)", full_snippet, re.IGNORECASE)
            if m_match:
                raw_length = float(m_match.group(1))
                if raw_length > 500:
                    raw_length = raw_length / 1000.0
                filament_length = f"{raw_length:.1f}m"
        except Exception:
            pass

    timestamp_str = time.strftime("%Y%m%d-%H%M%S")
    active_template = template or "{input_filename_base}_{print_time}_{layer_height}mm_{filament_type}_{printer_model}.gcode"

    out = active_template
    replacements = {
        "{input_filename_base}": input_filename_base,
        "{print_time}": print_time,
        "{layer_height}": layer_height,
        "{filament_type}": filament_type,
        "{filament_name}": filament_name,
        "{filament_weight}": filament_weight,
        "{filament_length}": filament_length,
        "{total_layers}": total_layers,
        "{nozzle_diameter}": nozzle_diameter,
        "{infill_density}": infill_density,
        "{bed_temperature}": bed_temperature,
        "{nozzle_temperature}": nozzle_temperature,
        "{printer_model}": printer_model,
        "{printer_name}": re.sub(r"\s+", "_", printer_name.strip()) or printer_model,
        "{timestamp}": timestamp_str,
    }
    for k, v in replacements.items():
        out = out.replace(k, str(v or ""))

    while "__" in out:
        out = out.replace("__", "_")

    if not out.lower().endswith(".gcode"):
        out += ".gcode"

    return clean_file_name(out)


_ILLEGAL_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def clean_file_name(name: str) -> str:
    """Keep the user's name as typed (accents, any language, spaces).
    Only characters no file system accepts are replaced."""
    name = _ILLEGAL_FILENAME_CHARS.sub("_", str(name)).strip(" .")
    while "__" in name:
        name = name.replace("__", "_")
    return name or "print.gcode"


class CrealityCloudUploaderPage(orca.pages.PagesPluginCapabilityBase):
    def get_name(self):
        return "Cloud Uploader for Creality"

    def get_icon(self):
        try:
            icon = Path(orca.host.plugin.storage()) / "creality_cloud_uploader_v120.svg"
            if not icon.exists() or icon.read_bytes() != TAB_ICON_SVG.encode("utf-8"):
                icon.write_bytes(TAB_ICON_SVG.encode("utf-8"))
            return str(icon)
        except OSError:
            return "menu_obj_cube"

    def has_config_ui(self):
        return True

    def on_lifecycle_event(self, event, ctx):
        # Learn which plate each slice is for, so the drop-down shows Orca's own plate numbers.
        name = getattr(event, "name", "") or str(event).rsplit(".", 1)[-1]
        if name not in ("SliceStarted", "SliceGeometryFinished", "SlicingJobComplete", "PlateSelected"):
            return
        idx = None
        try:
            idx = int(orca.host.plater().model().current_plate_index())
        except Exception:
            pass
        ctx_idx = None
        try:
            ctx_idx = int(getattr(ctx, "index"))
        except Exception:
            pass
        log(f"[Cloud Uploader] {name}: ctx.index={ctx_idx} current_plate_index={idx}")
        if name == "SliceStarted":
            plate = ctx_idx if ctx_idx is not None and ctx_idx >= 0 else idx
            if plate is not None and plate >= 0:
                note_slice_started(plate + 1)

    def get_config_ui(self):
        return PAGE_HTML

    def get_ui(self):
        return PAGE_HTML

    def _finish_sign_in(self, cfg, duid, new_uid, new_token, email=""):
        """Save a new session, pull profile + printers, and tell the page."""
        nick, avatar = fetch_cxy_user_profile(new_uid, new_token, duid)
        cloud_printers = fetch_cloud_printers(new_uid, new_token, duid)

        if email:
            cfg["CXY_EMAIL"] = email
        cfg["CXY_UID"] = new_uid
        cfg["CXY_TOKEN"] = new_token
        if nick:
            cfg["CXY_NICKNAME"] = nick
        if avatar:
            cfg["CXY_AVATAR"] = avatar
        if cloud_printers:
            existing = {}
            try:
                existing = json.loads(cfg.get("PRINTER_PRESETS") or "{}")
            except Exception:
                existing = {}
            existing.update(cloud_printers)
            cfg["PRINTER_PRESETS"] = json.dumps(existing)
        self.save_config(json.dumps(cfg))

        p_msg = f" + synced {len(cloud_printers)} printer(s)" if cloud_printers else ""
        self.post_message({
            "type": "auth_update",
            "signedIn": True,
            "uid": new_uid,
            "token": new_token,
            "nickname": nick,
            "avatar": avatar,
            "printers": cloud_printers,
            "headline": f"Signed in as {nick or new_uid}{p_msg}!",
        })

    def _translate_messages(self):
        """Send every message for the tab through tr_message(). Done on the instance, so it works however
        OrcaSlicer provides post_message. If that can't be done, the tab simply stays in English."""
        try:
            pm = self.post_message
            if getattr(pm, "_translates", False):
                return

            def post(msg, _pm=pm):
                return _pm(tr_message(msg))
            post._translates = True
            self.post_message = post
        except Exception as exc:
            log(f"[Cloud Uploader] Messages stay in English: {exc}")

    def on_message(self, data):
        if more_plugins_on_message(data):
            return
        if not isinstance(data, dict):
            return
        action = data.get("action")

        cfg_str = self.get_config() or "{}"
        try:
            cfg = json.loads(cfg_str)
        except Exception:
            cfg = {}
        if not cfg.get("CXY_DUID"):
            cfg["CXY_DUID"] = str(uuid.uuid4())
            self.save_config(json.dumps(cfg))
        duid = cfg["CXY_DUID"]

        # Language (1.9.0): the Language setting, where Auto goes by Orca's or the system's language.
        hint = str(data.get("lang_hint") or "")
        if hint:
            self._lang_hint = hint
        _set_ui_lang(resolve_language(cfg.get("LANGUAGE", "auto"), getattr(self, "_lang_hint", "")))
        self._translate_messages()

        if action == "set_language":
            setting = str(data.get("language") or "auto")
            cfg["LANGUAGE"] = setting if setting in LANGUAGES else "auto"
            self.save_config(json.dumps(cfg))
            _set_ui_lang(resolve_language(cfg["LANGUAGE"], getattr(self, "_lang_hint", "")))
            self.post_message({"type": "language", "lang": UI_LANG, "setting": cfg["LANGUAGE"]})
            return

        if action in ("ready", "save_template"):
            uid = data.get("uid", "").strip()
            token = data.get("token", "").strip()
            email = data.get("email", "").strip()
            device_id = data.get("device_id", "").strip()
            printer_presets = data.get("printer_presets", "").strip()
            filename_format_template = data.get("format", "").strip() or data.get("filename_format", "").strip()

            if uid:
                cfg["CXY_UID"] = uid
            if token:
                cfg["CXY_TOKEN"] = token
            if email:
                cfg["CXY_EMAIL"] = email
            if action == "save_template":
                cfg["CXY_DEVICE_ID"] = device_id
            elif device_id:
                cfg["CXY_DEVICE_ID"] = device_id
            if printer_presets:
                cfg["PRINTER_PRESETS"] = printer_presets
            if filename_format_template:
                cfg["FILENAME_FORMAT"] = filename_format_template
            self.save_config(json.dumps(cfg))

            if action == "save_template":
                self.post_message({
                    "type": "upload_result",
                    "not_upload": True,
                    "success": True,
                    "headline": "Configuration saved!",
                })
                return

            # Automatically strip the 47 catalog model names if they polluted PRINTER_PRESETS
            if cfg.get("PRINTER_PRESETS"):
                try:
                    raw_p = json.loads(cfg["PRINTER_PRESETS"])
                    clean_p = _clean_catalog_pollution(raw_p)
                    if len(clean_p) != len(raw_p):
                        cfg["PRINTER_PRESETS"] = json.dumps(clean_p)
                        if cfg.get("CXY_DEVICE_ID") not in clean_p.values():
                            cfg["CXY_DEVICE_ID"] = next(iter(clean_p.values()), "")
                        self.save_config(json.dumps(cfg))
                except Exception:
                    pass

            plates = list_sliced_plates()
            wanted = data.get("gcode_path") or ""
            last_gcode = next((p["path"] for p in plates if p["path"] == wanted), None) or (plates[0]["path"] if plates else None)
            filename = os.path.basename(last_gcode) if last_gcode else None
            preview_name = _build_formatted_gcode_name(
                last_gcode, cfg.get("FILENAME_FORMAT", ""),
                _printer_label(cfg.get("PRINTER_PRESETS", ""), str(cfg.get("CXY_DEVICE_ID") or ""), ""))

            self.post_message({
                "type": "init_data",
                "filename": filename,
                "filepath": last_gcode,
                "preview_name": preview_name,
                "plates": plates_for_page(plates),
                "config": cfg,
                "lang": UI_LANG,
            })

            # If a saved token exists from v1.1.1 without nickname/avatar, verify & fetch profile in background
            saved_uid = str(cfg.get("CXY_UID") or "")
            saved_token = str(cfg.get("CXY_TOKEN") or "")
            if saved_uid and saved_token and not cfg.get("CXY_NICKNAME"):
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                    def _bg_verify():
                        nick, avatar = fetch_cxy_user_profile(saved_uid, saved_token, duid)
                        if nick or avatar:
                            cfg["CXY_NICKNAME"] = nick
                            cfg["CXY_AVATAR"] = avatar
                            self.save_config(json.dumps(cfg))
                            self.post_message({
                                "type": "auth_update",
                                "signedIn": True,
                                "uid": saved_uid,
                                "token": saved_token,
                                "nickname": nick,
                                "avatar": avatar,
                            })
                    threading.Thread(target=_bg_verify, daemon=True).start()
                except Exception:
                    pass

        elif action == "list_plates":
            # The page asks every few seconds, so plates sliced after the tab opened show up by themselves.
            self.post_message({"type": "plates", "plates": plates_for_page(list_sliced_plates())})

        elif action == "plate_thumb":
            path = str(data.get("gcode_path") or "")
            known = {p["path"] for p in list_sliced_plates()}
            self.post_message({"type": "plate_thumb", "path": path,
                               "data": plate_thumbnail(path) if path in known else ""})

        elif action == "logout":
            for k in ("CXY_UID", "CXY_TOKEN", "CXY_NICKNAME", "CXY_AVATAR"):
                cfg.pop(k, None)
            self.save_config(json.dumps(cfg))
            self.post_message({
                "type": "auth_update",
                "signedIn": False,
                "headline": "Signed out of Creality Cloud.",
            })

        elif action == "email_login":
            email = str(data.get("email") or "").strip()
            password = str(data.get("password") or "")
            if not email or not password:
                self.post_message({
                    "type": "auth_update",
                    "signedIn": False,
                    "error": True,
                    "headline": "Enter both email and password.",
                })
                return
            try:
                ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
            except PermissionError as exc:
                self.post_message({
                    "type": "auth_update",
                    "signedIn": False,
                    "error": True,
                    "headline": f"Network permission declined: {exc}",
                })
                return

            def _login_worker():
                try:
                    new_uid, new_token = creality_email_login(email, password, duid)
                    self._finish_sign_in(cfg, duid, new_uid, new_token, email)
                except Exception as exc:
                    self.post_message({
                        "type": "auth_update",
                        "signedIn": False,
                        "error": True,
                        "headline": f"Sign in failed: {exc}",
                    })

            threading.Thread(target=_login_worker, daemon=True).start()

        elif action == "browser_login":
            try:
                ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
            except PermissionError as exc:
                self.post_message({
                    "type": "auth_update",
                    "signedIn": False,
                    "error": True,
                    "headline": f"Network permission declined: {exc}",
                })
                return
            old = getattr(self, "_browser_login", None)
            if old is not None:
                old.cancel()

            def _fail(message):
                self.post_message({"type": "auth_update", "signedIn": False, "error": True, "headline": message})

            def _got_code(code, redirect_uri):
                try:
                    new_uid, new_token = exchange_browser_code(code, redirect_uri)
                    self._finish_sign_in(cfg, duid, new_uid, new_token)
                except Exception as exc:
                    _fail(f"Browser sign-in failed: {exc}")

            login = BrowserLogin(_got_code, _fail)
            try:
                url = login.start()
            except Exception as exc:
                _fail(f"{exc} Use the email & password boxes instead.")
                return
            self._browser_login = login
            opened = open_in_system_browser(url)
            self.post_message({"type": "browser_login_started", "url": url, "opened": opened})

        elif action == "cancel_browser_login":
            old = getattr(self, "_browser_login", None)
            if old is not None:
                old.cancel()
                self._browser_login = None
            self.post_message({
                "type": "auth_update",
                "signedIn": bool(cfg.get("CXY_UID") and cfg.get("CXY_TOKEN")),
                "nickname": cfg.get("CXY_NICKNAME"),
                "avatar": cfg.get("CXY_AVATAR"),
                "headline": "Browser sign-in cancelled.",
            })

        elif action == "discover_printers":
            uid = data.get("uid", "").strip() or str(cfg.get("CXY_UID") or "")
            token = data.get("token", "").strip() or str(cfg.get("CXY_TOKEN") or "")
            if not uid or not token:
                self.post_message({
                    "type": "printers_discovered",
                    "printers": {},
                    "error": "Sign in to Creality Cloud first to auto-fetch printers.",
                })
                return
            try:
                ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
            except PermissionError as exc:
                self.post_message({
                    "type": "printers_discovered",
                    "printers": {},
                    "error": f"Permission declined: {exc}",
                })
                return

            def _discover():
                found = fetch_cloud_printers(uid, token, duid)
                if found:
                    existing = {}
                    try:
                        existing = json.loads(cfg.get("PRINTER_PRESETS") or "{}")
                    except Exception:
                        existing = {}
                    existing.update(found)
                    cfg["PRINTER_PRESETS"] = json.dumps(existing)
                    self.save_config(json.dumps(cfg))
                self.post_message({"type": "printers_discovered", "printers": found})

            threading.Thread(target=_discover, daemon=True).start()

        elif action == "cfs_info":
            # Which filaments the chosen plate uses, what the printer's CFS holds, and a best guess match.
            uid = str(cfg.get("CXY_UID") or "")
            token = str(cfg.get("CXY_TOKEN") or "")
            dev = data.get("device_id", "").strip()
            gpath = data.get("gcode_path") or ""
            if gpath not in find_session_gcodes():
                found = find_session_gcodes()
                gpath = found[0] if found else ""
            if not (uid and token and dev and gpath):
                self.post_message({"type": "cfs_info", "available": False})
                return

            def _cfs():
                msg = {"type": "cfs_info", "available": False, "device_id": dev, "gcode_path": gpath}
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                    filaments = gcode_filaments(gpath)
                    info = fetch_device_info(uid, token, duid, dev)
                    msg["model"] = info.get("model", "")
                    if info.get("tbId") and info.get("multicolor"):
                        slots = fetch_cfs_slots(uid, token, duid, info["tbId"])
                        if slots:
                            msg.update(available=True, slots=slots, filaments=filaments,
                                       picks={str(k): v for k, v in auto_match_cfs(filaments, slots).items()})
                        else:
                            msg["reason"] = "The printer didn't report any CFS filaments (is the CFS connected and loaded?)."
                except Exception as exc:
                    msg["reason"] = f"Couldn't read the CFS: {exc}"
                self.post_message(msg)

            threading.Thread(target=_cfs, daemon=True).start()

        elif action == "get_token":
            uid = data.get("uid", "").strip()
            token = data.get("token", "").strip()
            cfg["CXY_UID"] = uid
            cfg["CXY_TOKEN"] = token
            self.save_config(json.dumps(cfg))

            if not uid or not token:
                self.post_message({
                    "type": "upload_result",
                    "not_upload": True,
                    "success": False,
                    "error": "Missing UID or Token — sign in above first.",
                })
                return

            try:
                ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                cxy_post_json(BASE_URL, "/api/cxy/v2/common/getOssInfo", {}, uid, token, duid)
                nick, avatar = fetch_cxy_user_profile(uid, token, duid)
                if nick:
                    cfg["CXY_NICKNAME"] = nick
                if avatar:
                    cfg["CXY_AVATAR"] = avatar
                self.save_config(json.dumps(cfg))
                self.post_message({
                    "type": "auth_update",
                    "signedIn": True,
                    "uid": uid,
                    "token": token,
                    "nickname": nick,
                    "avatar": avatar,
                    "headline": f"Session verified for {nick or uid}!",
                })
            except Exception as e:
                self.post_message({"type": "upload_result", "not_upload": True, "success": False, "error": str(e)})

        elif action == "cancel_upload":
            if not getattr(self, "_uploading", False):
                # The page thinks an upload is running but none is: give the buttons back.
                self.post_message({"type": "upload_result", "success": True, "warning": True, "cancelled": True,
                                   "headline": "Cancelled. Nothing was uploaded."})
                return
            evt = getattr(self, "_upload_cancel", None)
            if evt is not None and not evt.is_set():
                evt.set()
                self.post_message({"type": "upload_progress", "text": "Cancelling...", "no_cancel": True})

        elif action == "upload":
            if getattr(self, "_uploading", False):
                # Two presses, or the page was reloaded mid-upload: one upload at a time, or it prints twice.
                log("[Cloud Uploader] Upload ignored: one is already running.")
                self.post_message({"type": "upload_started"})
                self.post_message({"type": "upload_progress", "text": "An upload is already running. Wait for it to "
                                                                      "finish, or cancel it."})
                return
            self._upload_cancel = threading.Event()  # one per upload, so an old Cancel can't stop a new one
            uid = data.get("uid", "").strip()
            token = data.get("token", "").strip()
            device_id = data.get("device_id", "").strip()
            printer_presets = data.get("printer_presets", "").strip()
            filename_format_template = data.get("format", "").strip() or data.get("filename_format", "").strip()

            cfg["CXY_UID"] = uid
            cfg["CXY_TOKEN"] = token
            cfg["CXY_DEVICE_ID"] = device_id
            if printer_presets:
                cfg["PRINTER_PRESETS"] = printer_presets
            cfg["FILENAME_FORMAT"] = filename_format_template
            calibrate = bool(data.get("calibrate"))
            cfg["CALIBRATE"] = calibrate
            timelapse = bool(data.get("timelapse"))
            cfg["TIMELAPSE"] = timelapse
            self.save_config(json.dumps(cfg))
            send_only = bool(data.get("send_only")) and bool(device_id)
            queue_only = bool(data.get("queue_only")) and bool(device_id) and not send_only
            printer = _printer_label(printer_presets or cfg.get("PRINTER_PRESETS", ""), device_id)
            if data.get("upload_only") or send_only or queue_only:
                send_device = device_id
                device_id = ""  # keep the saved printer, just don't send a print
            else:
                send_device = ""
            cfs_map = data.get("cfs_map") if data.get("use_cfs") and isinstance(data.get("cfs_map"), list) else []

            found_files = find_session_gcodes()
            wanted = data.get("gcode_path") or ""
            if wanted and wanted in found_files:
                last_gcode = wanted
            elif wanted:
                self.post_message({
                    "type": "upload_result",
                    "success": False,
                    "error": "The chosen plate's G-code is gone (it may have been re-sliced). Press Refresh and pick it again.",
                })
                return
            else:
                last_gcode = max(found_files, key=os.path.getmtime) if found_files else None

            if not last_gcode or not os.path.exists(last_gcode):
                self.post_message({
                    "type": "upload_result",
                    "success": False,
                    "error": "No active temp G-code found. Please slice a model first.",
                })
                return

            if not uid or not token:
                self.post_message({
                    "type": "upload_result",
                    "success": False,
                    "error": "Not signed in — sign in to Creality Cloud above first.",
                })
                return

            try:
                ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
            except PermissionError as e:
                self.post_message({
                    "type": "upload_result",
                    "success": False,
                    "error": f"Network permission declined: {e}",
                })
                return

            self.post_message({
                "type": "upload_progress",
                "text": "Running active post-processing plugins...",
            })

            self.post_message({"type": "upload_started"})

            try:
                active_target_gcode = run_active_pipeline_post_processing(last_gcode)
            except Exception:
                active_target_gcode = last_gcode

            try:
                file_name = _build_formatted_gcode_name(
                    active_target_gcode, filename_format_template,
                    _printer_label(cfg.get("PRINTER_PRESETS", ""), cfg["CXY_DEVICE_ID"], ""))
            except Exception as e:
                # The page has already locked its buttons, so it must always get a result.
                log(f"[Cloud Uploader] Couldn't prepare the plate: {type(e).__name__}: {str(e)[:500]}")
                self.post_message({"type": "upload_result", "success": False, "error": str(e)})
                return
            page_instance = self
            cancel = self._upload_cancel
            stage = {"saved": False}  # True once the file is in the user's Cloud Files

            def worker_task():
                try:
                    _check_cancel(cancel)
                    page_instance.post_message({
                        "type": "upload_progress",
                        "text": f"Compressing & Uploading '{file_name}' to Creality Cloud...",
                    })

                    with open(active_target_gcode, "rb") as f:
                        file_bytes = f.read()

                    gz_bytes = gzip.compress(file_bytes, mtime=0)
                    gz_md5 = hashlib.md5(gz_bytes).hexdigest()

                    _check_cancel(cancel)
                    sts_bundle = request_creality_sts_bundle(BASE_URL, uid, token, duid, gz_md5)
                    _check_cancel(cancel)
                    upload_to_alibaba_oss(sts_bundle, gz_bytes, file_name)
                    _check_cancel(cancel)
                    commit_res = save_to_cloud_files(
                        uid, token, duid, file_name, sts_bundle["ossKey"], cancel=cancel,
                        on_wait=lambda secs: page_instance.post_message({
                            "type": "upload_progress", "elapsed": secs,
                            "timer": "Creality Cloud wants a short break between uploads. Trying again...",
                            "text": "Creality Cloud wants a short break between uploads. Trying again..."}))
                    stage["saved"] = True

                    if device_id:
                        gcode_id = ""
                        try:
                            gcode_id = commit_res.get("result", {}).get("list", [])[0].get("id", "")
                        except Exception:
                            pass

                        if not gcode_id:
                            raise RuntimeError("Cloud library commit succeeded, but did not return a gcodeId.")

                        # Like Creality Print (and Send to Printer): let Creality Cloud finish checking the file
                        # before the printer is told to fetch it. A printer that asks too early can drop the job
                        # without showing an error (seen on a Creality Hi).
                        page_instance.post_message({"type": "upload_progress",
                                                    "text": "Creality Cloud is checking the file..."})
                        try:
                            wait_for_cloud_download_link(uid, token, duid, gcode_id, cancel=cancel,
                                                         on_wait=cloud_check_progress(page_instance.post_message))
                        except UploadCancelled:
                            raise
                        except Exception as exc:
                            if isinstance(exc, CloudCheckFailed) or str(exc) == CLOUD_CHECK_TIMEOUT_MSG:
                                raise
                            # The check itself couldn't be read: carry on and print, as before 1.5.1.
                            log(f"[Cloud Uploader] Couldn't read the cloud file check, printing anyway: {exc}")

                        _check_cancel(cancel)
                        page_instance.post_message({
                            "type": "upload_progress",
                            "text": "Dispatching print command to target printer...",
                            "no_cancel": True,
                        })

                        filaments_list = build_filaments_list(cfs_map)  # CFS slots chosen in the UI
                        log(f"[Cloud Uploader] filamentsList: {json.dumps(filaments_list)}")

                        if calibrate:
                            page_instance.post_message({"type": "upload_progress",
                                                        "text": "Asking the printer to calibrate before printing..."})
                        calib_note = request_self_test(uid, token, duid, device_id, on=calibrate)
                        lapse_note = set_timelapse(uid, token, duid, device_id, on=timelapse)
                        calib_note = " ".join(n for n in (calib_note, lapse_note) if n)

                        cdn_path = (f"{sts_bundle['cdnHost']}/{sts_bundle['ossKey'].lstrip('/')}"
                                    if sts_bundle.get("cdnHost") else "")
                        if cdn_path:
                            page_instance.post_message({"type": "upload_progress", "can_cancel": True,
                                                        "text": "Getting the printer ready..."})
                            stage["preparing"] = True
                            prepared = prepare_multicolour_print(
                                uid, token, duid, device_id, cdn_path, cancel=cancel,
                                on_progress=lambda p: page_instance.post_message({
                                    "type": "upload_progress", "can_cancel": True,
                                    "text": (f"Printer is downloading the file... {p:.0f}%" if p < 100 else
                                             "Printer is reading the file...")}))
                            log(f"[Cloud Uploader] Multi-colour preparation: {prepared}")
                            _check_cancel(cancel)
                            page_instance.post_message({"type": "upload_progress", "no_cancel": True,
                                                        "text": "Sending the print..."})
                        try:
                            before = printer_live_state(uid, token, duid, device_id)
                        except Exception as exc:
                            log(f"[Cloud Uploader] Couldn't read the printer before sending: {exc}")
                            before = (None, "")
                        sends, no_reply = 1, False
                        try:
                            dispatched, warn_msg = dispatch_creality_print(
                                BASE_URL, uid, token, duid, device_id, file_name, gcode_id, filaments_list,
                                gcode_file_path=cdn_path,
                            )
                        except OSError as exc:
                            # No answer, or a server error (PrintReplyLost). The cloud may have taken the print, so watch
                            # for it but never send it again.
                            log(f"[Cloud Uploader] No reply to the print command: {exc}")
                            dispatched, warn_msg, no_reply = True, "", True
                        log(f"[Cloud Uploader] Print sent (gcode {gcode_id}). Printer before: {before}. "
                            f"Accepted: {dispatched}")
                        started = None
                        if dispatched:
                            stage["printing"] = True  # from here Cancel can only stop the waiting
                            # Quick send first (like Creality Print). Some printers (seen on a Creality Hi)
                            # silently drop a job sent before Creality Cloud has finished checking the file,
                            # so watch for the print to start; if it doesn't, wait for the check and send again.
                            def watching(secs):
                                page_instance.post_message({
                                    "type": "upload_progress", "can_stop": True,
                                    "timer": "Print sent. Waiting for the printer to start...", "elapsed": secs,
                                    "text": f"Print sent. Waiting for the printer to start... {secs // 60}:{secs % 60:02d}"})
                            started = wait_for_printer_start(uid, token, duid, device_id, file_name,
                                                             cancel=cancel, on_wait=watching, before=before)
                            if started is False and not no_reply:
                                log("[Cloud Uploader] Printer didn't start after the quick send; "
                                      "waiting for the cloud check and sending again.")
                                page_instance.post_message({"type": "upload_progress", "can_stop": True,
                                                            "text": "The printer hasn't started. Waiting for Creality "
                                                                    "Cloud to finish checking the file, then sending again..."})
                                try:
                                    wait_for_cloud_download_link(
                                        uid, token, duid, gcode_id, cancel=cancel, strict=True,
                                        timeout=SECOND_SEND_WAIT_S,
                                        on_wait=cloud_check_progress(page_instance.post_message, can_stop=True))
                                except CloudCheckFailed as exc:
                                    # These messages start "Nothing was sent to the printer", which isn't true here.
                                    raise RuntimeError(str(exc).replace("Nothing was sent to the printer. ", "")
                                                       + " " + PRINT_SENT_ONCE_MSG) from exc
                                except RuntimeError as exc:
                                    if str(exc) != CLOUD_CHECK_TIMEOUT_MSG:
                                        raise
                                    # The check can stall for good (6 of 11 test files, 2026-12-19) and Creality
                                    # Print doesn't wait for it either, so don't give up: try the second send.
                                    log("[Cloud Uploader] The cloud check is stalled; not waiting for it any longer.")
                                _check_cancel(cancel)
                                try:
                                    now = printer_live_state(uid, token, duid, device_id)
                                except Exception as exc:
                                    log(f"[Cloud Uploader] Couldn't read the printer before sending again: {exc}")
                                    now = (None, "")
                                if is_our_print(now, before, file_name):
                                    started = True   # it got going while we waited: don't send twice
                                elif now[0] in (None, 1, 5) or maybe_our_print(now, before, file_name):
                                    started = None   # can't tell, or busy with something else: don't send twice
                                else:
                                    log(f"[Cloud Uploader] Sending the print again. Printer: {now}")
                                    sends = 2
                                    page_instance.post_message({"type": "upload_progress", "no_cancel": True,
                                                                "text": "Sending the print again..."})
                                    try:
                                        dispatched, warn_msg = dispatch_creality_print(
                                            BASE_URL, uid, token, duid, device_id, file_name, gcode_id,
                                            filaments_list, gcode_file_path=cdn_path)
                                    except OSError as exc:
                                        log(f"[Cloud Uploader] No reply to the second print command: {exc}")
                                        dispatched, warn_msg, no_reply = True, "", True
                                    if dispatched:
                                        started = wait_for_printer_start(uid, token, duid, device_id, file_name,
                                                                         cancel=cancel, on_wait=watching,
                                                                         before=before)
                        if dispatched and started is False:
                            page_instance.post_message({
                                "type": "upload_result",
                                "success": True,
                                "warning": True,
                                "headline": (("Creality Cloud didn't confirm it got the print, and the printer "
                                              "hasn't started. " if no_reply else
                                              "The print was sent twice, but the printer hasn't reported starting. ") +
                                             f"Check the printer screen. '{file_name}' is in your Creality Cloud "
                                             f"files, so you can start it from the Creality app if needed."),
                            })
                            orca_notify("warning", f"{printer}: print sent{' twice' if sends > 1 else ''}, but it hasn't started. "
                                                   f"Check the printer ({file_name})")
                        elif dispatched and not started:
                            # Sent, but we couldn't tell whether it started. Say so instead of plain success.
                            orca_notify("warning", f"{printer}: print sent, but the plugin couldn't confirm it "
                                                   f"started. Check the printer ({file_name})")
                            page_instance.post_message({
                                "type": "upload_result",
                                "success": True,
                                "warning": True,
                                "headline": ("The print was sent, but the plugin couldn't confirm it started (the "
                                             "printer was busy or its status couldn't be read). Check the printer "
                                             "before sending it again." + (f" {calib_note}" if calib_note else "")),
                            })
                        elif dispatched:
                            orca_notify("regular", f"{printer}: print started ({file_name})")
                            page_instance.post_message({
                                "type": "upload_result",
                                "success": True,
                                "warning": bool(calib_note),
                                "headline": "Success! The printer has started."
                                            + (f" {calib_note}" if calib_note else ""),
                            })
                        else:
                            page_instance.post_message({
                                "type": "upload_result",
                                "success": True,
                                "warning": True,
                                "headline": warn_msg,
                            })
                            orca_notify("error", f"Cloud Uploader: {printer} didn't take the print. {warn_msg}")
                    elif send_only:
                        # Same as Upload & Print, minus the print: the printer downloads the file and keeps it.
                        # This is Creality Print's "Send" button: cloud checks the file, then the printer
                        # downloads it into its own files (parseGCode with isOnlySend) and nothing starts.
                        gcode_id = ""
                        try:
                            gcode_id = commit_res.get("result", {}).get("list", [])[0].get("id", "")
                        except Exception:
                            pass
                        if not gcode_id:
                            raise RuntimeError("Cloud library commit succeeded, but did not return a gcodeId.")
                        page_instance.post_message({"type": "upload_progress",
                                                    "text": "Creality Cloud is checking the file..."})
                        link = wait_for_cloud_download_link(uid, token, duid, gcode_id, cancel=cancel,
                                                            on_wait=cloud_check_progress(page_instance.post_message))
                        page_instance.post_message({"type": "upload_progress",
                                                    "text": "Sending the file to the printer (no print)..."})
                        stage["sending"] = True
                        try:
                            done = send_file_to_printer(
                                uid, token, duid, send_device, link,
                                on_progress=lambda p: page_instance.post_message({
                                    "type": "upload_progress",
                                    "text": f"Printer is downloading the file (no print)... {p:.0f}%"}),
                                cancel=cancel)
                        except UploadCancelled:
                            raise
                        except Exception as exc:
                            done = False
                            log(f"[Cloud Uploader] Send to printer failed: {exc}")
                        if done:
                            page_instance.post_message({
                                "type": "upload_result",
                                "success": True,
                                "headline": f"Sent! '{file_name}' is in the printer's files. Nothing was started.",
                            })
                            orca_notify("regular", f"{printer}: file sent, not started ({file_name})")
                        else:
                            page_instance.post_message({
                                "type": "upload_result",
                                "success": True,
                                "warning": True,
                                "headline": (f"The printer didn't confirm it got '{file_name}'. It's saved in your "
                                             "Creality Cloud files, so you can print it from there. Check the printer "
                                             "is online (CrealityBridge printers need the latest bridge)."),
                            })
                            orca_notify("warning", f"{printer}: didn't confirm it got the file. "
                                                   f"It's in your Creality Cloud files ({file_name})")
                    elif queue_only:
                        gcode_id = ""
                        try:
                            gcode_id = commit_res.get("result", {}).get("list", [])[0].get("id", "")
                        except Exception:
                            pass
                        if not gcode_id:
                            raise RuntimeError("Cloud library commit succeeded, but did not return a gcodeId.")
                        try:
                            fils = [{"index": f["index"], "type": f["type"], "color": f["color"]}
                                    for f in gcode_filaments(active_target_gcode)]
                        except Exception:
                            fils = []
                        try:
                            n = add_to_workbench_queue(send_device, gcode_id, file_name, fils)
                        except (ValueError, TimeoutError) as exc:
                            raise RuntimeError(f"'{file_name}' is in your Creality Cloud files, but it couldn't go "
                                               f"in the queue: {exc}")
                        page_instance.post_message({
                            "type": "upload_result",
                            "success": True,
                            "headline": (f"Queued! '{file_name}' is number {n} in {printer}'s queue. Start it from "
                                         "Creality Cloud Workbench when the bed is clear."),
                        })
                    else:
                        page_instance.post_message({
                            "type": "upload_result",
                            "success": True,
                            "headline": f"Upload Complete! '{file_name}' saved to Cloud Library.",
                        })
                except UploadCancelled:
                    if stage.get("printing"):
                        headline = f"Stopped waiting. {PRINT_SENT_ONCE_MSG}"
                    elif stage.get("sending") or stage.get("preparing"):
                        headline = (f"Cancelled. Nothing will print. The printer may still finish downloading "
                                    f"'{file_name}' into its files, and it's in your Creality Cloud files.")
                    elif stage["saved"]:
                        headline = (f"Cancelled before anything reached the printer. '{file_name}' is in your "
                                    "Creality Cloud files; delete it there if you don't want it.")
                    else:
                        headline = "Cancelled. Nothing was uploaded."
                    page_instance.post_message({"type": "upload_result", "success": True, "warning": True,
                                                "cancelled": True, "headline": headline})
                except Exception as e:
                    page_instance.post_message({"type": "upload_result", "success": False, "error": str(e)})
                    if device_id or send_only:
                        orca_notify("error", f"Cloud Uploader: sending to {printer} failed. {e}")
                    log(f"[Cloud Uploader] Upload failed: {type(e).__name__}: {str(e)[:500]}")
                finally:
                    page_instance._uploading = False

            self._uploading = True
            try:
                threading.Thread(target=worker_task, daemon=True).start()
            except Exception as e:
                self._uploading = False
                self.post_message({"type": "upload_result", "success": False, "error": str(e)})


@orca.plugin
class CrealityCloudPlugin(orca.base):
    def register_capabilities(self):
        # Files: only OrcaSlicer's sliced-plate folder plus "<folder>\\*" (the folder and
        # everything in it). Read for the G-code; write for the post-processed copy that is
        # uploaded. Plugin storage is inside OrcaSlicer's data folder and needs no permission.
        scoped_paths = _scoped_temp_roots()
        data = str(wb_data_dir())   # Workbench's queue, for "Add to Workbench queue" (kept on reinstall)
        orca.request_permissions(
            fs_read=scoped_paths,
            fs_readwrite=scoped_paths + [data, os.path.join(data, "*")],
            network_http=DEFAULT_ALLOWED_HOSTS,
            network_socket=["127.0.0.1", "localhost"],
            threading=True,
        )
        orca.register_capability(CrealityCloudUploaderPage)