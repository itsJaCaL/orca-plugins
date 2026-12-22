# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Creality Cloud Workbench"
# description = "All your Creality Cloud printers in one OrcaSlicer tab: live status, CFS colours, printer files, history, controls, macro buttons and G-code. Unofficial, not affiliated with Creality."
# author = "JaCaL"
# version = "1.7.0"
# ///
"""Creality Cloud Workbench for OrcaSlicer (v1.7.0).

One tab for every printer on your Creality Cloud account: live status, temperatures,
progress and time left, CFS slot colours, the files stored on each printer, your print
history and 7/30/90-day stats, printer controls (home, move, pause/resume, cancel, temps,
fans, speed, flow, light, skip an object), saved macro buttons, a G-code box, and an
optional camera, bed mesh and Klipper message view for printers on your own network.

Plugin type: Pages tab. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import base64
import email.utils
import gzip
import hashlib
import hmac
import http.cookiejar
import http.server
import ipaddress
import json
import math
import os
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
from pathlib import Path

try:
    import orca
except ImportError:
    orca = None

VERSION = "1.7.0"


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
    # The tab
    "Made by JaCaL. Not made by, or affiliated with, Creality.": "Feito por JaCaL. Não é feito pela Creality nem tem ligação com ela.",
    "Unofficial": "Não oficial",
    "🖨 Printers": "🖨 Impressoras",
    "Send one sliced plate to one printer or several at once, or add it to their queues": "Envie uma placa fatiada para uma ou várias impressoras de uma vez, ou coloque-a nas filas delas",
    "📤 Send to printers": "📤 Enviar às impressoras",
    "🕘 History": "🕘 Histórico",
    "📊 Stats": "📊 Estatísticas",
    "Refresh now": "Atualizar agora",
    "⟳ Refresh": "⟳ Atualizar",
    "Sign In": "Entrar",
    "1 · Sliced plate": "1 · Placa fatiada",
    "⟳ Find plates": "⟳ Procurar placas",
    "Slice in OrcaSlicer first. Workbench sends the G-code Orca made. If you use post-processing plugins, send with Cloud Uploader instead.": "Fatie no OrcaSlicer primeiro. O Workbench envia o G-code que o Orca gerou. Se você usa plugins de pós-processamento, envie com o Cloud Uploader.",
    "2 · Printers": "2 · Impressoras",
    "· tick one or several: it's uploaded once and sent to all of them": "· marque uma ou várias: o arquivo é enviado uma vez e vai para todas",
    "Print straight away, or line it up in each printer's queue": "Imprimir na hora ou colocar na fila de cada impressora",
    "Print now": "Imprimir agora",
    "Add to each printer's queue": "Adicionar à fila de cada impressora",
    "Tick every ready match": "Marcar todas as prontas compatíveis",
    "Clear": "Limpar",
    'Only online, ready printers can be ticked. "Tick every ready match" picks the ones whose model matches the plate.': 'Só dá para marcar impressoras on-line e prontas. "Marcar todas as prontas compatíveis" escolhe as que têm o modelo da placa.',
    "3 · Print": "3 · Imprimir",
    "File name": "Nome do arquivo",
    "Print": "Imprimir",
    "Cancel": "Cancelar",
    "Every printer": "Todas as impressoras",
    "Every result": "Todos os resultados",
    "Done": "Concluída",
    "Failed": "Falhou",
    "Cancelled": "Cancelada",
    "Printing": "Imprimindo",
    "Idle": "Livre",
    "Problem": "Problema",
    "Waiting": "Aguardando",
    "No result": "Sem resultado",
    "State {n}": "Estado {n}",
    "Load more": "Carregar mais",
    "Loading…": "Carregando…",
    "Controls go to the printer through Creality Cloud, the same way Creality's app sends them. Unofficial, not affiliated with Creality.": "Os comandos vão para a impressora pela Creality Cloud, do mesmo jeito que o app da Creality os envia. Não oficial, sem ligação com a Creality.",
    "Opens Creality Cloud's own printer page in your web browser. Its live view works there for printers with a Creality camera or CrealityBridge video.": "Abre a página da impressora na própria Creality Cloud, no seu navegador. A imagem ao vivo funciona lá para impressoras com câmera da Creality ou vídeo do CrealityBridge.",
    "Creality Cloud account": "Conta da Creality Cloud",
    "Sign in with Google, Apple, Facebook, X or email": "Entrar com Google, Apple, Facebook, X ou e-mail",
    "Waiting for you to finish signing in in your web browser… If it didn't open, copy this link into it:": "Aguardando você terminar de entrar no navegador… Se ele não abriu, copie este link nele:",
    "or with your Creality password": "ou com a sua senha da Creality",
    "Email": "E-mail",
    "Password": "Senha",
    "Sign in": "Entrar",
    "Sign out": "Sair",
    # Printer cards
    "All": "Todos",
    "Signed in": "Conectado",
    "Signed in.": "Conectado.",
    "Signed in as {name}.": "Conectado como {name}.",
    "Sign in to see your printers": "Entre para ver suas impressoras",
    "Use the same Creality Cloud account as the Creality app.": "Use a mesma conta da Creality Cloud do app da Creality.",
    "CFS slots": "Slots do CFS",
    "Paused": "Pausada",
    "Error": "Erro",
    "Error code {code}": "Erro código {code}",
    "Complete": "Concluída",
    "Offline": "Off-line",
    "Camera on your network: open the printer to watch": "Câmera na sua rede: abra a impressora para assistir",
    "Open {name}": "Abrir {name}",
    "Chamber": "Câmara",
    "Nozzle": "Bico",
    "Bed": "Mesa",
    "{n} file{s} on the printer": "{n} arquivo{s} na impressora",
    "{n} file on the printer": "{n} arquivo na impressora",
    "Run during print?": "Executar durante a impressão?",
    "This printer": "Esta impressora",
    "All printers": "Todas as impressoras",
    "Delete": "Excluir",
    "No macros yet. Add one below and it shows as a button on this printer's card (in Control) and in this window.": "Nenhuma macro ainda. Adicione uma abaixo e ela aparece como botão no cartão desta impressora (em Controle) e nesta janela.",
    "Any G-code or macro name, one per line. For example: G28, M105, CLEAN_NOZZLE": "Qualquer G-code ou nome de macro, um por linha. Por exemplo: G28, M105, CLEAN_NOZZLE",
    "Button name, e.g. Clean nozzle": "Nome do botão, ex.: Limpar bico",
    "G-code or macro, one command per line": "G-code ou macro, um comando por linha",
    "Send to {name}": "Enviar para {name}",
    "Nothing comes back from the printer: Creality Cloud only confirms it got the command.": "A impressora não responde nada: a Creality Cloud só confirma que recebeu o comando.",
    "Saved macros": "Macros salvas",
    "Only {name}": "Só {name}",
    "Save macro": "Salvar macro",
    "Put back in the box": "Devolver à caixa",
    "▶ Resume": "▶ Retomar",
    "⏸ Pause": "⏸ Pausar",
    "Really cancel?": "Cancelar mesmo?",
    "✖ Cancel": "✖ Cancelar",
    "Moving and homing are off while a print is running.": "Mover e fazer home ficam desligados enquanto uma impressão está rodando.",
    "Nozzle {a} · Bed {b}": "Bico {a} · Mesa {b}",
    "Z up (nozzle away from bed)": "Z para cima (bico longe da mesa)",
    "Z down (nozzle toward bed)": "Z para baixo (bico perto da mesa)",
    "Light on": "Luz acesa",
    "Light off": "Luz apagada",
    "Turn the nozzle and bed heaters off": "Desligar o aquecimento do bico e da mesa",
    "Off": "Desligar",
    "Heat": "Aquecer",
    "❄ Cool down": "❄ Esfriar",
    "⌂ All": "⌂ Todos",
    "Step (mm)": "Passo (mm)",
    "Set": "Definir",
    "Case fan": "Ventoinha do gabinete",
    "Side fan": "Ventoinha lateral",
    "Temperature, fan and speed": "Temperatura, ventoinha e velocidade",
    "Part fan": "Ventoinha da peça",
    "Print speed": "Velocidade de impressão",
    "Flow": "Fluxo",
    "Sending…": "Enviando…",
    "Send during print?": "Enviar durante a impressão?",
    "Send to": "Enviar para",
    "Asking the printer…": "Perguntando à impressora…",
    "Skipping": "Pulando",
    "Asking the printer for its files…": "Pedindo à impressora a lista de arquivos…",
    "Asking for older files…": "Pedindo arquivos mais antigos…",
    "Start {name} now?": "Iniciar {name} agora?",
    "✓ Bed is clear: start next": "✓ Mesa livre: iniciar a próxima",
    "📋 Queue": "📋 Fila",
    "· next:": "· próxima:",
    "Waits for you after this print.": "Espera por você depois desta impressão.",
    "From your Creality Cloud files": "Dos seus arquivos na Creality Cloud",
    "On the printer": "Na impressora",
    "✕ Remove": "✕ Remover",
    "Printing now. When it's done and the bed is clear, press start here or on the card.": "Imprimindo agora. Quando terminar e a mesa estiver livre, clique em iniciar aqui ou no cartão.",
    "The printer is offline.": "A impressora está off-line.",
    "Nothing queued. Add prints with": "Nada na fila. Adicione impressões com",
    "＋ Queue": "＋ Fila",
    "in 📁 Files or in 🕘 History, or pick “Add to each printer's queue” in 📤 Send to printers.": "em 📁 Arquivos ou em 🕘 Histórico, ou escolha “Adicionar à fila de cada impressora” em 📤 Enviar às impressoras.",
    "Queue": "Fila",
    "Nothing starts by itself: the next print starts only when you confirm the bed is clear. The queue is saved, so it's still here after Orca restarts.": "Nada começa sozinho: a próxima impressão só começa quando você confirma que a mesa está livre. A fila fica salva, então continua aqui depois que o Orca reinicia.",
    "⬇ Save (opens in your browser)": "⬇ Salvar (abre no navegador)",
    "Close": "Fechar",
    "Look again": "Procurar de novo",
    "Look for time-lapses": "Procurar timelapses",
    "Looking…": "Procurando…",
    "Klipper's moonraker-timelapse videos on your network, and Creality Cloud's list.": "Vídeos do moonraker-timelapse do Klipper na sua rede e a lista da Creality Cloud.",
    "Time-lapses": "Timelapses",
    "Opens it in your web browser, where you can save it": "Abre no navegador, onde você pode salvar",
    "▶ Play": "▶ Reproduzir",
    "⬇ Save": "⬇ Salvar",
    "No time-lapses found for this printer.": "Nenhum timelapse encontrado para esta impressora.",
    "Klipper printers: set the printer's address in 📡 Network & mesh to see its moonraker-timelapse videos here.": "Impressoras Klipper: informe o endereço da impressora em 📡 Rede e malha para ver aqui os vídeos do moonraker-timelapse.",
    "Orca's page can't play this video here. Press ⬇ Save to watch it in your web browser.": "A página do Orca não consegue reproduzir este vídeo aqui. Clique em ⬇ Salvar para assistir no navegador.",
    "Starting…": "Iniciando…",
    "the printer": "a impressora",
    "Starting {name} on {printer}…": "Iniciando {name} em {printer}…",
    "Ready": "Pronta",
    "Show controls on every printer": "Mostrar os controles em todas as impressoras",
    "Control": "Controle",
    "Small camera pictures on the cards (printers with a camera on your network)": "Imagens pequenas da câmera nos cartões (impressoras com câmera na sua rede)",
    "Cameras": "Câmeras",
    "On: pop-ups inside Orca's window when a print finishes, fails or pauses (a JKS prompt or a filament runout pauses too). Workbench checks once a minute while this is on, even with this tab closed.": "Ligado: avisos dentro da janela do Orca quando uma impressão termina, falha ou pausa (um aviso do JKS ou o fim do filamento também pausam). O Workbench verifica uma vez por minuto enquanto isto estiver ligado, mesmo com esta aba fechada.",
    "Off: pop-ups inside Orca's window when a print finishes, fails or pauses (a JKS prompt or a filament runout pauses too). Workbench checks once a minute while this is on, even with this tab closed.": "Desligado: avisos dentro da janela do Orca quando uma impressão termina, falha ou pausa (um aviso do JKS ou o fim do filamento também pausam). O Workbench verifica uma vez por minuto enquanto isto estiver ligado, mesmo com esta aba fechada.",
    "{state}: pop-ups inside Orca's window when a print finishes, fails or pauses (a JKS prompt or a filament runout pauses too). Workbench checks once a minute while this is on, even with this tab closed.": "{state}: avisos dentro da janela do Orca quando uma impressão termina, falha ou pausa (um aviso do JKS ou o fim do filamento também pausam). O Workbench verifica uma vez por minuto enquanto isto estiver ligado, mesmo com esta aba fechada.",
    "Alerts on": "Alertas ligados",
    "Alerts off": "Alertas desligados",
    "Alerts {state}": "Alertas {state}",
    "Send one sliced plate to several printers at once, or line it up in their queues": "Envie uma placa fatiada para várias impressoras de uma vez, ou coloque-a nas filas delas",
    "Send to several": "Enviar para várias",
    "No printers here": "Nenhuma impressora aqui",
    "No printers on this account": "Nenhuma impressora nesta conta",
    "Pick another filter above.": "Escolha outro filtro acima.",
    "Add a printer in the Creality Cloud app first.": "Adicione uma impressora no app da Creality Cloud primeiro.",
    "Status": "Situação",
    "Smaller": "Menor",
    "⛶ Bigger": "⛶ Maior",
    "Camera": "Câmera",
    "Camera · {name}": "Câmera · {name}",
    "Connecting…": "Conectando…",
    "From your network. Away from home, use 📹 Creality Cloud ↗ at the top.": "Da sua rede. Fora de casa, use 📹 Creality Cloud ↗ no topo.",
    "Controls": "Controles",
    "Really skip it?": "Pular mesmo?",
    "Skip": "Pular",
    "The printer didn't list any objects (it needs Klipper's exclude_object or a K1/K2).": "A impressora não listou nenhum objeto (precisa do exclude_object do Klipper ou de uma K1/K2).",
    "Skip one failed part and keep printing the rest.": "Pule uma peça que falhou e continue imprimindo o resto.",
    "List objects": "Listar objetos",
    "Objects in this print": "Objetos nesta impressão",
    "CFS (not connected)": "CFS (não conectado)",
    "(not connected)": "(não conectado)",
    "Humidity {n}%": "Umidade {n}%",
    "Loaded": "Carregado",
    "Empty": "Vazio",
    "Box {n}": "Caixa {n}",
    "Print this file": "Imprimir este arquivo",
    "The printer must be online and not printing": "A impressora precisa estar on-line e sem imprimir",
    "Start print?": "Iniciar impressão?",
    "▶ Print": "▶ Imprimir",
    "Add to the end of this printer's queue": "Adicionar ao fim da fila desta impressora",
    "Find a file": "Procurar um arquivo",
    "Reads 60 files at a time, 5 per trip through the cloud.": "Lê 60 arquivos por vez, 5 por viagem pela nuvem.",
    "The printer hasn't reported any files.": "A impressora não informou nenhum arquivo.",
    "Offline.": "Off-line.",
    "Show 60 more": "Mostrar mais 60",
    "Older files, 5 per trip: about a minute.": "Arquivos mais antigos, 5 por viagem: cerca de um minuto.",
    "Files on the printer ({n})": "Arquivos na impressora ({n})",
    "⟳ Ask the printer": "⟳ Perguntar à impressora",
    "🎮 Controls": "🎮 Controles",
    "🌡 Temps, fans, speed": "🌡 Temperaturas, ventoinhas, velocidade",
    "📁 Files": "📁 Arquivos",
    "🎞 Time-lapses": "🎞 Timelapses",
    "⌨ Macros & G-code": "⌨ Macros e G-code",
    "📡 Network & mesh": "📡 Rede e malha",
    "set up": "configurar",
    "On your network (optional)": "Na sua rede (opcional)",
    "Type the address you use for Fluidd, Mainsail or the printer's web page to add its camera, bed mesh and Klipper's messages here. Only this PC talks to it, read-only. Stock K1 camera: add": "Digite o endereço que você usa no Fluidd, no Mainsail ou na página web da impressora para trazer aqui a câmera, a malha da mesa e as mensagens do Klipper. Só este PC fala com ela, apenas para leitura. Câmera original da K1: adicione",
    "Connect": "Conectar",
    "Forget": "Esquecer",
    "Prints": "Impressões",
    "Print time": "Tempo de impressão",
    "Filament": "Filamento",
    "Longest": "Mais longa",
    "No bed mesh saved on this printer.": "Nenhuma malha da mesa salva nesta impressora.",
    "(in use)": "(em uso)",
    "Front": "Frente",
    "Range": "Variação",
    "Looking for Klipper and a camera…": "Procurando o Klipper e uma câmera…",
    "📷 Camera offline": "📷 Câmera off-line",
    "Live": "Ao vivo",
    "Camera:": "Câmera:",
    "Pictures every second or so": "Uma imagem a cada segundo, mais ou menos",
    "{a} of {b} loaded": "{a} de {b} carregados",
    # History
    "again on": "de novo em",
    "▶ The bed is clear: start now": "▶ A mesa está livre: iniciar agora",
    "📋 Add to its queue": "📋 Adicionar à fila dela",
    "Uses the same file from your Creality Cloud files. CFS slots are picked again by material and colour, the way 📤 Send does.": "Usa o mesmo arquivo dos seus arquivos na Creality Cloud. Os slots do CFS são escolhidos de novo por material e cor, como o 📤 Enviar faz.",
    "Print the same cloud file again": "Imprimir de novo o mesmo arquivo da nuvem",
    "↻ Print again": "↻ Imprimir de novo",
    "Printed from the printer's own files: use ＋ Queue or ▶ Print in the printer's 📁 Files": "Impresso a partir dos arquivos da própria impressora: use ＋ Fila ou ▶ Imprimir em 📁 Arquivos da impressora",
    "from printer": "da impressora",
    "Nothing matches": "Nada corresponde",
    "No prints yet": "Nenhuma impressão ainda",
    "Change the filters above, or load more.": "Mude os filtros acima ou carregue mais.",
    "Reading your print history…": "Lendo seu histórico de impressões…",
    # Stats
    "The printer never reported how these ended": "A impressora nunca informou como estas terminaram",
    ": Creality Cloud never got the end of these prints, so they count as neither finished nor failed. Hours are what the cloud recorded.": ": a Creality Cloud nunca recebeu o fim destas impressões, então elas não contam como concluídas nem como falhas. As horas são as que a nuvem registrou.",
    ": prints Creality Cloud saved without the printer's name, so Workbench can't tell which of your CrealityBridge printers made them.": ": impressões que a Creality Cloud salvou sem o nome da impressora, então o Workbench não sabe qual das suas impressoras com CrealityBridge as fez.",
    "Printer": "Impressora",
    "Finished": "Concluídas",
    "Hours": "Horas",
    "Printed most": "Mais impresso",
    "Times": "Vezes",
    ", back to": ", desde",
    "Only the newest prints were read, so the 90-day numbers may be low.": "Só as impressões mais recentes foram lidas, então os números de 90 dias podem estar baixos.",
    "From your Creality Cloud print history ({n} prints read).": "Do seu histórico de impressões na Creality Cloud ({n} impressões lidas).",
    "From your Creality Cloud print history ({n} prints read, back to {date}).": "Do seu histórico de impressões na Creality Cloud ({n} impressões lidas, desde {date}).",
    "Updated {t}.": "Atualizado às {t}.",
    "Couldn't add up filament:": "Não foi possível somar o filamento:",
    "Adding up filament…": "Somando o filamento…",
    "🧵 Filament": "🧵 Filamento",
    "Workbench (slicer's figure)": "Workbench (valor do fatiador)",
    "Any": "Qualquer",
    "Any PLA": "Qualquer PLA",
    "{w} has no price yet, so it isn't in the cost. Add prices below.": "{w} ainda não tem preço, então não entra no custo. Adicione os preços abaixo.",
    "Length": "Comprimento",
    "Cost": "Custo",
    "No filament figures for these days yet.": "Ainda não há números de filamento para estes dias.",
    "From {source}": "De {source}",
    "Newest prints": "Impressões mais recentes",
    "When": "Quando",
    "Result": "Resultado",
    ", and ≈ marks {n} print worked out from length (1.75 mm, usual density) because the file had no weight": ", e ≈ marca {n} impressão calculada pelo comprimento (1,75 mm, densidade comum) porque o arquivo não tinha o peso",
    ", and ≈ marks {n} prints worked out from length (1.75 mm, usual density) because the file had no weight": ", e ≈ marca {n} impressões calculadas pelo comprimento (1,75 mm, densidade comum) porque o arquivo não tinha o peso",
    "Month": "Mês",
    "Filament prices, per kg": "Preços do filamento, por kg",
    "Type": "Tipo",
    "Used, 90 days": "Usado, 90 dias",
    "From Orca": "Do Orca",
    "Your price": "Seu preço",
    "Currency sign": "Símbolo da moeda",
    "Your price wins over Orca's preset price. “Any PLA” is used for PLA with no price of its own. Leave a box empty to use Orca's.": "O seu preço vale mais que o preço do perfil do Orca. “Qualquer PLA” é usado para PLA sem preço próprio. Deixe um campo vazio para usar o do Orca.",
    "Where the numbers come from:": "De onde vêm os números:",
    "printers you set up in 📡 Network & mesh give the filament really used, cancelled prints included.": "as impressoras configuradas em 📡 Rede e malha informam o filamento realmente usado, incluindo impressões canceladas.",
    "Other printers count prints sent from Workbench, using the slicer's figure for the whole file.": "As outras impressoras contam as impressões enviadas pelo Workbench, usando o valor do fatiador para o arquivo inteiro.",
    "Other printers count prints sent from Workbench, using the slicer's figure for the whole file{more}.": "As outras impressoras contam as impressões enviadas pelo Workbench, usando o valor do fatiador para o arquivo inteiro{more}.",
    "Creality Cloud's history is used when a record has a weight.": "O histórico da Creality Cloud é usado quando um registro tem o peso.",
    # Send to printers
    "Plate": "Placa",
    "No sliced plates found. Slice in OrcaSlicer, then press Find plates.": "Nenhuma placa fatiada encontrada. Fatie no OrcaSlicer e depois clique em Procurar placas.",
    "unknown printer": "impressora desconhecida",
    "Plate says “{model}”. Only tick it if this plate was sliced for this printer.": "A placa diz “{model}”. Só marque se esta placa foi fatiada para esta impressora.",
    "No printers yet.": "Nenhuma impressora ainda.",
    "Add to queue": "Adicionar à fila",
    "Add to {n} queue": "Adicionar a {n} fila",
    "Add to {n} queue{s}": "Adicionar a {n} fila{s}",
    "({n} not the sliced-for model)": "({n} não é o modelo do fatiamento)",
    "Really start {n} print?": "Iniciar {n} impressão mesmo?",
    "Really start {n} prints?": "Iniciar {n} impressões mesmo?",
    "Really start {n} print? {more}": "Iniciar {n} impressão mesmo? {more}",
    "Really start {n} prints? {more}": "Iniciar {n} impressões mesmo? {more}",
    "Print on printers": "Imprimir nas impressoras",
    "Print on {n} printer": "Imprimir em {n} impressora",
    "Print on {n} printer{s}": "Imprimir em {n} impressora{s}",
    "Tick every match": "Marcar todas as compatíveis",
    "Any printer can be ticked, busy or offline: the print waits in its queue until you say the bed is clear.": "Qualquer impressora pode ser marcada, ocupada ou off-line: a impressão espera na fila até você dizer que a mesa está livre.",
    "Alerts on: Orca pops up a note when a print finishes, fails or pauses.": "Alertas ligados: o Orca mostra um aviso quando uma impressão termina, falha ou pausa.",
    "Alerts off.": "Alertas desligados.",
    # Sign-in and loading
    "Opening your browser…": "Abrindo o navegador…",
    "Signing in…": "Entrando…",
    "Loading your printers…": "Carregando suas impressoras…",
    "Last known": "Último estado conhecido",
    "· updating…": "· atualizando…",
    "Updated": "Atualizado",
    "Your Creality Cloud sign-in may have expired. Sign in again.": "Seu login na Creality Cloud pode ter expirado. Entre de novo.",
    "Couldn't reach Creality Cloud:": "Não foi possível falar com a Creality Cloud:",
    "Stop waiting": "Parar de esperar",
    "Couldn't read your print history:": "Não foi possível ler seu histórico de impressões:",
    "Couldn't ask the printer:": "Não foi possível perguntar à impressora:",
    "so far (newest first)": "até agora (mais recentes primeiro)",
    "{n} files, read {t}.": "{n} arquivos, lidos às {t}.",
    "{n} files so far (newest first), read {t}.": "{n} arquivos até agora (mais recentes primeiro), lidos às {t}.",
    "Your browser opened Creality's login page. Sign in there, then come back here.": "Seu navegador abriu a página de login da Creality. Entre lá e depois volte aqui.",
    "Couldn't open your browser. Copy the link above into it.": "Não foi possível abrir o navegador. Copie o link acima nele.",
    # Messages from the plugin
    "Added to the queue on {names}. Each one starts when you press “Bed is clear: start next” on its card.": "Adicionado à fila em {names}. Cada uma começa quando você clica em “Mesa livre: iniciar a próxima” no cartão dela.",
    "{what} failed: {err}": "{what} falhou: {err}",
    "A send is already running. Wait for it to finish, or cancel it.": "Já tem um envio em andamento. Espere terminar ou cancele.",
    "Network permission declined: {err}": "Permissão de rede negada: {err}",
    "Forgotten.": "Esquecido.",
    "Found {what}.": "Encontrado: {what}.",
    "Klipper (Moonraker) and a camera": "Klipper (Moonraker) e uma câmera",
    "a camera": "uma câmera",
    ". Next in the queue: {name}. Clear the bed, then press Start next.": ". Próxima na fila: {name}. Libere a mesa e depois clique em Iniciar a próxima.",
    "print finished": "impressão concluída",
    "printer error": "erro na impressora",
    "print paused": "impressão pausada",
    "Added to the queue.": "Adicionado à fila.",
    "Already starting a print on this printer.": "Já está iniciando uma impressão nesta impressora.",
    "Browser sign-in cancelled.": "Login pelo navegador cancelado.",
    "Browser sign-in failed: {err}": "Falha ao entrar pelo navegador: {err}",
    "Checking the printer…": "Verificando a impressora…",
    "Could not verify Creality Cloud session after OAuth.": "Não foi possível verificar a sessão da Creality Cloud depois do login.",
    "Couldn't open a local sign-in port ({err}).": "Não foi possível abrir uma porta local para o login ({err}).",
    "Creality API error ({code}): {msg}": "Erro da API da Creality ({code}): {msg}",
    "Creality Cloud didn't answer, so the print may or may not have started. Check the printer before trying again.": "A Creality Cloud não respondeu, então a impressão pode ter começado ou não. Confira a impressora antes de tentar de novo.",
    "Creality Cloud didn't give an upload key.": "A Creality Cloud não deu uma chave de envio.",
    "Creality Cloud didn't keep the file for this print, so it can't be printed again.": "A Creality Cloud não guardou o arquivo desta impressão, então não dá para imprimir de novo.",
    "Creality Cloud didn't say where to upload the file.": "A Creality Cloud não disse para onde enviar o arquivo.",
    "Creality Cloud doesn't have this file any more (it may have been deleted from your cloud files), so it can't be printed again.": "A Creality Cloud não tem mais este arquivo (ele pode ter sido apagado dos seus arquivos na nuvem), então não dá para imprimir de novo.",
    "Creality Cloud saved the file but didn't return its ID.": "A Creality Cloud salvou o arquivo, mas não devolveu o ID dele.",
    "Creality didn't return a login token.": "A Creality não devolveu um token de login.",
    "Enter both email and password.": "Digite o e-mail e a senha.",
    "Fan must be 0 to 100%.": "A ventoinha precisa ficar entre 0 e 100%.",
    "Flow must be 50 to 150%.": "O fluxo precisa ficar entre 50 e 150%.",
    "Getting the file from Creality Cloud…": "Pegando o arquivo na Creality Cloud…",
    "HTTP {code} on {url}: {msg}": "HTTP {code} em {url}: {msg}",
    "Login succeeded but no UID/token was returned.": "O login deu certo, mas nenhum UID/token foi devolvido.",
    "No camera picture at that address.": "Nenhuma imagem de câmera nesse endereço.",
    "No printer can take this plate.": "Nenhuma impressora pode receber esta placa.",
    "No printer is ready for this plate.": "Nenhuma impressora está pronta para esta placa.",
    "Not a picture.": "Não é uma imagem.",
    "Not a time-lapse picture.": "Não é uma imagem de timelapse.",
    "Not an address on your own network.": "Não é um endereço da sua própria rede.",
    "Nothing answered at that address. Check the printer is on, and the address is the one you use for Fluidd, Mainsail or the printer's web page.": "Nada respondeu nesse endereço. Confira se a impressora está ligada e se o endereço é o que você usa no Fluidd, no Mainsail ou na página web da impressora.",
    "Nothing useful answered at that address.": "Nada útil respondeu nesse endereço.",
    "Nothing was started. Creality Cloud didn't accept the file (check state {s}). Please send this message to the plugin author, along with the printer profile you sliced with.": "Nada foi iniciado. A Creality Cloud não aceitou o arquivo (estado da verificação {s}). Envie esta mensagem ao autor do plugin, junto com o perfil de impressora que você usou para fatiar.",
    "Nothing was started. Creality Cloud didn't accept the file (check state {s}, {why}). Please send this message to the plugin author, along with the printer profile you sliced with.": "Nada foi iniciado. A Creality Cloud não aceitou o arquivo (estado da verificação {s}, {why}). Envie esta mensagem ao autor do plugin, junto com o perfil de impressora que você usou para fatiar.",
    "Nothing was started. Creality Cloud didn't give a download link for the file. It's in your Creality Cloud files.": "Nada foi iniciado. A Creality Cloud não deu um link de download para o arquivo. Ele está nos seus arquivos da Creality Cloud.",
    "Nothing was started. Creality Cloud is limiting how often files can be saved, and still said no after 2 minutes. Wait a few minutes, then press Print once.": "Nada foi iniciado. A Creality Cloud está limitando quantas vezes dá para salvar arquivos e ainda recusou depois de 2 minutos. Espere alguns minutos e clique em Imprimir uma vez.",
    "Nothing was started. Creality Cloud says it checked the file (state {s}) but didn't give a download link for the printers. The file is in your Creality Cloud files.": "Nada foi iniciado. A Creality Cloud diz que verificou o arquivo (estado {s}), mas não deu um link de download para as impressoras. O arquivo está nos seus arquivos da Creality Cloud.",
    "Pick a chamber temperature from 0 to 70°C.": "Escolha uma temperatura da câmara entre 0 e 70°C.",
    "Pick a temperature from 0 to {n}°C.": "Escolha uma temperatura entre 0 e {n}°C.",
    "Reading the file's colours for the CFS…": "Lendo as cores do arquivo para o CFS…",
    "Sent {name} to {printer}.": "{name} enviado para {printer}.",
    "Sent {name} to {printer} · CFS {slots}.": "{name} enviado para {printer} · CFS {slots}.",
    "Sent {name} to {printer}{cfs}.": "{name} enviado para {printer}{cfs}.",
    "Sign in failed: {err}": "Falha ao entrar: {err}",
    "Signed in as {name}!": "Conectado como {name}!",
    "Signed in to Creality Cloud!": "Conectado à Creality Cloud!",
    "Signed out.": "Desconectado.",
    "Speed must be 10 to 300%.": "A velocidade precisa ficar entre 10 e 300%.",
    "That can't go in the queue.": "Isso não pode entrar na fila.",
    "That isn't a G-code file.": "Isso não é um arquivo G-code.",
    "That isn't an address on your own network (like 192.168.1.50 or printer.local).": "Isso não é um endereço da sua própria rede (como 192.168.1.50 ou printer.local).",
    "That macro isn't saved any more.": "Essa macro não está mais salva.",
    "That plate's G-code is gone (it may have been re-sliced). Press Find plates.": "O G-code dessa placa sumiu (talvez ela tenha sido fatiada de novo). Clique em Procurar placas.",
    "That port number isn't right.": "Esse número de porta não está certo.",
    "That print isn't in the queue any more.": "Essa impressão não está mais na fila.",
    "That printer isn't on your account any more.": "Essa impressora não está mais na sua conta.",
    "That's too long (max {n} characters).": "Está longo demais (máximo de {n} caracteres).",
    "The answer was too big.": "A resposta veio grande demais.",
    "The camera didn't send a picture.": "A câmera não enviou uma imagem.",
    "The file is too big to read.": "O arquivo é grande demais para ler.",
    "The file's link isn't on Creality Cloud.": "O link do arquivo não é da Creality Cloud.",
    "The printer is downloading the file…": "A impressora está baixando o arquivo…",
    "The printer is downloading the file {pct}…": "A impressora está baixando o arquivo {pct}…",
    "The printer is downloading the file{pct}…": "A impressora está baixando o arquivo{pct}…",
    "The printer said no (HTTP {code}). In Moonraker, add this PC's network to trusted_clients.": "A impressora recusou (HTTP {code}). No Moonraker, adicione a rede deste PC em trusted_clients.",
    "The queue is full ({n} prints).": "A fila está cheia ({n} impressões).",
    "This printer has no cloud ID yet.": "Esta impressora ainda não tem um ID na nuvem.",
    "Type some G-code first.": "Digite algum G-code primeiro.",
    "Type the printer's address, like 192.168.1.50.": "Digite o endereço da impressora, como 192.168.1.50.",
    "Unknown command.": "Comando desconhecido.",
    "Unknown home option.": "Opção de home desconhecida.",
    "Unknown move.": "Movimento desconhecido.",
    "Unknown object.": "Objeto desconhecido.",
    "Unknown printer folder.": "Pasta da impressora desconhecida.",
    "Upload failed (HTTP {code}).": "O envio falhou (HTTP {code}).",
    "Use an address like 192.168.1.50 or http://192.168.1.50:8080/?action=stream.": "Use um endereço como 192.168.1.50 ou http://192.168.1.50:8080/?action=stream.",
    "no reply": "sem resposta",
    "{msg} Use the email & password boxes instead.": "{msg} Use os campos de e-mail e senha.",
    "{name} isn't ready ({state}). Nothing was started.": "{name} não está pronta ({state}). Nada foi iniciado.",
    "{name} isn't ready any more. Nothing was started.": "{name} não está mais pronta. Nada foi iniciado.",
    "offline": "off-line",
    # Printer commands (what the card says after a button)
    "Homing all axes": "Fazendo home de todos os eixos",
    "Homing X and Y": "Fazendo home de X e Y",
    "Homing Z": "Fazendo home de Z",
    "Moving {axis} {step} mm": "Movendo {axis} {step} mm",
    "Pausing": "Pausando",
    "Resuming": "Retomando",
    "Cancelling the print": "Cancelando a impressão",
    "Nozzle to {t}°C": "Bico em {t}°C",
    "Bed to {t}°C": "Mesa em {t}°C",
    "Chamber to {t}°C": "Câmara em {t}°C",
    "Nozzle heater off": "Aquecimento do bico desligado",
    "Bed heater off": "Aquecimento da mesa desligado",
    "Chamber heater off": "Aquecimento da câmara desligado",
    "Nozzle and bed heaters off": "Aquecimento do bico e da mesa desligado",
    "Part fan {n}%": "Ventoinha da peça {n}%",
    "Case fan {n}%": "Ventoinha do gabinete {n}%",
    "Side fan {n}%": "Ventoinha lateral {n}%",
    "Speed {n}%": "Velocidade {n}%",
    "Flow {n}%": "Fluxo {n}%",
    "Starting {name}": "Iniciando {name}",
    "Skipping {name}": "Pulando {name}",
}
# Whole paragraphs with links or code inside, for page elements marked data-i18n="key".
PT_HTML = {
}
BASE_URL = "https://www.crealitycloud.com"

DEFAULT_ALLOWED_HOSTS = [
    "https://www.crealitycloud.com",
    "https://id.creality.com",
    "https://pic2-cdn.creality.com",
    "https://file2-cdn.creality.com",
    # Creality Cloud's file storage (sliced G-code is uploaded here, like Creality Print does).
    "https://file2-creality.oss-accelerate.aliyuncs.com",
    "https://internal-creality-usa.oss-accelerate.aliyuncs.com",
    "https://internal-creality.oss-accelerate.aliyuncs.com",
    "https://creality-usa.oss-accelerate.aliyuncs.com",
]


def log(text: str) -> None:
    """One line in Orca's log/python_*.log. Orca only keeps stderr there, never stdout."""
    try:
        print(text, file=sys.stderr, flush=True)
    except Exception:
        pass


TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><rect x="172" y="172" width="304" height="304" rx="64" fill="none" stroke="#d8b4fe" stroke-width="62"/><rect x="548" y="172" width="304" height="304" rx="64" fill="none" stroke="#a855f7" stroke-width="62"/><path d="M618 386H782" stroke="#a855f7" stroke-width="43" stroke-linecap="round"/><path d="M618 386H738" stroke="#d8b4fe" stroke-width="43" stroke-linecap="round"/><rect x="172" y="548" width="304" height="304" rx="64" fill="none" stroke="#a855f7" stroke-width="62"/><path d="M242 762H406" stroke="#a855f7" stroke-width="43" stroke-linecap="round"/><path d="M242 762H302" stroke="#d8b4fe" stroke-width="43" stroke-linecap="round"/><rect x="548" y="548" width="304" height="304" rx="64" fill="none" stroke="#a855f7" stroke-width="62"/><path d="M618 762H782" stroke="#a855f7" stroke-width="43" stroke-linecap="round"/><path d="M618 762H768" stroke="#d8b4fe" stroke-width="43" stroke-linecap="round"/><path d="M324 223.28 L416 276.64 L324 330 L232 276.64 Z" fill="#d8b4fe"/><path d="M232 276.64 L324 330 L324 435.8 L232 382.44 Z" fill="#a855f7"/><path d="M324 330 L416 276.64 L416 382.44 L324 435.8 Z" fill="#7e22ce"/></svg>"""

# ------------------------------------------------------------------
# HTTP & Creality Cloud API Helpers
# ------------------------------------------------------------------

class _ExactHeaderKey(str):
    def capitalize(self):
        return self

    def title(self):
        return self


def ensure_hosts_approved_on_ui_thread(host_urls: list[str]) -> None:
    for host_url in host_urls:
        clean_host = host_url.strip().rstrip("/")
        if clean_host:
            sys.audit("urllib.Request", clean_host, None, {}, "GET")


def build_cxy_headers(uid: str = "", token: str = "", duid: str = "") -> dict:
    raw = {
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "__CXY_APP_ID_": "creality_model",
        "__CXY_APP_VER_": "7.3.28",
        "__CXY_OS_LANG_": "0",
        "__CXY_DUID_": duid or str(uuid.uuid4()),
        "__CXY_OS_VER_": platform.system(),
        "__CXY_PLATFORM_": "14",
        "__CXY_REQUESTID_": str(uuid.uuid4()),
        "Origin": BASE_URL,
        "Referer": BASE_URL + "/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }
    if uid:
        raw["__CXY_UID_"] = str(uid)
    if token:
        raw["__CXY_TOKEN_"] = str(token)
        raw["Cookie"] = f"cre-token={token}; model_token={token}; model_user_id={uid}"
    return {_ExactHeaderKey(k): v for k, v in raw.items()}


def cxy_post_json(path: str, payload: dict, uid: str = "", token: str = "", duid: str = "") -> dict:
    url = f"{BASE_URL}{path}"
    body = json.dumps(payload).encode("utf-8")
    headers = build_cxy_headers(uid, token, duid)
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", "ignore")
        raise RuntimeError(f"HTTP {exc.code} on {path}: {err_body[:240]}") from exc

    code = data.get("code")
    if code not in (0, None):
        raise RuntimeError(f"Creality API error ({code}): {data.get('msg') or 'Request failed'}")
    return data


# ------------------------------------------------------------------
# Creality Cloud sign-in (same code as the Model Browser and Uploader)
# ------------------------------------------------------------------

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

    # Step 2: OAuth2 authorize -> exchange for crealitycloud.com model_token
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
            cxy_post_json("/api/cxy/v2/common/getOssInfo", {}, uid, candidate_token, duid)
            return uid, candidate_token
        except Exception:
            continue

    raise RuntimeError("Could not verify Creality Cloud session after OAuth.")




# ---------------------------------------------------------
# BROWSER SIGN-IN (Google / Apple / Facebook / X / email)
# Shared block: keep identical in the Uploader and the Cloud Browser.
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
                    ("#00e676", "Signed in to Creality Cloud", "You can close this tab and go back to OrcaSlicer.")
                    if ok else
                    ("#e74c3c", "Sign-in didn't finish", "Go back to OrcaSlicer and try again.")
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


def fetch_cxy_user_profile(uid: str, token: str, duid: str) -> tuple[str, str]:
    """Best-effort fetch of Creality Cloud (nickname, avatar_url)."""
    if not uid or not token:
        return "", ""
    for path, payload in (
        ("/api/cxy/v2/user/info", {"userId": uid}),
        ("/api/cxy/v2/user/getInfo", {"userId": uid}),
        ("/api/cxy/account/v2/getUserInfo", {}),
    ):
        try:
            res = cxy_post_json(path, payload, uid, token, duid)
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

# ------------------------------------------------------------------
# Workbench data (read-only: lists and status, never printer commands)
# ------------------------------------------------------------------

PRINTER_STATES = {0: "Idle", 1: "Printing", 2: "Complete", 3: "Error", 4: "Cancelled", 5: "Paused"}
# History / job printState (Creality's PrintState list, numbered from 1).
HISTORY_STATES = {1: "Printing", 2: "Done", 3: "Failed", 4: "Cancelled", 5: "Problem", 6: "Waiting"}

# Orca pop-ups when a printer changes state. While the tab's own 5-second refresh runs, its results are used
# (no extra requests). When it stops (tab never opened, or Orca pauses a hidden page), the plugin checks
# by itself once every WATCH_SECONDS: one printer-list call plus one status call, for all printers.
WATCH_SECONDS = 60
NOTIFY_STATES = {"Complete": ("regular", "print finished"),
                 "Error": ("error", "printer error"),
                 "Paused": ("warning", "print paused")}


def orca_notify(level: str, text: str) -> None:
    """Show an Orca pop-up (plater notification). level: "regular", "warning" or "error".
    Older Orca builds without push_notification just get a line in the log, never an error."""
    name = {"error": "ErrorNotificationLevel", "warning": "WarningNotificationLevel"}.get(
        level, "RegularNotificationLevel")
    try:
        ui = orca.host.ui
        lv = getattr(getattr(ui, "NotificationLevel", None), name, None) or getattr(ui, name, None)
        if lv is None:
            raise AttributeError(name)
        ui.push_notification(lv, text)
    except Exception as exc:
        log(f"[Workbench] {level}: {text} (no Orca pop-up: {exc})")


class StateWatcher:
    """Remembers each printer's last online state and pops up one Orca notification when it changes to
    Complete, Error or Paused. The first state seen for a printer (e.g. at startup) is only remembered.
    Going offline isn't a change, so Complete -> offline -> Complete stays quiet."""

    def __init__(self, notify=orca_notify, enabled=lambda: True, extra=lambda dn, label: ""):
        self._lock = threading.Lock()
        self._last = {}  # deviceName -> (label, file name)
        self._notify = notify
        self._enabled = enabled   # the 🔔 Alerts switch: states are still remembered while it's off
        self._extra = extra       # more text for a note, e.g. what's next in the printer's queue

    def feed(self, printers) -> list:
        notes = []
        with self._lock:
            for p in printers or []:
                dn = p.get("deviceName") if isinstance(p, dict) else None
                if not dn or not p.get("online"):
                    continue
                label = p.get("label")
                prev = self._last.get(dn)
                file_name = p.get("file") or (prev[1] if prev else "")
                self._last[dn] = (label, file_name)
                if prev is None or prev[0] == label or label not in NOTIFY_STATES:
                    continue
                level, what = NOTIFY_STATES[label]
                what = tr(what)   # the pop-up follows the tab's language; names and file names stay
                if label == "Error" and p.get("error"):
                    what += f" {p['error']}"
                notes.append((level, f"{p.get('name') or tr('Printer')}: {what}"
                                     + (f" ({file_name})" if file_name else "") + (self._extra(dn, label) or "")))
        if not self._enabled():
            return []
        for level, text in notes:
            self._notify(level, text)
        return notes


def _num(value, default=None):
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value, default=0):
    n = _num(value)
    return default if n is None else int(n)


def _hex_colour(c) -> str:
    """CFS colours come as #AARRGGBB, #0RRGGBB or #RRGGBB; return #RRGGBB (or "")."""
    c = str(c or "").strip().lstrip("#")
    return ("#" + c[-6:].upper()) if len(c) >= 6 else ""


def parse_printer_files(fileinfo) -> list[dict]:
    """retGcodeFileInfo.fileinfo = "/local:name.gcode:size:mtime;..." -> list of files, newest first."""
    out = []
    for entry in str(fileinfo or "").split(";"):
        entry = entry.strip()
        if not entry:
            continue
        folder, _, rest = entry.partition(":")
        parts = rest.rsplit(":", 2)
        if len(parts) != 3:
            continue
        name, size, mtime = parts
        out.append({"folder": folder, "name": name, "size": _int(size), "mtime": _int(mtime)})
    out.sort(key=lambda f: f["mtime"], reverse=True)
    return out


def parse_cfs(boxs) -> list[dict]:
    """boxsInfo.materialBoxs -> [{id, humidity, temp, slots: [{label, type, colour, name, percent, loaded}]}]."""
    boxes = []
    if not isinstance(boxs, dict):
        return boxes
    for box in boxs.get("materialBoxs") or []:
        if not isinstance(box, dict):
            continue
        bid = _int(box.get("id"), 0)
        slots = []
        for m in box.get("materials") or []:
            if not isinstance(m, dict):
                continue
            idx = _int(m.get("id"), 0)
            colour = _hex_colour(m.get("color"))
            ftype = str(m.get("type") or "")
            slots.append({
                "label": f"{bid}{'ABCD'[idx] if 0 <= idx < 4 else idx}",
                "type": ftype,
                "colour": colour,
                "name": str(m.get("name") or ""),
                "vendor": str(m.get("vendor") or ""),
                "percent": _int(m.get("percent"), 0),
                "loaded": bool(colour or ftype),
            })
        boxes.append({"id": bid, "humidity": _num(box.get("humidity")), "temp": _num(box.get("temp")),
                      "type": _int(box.get("type"), 0), "slots": slots})
    return boxes


def live_values(d: dict) -> dict:
    """A printer's live values. A key can be in both lists (e.g. "state"); keep whichever was updated last."""
    live, stamp = {}, {}
    for a in list(d.get("iotAttr") or []) + list(d.get("iotTelemetry") or []):
        if isinstance(a, dict) and a.get("key"):
            ts = _int(a.get("lastUpdateTs"), 0)
            if a["key"] not in live or ts >= stamp[a["key"]]:
                live[a["key"]], stamp[a["key"]] = a.get("value"), ts
    return live


def normalize_printer(d: dict) -> dict:
    live = live_values(d)
    dtype = d.get("deviceType") if isinstance(d.get("deviceType"), dict) else {}
    # "connect" can stay 1 after a printer drops off; "active" and deviceState -1 say it's gone.
    online = (_int(d.get("connect"), 0) == 1 and live.get("active") is not False
              and _int(d.get("deviceState"), 0) != -1)
    state = _int(live.get("state"), 0)
    label = PRINTER_STATES.get(state, f"State {state}") if online else "Offline"
    file_name = str(live.get("printFileName") or live.get("filename") or "")
    if not file_name and str(live.get("print") or "").startswith("http"):
        file_name = urllib.parse.unquote(str(live.get("print")).split("?")[0].rsplit("/", 1)[-1])
    err = d.get("deviceErrorCode")
    if not err and isinstance(live.get("err"), dict):
        err = live["err"].get("errcode") or live["err"].get("code")
    files_info = live.get("retGcodeFileInfo") if isinstance(live.get("retGcodeFileInfo"), dict) else {}
    # Targets: the stock K2 and CrealityBridge report them as nozzleTemp2 / bedTemp2 / boxTemp2,
    # older printers as targetNozzleTemp / targetBedTemp(0).
    first = lambda *keys: next((live[k] for k in keys if live.get(k) not in (None, "")), None)
    chamber_heater = "boxTemp2" in live
    led = first("led_state", "lightSw")
    return {
        "deviceName": str(d.get("deviceName") or ""),
        "tbId": str(d.get("tbId") or ""),
        "name": str(d.get("aliasName") or live.get("deviceName") or d.get("model") or "Printer"),
        "model": str(d.get("model") or dtype.get("name") or live.get("model") or ""),
        "thumbnail": str(dtype.get("thumbnail") or ""),
        "online": online,
        "state": state,
        "label": label,
        "error": _int(err, 0),
        "progress": max(0, min(100, _int(live.get("printProgress"), 0))),
        "timeLeft": _int(live.get("printLeftTime"), 0),
        "jobTime": _int(live.get("printJobTime"), 0),
        "layer": _int(live.get("layer"), 0),
        "totalLayer": _int(live.get("TotalLayer") or live.get("totalLayer"), 0),
        "file": file_name,
        "nozzle": _num(live.get("nozzleTemp")),
        "nozzleTarget": _num(first("targetNozzleTemp", "nozzleTemp2")),
        "bed": _num(first("bedTemp", "bedTemp0")),
        "bedTarget": _num(first("targetBedTemp", "targetBedTemp0", "bedTemp2")),
        "chamber": _num(live.get("boxTemp")) if dtype.get("cavityTemperature") or chamber_heater else None,
        "chamberTarget": _num(live.get("boxTemp2")) if chamber_heater else None,
        "chamberHeater": chamber_heater,
        "speed": _int(live.get("curFeedratePct") or live.get("printSpeed"), 0),
        "flow": _int(live.get("curFlowratePct"), 0),
        "fan": _num(first("modelFanPct", "fanSpeed")),
        "caseFan": _num(live.get("caseFanPct")),
        "auxFan": _num(live.get("auxiliaryFanPct")),
        "led": None if led is None else _int(led, 0) > 0,
        "printStart": _int(live.get("printStartTime"), 0),
        "filamentM": _num(live.get("FilamentLen")),
        "position": str(live.get("curPosition") or ""),
        "multicolor": bool(dtype.get("multicolor")),
        "cfsConnected": _int(live.get("cfsConnect"), 0) == 1,
        "cfs": parse_cfs(live.get("boxsInfo")),
        "files": parse_printer_files(files_info.get("fileinfo")),
        "video": _int(d.get("video"), 0) == 1,
        "size": [dtype.get("xSize"), dtype.get("ySize"), dtype.get("zSize")],
        "lastConnect": _int(live.get("lastConnectTime"), 0),
    }


def fetch_devices(uid: str, token: str, duid: str) -> list[dict]:
    """The printers on the account (names, models, pictures), without live status."""
    res = cxy_post_json("/api/rest/print/cluster/ctl/getAvailableDevices",
                        {"page": 1, "pageSize": 100, "includeMatched": True}, uid, token, duid)
    return [d for d in ((res.get("result") or {}).get("list") or []) if isinstance(d, dict) and d.get("deviceName")]


DEVICE_LIST_S = 90      # the printer list rarely changes: ask for it again after this long (or on ⟳ Refresh)


class DeviceCache:
    """Keeps the account's printer list for DEVICE_LIST_S, so a refresh is one status call instead of two."""

    def __init__(self, fetch=fetch_devices, clock=time.time):
        self._fetch, self._clock = fetch, clock
        self._lock = threading.Lock()
        self._key, self._at, self._devices = None, 0.0, []

    def get(self, uid: str, token: str, duid: str, fresh: bool = False) -> list[dict]:
        with self._lock:
            if not fresh and self._key == (uid, token) and self._clock() - self._at < DEVICE_LIST_S:
                return list(self._devices)
        devices = self._fetch(uid, token, duid)
        with self._lock:
            self._key, self._at, self._devices = (uid, token), self._clock(), list(devices)
        return list(devices)

    def forget(self):
        with self._lock:
            self._key, self._at, self._devices = None, 0.0, []


def fetch_printers(uid: str, token: str, duid: str, devices: list[dict] | None = None) -> list[dict]:
    """Every printer on the account with its live status (one pollState call for all)."""
    if devices is None:
        devices = fetch_devices(uid, token, duid)
    if not devices:
        return []
    poll = cxy_post_json("/api/rest/print/cluster/devices/pollState",
                         {"dnList": [d["deviceName"] for d in devices]}, uid, token, duid)
    live = {p.get("deviceName"): p for p in (poll.get("result") or []) if isinstance(p, dict)}
    out = [normalize_printer({**d, **live.get(d["deviceName"], {})}) for d in devices]
    order = {"Printing": 0, "Paused": 1, "Error": 2, "Complete": 3, "Cancelled": 4, "Idle": 5, "Offline": 9}
    out.sort(key=lambda p: (order.get(p["label"], 6), p["name"].lower()))
    return out


def printer_names(printers: list[dict]) -> dict:
    """deviceName -> name, plus "model:<model>" -> name when only one printer is that model
    (history records often carry just the model)."""
    names = {p["deviceName"]: p["name"] for p in printers}
    models = {}
    for p in printers:
        models.setdefault(p["model"], []).append(p["name"])
    names.update({"model:" + m: n[0] for m, n in models.items() if len(n) == 1})
    return names


HISTORY_STALE_S = 4 * 86400   # a record still "Printing" after 4 days never got its result


def history_printer_name(dn: str, model: str, names: dict) -> str:
    """Your name for the printer. A record that can't be matched to one of your printers only carries the
    model, which for CrealityBridge is "Raspberrypi" (it joins Creality Cloud as a Raspberry Pi device)."""
    if names.get(dn):
        return names[dn]
    if names.get("model:" + model):
        return names["model:" + model]
    return "Raspberry Pi (CrealityBridge)" if model.lower().replace(" ", "") == "raspberrypi" else model


def record_gcode_id(r: dict) -> str:
    """The Creality Cloud file a history record was printed from ("" when it came from the printer's own files)."""
    gi = r.get("gcodeInfo") if isinstance(r.get("gcodeInfo"), dict) else {}
    for v in (r.get("gcodeId"), gi.get("id"), gi.get("gcodeId")):
        if v not in (None, "", 0, "0") and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(v)):
            return str(v)
    return ""


_WEIGHT_KEYS = ("filamentweight", "totalweight", "materialweight", "consumablesweight", "usedweight", "weight")


def record_grams(r: dict):
    """Filament weight in grams if the record has one (not every printer reports it). None = not known."""
    gi = r.get("gcodeInfo") if isinstance(r.get("gcodeInfo"), dict) else {}
    for src in (r, gi):
        for key in _WEIGHT_KEYS:
            for k, v in src.items():
                if str(k).lower() == key:
                    n = _num(v)
                    if n is not None and 0 < n < 100_000:
                        return round(n, 2)
    return None


def fetch_history(uid: str, token: str, duid: str, page: int, names: dict) -> dict:
    res = cxy_post_json("/api/cxy/v3/print/record/list",
                        {"page": page, "pageSize": 20, "printState": 0}, uid, token, duid)
    result = res.get("result") or {}
    items = []
    for r in result.get("list") or []:
        if not isinstance(r, dict):
            continue
        state = _int(r.get("printState"), 0)
        printer = r.get("printer") if isinstance(r.get("printer"), dict) else {}
        dn = str(r.get("deviceName") or "")
        start = _int(r.get("printStartTime"), 0)
        label = HISTORY_STATES.get(state, "No result")
        if label in ("Printing", "Waiting") and start and time.time() - _secs(start) > HISTORY_STALE_S:
            label = "No result"     # the printer never reported how it ended
        items.append({
            "name": str(r.get("name") or (r.get("gcodeInfo") or {}).get("name") or "Print"),
            "thumbnail": str(r.get("thumbnailUrl") or ""),
            "start": start,
            "end": _int(r.get("printEndTime"), 0),
            "jobTime": _int(r.get("printJobTime"), 0),
            "state": state,
            "label": label,
            "error": _int(r.get("printErr"), 0),
            "printer": history_printer_name(dn, str(printer.get("name") or ""), names),
            "model": str(printer.get("name") or ""),
            "dn": dn,
            "gcodeId": record_gcode_id(r),
            "grams": record_grams(r),
        })
    total = _int(result.get("count") or result.get("totalCount") or result.get("total"), 0)
    return {"items": items, "page": page, "total": total, "more": len(items) >= 20}


STATS_WINDOWS = (7, 30, 90)
STATS_MAX_PAGES = 15        # 300 prints: enough for 90 days on most farms, and quick to read


def _secs(ts) -> int:
    ts = _int(ts, 0)
    return ts // 1000 if ts > 10**12 else ts


def history_stats(items: list[dict], now: float) -> dict:
    """7/30/90-day totals from print history records: prints, finished, failed, cancelled, hours,
    per printer and the most-printed files. A print still running counts as a print but not as finished."""
    out = {}
    for days in STATS_WINDOWS:
        since = now - days * 86400
        rows = [h for h in items if _secs(h.get("start")) >= since]
        done = sum(1 for h in rows if h.get("label") == "Done")
        failed = sum(1 for h in rows if h.get("label") in ("Failed", "Problem"))
        cancelled = sum(1 for h in rows if h.get("label") == "Cancelled")
        ended = done + failed + cancelled
        unknown = sum(1 for h in rows if h.get("label") == "No result")
        per = {}
        for h in rows:
            name = h.get("printer") or h.get("model") or "Unknown printer"
            p = per.setdefault(name, {"printer": name, "prints": 0, "done": 0, "failed": 0, "cancelled": 0,
                                      "unknown": 0, "hours": 0.0})
            p["prints"] += 1
            p["done"] += h.get("label") == "Done"
            p["failed"] += h.get("label") in ("Failed", "Problem")
            p["cancelled"] += h.get("label") == "Cancelled"
            p["unknown"] += h.get("label") == "No result"
            p["hours"] += max(0, _int(h.get("jobTime"), 0)) / 3600
        files = {}
        for h in rows:
            files[h.get("name") or "Print"] = files.get(h.get("name") or "Print", 0) + 1
        out[str(days)] = {
            "prints": len(rows), "done": done, "failed": failed, "cancelled": cancelled, "unknown": unknown,
            "success": round(100 * done / ended) if ended else None,
            "hours": round(sum(max(0, _int(h.get("jobTime"), 0)) for h in rows) / 3600, 1),
            "printers": sorted(({**p, "hours": round(p["hours"], 1)} for p in per.values()),
                               key=lambda p: (-p["prints"], p["printer"].lower())),
            "files": [{"name": n, "count": c} for n, c in sorted(files.items(), key=lambda x: (-x[1], x[0].lower()))[:5]],
        }
    return out


def fetch_stats(uid: str, token: str, duid: str, names: dict, now: float | None = None,
                fetch_page=None) -> dict:
    """Read history pages until they are older than the longest window (or STATS_MAX_PAGES), then add up."""
    now = time.time() if now is None else now
    fetch_page = fetch_page or (lambda page: fetch_history(uid, token, duid, page, names))
    since, items, complete = now - max(STATS_WINDOWS) * 86400, [], True
    for page in range(1, STATS_MAX_PAGES + 1):
        res = fetch_page(page)
        items += res["items"]
        if not res["more"] or any(_secs(h.get("start")) and _secs(h.get("start")) < since for h in res["items"]):
            break
    else:
        complete = False
    oldest = min((_secs(h.get("start")) for h in items if _secs(h.get("start"))), default=0)
    return {"windows": history_stats(items, now), "read": len(items), "complete": complete,
            "oldest": oldest, "at": int(now), "_items": items}   # _items stays in Python (filament use)


# ------------------------------------------------------------------
# Printer controls (the same rpc "set" commands Creality's Workbench sends)
# The page only names a command; the G-code and every value are built and
# range-checked here, so the page can never send raw G-code.
# ------------------------------------------------------------------

MOVE_STEPS = (0.1, 1, 10, 50, 100)
MOVE_SPEED = {"X": 6000, "Y": 6000, "Z": 600}


def build_control(cmd: dict) -> tuple[dict, str]:
    """Page request -> (rpc params, what to tell the user). Raises ValueError if not allowed."""
    kind = str(cmd.get("kind") or "")
    if kind == "home":
        which = str(cmd.get("axes") or "all")
        gcode = {"all": "G28", "xy": "G28 X Y", "z": "G28 Z"}.get(which)
        if not gcode:
            raise ValueError("Unknown home option.")
        return {"gcodeCmd": gcode}, {"all": "Homing all axes", "xy": "Homing X and Y", "z": "Homing Z"}[which]
    if kind == "move":
        axis = str(cmd.get("axis") or "").upper()
        dist = _num(cmd.get("dist"))
        if axis not in MOVE_SPEED or dist is None or abs(dist) not in MOVE_STEPS:
            raise ValueError("Unknown move.")
        step = f"{dist:g}"
        # Relative move, then back to absolute so a later print isn't affected.
        return {"gcodeCmd": f"G91\nG1 {axis}{step} F{MOVE_SPEED[axis]}\nG90"}, f"Moving {axis} {step} mm"
    if kind == "pause":
        return {"pause": 1}, "Pausing"
    if kind == "resume":
        return {"pause": 0}, "Resuming"
    if kind == "cancel":
        return {"stop": 1}, "Cancelling the print"
    if kind == "led":
        on = bool(cmd.get("on"))
        return {"led": 1 if on else 0}, "Light on" if on else "Light off"
    if kind in ("nozzle", "bed"):
        t = _num(cmd.get("temp"))
        limit = 350 if kind == "nozzle" else 130
        if t is None or not 0 <= t <= limit:
            raise ValueError(f"Pick a temperature from 0 to {limit}°C.")
        key = "nozzleTemp" if kind == "nozzle" else "bedTemp"
        return {key: int(t)}, f"{'Nozzle' if kind == 'nozzle' else 'Bed'} to {int(t)}°C" if t else f"{'Nozzle' if kind == 'nozzle' else 'Bed'} heater off"
    if kind == "fan":
        pct = _num(cmd.get("pct"))
        if pct is None or not 0 <= pct <= 100:
            raise ValueError("Fan must be 0 to 100%.")
        return {"modelFanPct": int(pct)}, f"Part fan {int(pct)}%"
    if kind == "print_file":
        folder = str(cmd.get("folder") or "").strip()
        name = str(cmd.get("name") or "").strip()
        if not re.fullmatch(r"/[A-Za-z0-9_./-]{0,200}", folder) or ".." in folder:
            raise ValueError("Unknown printer folder.")
        if (not name or len(name) > 255 or "/" in name or "\\" in name or ".." in name
                or any(ord(c) < 32 for c in name) or not re.search(r"\.(gcode|3mf)$", name, re.I)):
            raise ValueError("That isn't a G-code file.")
        # The same value Creality's app sends back when you press print on a printer file.
        return {"opGcodeFile": f"{folder.rstrip('/')}/{name}"}, f"Starting {name}"
    if kind == "speed":
        pct = _num(cmd.get("pct"))
        if pct is None or not 10 <= pct <= 300:
            raise ValueError("Speed must be 10 to 300%.")
        return {"setFeedratePct": int(pct)}, f"Speed {int(pct)}%"
    if kind == "flow":
        pct = _num(cmd.get("pct"))
        if pct is None or not 50 <= pct <= 150:
            raise ValueError("Flow must be 50 to 150%.")
        return {"setFlowratePct": int(pct)}, f"Flow {int(pct)}%"
    if kind in ("casefan", "auxfan"):
        pct = _num(cmd.get("pct"))
        if pct is None or not 0 <= pct <= 100:
            raise ValueError("Fan must be 0 to 100%.")
        key, name = ("caseFanPct", "Case fan") if kind == "casefan" else ("auxiliaryFanPct", "Side fan")
        return {key: int(pct)}, f"{name} {int(pct)}%"
    if kind == "chamber":
        t = _num(cmd.get("temp"))
        if t is None or not 0 <= t <= 70:
            raise ValueError("Pick a chamber temperature from 0 to 70°C.")
        return {"boxTemp2": int(t)}, f"Chamber to {int(t)}°C" if t else "Chamber heater off"
    if kind == "cooldown":
        # Two separate commands (send_control sends one key at a time), like pressing Off twice.
        return {"nozzleTemp": 0, "bedTemp": 0}, "Nozzle and bed heaters off"
    if kind == "exclude":
        oid = _num(cmd.get("id"))
        name = str(cmd.get("name") or "")[:80]
        if oid is None or oid != int(oid) or not 0 <= oid < 500:
            raise ValueError("Unknown object.")
        # The printer's own object number from printObjects, as Creality's app sends it.
        return {"excludeObjectIds": [int(oid)]}, f"Skipping {name or 'object ' + str(int(oid))}"
    raise ValueError("Unknown command.")


MAX_MACROS = 40
MAX_GCODE_CHARS = 4000


def clean_gcode(text) -> str:
    """User G-code / macro text: trimmed, Windows line ends fixed, size-limited."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("Type some G-code first.")
    if len(text) > MAX_GCODE_CHARS:
        raise ValueError(f"That's too long (max {MAX_GCODE_CHARS} characters).")
    return text


def clean_macros(raw) -> list[dict]:
    """Saved macro buttons: [{id, label, gcode, dn}] where dn "" means every printer."""
    out = []
    for m in raw if isinstance(raw, list) else []:
        if not isinstance(m, dict):
            continue
        try:
            gcode = clean_gcode(m.get("gcode"))
        except ValueError:
            continue
        label = str(m.get("label") or "").strip()[:40] or gcode.split("\n")[0][:24]
        out.append({"id": str(m.get("id") or uuid.uuid4().hex[:10])[:16], "label": label, "gcode": gcode,
                    "dn": str(m.get("dn") or "")[:64]})
        if len(out) >= MAX_MACROS:
            break
    return out


def printer_rpc(uid: str, token: str, duid: str, tb_id: str, method: str, params: dict) -> dict:
    """Ask (get) or tell (set) the printer something through the cloud, and return its answer."""
    if not tb_id:
        raise ValueError("This printer has no cloud ID yet.")
    res = cxy_post_json(f"/api/rest/iotrouter/rpc/twoway/{urllib.parse.quote(tb_id, safe='-')}",
                        {"method": method, "params": params}, uid, token, duid)
    r = res.get("result")
    if isinstance(r, dict) and isinstance(r.get("result"), dict):
        r = r["result"]
    return r if isinstance(r, dict) else {}


def send_control(uid: str, token: str, duid: str, tb_id: str, params: dict) -> None:
    """One "set" per key: stock printers expect a single setting per command."""
    for key, value in params.items():
        printer_rpc(uid, token, duid, tb_id, "set", {key: value})


def fetch_print_objects(uid: str, token: str, duid: str, tb_id: str) -> list[dict]:
    """The objects in the running print ([{id, name, excluded}]), for "skip this object".
    An empty list means the printer didn't list any (not every printer can)."""
    r = printer_rpc(uid, token, duid, tb_id, "get", {"printObjects": 1})
    raw = r.get("printObjects") if isinstance(r, dict) else None
    out = []
    for i, o in enumerate(raw if isinstance(raw, list) else []):
        if isinstance(o, dict) and str(o.get("name") or "").strip():
            out.append({"id": _int(o.get("id"), i), "name": str(o["name"])[:120], "excluded": bool(o.get("excluded"))})
    return out[:200]


FILE_PAGES_MAX = 12         # 5 files a page: 60 files per ask (each page is one trip through the cloud)
FILE_PAGE_LAST = 400        # "Show more" stops here (2000 files)


def fetch_printer_files(uid: str, token: str, duid: str, tb_id: str, ask=None, start: int = 0,
                        known=None) -> dict:
    """Ask the printer for its file list page by page (reqGcodeFile: local files, page in the low 16 bits).
    start: the first page to ask for ("Show more" carries on where the last ask stopped).
    known: files already shown, so a page that only repeats them ends the list.
    Returns {"files": [...newest first], "more": bool, "next": next page to ask for}."""
    ask = ask or (lambda page: printer_rpc(uid, token, duid, tb_id, "get", {"reqGcodeFile": page}))
    start = max(0, min(_int(start, 0), FILE_PAGE_LAST))
    files, seen = [], {(f.get("folder"), f.get("name")) for f in (known or []) if isinstance(f, dict)}
    done = lambda more, nxt: {"files": sorted(files, key=lambda f: f["mtime"], reverse=True), "more": more, "next": nxt}
    for page in range(start, min(start + FILE_PAGES_MAX, FILE_PAGE_LAST)):
        r = ask(page)
        info = r.get("retGcodeFileInfo") if isinstance(r.get("retGcodeFileInfo"), dict) else r
        got = parse_printer_files((info or {}).get("fileinfo"))
        new = [f for f in got if (f["folder"], f["name"]) not in seen]
        if not new:
            return done(False, page)
        seen.update((f["folder"], f["name"]) for f in new)
        files += new
    nxt = min(start + FILE_PAGES_MAX, FILE_PAGE_LAST)
    return done(nxt < FILE_PAGE_LAST, nxt)


# ------------------------------------------------------------------
# Send a sliced plate to one or more printers (same calls as the Cloud Uploader)
# ------------------------------------------------------------------

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
SLICE_ROOT = os.path.join(tempfile.gettempdir(), "orcaslicer_model")
MAX_FARM = 20


def find_session_gcodes() -> list[str]:
    """Sliced plates Orca wrote for this window today or yesterday, newest first."""
    dirs = []
    now = time.time()
    for day in (now, now - 86400):
        t = time.localtime(day)
        folder = os.path.join(SLICE_ROOT, f"{_DAYS[t.tm_wday]}_{_MONTHS[t.tm_mon - 1]}_{t.tm_mday:02d}")
        try:
            dirs += [os.path.join(folder, n) for n in os.listdir(folder) if os.path.isdir(os.path.join(folder, n))]
        except OSError:
            pass
    if not dirs:
        return []
    dirs.sort(key=os.path.getmtime, reverse=True)
    # Each Orca window has its own session folder "HH_MM_SS#<process id>#N": prefer this window's.
    own_ids = {str(os.getpid())}
    try:
        own_ids.add(str(os.getppid()))
    except Exception:
        pass
    own = [d for d in dirs if len(os.path.basename(d).split("#")) > 1 and os.path.basename(d).split("#")[1] in own_ids]
    for session in own or dirs:
        found = []
        meta = os.path.join(session, "Metadata")
        for folder in (meta, session):
            try:
                for f in os.listdir(folder):
                    full = os.path.join(folder, f)
                    if (".pp." in f or f.endswith(".pp")) and not f.endswith(".txt"):
                        found.append(full)
                    elif f.endswith(".gcode") and f != "dispatch_processed.gcode" and not (folder == session and f.startswith(".")):
                        found.append(full)
            except OSError:
                pass
        if found:
            return sorted(set(found), key=os.path.getmtime, reverse=True)
    return []


def parse_settings_text(tail: str) -> dict:
    """"; key = value" lines (Orca writes its settings at the end of the G-code). The first one of a key wins."""
    out = {}
    for line in tail.splitlines():
        line = line.strip()
        if line.startswith(";") and "=" in line:
            k, v = line.lstrip(";").split("=", 1)
            out.setdefault(k.strip(), v.strip())
    return out


def gcode_settings(path: str) -> dict:
    """key = value lines from the end of the G-code (Orca writes its settings there)."""
    try:
        size = os.path.getsize(path)
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            f.seek(max(0, size - 400_000))
            return parse_settings_text(f.read())
    except OSError:
        return {}


_OBJ_LINE = re.compile(r"^; printing object (.+?) id:\d+ copy \d+\s*$", re.M)
_OBJ_DEFINE = re.compile(r"^EXCLUDE_OBJECT_DEFINE NAME=(\S+?)(?:_id_\d+_copy_\d+)?\s", re.M)


def plate_file_name(cfg: dict, objs: list[str], plate: int | None, machine: bool = True) -> str:
    """The Cloud Uploader's standard name: Cube_29m30s_0.19mm_PLA_Creality_Ender-5_Plus.gcode
    machine=False leaves the sliced-for printer off, so the page can add the ticked printer's own name."""
    first = lambda v: re.split(r"[;,]", str(v or ""))[0].strip().strip('"').strip()
    base = os.path.splitext(objs[0])[0] if objs else f"Plate {plate}" if plate else "Print"
    height = first(cfg.get("layer_height"))
    try:
        height = f"{float(height):.2f}"
    except ValueError:
        pass
    parts = [base, (cfg.get("estimated printing time (normal mode)") or "").replace(" ", ""),
             f"{height}mm" if height else "", first(cfg.get("filament_type")),
             str(cfg.get("printer_model") or cfg.get("printer_settings_id") or "").strip('"').replace(" ", "_")
             if machine else ""]
    return clean_file_name(re.sub("_{2,}", "_", "_".join(p for p in parts if p)))


def describe_plate(path: str) -> dict:
    st = os.stat(path)
    cfg = gcode_settings(path)
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(2_000_000)
    except OSError:
        head = ""
    objs = []
    for n in _OBJ_LINE.findall(head) or [n.replace("_", " ") for n in _OBJ_DEFINE.findall(head)]:
        n = n.strip()
        if n and n not in objs:
            objs.append(n)
    m = re.match(r"^\.\d+\.(\d+)\.gcode$", os.path.basename(path))
    weight = cfg.get("total filament used [g]") or ""
    try:
        weight = f"{float(weight):.1f} g" if weight else ""
    except ValueError:
        weight = ""
    plate = int(m.group(1)) + 1 if m else None
    return {"path": path, "plate": plate, "objects": objs, "file_name": plate_file_name(cfg, objs, plate),
            "file_base": plate_file_name(cfg, objs, plate, machine=False)[:-len(".gcode")],
            "time": (cfg.get("estimated printing time (normal mode)") or "").strip(), "weight": weight,
            "model": cfg.get("printer_model") or "", "preset": cfg.get("printer_settings_id") or "",
            "sliced": int(st.st_mtime), "size": st.st_size}


def list_sliced_plates() -> list[dict]:
    plates = []
    for p in find_session_gcodes():
        try:
            plates.append(describe_plate(p))
        except OSError:
            pass
    return plates


def model_key(name: str) -> str:
    """"Creality K2 Plus" and "K2 Plus" -> "k2plus" so sliced-for and printer models compare."""
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower().replace("creality", ""))


def clean_file_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(name or "")).strip(" .")[:120] or "Workbench print"
    return name if name.lower().endswith(".gcode") else name + ".gcode"


def request_sts_bundle(uid: str, token: str, duid: str, gz_md5: str) -> dict:
    oss_info = (cxy_post_json("/api/cxy/v2/common/getOssInfo", {}, uid, token, duid).get("result") or {}).get("info") or {}
    bucket_info = oss_info.get("file") or {}
    endpoint = str(oss_info.get("endpoint") or "").replace("https://", "").replace("http://", "").strip("/ ")
    bucket = str(bucket_info.get("bucket") or "").strip()
    prefix = str(bucket_info.get("prefixPath") or "model").strip("/")
    if not endpoint or not bucket:
        raise RuntimeError("Creality Cloud didn't say where to upload the file.")
    aliyun = (cxy_post_json("/api/cxy/account/v2/getAliyunInfo", {}, uid, token, duid).get("result") or {}).get("aliyunInfo") or {}
    if not (aliyun.get("accessKeyId") and aliyun.get("secretAccessKey") and aliyun.get("sessionToken")):
        raise RuntimeError("Creality Cloud didn't give an upload key.")
    return {"id": aliyun["accessKeyId"], "secret": aliyun["secretAccessKey"], "sts": aliyun["sessionToken"],
            "endpoint": endpoint, "bucket": bucket, "key": f"{prefix}/slice/{gz_md5.upper()}.gcode.gz",
            "cdn": str(bucket_info.get("cdnHost") or "").strip().rstrip("/")}


def upload_to_oss(b: dict, gz: bytes, file_name: str) -> None:
    """Signed PUT to Creality Cloud's storage, the same request Creality Print and the Uploader make."""
    import unicodedata
    gz_name = file_name + ".gz"
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", gz_name) if not unicodedata.combining(ch))
    ascii_name = plain.encode("ascii", "replace").decode("ascii").replace("?", "_").replace('"', "_")
    disposition = f"attachment;filename=\"{ascii_name}\";filename*=UTF-8''{urllib.parse.quote(gz_name, safe='')}"
    md5 = base64.b64encode(hashlib.md5(gz).digest()).decode("ascii")
    date = email.utils.formatdate(usegmt=True)
    ctype = "application/octet-stream"
    to_sign = f"PUT\n{md5}\n{ctype}\n{date}\nx-oss-security-token:{b['sts']}\n/{b['bucket']}/{b['key']}"
    sig = base64.b64encode(hmac.new(b["secret"].encode(), to_sign.encode(), hashlib.sha1).digest()).decode("ascii")
    raw = {"Date": date, "Content-Type": ctype, "Content-MD5": md5, "Content-Length": str(len(gz)),
           "x-oss-security-token": b["sts"], "Content-Disposition": disposition,
           "Authorization": f"OSS {b['id']}:{sig}", "User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request(f"https://{b['bucket']}.{b['endpoint']}/{b['key']}", data=gz,
                                 headers={_ExactHeaderKey(k): v for k, v in raw.items()}, method="PUT")
    try:
        with urllib.request.urlopen(req, timeout=180):
            pass
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Upload failed (HTTP {exc.code}).") from exc


class FarmCancelled(Exception):
    pass


# parseState values from gcodev2/detail (checked on the real cloud 2026-12-19).
# 0 = not checked yet: 2 seconds to many minutes, at random. 3 = checked, slicer details found.
# 4 = checked, no slicer details found (hand-made G-code): NOT a rejection, the file prints normally.
# 1 and 2 are taken to mean "checking". Anything else is treated as rejected.
CLOUD_CHECK_DONE = (3, 4)
CLOUD_CHECK_PENDING = (None, 0, 1, 2)
CLOUD_CHECK_WAIT_S = 120    # how long to wait for a download link (normally there within a second)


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
    def strip(v):
        if isinstance(v, dict):
            return {k: strip(x) for k, x in v.items()
                    if not str(k).lower().startswith(("author", "user", "uid", "nick", "avatar", "email", "token"))}
        return [strip(x) for x in v] if isinstance(v, list) else v
    return json.dumps(strip(res), ensure_ascii=False, default=str)[:4000]


def wait_cloud_check(uid: str, token: str, duid: str, gcode_id: str, cancel, on_wait,
                     timeout: int = CLOUD_CHECK_WAIT_S) -> None:
    """Wait until the upload has a download link. Like Creality Print, don't wait for the check to finish: it can
    stall for good, and the link works without it. If a printer drops the print, watch_starts says so.
    on_wait(secs, state) keeps the page up to date; a file already rejected stops at once."""
    start = time.time()
    logged, ready_since = False, None
    while time.time() - start < timeout:
        if cancel.is_set():
            raise FarmCancelled()
        try:
            res = cxy_post_json("/api/cxy/v2/gcodev2/detail", {"id": gcode_id}, uid, token, duid)
        except OSError as exc:  # one lost reply isn't a reason to give up
            log(f"[Workbench] Couldn't read the cloud file check: {exc}")
            if cancel.wait(2):
                raise FarmCancelled()
            continue
        r = res.get("result") or {}
        state = r.get("parseState")
        if not logged:
            log(f"[Workbench] Cloud file check reply for gcode {gcode_id}: {_cloud_reply_for_log(res)}")
            logged = True
        if state in CLOUD_CHECK_DONE:
            if r.get("downloadLink"):
                return
            ready_since = ready_since or time.time()
            if time.time() - ready_since > 30:
                log(f"[Workbench] Cloud check ready but no downloadLink: {_cloud_reply_for_log(res)}")
                raise RuntimeError(f"Nothing was started. Creality Cloud says it checked the file (state {state}) but "
                                   "didn't give a download link for the printers. The file is in your Creality "
                                   "Cloud files.")
        elif state not in CLOUD_CHECK_PENDING:
            log(f"[Workbench] Cloud check failed: {_cloud_reply_for_log(res)}")
            reason = _cloud_check_reason(r)
            raise RuntimeError(f"Nothing was started. Creality Cloud didn't accept the file (check state {state}"
                               + (f", {reason}" if reason else "") + "). Please send this message to the plugin "
                               "author, along with the printer profile you sliced with.")
        elif r.get("downloadLink"):
            return
        on_wait(int(time.time() - start), state)
        if cancel.wait(2):
            raise FarmCancelled()
    raise RuntimeError("Nothing was started. Creality Cloud didn't give a download link for the file. "
                       "It's in your Creality Cloud files.")


SAVE_LIMIT = re.compile(r'API error \(1088\)|"code"\s*:\s*1088\b')   # "Take a rest and try it later"
SAVE_RETRY_S = 10           # a second save within about 3 seconds is refused; 10 to 21 seconds later it works
SAVE_RETRY_FOR_S = 120


def save_to_cloud_files(uid: str, token: str, duid: str, file_name: str, key: str, cancel, on_wait) -> dict:
    """Save the uploaded file, waiting when Creality Cloud says files are being saved too quickly.
    Only that refusal is retried: it means nothing was saved, so a retry can't make a second copy."""
    start = time.time()
    while True:
        try:
            return cxy_post_json("/api/cxy/v2/gcode/uploadGcode", {"list": [{"name": file_name, "filekey": key}]},
                                 uid, token, duid)
        except RuntimeError as exc:
            if not SAVE_LIMIT.search(str(exc)):
                raise
            log(f"[Workbench] Creality Cloud asked us to slow down: {str(exc)[:200]}")
            if time.time() - start >= SAVE_RETRY_FOR_S:
                raise RuntimeError("Nothing was started. Creality Cloud is limiting how often files can be saved, and "
                                   "still said no after 2 minutes. Wait a few minutes, then press Print once.") from exc
        on_wait(int(time.time() - start))
        if cancel.wait(SAVE_RETRY_S):
            raise FarmCancelled()


PREPARE_NO_ANSWER_S = 20    # a printer that knows the command answers within seconds
PREPARE_STALLED_S = 300     # Creality Print's own limit without any download progress


def _cfs_slot_count(uid: str, token: str, duid: str, p: dict) -> int:
    """Slots the way Creality Print 7.2 counts them before a print (formatBoxsInfoData): every slot that reports
    a colour, external spool included, even if no filament type is set. Not the same as what's loaded."""
    slots = [s for box in p.get("cfs") or [] for s in box.get("slots") or [] if s.get("colour")]
    if p.get("cfsConnected") and len(slots) > 1:
        return len(slots)
    # The status didn't list them, so ask the printer, as Creality Print does.
    r = printer_rpc(uid, token, duid, p["tbId"], "get", {"cfsList": 1})
    ports = [port for box in r.get("cfsList") or [] for port in (box or {}).get("portList") or []]
    rack = r.get("rackFilament")
    return sum(1 for port in ports + [rack] if isinstance(port, dict) and port.get("filamentsColor"))


def prepare_printers(uid: str, token: str, duid: str, printers: list[dict], link: str, cancel, on_wait):
    """Yield (printer, note) as soon as each printer may be sent the print.
    Creality Print 7.2 has every printer with more than one CFS slot download and read the file first
    (parseGCode, WITHOUT isOnlySend) and only sends the print once it answers state 2. All of them download at
    the same time. Other printers come straight back, and so does one that can't do this (the note says why)."""
    waiting = []
    for p in printers:
        if cancel.is_set():
            raise FarmCancelled()
        try:
            if not link or not p.get("tbId") or not p.get("multicolor") or _cfs_slot_count(uid, token, duid, p) < 2:
                note = "not needed"
            else:
                printer_rpc(uid, token, duid, p["tbId"], "set", {"parseGCode": link})
                waiting.append({"p": p, "moved": None, "progress": None, "answered": False, "errors": 0})
                continue
        except Exception as exc:
            note = f"couldn't ask the printer: {str(exc)[:200]}"
        yield p, note
    while waiting:
        on_wait([(w["p"]["name"], w["progress"]) for w in waiting])
        if cancel.wait(2):
            raise FarmCancelled()
        for w in list(waiting):
            if cancel.is_set():
                raise FarmCancelled()
            note = _prepare_note(uid, token, duid, w, link)
            if note:
                waiting.remove(w)
                yield w["p"], note


def _prepare_note(uid: str, token: str, duid: str, w: dict, link: str) -> str:
    """Ask one downloading printer how far it is. "" = keep waiting."""
    w["moved"] = w["moved"] or time.time()
    try:
        r = printer_rpc(uid, token, duid, w["p"]["tbId"], "get", {"queryParseGCode": link})
        w["errors"] = 0
    except Exception as exc:
        w["errors"] += 1
        return f"the printer stopped answering: {str(exc)[:200]}" if w["errors"] >= 5 else ""
    state, progress = _int(r.get("state"), None), _num(r.get("progress"))
    if state == 2:
        return "ready"
    if state == 3:
        return "the printer couldn't download or read the file"
    w["answered"] = w["answered"] or progress is not None or state is not None
    if progress is not None and progress != w["progress"]:
        w["progress"], w["moved"] = progress, time.time()
    if time.time() - w["moved"] > (PREPARE_STALLED_S if w["answered"] else PREPARE_NO_ANSWER_S):
        return "no progress from the printer" if w["answered"] else "the printer doesn't answer this command"
    return ""


START_WATCH_S = 90          # how long to watch for the printers to start


def printer_live_states(uid: str, token: str, duid: str, dns: list[str]) -> dict:
    """deviceName -> (state, file name). state is None when the printer is offline or doesn't say."""
    poll = cxy_post_json("/api/rest/print/cluster/devices/pollState", {"dnList": list(dns)}, uid, token, duid)
    out = {}
    for d in poll.get("result") or []:
        if not isinstance(d, dict):
            continue
        live = live_values(d)
        gone = _int(d.get("connect"), 1) != 1 or live.get("active") is False or _int(d.get("deviceState"), 0) == -1
        out[str(d.get("deviceName"))] = (None if gone else _int(live.get("state"), None),
                                         str(live.get("printFileName") or live.get("filename") or ""))
    return out


def is_our_print(now: tuple, before: tuple, file_name: str) -> bool:
    """Is the printer's (state, file name) our print, given what it reported just before we sent it?
    Complete (2) counts too: a short print can be over before we look. But not if the printer couldn't be read
    before: then it could be an older print of the same file.
    Names are compared the way CrealityBridge saves them, with spaces and symbols as "_"."""
    saved = lambda f: re.sub(r"[^\w.\-]", "_", f.strip()).lstrip(".")
    stem = saved(os.path.splitext(file_name)[0])
    names = lambda f: bool(f) and stem in saved(urllib.parse.unquote(f))
    (state, current), (old_state, old_current) = now, before
    if state in (1, 5):
        if old_state in (1, 5) and names(old_current):
            return False  # it was already printing this before we sent it
        return names(current) or (not current and old_state not in (None, 1, 5))
    return state == 2 and old_state is not None and names(current) and not names(old_current)


def send_print(payload: dict, uid: str, token: str, duid: str) -> bool:
    """Send one print, once. True = the cloud took it. False = no clear answer: it may have been taken, so
    never send it again. Raises RuntimeError when the cloud clearly refused it."""
    try:
        cxy_post_json("/api/rest/print/cluster/addSingleTask", payload, uid, token, duid)
        return True
    except Exception as exc:
        if isinstance(exc, RuntimeError) and not str(exc).startswith("HTTP 5"):
            raise
        log(f"[Workbench] No clear reply to the print command: {type(exc).__name__}: {str(exc)[:200]}")
        return False


def print_payload(file_name: str, dn: str, gcode_id: str, link: str, mapping: list[dict]) -> dict:
    """What addSingleTask gets: the same for Send, the queue and Print again."""
    payload = {"taskName": file_name, "deviceName": dn, "printCount": 1, "gcodeId": gcode_id,
               "modelName": file_name, "gcodeFilePath": link}
    if mapping:
        payload["filamentsList"] = [{k: v for k, v in m.items() if not k.startswith("_")} for m in mapping]
        payload["enableCfs"] = 1
    return payload


def watch_starts(uid: str, token: str, duid: str, sent: dict, file_name: str, cancel, on_wait, on_start) -> dict:
    """Watch the printers we sent to. sent: deviceName -> (state, file name) just before its print was sent.
    Returns the ones that weren't seen starting: deviceName -> last state read (None = can't tell)."""
    start, left = time.time(), {dn: None for dn in sent}
    while left and time.time() - start < START_WATCH_S and not cancel.is_set():
        try:
            states = printer_live_states(uid, token, duid, list(left))
        except Exception as exc:
            log(f"[Workbench] Couldn't read printer status: {str(exc)[:200]}")
            states = {}
        for dn in list(left):
            now = states.get(dn, (None, ""))
            left[dn] = now[0]
            if is_our_print(now, sent[dn], file_name):
                del left[dn]
                on_start(dn)
        if left:
            on_wait(int(time.time() - start))
            cancel.wait(3)
    return left


def gcode_filaments(cfg: dict, path: str) -> list[dict]:
    """Filaments the plate actually uses: [{index, type, color}]."""
    split = lambda v: [x.strip().strip('"') for x in re.split(r"[;,]", str(v or "")) if x.strip()]
    colours = split(cfg.get("filament_colour") or cfg.get("extruder_colour"))
    types = split(cfg.get("filament_type"))
    used = [float(x) for x in re.findall(r"[0-9.]+", cfg.get("filament used [g]") or cfg.get("filament used [mm]") or "")]
    out = []
    for i in range(max(len(colours), len(types))):
        if used and (i >= len(used) or used[i] <= 0):
            continue
        c = colours[i].lstrip("#") if i < len(colours) else "FFFFFF"
        out.append({"index": i, "type": types[i] if i < len(types) else "", "color": "#" + c[-6:].upper()})
    return out


def gcode_tool_id(index: int) -> str:
    """The G-code's tool number the way Creality Print writes it: T0 -> "T1A", T1 -> "T1B", T4 -> "T2A".
    It looks like a CFS slot but isn't one: it says which filament of the file is meant."""
    return f"T{index // 4 + 1}{'ABCD'[index % 4]}"


def auto_cfs(filaments: list[dict], cfs: list[dict]) -> list[dict]:
    """Pick a CFS slot for each filament: same material first, then the closest colour (like the Uploader).
    Entries are what Creality Print 7.2 sends: cId is the CFS slot to print from, filamentId is the G-code tool it
    replaces, and type and colour are the slicer filament's."""
    slots = [s for bx in cfs for s in bx.get("slots") or [] if s.get("loaded") and s.get("type")]
    if not filaments or not slots:
        return []

    def rgb(h):
        try:
            return tuple(int(str(h)[i:i + 2], 16) for i in (1, 3, 5))
        except Exception:
            return (128, 128, 128)

    def dist(a, b):
        (r1, g1, b1), (r2, g2, b2) = rgb(a), rgb(b)
        rm = (r1 + r2) / 2
        return ((2 + rm / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + (2 + (255 - rm) / 256) * (b1 - b2) ** 2) ** 0.5

    out = []
    for f in filaments:
        same = [s for s in slots if s["type"].upper() == f["type"].upper()] or slots
        s = min(same, key=lambda s: dist(f["color"], s.get("colour") or "#808080"))
        slot = "T" + s["label"]  # "1A" -> "T1A"
        out.append({"cId": slot, "filamentId": gcode_tool_id(f["index"]), "filamentType": f["type"] or s["type"],
                    "filamentsColor": "#FF" + str(f["color"] or "#FFFFFF").lstrip("#")[-6:].upper(),
                    "_text": f"{f['type'] or 'filament'} → {s['label']}"})
    return out


# ------------------------------------------------------------------
# On your own network (optional, per printer): camera, bed mesh, Klipper's message, lifetime totals.
# Read-only GETs to an address the user typed. Controls still go through Creality Cloud.
# ------------------------------------------------------------------

LAN_TIMEOUT_S = 4
SNAPSHOT_MAX_BYTES = 4_000_000
LAN_HOSTS_FILE = "lan_hosts.json"   # in the plugin's own storage: approved at load next time


def lan_host_ok(host: str) -> bool:
    """Only addresses on your own network: private IPs, or names like printer.local / larry.lan / larry."""
    host = str(host or "").strip().strip("[]").lower()
    if not host or len(host) > 120:
        return False
    try:
        ip = ipaddress.ip_address(host)
        return (ip.is_private or ip.is_link_local) and not ip.is_loopback and not ip.is_multicast
    except ValueError:
        pass
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,62})(\.[a-z0-9-]{1,63})*", host):
        return False
    return "." not in host or host.rsplit(".", 1)[-1] in ("local", "lan", "home", "internal", "localdomain")


def parse_lan_address(text: str) -> dict:
    """What the user typed -> {scheme, host, port, path}. Raises ValueError for anything not on the LAN."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("Type the printer's address, like 192.168.1.50.")
    if "://" not in text:
        text = "http://" + text
    u = urllib.parse.urlsplit(text)
    if u.scheme not in ("http", "https") or u.username or u.password:
        raise ValueError("Use an address like 192.168.1.50 or http://192.168.1.50:8080/?action=stream.")
    if not lan_host_ok(u.hostname or ""):
        raise ValueError("That isn't an address on your own network (like 192.168.1.50 or printer.local).")
    try:
        port = u.port
    except ValueError:
        raise ValueError("That port number isn't right.") from None
    path = u.path + (("?" + u.query) if u.query else "")
    return {"scheme": u.scheme, "host": u.hostname, "port": port, "path": "" if path in ("", "/") else path}


def _origin(scheme: str, host: str, port) -> str:
    h = f"[{host}]" if ":" in host else host
    default = 443 if scheme == "https" else 80
    return f"{scheme}://{h}" + (f":{port}" if port and port != default else "")


def lan_origins_for(text: str) -> list[str]:
    """The addresses Orca must allow before the plugin can look at this printer (asked on the UI thread)."""
    a = parse_lan_address(text)
    if a["path"] or (a["port"] and a["port"] != 7125):
        return [_origin(a["scheme"], a["host"], a["port"])]
    return [_origin(a["scheme"], a["host"], a["port"] or 7125), _origin(a["scheme"], a["host"], None)]


def url_origin(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    return _origin(u.scheme, u.hostname or "", u.port)


_LAN_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never send LAN calls via a proxy


def lan_get(url: str, max_bytes: int = 2_000_000, timeout: float = LAN_TIMEOUT_S) -> tuple[str, bytes]:
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not lan_host_ok(u.hostname or ""):
        raise ValueError("Not an address on your own network.")
    req = urllib.request.Request(url, headers={"User-Agent": "OrcaSlicer-Workbench"}, method="GET")
    try:
        with _LAN_OPENER.open(req, timeout=timeout) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise RuntimeError("The answer was too big.")
            return str(resp.headers.get("Content-Type") or ""), data
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise RuntimeError(f"The printer said no (HTTP {exc.code}). In Moonraker, add this PC's network to "
                               "trusted_clients.") from exc
        raise RuntimeError(f"HTTP {exc.code}") from exc


def lan_json(url: str, getter=lan_get) -> dict:
    _, data = getter(url)
    res = json.loads(data.decode("utf-8", "replace"))
    return res.get("result", res) if isinstance(res, dict) else {}


def _is_image(ctype: str, data: bytes) -> bool:
    return ctype.lower().startswith("image/") or data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"


def resolve_lan(text: str, getter=lan_get) -> dict:
    """Work out what a typed address offers: Moonraker (Klipper) and/or a camera.
    Returns {"addr", "moonraker", "snapshot", "stream", "rotate", "flipH", "flipV", "cam"}."""
    a = parse_lan_address(text)
    out = {"addr": str(text).strip(), "moonraker": "", "snapshot": "", "stream": "", "rotate": 0,
           "flipH": False, "flipV": False, "cam": ""}
    web = _origin(a["scheme"], a["host"], a["port"] if a["port"] != 7125 else None)

    def try_snapshot(url):
        try:
            ctype, data = getter(url, SNAPSHOT_MAX_BYTES)
            return _is_image(ctype, data)
        except Exception:
            return False

    if a["path"]:  # a camera address someone copied from Fluidd, Mainsail or the printer's web page
        full = _origin(a["scheme"], a["host"], a["port"]) + (a["path"] if a["path"].startswith("/") else "/" + a["path"])
        snap = full.replace("action=stream", "action=snapshot")
        if not try_snapshot(snap):
            raise RuntimeError("No camera picture at that address.")
        out.update(snapshot=snap, stream=full if "action=stream" in full else "", cam="Camera")
        return out

    moon = _origin(a["scheme"], a["host"], a["port"] or 7125)
    try:
        lan_json(moon + "/server/info", getter)
        out["moonraker"] = moon
    except Exception as exc:
        log(f"[Workbench] No Moonraker at {moon}: {str(exc)[:160]}")
    if out["moonraker"]:
        try:
            cams = lan_json(moon + "/server/webcams/list", getter).get("webcams") or []
        except Exception:
            cams = []
        for cam in [c for c in cams if isinstance(c, dict) and c.get("enabled", True)]:
            snap = urllib.parse.urljoin(web + "/", str(cam.get("snapshot_url") or ""))
            stream = urllib.parse.urljoin(web + "/", str(cam.get("stream_url") or ""))
            if not cam.get("snapshot_url") and "action=stream" in stream:
                snap = stream.replace("action=stream", "action=snapshot")
            if not (lan_host_ok(urllib.parse.urlsplit(snap).hostname or "") and try_snapshot(snap)):
                continue
            rot = _int(cam.get("rotation"), 0)
            out.update(snapshot=snap, stream=stream if cam.get("stream_url") and "mjpeg" in
                       str(cam.get("service") or "mjpegstreamer").lower() else "",
                       rotate=rot if rot in (0, 90, 180, 270) else 0, flipH=bool(cam.get("flip_horizontal")),
                       flipV=bool(cam.get("flip_vertical")), cam=str(cam.get("name") or "Camera")[:40])
            break
    if not out["snapshot"]:
        for path in (("/?action=snapshot", "/webcam/?action=snapshot") if a["port"] not in (None, 7125)
                     else ("/webcam/?action=snapshot",)):
            if try_snapshot(web + path):
                out.update(snapshot=web + path, stream=web + path.replace("snapshot", "stream"), cam="Camera")
                break
    if not out["moonraker"] and not out["snapshot"]:
        raise RuntimeError("Nothing answered at that address. Check the printer is on, and the address is the "
                           "one you use for Fluidd, Mainsail or the printer's web page.")
    return out


def clean_lan_entry(e) -> dict | None:
    """A saved LAN entry, re-checked so a bad config can't point the plugin anywhere else."""
    if not isinstance(e, dict):
        return None
    out = {"addr": str(e.get("addr") or "")[:200], "rotate": _int(e.get("rotate"), 0) % 360,
           "flipH": bool(e.get("flipH")), "flipV": bool(e.get("flipV")), "cam": str(e.get("cam") or "")[:40]}
    for k in ("moonraker", "snapshot", "stream"):
        v = str(e.get(k) or "")
        u = urllib.parse.urlsplit(v) if v else None
        out[k] = v if u and u.scheme in ("http", "https") and lan_host_ok(u.hostname or "") else ""
    return out if out["moonraker"] or out["snapshot"] else None


def lan_entry_origins(e: dict) -> list[str]:
    return sorted({url_origin(e[k]) for k in ("moonraker", "snapshot") if e.get(k)})


def parse_mesh(bm: dict) -> list[dict]:
    """Moonraker's bed_mesh -> [{name, active, min:[x,y], max:[x,y], points:[[z...] rows from front]}]."""
    out = []

    def ok(points):
        return (isinstance(points, list) and points and all(isinstance(r, list) and r for r in points)
                and len(points) <= 60 and all(len(r) <= 60 for r in points))

    pm = bm.get("probed_matrix")
    if ok(pm) and bm.get("mesh_max") and bm.get("mesh_min") and any(any(v for v in r) for r in pm):
        out.append({"name": bm.get("profile_name") or "Active mesh", "active": True,
                    "min": list(bm["mesh_min"])[:2], "max": list(bm["mesh_max"])[:2],
                    "points": [[round(_num(v, 0.0), 4) for v in r] for r in pm]})
    for name, prof in list((bm.get("profiles") or {}).items())[:12]:
        if not isinstance(prof, dict) or not ok(prof.get("points")):
            continue
        mp = prof.get("mesh_params") or {}
        out.append({"name": str(name)[:40], "active": False,
                    "min": [_num(mp.get("min_x"), 0.0), _num(mp.get("min_y"), 0.0)],
                    "max": [_num(mp.get("max_x"), 0.0), _num(mp.get("max_y"), 0.0)],
                    "points": [[round(_num(v, 0.0), 4) for v in r] for r in prof["points"]]})
    return out


def fetch_lan_info(e: dict, getter=lan_get, with_mesh: bool = True) -> dict:
    """Klipper's message, state and lifetime totals (and the bed meshes) from Moonraker."""
    moon = e.get("moonraker")
    if not moon:
        return {}
    q = "print_stats=state,message,filename&display_status=message&webhooks=state,state_message" + \
        ("&bed_mesh" if with_mesh else "")
    st = (lan_json(f"{moon}/printer/objects/query?{q}", getter).get("status") or {})
    ps, ds, wh = st.get("print_stats") or {}, st.get("display_status") or {}, st.get("webhooks") or {}
    msgs = [str(m).strip() for m in (ds.get("message"), ps.get("message")) if m and str(m).strip()]
    if wh.get("state") and wh.get("state") != "ready":
        msgs.append(str(wh.get("state_message") or wh.get("state")).strip())
    out = {"klipper": str(wh.get("state") or ""), "job": str(ps.get("state") or ""),
           "messages": list(dict.fromkeys(m[:300] for m in msgs))}
    if with_mesh:
        out["meshes"] = parse_mesh(st.get("bed_mesh") or {})
    try:
        t = lan_json(f"{moon}/server/history/totals", getter).get("job_totals") or {}
        out["totals"] = {"jobs": _int(t.get("total_jobs"), 0), "printHours": round(_num(t.get("total_print_time"), 0) / 3600, 1),
                         "filamentM": round(_num(t.get("total_filament_used"), 0) / 1000, 1),
                         "longestHours": round(_num(t.get("longest_print"), 0) / 3600, 1)}
    except Exception:
        pass
    return out


def snapshot_data_url(e: dict, getter=lan_get) -> str:
    ctype, data = getter(e["snapshot"], SNAPSHOT_MAX_BYTES)
    if not _is_image(ctype, data):
        raise RuntimeError("The camera didn't send a picture.")
    mime = "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


# ------------------------------------------------------------------
# Print queue: files lined up per printer. Nothing starts by itself: the next one starts only when you press
# "Bed is clear: start next". Saved in the plugin's storage, so it survives an Orca restart.
# ------------------------------------------------------------------

QUEUE_FILE = "queue.json"
QUEUE_MAX = 50              # per printer
_FOLDER_OK = re.compile(r"/[A-Za-z0-9_./-]{0,200}")


def _clean_name(v) -> str:
    name = str(v or "").strip()[:255]
    return "" if not name or any(ord(c) < 32 for c in name) or "/" in name or "\\" in name else name


def clean_filaments(raw) -> list[dict]:
    out = []
    for f in (raw if isinstance(raw, list) else [])[:16]:
        if not isinstance(f, dict):
            continue
        col = str(f.get("color") or "")
        out.append({"index": max(0, min(63, _int(f.get("index"), 0))), "type": str(f.get("type") or "")[:20],
                    "color": col.upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", col) else "#FFFFFF"})
    return out


def clean_usage(raw) -> dict:
    """Filament the file uses, as the slicer worked it out: grams, names, types and price per kg per filament."""
    if not isinstance(raw, dict):
        return {}
    nums = lambda k: [round(max(0.0, _num(x, 0.0)), 3) for x in (raw.get(k) if isinstance(raw.get(k), list) else [])[:16]]
    strs = lambda k: [str(x)[:80] for x in (raw.get(k) if isinstance(raw.get(k), list) else [])[:16]]
    out = {"grams": nums("grams"), "mm": nums("mm"), "names": strs("names"), "types": strs("types"), "costs": nums("costs")}
    return out if any(out["grams"]) else {}


def clean_queue_item(e) -> dict | None:
    if not isinstance(e, dict):
        return None
    kind, name = str(e.get("kind") or ""), _clean_name(e.get("name"))
    if not name:
        return None
    item = {"id": str(e.get("id") or "")[:16] or uuid.uuid4().hex[:10], "kind": kind, "name": name,
            "added": _int(e.get("added"), 0) or int(time.time())}
    if kind == "printer_file":
        folder = str(e.get("folder") or "").strip()
        if not _FOLDER_OK.fullmatch(folder) or ".." in folder or ".." in name or not re.search(r"\.(gcode|3mf)$", name, re.I):
            return None
        item["folder"] = folder
    elif kind == "cloud":
        gid = str(e.get("gcodeId") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", gid):
            return None
        item["gcodeId"] = gid
        fils = clean_filaments(e.get("filaments"))
        if fils:
            item["filaments"] = fils
        use = clean_usage(e.get("usage"))
        if use:
            item["usage"] = use
    else:
        return None
    return item


def clean_queue(raw) -> dict:
    """deviceName -> [items], re-checked so a bad file can't make the plugin print something odd."""
    out = {}
    for dn, items in (raw.items() if isinstance(raw, dict) else []):
        if not isinstance(dn, str) or not 0 < len(dn) <= 64 or not isinstance(items, list):
            continue
        clean, seen = [], set()
        for e in items[:QUEUE_MAX]:
            e = clean_queue_item(e)
            if e and e["id"] not in seen:
                seen.add(e["id"])
                clean.append(e)
        if clean:
            out[dn] = clean
    return out


def queue_add(q: dict, dn: str, item: dict) -> dict:
    """Add to the end of a printer's queue. Raises ValueError when the item isn't valid or the queue is full."""
    q = clean_queue(q)
    e = clean_queue_item({**item, "id": uuid.uuid4().hex[:10], "added": int(time.time())})
    if not e or not isinstance(dn, str) or not 0 < len(dn) <= 64:
        raise ValueError("That can't go in the queue.")
    if len(q.get(dn, [])) >= QUEUE_MAX:
        raise ValueError(f"The queue is full ({QUEUE_MAX} prints).")
    q.setdefault(dn, []).append(e)
    return q


def queue_move(q: dict, dn: str, item_id: str, delta: int) -> dict:
    q = clean_queue(q)
    items = q.get(dn, [])
    i = next((i for i, e in enumerate(items) if e["id"] == item_id), None)
    if i is not None:
        j = max(0, min(len(items) - 1, i + (1 if delta > 0 else -1)))
        items.insert(j, items.pop(i))
    return q


def queue_remove(q: dict, dn: str, item_id: str) -> dict:
    q = clean_queue(q)
    if dn in q:
        q[dn] = [e for e in q[dn] if e["id"] != item_id]
        if not q[dn]:
            del q[dn]
    return q


def queue_find(q: dict, dn: str, item_id: str) -> dict | None:
    return next((e for e in clean_queue(q).get(dn, []) if e["id"] == item_id), None)


READY_STATES = (0, 2, 4)    # idle, complete, cancelled: the printer can take a new print


# ------------------------------------------------------------------
# Printing a file that's already in your Creality Cloud files (queue and Print again).
# ------------------------------------------------------------------

CLOUD_FILE_MAX = 200_000_000        # bigger than any sliced plate; stops a runaway download
_FILE_HOSTS = tuple(urllib.parse.urlsplit(h).hostname for h in DEFAULT_ALLOWED_HOSTS)


def cloud_file_link(uid: str, token: str, duid: str, gcode_id: str) -> str:
    res = cxy_post_json("/api/cxy/v2/gcodev2/detail", {"id": gcode_id}, uid, token, duid)
    link = str((res.get("result") or {}).get("downloadLink") or "")
    if not link.startswith("https://"):
        raise RuntimeError("Creality Cloud doesn't have this file any more (it may have been deleted from your "
                           "cloud files), so it can't be printed again.")
    return link


def gcode_tail_text(stream, limit: int = CLOUD_FILE_MAX, keep: int = 400_000) -> str:
    """The last `keep` bytes of a G-code file (plain or gzipped, as Creality Cloud stores uploads), read in pieces."""
    import zlib
    first = stream.read(65536)
    gz = first[:2] == b"\x1f\x8b"
    dec = zlib.decompressobj(16 + zlib.MAX_WBITS) if gz else None
    tail, total, chunk = b"", 0, first
    while chunk:
        total += len(chunk)
        if total > limit:
            raise RuntimeError("The file is too big to read.")
        tail = (tail + (dec.decompress(chunk, keep) if gz else chunk))[-keep:]
        if gz:
            while dec.unconsumed_tail:     # keep memory small however well it compresses
                tail = (tail + dec.decompress(dec.unconsumed_tail, keep))[-keep:]
        chunk = stream.read(65536)
    return tail.decode("utf-8", "ignore")


def cloud_file_settings(link: str, opener=None) -> dict:
    """Read a cloud file's settings (filament colours and types for the CFS). Only Creality's own file hosts."""
    u = urllib.parse.urlsplit(link)
    if u.scheme != "https" or u.hostname not in _FILE_HOSTS:
        raise RuntimeError("The file's link isn't on Creality Cloud.")
    opener = opener or urllib.request.build_opener()
    with opener.open(urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
        return parse_settings_text(gcode_tail_text(r))


# ------------------------------------------------------------------
# Filament used and what it cost.
# ------------------------------------------------------------------

PRINTS_LOG_FILE = "prints_log.json"     # prints started from Workbench: what the slicer said they use
PRINTS_LOG_MAX = 1000
FILAMENT_MONTHS = 6
LAN_JOBS_MAX = 400
DENSITY = {"PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "PC": 1.20, "PA": 1.14, "NYLON": 1.14}


def _split_list(v) -> list[str]:
    """Orca's list settings: "a;b" or "a,b", each maybe in quotes."""
    v = str(v or "").strip()
    if not v:
        return []
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', v) if v.startswith('"') else re.split(r"\s*[;,]\s*", v)
    return [p.strip() for p in parts]


def _nums(v) -> list[float]:
    return [float(x) for x in re.findall(r"-?[0-9]+(?:\.[0-9]+)?", str(v or ""))]


def plate_usage(cfg: dict) -> dict:
    """What the slicer says a plate uses, per filament: grams, mm, preset names, types and price per kg."""
    grams, mm = _nums(cfg.get("filament used [g]")), _nums(cfg.get("filament used [mm]"))
    if not grams and cfg.get("total filament used [g]"):
        grams = _nums(cfg.get("total filament used [g]"))[:1]
    names = _split_list(cfg.get("filament_settings_id"))
    types, costs = _split_list(cfg.get("filament_type")), _nums(cfg.get("filament_cost"))
    keep = [i for i, g in enumerate(grams) if g > 0]
    pick = lambda xs, i, d: xs[i] if i < len(xs) else d
    return clean_usage({"grams": [grams[i] for i in keep], "mm": [pick(mm, i, 0.0) for i in keep],
                        "names": [pick(names, i, "") for i in keep], "types": [pick(types, i, "") for i in keep],
                        "costs": [pick(costs, i, 0.0) for i in keep]})


def log_print(dn: str, printer: str, name: str, usage: dict, at: float | None = None) -> None:
    """Remember a print Workbench started, with what its file uses (for 📊 Stats)."""
    usage = clean_usage(usage)
    if not usage:
        return
    log_ = read_store(PRINTS_LOG_FILE, [])
    log_.append({"dn": dn, "printer": printer, "name": name, "start": int(at or time.time()), **usage})
    write_store(PRINTS_LOG_FILE, log_[-PRINTS_LOG_MAX:])


def lan_jobs(e: dict, since: float, getter=lan_get) -> list[dict]:
    """Moonraker's print history (newest first) back to `since`: the filament really used, cancelled prints too."""
    moon, jobs, start = e.get("moonraker"), [], 0
    if not moon:
        return []
    while len(jobs) < LAN_JOBS_MAX:
        r = lan_json(f"{moon}/server/history/list?limit=100&start={start}&since={int(since)}&order=desc", getter)
        got = [j for j in r.get("jobs") or [] if isinstance(j, dict)]
        jobs += got
        if len(got) < 100:
            break
        start += 100
    return jobs[:LAN_JOBS_MAX]


def lan_job_usage(job: dict) -> dict | None:
    """One Moonraker job -> grams per filament. Uses the file's own weight when the slicer wrote one; otherwise
    works it out from the length (1.75 mm filament and the material's usual density) and says it's an estimate."""
    used = max(0.0, _num(job.get("filament_used"), 0.0))
    if used <= 0:
        return None
    md = job.get("metadata") if isinstance(job.get("metadata"), dict) else {}
    names, types = _split_list(md.get("filament_name")), _split_list(md.get("filament_type"))
    total_mm, total_g = _num(md.get("filament_total"), 0.0), _num(md.get("filament_weight_total"), 0.0)
    weights = [w for w in (md.get("filament_weights") or []) if isinstance(w, (int, float))] \
        if isinstance(md.get("filament_weights"), list) else []
    est = not (total_mm and total_g)
    if not est:
        grams = min(total_g * used / total_mm, total_g * 1.05)
    else:
        dens = DENSITY.get((types[0] if types else "PLA").upper(), 1.24)
        grams = used * math.pi * (1.75 / 2) ** 2 / 1000 * dens
    split = [w / sum(weights) for w in weights] if len(weights) > 1 and sum(weights) > 0 else [1.0]
    pick = lambda xs, i: xs[i] if i < len(xs) else (xs[0] if len(xs) == 1 and len(split) == 1 else "")
    status = str(job.get("status") or "")
    return {"name": os.path.basename(str(job.get("filename") or "Print")), "start": _int(job.get("start_time"), 0),
            "grams": [round(grams * f, 2) for f in split], "names": [pick(names, i) for i in range(len(split))],
            "types": [pick(types, i) for i in range(len(split))], "costs": [], "mm": round(used, 1),
            "est": est, "status": {"completed": "Done", "cancelled": "Cancelled", "in_progress": "Printing"}.get(
                status, "Failed" if status else "")}


def collect_usage(printers: list[dict], lan: dict, cloud_items: list[dict], logged: list[dict], since: float,
                  getter=lan_get) -> tuple[list[dict], list[str]]:
    """Filament use per print, from the best source each printer has:
    1. Klipper on your network (Moonraker history): what was really used, cancelled and failed prints too.
    2. Creality Cloud's history, when a record carries a weight.
    3. Prints Workbench started: what the slicer said the file uses.
    Returns (records, notes about printers that couldn't be read)."""
    names = {p["deviceName"]: p["name"] for p in printers}
    out, notes, klipper = [], [], set()
    for dn, e in lan.items():
        if dn not in names or not e.get("moonraker"):
            continue
        try:
            for j in lan_jobs(e, since, getter):
                u = lan_job_usage(j)
                if u and u["start"] >= since:
                    out.append({**u, "dn": dn, "printer": names[dn], "source": "klipper"})
            klipper.add(dn)
        except Exception as exc:
            notes.append(f"{names[dn]}: couldn't read Klipper's history ({str(exc)[:80]}).")
    cloud = []
    for h in cloud_items:
        if h.get("grams") and h.get("dn") not in klipper and _secs(h.get("start")) >= since:
            cloud.append({"dn": h.get("dn") or "", "printer": h.get("printer") or h.get("model") or "Printer",
                          "name": h.get("name") or "Print", "start": _secs(h.get("start")), "grams": [h["grams"]],
                          "names": [""], "types": [""], "costs": [], "mm": 0.0, "est": False,
                          "status": h.get("label") or "", "source": "cloud"})
    out += cloud
    for r in logged:
        dn, start = str(r.get("dn") or ""), _int(r.get("start"), 0)
        if dn in klipper or start < since:
            continue
        if any(c["dn"] == dn and abs(c["start"] - start) < 1800 for c in cloud):
            continue    # the cloud already has this one
        u = clean_usage(r)
        if u:
            out.append({"dn": dn, "printer": names.get(dn) or str(r.get("printer") or "Printer"),
                        "name": str(r.get("name") or "Print"), "start": start, "grams": u["grams"],
                        "names": u["names"], "types": u["types"], "costs": u["costs"], "mm": round(sum(u["mm"]), 1),
                        "est": False, "status": "", "source": "workbench"})
    out.sort(key=lambda r: -r["start"])
    return out, notes


def first_number(v):
    n = _nums(v[0] if isinstance(v, (list, tuple)) and v else v)
    return n[0] if n else None


def filament_summary(usage: list[dict], price_for, now: float, months: int = FILAMENT_MONTHS) -> dict:
    """Grams, metres and cost per 7/30/90-day window, per printer and per month, plus the newest prints.
    price_for(name, type, file_price) -> price per kg, or None when nobody said."""
    def cost_of(r):
        total, unpriced = 0.0, 0.0
        for i, g in enumerate(r["grams"]):
            name = r["names"][i] if i < len(r["names"]) else ""
            typ = r["types"][i] if i < len(r["types"]) else ""
            fp = r["costs"][i] if i < len(r.get("costs") or []) else 0.0
            price = price_for(name, typ, fp or None)
            if price is None:
                unpriced += g
            else:
                total += g / 1000 * price
        return total, unpriced

    rows = []
    for r in usage:
        c, un = cost_of(r)
        rows.append({**r, "g": round(sum(r["grams"]), 2), "m": round(r.get("mm", 0.0) / 1000, 2),
                     "cost": round(c, 2), "unpriced": round(un, 2)})
    wins = {}
    for days in STATS_WINDOWS:
        since = now - days * 86400
        sel = [r for r in rows if r["start"] >= since]
        per = {}
        for r in sel:
            p = per.setdefault(r["printer"], {"printer": r["printer"], "prints": 0, "g": 0.0, "m": 0.0, "cost": 0.0})
            p["prints"] += 1
            p["g"] += r["g"]
            p["m"] += r["m"]
            p["cost"] += r["cost"]
        wins[str(days)] = {"prints": len(sel), "g": round(sum(r["g"] for r in sel), 1),
                           "m": round(sum(r["m"] for r in sel), 1), "cost": round(sum(r["cost"] for r in sel), 2),
                           "unpriced": round(sum(r["unpriced"] for r in sel), 1),
                           "est": sum(1 for r in sel if r.get("est")),
                           "printers": sorted(({**p, "g": round(p["g"], 1), "m": round(p["m"], 1),
                                                "cost": round(p["cost"], 2)} for p in per.values()),
                                              key=lambda p: (-p["g"], p["printer"].lower()))}
    lt = time.localtime(now)
    keys = []
    y, mth = lt.tm_year, lt.tm_mon
    for _ in range(months):
        keys.append(f"{y}-{mth:02d}")
        y, mth = (y - 1, 12) if mth == 1 else (y, mth - 1)
    month = {k: {"month": k, "prints": 0, "g": 0.0, "cost": 0.0} for k in keys}
    for r in rows:
        k = time.strftime("%Y-%m", time.localtime(r["start"]))
        if k in month:
            month[k]["prints"] += 1
            month[k]["g"] += r["g"]
            month[k]["cost"] += r["cost"]
    fil = {}
    for r in rows:
        if r["start"] < now - 90 * 86400:
            continue
        for i, g in enumerate(r["grams"]):
            name = r["names"][i] if i < len(r["names"]) else ""
            typ = r["types"][i] if i < len(r["types"]) else ""
            key = name or (f"type:{typ}" if typ else "")
            if not key:
                continue
            f = fil.setdefault(key, {"key": key, "name": name, "type": typ, "g": 0.0,
                                     "filePrice": (r.get("costs") or [0])[i] if i < len(r.get("costs") or []) else 0})
            f["g"] += g
    return {"windows": wins,
            "months": [{**m, "g": round(m["g"], 1), "cost": round(m["cost"], 2)} for m in month.values()],
            "recent": [{k: r[k] for k in ("name", "printer", "start", "g", "m", "cost", "unpriced", "status", "est",
                                           "source")} for r in rows[:30]],
            "filaments": sorted(({**f, "g": round(f["g"], 1)} for f in fil.values()), key=lambda f: -f["g"]),
            "at": int(now)}


def make_price_for(overrides: dict, orca_prices: dict):
    """Price per kg: your own price for that filament, then its Orca preset, then the price in the file,
    then your price for that material type."""
    def price_for(name, typ, file_price):
        for v in (overrides.get(name) if name else None, orca_prices.get(name) if name else None, file_price,
                  overrides.get("type:" + typ.upper()) if typ else None):
            n = _num(v)
            if n is not None and n > 0:
                return n
        return None
    return price_for


def clean_prices(raw) -> dict:
    out = {}
    for k, v in (raw.items() if isinstance(raw, dict) else []):
        n = _num(v)
        if isinstance(k, str) and 0 < len(k) <= 80 and n is not None and 0 < n < 100_000:
            out[k] = round(n, 2)
    return dict(list(out.items())[:300])


# ------------------------------------------------------------------
# Time-lapses: Klipper's moonraker-timelapse files on your network, and Creality Cloud's list.
# ------------------------------------------------------------------

VIDEO_EXT = (".mp4", ".webm", ".mkv", ".mov", ".avi")
COVER_MAX_BYTES = 1_500_000


def lan_timelapses(e: dict, getter=lan_get) -> list[dict]:
    moon = e.get("moonraker")
    if not moon:
        return []
    files = lan_json(f"{moon}/server/files/list?root=timelapse", getter)
    files = files if isinstance(files, list) else []
    by = {str(f.get("path") or f.get("filename") or ""): f for f in files if isinstance(f, dict)}
    out = []
    for path, f in by.items():
        if not path.lower().endswith(VIDEO_EXT) or ".." in path:
            continue
        stem = os.path.splitext(path)[0]
        cover = next((stem + x for x in (".jpg", ".png") if stem + x in by), "")
        out.append({"name": os.path.basename(path), "path": path, "size": _int(f.get("size"), 0),
                    "time": _int(f.get("modified"), 0), "cover": cover,
                    "url": f"{moon}/server/files/timelapse/" + urllib.parse.quote(path)})
    return sorted(out, key=lambda t: -t["time"])


def lan_cover(e: dict, path: str, getter=lan_get) -> str:
    if not e.get("moonraker") or ".." in path or not path.lower().endswith((".jpg", ".png")):
        raise ValueError("Not a time-lapse picture.")
    ctype, data = getter(f"{e['moonraker']}/server/files/timelapse/" + urllib.parse.quote(path), COVER_MAX_BYTES)
    if not _is_image(ctype, data):
        raise RuntimeError("Not a picture.")
    mime = "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def _first(d: dict, keys) -> str:
    for k in keys:
        if d.get(k) not in (None, ""):
            return str(d[k])
    return ""


def parse_cloud_videos(res: dict) -> list[dict]:
    """Creality Cloud's time-lapse list. The reply's field names aren't confirmed yet, so look for likely ones."""
    r = res.get("result") if isinstance(res, dict) else None
    lst = r if isinstance(r, list) else next((r.get(k) for k in ("list", "videoList", "records", "rows", "data")
                                              if isinstance(r, dict) and isinstance(r.get(k), list)), [])
    out = []
    for v in lst or []:
        if not isinstance(v, dict):
            continue
        url = _first(v, ("videoUrl", "url", "fileUrl", "videoPath", "playUrl", "downloadUrl"))
        if not url.startswith("https://"):
            continue
        cover = _first(v, ("coverUrl", "cover", "thumbnail", "thumbnailUrl", "imgUrl", "picUrl", "imageUrl"))
        out.append({"name": _first(v, ("name", "fileName", "videoName", "title")) or os.path.basename(
                        urllib.parse.urlsplit(url).path) or "Time-lapse",
                    "time": _secs(_first(v, ("createTime", "ctime", "startTime", "recordTime", "time", "updateTime"))),
                    "size": _int(_first(v, ("size", "fileSize")), 0), "url": url,
                    "cover": cover if cover.startswith("https://") else ""})
    return sorted(out, key=lambda t: -t["time"])


def cloud_timelapses(uid: str, token: str, duid: str, dn: str) -> list[dict]:
    """Not confirmed against a real reply yet: tries the likely request shapes, read-only, and logs the first reply
    (without account details) so the format can be checked."""
    last = None
    for body in ({"deviceName": dn, "page": 1, "pageSize": 50}, {"dn": dn, "page": 1, "pageSize": 50}):
        try:
            res = cxy_post_json("/api/cxy/v2/device/localRecordVideoList", body, uid, token, duid)
        except Exception as exc:
            last = exc
            continue
        log(f"[Workbench] Time-lapse list reply ({list(body)[0]}): {_cloud_reply_for_log(res)[:1500]}")
        return parse_cloud_videos(res)
    raise RuntimeError(str(last)[:200] if last else "no reply")


def video_url_ok(url: str, lan: dict) -> bool:
    """Only open time-lapses: Klipper's timelapse folder on a printer you set up, or Creality's own file hosts."""
    url = str(url or "")
    if any(e.get("moonraker") and url.startswith(e["moonraker"] + "/server/files/timelapse/") and ".." not in url
           for e in lan.values()):
        return True
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and host.endswith((".creality.com", ".crealitycloud.com", ".aliyuncs.com"))


CLOUD_WEB_WORKBENCH = "https://www.crealitycloud.com/flowslicer/device"


PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Creality Cloud Workbench</title>
<style>
/* rl: no-look */
/* Colours come from the shared theme block (_shared/theme.css) at the end of this style.
   Workbench keeps its own purple design; html:root outranks the shared :root. */
html:root{
  --rl-accent:#a855f7; --rl-accent-2:#c084fc; --rl-accent-text:#e9d5ff;
  --wb-on-accent:#160a22; --wb-title:linear-gradient(90deg,#d8b4fe,#a855f7);
  --wb-ok:#22c55e; --wb-warn:#f59e0b; --wb-danger:#ef5350; --wb-info:#38bdf8;
  --wb-ok-text:#86efac; --wb-bad-text:#fca5a5; --wb-warn-text:#fde68a; --wb-danger-text:#fecaca; --wb-soft-text:#c4b5fd;
}
html:root[data-orca-theme="light"]{
  --rl-accent:#7e22ce; --rl-accent-2:#9333ea; --rl-accent-text:#6b21a8;
  --wb-on-accent:#ffffff; --wb-title:linear-gradient(90deg,#7e22ce,#6b21a8);
  --wb-ok:#15803d; --wb-warn:#b45309; --wb-danger:#c62828; --wb-info:#0369a1;
  --wb-ok-text:#166534; --wb-bad-text:#b91c1c; --wb-warn-text:#92400e; --wb-danger-text:#991b1b; --wb-soft-text:#6d28d9;
}
:root{
  --bg: var(--rl-field);
  --panel: var(--rl-panel);
  --card: var(--rl-card);
  --border: var(--rl-border);
  --fg: var(--rl-fg);
  --muted: var(--rl-muted);
  --accent: var(--rl-accent);
  --accent-2: var(--rl-accent-2);
  --accent-fg: var(--wb-on-accent);
  --ok: var(--wb-ok);
  --warn: var(--wb-warn);
  --danger: var(--wb-danger);
  --info: var(--wb-info);
}
*{box-sizing:border-box;}
html,body{margin:0;height:100%;background:var(--rl-canvas);color:var(--fg);font:13.5px/1.45 var(--rl-font);}
button{font:inherit;}
.app{display:flex;flex-direction:column;height:100vh;overflow:hidden;}

.topbar{display:flex;align-items:center;gap:14px;padding:12px 18px;background:var(--panel);border-bottom:1px solid var(--border);
  box-shadow:0 1px 0 color-mix(in srgb,var(--rl-accent) 35%,transparent),0 6px 18px -10px color-mix(in srgb,var(--rl-accent) 55%,transparent);flex-shrink:0;}
.brand{display:flex;align-items:center;gap:9px;font-weight:800;font-size:15px;white-space:nowrap;
  background:var(--wb-title);-webkit-background-clip:text;background-clip:text;color:transparent;}
.unoff{font-size:10.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--wb-warn-text);border:1px solid color-mix(in srgb,var(--wb-warn) 50%,transparent);background:color-mix(in srgb,var(--wb-warn) 12%,transparent);border-radius:999px;padding:2px 8px;margin-left:-6px;white-space:nowrap;cursor:help;}
.brand-dot{width:10px;height:10px;border-radius:50%;background:var(--accent);box-shadow:0 0 10px var(--accent);}
.tabs{display:flex;gap:6px;}
.pill{background:var(--card);border:1px solid var(--border);color:var(--muted);border-radius:999px;padding:6px 14px;cursor:pointer;font-size:12.5px;font-weight:600;}
.pill:hover{color:var(--fg);}
.pill.active{background:linear-gradient(135deg,color-mix(in srgb,var(--rl-accent) 28%,transparent),color-mix(in srgb,var(--rl-accent-2) 14%,transparent));border-color:var(--accent);color:var(--rl-accent-text);}
.spacer{flex:1;}
.updated{font-size:12px;color:var(--muted);white-space:nowrap;}
.icon-btn{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:999px;padding:6px 12px;cursor:pointer;font-size:12.5px;font-weight:600;}
.icon-btn:hover{border-color:var(--accent);}
.auth-btn{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:999px;padding:6px 14px;cursor:pointer;font-size:12.5px;font-weight:600;display:flex;align-items:center;gap:6px;white-space:nowrap;}
.auth-btn.signed-in{border-color:var(--accent);color:var(--rl-accent-text);padding:4px 12px 4px 6px;}
.auth-avatar{width:22px;height:22px;border-radius:50%;object-fit:cover;background:var(--accent);color:var(--accent-fg);display:inline-flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;}

.content{flex:1;overflow-y:auto;padding:18px 20px;}
.summary{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px;}
.chip{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:8px 14px;cursor:pointer;display:flex;gap:8px;align-items:baseline;color:var(--muted);font-size:12.5px;font-weight:600;}
.chip b{font-size:18px;color:var(--fg);}
.chip.active{border-color:var(--accent);background:color-mix(in srgb,var(--rl-accent) 12%,transparent);color:var(--rl-accent-text);}
.note{color:var(--muted);font-size:12.5px;margin:-4px 0 14px;}

.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));grid-auto-rows:1fr;gap:14px;align-items:stretch;}
.card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:12px 14px;cursor:pointer;display:flex;flex-direction:column;gap:10px;transition:transform .12s,border-color .12s,box-shadow .12s;}
.card:hover{transform:translateY(-2px);border-color:var(--accent);box-shadow:0 8px 22px -12px color-mix(in srgb,var(--rl-accent) 70%,transparent);}
.card.offline{opacity:.55;}
.card-head{display:flex;gap:12px;align-items:center;}
.pimg{width:54px;height:54px;border-radius:10px;background:var(--rl-well);object-fit:contain;flex-shrink:0;}
.pname{font-weight:700;font-size:14.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pmodel{font-size:12px;color:var(--muted);}
.badge{margin-left:auto;align-self:flex-start;border-radius:999px;padding:3px 10px;font-size:11.5px;font-weight:700;white-space:nowrap;border:1px solid transparent;}
.b-Printing{background:color-mix(in srgb,var(--wb-info) 15%,transparent);color:var(--info);border-color:color-mix(in srgb,var(--wb-info) 40%,transparent);}
.b-Paused{background:color-mix(in srgb,var(--wb-warn) 15%,transparent);color:var(--warn);border-color:color-mix(in srgb,var(--wb-warn) 40%,transparent);}
.b-Error{background:color-mix(in srgb,var(--wb-danger) 15%,transparent);color:var(--danger);border-color:color-mix(in srgb,var(--wb-danger) 45%,transparent);}
.b-Complete{background:color-mix(in srgb,var(--wb-ok) 15%,transparent);color:var(--ok);border-color:color-mix(in srgb,var(--wb-ok) 40%,transparent);}
.b-Idle{background:color-mix(in srgb,var(--wb-ok) 10%,transparent);color:var(--wb-ok-text);border-color:color-mix(in srgb,var(--wb-ok) 30%,transparent);}
.b-Cancelled{background:color-mix(in srgb,var(--rl-muted) 15%,transparent);color:var(--muted);border-color:var(--border);}
.b-Offline{background:transparent;color:var(--muted);border-color:var(--border);}
.temps{display:flex;gap:14px;font-size:12.5px;color:var(--muted);}
.temps b{color:var(--fg);font-weight:600;}
.job{font-size:12.5px;}
.job .file{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600;}
.bar{height:7px;background:var(--rl-well);border-radius:999px;overflow:hidden;margin:6px 0 4px;}
.bar i{display:block;height:100%;background:linear-gradient(90deg,#7e22ce,var(--rl-accent-2));border-radius:999px;}
.job .meta{display:flex;justify-content:space-between;color:var(--muted);font-size:12px;}
.swatches{display:flex;gap:8px;flex-wrap:wrap;align-items:center;}
.swbox{display:inline-flex;gap:3px;}
.sw{width:18px;height:18px;border-radius:5px;border:1px solid var(--rl-border-strong);background:var(--rl-well);}
.sw.empty{background:repeating-linear-gradient(45deg,var(--rl-well),var(--rl-well) 3px,var(--rl-hover) 3px,var(--rl-hover) 6px);}
.small{font-size:12px;color:var(--muted);}

.empty-state{text-align:center;color:var(--muted);padding:60px 20px;}
.empty-state h3{color:var(--fg);margin:0 0 6px;}
.btn{background:linear-gradient(135deg,#9333ea,#7e22ce);color:#fff;border:0;border-radius:8px;padding:8px 16px;font-weight:700;cursor:pointer;}
.btn:hover{filter:brightness(1.12);}
.btn.secondary{background:var(--card);border:1px solid var(--border);color:var(--fg);}
.btn:disabled{opacity:.5;cursor:not-allowed;}
.error-line{color:var(--danger);font-size:12.5px;margin-bottom:10px;}

.hist{display:flex;flex-direction:column;gap:8px;max-width:980px;}
.hrow{display:flex;gap:12px;align-items:center;background:var(--card);border:1px solid var(--border);border-radius:10px;padding:8px 12px;}
.hrow img{width:52px;height:52px;border-radius:8px;object-fit:cover;background:var(--rl-well);flex-shrink:0;}
.hmain{flex:1;min-width:0;}
.hname{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hsub{font-size:12px;color:var(--muted);}
.more{margin:14px 0;}

.backdrop{position:fixed;inset:0;background:var(--rl-overlay);display:none;align-items:center;justify-content:center;z-index:50;padding:20px;}
.backdrop.open{display:flex;}
.modal{background:var(--panel);border:1px solid var(--border);border-radius:14px;width:100%;max-width:760px;max-height:88vh;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 20px 50px var(--rl-shadow);}
.modal.narrow{max-width:440px;}
.mhead{display:flex;align-items:center;gap:12px;padding:14px 18px;border-bottom:1px solid var(--border);}
.mhead h3{margin:0;font-size:16px;}
.close{margin-left:auto;background:transparent;border:0;color:var(--muted);font-size:22px;cursor:pointer;line-height:1;}
.mbody{padding:16px 18px;overflow-y:auto;}
.section{margin-bottom:18px;}
.section h4{margin:0 0 8px;font-size:12px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);}
.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:8px;}
.kv div{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:7px 10px;}
.kv span{display:block;font-size:11px;color:var(--muted);}
.kv b{font-weight:600;}
.box{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin-bottom:8px;}
.box-head{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin-bottom:8px;}
.slots{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;}
.slot{display:flex;gap:8px;align-items:center;font-size:12px;}
.slot .sw{width:24px;height:24px;flex-shrink:0;}
.files{width:100%;border-collapse:collapse;font-size:12.5px;}
.files td{padding:6px 8px;border-top:1px solid var(--border);}
.files td:last-child{width:1%;white-space:nowrap;text-align:right;}
.send{max-width:980px;}
.send .panel{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px 16px;margin-bottom:14px;}
.send h4{margin:0 0 10px;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);}
.send select,.send input[type=text]{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);padding:8px 10px;font:inherit;}
.send select:focus,.send input[type=text]:focus{outline:none;border-color:var(--accent);}
.plateinfo{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;}
.prow{display:grid;grid-template-columns:26px 44px 1fr auto;gap:10px;align-items:center;padding:8px 6px;border-top:1px solid var(--border);}
.prow:first-of-type{border-top:0;}
.prow img{width:40px;height:40px;border-radius:8px;object-fit:contain;background:var(--rl-well);}
.prow.dis{opacity:.45;}
.prow input{width:17px;height:17px;accent-color:var(--rl-accent);}
.prow .why{font-size:11.5px;color:var(--muted);}
.prow .mm{font-size:11.5px;color:var(--wb-warn-text);max-width:340px;text-align:right;}
.sendbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;}
.flog{margin-top:12px;font-size:12.5px;display:flex;flex-direction:column;gap:4px;}
.flog .ok{color:var(--wb-ok-text);} .flog .bad{color:var(--wb-bad-text);} .flog .warn{color:var(--wb-warn-text);}
.files td:nth-child(2),.files td:nth-child(3){color:var(--muted);white-space:nowrap;text-align:right;}
.field{display:flex;flex-direction:column;gap:4px;margin-bottom:10px;}
.field input{background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);padding:8px 10px;font:inherit;}
.field input:focus{outline:none;border-color:var(--accent);}
.or{text-align:center;color:var(--muted);font-size:12px;margin:12px 0;}
.wait{display:none;gap:8px;flex-direction:column;margin-top:10px;}
.wait input{background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--muted);padding:6px 8px;font-size:11.5px;}
.status{font-size:12.5px;color:var(--muted);margin-top:10px;min-height:18px;}
.grid.controls{grid-template-columns:repeat(auto-fill,minmax(350px,1fr));}
.chip.ctl-toggle{margin-left:8px;}
.chip.ctl-toggle.active{background:linear-gradient(135deg,color-mix(in srgb,var(--rl-accent) 32%,transparent),color-mix(in srgb,var(--rl-accent-2) 16%,transparent));}
.ctl{border-top:1px solid var(--border);padding-top:10px;display:flex;flex-direction:column;gap:8px;cursor:default;}
.card > .ctl{margin-top:auto;}
.reads{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;}
.read{background:var(--rl-field);border:1px solid var(--border);border-radius:999px;padding:4px 12px;font-size:12px;color:var(--muted);white-space:nowrap;}
.read b{color:var(--fg);font-weight:600;margin-left:4px;}
.crow{display:flex;gap:6px;align-items:center;flex-wrap:wrap;}
.cspacer{flex:1;}
.clabel{font-size:11.5px;color:var(--muted);min-width:42px;}
.cb{background:var(--rl-field);border:1px solid var(--border);color:var(--fg);border-radius:7px;padding:5px 10px;cursor:pointer;font-size:12.5px;font-weight:600;line-height:1.2;}
.cb:hover:not(:disabled){border-color:var(--accent);background:color-mix(in srgb,var(--rl-accent) 12%,transparent);}
.cb:active:not(:disabled){transform:translateY(1px);}
.cb:disabled{opacity:.35;cursor:not-allowed;}
.cb.danger{background:color-mix(in srgb,var(--wb-danger) 18%,transparent);border-color:var(--danger);color:var(--wb-danger-text);}
.cb.sel{background:color-mix(in srgb,var(--rl-accent) 25%,transparent);border-color:var(--accent);color:var(--rl-accent-text);}
.jogwrap{display:flex;gap:14px;align-items:center;flex-wrap:wrap;}
.pad{display:grid;grid-template-columns:repeat(3,38px);grid-template-rows:repeat(3,32px);gap:4px;}
.pad .cb,.zcol .cb{padding:0;display:flex;align-items:center;justify-content:center;}
.pad .mid{display:flex;align-items:center;justify-content:center;font-size:10.5px;color:var(--muted);}
.zcol{display:grid;grid-template-rows:repeat(2,32px);gap:4px;width:46px;}
.steps{display:flex;flex-direction:column;gap:4px;}
.steps .row{display:flex;gap:4px;}
.cmsg{font-size:12px;color:var(--muted);min-height:16px;}
.cmsg.bad{color:var(--danger);}
.cmsg.good{color:var(--wb-soft-text);}
.tune2{display:flex;flex-direction:column;background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;}
.trow{display:grid;grid-template-columns:96px 190px 1fr;gap:12px;align-items:center;padding:9px 12px;}
.trow + .trow{border-top:1px solid var(--border);}
.tl{font-weight:600;font-size:12.5px;}
.tin{display:flex;align-items:center;gap:6px;}
.tin .box{display:flex;align-items:center;background:var(--bg);border:1px solid var(--border);border-radius:7px;padding:0 8px;height:28px;}
.tin .box:focus-within{border-color:var(--accent);}
.tin input[type=number]{width:46px;background:transparent;border:0;color:var(--fg);font:inherit;outline:none;-moz-appearance:textfield;}
.tin input[type=number]::-webkit-inner-spin-button{display:none;}
.tin .unit{font-size:11.5px;color:var(--muted);}
.tin input[type=range]{width:96px;accent-color:var(--rl-accent);}
.tin .rv{font-size:12px;width:34px;text-align:right;color:var(--fg);}
.presets{display:flex;gap:5px;flex-wrap:wrap;align-items:center;}
.presets .cb{padding:4px 9px;font-size:12px;}
.presets .cb.off{color:var(--wb-bad-text);}
.mrow{display:flex;gap:6px;flex-wrap:wrap;align-items:center;}
.cb.mac{border-color:color-mix(in srgb,var(--rl-accent) 45%,transparent);}
.cb.armed{background:color-mix(in srgb,var(--wb-warn) 20%,transparent);border-color:var(--warn);color:var(--wb-warn-text);}
.gbox textarea,.madd textarea,.madd input,.madd select{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);padding:7px 9px;font:12.5px/1.4 ui-monospace,Consolas,monospace;}
.madd input,.madd select{font:inherit;}
.gbox textarea:focus,.madd textarea:focus,.madd input:focus{outline:none;border-color:var(--accent);}
.gbox .crow{margin-top:6px;}
.recent{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;}
.recent .cb{font:11.5px ui-monospace,Consolas,monospace;max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.mlist{display:flex;flex-direction:column;gap:6px;margin-bottom:10px;}
.mitem{display:flex;gap:10px;align-items:center;background:var(--card);border:1px solid var(--border);border-radius:8px;padding:7px 10px;}
.mitem .mt{flex:1;min-width:0;}
.mitem code{display:block;font-size:11.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.mitem .scope{font-size:11px;color:var(--muted);white-space:nowrap;}
.madd{display:grid;grid-template-columns:1fr 1fr;gap:8px;}
.madd .full{grid-column:1/-1;}
.foot{font-size:11.5px;color:var(--muted);text-align:center;padding:14px 0 4px;}
.eta{color:var(--muted);font-size:12px;}
.cardcam{font-size:12px;margin-left:6px;cursor:help;}
.hbtns{display:flex;gap:6px;margin-left:auto;align-items:center;}
.cam{position:relative;height:260px;background:#000;border-radius:10px;overflow:hidden;display:flex;align-items:center;justify-content:center;border:1px solid var(--border);}
.cam img{display:block;flex-shrink:0;transition:none;}
.ccam{position:relative;height:150px;background:#000;border-radius:9px;overflow:hidden;display:flex;align-items:center;justify-content:center;margin:-2px 0 0;}
.ccam > span{display:contents;}
.ccam img{display:block;flex-shrink:0;}
.ccam .cnote{position:absolute;left:6px;bottom:5px;font-size:10.5px;color:#ddd;background:rgba(0,0,0,.55);padding:1px 7px;border-radius:999px;}
.ccam .cnote:empty{display:none;}
.ccam.off{background:var(--rl-well);}
.modal.wide{max-width:1180px;}
.dbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:8px 18px;border-bottom:1px solid var(--border);background:var(--card);}
.dbar .read{background:var(--panel);}
.dbar .dprog{flex:1;min-width:160px;display:flex;align-items:center;gap:8px;font-size:12px;color:var(--muted);white-space:nowrap;}
.dbar .dprog .bar{flex:1;margin:0;min-width:60px;}
.dbar .ctl{border:0;padding:0;flex-direction:row;gap:6px;margin-left:auto;}
.dgrid{display:grid;grid-template-columns:1fr;gap:18px;align-items:start;}
.dleft,.dright{min-width:0;}
@media (min-width:1000px){
  .dgrid{grid-template-columns:minmax(340px,5fr) 7fr;}
  .dgrid.bigcam{grid-template-columns:7fr 5fr;}
  .dleft{position:sticky;top:0;max-height:calc(88vh - 150px);overflow-y:auto;padding-right:4px;}
}
.dtabs{display:flex;gap:2px;flex-wrap:wrap;border-bottom:1px solid var(--border);margin-bottom:14px;position:sticky;top:-16px;background:var(--panel);z-index:2;padding-top:6px;}
.dtab{background:transparent;border:0;border-bottom:2px solid transparent;color:var(--muted);padding:7px 11px;cursor:pointer;font-weight:600;font-size:12.5px;}
.dtab:hover{color:var(--fg);}
.dtab.active{color:var(--rl-accent-text);border-bottom-color:var(--accent);}
.dtab small{font-weight:600;color:var(--muted);margin-left:3px;}
.dpane{display:none;}
.dpane.on{display:block;}
.dpane > .section:first-child > h4{display:none;}
.ffind{background:var(--bg);border:1px solid var(--border);border-radius:7px;color:var(--fg);padding:5px 9px;font:inherit;min-width:160px;}
.ffind:focus{outline:none;border-color:var(--accent);}
.cam .camnote{position:absolute;left:8px;bottom:6px;font-size:11px;color:#ddd;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:999px;}
.lanrow{display:flex;gap:6px;align-items:center;flex-wrap:wrap;}
.lanrow input{flex:1;min-width:180px;background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);padding:6px 9px;font:inherit;}
.lanrow input:focus{outline:none;border-color:var(--accent);}
.kmsg{background:color-mix(in srgb,var(--wb-info) 10%,transparent);border:1px solid color-mix(in srgb,var(--wb-info) 35%,transparent);border-radius:8px;padding:6px 10px;font-size:12.5px;margin-bottom:6px;}
.mesh{display:grid;gap:2px;margin-top:8px;}
.mesh i{display:block;height:22px;border-radius:3px;font-style:normal;font-size:9.5px;color:#fff;text-shadow:0 0 2px #000;display:flex;align-items:center;justify-content:center;}
.meshkey{display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-top:4px;}
.objrow{display:flex;gap:8px;align-items:center;padding:5px 0;border-top:1px solid var(--border);font-size:12.5px;}
.objrow:first-child{border-top:0;}
.objrow .on{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.objrow.gone .on{text-decoration:line-through;color:var(--muted);}
.stats{max-width:980px;}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:10px;margin-bottom:14px;}
.tile{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:10px 14px;}
.tile span{display:block;font-size:11.5px;color:var(--muted);}
.tile b{font-size:22px;}
.stbl{width:100%;border-collapse:collapse;font-size:12.5px;background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;margin-bottom:14px;}
.stbl th{text-align:left;font-size:11.5px;color:var(--muted);font-weight:600;padding:7px 10px;}
.stbl td{padding:7px 10px;border-top:1px solid var(--border);}
.stbl td.n,.stbl th.n{text-align:right;white-space:nowrap;}
.sbar{height:6px;background:var(--rl-well);border-radius:999px;overflow:hidden;min-width:80px;}
.sbar i{display:block;height:100%;background:var(--rl-accent);}
.hfilters{display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap;align-items:center;}
.hfilters select{background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);padding:6px 9px;font:inherit;}
@media (forced-colors:active){
  .bar{border:1px solid CanvasText;}
  .bar i{forced-color-adjust:none;background:Highlight;}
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
/* 1.6.0: queue, Print again, time-lapses, filament, toast */
.qline{margin-top:8px;padding:8px 10px;border:1px dashed var(--border);border-radius:10px;display:flex;flex-direction:column;gap:6px;}
.qhead{font-size:12.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.qhead b{color:var(--fg);}
.cb.qgo{background:color-mix(in srgb,var(--wb-ok) 20%,transparent);border-color:var(--ok);color:var(--wb-ok-text);}
.qjob.ok{color:var(--wb-ok-text);} .qjob.bad{color:var(--wb-bad-text);}
.files.qtbl td:nth-child(2){text-align:left;color:var(--fg);white-space:normal;}
.qtbl td.qn{width:1%;color:var(--muted);text-align:right;}
.qtbl td.qb{white-space:nowrap;text-align:right;width:1%;}
.qtbl td.qb .cb{padding:3px 8px;}
.files td .cb+.cb{margin-left:4px;}
.hact{display:flex;gap:6px;align-items:center;margin-left:8px;}
.again{background:var(--card);border:1px solid var(--accent);border-top:0;border-radius:0 0 10px 10px;margin:-8px 0 8px;padding:10px 12px;display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:12.5px;}
.again select{max-width:260px;}
.tlgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:10px;}
.tl{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:8px;display:flex;flex-direction:column;gap:5px;min-width:0;}
.tlimg{aspect-ratio:16/9;background:var(--rl-well);border-radius:7px;overflow:hidden;display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:22px;}
.tlimg img{width:100%;height:100%;object-fit:cover;}
.tln{font-size:12.5px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.tlplayer{background:var(--rl-well);border:1px solid var(--border);border-radius:10px;padding:8px;margin-bottom:12px;}
.tlplayer video{width:100%;max-height:56vh;border-radius:7px;background:#000;display:block;margin-bottom:6px;}
.sech{margin:22px 0 10px;font-size:15px;}
.pin{width:78px;}
.toast{position:fixed;left:50%;bottom:22px;transform:translateX(-50%) translateY(20px);opacity:0;pointer-events:none;transition:.25s;background:var(--card);border:1px solid var(--accent);border-radius:10px;padding:10px 16px;font-size:13px;max-width:80vw;z-index:99;box-shadow:0 8px 30px rgba(0,0,0,.4);}
.toast.show{opacity:1;transform:translateX(-50%);}
.toast.bad{border-color:var(--danger);}
</style>
</head>
<body>
<div class="app">
  <div class="topbar">
    <div class="brand"><span class="brand-dot"></span>Creality Cloud Workbench</div><span class="unoff" title="Made by JaCaL. Not made by, or affiliated with, Creality.">Unofficial</span><span class="small" id="ver"></span>
    <div class="tabs">
      <button class="pill active" data-tab="printers">🖨 Printers</button>
      <button class="pill" data-tab="send" title="Send one sliced plate to one printer or several at once, or add it to their queues">📤 Send to printers</button>
      <button class="pill" data-tab="history">🕘 History</button>
      <button class="pill" data-tab="stats">📊 Stats</button>
    </div>
    <div class="spacer"></div>
    <span class="updated" id="updated"></span>
    <span id="rlLangBox"></span>
    <button class="icon-btn" id="refreshBtn" title="Refresh now">⟳ Refresh</button>
    <button class="auth-btn" id="authBtn">Sign In</button>
  </div>

  <div class="content" id="content">
    <div id="printersView">
      <div class="error-line" id="printersError" style="display:none"></div>
      <div class="summary" id="summary"></div>
      <div class="grid" id="grid"></div>
    </div>
    <div id="sendView" class="send" style="display:none">
      <div class="panel">
        <h4>1 · Sliced plate</h4>
        <div class="sendbar"><select id="plateSel" style="flex:1"></select><button class="cb" id="platesBtn">⟳ Find plates</button></div>
        <div class="plateinfo" id="plateInfo"></div>
        <div class="small" style="margin-top:8px">Slice in OrcaSlicer first. Workbench sends the G-code Orca made. If you use post-processing plugins, send with Cloud Uploader instead.</div>
      </div>
      <div class="panel">
        <h4>2 · Printers <span style="text-transform:none;letter-spacing:0;font-weight:400">· tick one or several: it's uploaded once and sent to all of them</span></h4>
        <div class="sendbar" style="margin-bottom:6px"><select id="farmMode" style="width:auto" title="Print straight away, or line it up in each printer's queue"><option value="now">Print now</option><option value="queue">Add to each printer's queue</option></select><button class="cb" id="farmAll">Tick every ready match</button><button class="cb" id="farmNone">Clear</button><span class="small" id="farmHelp">Only online, ready printers can be ticked. "Tick every ready match" picks the ones whose model matches the plate.</span></div>
        <div id="farmList"></div>
      </div>
      <div class="panel">
        <h4>3 · Print</h4>
        <div class="field" style="margin-bottom:10px"><label class="small" for="farmName">File name</label><input type="text" id="farmName"></div>
        <div class="sendbar"><button class="btn" id="farmGo" disabled>Print</button><button class="btn secondary" id="farmCancel" style="display:none">Cancel</button><span class="small" id="farmStatus"></span></div>
        <div class="flog" id="farmLog"></div>
      </div>
    </div>
    <div id="historyView" style="display:none">
      <div class="error-line" id="historyError" style="display:none"></div>
      <div class="hfilters"><select id="hPrinter"><option value="">Every printer</option></select>
        <select id="hResult"><option value="">Every result</option><option>Done</option><option>Failed</option><option>Cancelled</option><option>Printing</option><option>No result</option></select>
        <span class="small" id="hCount"></span></div>
      <div class="hist" id="hist"></div>
      <div class="more"><button class="btn secondary" id="moreBtn" style="display:none">Load more</button></div>
    </div>
    <div id="statsView" class="stats" style="display:none">
      <div class="error-line" id="statsError" style="display:none"></div>
      <div class="summary" id="statsWin"></div>
      <div id="statsBody"><div class="small">Loading…</div></div>
      <div id="filBody"></div>
    </div>
    <div class="foot">Controls go to the printer through Creality Cloud, the same way Creality's app sends them. Unofficial, not affiliated with Creality.</div>
  </div>
</div>

<div class="backdrop" id="detailBackdrop">
  <div class="modal wide">
    <div class="mhead"><img class="pimg" id="dImg" alt=""><div><h3 id="dName"></h3><div class="pmodel" id="dModel"></div></div>
      <span class="badge" id="dBadge" style="margin-left:12px"></span>
      <div class="hbtns"><button class="cb" id="dCloud" title="Opens Creality Cloud's own printer page in your web browser. Its live view works there for printers with a Creality camera or CrealityBridge video.">📹 Creality Cloud ↗</button><button class="close" data-close style="margin-left:4px">×</button></div></div>
    <div class="dbar" id="dBar"></div>
    <div class="mbody" id="dBody"><div class="dgrid" id="dGrid">
      <div class="dleft"><div id="dCam"></div><div id="dStatus"></div><div id="dObj"></div><div id="dCfs"></div></div>
      <div class="dright"><div class="dtabs" id="dTabs"></div>
        <div class="dpane" data-pane="ctl" id="dCtl"></div>
        <div class="dpane" data-pane="tune" id="dTune"></div>
        <div class="dpane" data-pane="files" id="dRest"></div>
        <div class="dpane" data-pane="macro" id="dMacro"></div>
        <div class="dpane" data-pane="lan" id="dLan"></div>
        <div class="dpane" data-pane="queue" id="dQueue"></div>
        <div class="dpane" data-pane="tl" id="dTl"><div id="tlPlayer"></div><div id="tlList"></div></div>
      </div></div></div>
  </div>
</div>

<div class="toast" id="toast"></div>

<div class="backdrop" id="loginBackdrop">
  <div class="modal narrow">
    <div class="mhead"><h3>Creality Cloud account</h3><button class="close" data-close>×</button></div>
    <div class="mbody">
      <div id="signedOutBox">
        <button class="btn" id="browserLoginBtn" style="width:100%">Sign in with Google, Apple, Facebook, X or email</button>
        <div class="wait" id="browserLoginWait">
          <div class="small">Waiting for you to finish signing in in your web browser… If it didn't open, copy this link into it:</div>
          <input id="browserLoginUrl" readonly onclick="this.select()">
          <button class="btn secondary" id="browserLoginCancel">Cancel</button>
        </div>
        <div class="or">or with your Creality password</div>
        <div class="field"><label class="small" for="email">Email</label><input id="email" type="email" autocomplete="username"></div>
        <div class="field"><label class="small" for="password">Password</label><input id="password" type="password" autocomplete="current-password"></div>
        <button class="btn secondary" id="emailLoginBtn" style="width:100%">Sign in</button>
      </div>
      <div id="signedInBox" style="display:none">
        <p id="signedInText" style="margin-top:0"></p>
        <button class="btn secondary" id="logoutBtn">Sign out</button>
      </div>
      <div class="status" id="loginStatus"></div>
    </div>
  </div>
</div>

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

const $ = id => document.getElementById(id);
const S = {signedIn:false, tab:"printers", printers:[], filter:"All", hist:[], histPage:1, timer:null, openDn:null, at:0,
  control:false, step:10, msg:{}, msgOk:{}, confirm:{}, tuneFor:null, macros:[], recent:{}, macroFor:null,
  plates:[], plateIdx:0, farmSel:{}, farmBusy:false, farmArmed:false, nameEdited:false,
  lan:{}, lanInfo:{}, lanMsg:{}, meshPick:{}, cam:null, objects:{}, objMsg:{}, filesMsg:{}, burstUntil:0, tuneSig:"",
  stats:null, statsWin:"30", statsBusy:false, hPrinter:"", hResult:"",
  dTab:"ctl", bigCam:false, cc:{}, ccT:0, cardCams:true, filesMore:{}, filesNext:{}, fFind:{},
  queue:{}, job:{}, alerts:false, tl:{}, tlCover:{}, tlAsked:{}, tlPlay:null, fil:null, filBusy:false,
  againIdx:null, histRows:[], farmMode:"now", toastT:0};
try{ S.cardCams=localStorage.getItem("wbCardCams")!=="0"; }catch(e){}
// Refresh: quick right after a command, every 3 s while something prints, slower when all are idle or offline.
const POLL = {burst:1500, printing:3000, idle:7000, offline:20000};

function esc(s){return String(s ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function dur(sec){sec=Math.max(0,Math.round(sec||0)); const h=Math.floor(sec/3600), m=Math.floor(sec%3600/60); return h?`${h}h ${m}m`:`${m}m`;}
function temp(v,t){if(v==null) return "–"; let s=`${Math.round(v)}°`; if(t) s+=` / ${Math.round(t)}°`; return s;}
function size(b){if(!b) return ""; const u=["B","KB","MB","GB"]; let i=0; while(b>=1024&&i<3){b/=1024;i++;} return `${b.toFixed(i?1:0)} ${u[i]}`;}
function setHtml(el, html){ if(el && el._h!==html){ el.innerHTML=html; el._h=html; } }
function clock(sec){ return new Date(Date.now()+sec*1000).toLocaleTimeString([], {hour:"numeric", minute:"2-digit"}); }
function eta(p){ if(!p.timeLeft||p.label!=="Printing") return ""; const d=new Date(Date.now()+p.timeLeft*1000), today=new Date();
  return "done ~"+(d.toDateString()===today.toDateString()?"":d.toLocaleDateString([], {weekday:"short"})+" ")+clock(p.timeLeft); }
function when(ts){if(!ts) return ""; if(ts>1e12) ts=Math.round(ts/1000); return new Date(ts*1000).toLocaleString([], {dateStyle:"medium", timeStyle:"short"});}

function renderAuth(signedIn, nick, avatar){
  S.signedIn = !!signedIn;
  const b=$("authBtn"); b.classList.toggle("signed-in", S.signedIn);
  if(!S.signedIn){ b.textContent="Sign In"; }
  else { const n=esc(nick||"Signed in"); b.innerHTML = avatar ? `<img class="auth-avatar" src="${esc(avatar)}" alt=""><span>${n}</span>` : `<span class="auth-avatar">${esc((nick||"C")[0].toUpperCase())}</span><span>${n}</span>`; }
  $("signedOutBox").style.display = S.signedIn?"none":"block";
  $("signedInBox").style.display = S.signedIn?"block":"none";
  $("signedInText").textContent = S.signedIn ? `Signed in${nick?` as ${nick}`:""}.` : "";
}

function showSignedOut(){
  $("summary").innerHTML=""; $("updated").textContent=""; stopCam();
  $("grid").innerHTML = `<div class="empty-state" style="grid-column:1/-1"><h3>Sign in to see your printers</h3>
    <p>Use the same Creality Cloud account as the Creality app.</p><button class="btn" onclick="openLogin()">Sign in</button></div>`;
  $("hist").innerHTML=""; $("moreBtn").style.display="none";
}

function swatches(p){
  if(!p.cfs.length) return "";
  return `<div class="swatches" title="CFS slots">${p.cfs.map(b=>`<span class="swbox">${b.slots.map(s=>
    `<span class="sw ${s.loaded?"":"empty"}" style="${s.colour?`background:${s.colour}`:""}" title="${esc(s.label+" · "+(s.type||"empty")+(s.name?" · "+s.name:""))}"></span>`).join("")}</span>`).join("")}</div>`;
}

function card(p){
  const active = ["Printing","Paused"].includes(p.label);
  const job = active || p.label==="Complete" ? `<div class="job"><div class="file">${esc(p.file||"Print")}</div>
      <div class="bar"><i style="width:${p.progress}%"></i></div>
      <div class="meta"><span>${p.progress}%${p.layer?` · layer ${p.layer}${p.totalLayer?"/"+p.totalLayer:""}`:""}</span><span>${active&&p.timeLeft?dur(p.timeLeft)+" left":""}</span></div>
      ${eta(p)?`<div class="eta">${esc(eta(p))}</div>`:""}</div>` : "";
  const err = p.label==="Error" || p.error ? `<div class="small" style="color:var(--danger)">Error${p.error?` code ${p.error}`:""}</div>` : "";
  return `<div class="card ${p.online?"":"offline"}" data-dn="${esc(p.deviceName)}" data-key="${esc(p.deviceName)}">
    <div class="card-head"><img class="pimg" src="${esc(p.thumbnail)}" alt="" onerror="this.style.visibility='hidden'">
      <div style="min-width:0"><div class="pname">${esc(p.name)}${S.lan[p.deviceName]&&S.lan[p.deviceName].camera&&!S.cardCams?`<span class="cardcam" title="Camera on your network: open the printer to watch">📹</span>`:""}</div><div class="pmodel">${esc(p.model)}</div></div>
      <span class="badge b-${esc(p.label.split(" ")[0])}">${esc(p.label)}</span></div>
    ${p.online&&S.cardCams&&S.lan[p.deviceName]&&S.lan[p.deviceName].camera?`<div class="ccam" data-cam="${esc(p.deviceName)}" title="Open ${esc(p.name)}"></div>`:""}
    ${p.online?`<div class="temps"><span>Nozzle <b>${temp(p.nozzle,p.nozzleTarget)}</b></span><span>Bed <b>${temp(p.bed,p.bedTarget)}</b></span>${p.chamber!=null?`<span>Chamber <b>${temp(p.chamber,p.chamberTarget)}</b></span>`:""}</div>`:""}
    ${job}${err}${swatches(p)}
    ${p.files.length?`<div class="small">${p.files.length} file${p.files.length>1?"s":""} on the printer</div>`:""}
    ${queueLine(p)}
    ${S.control&&p.online?ctlBlock(p):""}
  </div>`;
}

function isActive(p){ return ["Printing","Paused"].includes(p.label); }
function macrosFor(p){ return S.macros.filter(m=>!m.dn || m.dn===p.deviceName); }
function macroRow(p){
  const ms=macrosFor(p); if(!ms.length) return "";
  return `<div class="mrow"><span class="clabel">Macros</span>${ms.map(m=>{ const armed=S.confirm[p.deviceName+":m:"+m.id];
    return `<button class="cb mac ${armed?"armed":""}" data-k="macro" data-id="${esc(m.id)}" title="${esc(m.gcode)}" ${p.online?"":"disabled"}>${armed?"Run during print?":esc(m.label)}</button>`;}).join("")}</div>`;
}
function macroPanel(p){
  const ms=macrosFor(p);
  return `<div class="section"><h4>G-code</h4><div class="ctl gbox" data-dn="${esc(p.deviceName)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0">
      <textarea rows="3" data-in="gcode" placeholder="Any G-code or macro name, one per line. For example: G28, M105, CLEAN_NOZZLE"></textarea>
      <div class="crow"><button class="cb" data-k="gsend">Send to ${esc(p.name)}</button><span class="small">Nothing comes back from the printer: Creality Cloud only confirms it got the command.</span></div>
      <div class="recent" id="dRecent"></div></div></div>
    <div class="section"><h4>Saved macros</h4><div class="ctl" data-dn="${esc(p.deviceName)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0">
      <div class="mlist">${ms.length?ms.map(m=>`<div class="mitem"><div class="mt"><b>${esc(m.label)}</b><code>${esc(m.gcode.split("\n").join(" · "))}</code></div>
        <span class="scope">${m.dn?"This printer":"All printers"}</span><button class="cb" data-k="mdel" data-id="${esc(m.id)}">Delete</button></div>`).join("")
        :`<div class="small">No macros yet. Add one below and it shows as a button on this printer's card (in Control) and in this window.</div>`}</div>
      <div class="madd"><input data-in="mlabel" maxlength="40" placeholder="Button name, e.g. Clean nozzle">
        <select data-in="mscope"><option value="this">Only ${esc(p.name)}</option><option value="all">All printers</option></select>
        <textarea class="full" rows="3" data-in="mgcode" placeholder="G-code or macro, one command per line"></textarea>
        <div class="full"><button class="cb" data-k="msave">Save macro</button></div></div>
    </div></div>`;
}
function renderRecent(p){
  const el=$("dRecent"); if(!el) return;
  el.innerHTML=(S.recent[p.deviceName]||[]).map((t,i)=>`<button class="cb" data-k="recent" data-i="${i}" title="Put back in the box">${esc(t.split("\n").join(" · "))}</button>`).join("");
}
function canMove(p){ return p.online && !["Printing","Paused"].includes(p.label); }
function canPrint(p){ return p.online && ["Idle","Complete","Cancelled"].includes(p.label); }
function ctlBlock(p){
  const off=!p.online, mv=!canMove(p), active=["Printing","Paused"].includes(p.label), dn=p.deviceName;
  const pr = p.label==="Paused" ? `<button class="cb" data-k="resume" ${off?"disabled":""}>▶ Resume</button>`
                                : `<button class="cb" data-k="pause" ${off||p.label!=="Printing"?"disabled":""}>⏸ Pause</button>`;
  const cc = S.confirm[dn] ? `<button class="cb danger" data-k="cancel">Really cancel?</button>`
                           : `<button class="cb" data-k="cancel-ask" ${off||!active?"disabled":""}>✖ Cancel</button>`;
  const j=(axis,d,t,tip)=>`<button class="cb" data-k="move" data-axis="${axis}" data-d="${d}" title="${tip}" ${mv?"disabled":""}>${t}</button>`;
  const steps=[1,10,50].map(v=>`<button class="cb ${S.step===v?"sel":""}" data-k="step" data-s="${v}">${v}</button>`).join("");
  const msg=S.msg[dn]||(off?"Offline":mv?"Moving and homing are off while a print is running.":"");
  return `<div class="ctl" data-dn="${esc(dn)}" data-tb="${esc(p.tbId)}">
    <div class="crow">${pr}${cc}<span class="cspacer"></span>
      <button class="cb ${p.led===true?"sel":""}" data-k="led" data-on="1" ${off?"disabled":""} title="Light on">💡 On</button><button class="cb ${p.led===false?"sel":""}" data-k="led" data-on="0" ${off?"disabled":""} title="Light off">Off</button></div>
    <div class="crow"><span class="clabel">Heat</span><button class="cb" data-k="cooldown" ${off||active?"disabled":""} title="Turn the nozzle and bed heaters off">❄ Cool down</button>
      <span class="small">${p.online?`Nozzle ${temp(p.nozzle,p.nozzleTarget)} · Bed ${temp(p.bed,p.bedTarget)}`:""}</span></div>
    <div class="crow"><span class="clabel">Home</span>
      <button class="cb" data-k="home" data-axes="all" ${mv?"disabled":""}>⌂ All</button>
      <button class="cb" data-k="home" data-axes="xy" ${mv?"disabled":""}>XY</button>
      <button class="cb" data-k="home" data-axes="z" ${mv?"disabled":""}>Z</button></div>
    <div class="jogwrap">
      <div class="pad"><span></span>${j("Y",1,"Y+","Y forward")}<span></span>${j("X",-1,"X−","X left")}<span class="mid">XY</span>${j("X",1,"X+","X right")}<span></span>${j("Y",-1,"Y−","Y back")}<span></span></div>
      <div class="zcol">${j("Z",1,"Z+","Z up (nozzle away from bed)")}${j("Z",-1,"Z−","Z down (nozzle toward bed)")}</div>
      <div class="steps"><span class="clabel">Step (mm)</span><div class="row">${steps}</div></div>
    </div>
    ${macroRow(p)}
    <div class="cmsg ${S.msgOk[dn]===false?"bad":S.msgOk[dn]?"good":""}">${esc(msg)}</div>
  </div>`;
}
function tuneBlock(p){
  const q=(what,vals,unit)=>vals.map(v=>`<button class="cb" data-k="quick" data-what="${what}" data-v="${v}">${v}${unit}</button>`).join("");
  const temp=(what,label,max,vals,cur)=>`<div class="trow"><div class="tl">${label}</div>
    <div class="tin"><div class="box"><input type="number" min="0" max="${max}" data-in="${what}" placeholder="${Math.round(cur||0)}"><span class="unit">°C</span></div>
      <button class="cb" data-k="set" data-what="${what}">Set</button></div>
    <div class="presets">${q(what,vals,"°")}<button class="cb off" data-k="off" data-what="${what}">Off</button></div></div>`;
  return `<div class="section"><h4>Temperature, fan and speed</h4><div class="ctl" data-dn="${esc(p.deviceName)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0">
    <div class="tune2">
      ${temp("nozzle","Nozzle",350,[200,220,240,260],p.nozzleTarget)}
      ${temp("bed","Bed",130,[50,60,70,80],p.bedTarget)}
      ${p.chamberHeater?temp("chamber","Chamber",70,[35,45,55,60],p.chamberTarget):""}
      <div class="trow"><div class="tl">Part fan</div>
        <div class="tin"><input type="range" min="0" max="100" step="5" value="${Math.round(p.fan||0)}" data-in="fan" oninput="this.nextElementSibling.textContent=this.value+'%'"><span class="rv">${Math.round(p.fan||0)}%</span>
          <button class="cb" data-k="set" data-what="fan">Set</button></div>
        <div class="presets">${q("fan",[0,50,100],"%")}</div></div>
      ${fanRow("casefan","Case fan",p.caseFan)}${fanRow("auxfan","Side fan",p.auxFan)}
      <div class="trow"><div class="tl">Print speed</div>
        <div class="tin"><div class="box"><input type="number" min="10" max="300" data-in="speed" placeholder="${p.speed||100}"><span class="unit">%</span></div>
          <button class="cb" data-k="set" data-what="speed">Set</button></div>
        <div class="presets">${q("speed",[50,75,100,125,150],"%")}</div></div>
      <div class="trow"><div class="tl">Flow</div>
        <div class="tin"><div class="box"><input type="number" min="50" max="150" data-in="flow" placeholder="${p.flow||100}"><span class="unit">%</span></div>
          <button class="cb" data-k="set" data-what="flow">Set</button></div>
        <div class="presets">${q("flow",[90,95,100,105,110],"%")}</div></div>
    </div></div></div>`;
}
// Case and side fans only show on printers that report them (K1/K2 series, CrealityBridge).
function fanRow(what,label,cur){ if(cur==null) return "";
  const q=[0,50,100].map(v=>`<button class="cb" data-k="quick" data-what="${what}" data-v="${v}">${v}%</button>`).join("");
  return `<div class="trow"><div class="tl">${label}</div>
    <div class="tin"><input type="range" min="0" max="100" step="5" value="${Math.round(cur)}" data-in="${what}" oninput="this.nextElementSibling.textContent=this.value+'%'"><span class="rv">${Math.round(cur)}%</span>
      <button class="cb" data-k="set" data-what="${what}">Set</button></div>
    <div class="presets">${q}</div></div>`; }
function tuneSig(p){ return [p.deviceName,p.online,p.chamberHeater,p.caseFan!=null,p.auxFan!=null].join("|"); }
function rerender(){ renderPrinters(); }
function sendCtl(dn,tb,cmd){ S.msg[dn]="Sending…"; S.msgOk[dn]=null; rerender(); orca.postMessage({action:"control", dn, tbId:tb, cmd}); }
const PCT=["fan","speed","flow","casefan","auxfan"];
function arm(key){ S.confirm[key]=true; rerender(); setTimeout(()=>{ if(S.confirm[key]){ delete S.confirm[key]; rerender(); } },5000); }
function onCtl(e){
  const b=e.target.closest(".cb"); if(!b||b.disabled||b.dataset.q) return;
  const box=b.closest(".ctl"); if(!box) return;
  e.stopPropagation();
  const dn=box.dataset.dn, tb=box.dataset.tb, k=b.dataset.k;
  if(k==="step"){ S.step=+b.dataset.s; rerender(); return; }
  const pr=S.printers.find(x=>x.deviceName===dn);
  if(k==="recent"){ const t=(S.recent[dn]||[])[+b.dataset.i]; const ta=document.querySelector('#dMacro [data-in="gcode"]'); if(t&&ta){ ta.value=t; ta.focus(); } return; }
  if(k==="macro"){ const key=dn+":m:"+b.dataset.id;
    if(pr&&isActive(pr)&&!S.confirm[key]){ S.confirm[key]=true; rerender(); setTimeout(()=>{ if(S.confirm[key]){ delete S.confirm[key]; rerender(); } },5000); return; }
    delete S.confirm[key]; S.msg[dn]="Sending…"; S.msgOk[dn]=null; rerender();
    orca.postMessage({action:"run_macro", dn, tbId:tb, id:b.dataset.id}); return; }
  if(k==="gsend"){ const ta=box.querySelector('[data-in="gcode"]'); const text=(ta.value||"").trim(); if(!text) return;
    if(pr&&isActive(pr)&&!b.dataset.armed){ b.dataset.armed="1"; b.classList.add("armed"); b.textContent="Send during print?";
      setTimeout(()=>{ delete b.dataset.armed; b.classList.remove("armed"); b.textContent="Send to "+(pr?pr.name:"printer"); },5000); return; }
    delete b.dataset.armed; b.classList.remove("armed"); b.textContent="Send to "+(pr?pr.name:"printer");
    S.msg[dn]="Sending…"; S.msgOk[dn]=null; rerender();
    orca.postMessage({action:"gcode", dn, tbId:tb, text}); return; }
  if(k==="msave"){ const label=box.querySelector('[data-in="mlabel"]').value.trim(), gcode=box.querySelector('[data-in="mgcode"]').value.trim();
    if(!gcode){ box.querySelector('[data-in="mgcode"]').focus(); return; }
    const scope=box.querySelector('[data-in="mscope"]').value;
    orca.postMessage({action:"macros_save", macros:S.macros.concat([{id:"", label, gcode, dn:scope==="all"?"":dn}])}); return; }
  if(k==="mdel"){ orca.postMessage({action:"macros_save", macros:S.macros.filter(m=>m.id!==b.dataset.id)}); return; }
  if(k==="objload"){ S.objMsg[dn]="Asking the printer…"; renderDetail(); orca.postMessage({action:"objects", dn, tbId:tb}); return; }
  if(k==="objskip-ask"){ arm(dn+":o:"+b.dataset.id); return; }
  if(k==="objskip"){ delete S.confirm[dn+":o:"+b.dataset.id]; S.objMsg[dn]="Skipping "+b.dataset.name+"…";
    sendCtl(dn,tb,{kind:"exclude", id:+b.dataset.id, name:b.dataset.name}); setTimeout(()=>orca.postMessage({action:"objects", dn, tbId:tb}),2500); return; }
  if(k==="filesload"){ S.filesMsg[dn]="Asking the printer for its files…"; delete S.filesMore[dn]; renderDetail(); orca.postMessage({action:"files", dn, tbId:tb}); return; }
  if(k==="filesmore"){ S.filesMsg[dn]="Asking for older files…"; const nx=S.filesNext[dn]; delete S.filesMore[dn]; renderDetail(); orca.postMessage({action:"files", dn, tbId:tb, start:nx}); return; }
  if(k==="pfile-ask"){ const key=dn+":f:"+b.dataset.i; S.confirm[key]=true; rerender(); setTimeout(()=>{ if(S.confirm[key]){ delete S.confirm[key]; rerender(); } },5000); return; }
  if(k==="pfile"){ delete S.confirm[dn+":f:"+b.dataset.i]; const p=S.printers.find(x=>x.deviceName===dn), f=p&&p.files[+b.dataset.i];
    if(!f) return; sendCtl(dn,tb,{kind:"print_file", folder:f.folder, name:f.name}); return; }
  if(k==="cancel-ask"){ S.confirm[dn]=true; rerender(); setTimeout(()=>{ if(S.confirm[dn]){ delete S.confirm[dn]; rerender(); } },5000); return; }
  let cmd;
  if(k==="cancel"){ delete S.confirm[dn]; cmd={kind:"cancel"}; }
  else if(k==="move") cmd={kind:"move", axis:b.dataset.axis, dist:(+b.dataset.d)*S.step};
  else if(k==="home") cmd={kind:"home", axes:b.dataset.axes};
  else if(k==="led") cmd={kind:"led", on:b.dataset.on==="1"};
  else if(k==="off") cmd={kind:b.dataset.what, temp:0};
  else if(k==="quick"){ const w=b.dataset.what, v=+b.dataset.v; cmd=PCT.includes(w)?{kind:w, pct:v}:{kind:w, temp:v}; }
  else if(k==="set"){ const inp=box.querySelector(`[data-in="${b.dataset.what}"]`), w=b.dataset.what;
    if(inp.value==="" && inp.type!=="range"){ inp.focus(); return; }
    const v=Number(inp.value); if(!Number.isFinite(v)) return; cmd=PCT.includes(w)?{kind:w, pct:v}:{kind:w, temp:v}; }
  else cmd={kind:k};
  sendCtl(dn,tb,cmd);
}

// ---- Print queue: the next print starts only when you say the bed is clear ----
function qOf(dn){ return S.queue[dn]||[]; }
function shortName(n){ n=String(n||""); return n.length>28?n.slice(0,26)+"…":n; }
function jobLine(dn){ const j=S.job[dn]; return j?`<div class="small qjob ${j.ok===false?"bad":j.ok?"ok":""}">${esc(j.text)}</div>`:""; }
function startBtn(p, item){ const dn=p.deviceName, armed=S.confirm["q:"+dn];
  return armed ? `<button class="cb danger" data-q="start" data-dn="${esc(dn)}" data-id="${esc(item.id)}">Start ${esc(shortName(item.name))} now?</button>`
               : `<button class="cb qgo" data-q="start-ask" data-dn="${esc(dn)}" ${S.job[dn]&&!S.job[dn].done?"disabled":""}>✓ Bed is clear: start next</button>`; }
function queueLine(p){ const dn=p.deviceName, q=qOf(dn); if(!q.length && !S.job[dn]) return "";
  let h=`<div class="qline">`;
  if(q.length) h+=`<div class="qhead" title="${esc(q.map((e,i)=>(i+1)+". "+e.name).join("\n"))}">📋 Queue <b>${q.length}</b> · next: <b>${esc(q[0].name)}</b></div>`;
  if(q.length && canPrint(p)) h+=`<div>${startBtn(p,q[0])}</div>`;
  else if(q.length && p.online && isActive(p)) h+=`<div class="small">Waits for you after this print.</div>`;
  return h+jobLine(dn)+`</div>`; }
function queueBlock(p){ const dn=p.deviceName, q=qOf(dn);
  const b=(k,e,t,dis)=>`<button class="cb" data-q="${k}" data-dn="${esc(dn)}" data-id="${esc(e.id)}" ${dis?"disabled":""}>${t}</button>`;
  return `<div class="section"><h4>Queue</h4>${jobLine(dn)}
    ${q.length?`<table class="files qtbl">${q.map((e,i)=>`<tr><td class="qn">${i+1}</td><td>${esc(e.name)}<div class="small">${e.kind==="cloud"?"From your Creality Cloud files":"On the printer"} · added ${esc(when(e.added))}</div></td>
      <td class="qb">${b("up",e,"↑",!i)}${b("down",e,"↓",i===q.length-1)}${b("del",e,"✕ Remove")}</td></tr>`).join("")}</table>
      <div class="crow" style="margin-top:10px">${canPrint(p)?startBtn(p,q[0]):`<span class="small">${p.online?(isActive(p)?"Printing now. When it's done and the bed is clear, press start here or on the card.":esc(p.label)):"The printer is offline."}</span>`}</div>`
    :`<div class="small">Nothing queued. Add prints with <b>＋ Queue</b> in 📁 Files or in 🕘 History, or pick “Add to each printer's queue” in 📤 Send to printers.</div>`}
    <div class="small" style="margin-top:10px">Nothing starts by itself: the next print starts only when you confirm the bed is clear. The queue is saved, so it's still here after Orca restarts.</div></div>`; }

// ---- Time-lapses ----
function niceTl(n){ return String(n||"").replace(/^timelapse_/,"").replace(/\.gcode_\d{8}_\d{4}\.\w+$/,"").replace(/\.(mp4|webm|mkv|mov|avi)$/i,""); }
function loadTl(dn){ S.tl[dn]={busy:true, lan:[], cloud:[]}; orca.postMessage({action:"timelapses", dn}); renderDetail(); }
function tlPlayer(p){ const v=S.tlPlay; if(!v||v.dn!==p.deviceName) return "";
  return `<div class="tlplayer"><video id="tlVid" controls autoplay preload="metadata" src="${esc(v.url)}"></video>
    <div class="crow"><b style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(niceTl(v.name))}</b>
    <button class="cb" data-q="tlopen" data-url="${esc(v.url)}">⬇ Save (opens in your browser)</button><button class="cb" data-q="tlclose">Close</button></div>
    <div class="small" id="tlErr"></div></div>`; }
function tlBlock(p){ const dn=p.deviceName, t=S.tl[dn], L=S.lan[dn];
  let h=`<div class="section"><h4>Time-lapses</h4><div class="crow" style="margin-bottom:10px"><button class="cb" data-q="tlload" data-dn="${esc(dn)}" ${t&&t.busy?"disabled":""}>⟳ ${t?"Look again":"Look for time-lapses"}</button>
    <span class="small">${t&&t.busy?"Looking…":"Klipper's moonraker-timelapse videos on your network, and Creality Cloud's list."}</span></div>`;
  if(!t||t.busy) return h+`</div>`;
  const list=t.lan.map(x=>Object.assign({src:"klipper"},x)).concat(t.cloud.map(x=>Object.assign({src:"cloud"},x)));
  h+= list.length ? `<div class="tlgrid">${list.slice(0,60).map(v=>{ const c=v.src==="klipper"?S.tlCover[dn+"|"+v.cover]:v.cover;
      return `<div class="tl"><div class="tlimg">${c&&c!=="x"?`<img src="${esc(c)}" alt="">`:"🎞"}</div><div class="tln" title="${esc(v.name)}">${esc(niceTl(v.name))}</div>
      <div class="small">${esc(when(v.time))}${v.size?" · "+size(v.size):""} · ${v.src==="klipper"?"Klipper":"Creality Cloud"}</div>
      <div class="crow"><button class="cb" data-q="tlplay" data-dn="${esc(dn)}" data-url="${esc(v.url)}" data-name="${esc(v.name)}">▶ Play</button><button class="cb" data-q="tlopen" data-url="${esc(v.url)}" title="Opens it in your web browser, where you can save it">⬇ Save</button></div></div>`; }).join("")}</div>`
    : `<div class="small">No time-lapses found for this printer.</div>`;
  const notes=[t.lanNote, t.cloudNote].filter(Boolean);
  if(!L||!L.klipper) notes.push("Klipper printers: set the printer's address in 📡 Network & mesh to see its moonraker-timelapse videos here.");
  return h+(notes.length?`<div class="small" style="margin-top:10px">${notes.map(esc).join("<br>")}</div>`:"")+`</div>`; }
function askCovers(dn){ const t=S.tl[dn]; if(!t||t.busy) return;
  t.lan.slice(0,60).forEach(v=>{ const k=dn+"|"+v.cover; if(v.cover&&!S.tlCover[k]&&!S.tlAsked[k]){ S.tlAsked[k]=1; orca.postMessage({action:"tl_cover", dn, path:v.cover}); } }); }
document.addEventListener("error", e=>{ if(e.target&&e.target.id==="tlVid"&&$("tlErr")) $("tlErr").textContent="Orca's page can't play this video here. Press ⬇ Save to watch it in your web browser."; }, true);

function toast(text, bad){ const el=$("toast"); el.textContent=text; el.className="toast show"+(bad?" bad":""); clearTimeout(S.toastT); S.toastT=setTimeout(()=>{ el.className="toast"; },6500); }

// Buttons with data-q: queue, Print again and time-lapses. Runs before the controls' own click handler.
function onQ(b){ const k=b.dataset.q, dn=b.dataset.dn||S.openDn;
  if(k==="start-ask"){ arm("q:"+dn); return; }
  if(k==="start"){ delete S.confirm["q:"+dn]; S.job[dn]={text:"Starting…"}; rerender(); orca.postMessage({action:"queue_start", dn, id:b.dataset.id}); return; }
  if(k==="up"||k==="down") return orca.postMessage({action:"queue_move", dn, id:b.dataset.id, delta:k==="up"?-1:1});
  if(k==="del") return orca.postMessage({action:"queue_remove", dn, id:b.dataset.id});
  if(k==="addfile"){ const p=S.printers.find(x=>x.deviceName===dn), f=p&&p.files[+b.dataset.i]; if(f) orca.postMessage({action:"queue_add", dn, item:{kind:"printer_file", folder:f.folder, name:f.name}}); return; }
  if(k==="again-open"){ S.againIdx=+b.dataset.i; renderHistory(); return; }
  if(k==="again-close"){ S.againIdx=null; renderHistory(); return; }
  if(k==="again-go"||k==="again-queue"){ const h=S.histRows[+b.dataset.i], to=$("againDn")&&$("againDn").value; if(!h||!to) return;
    const pr=S.printers.find(x=>x.deviceName===to);
    if(k==="again-go"){ S.job[to]={text:"Starting…"}; toast(`Starting ${h.name} on ${pr?pr.name:"the printer"}…`); orca.postMessage({action:"reprint", dn:to, gcodeId:h.gcodeId, name:h.name}); }
    else orca.postMessage({action:"queue_add", dn:to, item:{kind:"cloud", gcodeId:h.gcodeId, name:h.name}});
    S.againIdx=null; renderHistory(); return; }
  if(k==="tlload") return loadTl(dn);
  if(k==="tlplay"){ S.tlPlay={dn, url:b.dataset.url, name:b.dataset.name}; renderDetail(); $("dBody").scrollTop=0; return; }
  if(k==="tlclose"){ S.tlPlay=null; renderDetail(); return; }
  if(k==="tlopen") return orca.postMessage({action:"open_video", url:b.dataset.url});
}
document.addEventListener("click", e=>{ const b=e.target.closest("[data-q]"); if(!b) return; e.stopImmediatePropagation(); if(!b.disabled) onQ(b); }, true);
document.addEventListener("click", e=>{ if(e.target.closest(".ctl")) onCtl(e); }, true);

function renderPrinters(){
  const ps=S.printers;
  const counts={All:ps.length, Printing:0, Idle:0, Problem:0, Offline:0};
  ps.forEach(p=>{ if(p.label==="Offline") counts.Offline++; else if(["Printing","Paused"].includes(p.label)) counts.Printing++;
    else if(p.label==="Error"||p.error) counts.Problem++; else counts.Idle++; });
  $("summary").innerHTML = Object.entries(counts).filter(([k,v])=>k==="All"||v).map(([k,v])=>
    `<div class="chip ${S.filter===k?"active":""}" data-f="${k}"><b>${v}</b>${k==="Idle"?"Ready":k}</div>`).join("")
    + `<div class="chip ctl-toggle ${S.control?"active":""}" data-ctl="1" title="Show controls on every printer"><b>🎮</b>Control</div>`
    + (ps.some(p=>S.lan[p.deviceName]&&S.lan[p.deviceName].camera)?`<div class="chip ${S.cardCams?"active":""}" data-cams="1" title="Small camera pictures on the cards (printers with a camera on your network)"><b>📹</b>Cameras</div>`:"")
    + `<div class="chip ${S.alerts?"active":""}" data-alerts="1" title="${S.alerts?"On":"Off"}: pop-ups inside Orca's window when a print finishes, fails or pauses (a JKS prompt or a filament runout pauses too). Workbench checks once a minute while this is on, even with this tab closed."><b>${S.alerts?"🔔":"🔕"}</b>Alerts ${S.alerts?"on":"off"}</div>`
    + `<div class="chip" data-send="1" title="Send one sliced plate to several printers at once, or line it up in their queues"><b>📤</b>Send to several</div>`;
  $("grid").classList.toggle("controls", S.control);
  const keep = p => S.filter==="All" || (S.filter==="Offline"&&p.label==="Offline") ||
    (S.filter==="Printing"&&["Printing","Paused"].includes(p.label)) || (S.filter==="Problem"&&p.label!=="Offline"&&(p.label==="Error"||p.error)) ||
    (S.filter==="Idle"&&p.label!=="Offline"&&!["Printing","Paused","Error"].includes(p.label)&&!p.error);
  const list=ps.filter(p=>keep(p));
  paintGrid(list.length ? list.map(p=>[p.deviceName, card(p)]) :
    [["empty",`<div class="empty-state" data-key="empty" style="grid-column:1/-1"><h3>${ps.length?"No printers here":"No printers on this account"}</h3><p>${ps.length?"Pick another filter above.":"Add a printer in the Creality Cloud app first."}</p></div>`]]);
  mountCardCams();
  if(S.openDn) renderDetail();
}
// Only cards that changed are redrawn: no flicker, and the one under the mouse stays put.
function paintGrid(items){
  const g=$("grid"), kids=[...g.children];
  if(kids.length!==items.length || items.some(([k],i)=>kids[i].dataset.key!==k)){
    g.innerHTML=items.map(x=>x[1]).join(""); [...g.children].forEach((el,i)=>el._h=items[i]&&items[i][1]); return; }
  items.forEach(([k,h],i)=>{ if(kids[i]._h!==h){ const t=document.createElement("template"); t.innerHTML=h.trim();
    const n=t.content.firstElementChild; n._h=h; kids[i].replaceWith(n); } });
}

function renderDetail(){
  const p=S.printers.find(x=>x.deviceName===S.openDn); if(!p) return;
  const dn=p.deviceName, lan=S.lan[dn]||null, info=S.lanInfo[dn]||{};
  $("dImg").src=p.thumbnail; $("dName").textContent=p.name; $("dModel").textContent=p.model;
  const b=$("dBadge"); b.textContent=p.label; b.className="badge b-"+p.label.split(" ")[0];
  const kv=[["State",p.label]];
  const reads=[];   // nozzle, bed and chamber are in the bar at the top
  if(p.speed) reads.push(["Speed",p.speed+"%"]);
  if(p.flow) reads.push(["Flow",p.flow+"%"]);
  if(p.fan!=null) reads.push(["Part fan",Math.round(p.fan)+"%"]);
  if(p.caseFan!=null) reads.push(["Case fan",Math.round(p.caseFan)+"%"]);
  if(p.auxFan!=null) reads.push(["Side fan",Math.round(p.auxFan)+"%"]);
  if(p.led!=null) reads.push(["Light",p.led?"On":"Off"]);
  if(["Printing","Paused","Complete"].includes(p.label)){ kv.push(["File",p.file||"–"],["Progress",p.progress+"%"],["Time left",dur(p.timeLeft)],["Printing for",dur(p.jobTime||(p.printStart&&p.label!=="Complete"?Math.max(0,Date.now()/1000-p.printStart):0))]);
    if(eta(p)) kv.push(["Finishes",eta(p).replace("done ~","")]);
    if(p.printStart) kv.push(["Started",when(p.printStart)]);
    if(p.layer) kv.push(["Layer",p.layer+(p.totalLayer?" / "+p.totalLayer:"")]);
    if(p.filamentM) kv.push(["Filament used",p.filamentM+" m"]); }
  if(p.position) kv.push(["Position",p.position]);
  if(p.error) kv.push(["Error code",p.error]);
  const kmsgs=(info.messages||[]).map(m=>`<div class="kmsg">🖥 ${esc(m)}</div>`).join("");
  setHtml($("dStatus"),`<div class="section"><h4>Status</h4>${kmsgs}${p.online&&reads.length?`<div class="reads">${reads.map(([k,v])=>`<span class="read">${esc(k)}<b>${esc(v)}</b></span>`).join("")}</div>`:""}<div class="kv">${kv.map(([k,v])=>`<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")}</div></div>`);
  // Camera: built once per printer so the picture never flickers.
  const camKey=dn+"|"+(lan&&lan.camera?lan.snapshot+lan.stream+lan.rotate:"");
  if($("dCam")._k!==camKey){ $("dCam")._k=camKey; stopCam();
    $("dCam").innerHTML = lan&&lan.camera ? `<div class="section"><h4>Camera${lan.cam&&lan.cam!=="Camera"?" · "+esc(lan.cam):""}</h4>
      <div class="cam" id="camBox"><img id="camImg" alt="Camera"><span class="camnote" id="camNote">Connecting…</span></div>
      <div class="crow" style="margin-top:6px"><button class="cb" id="camBig">${S.bigCam?"Smaller":"⛶ Bigger"}</button><button class="cb" id="camPause">⏸ Pause</button>
      <span class="small">From your network. Away from home, use 📹 Creality Cloud ↗ at the top.</span></div></div>` : "";
    if(lan&&lan.camera) startCam(dn); }
  setHtml($("dCtl"),`<div class="section"><h4>Controls</h4>${ctlBlock(p)}</div>`);
  setHtml($("dBar"),barBlock(p));
  // Skip an object: only while printing.
  let oh="";
  if(p.online && ["Printing","Paused"].includes(p.label)){
    const objs=S.objects[dn];
    oh=`<div class="section"><h4>Objects in this print</h4><div class="ctl" data-dn="${esc(dn)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0">
      ${objs&&objs.length?objs.map(o=>{ const armed=S.confirm[dn+":o:"+o.id];
        return `<div class="objrow ${o.excluded?"gone":""}"><span class="on" title="${esc(o.name)}">${esc(o.name)}</span>${o.excluded?`<span class="small">skipped</span>`:
        `<button class="cb ${armed?"danger":""}" data-k="${armed?"objskip":"objskip-ask"}" data-id="${o.id}" data-name="${esc(o.name)}">${armed?"Really skip it?":"Skip"}</button>`}</div>`; }).join("")
      : `<div class="crow"><button class="cb" data-k="objload">List objects</button><span class="small">${esc(S.objMsg[dn]||(objs?"The printer didn't list any objects (it needs Klipper's exclude_object or a K1/K2).":"Skip one failed part and keep printing the rest."))}</span></div>`}
      ${objs&&objs.length&&S.objMsg[dn]?`<div class="small">${esc(S.objMsg[dn])}</div>`:""}</div></div>`;
  }
  setHtml($("dObj"),oh);
  const sig=tuneSig(p);
  if(S.tuneSig!==sig){ $("dTune").innerHTML = p.online ? tuneBlock(p) : `<div class="small">The printer is offline.</div>`; S.tuneSig=sig; }
  setHtml($("dLan"),lanBlock(p));
  if(S.macroFor!==p.deviceName){ $("dMacro").innerHTML=macroPanel(p); S.macroFor=p.deviceName; }
  renderRecent(p);
  let html="";
  let cfs="";
  if(p.cfs.length){
    cfs+=`<div class="section"><h4>CFS${p.cfsConnected?"":" (not connected)"}</h4>${p.cfs.map(bx=>`<div class="box"><div class="box-head"><span>Box ${bx.id}</span><span>${bx.humidity?`Humidity ${Math.round(bx.humidity)}%`:""}${bx.temp?` · ${Math.round(bx.temp)}°`:""}</span></div>
      <div class="slots">${bx.slots.map(s=>`<div class="slot"><span class="sw ${s.loaded?"":"empty"}" style="${s.colour?`background:${s.colour}`:""}"></span><div><b>${esc(s.label)}</b><div class="small">${esc(s.loaded?[s.type,s.vendor,s.name].filter(Boolean).join(" · ")||"Loaded":"Empty")}${s.loaded&&s.percent?` · ${s.percent}%`:""}</div></div></div>`).join("")}</div></div>`).join("")}</div>`;
  }
  setHtml($("dCfs"),cfs);
  const cp=canPrint(p);
  const fbtn=(f,i)=>{ const armed=S.confirm[p.deviceName+":f:"+i];
    return `<button class="cb ${armed?"armed":""}" data-k="${armed?"pfile":"pfile-ask"}" data-i="${i}" ${cp?"":"disabled"} title="${cp?"Print this file":"The printer must be online and not printing"}">${armed?"Start print?":"▶ Print"}</button>`
      + `<button class="cb" data-q="addfile" data-dn="${esc(p.deviceName)}" data-i="${i}" title="Add to the end of this printer's queue">＋ Queue</button>`; };
  const ff=(S.fFind[dn]||"").toLowerCase(), hit=f=>!ff||f.name.toLowerCase().includes(ff);
  html+=`<div class="section"><h4>Files on the printer (${p.files.length})</h4><div class="ctl" data-dn="${esc(p.deviceName)}" data-tb="${esc(p.tbId)}" style="border:0;padding:0">
    <div class="crow" style="margin-bottom:6px"><button class="cb" data-k="filesload" ${p.online?"":"disabled"}>⟳ Ask the printer</button>
      ${p.files.length>8?`<input class="ffind" id="fFind" placeholder="Find a file" value="${esc(S.fFind[dn]||"")}">`:""}
      <span class="small">${esc(S.filesMsg[dn]||"Reads 60 files at a time, 5 per trip through the cloud.")}</span></div>
    ${p.files.length?`<table class="files">${p.files.map((f,i)=>`<tr data-n="${esc(f.name.toLowerCase())}" ${hit(f)?"":'style="display:none"'}><td>${esc(f.name)}</td><td>${size(f.size)}</td><td>${esc(when(f.mtime))}</td><td>${fbtn(f,i)}</td></tr>`).join("")}</table>`:`<div class="small">${p.online?"The printer hasn't reported any files.":"Offline."}</div>`}
    ${S.filesMore[dn]&&p.online?`<div class="crow" style="margin-top:8px"><button class="cb" data-k="filesmore">Show 60 more</button><span class="small">Older files, 5 per trip: about a minute.</span></div>`:""}</div></div>`;
  setHtml($("dRest"),html);
  setHtml($("dQueue"),queueBlock(p));
  setHtml($("tlPlayer"),tlPlayer(p)); setHtml($("tlList"),tlBlock(p)); askCovers(dn);
  renderTabs(p);
}

// Sticky bar under the printer's name: live temps, progress and Pause / Cancel, whichever tab is open.
function barBlock(p){
  const dn=p.deviceName, active=isActive(p), off=!p.online;
  const r=[["Nozzle",temp(p.nozzle,p.nozzleTarget)],["Bed",temp(p.bed,p.bedTarget)]];
  if(p.chamber!=null) r.push(["Chamber",temp(p.chamber,p.chamberTarget)]);
  const reads=p.online?r.map(([k,v])=>`<span class="read">${k}<b>${esc(v)}</b></span>`).join(""):`<span class="small">Offline</span>`;
  const prog=active||p.label==="Complete"?`<div class="dprog"><div class="bar"><i style="width:${p.progress}%"></i></div><b>${p.progress}%</b>${active&&p.timeLeft?`<span>${dur(p.timeLeft)} left${eta(p)?" · "+esc(eta(p).replace("done ~","done ")):""}</span>`:""}</div>`:"";
  const pr = p.label==="Paused" ? `<button class="cb" data-k="resume" ${off?"disabled":""}>▶ Resume</button>`
                                : `<button class="cb" data-k="pause" ${off||p.label!=="Printing"?"disabled":""}>⏸ Pause</button>`;
  const cc = S.confirm[dn] ? `<button class="cb danger" data-k="cancel">Really cancel?</button>`
                           : `<button class="cb" data-k="cancel-ask" ${off||!active?"disabled":""}>✖ Cancel</button>`;
  return reads+prog+(active?`<div class="ctl" data-dn="${esc(dn)}" data-tb="${esc(p.tbId)}">${pr}${cc}</div>`:"");
}
const DTABS=[["ctl","🎮 Controls"],["queue","📋 Queue"],["tune","🌡 Temps, fans, speed"],["files","📁 Files"],["tl","🎞 Time-lapses"],["macro","⌨ Macros & G-code"],["lan","📡 Network & mesh"]];
function renderTabs(p){
  const nq=qOf(p.deviceName).length;
  const n={files:p.files.length?`<small>${p.files.length}</small>`:"", lan:S.lan[p.deviceName]?"":`<small>set up</small>`, queue:nq?`<small>${nq}</small>`:""};
  setHtml($("dTabs"),DTABS.map(([k,t])=>`<button class="dtab ${S.dTab===k?"active":""}" data-t="${k}">${t}${n[k]||""}</button>`).join(""));
  document.querySelectorAll("#dGrid .dpane").forEach(el=>el.classList.toggle("on", el.dataset.pane===S.dTab));
  if(!$("dTune").innerHTML) $("dTune").innerHTML=`<div class="small">${p.online?"":"The printer is offline."}</div>`;
}
$("dTabs").onclick=e=>{ const b=e.target.closest("[data-t]"); if(!b) return; S.dTab=b.dataset.t; const p=S.printers.find(x=>x.deviceName===S.openDn);
  if(p&&S.dTab==="tl"&&!S.tl[p.deviceName]) loadTl(p.deviceName); else if(p) renderTabs(p); };
document.addEventListener("input", e=>{ if(e.target.id!=="fFind"||!S.openDn) return; const q=e.target.value.toLowerCase(); S.fFind[S.openDn]=e.target.value;
  document.querySelectorAll("#dRest tr[data-n]").forEach(tr=>tr.style.display=!q||tr.dataset.n.includes(q)?"":"none"); });

// ---- On your network: camera, bed mesh, Klipper's message, lifetime totals ----
function lanBlock(p){
  const dn=p.deviceName, lan=S.lan[dn], info=S.lanInfo[dn]||{}, msg=S.lanMsg[dn];
  let h=`<div class="section"><h4>On your network (optional)</h4>`;
  if(!lan){
    h+=`<div class="small" style="margin-bottom:6px">Type the address you use for Fluidd, Mainsail or the printer's web page to add its camera, bed mesh and Klipper's messages here. Only this PC talks to it, read-only. Stock K1 camera: add <b>:8080</b>.</div>
      <div class="lanrow"><input id="lanAddr" placeholder="e.g. 192.168.1.50" value="${esc(S.lanDraft&&S.lanDraft[dn]||"")}"><button class="cb" data-a="lan_save">Connect</button></div>`;
  } else {
    h+=`<div class="lanrow"><span class="small">📡 ${esc(lan.addr)} · ${[lan.klipper?"Klipper":"",lan.camera?"camera":""].filter(Boolean).join(" + ")}</span><span class="cspacer"></span>
      ${lan.klipper?`<button class="cb" data-a="lan_info">⟳</button>`:""}<button class="cb" data-a="lan_clear">Forget</button></div>`;
    if(info.totals) h+=`<div class="reads" style="margin-top:8px"><span class="read">Prints<b>${info.totals.jobs}</b></span><span class="read">Print time<b>${info.totals.printHours} h</b></span><span class="read">Filament<b>${info.totals.filamentM} m</b></span><span class="read">Longest<b>${info.totals.longestHours} h</b></span></div>`;
    if(info.meshes&&info.meshes.length) h+=meshBlock(dn, info.meshes);
    else if(lan.klipper&&info.meshes) h+=`<div class="small" style="margin-top:6px">No bed mesh saved on this printer.</div>`;
  }
  if(msg) h+=`<div class="cmsg ${msg.ok===false?"bad":msg.ok?"good":""}">${esc(msg.text)}</div>`;
  return h+`</div>`;
}
function meshColour(z, m){ const t=m?Math.max(-1,Math.min(1,z/m)):0;
  return t<0 ? `hsl(215 80% ${60-35*(-t)}%)` : `hsl(${120-120*t} 70% ${42}%)`; }
function meshBlock(dn, meshes){
  const pick=Math.min(S.meshPick[dn]||0, meshes.length-1), m=meshes[pick];
  const flat=m.points.flat(), lo=Math.min(...flat), hi=Math.max(...flat), mx=Math.max(Math.abs(lo),Math.abs(hi));
  const cols=Math.max(...m.points.map(r=>r.length));
  const rows=[...m.points].reverse(); // back of the bed at the top, like Fluidd
  return `<div style="margin-top:10px"><div class="crow">${meshes.map((x,i)=>`<button class="cb ${i===pick?"sel":""}" data-a="mesh" data-i="${i}">${esc(x.name)}${x.active?" (in use)":""}</button>`).join("")}</div>
    <div class="mesh" style="grid-template-columns:repeat(${cols},1fr)">${rows.map(r=>r.map(z=>`<i style="background:${meshColour(z,mx)}" title="${z.toFixed(3)} mm">${cols<=9?z.toFixed(2):""}</i>`).join("")).join("")}</div>
    <div class="meshkey"><span>Front</span><span>Range <b>${(hi-lo).toFixed(3)} mm</b> (${lo.toFixed(3)} to ${hi.toFixed(3)})</span><span>X ${Math.round(m.min[0])}–${Math.round(m.max[0])} mm</span></div></div>`;
}
document.addEventListener("click", e=>{ const b=e.target.closest("[data-a]"); if(!b||!S.openDn) return; const dn=S.openDn, a=b.dataset.a;
  if(a==="lan_save"){ const v=($("lanAddr")||{}).value||""; if(!v.trim()) return; (S.lanDraft=S.lanDraft||{})[dn]=v; S.lanMsg[dn]={text:"Looking for Klipper and a camera…"}; renderDetail();
    orca.postMessage({action:"lan_save", dn, addr:v.trim()}); }
  else if(a==="lan_clear"){ stopCam(); delete S.lanInfo[dn]; orca.postMessage({action:"lan_clear", dn}); }
  else if(a==="lan_info"){ orca.postMessage({action:"lan_info", dn, mesh:true}); }
  else if(a==="mesh"){ S.meshPick[dn]=+b.dataset.i; renderDetail(); }
});

// Camera: the printer's own stream when Orca's page can show it, otherwise pictures fetched by the plugin.
function stopCam(){ const c=S.cam; S.cam=null; if(!c) return; clearTimeout(c.t); const img=$("camImg"); if(img){ img.onload=null; img.removeAttribute("src"); } }
// Fit a camera picture to its box: the box takes the picture's shape (portrait when the camera is turned
// 90°/270°), up to maxH tall, so there are no big black bars.
// fill: on the small card cameras, fill the width (trimming top and bottom) when that trims under 40%.
function fitCam(box, img, L, maxH, fill){ if(!box||!img||!(img.naturalWidth>0)) return;
  const r=(L&&L.rotate)||0, side=(r===90||r===270), ar=side?img.naturalHeight/img.naturalWidth:img.naturalWidth/img.naturalHeight;
  const W=box.clientWidth||300, H=Math.max(120, Math.min(W/ar, maxH)); box.style.height=Math.round(H)+"px";
  let dw=Math.min(W, H*ar); if(fill && dw<W && dw/W>=0.6) dw=W; const dh=dw/ar;
  img.style.width=Math.round(side?dh:dw)+"px"; img.style.height=Math.round(side?dw:dh)+"px";
  img.style.transform=`rotate(${r}deg) scale(${L&&L.flipH?-1:1},${L&&L.flipV?-1:1})`; }
function camMaxH(){ const h=window.innerHeight, wide=window.innerWidth>=1000;   // two columns from 1000 px
  return Math.round(S.bigCam ? h*0.78 : wide ? h*0.52 : Math.min(h*0.4, 380)); }
function camFit(c){ fitCam($("camBox"), $("camImg"), S.lan[c.dn]||{}, camMaxH()); }
// Small camera on each card: a picture every 1.5 s through the plugin, only while the Printers tab is
// on screen and no printer window is open. The picture element is kept between redraws so it never flickers.
function ccFor(dn){ let c=S.cc[dn]; if(c) return c;
  const wrap=document.createElement("span"); wrap.innerHTML=`<img alt=""><span class="cnote">Connecting…</span>`;
  c=S.cc[dn]={wrap, img:wrap.firstChild, note:wrap.lastChild, wait:false, sent:0};
  c.img.onload=()=>fitCam(c.wrap.parentNode, c.img, S.lan[dn]||{}, 200, true);
  return c; }
function mountCardCams(){ document.querySelectorAll("#grid [data-cam]").forEach(ph=>{ const c=ccFor(ph.dataset.cam);
    if(c.wrap.parentNode!==ph){ ph.appendChild(c.wrap); ph.classList.toggle("off", !!c.off); fitCam(ph, c.img, S.lan[ph.dataset.cam]||{}, 200, true); } });
  if(!S.ccT) cardCamTick(); }
function cardCamTick(){ clearTimeout(S.ccT); S.ccT=setTimeout(cardCamTick, 1500);
  if(document.visibilityState!=="visible"||S.tab!=="printers"||S.openDn||!S.cardCams) return;
  const now=Date.now();
  document.querySelectorAll("#grid [data-cam]").forEach(ph=>{ const dn=ph.dataset.cam, c=ccFor(dn);
    if(c.wait && now-c.sent<8000) return; if(c.off && now-c.sent<6000) return;
    c.wait=true; c.sent=now; orca.postMessage({action:"cam_frame", dn}); }); }
function gotCardFrame(msg){ const c=S.cc[msg.dn]; if(!c) return; c.wait=false; const ph=c.wrap.parentNode;
  if(msg.error){ c.off=true; c.img.removeAttribute("src"); c.img.style.display="none"; c.note.textContent="📷 Camera offline"; if(ph) ph.classList.add("off"); return; }
  c.off=false; c.img.style.display=""; c.img.src=msg.data; c.note.textContent=""; if(ph) ph.classList.remove("off"); }
window.addEventListener("resize", ()=>{ if(S.cam) camFit(S.cam); Object.entries(S.cc).forEach(([dn,c])=>fitCam(c.wrap.parentNode, c.img, S.lan[dn]||{}, 200, true)); });
function startCam(dn){
  stopCam(); const L=S.lan[dn]; if(!L||!L.camera) return;
  const c=S.cam={dn, mode:L.stream?"stream":"pics", paused:false, t:0, frames:0};
  const img=$("camImg"), note=$("camNote"); if(!img) return;
  img.onload=()=>{ camFit(c); if(c.mode==="stream"&&note) note.textContent="Live"; };
  if(c.mode==="stream"){ img.src=L.stream;
    c.t=setTimeout(()=>{ if(S.cam===c && !(img.naturalWidth>0)){ c.mode="pics"; img.removeAttribute("src"); askFrame(c); } }, 4000); }
  else askFrame(c);
  $("camBig").onclick=()=>{ S.bigCam=!S.bigCam; $("dGrid").classList.toggle("bigcam", S.bigCam); $("camBig").textContent=S.bigCam?"Smaller":"⛶ Bigger"; camFit(c); };
  $("camPause").onclick=()=>{ c.paused=!c.paused; $("camPause").textContent=c.paused?"▶ Resume":"⏸ Pause";
    if(c.paused){ clearTimeout(c.t); if(c.mode==="stream") img.removeAttribute("src"); if(note) note.textContent="Paused"; }
    else if(c.mode==="stream") img.src=L.stream; else askFrame(c); };
}
function askFrame(c){ if(S.cam!==c||c.paused) return; if(document.visibilityState!=="visible"){ c.t=setTimeout(()=>askFrame(c),1000); return; }
  orca.postMessage({action:"cam_frame", dn:c.dn}); c.t=setTimeout(()=>askFrame(c),6000); /* watchdog if no answer */ }
function gotFrame(msg){ const c=S.cam; if(!c||c.dn!==msg.dn||c.mode!=="pics"||c.paused) return; clearTimeout(c.t);
  const note=$("camNote"), img=$("camImg");
  if(msg.error){ if(note) note.textContent="Camera: "+msg.error; c.t=setTimeout(()=>askFrame(c),3000); return; }
  if(img) img.src=msg.data; c.frames++; if(note) note.textContent="Pictures every second or so"; c.t=setTimeout(()=>askFrame(c),400); }

function renderHistory(){
  const names=[...new Set(S.hist.map(h=>h.printer||h.model).filter(Boolean))].sort();
  const sel=$("hPrinter"); const want=`<option value="">Every printer</option>`+names.map(n=>`<option ${n===S.hPrinter?"selected":""}>${esc(n)}</option>`).join("");
  setHtml(sel,want);
  const rows=S.hist.filter(h=>(!S.hPrinter||(h.printer||h.model)===S.hPrinter) &&
    (!S.hResult||h.label===S.hResult||(S.hResult==="Failed"&&h.label==="Problem")));
  $("hCount").textContent = S.hist.length ? `${rows.length} of ${S.hist.length} loaded` : "";
  S.histRows=rows;
  const again=(h,i)=>{ if(S.againIdx!==i) return "";
    const opts=S.printers.map(p=>`<option value="${esc(p.deviceName)}" ${p.deviceName===h.dn?"selected":""}>${esc(p.name)} · ${esc(canPrint(p)?"ready":p.label)}</option>`).join("");
    return `<div class="again">Print <b>${esc(h.name)}</b> again on <select id="againDn">${opts}</select>
      <button class="cb qgo" data-q="again-go" data-i="${i}">▶ The bed is clear: start now</button><button class="cb" data-q="again-queue" data-i="${i}">📋 Add to its queue</button><button class="cb" data-q="again-close">Cancel</button>
      <div class="small" style="flex-basis:100%">Uses the same file from your Creality Cloud files. CFS slots are picked again by material and colour, the way 📤 Send does.</div></div>`; };
  $("hist").innerHTML = rows.length ? rows.map((h,i)=>`<div class="hrow"><img src="${esc(h.thumbnail)}" alt="" onerror="this.style.visibility='hidden'">
    <div class="hmain"><div class="hname">${esc(h.name)}</div><div class="hsub">${esc(h.printer||h.model)} · ${esc(when(h.start))}${h.jobTime?" · "+dur(h.jobTime):""}${h.grams?" · "+gramsTxt(h.grams):""}</div></div>
    <span class="badge b-${{Done:"Complete",Failed:"Error",Problem:"Error",Printing:"Printing",Cancelled:"Cancelled",Waiting:"Paused"}[h.label]||"Cancelled"}">${esc(h.label)}</span>
    <div class="hact">${h.gcodeId?`<button class="cb" data-q="again-open" data-i="${i}" title="Print the same cloud file again">↻ Print again</button>`:`<span class="small" title="Printed from the printer's own files: use ＋ Queue or ▶ Print in the printer's 📁 Files">from printer</span>`}</div></div>${again(h,i)}`).join("")
    : `<div class="empty-state"><h3>${S.hist.length?"Nothing matches":"No prints yet"}</h3>${S.hist.length?"<p>Change the filters above, or load more.</p>":""}</div>`;
}
$("hPrinter").onchange=e=>{ S.hPrinter=e.target.value; renderHistory(); };
$("hResult").onchange=e=>{ S.hResult=e.target.value; renderHistory(); };

function renderStats(){
  const st=S.stats;
  $("statsWin").innerHTML=["7","30","90"].map(d=>`<div class="chip ${S.statsWin===d?"active":""}" data-w="${d}"><b>${d}</b>days</div>`).join("");
  if(!st){ $("statsBody").innerHTML=`<div class="small">${S.statsBusy?"Reading your print history…":""}</div>`; return; }
  const w=st.windows[S.statsWin]||{}; const pct=v=>v==null?"–":v+"%";
  const tiles=[["Prints",w.prints],["Finished",w.done],["Success",pct(w.success)],["Print time",(w.hours||0)+" h"],["Failed",w.failed],["Cancelled",w.cancelled]];
  if(w.unknown) tiles.push(["No result",w.unknown]);
  const unk=(w.printers||[]).some(p=>p.unknown), rpi=(w.printers||[]).some(p=>/^Raspberry Pi \(CrealityBridge\)/.test(p.printer));
  const maxP=Math.max(1,...(w.printers||[]).map(p=>p.prints));
  $("statsBody").innerHTML = `<div class="tiles">${tiles.map(([k,v])=>`<div class="tile"><span>${k}</span><b>${esc(v??0)}</b></div>`).join("")}</div>
    ${(w.printers||[]).length?`<table class="stbl"><tr><th>Printer</th><th></th><th class="n">Prints</th><th class="n">Finished</th><th class="n">Failed</th><th class="n">Cancelled</th>${unk?`<th class="n" title="The printer never reported how these ended">No result</th>`:""}<th class="n">Hours</th></tr>
      ${w.printers.map(p=>`<tr><td>${esc(p.printer)}</td><td style="width:22%"><div class="sbar"><i style="width:${Math.round(100*p.prints/maxP)}%"></i></div></td><td class="n">${p.prints}</td><td class="n">${p.done}</td><td class="n">${p.failed||0}</td><td class="n">${p.cancelled||0}</td>${unk?`<td class="n">${p.unknown||0}</td>`:""}<td class="n">${p.hours}</td></tr>`).join("")}</table>
      ${unk||rpi?`<div class="small" style="margin:-6px 0 14px">${unk?"<b>No result</b>: Creality Cloud never got the end of these prints, so they count as neither finished nor failed. Hours are what the cloud recorded. ":""}${rpi?"<b>Raspberry Pi (CrealityBridge)</b>: prints Creality Cloud saved without the printer's name, so Workbench can't tell which of your CrealityBridge printers made them.":""}</div>`:""}`:""}
    ${(w.files||[]).length?`<table class="stbl"><tr><th>Printed most</th><th class="n">Times</th></tr>${w.files.map(f=>`<tr><td>${esc(f.name)}</td><td class="n">${f.count}</td></tr>`).join("")}</table>`:""}
    <div class="small">From your Creality Cloud print history (${st.read} prints read${st.oldest?", back to "+esc(new Date(st.oldest*1000).toLocaleDateString()):""}).${st.complete?"":" Only the newest prints were read, so the 90-day numbers may be low."} Updated ${esc(new Date(st.at*1000).toLocaleTimeString([], {hour:"numeric",minute:"2-digit"}))}.</div>`;
  renderFil();
}
$("statsWin").onclick=e=>{ const c=e.target.closest("[data-w]"); if(!c) return; S.statsWin=c.dataset.w; renderStats(); };
function loadStats(fresh){ if(!S.signedIn) return; S.statsBusy=true; $("statsError").style.display="none"; if(fresh) S.stats=null; renderStats(); orca.postMessage({action:"stats", fresh:!!fresh}); loadFil(); }

// ---- Filament used and what it cost ----
function gramsTxt(g){ g=+g||0; return g>=1000?(g/1000).toFixed(2)+" kg":Math.round(g)+" g"; }
function money(v){ const c=(S.fil&&S.fil.currency)||""; return v==null?"–":c+(+v).toFixed(2); }
function monthName(k){ const [y,m]=k.split("-"); return new Date(+y,+m-1,1).toLocaleDateString([], {month:"short", year:"numeric"}); }
function loadFil(){ S.filBusy=true; renderFil(); orca.postMessage({action:"filament"}); }
function renderFil(){ const f=S.fil, el=$("filBody");
  if(!f||f.error){ setHtml(el, `<h3 class="sech">🧵 Filament</h3><div class="small">${f&&f.error?"Couldn't add up filament: "+esc(f.error):S.filBusy?"Adding up filament…":""}</div>`); return; }
  const w=f.windows[S.statsWin]||{}, maxG=Math.max(1,...(w.printers||[]).map(p=>p.g));
  const tiles=[["Filament",gramsTxt(w.g)],["Length",(w.m||0)+" m"],["Cost",money(w.cost)],["Prints counted",w.prints||0]];
  const srcName={klipper:"Klipper",cloud:"Creality Cloud",workbench:"Workbench (slicer's figure)"};
  const priceRow=x=>{ const k=x.key, label=x.name||("Any "+x.type);
    return `<tr><td>${esc(label)}</td><td>${esc(x.type||"–")}</td><td class="n">${gramsTxt(x.g)}</td><td class="n">${x.orca?money(x.orca):x.filePrice?money(x.filePrice)+" <span class='small'>(file)</span>":"–"}</td>
      <td class="n"><input class="pin" type="number" min="0" step="0.01" data-pk="${esc(k)}" value="${x.yours!=null?esc(x.yours):""}" placeholder="${x.orca?esc(x.orca):""}"></td></tr>`; };
  const types=Object.keys(f.typePrices||{});
  setHtml(el, `<h3 class="sech">🧵 Filament</h3>
    <div class="tiles">${tiles.map(([k,v])=>`<div class="tile"><span>${k}</span><b>${esc(v)}</b></div>`).join("")}</div>
    ${w.unpriced?`<div class="small" style="margin:-6px 0 12px">${gramsTxt(w.unpriced)} has no price yet, so it isn't in the cost. Add prices below.</div>`:""}
    ${(w.printers||[]).length?`<table class="stbl"><tr><th>Printer</th><th></th><th class="n">Prints</th><th class="n">Filament</th><th class="n">Length</th><th class="n">Cost</th></tr>
      ${w.printers.map(p=>`<tr><td>${esc(p.printer)}</td><td style="width:22%"><div class="sbar"><i style="width:${Math.round(100*p.g/maxG)}%"></i></div></td><td class="n">${p.prints}</td><td class="n">${gramsTxt(p.g)}</td><td class="n">${p.m} m</td><td class="n">${money(p.cost)}</td></tr>`).join("")}</table>`
      :`<div class="small" style="margin-bottom:14px">No filament figures for these days yet.</div>`}
    <table class="stbl"><tr><th>Month</th><th class="n">Prints</th><th class="n">Filament</th><th class="n">Cost</th></tr>
      ${f.months.map(m=>`<tr><td>${esc(monthName(m.month))}</td><td class="n">${m.prints}</td><td class="n">${gramsTxt(m.g)}</td><td class="n">${money(m.cost)}</td></tr>`).join("")}</table>
    ${f.recent.length?`<table class="stbl"><tr><th>Newest prints</th><th>Printer</th><th>When</th><th class="n">Filament</th><th class="n">Cost</th><th>Result</th></tr>
      ${f.recent.slice(0,15).map(r=>`<tr><td title="From ${esc(srcName[r.source]||r.source)}">${esc(r.name)}</td><td>${esc(r.printer)}</td><td>${esc(when(r.start))}</td><td class="n">${r.est?"≈":""}${gramsTxt(r.g)}</td><td class="n">${r.unpriced&&!r.cost?"–":money(r.cost)}</td><td>${esc(r.status||"")}</td></tr>`).join("")}</table>`:""}
    <table class="stbl"><tr><th>Filament prices, per kg</th><th>Type</th><th class="n">Used, 90 days</th><th class="n">From Orca</th><th class="n">Your price</th></tr>
      ${f.filaments.filter(x=>x.name).map(priceRow).join("")}
      ${types.map(t=>priceRow({key:"type:"+t, name:"", type:t, g:f.filaments.filter(x=>x.type.toUpperCase()===t).reduce((a,x)=>a+x.g,0), yours:f.typePrices[t]})).join("")}</table>
    <div class="crow" style="margin:-6px 0 12px"><label class="small" for="filCur">Currency sign</label><input id="filCur" class="pin" maxlength="4" value="${esc(f.currency||"")}" placeholder="£ $ €"><span class="small">Your price wins over Orca's preset price. “Any PLA” is used for PLA with no price of its own. Leave a box empty to use Orca's.</span></div>
    <div class="small">Where the numbers come from: <b>Klipper</b> printers you set up in 📡 Network & mesh give the filament really used, cancelled prints included. Other printers count prints sent from Workbench, using the slicer's figure for the whole file${w.est?`, and ≈ marks ${w.est} print${w.est>1?"s":""} worked out from length (1.75 mm, usual density) because the file had no weight`:""}. Creality Cloud's history is used when a record has a weight.${(f.notes||[]).length?"<br>"+f.notes.map(esc).join("<br>"):""}</div>`);
}
$("filBody").addEventListener("change", e=>{ const pk=e.target.dataset.pk;
  if(pk!=null) orca.postMessage({action:"filament_price_save", key:pk, price:e.target.value===""?null:+e.target.value});
  else if(e.target.id==="filCur") orca.postMessage({action:"filament_price_save", currency:e.target.value}); });

function mkey(s){ return String(s||"").toLowerCase().replace(/creality/g,"").replace(/[^a-z0-9]/g,""); }
function curPlate(){ return S.plates[S.plateIdx]||null; }
function farmWhy(p, pl){
  if(S.farmMode==="queue") return "";   // a queued print waits for you, so any printer can take one
  if(!p.online) return "Offline";
  if(!canPrint(p)) return p.label;
  return "";
}
// Orca's printer_model can be a custom name ("cre e3s1p"), so a different name is a warning, not a block.
function farmMismatch(p, pl){ return !!(pl && pl.model && mkey(pl.model)!==mkey(p.model)); }
// One printer ticked: your own name for it. Several share one upload, so the name says what it was sliced for.
function autoName(pl, ticked){ return ticked.length===1 ? pl.file_base+"_"+ticked[0].name.trim().replace(/\s+/g,"_")+".gcode" : pl.file_name; }
function plateName(pl){ const base=(pl.objects[0]||"Plate"+(pl.plate?" "+pl.plate:"")).replace(/\.(stl|3mf|obj|step)$/i,""); return base+(pl.objects.length>1?" +"+(pl.objects.length-1):""); }
function renderSend(){
  const sel=$("plateSel");
  sel.innerHTML = S.plates.length ? S.plates.map((pl,i)=>`<option value="${i}" ${i===S.plateIdx?"selected":""}>${esc([pl.plate?"Plate "+pl.plate:"",plateName(pl),pl.time,"sliced "+new Date(pl.sliced*1000).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})].filter(Boolean).join(" · "))}</option>`).join("")
    : `<option>No sliced plates found. Slice in OrcaSlicer, then press Find plates.</option>`;
  const pl=curPlate();
  $("plateInfo").innerHTML = pl ? [["Sliced for",pl.model||pl.preset||"unknown printer"],["Time",pl.time||"–"],["Filament",pl.weight||"–"],["Objects",pl.objects.length?pl.objects.slice(0,4).join(", ")+(pl.objects.length>4?"…":""):"–"]]
    .map(([k,v])=>`<span class="read">${esc(k)}<b>${esc(v)}</b></span>`).join("") : "";
  const ps=S.printers.filter(p=>p.online).concat(S.printers.filter(p=>!p.online));
  for(const dn in S.farmSel){ const p=S.printers.find(x=>x.deviceName===dn); if(!p||farmWhy(p,pl)) delete S.farmSel[dn]; }
  $("farmList").innerHTML = ps.length ? ps.map(p=>{ const why=farmWhy(p,pl), mm=!why&&farmMismatch(p,pl);
    return `<label class="prow ${why?"dis":""}"><input type="checkbox" data-fdn="${esc(p.deviceName)}" ${S.farmSel[p.deviceName]?"checked":""} ${why||S.farmBusy?"disabled":""}>
      <img src="${esc(p.thumbnail)}" alt="" onerror="this.style.visibility='hidden'"><div><b>${esc(p.name)}</b><div class="small">${esc(p.model)}</div></div>
      ${mm?`<span class="mm">Plate says “${esc(pl.model)}”. Only tick it if this plate was sliced for this printer.</span>`:`<span class="${why?"why":"badge b-"+p.label}">${esc(why||(S.farmMode==="queue"?(p.online?p.label:"Offline"):"Ready"))}</span>`}</label>`; }).join("")
    : `<div class="small">No printers yet.</div>`;
  if(pl && !S.nameEdited) $("farmName").value=autoName(pl, S.printers.filter(p=>S.farmSel[p.deviceName]));
  const n=Object.keys(S.farmSel).length;
  const nmm=Object.keys(S.farmSel).filter(dn=>{ const p=S.printers.find(x=>x.deviceName===dn); return p&&farmMismatch(p,pl); }).length;
  const go=$("farmGo"); go.disabled = S.farmBusy || !pl || !n;
  go.textContent = S.farmMode==="queue" ? `Add to ${n||""} queue${n===1?"":"s"}`.replace("  "," ")
    : S.farmArmed ? `Really start ${n} print${n>1?"s":""}?${nmm?` (${nmm} not the sliced-for model)`:""}` : `Print on ${n||""} printer${n===1?"":"s"}`.replace("  "," ");
  $("farmAll").textContent = S.farmMode==="queue" ? "Tick every match" : "Tick every ready match";
  $("farmHelp").textContent = S.farmMode==="queue" ? "Any printer can be ticked, busy or offline: the print waits in its queue until you say the bed is clear." : "Only online, ready printers can be ticked. \"Tick every ready match\" picks the ones whose model matches the plate.";
  go.classList.toggle("danger", S.farmArmed);
  $("farmCancel").style.display = S.farmBusy ? "inline-block" : "none";
}
function loadPlates(){ orca.postMessage({action:"plates"}); $("plateSel").innerHTML="<option>Looking…</option>"; }
$("platesBtn").onclick=loadPlates;
$("plateSel").onchange=e=>{ S.plateIdx=+e.target.value||0; S.nameEdited=false; S.farmArmed=false; renderSend(); };
$("farmName").oninput=()=>{ S.nameEdited=true; };
$("farmList").onchange=e=>{ const c=e.target.closest("[data-fdn]"); if(!c) return; if(c.checked) S.farmSel[c.dataset.fdn]=true; else delete S.farmSel[c.dataset.fdn]; S.farmArmed=false; renderSend(); };
$("farmAll").onclick=()=>{ const pl=curPlate(); S.printers.forEach(p=>{ if(!farmWhy(p,pl)&&!farmMismatch(p,pl)) S.farmSel[p.deviceName]=true; }); S.farmArmed=false; renderSend(); };
$("farmNone").onclick=()=>{ S.farmSel={}; S.farmArmed=false; renderSend(); };
$("farmMode").onchange=e=>{ S.farmMode=e.target.value; S.farmArmed=false; renderSend(); };
$("farmGo").onclick=()=>{ const pl=curPlate(), dns=Object.keys(S.farmSel); if(!pl||!dns.length) return;
  if(!S.farmArmed && S.farmMode!=="queue"){ S.farmArmed=true; renderSend(); setTimeout(()=>{ if(S.farmArmed){ S.farmArmed=false; renderSend(); } },6000); return; }
  S.farmArmed=false; S.farmBusy=true; $("farmLog").innerHTML=""; $("farmStatus").textContent="Starting…"; renderSend();
  const anyway=dns.filter(dn=>{ const p=S.printers.find(x=>x.deviceName===dn); return p&&farmMismatch(p,pl); });
  orca.postMessage({action:"farm_print", path:pl.path, dns, anyway, name:$("farmName").value, queue:S.farmMode==="queue"}); };
$("farmCancel").onclick=()=>orca.postMessage({action:"farm_cancel"});
function farmLine(text, cls){ const d=document.createElement("div"); d.className=cls||""; d.textContent=text; $("farmLog").appendChild(d); }

function loadPrinters(fresh){ if(S.signedIn) orca.postMessage({action:"printers", fresh:!!fresh}); }
function loadHistory(page){ if(!S.signedIn) return; S.histPage=page; if(page===1){S.hist=[]; $("hist").innerHTML='<div class="small">Loading…</div>';} orca.postMessage({action:"history", page}); }
function nextDelay(){ const ps=S.printers;
  if(Date.now()<S.burstUntil) return POLL.burst;
  if(ps.some(isActive)) return POLL.printing;
  return ps.some(p=>p.online) ? POLL.idle : POLL.offline; }
function schedule(ms){ clearTimeout(S.timer); if(S.signedIn) S.timer=setTimeout(tick, ms==null?nextDelay():ms); }
function tick(){ if(document.visibilityState==="visible" && (S.tab==="printers"||S.tab==="send"||S.openDn)) loadPrinters(); schedule(); }
function startPolling(){ loadPrinters(); schedule(); }
function lanTick(){ const dn=S.openDn; if(dn&&S.lan[dn]&&S.lan[dn].klipper&&document.visibilityState==="visible") orca.postMessage({action:"lan_info", dn, mesh:!S.lanInfo[dn]||!S.lanInfo[dn].meshes}); }
setInterval(lanTick, 10000);

function setTab(t){
  S.tab=t; document.querySelectorAll(".pill[data-tab]").forEach(b=>b.classList.toggle("active", b.dataset.tab===t));
  $("printersView").style.display = t==="printers"?"block":"none";
  $("historyView").style.display = t==="history"?"block":"none";
  $("sendView").style.display = t==="send"?"block":"none";
  $("statsView").style.display = t==="stats"?"block":"none";
  if(t==="send"){ renderSend(); loadPlates(); }
  if(t==="stats"){ if(S.stats) renderStats(); else loadStats(false); }
  if(t==="history" && S.signedIn && !S.hist.length) loadHistory(1);
  if(t==="printers"||t==="send") loadPrinters();
}
function openLogin(){ $("loginStatus").textContent=""; $("loginBackdrop").classList.add("open"); }

document.querySelectorAll(".pill[data-tab]").forEach(b=>b.onclick=()=>setTab(b.dataset.tab));
$("refreshBtn").onclick=()=>{ if(!S.signedIn) return openLogin(); if(S.tab==="history") loadHistory(1); else if(S.tab==="stats") loadStats(true); else { loadPrinters(true); if(S.tab==="send") loadPlates(); } };
$("dCloud").onclick=()=>orca.postMessage({action:"open_cloud"});
$("authBtn").onclick=openLogin;
$("summary").onclick=e=>{const c=e.target.closest(".chip"); if(!c) return;
  if(c.dataset.send){ setTab("send"); return; }
  if(c.dataset.alerts){ S.alerts=!S.alerts; orca.postMessage({action:"pref_alerts", on:S.alerts}); toast(S.alerts?"Alerts on: Orca pops up a note when a print finishes, fails or pauses.":"Alerts off."); }
  else if(c.dataset.cams){ S.cardCams=!S.cardCams; try{ localStorage.setItem("wbCardCams", S.cardCams?"1":"0"); }catch(err){} if(S.cardCams) cardCamTick(); }
  else if(c.dataset.ctl){ S.control=!S.control; orca.postMessage({action:"pref", control:S.control}); }
  else S.filter=c.dataset.f;
  renderPrinters();};
$("grid").onclick=e=>{if(e.target.closest(".ctl")) return; const c=e.target.closest(".card"); if(c){S.openDn=c.dataset.dn; S.tuneSig=""; S.macroFor=null; $("dCam")._k=null;
  $("dGrid").classList.toggle("bigcam", S.bigCam); $("dBody").scrollTop=0;
  renderDetail(); $("detailBackdrop").classList.add("open"); lanTick(); }};
function closeModal(bd){ bd.classList.remove("open"); if(bd.id==="detailBackdrop"){ S.openDn=null; S.tlPlay=null; $("tlPlayer").innerHTML=""; $("tlPlayer")._h=""; stopCam(); $("dCam")._k=null; $("dCam").innerHTML=""; cardCamTick(); } }
$("moreBtn").onclick=()=>loadHistory(S.histPage+1);
document.querySelectorAll("[data-close]").forEach(x=>x.onclick=()=>closeModal(x.closest(".backdrop")));
document.querySelectorAll(".backdrop").forEach(bd=>bd.onclick=e=>{if(e.target===bd) closeModal(bd);});
document.addEventListener("keydown",e=>{if(e.key==="Escape") document.querySelectorAll(".backdrop.open").forEach(closeModal);});
document.addEventListener("visibilitychange",()=>{ const c=S.cam;
  if(document.visibilityState==="visible"){ tick(); cardCamTick(); if(c&&c.mode==="stream"&&!c.paused) startCam(c.dn); }
  else if(c&&c.mode==="stream"){ const img=$("camImg"); if(img) img.removeAttribute("src"); } });

$("browserLoginBtn").onclick=()=>{ $("browserLoginBtn").disabled=true; $("loginStatus").textContent="Opening your browser…"; orca.postMessage({action:"browser_login"}); };
$("browserLoginCancel").onclick=()=>orca.postMessage({action:"cancel_browser_login"});
$("emailLoginBtn").onclick=()=>{ $("emailLoginBtn").disabled=true; $("loginStatus").textContent="Signing in…"; orca.postMessage({action:"email_login", email:$("email").value, password:$("password").value}); };
$("logoutBtn").onclick=()=>orca.postMessage({action:"logout"});

orca.onMessage(msg=>{
  if(rlI18nMessage(msg)) return;
  if(msg.type==="init"){ $("ver").textContent=msg.version?"v"+msg.version:"";
    S.macros=msg.macros||[]; S.control=!!msg.control; S.lan=msg.lan||{}; S.alerts=!!msg.alerts; S.queue=msg.queue||{};
    renderAuth(msg.signedIn, msg.nickname, msg.avatar);
    if(msg.signedIn){ $("grid").innerHTML='<div class="small">Loading your printers…</div>'; startPolling(); } else showSignedOut();
  } else if(msg.type==="printers"){
    if(msg.cached && S.at && !S.cachedView) return; // a live list already arrived
    $("printersError").style.display="none"; S.cachedView=!!msg.cached;
    S.printers=msg.printers||[]; S.at=msg.at; renderPrinters(); if(S.tab==="send") renderSend();
    $("updated").textContent=(msg.cached?"Last known "+new Date(msg.at*1000).toLocaleString([], {dateStyle:"short", timeStyle:"short"})+" · updating…":"Updated "+new Date(msg.at*1000).toLocaleTimeString());
  } else if(msg.type==="history"){
    $("historyError").style.display="none";
    S.hist = msg.page===1 ? msg.items : S.hist.concat(msg.items); renderHistory();
    $("moreBtn").style.display = msg.more ? "inline-block" : "none";
  } else if(msg.type==="load_error"){
    const el=$(msg.what==="history"?"historyError":"printersError");
    el.textContent=(msg.expired?"Your Creality Cloud sign-in may have expired. Sign in again. ":"Couldn't reach Creality Cloud: ")+msg.error;
    el.style.display="block";
  } else if(msg.type==="macros"){
    S.macros=msg.macros||[]; S.macroFor=null; rerender();
  } else if(msg.type==="control_result"){
    if(msg.ok && msg.sent){ const r=(S.recent[msg.dn]||[]).filter(t=>t!==msg.sent); r.unshift(msg.sent); S.recent[msg.dn]=r.slice(0,6); }
    S.msg[msg.dn]=msg.message; S.msgOk[msg.dn]=!!msg.ok; rerender();
    if(msg.ok){ S.burstUntil=Date.now()+12000; schedule(700); }
    setTimeout(()=>{ if(S.msg[msg.dn]===msg.message){ delete S.msg[msg.dn]; delete S.msgOk[msg.dn]; rerender(); } }, 7000);
  } else if(msg.type==="plates"){
    const old=curPlate(); S.plates=msg.plates||[];
    const keep=old?S.plates.findIndex(p=>p.path===old.path):-1; S.plateIdx=keep>=0?keep:0; if(keep<0) S.nameEdited=false; renderSend();
  } else if(msg.type==="farm_progress"){
    $("farmStatus").textContent=msg.text||""; $("farmCancel").textContent=msg.stop?"Stop waiting":"Cancel";
  } else if(msg.type==="farm_line"){
    farmLine(msg.text, msg.cls);
  } else if(msg.type==="farm_done"){
    S.farmBusy=false; $("farmStatus").textContent=msg.text||""; if(msg.ok) S.farmSel={}; if(msg.queued) toast(msg.text); renderSend(); setTimeout(loadPrinters,2000);
  } else if(msg.type==="stats"){
    S.statsBusy=false;
    if(msg.error){ $("statsError").textContent="Couldn't read your print history: "+msg.error; $("statsError").style.display="block"; }
    else S.stats=msg;
    if(S.tab==="stats") renderStats();
  } else if(msg.type==="objects"){
    S.objects[msg.dn]=msg.error?S.objects[msg.dn]:(msg.objects||[]); S.objMsg[msg.dn]=msg.error?"Couldn't ask the printer: "+msg.error:"";
    if(S.openDn===msg.dn) renderDetail();
  } else if(msg.type==="files"){
    const p=S.printers.find(x=>x.deviceName===msg.dn);
    if(msg.error) S.filesMsg[msg.dn]="Couldn't ask the printer: "+msg.error;
    else { if(p) p.files=msg.files||[]; S.filesMore[msg.dn]=!!msg.more; S.filesNext[msg.dn]=msg.next||0;
      S.filesMsg[msg.dn]=`${(msg.files||[]).length} files${msg.more?" so far (newest first)":""}, read ${new Date().toLocaleTimeString([], {hour:"numeric",minute:"2-digit"})}.`; }
    if(S.openDn===msg.dn) renderDetail(); renderPrinters();
  } else if(msg.type==="lan_result"){
    if(msg.lan){ S.lan=msg.lan; }
    S.lanMsg[msg.dn]={text:msg.message, ok:msg.ok};
    if(msg.ok&&S.lan[msg.dn]) delete S.lanInfo[msg.dn];
    setTimeout(()=>{ if(S.lanMsg[msg.dn]&&S.lanMsg[msg.dn].text===msg.message){ delete S.lanMsg[msg.dn]; if(S.openDn===msg.dn) renderDetail(); } }, 8000);
    renderPrinters(); if(S.openDn===msg.dn){ renderDetail(); lanTick(); }
  } else if(msg.type==="lan_info"){
    if(msg.error){ S.lanMsg[msg.dn]={text:"Klipper: "+msg.error, ok:false}; }
    else { const old=S.lanInfo[msg.dn]||{}; S.lanInfo[msg.dn]=Object.assign({}, msg, {meshes: msg.meshes||old.meshes});
      if(S.lanMsg[msg.dn]&&S.lanMsg[msg.dn].ok===false) delete S.lanMsg[msg.dn]; }
    if(S.openDn===msg.dn) renderDetail();
  } else if(msg.type==="queue"){
    S.queue=msg.queue||{}; rerender();
  } else if(msg.type==="job"){
    S.job[msg.dn]={text:msg.text, ok:msg.ok, done:!!msg.done};
    if(msg.done){ const pr=S.printers.find(x=>x.deviceName===msg.dn); toast((pr?pr.name+": ":"")+msg.text, msg.ok===false);
      if(msg.ok){ S.burstUntil=Date.now()+12000; schedule(700); }
      setTimeout(()=>{ if(S.job[msg.dn]&&S.job[msg.dn].text===msg.text){ delete S.job[msg.dn]; rerender(); } }, 15000); }
    rerender();
  } else if(msg.type==="alerts"){
    S.alerts=!!msg.on; renderPrinters();
  } else if(msg.type==="timelapses"){
    S.tl[msg.dn]=msg; if(S.openDn===msg.dn) renderDetail();
  } else if(msg.type==="tl_cover"){
    S.tlCover[msg.dn+"|"+msg.path]=msg.data||"x"; if(S.openDn===msg.dn) renderDetail();
  } else if(msg.type==="filament_ready"){
    orca.postMessage({action:"filament_prices"});
  } else if(msg.type==="filament"){
    S.filBusy=false; S.fil=msg; if(S.tab==="stats") renderFil();
  } else if(msg.type==="cam_frame"){
    gotFrame(msg); gotCardFrame(msg);
  } else if(msg.type==="need_login"){
    renderAuth(false); showSignedOut();
  } else if(msg.type==="browser_login_started"){
    $("browserLoginUrl").value=msg.url||""; $("browserLoginWait").style.display="flex";
    $("loginStatus").textContent = msg.opened ? "Your browser opened Creality's login page. Sign in there, then come back here." : "Couldn't open your browser. Copy the link above into it.";
  } else if(msg.type==="auth_result"){
    $("emailLoginBtn").disabled=false;
    if(!msg.silent){ $("browserLoginBtn").disabled=false; $("browserLoginWait").style.display="none"; }
    const was=S.signedIn; renderAuth(msg.signedIn, msg.nickname, msg.avatar);
    $("loginStatus").textContent = msg.message || "";
    $("loginStatus").style.color = msg.error ? "var(--danger)" : "var(--accent-2)";
    if(S.signedIn && !was){ $("password").value=""; setTimeout(()=>$("loginBackdrop").classList.remove("open"),900); startPolling(); S.hist=[]; S.stats=null; }
    if(!S.signedIn && was){ clearTimeout(S.timer); S.printers=[]; S.hist=[]; S.stats=null; S.at=0; showSignedOut(); }
  }
});

$("grid").innerHTML='<div class="small">Loading…</div>';
orca.postMessage({action:"ready"});
</script>
</body>
</html>
"""


# ------------------------------------------------------------------
# Small files in the plugin's own storage folder (not the settings, so a background save can never
# undo a setting the page just changed).
# ------------------------------------------------------------------

_STORE_LOCK = threading.Lock()


def storage_path(name: str) -> Path | None:
    try:
        return Path(orca.host.plugin.storage()) / name
    except Exception:
        return None


def read_store(name: str, default):
    p = storage_path(name)
    try:
        with _STORE_LOCK:
            data = json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else default
        return data if isinstance(data, type(default)) else default
    except Exception:
        return default


def write_store(name: str, data) -> None:
    p = storage_path(name)
    if p is None:
        return
    try:
        with _STORE_LOCK:
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, p)
    except Exception as exc:
        log(f"[Workbench] Couldn't save {name}: {exc}")


def read_lan() -> dict:
    """deviceName -> checked LAN entry."""
    out = {}
    for dn, e in read_store(LAN_HOSTS_FILE, {}).items():
        e = clean_lan_entry(e)
        if e and isinstance(dn, str) and len(dn) <= 64:
            out[dn] = e
    return out


def page_printer(p: dict) -> dict:
    """A printer as remembered for the next start: everything but the file list."""
    return {k: v for k, v in p.items() if k != "files"} | {"files": []}


LAST_PRINTERS_FILE = "last_printers.json"
LAST_SAVE_S = 120
STATS_CACHE_S = 300
FILES_CACHE_S = 600


# ------------------------------------------------------------------
# OrcaSlicer Plugin Capability
# ------------------------------------------------------------------

if orca is not None:
    class WorkbenchPage(orca.pages.PagesPluginCapabilityBase):
        def get_name(self):
            return "Creality Cloud Workbench"

        def get_icon(self):
            try:
                icon = Path(orca.host.plugin.storage()) / "workbench_creality_v1.svg"
                if not icon.exists() or icon.read_bytes() != TAB_ICON_SVG.encode("utf-8"):
                    icon.write_bytes(TAB_ICON_SVG.encode("utf-8"))
                return str(icon)
            except OSError:
                return "menu_obj_cube"

        def has_config_ui(self):
            return False

        def get_ui(self):
            return i18n_page(PAGE_HTML)

        def _read_cfg(self) -> dict:
            try:
                cfg = json.loads(self.get_config() or "{}")
                return cfg if isinstance(cfg, dict) else {}
            except Exception:
                return {}

        def _write_cfg(self, cfg: dict) -> None:
            self.save_config(json.dumps(cfg))

        # ---- printer state pop-ups ----
        def on_load(self):
            self._start_watch()

        def on_unload(self):
            stop = getattr(self, "_watch_stop", None)
            if stop is not None:
                stop.set()

        def _watcher(self) -> StateWatcher:
            if getattr(self, "_watch", None) is None:
                self._watch = StateWatcher(enabled=lambda: bool(self._read_cfg().get("ALERTS")),
                                           extra=self._queue_hint)
            return self._watch

        def _queue_hint(self, dn, label):
            nxt = clean_queue(read_store(QUEUE_FILE, {})).get(dn)
            if label == "Complete" and nxt:
                return tr(f". Next in the queue: {nxt[0]['name']}. Clear the bed, then press Start next.")
            return ""

        def _start_watch(self):
            if getattr(self, "_watch_stop", None) is not None:
                return  # already running
            self._watch_stop = threading.Event()
            threading.Thread(target=self._watch_loop, args=(self._watch_stop,), daemon=True).start()

        def _watch_loop(self, stop):
            """Check printers every WATCH_SECONDS, but only while the tab's own refresh isn't running."""
            last_err = ""
            stop.wait(WATCH_SECONDS)  # let Orca finish starting; an open tab takes over meanwhile
            while not stop.is_set():
                quiet = time.time() - getattr(self, "_last_poll", 0.0) >= WATCH_SECONDS
                cfg = self._read_cfg()
                if quiet and cfg.get("ALERTS") and not getattr(self, "_busy", False):   # nothing to do when alerts are off
                    uid, token, duid = (str(cfg.get(k) or "") for k in ("CXY_UID", "CXY_TOKEN", "CXY_DUID"))
                    if uid and token and duid:
                        self._busy = True
                        try:
                            self._watcher().feed(self._poll(uid, token, duid))
                            last_err = ""
                        except Exception as exc:
                            if str(exc) != last_err:  # log each new problem once, not every minute
                                last_err = str(exc)
                                log(f"[Workbench] Background printer check failed: {last_err[:300]}")
                        finally:
                            self._busy = False
                            self._last_poll = time.time()
                stop.wait(10)

        def _devcache(self) -> DeviceCache:
            if getattr(self, "_devices", None) is None:
                self._devices = DeviceCache()
            return self._devices

        def _poll(self, uid, token, duid, fresh=False) -> list[dict]:
            """Live status for every printer. The printer list is cached, so this is usually one call."""
            printers = fetch_printers(uid, token, duid, self._devcache().get(uid, token, duid, fresh))
            files = getattr(self, "_files", {})
            for p in printers:
                got = files.get(p["deviceName"])
                if got and time.time() - got[0] < FILES_CACHE_S and len(got[1]) >= len(p["files"]):
                    p["files"] = got[1]
            self._last_printers = printers
            if time.time() - getattr(self, "_last_saved", 0.0) >= LAST_SAVE_S:
                self._last_saved = time.time()
                write_store(LAST_PRINTERS_FILE, {"at": int(time.time()), "uid": uid,
                                                 "printers": [page_printer(p) for p in printers]})
            return printers

        def _approve(self, origins) -> None:
            """Ask Orca (once per session) to allow these LAN addresses. Must run on the UI thread."""
            done = getattr(self, "_approved", None)
            if done is None:
                done = self._approved = set()
            todo = [o for o in origins if o not in done]
            if todo:
                ensure_hosts_approved_on_ui_thread(todo)
                done.update(todo)

        def _lan_page(self) -> dict:
            return {dn: {"addr": e["addr"], "camera": bool(e["snapshot"]), "stream": e["stream"],
                         "klipper": bool(e["moonraker"]), "rotate": e["rotate"], "flipH": e["flipH"],
                         "flipV": e["flipV"], "cam": e["cam"]} for dn, e in read_lan().items()}

        def _thread(self, fn, *args):
            threading.Thread(target=fn, args=args, daemon=True).start()

        def _signed_in_msg(self, uid, token, nick, avatar, message="", silent=False, error=False):
            self.post_message({"type": "auth_result", "signedIn": bool(uid and token), "nickname": nick,
                               "avatar": avatar, "message": message, "silent": silent, "error": error})

        def _save_login(self, new_uid, new_token, duid):
            nick, avatar = fetch_cxy_user_profile(new_uid, new_token, duid)
            c2 = self._read_cfg()
            c2.update({"CXY_UID": new_uid, "CXY_TOKEN": new_token, "CXY_NICKNAME": nick, "CXY_AVATAR": avatar})
            self._write_cfg(c2)
            self._signed_in_msg(new_uid, new_token, nick, avatar,
                                f"Signed in as {nick}!" if nick else "Signed in to Creality Cloud!")

        def _send_async(self, uid, token, duid, dn, tb_id, params, label, sent=None):
            def _go():
                try:
                    send_control(uid, token, duid, tb_id, params)
                    self.post_message({"type": "control_result", "dn": dn, "ok": True,
                                       "message": label if sent is not None else label + "…", "sent": sent})
                except Exception as exc:
                    self.post_message({"type": "control_result", "dn": dn, "ok": False,
                                       "message": f"{label} failed: {str(exc)[:200]}"})

            threading.Thread(target=_go, daemon=True).start()

        def _farm_print(self, uid, token, duid, data, cancel):
            say = lambda text, stop=False: self.post_message({"type": "farm_progress", "text": text, "stop": stop})
            line = lambda text, cls="": self.post_message({"type": "farm_line", "text": text, "cls": cls})
            saved, sent, started = False, {}, set()  # sent: deviceName -> its status just before we sent
            names = {}
            clock = lambda s: f"{s // 60}:{s % 60:02d}"
            try:
                path = str(data.get("path") or "")
                if path not in find_session_gcodes():
                    raise RuntimeError("That plate's G-code is gone (it may have been re-sliced). Press Find plates.")
                plate = describe_plate(path)
                wanted = list(dict.fromkeys(str(d) for d in (data.get("dns") or [])))[:MAX_FARM]  # each printer once
                anyway = {str(d) for d in (data.get("anyway") or [])}
                queue_mode = bool(data.get("queue"))   # add to each printer's queue instead of printing now
                say("Checking the printers…")
                printers = {p["deviceName"]: p for p in fetch_printers(uid, token, duid)}
                targets = []
                for dn in wanted:
                    p = printers.get(dn)
                    if not p:
                        line(f"{dn}: not on your account any more, skipped.", "bad")
                    elif not queue_mode and (not p["online"] or p["label"] not in ("Idle", "Complete", "Cancelled")):
                        line(f"{p['name']}: {p['label']}, skipped.", "bad")
                    elif plate["model"] and model_key(plate["model"]) != model_key(p["model"]) and dn not in anyway:
                        line(f"{p['name']}: the plate is sliced for {plate['model']}, not {p['model']}. Skipped.", "bad")
                    else:
                        if plate["model"] and model_key(plate["model"]) != model_key(p["model"]):
                            line(f"{p['name']}: sending although the plate says {plate['model']} (you ticked it).", "warn")
                        targets.append(p)
                if not targets:
                    raise RuntimeError("No printer can take this plate." if queue_mode else "No printer is ready for this plate.")
                names = {p["deviceName"]: p["name"] for p in targets}
                file_name = clean_file_name(data.get("name") or "")
                say(f"Uploading {file_name}…")
                with open(path, "rb") as f:
                    gz = gzip.compress(f.read(), mtime=0)
                if cancel.is_set():
                    raise FarmCancelled()
                bundle = request_sts_bundle(uid, token, duid, hashlib.md5(gz).hexdigest())
                upload_to_oss(bundle, gz, file_name)
                if cancel.is_set():
                    raise FarmCancelled()
                res = save_to_cloud_files(uid, token, duid, file_name, bundle["key"], cancel,
                                          lambda s: say("Creality Cloud wants a short break between uploads. "
                                                        f"Trying again… {clock(s)}"))
                saved = True
                gcode_id = str((((res.get("result") or {}).get("list") or [{}])[0] or {}).get("id") or "")
                if not gcode_id:
                    raise RuntimeError("Creality Cloud saved the file but didn't return its ID.")
                line(f"Uploaded {file_name} to your Creality Cloud files.", "ok")
                wait_cloud_check(uid, token, duid, gcode_id, cancel,
                                 lambda s, st=None: say(f"Creality Cloud is checking the file… {clock(s)}"
                                                        + (f" (state {st})" if st is not None else "")))
                if cancel.is_set():
                    raise FarmCancelled()
                cfg = gcode_settings(path)
                fils = gcode_filaments(cfg, path)
                usage = plate_usage(cfg)
                link = f"{bundle['cdn']}/{bundle['key']}" if bundle["cdn"] else ""
                if queue_mode:
                    with self._queue_lock():
                        q = read_store(QUEUE_FILE, {})
                        for p in targets:
                            q = queue_add(q, p["deviceName"], {"kind": "cloud", "gcodeId": gcode_id, "name": file_name,
                                                               "filaments": fils, "usage": usage})
                        write_store(QUEUE_FILE, q)
                    self._post_queue()
                    self.post_message({"type": "farm_done", "ok": True, "queued": True,
                                       "text": f"Added to the queue on {', '.join(names.values())}. Each one starts when "
                                               "you press “Bed is clear: start next” on its card."})
                    return

                def downloading(waiting):
                    say("Downloading to " + ", ".join(
                        name + (f" {pct:.0f}%" if pct is not None else "") for name, pct in waiting) + "…")

                say("Getting the printers ready…")
                for p, note in prepare_printers(uid, token, duid, targets, link, cancel, downloading):
                    dn = p["deviceName"]
                    log(f"[Workbench] Multi-colour preparation, {p['model']}: {note}")
                    say(f"Sending to {p['name']}…")
                    try:
                        before = printer_live_states(uid, token, duid, [dn]).get(dn, (None, ""))
                    except Exception as exc:
                        log(f"[Workbench] Couldn't read the printer before sending: {str(exc)[:200]}")
                        before = (None, "")
                    if cancel.is_set():
                        raise FarmCancelled()
                    if before[0] in (1, 3, 5):  # it was ready when we began, but that can be minutes ago
                        line(f"{p['name']}: {PRINTER_STATES[before[0]]}, skipped.", "bad")
                        continue
                    mapping = auto_cfs(fils, p.get("cfs") or []) if p.get("cfsConnected") else []
                    payload = print_payload(file_name, dn, gcode_id, link, mapping)
                    log(f"[Workbench] filamentsList, {p['model']}: {json.dumps(payload.get('filamentsList', []))}")
                    try:
                        clear = send_print(payload, uid, token, duid)
                    except Exception as exc:
                        log(f"[Workbench] Print refused: {str(exc)[:300]}")
                        msg = "offline or busy" if "2100804" in str(exc) else str(exc)[:160]
                        line(f"{p['name']}: not started ({msg}).", "bad")
                        continue
                    sent[dn] = before
                    log_print(dn, p["name"], file_name, usage)
                    extra = (" · CFS " + ", ".join(m["_text"] for m in mapping)) if mapping else ""
                    if clear:
                        line(f"{p['name']}: print sent{extra}.")
                    else:
                        line(f"{p['name']}: Creality Cloud didn't answer, so the print may or may not have been sent{extra}.", "warn")

                def on_start(dn):
                    started.add(dn)
                    line(f"{names[dn]}: print started.", "ok")

                left = watch_starts(uid, token, duid, sent, file_name, cancel,
                                    lambda s: say(f"Waiting for the printers to start… {clock(s)}", stop=True), on_start)
                for dn, state in left.items():
                    why = ("couldn't confirm it started" if cancel.is_set() or state in (None, 1, 5)
                           or (state == 2 and sent[dn][0] is None)
                           else "it hasn't started")
                    log(f"[Workbench] Not seen starting (gcode {gcode_id}): before {sent[dn]}, last state {state}")
                    line(f"{names[dn]}: {why}. Check the printer before sending again.", "warn")
                text = f"Started on {len(started)} of {len(targets)} printer{'s' if len(targets) != 1 else ''}."
                if left:
                    text += f" Check {', '.join(names[dn] for dn in left)} before sending again."
                # ok also clears the ticks, so a printer that may have the print isn't sent it again by accident.
                self.post_message({"type": "farm_done", "ok": bool(sent), "text": text})
            except FarmCancelled:
                text = "Cancelled before any printer started." + (" The file is in your Creality Cloud files." if saved else "")
                if sent:
                    text = f"Cancelled. Already sent to {', '.join(names[dn] for dn in sent)}; nothing else was sent."
                self.post_message({"type": "farm_done", "ok": bool(sent), "text": text})
            except Exception as exc:
                log(f"[Workbench] Send failed: {type(exc).__name__}: {str(exc)[:500]}")
                text = str(exc)[:300]
                if sent:
                    text += f" Already sent to {', '.join(names[dn] for dn in sent)}: check before sending again."
                self.post_message({"type": "farm_done", "ok": bool(sent), "text": text})
            finally:
                self._farm_busy = False

        # ---- queue and Print again ----
        def _queue_lock(self):
            if getattr(self, "_qlock", None) is None:
                self._qlock = threading.Lock()
            return self._qlock

        def _post_queue(self):
            self.post_message({"type": "queue", "queue": clean_queue(read_store(QUEUE_FILE, {}))})

        def _job(self, dn, text, ok=None, done=False):
            self.post_message({"type": "job", "dn": dn, "text": text, "ok": ok, "done": done})

        def _start_job(self, uid, token, duid, dn, item, from_queue):
            """Start one print on one printer: a file on the printer, or a file in your Creality Cloud files.
            A queue item leaves the queue only once the print has been sent."""
            jobs = getattr(self, "_jobs", None)
            if jobs is None:
                jobs = self._jobs = set()
            if dn in jobs:
                self._job(dn, "Already starting a print on this printer.", False, True)
                return
            jobs.add(dn)

            def _go():
                sent, clear, mapping = False, True, []
                try:
                    self._job(dn, "Checking the printer…")
                    p = next((x for x in fetch_printers(uid, token, duid, self._devcache().get(uid, token, duid))
                              if x["deviceName"] == dn), None)
                    if not p:
                        raise RuntimeError("That printer isn't on your account any more.")
                    before = printer_live_states(uid, token, duid, [dn]).get(dn, (None, ""))
                    if before[0] not in READY_STATES:
                        raise RuntimeError(f"{p['name']} isn't ready ({PRINTER_STATES.get(before[0], 'offline')}). "
                                           "Nothing was started.")
                    name = item["name"]
                    if item["kind"] == "printer_file":
                        params, _ = build_control({"kind": "print_file", "folder": item["folder"], "name": name})
                        send_control(uid, token, duid, p["tbId"], params)
                        sent = True
                    else:
                        self._job(dn, "Getting the file from Creality Cloud…")
                        link = cloud_file_link(uid, token, duid, item["gcodeId"])
                        fils = item.get("filaments") or []
                        if p.get("cfsConnected") and p.get("multicolor"):
                            if not fils:
                                self._job(dn, "Reading the file's colours for the CFS…")
                                try:
                                    fils = gcode_filaments(cloud_file_settings(link), "")
                                except Exception as exc:
                                    log(f"[Workbench] Couldn't read the file's filaments: {str(exc)[:200]}")
                            mapping = auto_cfs(fils, p.get("cfs") or [])
                        cancel = threading.Event()
                        for _p, note in prepare_printers(uid, token, duid, [p], link, cancel, lambda w: self._job(
                                dn, "The printer is downloading the file" + "".join(
                                    f" {pct:.0f}%" for _n, pct in w if pct is not None) + "…")):
                            log(f"[Workbench] Multi-colour preparation, {p['model']}: {note}")
                        before = printer_live_states(uid, token, duid, [dn]).get(dn, (None, ""))
                        if before[0] not in READY_STATES:
                            raise RuntimeError(f"{p['name']} isn't ready any more. Nothing was started.")
                        clear = send_print(print_payload(name, dn, item["gcodeId"], link, mapping), uid, token, duid)
                        sent = True
                    if from_queue:
                        with self._queue_lock():
                            write_store(QUEUE_FILE, queue_remove(read_store(QUEUE_FILE, {}), dn, item["id"]))
                        self._post_queue()
                    log_print(dn, p["name"], name, item.get("usage") or {})
                    cfs = (" · CFS " + ", ".join(m["_text"] for m in mapping)) if mapping else ""
                    if clear:
                        self._job(dn, f"Sent {name} to {p['name']}{cfs}.", True, True)
                    else:
                        self._job(dn, "Creality Cloud didn't answer, so the print may or may not have started. "
                                      "Check the printer before trying again.", None, True)
                except Exception as exc:
                    log(f"[Workbench] Start failed: {type(exc).__name__}: {str(exc)[:300]}")
                    msg = str(exc)[:240]
                    if sent:
                        msg += " It may have been sent: check the printer before trying again."
                    self._job(dn, msg, False, True)
                finally:
                    jobs.discard(dn)

            self._thread(_go)

        def _orca_prices(self, names) -> dict:
            """Price per kg from your Orca filament presets, by preset name. Must run on the UI thread."""
            got = getattr(self, "_orca_price_cache", None)
            if got is None:
                got = self._orca_price_cache = {}
            todo = [n for n in names if n and n not in got]
            try:
                fils = orca.host.preset_bundle().filaments
            except Exception:
                return got
            t0 = time.time()
            for n in todo:
                if time.time() - t0 > 1.0:
                    break   # never hold Orca up; the rest are read next time
                try:
                    pr = fils.find_preset(n)
                    got[n] = first_number(pr.config_value("filament_cost")) if pr else None
                except Exception:
                    got[n] = None
            return got

        def _post_filament(self, cfg):
            usage = getattr(self, "_usage", None)
            if usage is None:
                return
            names = {n for r in usage[0] for n in r["names"] if n}
            orca_p = {k: v for k, v in self._orca_prices(names).items() if v}
            over = clean_prices(cfg.get("FIL_PRICES"))
            res = filament_summary(usage[0], make_price_for(over, orca_p), time.time())
            for f in res["filaments"]:
                f["orca"] = orca_p.get(f["name"]) if f["name"] else None
                f["yours"] = over.get(f["key"]) if not f["key"].startswith("type:") else over.get("type:" + f["type"].upper())
            types = sorted({f["type"].upper() for f in res["filaments"] if f["type"]})
            self.post_message({"type": "filament", **res, "notes": usage[1], "currency": str(cfg.get("FIL_CURRENCY") or "")[:4],
                               "typePrices": {t: over.get("type:" + t) for t in types}})

        def on_message(self, data):
            if not isinstance(data, dict):
                return
            if i18n_on_message(self, data):
                return
            action = data.get("action")
            cfg = self._read_cfg()
            if not cfg.get("CXY_DUID"):
                cfg["CXY_DUID"] = str(uuid.uuid4())
                self._write_cfg(cfg)
            uid = str(cfg.get("CXY_UID") or "")
            token = str(cfg.get("CXY_TOKEN") or "")
            duid = str(cfg.get("CXY_DUID") or "")

            if action == "ready":
                self._start_watch()  # in case this Orca build didn't call on_load
                self.post_message({"type": "init", "signedIn": bool(uid and token), "version": VERSION,
                                   "macros": clean_macros(cfg.get("MACROS")), "control": bool(cfg.get("CONTROL")),
                                   "alerts": bool(cfg.get("ALERTS")), "queue": clean_queue(read_store(QUEUE_FILE, {})),
                                   "nickname": cfg.get("CXY_NICKNAME") or "", "avatar": cfg.get("CXY_AVATAR") or "",
                                   "lan": self._lan_page()})
                # Paint straight away with what we knew last (this session, or the last time Orca ran).
                last = getattr(self, "_last_printers", None)
                if uid and token and last:
                    self.post_message({"type": "printers", "printers": last, "at": int(time.time()), "cached": True})
                elif uid and token:
                    saved = read_store(LAST_PRINTERS_FILE, {})
                    if saved.get("uid") == uid and isinstance(saved.get("printers"), list):
                        self.post_message({"type": "printers", "printers": saved["printers"],
                                           "at": _int(saved.get("at"), 0), "cached": True})

            elif action == "browser_login":
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self._signed_in_msg("", "", "", "", f"Network permission declined: {exc}", error=True)
                    return
                old = getattr(self, "_browser_login", None)
                if old is not None:
                    old.cancel()

                def _fail(message):
                    self._signed_in_msg("", "", "", "", message, error=True)

                def _got_code(code, redirect_uri):
                    try:
                        new_uid, new_token = exchange_browser_code(code, redirect_uri)
                        self._save_login(new_uid, new_token, duid)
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
                self._signed_in_msg(uid, token, cfg.get("CXY_NICKNAME"), cfg.get("CXY_AVATAR"),
                                    "Browser sign-in cancelled.")

            elif action == "email_login":
                email = str(data.get("email") or "").strip()
                password = str(data.get("password") or "")
                if not email or not password:
                    self._signed_in_msg("", "", "", "", "Enter both email and password.", error=True)
                    return
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self._signed_in_msg("", "", "", "", f"Network permission declined: {exc}", error=True)
                    return

                def _do_login():
                    try:
                        new_uid, new_token = creality_email_login(email, password, duid)
                        self._save_login(new_uid, new_token, duid)
                    except Exception as exc:
                        self._signed_in_msg("", "", "", "", f"Sign in failed: {exc}", error=True)

                threading.Thread(target=_do_login, daemon=True).start()

            elif action == "logout":
                for k in ("CXY_UID", "CXY_TOKEN", "CXY_NICKNAME", "CXY_AVATAR"):
                    cfg.pop(k, None)
                self._write_cfg(cfg)
                self._devcache().forget()
                self._last_printers, self._stats, self._files = None, None, {}
                write_store(LAST_PRINTERS_FILE, {})
                self._signed_in_msg("", "", "", "", "Signed out.")

            elif action in ("printers", "history"):
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                if action == "printers" and getattr(self, "_busy", False):
                    return  # a poll is still running; skip this tick

                def _work():
                    try:
                        if action == "printers":
                            self._busy = True
                            printers = self._poll(uid, token, duid, fresh=bool(data.get("fresh")))
                            self._watcher().feed(printers)
                            self._names = printer_names(printers)
                            self.post_message({"type": "printers", "printers": printers, "at": int(time.time())})
                        else:
                            names = getattr(self, "_names", None)
                            if names is None:
                                names = printer_names(self._poll(uid, token, duid))
                                self._names = names
                            page = max(1, int(data.get("page") or 1))
                            self.post_message({"type": "history", **fetch_history(uid, token, duid, page, names)})
                    except Exception as exc:
                        text = str(exc)
                        expired = any(s in text.lower() for s in ("token", "login", "401", "unauthor"))
                        self.post_message({"type": "load_error", "what": action, "error": text[:300],
                                           "expired": expired})
                    finally:
                        if action == "printers":
                            self._busy = False
                            self._last_poll = time.time()  # the tab is refreshing: no background check needed

                threading.Thread(target=_work, daemon=True).start()

            elif action == "control":
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                dn = str(data.get("dn") or "")
                tb_id = str(data.get("tbId") or "")
                try:
                    params, label = build_control(data.get("cmd") or {})
                except ValueError as exc:
                    self.post_message({"type": "control_result", "dn": dn, "ok": False, "message": str(exc)})
                    return

                self._send_async(uid, token, duid, dn, tb_id, params, label)

            elif action in ("gcode", "run_macro"):
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                dn = str(data.get("dn") or "")
                tb_id = str(data.get("tbId") or "")
                try:
                    if action == "gcode":
                        text, label = clean_gcode(data.get("text")), "G-code"
                    else:
                        macro = next((m for m in clean_macros(cfg.get("MACROS")) if m["id"] == str(data.get("id"))
                                      and m["dn"] in ("", dn)), None)
                        if macro is None:
                            raise ValueError("That macro isn't saved any more.")
                        text, label = macro["gcode"], f"Macro “{macro['label']}”"
                except ValueError as exc:
                    self.post_message({"type": "control_result", "dn": dn, "ok": False, "message": str(exc)})
                    return
                self._send_async(uid, token, duid, dn, tb_id, {"gcodeCmd": text}, f"{label} sent", sent=text)

            elif action == "plates":
                def _plates():
                    try:
                        self.post_message({"type": "plates", "plates": list_sliced_plates()})
                    except Exception as exc:
                        self.post_message({"type": "plates", "plates": [], "error": str(exc)[:200]})
                threading.Thread(target=_plates, daemon=True).start()

            elif action == "farm_cancel":
                ev = getattr(self, "_farm_cancel", None)
                if ev is not None:
                    ev.set()

            elif action == "farm_print":
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                if getattr(self, "_farm_busy", False):
                    log("[Workbench] Send ignored: one is already running.")
                    self.post_message({"type": "farm_progress", "text": "A send is already running. Wait for it to "
                                                                        "finish, or cancel it."})
                    return
                self._farm_busy = True  # before the approval window, which can let a second press through
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self._farm_busy = False
                    self.post_message({"type": "farm_done", "ok": False, "text": f"Network permission declined: {exc}"})
                    return
                except Exception:
                    self._farm_busy = False
                    raise
                self._farm_cancel = threading.Event()
                try:
                    threading.Thread(target=self._farm_print, daemon=True,
                                     args=(uid, token, duid, data, self._farm_cancel)).start()
                except Exception:
                    self._farm_busy = False
                    raise

            elif action == "pref":
                cfg["CONTROL"] = bool(data.get("control"))
                self._write_cfg(cfg)

            elif action == "macros_save":
                macros = clean_macros(data.get("macros"))
                cfg["MACROS"] = macros
                self._write_cfg(cfg)
                self.post_message({"type": "macros", "macros": macros})

            elif action in ("objects", "files", "stats"):
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                dn, tb_id = str(data.get("dn") or ""), str(data.get("tbId") or "")

                def _ask():
                    try:
                        if action == "objects":
                            self.post_message({"type": "objects", "dn": dn,
                                               "objects": fetch_print_objects(uid, token, duid, tb_id)})
                        elif action == "files":
                            if not hasattr(self, "_files") or self._files is None:
                                self._files = {}
                            old = self._files.get(dn, (0, []))[1] if data.get("start") else []
                            res = fetch_printer_files(uid, token, duid, tb_id, start=_int(data.get("start"), 0), known=old)
                            res["files"] = sorted(old + res["files"], key=lambda f: f["mtime"], reverse=True)
                            self._files[dn] = (time.time(), res["files"])
                            self.post_message({"type": "files", "dn": dn, **res})
                        else:
                            got = getattr(self, "_stats", None)
                            if got and not data.get("fresh") and got[0] == uid and time.time() - got[1] < STATS_CACHE_S:
                                self.post_message({"type": "stats", **got[2]})
                                return
                            names = getattr(self, "_names", None) or printer_names(self._poll(uid, token, duid))
                            res = fetch_stats(uid, token, duid, names)
                            self._stats_items = res.pop("_items", [])
                            self._stats = (uid, time.time(), res)
                            self.post_message({"type": "stats", **res})
                    except Exception as exc:
                        self.post_message({"type": action, "dn": dn, "error": str(exc)[:300]})

                self._thread(_ask)

            elif action == "lan_save":
                dn, addr = str(data.get("dn") or "")[:64], str(data.get("addr") or "")
                try:
                    origins = lan_origins_for(addr)
                    self._approve(origins)
                except (ValueError, PermissionError) as exc:
                    self.post_message({"type": "lan_result", "dn": dn, "ok": False,
                                       "message": f"Network permission declined: {exc}"
                                       if isinstance(exc, PermissionError) else str(exc)})
                    return

                def _resolve():
                    try:
                        entry = clean_lan_entry(resolve_lan(addr))
                        if not entry:
                            raise RuntimeError("Nothing useful answered at that address.")
                        lan = read_store(LAN_HOSTS_FILE, {})
                        lan[dn] = entry
                        write_store(LAN_HOSTS_FILE, lan)
                        found = [w for w, ok in (("Klipper (Moonraker)", entry["moonraker"]),
                                                 ("a camera", entry["snapshot"])) if ok]
                        self.post_message({"type": "lan_result", "dn": dn, "ok": True, "lan": self._lan_page(),
                                           "message": "Found " + " and ".join(found) + "."})
                    except Exception as exc:
                        self.post_message({"type": "lan_result", "dn": dn, "ok": False, "message": str(exc)[:300]})

                self._thread(_resolve)

            elif action == "lan_clear":
                lan = read_store(LAN_HOSTS_FILE, {})
                lan.pop(str(data.get("dn") or ""), None)
                write_store(LAN_HOSTS_FILE, lan)
                self.post_message({"type": "lan_result", "dn": str(data.get("dn") or ""), "ok": True,
                                   "lan": self._lan_page(), "message": "Forgotten."})

            elif action in ("lan_info", "cam_frame"):
                dn = str(data.get("dn") or "")
                entry = read_lan().get(dn)
                if not entry:
                    return
                busy = getattr(self, "_lan_busy", None)
                if busy is None:
                    busy = self._lan_busy = set()
                key = (action, dn)
                if key in busy:
                    return  # the last one is still on its way
                try:
                    self._approve(lan_entry_origins(entry))
                except PermissionError as exc:
                    self.post_message({"type": action, "dn": dn, "error": f"Network permission declined: {exc}"})
                    return
                busy.add(key)

                def _lan():
                    try:
                        if action == "cam_frame":
                            self.post_message({"type": "cam_frame", "dn": dn, "data": snapshot_data_url(entry)})
                        else:
                            self.post_message({"type": "lan_info", "dn": dn,
                                               **fetch_lan_info(entry, with_mesh=bool(data.get("mesh")))})
                    except Exception as exc:
                        self.post_message({"type": action, "dn": dn, "error": str(exc)[:200]})
                    finally:
                        busy.discard(key)

                self._thread(_lan)

            elif action == "pref_alerts":
                cfg["ALERTS"] = bool(data.get("on"))
                self._write_cfg(cfg)
                self.post_message({"type": "alerts", "on": cfg["ALERTS"]})

            elif action in ("queue_add", "queue_move", "queue_remove"):
                dn = str(data.get("dn") or "")[:64]
                try:
                    with self._queue_lock():
                        q = read_store(QUEUE_FILE, {})
                        if action == "queue_add":
                            q = queue_add(q, dn, data.get("item") or {})
                        elif action == "queue_move":
                            q = queue_move(q, dn, str(data.get("id") or ""), _int(data.get("delta"), 1))
                        else:
                            q = queue_remove(q, dn, str(data.get("id") or ""))
                        write_store(QUEUE_FILE, q)
                    if action == "queue_add":
                        self._job(dn, "Added to the queue.", True, True)
                except ValueError as exc:
                    self._job(dn, str(exc), False, True)
                self._post_queue()

            elif action in ("queue_start", "reprint"):
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                dn = str(data.get("dn") or "")[:64]
                if action == "queue_start":
                    item = queue_find(read_store(QUEUE_FILE, {}), dn, str(data.get("id") or ""))
                    if not item:
                        self._job(dn, "That print isn't in the queue any more.", False, True)
                        self._post_queue()
                        return
                else:
                    item = clean_queue_item({"kind": "cloud", "gcodeId": data.get("gcodeId"), "name": data.get("name")})
                    if not item:
                        self._job(dn, "Creality Cloud didn't keep the file for this print, so it can't be printed again.",
                                  False, True)
                        return
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self._job(dn, f"Network permission declined: {exc}", False, True)
                    return
                self._start_job(uid, token, duid, dn, item, action == "queue_start")

            elif action in ("timelapses", "tl_cover"):
                dn = str(data.get("dn") or "")[:64]
                entry = read_lan().get(dn)
                if action == "tl_cover":
                    if not entry:
                        return
                    path = str(data.get("path") or "")[:300]
                    busy = getattr(self, "_lan_busy", None)
                    if busy is None:
                        busy = self._lan_busy = set()
                    key = ("tl_cover", dn, path)
                    if key in busy:
                        return
                    try:
                        self._approve(lan_entry_origins(entry))
                    except PermissionError:
                        return
                    busy.add(key)

                    def _cover():
                        try:
                            self.post_message({"type": "tl_cover", "dn": dn, "path": path, "data": lan_cover(entry, path)})
                        except Exception as exc:
                            self.post_message({"type": "tl_cover", "dn": dn, "path": path, "error": str(exc)[:120]})
                        finally:
                            busy.discard(key)

                    self._thread(_cover)
                    return
                if entry:
                    try:
                        self._approve(lan_entry_origins(entry))
                    except PermissionError:
                        entry = None

                def _tl():
                    out = {"type": "timelapses", "dn": dn, "lan": [], "cloud": [], "lanNote": "", "cloudNote": ""}
                    if entry and entry.get("moonraker"):
                        try:
                            out["lan"] = lan_timelapses(entry)
                        except Exception as exc:
                            out["lanNote"] = f"Couldn't read Klipper's time-lapses: {str(exc)[:150]}"
                    if uid and token:
                        try:
                            out["cloud"] = cloud_timelapses(uid, token, duid, dn)
                        except Exception as exc:
                            out["cloudNote"] = f"Creality Cloud didn't list any ({str(exc)[:120]})."
                    self.post_message(out)

                self._thread(_tl)

            elif action == "open_video":
                url = str(data.get("url") or "")
                if video_url_ok(url, read_lan()):
                    webbrowser.open_new_tab(url)

            elif action == "filament":
                if not (uid and token):
                    self.post_message({"type": "need_login"})
                    return
                printers = getattr(self, "_last_printers", None) or []
                lan = read_lan()
                try:
                    for e in lan.values():
                        self._approve(lan_entry_origins(e))
                except PermissionError:
                    lan = {}

                def _fil():
                    try:
                        ps = printers or self._poll(uid, token, duid)
                        items = getattr(self, "_stats_items", None)
                        if items is None:
                            res = fetch_stats(uid, token, duid, getattr(self, "_names", None) or printer_names(ps))
                            items = self._stats_items = res.pop("_items", [])
                        self._usage = collect_usage(ps, lan, items, read_store(PRINTS_LOG_FILE, []),
                                                    time.time() - 200 * 86400)
                        self.post_message({"type": "filament_ready"})
                    except Exception as exc:
                        self.post_message({"type": "filament", "error": str(exc)[:300]})

                self._thread(_fil)

            elif action == "filament_prices":
                self._post_filament(cfg)

            elif action == "filament_price_save":
                prices = clean_prices(cfg.get("FIL_PRICES"))
                key = str(data.get("key") or "")[:80]
                n = _num(data.get("price"))
                if key:
                    if n is not None and 0 < n < 100_000:
                        prices[key] = round(n, 2)
                    else:
                        prices.pop(key, None)
                cfg["FIL_PRICES"] = clean_prices(prices)
                if "currency" in data:
                    cfg["FIL_CURRENCY"] = str(data.get("currency") or "")[:4]
                self._write_cfg(cfg)
                self._post_filament(cfg)

            elif action == "open_cloud":
                open_in_system_browser(CLOUD_WEB_WORKBENCH)

            elif action == "open_url":
                target_url = str(data.get("url") or "").strip()
                if target_url.startswith("https://www.crealitycloud.com"):
                    webbrowser.open_new_tab(target_url)


    @orca.plugin
    class WorkbenchPlugin(orca.base):
        def register_capabilities(self):
            # Printer controls go through Creality Cloud (rpc set), like Creality's own Workbench.
            # Files are only written in the plugin's own storage folder (the tab icon).
            # 127.0.0.1 is the short-lived browser sign-in listener.
            # network_http also lists the LAN addresses the user typed for a printer's camera / Klipper
            # (read-only GETs), so they are approved with everything else at load.
            # fs_read: only Orca's own sliced-plate folder (plus "<folder>\\*", everything inside it,
            # so sending a plate needs no extra prompt), to send a sliced plate to printers.
            lan_origins = []
            try:
                for e in read_lan().values():
                    lan_origins += lan_entry_origins(e)
            except Exception:
                pass
            perms = {
                "network_http": DEFAULT_ALLOWED_HOSTS + sorted(set(lan_origins)),
                "fs_read": [SLICE_ROOT, os.path.join(SLICE_ROOT, "*")],
                "network_socket": ["127.0.0.1", "localhost"],
                "threading": True,
            }
            try:
                perms["fs_readwrite"] = [str(orca.host.plugin.storage())]
            except Exception:
                pass
            orca.request_permissions(**perms)
            orca.register_capability(WorkbenchPage)
