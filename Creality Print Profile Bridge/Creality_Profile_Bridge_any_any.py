# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Profile Bridge for Creality Print"
# description = "Convert your Creality Print machine, filament and process profiles into native OrcaSlicer presets. Unofficial, not affiliated with Creality."
# author = "JaCaL"
# version = "1.2.0"
# ///
"""Profile Bridge for Creality Print for OrcaSlicer (v1.2.0).

Finds Creality Print's profile folders, resolves inherited base profiles, maps
Creality settings to OrcaSlicer equivalents, lets you review and edit them in
memory, and only writes presets when you click Save & Import.

Plugin type: Pages tab. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import json
import os
from pathlib import Path
import platform
import re
import time

try:
    import orca
except ImportError:
    orca = None

VERSION = "1.2.0"


# ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
RL_MORE_URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"
RL_MORE_IDS = (
    "56485060-8704-482c-bc19-b7a6ab3368df",
    "58125aac-0db4-4f11-891a-692891cb2708",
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
    # Top bar, tabs and buttons
    "Unofficial": "Não oficial",
    "Auto-detected Creality Print user folder...": "Pasta de usuário do Creality Print (encontrada sozinha)...",
    "Select Creality Print Folder": "Escolher pasta do Creality Print",
    "Scan": "Ler perfis",
    "🖥️ Machine": "🖥️ Máquina",
    "🧵 Filament": "🧵 Filamento",
    "⚙️ Process": "⚙️ Processo",
    "📋 Migration Report": "📋 Relatório de migração",
    "All Settings": "Todas as configurações",
    "Creality Source (Green)": "Original do Creality (verde)",
    "Orca Mapped / Inherited (Aqua)": "Convertido para o Orca / herdado (azul-claro)",
    "Machine Profiles": "Perfis de máquina",
    "Filament Profiles": "Perfis de filamento",
    "Process Profiles": "Perfis de processo",
    "Filter settings (e.g. pause, layer_change, jerk, tree)...": "Filtrar configurações (ex.: pause, layer_change, jerk, tree)...",
    "Scanning Creality Print profiles...": "Lendo os perfis do Creality Print...",
    "Buffer Mode: Edits stay in memory until you click Save & Import.": "Modo rascunho: as alterações ficam na memória até você clicar em Salvar e importar.",
    "Save & Import All in Category": "Salvar e importar todos desta categoria",
    "Save & Import Selected": "Salvar e importar o selecionado",
    "Machine": "Máquina",
    "Filament": "Filamento",
    "Process": "Processo",
    "machine": "máquina",
    "filament": "filamento",
    "process": "processo",
    # Profile list and editor
    "No profiles found in this category.": "Nenhum perfil encontrado nesta categoria.",
    "Untitled": "Sem nome",
    "Standalone": "Independente",
    "Additional Profile Keys ({n})": "Outras chaves do perfil ({n})",
    "No compatibility warnings or conversions logged yet.": "Nenhum aviso de compatibilidade ou conversão registrado ainda.",
    "Compatibility & Migration Report": "Relatório de compatibilidade e migração",
    "Category": "Categoria",
    "Field / Mapping": "Campo / conversão",
    "Status": "Situação",
    "Notes": "Observações",
    "Select a Creality Print folder containing profiles, or pick a category tab above.": "Escolha uma pasta do Creality Print com perfis, ou uma aba de categoria acima.",
    "No fields matched your current filter. Click \"All Settings\" or clear the search box above.": "Nenhum campo corresponde ao filtro. Clique em \"Todas as configurações\" ou limpe a caixa de busca acima.",
    "No profile selected to import.": "Nenhum perfil selecionado para importar.",
    "Writing {name} to OrcaSlicer...": "Gravando {name} no OrcaSlicer...",
    "No profiles in this category to import.": "Não há perfis nesta categoria para importar.",
    "Writing all {n} {cat} profiles to OrcaSlicer...": "Gravando todos os {n} perfis de {cat} no OrcaSlicer...",
    "Loaded {n} profiles into memory buffer. Target: {dir}": "{n} perfis carregados na memória. Destino: {dir}",
    "Saved!": "Salvo!",
    "Enabled (1)": "Ativado (1)",
    "Disabled (0)": "Desativado (0)",
    # Messages and migration report (from the plugin)
    "Converted -> Orca": "Convertido -> Orca",
    "Stripped (Creality Hardware)": "Removido (hardware Creality)",
    "Normalized percentage {old}% -> {new}": "Porcentagem convertida {old}% -> {new}",
    "Estimated {v} mm³/s from baseline speed.": "Estimado em {v} mm³/s a partir da velocidade base.",
    "Saved as a standalone filament with all of '{p}' filled in, because OrcaSlicer doesn't have Creality Print's presets and skips filaments whose parent is missing.": "Salvo como filamento independente com tudo de '{p}' preenchido, porque o OrcaSlicer não tem os perfis do Creality Print e ignora filamentos cujo perfil pai não existe.",
    "(Parent profile not found in Creality Print's system folder: only your own changes are included.)": "(Perfil pai não encontrado na pasta de sistema do Creality Print: só as suas alterações foram incluídas.)",
    "Converted Creality flush length ({l} mm) -> OrcaSlicer flush multiplier ({m}).": "Comprimento de purga do Creality ({l} mm) convertido -> multiplicador de purga do OrcaSlicer ({m}).",
    "Active Creality hardware flag ({k}) omitted.": "Opção de hardware Creality ativa ({k}) deixada de fora.",
    "Parsed polygon coordinates -> {x} × {y} mm": "Coordenadas do polígono lidas -> {x} × {y} mm",
    "Translated Creality bed_temperature ({t}°C) -> OrcaSlicer hot_plate_temp.": "bed_temperature do Creality ({t}°C) convertido -> hot_plate_temp do OrcaSlicer.",
    "Translated wall_line_count ({n}) -> OrcaSlicer wall_loops.": "wall_line_count ({n}) convertido -> wall_loops do OrcaSlicer.",
    "Mapped Creality CDS auxiliary fan ({p}%) -> OrcaSlicer additional_cooling_fan_speed.": "Ventoinha auxiliar CDS do Creality ({p}%) convertida -> additional_cooling_fan_speed do OrcaSlicer.",
    "Preserved flow-temp curve {c} in preset + Filament Notes.": "Curva fluxo-temperatura {c} mantida no perfil + Observações do filamento.",
    "Mapped Creality '{a}' -> OrcaSlicer '{b}'.": "'{a}' do Creality convertido -> '{b}' do OrcaSlicer.",
    "Mapped Creality tree wall count ({n}) -> OrcaSlicer tree_support_wall_count.": "Número de paredes da árvore do Creality ({n}) convertido -> tree_support_wall_count do OrcaSlicer.",
    "Converted Creality height speed/accel table to OrcaSlicer volumetric slope smoothing.": "Tabela de velocidade/aceleração por altura do Creality convertida para a suavização de inclinação volumétrica do OrcaSlicer.",
    "No Creality Print folder auto-detected. Click 'Select Creality Print Folder' to browse manually.": "Nenhuma pasta do Creality Print encontrada. Clique em 'Escolher pasta do Creality Print' para procurar manualmente.",
    "Converted Creality Prime Tower Rib Wall -> OrcaSlicer Stabilization Cone Angle (30°).": "Parede com nervuras da torre de purga do Creality convertida -> ângulo do cone de estabilização do OrcaSlicer (30°).",
    "Scan failed: {e}": "Falha ao ler os perfis: {e}",
    "Invalid profile payload.": "Dados do perfil inválidos.",
    "Saved & Imported '{name}' -> {path} (Restart OrcaSlicer or refresh presets to see it).": "Salvo e importado '{name}' -> {path} (reinicie o OrcaSlicer ou atualize os perfis para vê-lo).",
    "Export failed: {e}": "Falha ao exportar: {e}",
    "Invalid batch payload.": "Dados do lote inválidos.",
    "Saved & Imported {n} {cat} profile(s) -> {path} (Restart OrcaSlicer to see them).": "Salvo(s) e importado(s) {n} perfil(is) de {cat} -> {path} (reinicie o OrcaSlicer para vê-los).",
    "Batch export failed: {e}": "Falha ao exportar o lote: {e}",
    # Setting groups
    "Basic Information": "Informações básicas",
    "Machine G-code": "G-code da máquina",
    "Motion Ability": "Capacidade de movimento",
    "Extruder & Retraction": "Extrusora e retração",
    "Multimaterial": "Multimaterial",
    "Filament & Temps": "Filamento e temperaturas",
    "Cooling & Exhaust": "Resfriamento e exaustão",
    "Setting Overrides": "Substituições de configuração",
    "Multimaterial & Ramming": "Multimaterial e ramming",
    "Filament G-code & Notes": "G-code e observações do filamento",
    "Quality": "Qualidade",
    "Strength": "Resistência",
    "Speed": "Velocidade",
    "Support": "Suporte",
    "Others": "Outros",
    # Machine settings
    "OrcaSlicer Preset Name": "Nome do perfil no OrcaSlicer",
    "Base Inherits Profile": "Perfil base herdado",
    "Printer Model": "Modelo da impressora",
    "Printer Variant / Nozzle": "Variante da impressora / bico",
    "Kinematics Structure (corexy / i3)": "Estrutura cinemática (corexy / i3)",
    "Technology (FFF)": "Tecnologia (FFF)",
    "G-code Flavor (klipper / marlin)": "Tipo de G-code (klipper / marlin)",
    "Bed Width X (mm)": "Largura da mesa X (mm)",
    "Bed Depth Y (mm)": "Profundidade da mesa Y (mm)",
    "Max Z Height (mm)": "Altura máxima Z (mm)",
    "Printable Area Polygon Coordinates": "Coordenadas do polígono da área de impressão",
    "Bed Exclude Area": "Área excluída da mesa",
    "Current Bed Type": "Tipo de mesa atual",
    "Bed Temperature Mode": "Modo de temperatura da mesa",
    "Custom Bed Texture Path": "Caminho da textura personalizada da mesa",
    "Custom Bed 3D Model Path": "Caminho do modelo 3D personalizado da mesa",
    "Best Object Position": "Melhor posição do objeto",
    "Preferred Orientation": "Orientação preferida",
    "Default Process Profile": "Perfil de processo padrão",
    "Default Filament Profile": "Perfil de filamento padrão",
    "Print Host URL / IP (Mainsail / Fluidd)": "URL / IP do host de impressão (Mainsail / Fluidd)",
    "Host Type (octoprint / klipper)": "Tipo de host (octoprint / klipper)",
    "Print Host Auth Type": "Tipo de autenticação do host de impressão",
    "Ignore SSL Revoke": "Ignorar revogação de SSL",
    "Use Print Host": "Usar host de impressão",
    "G-code Thumbnails (e.g. 90x90/PNG, 300x300/PNG)": "Miniaturas do G-code (ex.: 90x90/PNG, 300x300/PNG)",
    "Thumbnails Format": "Formato das miniaturas",
    "Use Firmware Retraction (G10/G11)": "Usar retração do firmware (G10/G11)",
    "Relative Extruder Distances (M83)": "Distâncias relativas da extrusora (M83)",
    "Disable M73 Progress": "Desativar progresso M73",
    "Emit Machine Limits to G-code": "Escrever os limites da máquina no G-code",
    "Silent Mode": "Modo silencioso",
    "Scan First Layer": "Escanear a primeira camada",
    "Machine Hourly Cost": "Custo por hora da máquina",
    "Global Z Offset (mm)": "Deslocamento Z global (mm)",
    "Auxiliary Part Cooling Fan": "Ventoinha auxiliar de resfriamento da peça",
    "Fan Kickstart Duration (s)": "Duração do impulso inicial da ventoinha (s)",
    "Fan Speedup Time (s)": "Tempo de aceleração da ventoinha (s)",
    "Fan Speedup on Overhangs": "Acelerar a ventoinha nas saliências",
    "Support Chamber Temp Control": "Suporta controle de temperatura da câmara",
    "Support Air Filtration": "Suporta filtragem de ar",
    "Support Multiple Bed Types": "Suporta vários tipos de mesa",
    "Adaptive Bed Mesh Margin (mm)": "Margem da malha adaptativa da mesa (mm)",
    "Bed Mesh Min (X,Y)": "Malha da mesa mínimo (X,Y)",
    "Bed Mesh Max (X,Y)": "Malha da mesa máximo (X,Y)",
    "Bed Mesh Probe Distance (X,Y)": "Distância entre pontos da malha da mesa (X,Y)",
    "Machine start G-code": "G-code inicial da máquina",
    "Machine end G-code": "G-code final da máquina",
    "Before layer change G-code": "G-code antes da troca de camada",
    "Layer change G-code (After layer change)": "G-code da troca de camada (depois da troca de camada)",
    "Time-lapse G-code": "G-code do timelapse",
    "Change filament G-code": "G-code de troca de filamento",
    "Change extrusion role G-code": "G-code de troca de tipo de extrusão",
    "Pause G-code": "G-code de pausa",
    "Printing by object G-code": "G-code de impressão por objeto",
    "Template custom G-code": "G-code personalizado do modelo",
    "Max Speed X (mm/s) [Normal, Silent]": "Velocidade máxima X (mm/s) [normal, silencioso]",
    "Max Speed Y (mm/s) [Normal, Silent]": "Velocidade máxima Y (mm/s) [normal, silencioso]",
    "Max Speed Z (mm/s) [Normal, Silent]": "Velocidade máxima Z (mm/s) [normal, silencioso]",
    "Max Speed E (mm/s) [Normal, Silent]": "Velocidade máxima E (mm/s) [normal, silencioso]",
    "Max Acceleration X (mm/s²)": "Aceleração máxima X (mm/s²)",
    "Max Acceleration Y (mm/s²)": "Aceleração máxima Y (mm/s²)",
    "Max Acceleration Z (mm/s²)": "Aceleração máxima Z (mm/s²)",
    "Max Acceleration E (mm/s²)": "Aceleração máxima E (mm/s²)",
    "Max Acceleration Extruding (mm/s²)": "Aceleração máxima extrudando (mm/s²)",
    "Max Acceleration Retracting (mm/s²)": "Aceleração máxima retraindo (mm/s²)",
    "Max Acceleration Travel (mm/s²)": "Aceleração máxima de deslocamento (mm/s²)",
    "Max Jerk X (mm/s)": "Jerk máximo X (mm/s)",
    "Max Jerk Y (mm/s)": "Jerk máximo Y (mm/s)",
    "Max Jerk Z (mm/s)": "Jerk máximo Z (mm/s)",
    "Max Jerk E (mm/s)": "Jerk máximo E (mm/s)",
    "Min Extruding Rate (mm/s)": "Velocidade mínima extrudando (mm/s)",
    "Min Travel Rate (mm/s)": "Velocidade mínima de deslocamento (mm/s)",
    "XY Step Distance": "Distância do passo XY",
    "E Step Distance": "Distância do passo E",
    "Nozzle Diameter (mm)": "Diâmetro do bico (mm)",
    "Nozzle Material / Type": "Material / tipo do bico",
    "Nozzle Height (mm)": "Altura do bico (mm)",
    "Nozzle HRC Hardness": "Dureza HRC do bico",
    "Nozzle Internal Volume (mm³)": "Volume interno do bico (mm³)",
    "Min Layer Height (mm)": "Altura mínima da camada (mm)",
    "Max Layer Height (mm)": "Altura máxima da camada (mm)",
    "Extruder Drive Type": "Tipo de tração da extrusora",
    "Extruder Swatch Color": "Cor de amostra da extrusora",
    "Extruder Offset (XxY)": "Deslocamento da extrusora (XxY)",
    "Extruder ID": "ID da extrusora",
    "Extruder Clearance Radius (mm)": "Raio livre da extrusora (mm)",
    "Clearance Height to Rod (mm)": "Altura livre até a barra (mm)",
    "Clearance Height to Lid (mm)": "Altura livre até a tampa (mm)",
    "Retraction Length (mm)": "Comprimento da retração (mm)",
    "Retraction Speed (mm/s)": "Velocidade da retração (mm/s)",
    "Deretraction Speed (mm/s)": "Velocidade de desretração (mm/s)",
    "Minimum Travel After Retraction (mm)": "Deslocamento mínimo após a retração (mm)",
    "Retract Amount Before Wipe (%)": "Quantidade retraída antes da limpeza (%)",
    "Wipe While Retracting": "Limpar enquanto retrai",
    "Wipe Distance (mm)": "Distância de limpeza (mm)",
    "Retract When Changing Layer": "Retrair ao trocar de camada",
    "Extra Length on Restart (mm)": "Comprimento extra ao reiniciar (mm)",
    "Z Hop When Retracting (mm)": "Salto em Z ao retrair (mm)",
    "Z Hop Type (Normal / Slope / Spiral)": "Tipo de salto em Z (Normal / Slope / Spiral)",
    "Z Hop Travel Slope Angle (°)": "Ângulo da rampa do salto em Z (°)",
    "Only Lift Z Above (mm)": "Só levantar Z acima de (mm)",
    "Only Lift Z Below (mm)": "Só levantar Z abaixo de (mm)",
    "Enforce Z Hop on Surfaces": "Forçar salto em Z nas superfícies",
    "Single Extruder Multi-Material (MMU)": "Multimaterial com uma extrusora (MMU)",
    "Manual Filament Change": "Troca manual de filamento",
    "Allow Filament Change": "Permitir troca de filamento",
    "Multicolor Method": "Método multicolorido",
    "Purge in Prime Tower": "Purgar na torre de purga",
    "Prime Tower Position": "Posição da torre de purga",
    "Default Flush Multiplier": "Multiplicador de purga padrão",
    "Cooling Tube Length (mm)": "Comprimento do tubo de resfriamento (mm)",
    "Cooling Tube Position (mm)": "Posição do tubo de resfriamento (mm)",
    "Filament Parking Position (mm)": "Posição de estacionamento do filamento (mm)",
    "Extra Loading Distance (mm)": "Distância extra de carregamento (mm)",
    "High Current on Filament Swap": "Corrente alta na troca de filamento",
    "Enable Filament Ramming": "Ativar ramming do filamento",
    "Filament Load Time (s)": "Tempo para carregar o filamento (s)",
    "Filament Unload Time (s)": "Tempo para descarregar o filamento (s)",
    "Tool Change Time (s)": "Tempo de troca de ferramenta (s)",
    "Retraction Length on Toolchange (mm)": "Comprimento da retração na troca de ferramenta (mm)",
    "Extra Restart on Toolchange (mm)": "Reinício extra na troca de ferramenta (mm)",
    "Long Retraction When Cut": "Retração longa ao cortar",
    "Retraction Distance When Cut (mm)": "Distância da retração ao cortar (mm)",
    "Long Retractions When Cut": "Retrações longas ao cortar",
    # Filament settings
    "Material Type (PLA / PETG / ABS / ASA / TPU)": "Tipo de material (PLA / PETG / ABS / ASA / TPU)",
    "Filament Vendor": "Fabricante do filamento",
    "Filament ID": "ID do filamento",
    "Default Color (#RRGGBB)": "Cor padrão (#RRGGBB)",
    "Price per kg": "Preço por kg",
    "Diameter (mm)": "Diâmetro (mm)",
    "Density (g/cm³)": "Densidade (g/cm³)",
    "XY Shrinkage Compensation (%)": "Compensação de encolhimento XY (%)",
    "Z Shrinkage Compensation (%)": "Compensação de encolhimento Z (%)",
    "Flow Ratio": "Taxa de fluxo",
    "Max Volumetric Speed (mm³/s)": "Velocidade volumétrica máxima (mm³/s)",
    "Enable Pressure Advance": "Ativar pressure advance",
    "Pressure Advance Value": "Valor do pressure advance",
    "Dynamic Flow-Temp Graph [[flow, temp], ...]": "Gráfico dinâmico fluxo-temperatura [[fluxo, temp], ...]",
    "Nozzle Temp First Layer (°C)": "Temperatura do bico na primeira camada (°C)",
    "Nozzle Temp Other Layers (°C)": "Temperatura do bico nas outras camadas (°C)",
    "Nozzle Temp Range Min (°C)": "Faixa de temperatura do bico, mínimo (°C)",
    "Nozzle Temp Range Max (°C)": "Faixa de temperatura do bico, máximo (°C)",
    "Smooth / High Temp Plate First Layer (°C)": "Placa lisa / alta temperatura, primeira camada (°C)",
    "Smooth / High Temp Plate Other Layers (°C)": "Placa lisa / alta temperatura, outras camadas (°C)",
    "Textured PEI Plate First Layer (°C)": "Placa PEI texturizada, primeira camada (°C)",
    "Textured PEI Plate Other Layers (°C)": "Placa PEI texturizada, outras camadas (°C)",
    "Cool / Custom Plate First Layer (°C)": "Placa fria / personalizada, primeira camada (°C)",
    "Cool / Custom Plate Other Layers (°C)": "Placa fria / personalizada, outras camadas (°C)",
    "Engineering Plate First Layer (°C)": "Placa de engenharia, primeira camada (°C)",
    "Engineering Plate Other Layers (°C)": "Placa de engenharia, outras camadas (°C)",
    "Epoxy Resin Plate First Layer (°C)": "Placa de resina epóxi, primeira camada (°C)",
    "Epoxy Resin Plate Other Layers (°C)": "Placa de resina epóxi, outras camadas (°C)",
    "Chamber Temperature (°C)": "Temperatura da câmara (°C)",
    "Softening / Vitrification Temp (°C)": "Temperatura de amolecimento / vitrificação (°C)",
    "Idle Temperature (°C)": "Temperatura em espera (°C)",
    "Soluble Material": "Material solúvel",
    "Support Material": "Material de suporte",
    "Required Nozzle HRC": "HRC do bico necessário",
    "Compatible Printers": "Impressoras compatíveis",
    "Compatible Printers Condition": "Condição de impressoras compatíveis",
    "Min Fan Speed (%)": "Velocidade mínima da ventoinha (%)",
    "Max Fan Speed (%)": "Velocidade máxima da ventoinha (%)",
    "No Cooling for First X Layers": "Sem resfriamento nas primeiras X camadas",
    "Full Fan Speed at Layer": "Ventoinha no máximo a partir da camada",
    "Min Fan Speed Layer Time Threshold (s)": "Limite de tempo da camada para a velocidade mínima da ventoinha (s)",
    "Slow Printing Down for Layer Cooling": "Imprimir mais devagar para resfriar a camada",
    "Cooling Slowdown Logic (uniform / consistent)": "Lógica de redução para resfriamento (uniform / consistent)",
    "Max Fan Speed / Slowdown Layer Time (s)": "Tempo da camada para ventoinha máxima / redução (s)",
    "Min Print Speed (mm/s)": "Velocidade mínima de impressão (mm/s)",
    "Keep Fan Always On / Reduce Stop-Start": "Manter a ventoinha sempre ligada / reduzir liga-desliga",
    "Force Cooling for Overhangs & Bridges": "Forçar resfriamento em saliências e pontes",
    "Overhang / Bridge Fan Speed (%)": "Velocidade da ventoinha em saliências / pontes (%)",
    "Overhang Fan Threshold (%)": "Limite de saliência para a ventoinha (%)",
    "Support Interface Fan Speed (%)": "Velocidade da ventoinha na interface do suporte (%)",
    "Auxiliary / CDS Part Cooling Fan Speed (%)": "Velocidade da ventoinha auxiliar / CDS de resfriamento da peça (%)",
    "Cooling Perimeter Transition Distance (mm)": "Distância de transição do resfriamento no perímetro (mm)",
    "Activate Air Filtration / Exhaust": "Ativar filtragem de ar / exaustão",
    "Exhaust Fan Speed During Print (%)": "Velocidade do exaustor durante a impressão (%)",
    "Exhaust Fan Speed Complete Print (%)": "Velocidade do exaustor ao terminar a impressão (%)",
    "Activate Active Chamber Heating": "Ativar aquecimento ativo da câmara",
    "Activate Chamber at Layer": "Ativar a câmara na camada",
    "Retraction Length Override (mm / nil)": "Substituir comprimento da retração (mm / nil)",
    "Retraction Speed Override (mm/s / nil)": "Substituir velocidade da retração (mm/s / nil)",
    "Deretraction Speed Override (mm/s / nil)": "Substituir velocidade de desretração (mm/s / nil)",
    "Min Travel After Retraction Override": "Substituir deslocamento mínimo após a retração",
    "Retract Amount Before Wipe Override": "Substituir quantidade retraída antes da limpeza",
    "Wipe While Retracting Override": "Substituir limpar enquanto retrai",
    "Wipe Distance Override (mm / nil)": "Substituir distância de limpeza (mm / nil)",
    "Retract on Layer Change Override": "Substituir retrair na troca de camada",
    "Extra Restart Length Override": "Substituir comprimento extra ao reiniciar",
    "Z Hop Override (mm / nil)": "Substituir salto em Z (mm / nil)",
    "Z Hop Type Override": "Substituir tipo de salto em Z",
    "Lift Z Above Override": "Substituir levantar Z acima de",
    "Lift Z Below Override": "Substituir levantar Z abaixo de",
    "Enforce Z Hop Override": "Substituir forçar salto em Z",
    "Minimal Purge on Wipe Tower (mm³)": "Purga mínima na torre de limpeza (mm³)",
    "Enable Multitool Ramming": "Ativar ramming com várias ferramentas",
    "Multitool Ramming Volume (mm³)": "Volume do ramming com várias ferramentas (mm³)",
    "Multitool Ramming Flow (mm³/s)": "Fluxo do ramming com várias ferramentas (mm³/s)",
    "Ramming Parameters String": "Texto dos parâmetros de ramming",
    "Loading Speed at Start (mm/s)": "Velocidade de carregamento no início (mm/s)",
    "Loading Speed (mm/s)": "Velocidade de carregamento (mm/s)",
    "Unloading Speed at Start (mm/s)": "Velocidade de descarregamento no início (mm/s)",
    "Unloading Speed (mm/s)": "Velocidade de descarregamento (mm/s)",
    "Delay After Unloading (s)": "Espera após descarregar (s)",
    "Number of Cooling Moves": "Número de movimentos de resfriamento",
    "Speed of First Cooling Move (mm/s)": "Velocidade do primeiro movimento de resfriamento (mm/s)",
    "Speed of Last Cooling Move (mm/s)": "Velocidade do último movimento de resfriamento (mm/s)",
    "Stamping Distance (mm)": "Distância de prensagem (mm)",
    "Stamping Loading Speed (mm/s)": "Velocidade de carregamento na prensagem (mm/s)",
    "Long Retractions When Cut Override": "Substituir retrações longas ao cortar",
    "Retraction Distance When Cut Override": "Substituir distância da retração ao cortar",
    "Retraction Length Toolchange Override": "Substituir comprimento da retração na troca de ferramenta",
    "Extra Restart Toolchange Override": "Substituir reinício extra na troca de ferramenta",
    "Filament start G-code": "G-code inicial do filamento",
    "Filament end G-code": "G-code final do filamento",
    "Filament Notes": "Observações do filamento",
    # Process settings
    "Layer Height (mm)": "Altura da camada (mm)",
    "First Layer Height (mm)": "Altura da primeira camada (mm)",
    "Default Line Width (mm or %)": "Largura de linha padrão (mm ou %)",
    "First Layer Line Width (mm or %)": "Largura de linha da primeira camada (mm ou %)",
    "Outer Wall Line Width (mm or %)": "Largura de linha da parede externa (mm ou %)",
    "Inner Wall Line Width (mm or %)": "Largura de linha da parede interna (mm ou %)",
    "Top Surface Line Width (mm or %)": "Largura de linha da superfície superior (mm ou %)",
    "Sparse Infill Line Width (mm or %)": "Largura de linha do preenchimento esparso (mm ou %)",
    "Internal Solid Infill Line Width (mm or %)": "Largura de linha do preenchimento sólido interno (mm ou %)",
    "Support Line Width (mm or %)": "Largura de linha do suporte (mm ou %)",
    "Automatic Extrusion Widths": "Larguras de extrusão automáticas",
    "Seam Position (aligned / back / nearest / random)": "Posição da costura (aligned / back / nearest / random)",
    "Seam Gap (% or mm)": "Folga da costura (% ou mm)",
    "Staggered Inner Seams": "Costuras internas alternadas",
    "Role-Based Wipe Speed": "Velocidade de limpeza por tipo de extrusão",
    "Wipe Speed (mm/s or %)": "Velocidade de limpeza (mm/s ou %)",
    "Wipe on Loops": "Limpar nos laços",
    "Wipe Before External Loop": "Limpar antes do laço externo",
    "Scarf Joint Seam Type (none / contour / all)": "Tipo de costura em chanfro (none / contour / all)",
    "Conditional Scarf Joint": "Costura em chanfro condicional",
    "Scarf Around Entire Wall": "Chanfro em toda a parede",
    "Scarf Inner Walls": "Chanfro nas paredes internas",
    "Scarf Start Height (% or mm)": "Altura inicial do chanfro (% ou mm)",
    "Scarf Steps": "Passos do chanfro",
    "Scarf Min Length (mm)": "Comprimento mínimo do chanfro (mm)",
    "Scarf Angle Threshold (°)": "Limite de ângulo do chanfro (°)",
    "Scarf Joint Speed (% or mm/s)": "Velocidade da costura em chanfro (% ou mm/s)",
    "Scarf Joint Flow Ratio": "Taxa de fluxo da costura em chanfro",
    "Scarf Overhang Threshold (%)": "Limite de saliência do chanfro (%)",
    "Slice Gap Closing Radius (mm)": "Raio de fechamento de folgas no fatiamento (mm)",
    "Resolution (mm)": "Resolução (mm)",
    "Arc Fitting Tolerance": "Tolerância do ajuste de arcos",
    "Arc Fitting (G2/G3)": "Ajuste de arcos (G2/G3)",
    "X-Y Hole Compensation (mm)": "Compensação de furos X-Y (mm)",
    "X-Y Contour Compensation (mm)": "Compensação de contorno X-Y (mm)",
    "Elephant Foot Compensation (mm)": "Compensação de pé de elefante (mm)",
    "Elephant Foot Layers": "Camadas do pé de elefante",
    "Precise Z Height": "Altura Z precisa",
    "Precise Outer Wall": "Parede externa precisa",
    "Slicing Mode (regular / even_odd / close_holes)": "Modo de fatiamento (regular / even_odd / close_holes)",
    "Convert Holes to Polyholes": "Converter furos em poli-furos",
    "Polyhole Threshold (mm)": "Limite dos poli-furos (mm)",
    "Twisted Polyholes": "Poli-furos torcidos",
    "Ironing Type (no ironing / top surfaces / topmost)": "Tipo de passar ferro (no ironing / top surfaces / topmost)",
    "Ironing Pattern (rectilinear / concentric / zig-zag)": "Padrão de passar ferro (rectilinear / concentric / zig-zag)",
    "Ironing Speed (mm/s)": "Velocidade de passar ferro (mm/s)",
    "Ironing Flow (%)": "Fluxo de passar ferro (%)",
    "Ironing Line Spacing (mm)": "Espaçamento das linhas de passar ferro (mm)",
    "Ironing Angle (°)": "Ângulo de passar ferro (°)",
    "Wall Generator (arachne / classic)": "Gerador de paredes (arachne / classic)",
    "Arachne Wall Transition Length (%)": "Comprimento da transição de paredes Arachne (%)",
    "Arachne Transition Filter Margin (%)": "Margem do filtro de transição Arachne (%)",
    "Arachne Transition Threshold Angle (°)": "Ângulo limite da transição Arachne (°)",
    "Arachne Transitioning Wall Count": "Número de paredes na transição Arachne",
    "Min Wall Width (%)": "Largura mínima da parede (%)",
    "First Layer Min Wall Width (%)": "Largura mínima da parede na primeira camada (%)",
    "Min Feature Size (%)": "Tamanho mínimo de detalhe (%)",
    "Wall Printing Order (inner/outer / outer/inner)": "Ordem de impressão das paredes (inner/outer / outer/inner)",
    "Wall Direction (auto / ccw / cw)": "Sentido das paredes (auto / ccw / cw)",
    "Print Infill Before Walls": "Imprimir o preenchimento antes das paredes",
    "Only One Wall on Top Surfaces": "Só uma parede nas superfícies superiores",
    "Only One Wall on First Layer": "Só uma parede na primeira camada",
    "One Wall Threshold (%)": "Limite de uma parede (%)",
    "Bridge Flow Ratio": "Taxa de fluxo da ponte",
    "Internal Bridge Flow Ratio": "Taxa de fluxo da ponte interna",
    "Bridge Density (%)": "Densidade da ponte (%)",
    "Thick Bridges": "Pontes grossas",
    "Thick Internal Bridges": "Pontes internas grossas",
    "Filter Out Small Internal Bridges": "Ignorar pontes internas pequenas",
    "Bridge Direction (°)": "Direção da ponte (°)",
    "Max Bridge Length (mm)": "Comprimento máximo da ponte (mm)",
    "Counterbore Hole Bridging": "Ponte em furos rebaixados",
    "Detect Overhang Walls": "Detectar paredes em saliência",
    "Make Overhangs Printable": "Tornar as saliências imprimíveis",
    "Printable Overhang Max Angle (°)": "Ângulo máximo de saliência imprimível (°)",
    "Printable Overhang Max Hole Area (mm²)": "Área máxima de furo na saliência imprimível (mm²)",
    "Extra Perimeters on Overhangs": "Perímetros extras nas saliências",
    "Reverse on Even / Odd Overhangs": "Inverter nas saliências pares / ímpares",
    "Reverse Internal Only": "Inverter só as internas",
    "Reverse Overhang Threshold": "Limite para inverter na saliência",
    "Wall Loops": "Número de paredes",
    "Alternate Extra Wall": "Parede extra alternada",
    "Detect Thin Walls": "Detectar paredes finas",
    "Top Shell Layers": "Camadas da casca superior",
    "Top Shell Thickness (mm)": "Espessura da casca superior (mm)",
    "Bottom Shell Layers": "Camadas da casca inferior",
    "Bottom Shell Thickness (mm)": "Espessura da casca inferior (mm)",
    "Top Surface Pattern": "Padrão da superfície superior",
    "Bottom Surface Pattern": "Padrão da superfície inferior",
    "Internal Solid Infill Pattern": "Padrão do preenchimento sólido interno",
    "Ensure Vertical Shell Thickness": "Garantir espessura da casca vertical",
    "Detect Narrow Internal Solid Infill": "Detectar preenchimento sólido interno estreito",
    "Top Surface Flow Ratio": "Taxa de fluxo da superfície superior",
    "Bottom Surface Flow Ratio": "Taxa de fluxo da superfície inferior",
    "Sparse Infill Density (%)": "Densidade do preenchimento esparso (%)",
    "Sparse Infill Pattern": "Padrão do preenchimento esparso",
    "Infill Direction (°)": "Direção do preenchimento (°)",
    "Solid Infill Direction (°)": "Direção do preenchimento sólido (°)",
    "Rotate Solid Infill Direction": "Girar a direção do preenchimento sólido",
    "Infill / Wall Overlap (%)": "Sobreposição preenchimento / parede (%)",
    "Top/Bottom Solid Infill / Wall Overlap (%)": "Sobreposição do preenchimento sólido superior/inferior com a parede (%)",
    "Maximum Length of Infill Anchor (% or mm)": "Comprimento máximo da âncora do preenchimento (% ou mm)",
    "Maximum Infill Anchor Distance (mm)": "Distância máxima da âncora do preenchimento (mm)",
    "Minimum Sparse Infill Threshold (mm²)": "Limite mínimo do preenchimento esparso (mm²)",
    "Infill Combination (Multi-Line)": "Combinação de preenchimento (várias linhas)",
    "Reduce Infill Retraction": "Reduzir retração no preenchimento",
    "Align Infill Direction to Model": "Alinhar a direção do preenchimento ao modelo",
    "Symmetric Infill Y Axis": "Preenchimento simétrico no eixo Y",
    "Filter Out Tiny Gaps": "Ignorar folgas minúsculas",
    "Apply Gap Fill": "Aplicar preenchimento de folgas",
    "Small Area Flow Compensation": "Compensação de fluxo em áreas pequenas",
    "Small Area Flow Compensation Curve": "Curva de compensação de fluxo em áreas pequenas",
    "First Layer Speed (mm/s)": "Velocidade da primeira camada (mm/s)",
    "First Layer Infill Speed (mm/s)": "Velocidade do preenchimento da primeira camada (mm/s)",
    "First Layer Travel Speed (mm/s or %)": "Velocidade de deslocamento da primeira camada (mm/s ou %)",
    "Outer Wall Speed (mm/s)": "Velocidade da parede externa (mm/s)",
    "Inner Wall Speed (mm/s)": "Velocidade da parede interna (mm/s)",
    "Small Perimeters Speed (mm/s or %)": "Velocidade de perímetros pequenos (mm/s ou %)",
    "Small Perimeters Threshold (mm)": "Limite de perímetros pequenos (mm)",
    "Sparse Infill Speed (mm/s)": "Velocidade do preenchimento esparso (mm/s)",
    "Internal Solid Infill Speed (mm/s)": "Velocidade do preenchimento sólido interno (mm/s)",
    "Top Surface Speed (mm/s)": "Velocidade da superfície superior (mm/s)",
    "Gap Infill Speed (mm/s)": "Velocidade do preenchimento de folgas (mm/s)",
    "Support Speed (mm/s)": "Velocidade do suporte (mm/s)",
    "Support Interface Speed (mm/s)": "Velocidade da interface do suporte (mm/s)",
    "Bridge Speed (mm/s)": "Velocidade da ponte (mm/s)",
    "Internal Bridge Speed (mm/s or %)": "Velocidade da ponte interna (mm/s ou %)",
    "Skirt Speed (mm/s)": "Velocidade da saia (mm/s)",
    "Travel Speed (mm/s)": "Velocidade de deslocamento (mm/s)",
    "Z Travel Speed (mm/s)": "Velocidade de deslocamento em Z (mm/s)",
    "Slow Down for Overhangs": "Desacelerar nas saliências",
    "Classic Overhang Speed Mode": "Modo clássico de velocidade em saliências",
    "Overhang Speed 10% - 25% (mm/s or %)": "Velocidade em saliência 10% - 25% (mm/s ou %)",
    "Overhang Speed 25% - 50% (mm/s or %)": "Velocidade em saliência 25% - 50% (mm/s ou %)",
    "Overhang Speed 50% - 75% (mm/s or %)": "Velocidade em saliência 50% - 75% (mm/s ou %)",
    "Overhang Speed 75% - 100% (mm/s or %)": "Velocidade em saliência 75% - 100% (mm/s ou %)",
    "Bridge / 100% Overhang Speed (mm/s)": "Velocidade em ponte / saliência de 100% (mm/s)",
    "Slow Down for First X Layers": "Desacelerar nas primeiras X camadas",
    "Slow Down for Curled Perimeters": "Desacelerar em perímetros curvados",
    "Z-Direction Outer Wall Speed Continuous": "Velocidade contínua da parede externa na direção Z",
    "Smooth Speed Discontinuity Area": "Suavizar áreas com mudança brusca de velocidade",
    "Smooth Speed Coefficient": "Coeficiente de suavização da velocidade",
    "Max Volumetric Speed Slope (mm³/s/mm)": "Inclinação máxima da velocidade volumétrica (mm³/s/mm)",
    "Max Volumetric Slope Segment (mm)": "Segmento máximo da inclinação volumétrica (mm)",
    "Normal Printing Acceleration (mm/s²)": "Aceleração normal de impressão (mm/s²)",
    "Outer Wall Acceleration (mm/s²)": "Aceleração da parede externa (mm/s²)",
    "Inner Wall Acceleration (mm/s²)": "Aceleração da parede interna (mm/s²)",
    "First Layer Acceleration (mm/s²)": "Aceleração da primeira camada (mm/s²)",
    "First Layer Travel Acceleration (mm/s²)": "Aceleração de deslocamento da primeira camada (mm/s²)",
    "Top Surface Acceleration (mm/s²)": "Aceleração da superfície superior (mm/s²)",
    "Sparse Infill Acceleration (mm/s² or %)": "Aceleração do preenchimento esparso (mm/s² ou %)",
    "Internal Solid Infill Acceleration (%)": "Aceleração do preenchimento sólido interno (%)",
    "Travel Acceleration (mm/s²)": "Aceleração de deslocamento (mm/s²)",
    "Bridge Acceleration (mm/s² or %)": "Aceleração da ponte (mm/s² ou %)",
    "Enable Accel_to_Decel (Minimum Cruise Ratio)": "Ativar Accel_to_Decel (proporção mínima de cruzeiro)",
    "Accel_to_Decel Factor (%)": "Fator Accel_to_Decel (%)",
    "Default Jerk (mm/s)": "Jerk padrão (mm/s)",
    "Outer Wall Jerk (mm/s)": "Jerk da parede externa (mm/s)",
    "Inner Wall Jerk (mm/s)": "Jerk da parede interna (mm/s)",
    "Infill Jerk (mm/s)": "Jerk do preenchimento (mm/s)",
    "Top Surface Jerk (mm/s)": "Jerk da superfície superior (mm/s)",
    "First Layer Jerk (mm/s)": "Jerk da primeira camada (mm/s)",
    "Travel Jerk (mm/s)": "Jerk de deslocamento (mm/s)",
    "Enable Support": "Ativar suporte",
    "Support Type (normal(auto) / tree(auto))": "Tipo de suporte (normal(auto) / tree(auto))",
    "Support Style (default / grid / snug / tree_slim / tree_strong / tree_hybrid)": "Estilo do suporte (default / grid / snug / tree_slim / tree_strong / tree_hybrid)",
    "Threshold Angle (°)": "Ângulo limite (°)",
    "On Build Plate Only": "Só sobre a mesa",
    "Support Critical Regions Only": "Suportar só regiões críticas",
    "Remove Small Overhangs": "Remover saliências pequenas",
    "Enforce Support for First N Layers": "Forçar suporte nas primeiras N camadas",
    "Independent Support Layer Height": "Altura de camada do suporte independente",
    "Don't Support Bridges": "Não suportar pontes",
    "First Layer Expansion / Support Expansion (mm)": "Expansão da primeira camada / do suporte (mm)",
    "Minimum Support Area (mm²)": "Área mínima de suporte (mm²)",
    "Top Z Distance (mm)": "Distância Z superior (mm)",
    "Bottom Z Distance (mm)": "Distância Z inferior (mm)",
    "Support / Object XY Distance (mm)": "Distância XY suporte / objeto (mm)",
    "Support / Object First Layer Gap (mm)": "Folga suporte / objeto na primeira camada (mm)",
    "Z / XY Priority": "Prioridade Z / XY",
    "Base Pattern": "Padrão da base",
    "Base Pattern Spacing (mm)": "Espaçamento do padrão da base (mm)",
    "Pattern Angle (°)": "Ângulo do padrão (°)",
    "Top Interface Layers": "Camadas da interface superior",
    "Bottom Interface Layers": "Camadas da interface inferior",
    "Interface Pattern": "Padrão da interface",
    "Top Interface Spacing (mm)": "Espaçamento da interface superior (mm)",
    "Bottom Interface Spacing (mm)": "Espaçamento da interface inferior (mm)",
    "Normal Support Expansion / Loop Pattern": "Expansão do suporte normal / padrão em laço",
    "Support Interface Only": "Só a interface do suporte",
    "Interface Min Area (mm²)": "Área mínima da interface (mm²)",
    "Ironing Support Interface": "Passar ferro na interface do suporte",
    "Support Ironing Pattern": "Padrão de passar ferro no suporte",
    "Support Ironing Flow (%)": "Fluxo de passar ferro no suporte (%)",
    "Support Ironing Spacing (mm)": "Espaçamento de passar ferro no suporte (mm)",
    "Tree Support Branch Angle (°)": "Ângulo dos galhos do suporte em árvore (°)",
    "Organic Branch Angle (°)": "Ângulo dos galhos orgânicos (°)",
    "Tree Support Branch Distance (mm)": "Distância dos galhos do suporte em árvore (mm)",
    "Organic Branch Distance (mm)": "Distância dos galhos orgânicos (mm)",
    "Tree Support Branch Diameter (mm)": "Diâmetro dos galhos do suporte em árvore (mm)",
    "Organic Branch Diameter (mm)": "Diâmetro dos galhos orgânicos (mm)",
    "Branch Diameter Angle (°)": "Ângulo do diâmetro dos galhos (°)",
    "Double Wall Branch Diameter (mm)": "Diâmetro dos galhos com parede dupla (mm)",
    "Tip Diameter (mm)": "Diâmetro da ponta (mm)",
    "Tree Support Top Rate (%)": "Taxa superior do suporte em árvore (%)",
    "Tree Support Wall Loops": "Paredes do suporte em árvore",
    "Adaptive Tree Layer Height": "Altura de camada adaptativa da árvore",
    "Auto Brim for Tree Support": "Borda automática para o suporte em árvore",
    "Tree Support Brim Width (mm)": "Largura da borda do suporte em árvore (mm)",
    "Raft Layers": "Camadas da jangada",
    "Raft Contact Z Distance (mm)": "Distância Z de contato da jangada (mm)",
    "Raft Expansion (mm)": "Expansão da jangada (mm)",
    "Raft First Layer Density (%)": "Densidade da primeira camada da jangada (%)",
    "Raft First Layer Expansion (mm)": "Expansão da primeira camada da jangada (mm)",
    "Enable Prime Tower": "Ativar torre de purga",
    "Prime Tower Width (mm)": "Largura da torre de purga (mm)",
    "Prime Volume (mm³)": "Volume de purga (mm³)",
    "Prime Tower Brim Width (mm)": "Largura da borda da torre de purga (mm)",
    "Max Bridging Distance on Wipe Tower (mm)": "Distância máxima de ponte na torre de limpeza (mm)",
    "Stabilization Cone Apex Angle (°)": "Ângulo do vértice do cone de estabilização (°)",
    "Extra Flow for Purge (%)": "Fluxo extra na purga (%)",
    "Line Width / Spacing on Wipe Tower (%)": "Largura de linha / espaçamento na torre de limpeza (%)",
    "Filament for Wipe Tower Perimeter": "Filamento do perímetro da torre de limpeza",
    "Max Purge Speed on Wipe Tower (mm/s)": "Velocidade máxima de purga na torre de limpeza (mm/s)",
    "No Sparse Layers (Minimize Wipe Tower)": "Sem camadas esparsas (torre de limpeza mínima)",
    "Wipe Tower Rotation Angle (°)": "Ângulo de rotação da torre de limpeza (°)",
    "Wiping Volumes Extruders Matrix": "Matriz de volumes de limpeza das extrusoras",
    "Flush into Objects' Infill": "Purgar no preenchimento dos objetos",
    "Flush into This Object": "Purgar neste objeto",
    "Flush into Objects' Support": "Purgar no suporte dos objetos",
    "Filament for Wall": "Filamento da parede",
    "Filament for Infill": "Filamento do preenchimento",
    "Filament for Solid Infill": "Filamento do preenchimento sólido",
    "Filament for Support Base": "Filamento da base do suporte",
    "Filament for Support Interface": "Filamento da interface do suporte",
    "Single Extruder MMU Priming": "Purga inicial do MMU com uma extrusora",
    "Ooze Prevention Shield": "Escudo contra escorrimento",
    "Temperature Variation / Standby Delta (°C)": "Variação de temperatura / diferença em espera (°C)",
    "Preheat Time (s)": "Tempo de pré-aquecimento (s)",
    "Preheat Steps": "Passos de pré-aquecimento",
    "Preheat Temp Delta (°C)": "Diferença de temperatura no pré-aquecimento (°C)",
    "Interface Shells": "Cascas de interface",
    "Use Beam Interlocking": "Usar travamento por vigas",
    "Interlocking Layer Count": "Número de camadas do travamento",
    "Interlocking Beam Width (mm)": "Largura da viga de travamento (mm)",
    "Interlocking Boundary Avoidance (mm)": "Distância da borda no travamento (mm)",
    "Interlocking Depth (Layers)": "Profundidade do travamento (camadas)",
    "Interlocking Direction (°)": "Direção do travamento (°)",
    "MMU Segmented Interlocking Depth (mm)": "Profundidade do travamento segmentado MMU (mm)",
    "MMU Segmented Max Width (mm)": "Largura máxima segmentada MMU (mm)",
    "Skirt Type (combined / h_skirt)": "Tipo de saia (combined / h_skirt)",
    "Skirt Loops": "Voltas da saia",
    "Skirt Distance (mm)": "Distância da saia (mm)",
    "Skirt Height (Layers)": "Altura da saia (camadas)",
    "Minimum Skirt Length (mm)": "Comprimento mínimo da saia (mm)",
    "Draft Shield (disabled / limited / enabled)": "Escudo contra correntes de ar (disabled / limited / enabled)",
    "Brim Type (auto_brim / outer_only / inner_only / no_brim / mouse_ear)": "Tipo de borda (auto_brim / outer_only / inner_only / no_brim / mouse_ear)",
    "Brim Width (mm)": "Largura da borda (mm)",
    "Brim-Object Gap (mm)": "Folga borda-objeto (mm)",
    "Brim Ears Max Angle (°)": "Ângulo máximo das orelhas da borda (°)",
    "Brim Ears Detection Length (mm)": "Comprimento de detecção das orelhas da borda (mm)",
    "Fuzzy Skin (none / external / all / allwalls)": "Pele difusa (none / external / all / allwalls)",
    "Fuzzy Skin on First Layer": "Pele difusa na primeira camada",
    "Fuzzy Skin Mode (displacement / extrusion)": "Modo da pele difusa (displacement / extrusion)",
    "Fuzzy Skin Noise Type (classic / perlin / billow / ridged / voronoi)": "Tipo de ruído da pele difusa (classic / perlin / billow / ridged / voronoi)",
    "Fuzzy Skin Thickness (mm)": "Espessura da pele difusa (mm)",
    "Fuzzy Skin Point Distance (mm)": "Distância entre pontos da pele difusa (mm)",
    "Fuzzy Skin Noise Scale": "Escala do ruído da pele difusa",
    "Fuzzy Skin Noise Octaves": "Oitavas do ruído da pele difusa",
    "Fuzzy Skin Noise Persistence": "Persistência do ruído da pele difusa",
    "Spiral Vase Mode": "Modo vaso espiral",
    "Smooth Spiral Mode": "Modo espiral suave",
    "Max XY Smoothing (%)": "Suavização XY máxima (%)",
    "Output Filename Format": "Formato do nome do arquivo de saída",
    "Exclude Objects (Klipper [exclude_object])": "Excluir objetos (Klipper [exclude_object])",
    "Label Objects": "Identificar objetos",
    "Verbose G-code Comments": "Comentários detalhados no G-code",
    "Add Line Numbers to G-code": "Adicionar números de linha ao G-code",
    "Print Sequence (by layer / by object)": "Sequência de impressão (by layer / by object)",
    "Object Print Order": "Ordem de impressão dos objetos",
    "Timelapse Type (0 Traditional / 1 Smooth / -1 Off)": "Tipo de timelapse (0 tradicional / 1 suave / -1 desligado)",
    "Avoid Crossing Walls": "Evitar cruzar paredes",
    "Max Detour Length (mm or %)": "Comprimento máximo do desvio (mm ou %)",
    "Global Print Flow Ratio": "Taxa de fluxo global de impressão",
}
# Whole paragraphs with links or code inside, for page elements marked data-i18n="key".
PT_HTML = {
}


# ------------------------------------------------------------------
# Native Win32 Folder Picker (No tkinter dependency required)
# ------------------------------------------------------------------

def browse_for_folder_native(title: str = "Select Creality Print Folder") -> str:
    """Open native Windows folder browser via ctypes (no tkinter required)."""
    if platform.system() != "Windows":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        BIF_RETURNONLYFSDIRS = 0x00000001
        BIF_EDITBOX = 0x00000010
        BIF_NEWDIALOGSTYLE = 0x00000040

        class BROWSEINFOW(ctypes.Structure):
            _fields_ = [
                ("hwndOwner", wintypes.HWND),
                ("pidlRoot", ctypes.c_void_p),
                ("pszDisplayName", wintypes.LPWSTR),
                ("lpszTitle", wintypes.LPCWSTR),
                ("ulFlags", wintypes.UINT),
                ("lpfn", ctypes.c_void_p),
                ("lParam", ctypes.LPARAM),
                ("iImage", ctypes.c_int),
            ]

        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        user32 = ctypes.windll.user32
        ole32.CoInitialize(None)

        shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
        shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
        shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
        shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoTaskMemFree.restype = None

        display_buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        bi = BROWSEINFOW()
        bi.hwndOwner = user32.GetActiveWindow()
        bi.pidlRoot = None
        bi.pszDisplayName = ctypes.cast(display_buf, wintypes.LPWSTR)
        bi.lpszTitle = title
        bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_EDITBOX
        bi.lpfn = None
        bi.lParam = 0
        bi.iImage = 0

        pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
        if not pidl:
            return ""
        path_buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        ok = shell32.SHGetPathFromIDListW(pidl, path_buf)
        ole32.CoTaskMemFree(pidl)
        return path_buf.value if ok else ""
    except Exception:
        return ""


# ------------------------------------------------------------------
# Path Discovery & Exact Audit Target Collection
# ------------------------------------------------------------------

def get_creality_print_root_candidates() -> list[str]:
    sys_name = platform.system()
    candidates: list[str] = []
    if sys_name == "Windows":
        appdata = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        candidates.append(os.path.join(appdata, "Creality", "Creality Print"))
        candidates.append(os.path.join(appdata, "Creality", "CrealityPrint"))
    elif sys_name == "Darwin":
        app_sup = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
        candidates.append(os.path.join(app_sup, "Creality", "Creality Print"))
        candidates.append(os.path.join(app_sup, "CrealityPrint"))
    else:
        cfg_dir = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        candidates.append(os.path.join(cfg_dir, "Creality", "Creality Print"))
        candidates.append(os.path.join(cfg_dir, "CrealityPrint"))
    return candidates


def get_orcaslicer_user_base() -> str:
    sys_name = platform.system()
    if sys_name == "Windows":
        appdata = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        return os.path.join(appdata, "OrcaSlicer", "user")
    if sys_name == "Darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "OrcaSlicer", "user")
    cfg_dir = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(cfg_dir, "OrcaSlicer", "user")


def get_orcaslicer_user_dir() -> str:
    orca_base = get_orcaslicer_user_base()
    if os.path.isdir(orca_base):
        try:
            entries = os.listdir(orca_base)
        except OSError:
            entries = []
        uid_dirs = []
        for name in entries:
            if name == "default" or name.startswith("."):
                continue
            full = os.path.join(orca_base, name)
            if os.path.isdir(full):
                try:
                    mtime = os.path.getmtime(full)
                except OSError:
                    mtime = 0.0
                uid_dirs.append((mtime, full))
        if uid_dirs:
            uid_dirs.sort(key=lambda x: x[0], reverse=True)
            return uid_dirs[0][1]
        default_dir = os.path.join(orca_base, "default")
        if os.path.isdir(default_dir):
            return default_dir
    return os.path.join(orca_base, "default")


def _version_sort_key(name: str) -> tuple:
    parts = [int(p) if p.isdigit() else 0 for p in re.findall(r"\d+", name)]
    return tuple(parts) if parts else (0,)


def auto_detect_creality_source() -> dict:
    candidates = get_creality_print_root_candidates()
    for root in candidates:
        if not os.path.isdir(root):
            continue
        try:
            root_entries = os.listdir(root)
        except OSError:
            continue
        version_dirs = []
        for name in root_entries:
            full_v = os.path.join(root, name)
            if os.path.isdir(full_v) and re.match(r"^\d+(\.\d+)*", name):
                version_dirs.append((name, full_v))
        version_dirs.sort(key=lambda x: _version_sort_key(x[0]), reverse=True)
        search_bases = version_dirs if version_dirs else [("auto", root)]

        for vname, vdir in search_bases:
            user_root = os.path.join(vdir, "user")
            if os.path.isdir(user_root):
                try:
                    u_entries = os.listdir(user_root)
                except OSError:
                    u_entries = []
                uid_dirs = []
                for uname in u_entries:
                    if uname.startswith("."):
                        continue
                    udir = os.path.join(user_root, uname)
                    if os.path.isdir(udir):
                        try:
                            mtime = os.path.getmtime(udir)
                        except OSError:
                            mtime = 0.0
                        uid_dirs.append((0 if uname == "default" else 1, mtime, uname, udir))
                uid_dirs.sort(key=lambda x: (x[0], x[1]), reverse=True)
                for _, _, uname, udir in uid_dirs:
                    if any(os.path.isdir(os.path.join(udir, cat)) for cat in ("machine", "filament", "process")):
                        return {
                            "found": True,
                            "root": root,
                            "version": vname,
                            "uid": uname,
                            "source_dir": udir,
                        }
            if any(os.path.isdir(os.path.join(vdir, cat)) for cat in ("machine", "filament", "process")):
                return {
                    "found": True,
                    "root": root,
                    "version": vname,
                    "uid": "default",
                    "source_dir": vdir,
                }

    return {
        "found": False,
        "root": candidates[0],
        "version": "",
        "uid": "",
        "source_dir": "",
    }


def resolve_user_chosen_source(chosen_path: str) -> str:
    p = os.path.normpath(os.path.expanduser(chosen_path.strip()))
    if not os.path.isdir(p):
        raise FileNotFoundError(f"Directory does not exist: {p}")

    if any(os.path.isdir(os.path.join(p, cat)) for cat in ("machine", "filament", "process")):
        return p

    user_sub = os.path.join(p, "user")
    if os.path.isdir(user_sub):
        try:
            u_entries = os.listdir(user_sub)
        except OSError:
            u_entries = []
        uid_dirs = []
        for uname in u_entries:
            udir = os.path.join(user_sub, uname)
            if os.path.isdir(udir):
                try:
                    mtime = os.path.getmtime(udir)
                except OSError:
                    mtime = 0.0
                uid_dirs.append((0 if uname == "default" else 1, mtime, udir))
        uid_dirs.sort(key=lambda x: (x[0], x[1]), reverse=True)
        for _, _, udir in uid_dirs:
            if any(os.path.isdir(os.path.join(udir, cat)) for cat in ("machine", "filament", "process")):
                return udir

    try:
        p_entries = os.listdir(p)
    except OSError:
        p_entries = []
    version_dirs = []
    for name in p_entries:
        full_v = os.path.join(p, name)
        if os.path.isdir(full_v) and re.match(r"^\d+(\.\d+)*", name):
            version_dirs.append((name, full_v))
    version_dirs.sort(key=lambda x: _version_sort_key(x[0]), reverse=True)
    for _, vdir in version_dirs:
        v_user = os.path.join(vdir, "user")
        if os.path.isdir(v_user):
            try:
                vu_entries = os.listdir(v_user)
            except OSError:
                vu_entries = []
            uid_dirs = []
            for uname in vu_entries:
                udir = os.path.join(v_user, uname)
                if os.path.isdir(udir):
                    try:
                        mtime = os.path.getmtime(udir)
                    except OSError:
                        mtime = 0.0
                    uid_dirs.append((0 if uname == "default" else 1, mtime, udir))
            uid_dirs.sort(key=lambda x: (x[0], x[1]), reverse=True)
            for _, _, udir in uid_dirs:
                if any(os.path.isdir(os.path.join(udir, cat)) for cat in ("machine", "filament", "process")):
                    return udir
        if any(os.path.isdir(os.path.join(vdir, cat)) for cat in ("machine", "filament", "process")):
            return vdir

    return p


def creality_root_fs_targets() -> list[str]:
    """What the plugin declares when it loads: each Creality Print folder that exists
    plus "<folder>\\*". Orca treats "<folder>\\*" as the folder, every sub-folder at
    any depth and every file in them (tested in Orca 2.5 for Local Model Library), so
    the approval is a couple of lines however many profiles there are, and nothing is
    listed or read before the user says yes."""
    targets: list[str] = []
    for root in get_creality_print_root_candidates():
        if os.path.isdir(root):
            norm = os.path.normpath(root).rstrip("\\/")
            for t in (norm, norm + os.sep + "*"):
                if t not in targets:
                    targets.append(t)
    return targets


def _read_text_file(file_path: str) -> str:
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def _read_info_file(info_path: str) -> dict:
    if not os.path.isfile(info_path):
        return {}
    try:
        raw = _read_text_file(info_path).strip()
    except OSError:
        return {}
    if not raw:
        return {}
    if raw.startswith("{"):
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else {}
        except Exception:
            pass
    out = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _first_scalar(val, default=""):
    if val is None:
        return default
    if isinstance(val, list):
        return str(val[0]).strip() if val else default
    return str(val).strip()


def _flatten_for_ui(val) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        if len(val) == 0:
            return ""
        if len(val) == 1:
            return str(val[0])
        return ", ".join(str(x) for x in val)
    if isinstance(val, (dict, bool)):
        return json.dumps(val)
    return str(val)


def _to_float(val, default: float = 0.0) -> float:
    s = _first_scalar(val, "")
    if not s:
        return default
    s = s.replace("%", "").replace("mm/s", "").replace("mm", "").strip()
    try:
        return float(s)
    except ValueError:
        return default


def _translate_gcode_placeholders(gcode: str, field_name: str = "G-code") -> tuple[str, list[str]]:
    if not gcode:
        return "", []
    notes = []
    replacements = {
        "{material_print_temperature_layer_0}": "[nozzle_temperature_initial_layer]",
        "{material_print_temperature}": "[nozzle_temperature]",
        "{material_bed_temperature_layer_0}": "[bed_temperature_initial_layer_single]",
        "{material_bed_temperature}": "[bed_temperature]",
        "{nozzle_temperature_initial_layer}": "[nozzle_temperature_initial_layer]",
        "{bed_temperature_initial_layer_single}": "[bed_temperature_initial_layer_single]",
        "{initial_extruder_nr}": "[initial_extruder]",
    }
    updated = gcode
    for src_tok, dst_tok in replacements.items():
        if src_tok in updated and src_tok != dst_tok:
            updated = updated.replace(src_tok, dst_tok)
            notes.append(f"{field_name}: token {src_tok} -> {dst_tok}")
    return updated, notes


_PROPRIETARY_PREFIXES = (
    "cx_", "cfs_", "cloud_", "fluidd_", "iot_",
    "laser_", "cnc_", "camera_timelapse_", "smart_box_", "zaa_",
    "dithering_", "mixed_color_", "mixed_filament_", "msao_",
)

_PROPRIETARY_KEYS = {
    "sync_info", "setting_id", "base_id", "updated_time",
    "printer_tech", "model_id", "creality_print_version", "thumbnail_size",
    "pellet_modded_printer", "pellet_flow_coefficient", "belt_z_offset",
    "machine_is_belt", "machine_ptc_exist", "machine_led_light_exist",
    "mcu_pool_total", "nozzle_pool_total",
    "pathological_segment_protection_enable", "machine_platform_motion_enable",
    "ai_infill", "ignore_inner_color",
    "infill_lock_depth", "infill_overhang_angle", "infill_rotate_step",
    "infill_shift_step", "lateral_lattice_angle_1", "lateral_lattice_angle_2",
    "interior_coefficient", "surface_coefficient",
    "filament_adhesiveness_category", "support_filament_nozzle_mapping",
}

_ALL_MACHINE_GCODE_KEYS = (
    "machine_start_gcode",
    "machine_end_gcode",
    "before_layer_change_gcode",
    "layer_change_gcode",
    "time_lapse_gcode",
    "change_filament_gcode",
    "change_extrusion_role_gcode",
    "machine_pause_gcode",
    "printing_by_object_gcode",
    "template_custom_gcode",
)

_ALL_FILAMENT_GCODE_KEYS = (
    "filament_start_gcode",
    "filament_end_gcode",
    "filament_notes",
)


def _is_proprietary_key(key: str) -> bool:
    lk = key.lower()
    return lk in _PROPRIETARY_KEYS or any(lk.startswith(pref) for pref in _PROPRIETARY_PREFIXES)


def _is_active_value(val) -> bool:
    s = _first_scalar(val, "").lower()
    return s not in ("", "0", "0.0", "0%", "false", "none", "nil", "disabled", "[]")


def _convert_creality_special_keys(raw: dict, values: dict, origins: dict, category: str) -> list[dict]:
    report: list[dict] = []

    if category == "Machine":
        c_flush = _to_float(raw.get("creality_flush_time") or raw.get("flush_box_need_clean_length"), 0.0)
        if c_flush > 0 and not values.get("default_flush_multiplier"):
            mult = round(max(0.5, min(3.0, c_flush / 70.0)), 2)
            values["default_flush_multiplier"] = str(mult)
            origins["default_flush_multiplier"] = "orca"
            report.append({
                "category": "Machine",
                "field": "flush_box_need_clean_length -> default_flush_multiplier",
                "status": "Converted -> Orca",
                "detail": f"Converted Creality flush length ({c_flush:g} mm) -> OrcaSlicer flush multiplier ({mult}).",
            })

    elif category == "Filament":
        cds_spd = _to_float(raw.get("cool_special_cds_fan_speed"), 0.0)
        cds_en = _is_active_value(raw.get("enable_special_area_additional_cooling_fan"))
        if (cds_spd > 0 or cds_en) and _to_float(values.get("additional_cooling_fan_speed"), 0.0) <= 0:
            target_aux = int(cds_spd if cds_spd > 0 else 70)
            values["additional_cooling_fan_speed"] = str(target_aux)
            origins["additional_cooling_fan_speed"] = "orca"
            report.append({
                "category": "Filament",
                "field": "cool_special_cds_fan_speed -> additional_cooling_fan_speed",
                "status": "Converted -> Orca",
                "detail": f"Mapped Creality CDS auxiliary fan ({target_aux}%) -> OrcaSlicer additional_cooling_fan_speed.",
            })

        cust_bed = _to_float(raw.get("customized_plate_temp"), 0.0)
        if cust_bed > 0 and not values.get("cool_plate_temp"):
            values["cool_plate_temp"] = str(int(cust_bed))
            origins["cool_plate_temp"] = "orca"
        cust_bed_init = _to_float(raw.get("customized_plate_temp_initial_layer"), 0.0)
        if cust_bed_init > 0 and not values.get("cool_plate_temp_initial_layer"):
            values["cool_plate_temp_initial_layer"] = str(int(cust_bed_init))
            origins["cool_plate_temp_initial_layer"] = "orca"

        flow_graph = raw.get("material_flow_temp_graph")
        if flow_graph:
            graph_str = _flatten_for_ui(flow_graph)
            values["material_flow_temp_graph"] = graph_str
            origins["material_flow_temp_graph"] = "creality"
            existing_notes = str(values.get("filament_notes") or "").strip()
            if existing_notes == '""':  # Creality Print's empty note
                existing_notes = ""
            tag = f"[Creality Flow-Temp Graph: {graph_str}]"
            if tag not in existing_notes:
                values["filament_notes"] = (existing_notes + "\n" + tag).strip() if existing_notes else tag
                origins["filament_notes"] = "orca"
            report.append({
                "category": "Filament",
                "field": "material_flow_temp_graph -> filament_notes",
                "status": "Converted -> Orca",
                "detail": f"Preserved flow-temp curve {graph_str} in preset + Filament Notes.",
            })

    elif category == "Process":
        pat = str(values.get("sparse_infill_pattern") or "").lower()
        cell_pat = _first_scalar(raw.get("cell_type") or raw.get("locked_skeleton_infill_pattern"), "")
        if cell_pat and (not pat or "tpms" in pat or "skeleton" in pat):
            mapped_pat = "gyroid" if "gyroid" in cell_pat.lower() else ("grid" if "zig" in cell_pat.lower() else "gyroid")
            values["sparse_infill_pattern"] = mapped_pat
            origins["sparse_infill_pattern"] = "orca"
            report.append({
                "category": "Process",
                "field": "cell_type / skeleton -> sparse_infill_pattern",
                "status": "Converted -> Orca",
                "detail": f"Mapped Creality '{cell_pat}' -> OrcaSlicer '{mapped_pat}'.",
            })

        tw_tree = _to_float(raw.get("tree_support_wall_count_tree"), 0.0)
        if tw_tree > 0 and _to_float(values.get("tree_support_wall_count"), 0.0) <= 0:
            values["tree_support_wall_count"] = str(int(tw_tree))
            origins["tree_support_wall_count"] = "orca"
            report.append({
                "category": "Process",
                "field": "tree_support_wall_count_tree -> tree_support_wall_count",
                "status": "Converted -> Orca",
                "detail": f"Mapped Creality tree wall count ({int(tw_tree)}) -> OrcaSlicer tree_support_wall_count.",
            })

        if (_is_active_value(raw.get("prime_tower_rib_wall")) or _is_active_value(raw.get("prime_tower_enable_framework"))):
            if _to_float(values.get("wipe_tower_cone_angle"), 0.0) <= 0:
                values["wipe_tower_cone_angle"] = "30"
                origins["wipe_tower_cone_angle"] = "orca"
                report.append({
                    "category": "Process",
                    "field": "prime_tower_rib_wall -> wipe_tower_cone_angle",
                    "status": "Converted -> Orca",
                    "detail": "Converted Creality Prime Tower Rib Wall -> OrcaSlicer Stabilization Cone Angle (30°).",
                })

        if _is_active_value(raw.get("embedding_wall_into_infill")) and not values.get("infill_wall_overlap"):
            values["infill_wall_overlap"] = "20%"
            origins["infill_wall_overlap"] = "orca"

        if _is_active_value(raw.get("fill_multiline")) and not values.get("infill_combination"):
            values["infill_combination"] = "1"
            origins["infill_combination"] = "orca"

        if _is_active_value(raw.get("speed_limit_to_height_enable")) or _is_active_value(raw.get("acceleration_limit_mess_enable")):
            values["max_volumetric_extrusion_rate_slope"] = values.get("max_volumetric_extrusion_rate_slope") or "2"
            origins["max_volumetric_extrusion_rate_slope"] = "orca"
            report.append({
                "category": "Process",
                "field": "speed_limit_to_height -> max_volumetric_extrusion_rate_slope",
                "status": "Converted -> Orca",
                "detail": "Converted Creality height speed/accel table to OrcaSlicer volumetric slope smoothing.",
            })

    for k, v in raw.items():
        if _is_proprietary_key(k) and _is_active_value(v):
            if k in ("base_id", "sync_info", "setting_id", "updated_time"):
                continue
            report.append({
                "category": category,
                "field": k,
                "status": "Stripped (Creality Hardware)",
                "detail": f"Active Creality hardware flag ({_flatten_for_ui(v)[:40]}) omitted.",
            })

    return report


def _build_values_meta_origins(raw: dict, inherited_raw: dict | None = None) -> tuple[dict, dict, dict]:
    values: dict[str, str] = {}
    meta: dict[str, dict] = {}
    origins: dict[str, str] = {}

    if inherited_raw:
        for k, v in inherited_raw.items():
            if _is_proprietary_key(k) or k in ("type", "version", "name", "inherits"):
                continue
            meta[k] = {"is_list": isinstance(v, list), "len": len(v) if isinstance(v, list) else 1}
            values[k] = _flatten_for_ui(v)
            origins[k] = "orca"

    for k, v in raw.items():
        if _is_proprietary_key(k) or k in ("type", "version"):
            continue
        meta[k] = {"is_list": isinstance(v, list), "len": len(v) if isinstance(v, list) else 1}
        values[k] = _flatten_for_ui(v)
        origins[k] = "creality"

    return values, meta, origins


def translate_machine_profile(raw: dict, info: dict, fallback_name: str, base_raw: dict | None = None) -> tuple[dict, list[dict]]:
    report: list[dict] = []
    values, meta, origins = _build_values_meta_origins(raw, base_raw)
    name = str(raw.get("name") or info.get("name") or fallback_name).strip()
    values["name"] = name
    origins["name"] = "creality"
    values["inherits"] = str(raw.get("inherits") or "")
    origins["inherits"] = "creality" if raw.get("inherits") else "orca"

    merged_src = {**(base_raw or {}), **raw}

    bed_x, bed_y = 220.0, 220.0
    pa = merged_src.get("printable_area")
    if isinstance(pa, list) and len(pa) >= 3:
        xs, ys = [], []
        for pt in pa:
            if isinstance(pt, str) and "x" in pt:
                px, py = pt.lower().split("x", 1)
                xs.append(_to_float(px, 0.0))
                ys.append(_to_float(py, 0.0))
        if xs and ys:
            bed_x = max(xs) - min(xs)
            bed_y = max(ys) - min(ys)
            report.append({
                "category": "Machine",
                "field": "printable_area",
                "status": "Converted -> Orca",
                "detail": f"Parsed polygon coordinates -> {bed_x:g} × {bed_y:g} mm",
            })
    elif merged_src.get("machine_width") or merged_src.get("machine_depth"):
        bed_x = _to_float(merged_src.get("machine_width"), 220.0)
        bed_y = _to_float(merged_src.get("machine_depth"), 220.0)

    values["bed_x"] = f"{bed_x:g}"
    origins["bed_x"] = "orca"
    values["bed_y"] = f"{bed_y:g}"
    origins["bed_y"] = "orca"
    if "printable_area" not in values:
        values["printable_area"] = f"0x0, {bed_x:g}x0, {bed_x:g}x{bed_y:g}, 0x{bed_y:g}"
        meta["printable_area"] = {"is_list": True, "len": 4}
        origins["printable_area"] = "orca"

    bed_z = _to_float(merged_src.get("printable_height") or merged_src.get("machine_height"), 250.0)
    if "printable_height" not in values:
        origins["printable_height"] = "orca"
    values["printable_height"] = f"{bed_z:g}"

    for k_def, v_def, is_lst in (
        ("nozzle_diameter", "0.4", True),
        ("retraction_length", "0.8", True),
        ("retraction_speed", "40", True),
        ("z_hop", "0.4", True),
        ("gcode_flavor", "klipper", False),
    ):
        if k_def not in values or not values[k_def]:
            values[k_def] = v_def
            meta.setdefault(k_def, {"is_list": is_lst, "len": 1})
            origins[k_def] = "orca"

    if not values.get("machine_start_gcode") and merged_src.get("start_gcode"):
        values["machine_start_gcode"] = _flatten_for_ui(merged_src.get("start_gcode"))
        origins["machine_start_gcode"] = "creality"
    if not values.get("machine_end_gcode") and merged_src.get("end_gcode"):
        values["machine_end_gcode"] = _flatten_for_ui(merged_src.get("end_gcode"))
        origins["machine_end_gcode"] = "creality"

    for gk in _ALL_MACHINE_GCODE_KEYS:
        raw_g = values.get(gk, "")
        conv_g, notes = _translate_gcode_placeholders(raw_g, gk)
        values[gk] = conv_g
        if notes:
            origins[gk] = "orca"
            for note in notes:
                report.append({"category": "Machine", "field": gk, "status": "Converted -> Orca", "detail": note})
        else:
            origins.setdefault(gk, "creality" if raw_g else "orca")

    report.extend(_convert_creality_special_keys(merged_src, values, origins, "Machine"))
    return {
        "id": name,
        "name": name,
        "inherits": values["inherits"],
        "values": values,
        "meta": meta,
        "origins": origins,
    }, report


def translate_filament_profile(raw: dict, info: dict, fallback_name: str, base_raw: dict | None = None) -> tuple[dict, list[dict]]:
    report: list[dict] = []
    values, meta, origins = _build_values_meta_origins(raw, base_raw)
    name = str(raw.get("name") or info.get("name") or fallback_name).strip()
    values["name"] = name
    origins["name"] = "creality"
    values["inherits"] = str(raw.get("inherits") or "")
    origins["inherits"] = "creality" if raw.get("inherits") else "orca"

    merged_src = {**(base_raw or {}), **raw}

    if not values.get("filament_type"):
        values["filament_type"] = _first_scalar(merged_src.get("material_type"), "PLA")
        meta["filament_type"] = {"is_list": True, "len": 1}
        origins["filament_type"] = "orca"

    if not values.get("nozzle_temperature"):
        values["nozzle_temperature"] = str(int(_to_float(merged_src.get("default_print_temp"), 210)))
        meta["nozzle_temperature"] = {"is_list": True, "len": 1}
        origins["nozzle_temperature"] = "orca"
    if not values.get("nozzle_temperature_initial_layer"):
        values["nozzle_temperature_initial_layer"] = str(
            int(_to_float(merged_src.get("first_layer_temperature"), _to_float(values["nozzle_temperature"], 210)))
        )
        meta["nozzle_temperature_initial_layer"] = {"is_list": True, "len": 1}
        origins["nozzle_temperature_initial_layer"] = "orca"

    if not values.get("hot_plate_temp"):
        bed_t = int(_to_float(merged_src.get("bed_temperature") or merged_src.get("textured_plate_temp"), 60))
        values["hot_plate_temp"] = str(bed_t)
        meta["hot_plate_temp"] = {"is_list": True, "len": 1}
        origins["hot_plate_temp"] = "orca"
        if merged_src.get("bed_temperature"):
            report.append({
                "category": "Filament",
                "field": "bed_temperature -> hot_plate_temp",
                "status": "Converted -> Orca",
                "detail": f"Translated Creality bed_temperature ({bed_t}°C) -> OrcaSlicer hot_plate_temp.",
            })
    if not values.get("hot_plate_temp_initial_layer"):
        values["hot_plate_temp_initial_layer"] = str(
            int(_to_float(merged_src.get("first_layer_bed_temperature"), _to_float(values["hot_plate_temp"], 60)))
        )
        meta["hot_plate_temp_initial_layer"] = {"is_list": True, "len": 1}
        origins["hot_plate_temp_initial_layer"] = "orca"

    flow_ratio = _to_float(merged_src.get("filament_flow_ratio") or merged_src.get("extrusion_multiplier"), 0.98)
    if flow_ratio > 5.0:
        old_val = flow_ratio
        flow_ratio = round(flow_ratio / 100.0, 4)
        origins["filament_flow_ratio"] = "orca"
        report.append({
            "category": "Filament",
            "field": "filament_flow_ratio",
            "status": "Converted -> Orca",
            "detail": f"Normalized percentage {old_val:g}% -> {flow_ratio}",
        })
    values["filament_flow_ratio"] = str(flow_ratio)
    meta["filament_flow_ratio"] = {"is_list": True, "len": 1}
    origins.setdefault("filament_flow_ratio", "creality" if "filament_flow_ratio" in raw else "orca")

    max_vol = _to_float(merged_src.get("filament_max_volumetric_speed"), 0.0)
    if max_vol <= 0.0:
        est_speed = _to_float(merged_src.get("default_print_speed") or merged_src.get("outer_wall_speed"), 150.0)
        max_vol = round(max(8.0, min(30.0, est_speed * 0.2 * 0.42)), 1)
        origins["filament_max_volumetric_speed"] = "orca"
        report.append({
            "category": "Filament",
            "field": "filament_max_volumetric_speed",
            "status": "Converted -> Orca",
            "detail": f"Estimated {max_vol} mm³/s from baseline speed.",
        })
    values["filament_max_volumetric_speed"] = str(max_vol)
    meta["filament_max_volumetric_speed"] = {"is_list": True, "len": 1}
    origins.setdefault("filament_max_volumetric_speed", "creality" if "filament_max_volumetric_speed" in raw else "orca")

    for k_def, v_def in (
        ("filament_diameter", "1.75"),
        ("filament_density", "1.24"),
        ("fan_min_speed", str(int(_to_float(merged_src.get("min_fan_speed"), 60)))),
        ("fan_max_speed", str(int(_to_float(merged_src.get("max_fan_speed"), 100)))),
        ("enable_pressure_advance", _first_scalar(merged_src.get("enable_pressure_advance"), "0")),
        ("pressure_advance", str(_to_float(merged_src.get("pressure_advance"), 0.02))),
    ):
        if k_def not in values or values[k_def] == "":
            values[k_def] = v_def
            meta.setdefault(k_def, {"is_list": True, "len": 1})
            origins[k_def] = "orca"

    for gk in _ALL_FILAMENT_GCODE_KEYS:
        raw_g = values.get(gk, "")
        conv_g, notes = _translate_gcode_placeholders(raw_g, gk)
        values[gk] = conv_g
        meta.setdefault(gk, {"is_list": True, "len": 1})
        if notes:
            origins[gk] = "orca"
            for note in notes:
                report.append({"category": "Filament", "field": gk, "status": "Converted -> Orca", "detail": note})
        else:
            origins.setdefault(gk, "creality" if raw_g.strip() else "orca")

    report.extend(_convert_creality_special_keys(merged_src, values, origins, "Filament"))

    # Save it standalone: Orca skips a filament whose parent preset it doesn't have, and Creality
    # Print's parent and printer names don't exist in Orca. Every value is already filled in above.
    cp_parent = values.get("inherits", "")
    values["inherits"] = ""
    origins["inherits"] = "orca"
    for k in ("compatible_printers", "compatible_printers_condition", "compatible_prints",
              "compatible_prints_condition", "instantiation", "setting_id", "base_id"):
        values.pop(k, None)
        meta.pop(k, None)
        origins.pop(k, None)
    if cp_parent:
        report.append({
            "category": "Filament",
            "field": "inherits",
            "status": "Converted -> Orca",
            "detail": (f"Saved as a standalone filament with all of '{cp_parent}' filled in, because OrcaSlicer "
                       "doesn't have Creality Print's presets and skips filaments whose parent is missing."
                       + ("" if base_raw else " (Parent profile not found in Creality Print's system folder: "
                                              "only your own changes are included.)")),
        })
    return {
        "id": name,
        "name": name,
        "inherits": values["inherits"],
        "values": values,
        "meta": meta,
        "origins": origins,
    }, report


def translate_process_profile(raw: dict, info: dict, fallback_name: str, base_raw: dict | None = None) -> tuple[dict, list[dict]]:
    report: list[dict] = []
    values, meta, origins = _build_values_meta_origins(raw, base_raw)
    name = str(raw.get("name") or info.get("name") or fallback_name).strip()
    values["name"] = name
    origins["name"] = "creality"
    values["inherits"] = str(raw.get("inherits") or "")
    origins["inherits"] = "creality" if raw.get("inherits") else "orca"

    merged_src = {**(base_raw or {}), **raw}

    if "layer_height" not in values or not values["layer_height"]:
        values["layer_height"] = str(_to_float(merged_src.get("layer_height"), 0.20))
        origins["layer_height"] = "orca"
    if "initial_layer_print_height" not in values or not values["initial_layer_print_height"]:
        values["initial_layer_print_height"] = str(
            _to_float(merged_src.get("first_layer_height"), _to_float(values["layer_height"], 0.20))
        )
        origins["initial_layer_print_height"] = "orca"
    if not values.get("wall_loops"):
        walls = int(_to_float(merged_src.get("wall_line_count") or merged_src.get("perimeters"), 3))
        values["wall_loops"] = str(walls)
        origins["wall_loops"] = "orca"
        if merged_src.get("wall_line_count"):
            report.append({
                "category": "Process",
                "field": "wall_line_count -> wall_loops",
                "status": "Converted -> Orca",
                "detail": f"Translated wall_line_count ({walls}) -> OrcaSlicer wall_loops.",
            })
    if not values.get("sparse_infill_density"):
        den = int(_to_float(merged_src.get("infill_sparse_density") or merged_src.get("fill_density"), 15))
        values["sparse_infill_density"] = f"{den}%"
        origins["sparse_infill_density"] = "orca"

    for k_def, v_def in (
        ("top_shell_layers", str(int(_to_float(merged_src.get("top_layers"), 4)))),
        ("bottom_shell_layers", str(int(_to_float(merged_src.get("bottom_layers"), 3)))),
        ("sparse_infill_pattern", _first_scalar(merged_src.get("fill_pattern"), "gyroid")),
        ("outer_wall_speed", str(int(_to_float(merged_src.get("external_perimeter_speed"), 120)))),
        ("inner_wall_speed", str(int(_to_float(merged_src.get("perimeter_speed"), 200)))),
        ("sparse_infill_speed", str(int(_to_float(merged_src.get("infill_speed"), 250)))),
        ("travel_speed", str(int(_to_float(merged_src.get("travel_speed"), 400)))),
        ("enable_support", _first_scalar(merged_src.get("support_enable"), "0")),
        ("support_type", "tree(auto)"),
        ("brim_type", _first_scalar(merged_src.get("adhesion_type"), "auto_brim")),
    ):
        if k_def not in values or values[k_def] == "":
            values[k_def] = v_def
            origins[k_def] = "orca"

    report.extend(_convert_creality_special_keys(merged_src, values, origins, "Process"))
    return {
        "id": name,
        "name": name,
        "inherits": values["inherits"],
        "values": values,
        "meta": meta,
        "origins": origins,
    }, report


def _norm_profile_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def _creality_system_index(source_dir: str, cat: str) -> dict[str, dict]:
    """Creality Print's system profiles for one category ({name: raw}), from the version folder's
    system\\<vendor>\\<cat> folders. source_dir is either <version> or <version>\\user\\<id>."""
    index: dict[str, dict] = {}
    p = os.path.normpath(source_dir)
    candidates = [os.path.join(p, "system")]
    if os.path.basename(os.path.dirname(p)).lower() == "user":
        candidates.append(os.path.join(os.path.dirname(os.path.dirname(p)), "system"))
    for sys_root in candidates:
        try:
            vendors = os.listdir(sys_root)
        except OSError:
            continue
        for vendor in vendors:
            cdir = os.path.join(sys_root, vendor, cat)
            try:
                fnames = os.listdir(cdir)
            except OSError:
                continue
            for fname in fnames:
                if not fname.endswith(".json"):
                    continue
                try:
                    raw = json.loads(_read_text_file(os.path.join(cdir, fname)))
                except Exception:
                    continue
                if isinstance(raw, dict):
                    index.setdefault(str(raw.get("name") or fname[:-5]).strip(), raw)
    return index


def _resolve_full_parent(inh_name: str, lookups: list[dict]) -> dict | None:
    """Merge a Creality parent profile with all of its own parents (root first), so the result holds
    every value the profile really prints with, not just the handful a user profile overrides."""
    chain: list[dict] = []
    seen: set[str] = set()
    name = inh_name
    while name and name not in seen and len(chain) < 20:
        seen.add(name)
        raw = None
        for lk in lookups:
            raw = lk.get(name) or lk.get(_norm_profile_key(name))
            if raw is not None:
                break
        if raw is None:
            break
        chain.append(raw)
        name = str(raw.get("inherits") or "").strip()
    if not chain:
        return None
    merged: dict = {}
    for raw in reversed(chain):
        merged.update(raw)
    return merged


def scan_creality_profiles(source_dir: str) -> dict:
    result = {"machine": [], "filament": [], "process": [], "report": []}
    translators = {
        "machine": translate_machine_profile,
        "filament": translate_filament_profile,
        "process": translate_process_profile,
    }

    for cat, fn in translators.items():
        cat_dir = os.path.join(source_dir, cat)
        if not os.path.isdir(cat_dir):
            continue
        base_dir = os.path.join(cat_dir, "base")

        raw_entries = []
        base_lookup: dict[str, dict] = {}

        search_dirs = []
        if os.path.isdir(base_dir):
            search_dirs.append(("base", base_dir))
        search_dirs.append(("user", cat_dir))

        for scope, sdir in search_dirs:
            try:
                fnames = sorted(os.listdir(sdir))
            except OSError:
                continue
            for fname in fnames:
                if not fname.endswith(".json"):
                    continue
                jpath = os.path.join(sdir, fname)
                if not os.path.isfile(jpath):
                    continue
                try:
                    raw = json.loads(_read_text_file(jpath))
                    if not isinstance(raw, dict):
                        continue
                except Exception:
                    continue
                stem = fname[:-5]
                info_path = os.path.join(sdir, f"{stem}.info")
                info = _read_info_file(info_path)
                pname = str(raw.get("name") or info.get("name") or stem).strip()
                base_lookup[pname] = raw
                base_lookup[_norm_profile_key(pname)] = raw
                base_lookup[_norm_profile_key(stem)] = raw
                raw_entries.append((scope, jpath, stem, pname, raw, info))

        raw_entries.sort(key=lambda x: (0 if x[0] == "user" else 1, x[3].lower()))

        system_index = _creality_system_index(source_dir, cat) if cat == "filament" else {}
        system_lookup = dict(system_index)
        system_lookup.update({_norm_profile_key(k): v for k, v in system_index.items()})

        seen_names = set()
        for scope, jpath, stem, pname, raw, info in raw_entries:
            if pname in seen_names:
                continue
            seen_names.add(pname)

            inh_name = str(raw.get("inherits") or "").strip()
            parent_raw = None
            if inh_name and cat == "filament":
                # Orca has none of Creality Print's filament presets (e.g. "Hyper PLA @Creality K2 Pro
                # 0.4 nozzle"), and it silently skips a user preset whose parent it can't find. So fill
                # in every value from Creality Print's own parents and save the filament standalone.
                parent_raw = _resolve_full_parent(inh_name, [base_lookup, system_lookup])
            elif inh_name:
                parent_raw = base_lookup.get(inh_name) or base_lookup.get(_norm_profile_key(inh_name))
                if parent_raw is None and "ender-3 s1 pro" in inh_name.lower():
                    parent_raw = base_lookup.get(_norm_profile_key("cre e3s1p 0.4 nozzle"))
                elif parent_raw is None and "ender-5 plus" in inh_name.lower():
                    parent_raw = base_lookup.get(_norm_profile_key("Creality Ender 5 Plus 0.4 nozzle"))

            prof, rep = fn(raw, info, stem, parent_raw)
            prof["source_file"] = jpath
            result[cat].append(prof)
            for r_item in rep:
                r_key = (r_item.get("category"), r_item.get("field"), r_item.get("status"))
                if not any((x.get("category"), x.get("field"), x.get("status")) == r_key for x in result["report"]):
                    result["report"].append(r_item)

    return result


_BOOT_SCAN_PAYLOAD: dict | None = None
try:
    _boot_target = get_orcaslicer_user_dir()
    _boot_det = auto_detect_creality_source()
    if _boot_det["found"]:
        _boot_scanned = scan_creality_profiles(_boot_det["source_dir"])
        _BOOT_SCAN_PAYLOAD = {
            "type": "scan_result",
            "sourceDir": _boot_det["source_dir"],
            "targetDir": _boot_target,
            "profiles": {
                "machine": _boot_scanned["machine"],
                "filament": _boot_scanned["filament"],
                "process": _boot_scanned["process"],
            },
            "report": _boot_scanned["report"],
        }
except Exception:
    _BOOT_SCAN_PAYLOAD = None


# Filament settings Orca keeps as a single value; every other filament setting is saved as a list.
_FILAMENT_SCALAR_KEYS = {
    "filament_id", "setting_id", "instantiation", "is_custom_defined",
    "compatible_printers_condition", "compatible_prints_condition", "material_flow_temp_graph",
}


def export_profile_to_orcaslicer(category: str, edited: dict, target_user_dir: str) -> str:
    cat_dir = os.path.join(target_user_dir, category)
    os.makedirs(cat_dir, exist_ok=True)

    vals = edited.get("values") if isinstance(edited.get("values"), dict) else {}
    meta = edited.get("meta") if isinstance(edited.get("meta"), dict) else {}

    raw_name = vals.get("name") or edited.get("name") or "Imported_Profile"
    safe_name = re.sub(r'[<>:"/\\|?*]+', "_", str(raw_name)).strip() or "Imported_Profile"
    for kw in ("secret", "cert", "conf"):
        safe_name = re.sub(kw, kw[:2] + "_" + kw[2:], safe_name, flags=re.IGNORECASE)

    json_path = os.path.join(cat_dir, f"{safe_name}.json")
    info_path = os.path.join(cat_dir, f"{safe_name}.info")

    default_inherits = {
        "machine": "MyKlipper 0.4 nozzle",
        "filament": "",  # standalone: a parent Orca doesn't have makes it skip the preset
        "process": "0.20mm Standard @MyKlipper",
    }

    payload: dict = {
        "type": category,
        "name": safe_name,
        "from": "User",
        "is_custom_defined": "0",
        "inherits": str(vals.get("inherits") or edited.get("inherits") or default_inherits.get(category, "")),
        "version": "2.2.0.4",
    }

    for k, v_str in vals.items():
        if k in ("name", "inherits", "from", "type", "version", "bed_x", "bed_y"):
            continue
        if _is_proprietary_key(k):
            continue
        s = str(v_str if v_str is not None else "")
        if s.strip() in ("", '""'):  # Creality Print writes an empty note as the text ""
            continue
        m = meta.get(k) or {}
        # Orca saves every filament setting as a list. Creality Print's system presets (filled in since
        # 1.0.3) hold plain values, and Orca refuses some of those (e.g. filament_notes with quotes).
        as_list = m.get("is_list") or (category == "filament" and k not in _FILAMENT_SCALAR_KEYS)
        if as_list:
            if int(m.get("len", 1)) > 1 and "," in s and not k.endswith("_gcode") and k != "filament_notes":
                payload[k] = [p.strip() for p in s.split(",")]
            else:
                payload[k] = [s]
        else:
            payload[k] = s

    if category == "machine":
        bx = _to_float(vals.get("bed_x"), 220.0)
        by = _to_float(vals.get("bed_y"), 220.0)
        pa_str = str(vals.get("printable_area") or "").strip()
        if pa_str and "," in pa_str:
            payload["printable_area"] = [p.strip() for p in pa_str.split(",") if p.strip()]
        else:
            payload["printable_area"] = ["0x0", f"{bx:g}x0", f"{bx:g}x{by:g}", f"0x{by:g}"]
        payload["printer_settings_id"] = safe_name
    elif category == "filament":
        payload["filament_settings_id"] = [safe_name]
    elif category == "process":
        den_s = str(payload.get("sparse_infill_density", "15%")).strip()
        if den_s and not den_s.endswith("%"):
            payload["sparse_infill_density"] = f"{den_s}%"
        payload["print_settings_id"] = safe_name

    with open(json_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(payload, indent=4))

    uid_name = os.path.basename(os.path.normpath(target_user_dir))
    info_lines = [
        "sync_info = create",
        f"user_id = {uid_name}",
        "setting_id = ",
        "base_id = ",
        f"updated_time = {int(time.time())}",
    ]
    with open(info_path, "w", encoding="utf-8") as f:
        f.write("\n".join(info_lines) + "\n")
    return json_path


TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><defs><linearGradient id="br" gradientUnits="userSpaceOnUse" x1="230" y1="0" x2="794" y2="0"><stop offset="0" stop-color="#22c55e"/><stop offset="1" stop-color="#22d3ee"/></linearGradient></defs><rect x="150" y="410" width="270" height="390" rx="44" fill="none" stroke="#22c55e" stroke-width="62"/><path d="M210 510H360" stroke="#22c55e" stroke-width="37.199999999999996" stroke-linecap="round"/><circle cx="303" cy="510" r="53" fill="#86efac"/><path d="M210 605H360" stroke="#22c55e" stroke-width="37.199999999999996" stroke-linecap="round"/><circle cx="258" cy="605" r="53" fill="#86efac"/><path d="M210 700H360" stroke="#22c55e" stroke-width="37.199999999999996" stroke-linecap="round"/><circle cx="322" cy="700" r="53" fill="#86efac"/><rect x="604" y="410" width="270" height="390" rx="44" fill="none" stroke="#22d3ee" stroke-width="62"/><path d="M664 510H814" stroke="#22d3ee" stroke-width="37.199999999999996" stroke-linecap="round"/><circle cx="757" cy="510" r="53" fill="#a5f3fc"/><path d="M664 605H814" stroke="#22d3ee" stroke-width="37.199999999999996" stroke-linecap="round"/><circle cx="712" cy="605" r="53" fill="#a5f3fc"/><path d="M664 700H814" stroke="#22d3ee" stroke-width="37.199999999999996" stroke-linecap="round"/><circle cx="776" cy="700" r="53" fill="#a5f3fc"/><path d="M285 330C350 170 674 170 739 330" fill="none" stroke="url(#br)" stroke-width="68.2" stroke-linecap="round"/><path d="M680 300l59 30 18-64" fill="none" stroke="#22d3ee" stroke-width="68.2" stroke-linecap="round" stroke-linejoin="round"/></svg>"""

PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Creality Print Profile Bridge</title>
<style>
/* Colours come from the shared theme block (_shared/theme.css) at the end of this style.
   Green = value from Creality Print, cyan = OrcaSlicer's own. These were --orca-*, which hid
   Orca's injected theme colours of the same names, so they're --oc-* now. */
html:root{
  --rl-accent:#00e676; --rl-accent-2:#00e5ff; --rl-accent-text:#00e676;
  --rl-grad:linear-gradient(135deg,#00e676,#00e5ff); --rl-on-accent:#04110a;
  --rl-grad-text:linear-gradient(90deg,#00e676,#00e5ff);
  --rl-accent-soft:rgba(0,230,118,.12); --rl-accent-glow:rgba(0,230,118,.22); --rl-halo:rgba(0,230,118,.13);
  --creality:#00e676; --creality-soft:#86efac; --oc:#00e5ff; --oc-soft:#67e8f9; --pb-warn-text:#fcd34d; --warn:#f59e0b; --danger:#ef4444;
}
html:root[data-orca-theme="light"]{
  --rl-accent:#1e8e3e; --rl-accent-2:#0e7490; --rl-accent-text:#137333;
  --rl-grad-text:linear-gradient(90deg,#0b7a35,#0e7490);
  --rl-grad:linear-gradient(135deg,#00e676,#00e5ff); --rl-on-accent:#04110a;
  --rl-accent-soft:rgba(30,142,62,.08); --rl-accent-glow:rgba(30,142,62,.18); --rl-halo:rgba(30,142,62,.07);
  --creality:#137333; --creality-soft:#166534; --oc:#0e7490; --oc-soft:#155e75; --pb-warn-text:#92400e; --warn:#b45309; --danger:#b91c1c;
}
:root{
  --bg: var(--rl-canvas);
  --panel: var(--rl-panel);
  --card: var(--rl-card);
  --border: var(--rl-border);
  --fg: var(--rl-fg);
  --muted: var(--rl-muted);
  --creality-border: color-mix(in srgb,var(--creality) 45%,transparent);
  --oc-bg: color-mix(in srgb,var(--oc) 12%,transparent);
  --oc-border: color-mix(in srgb,var(--oc) 45%,transparent);
}
*{box-sizing:border-box;}
html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);font:13px/1.4 var(--rl-font);}
.app{display:flex;flex-direction:column;height:100vh;overflow:hidden;}

/* Header & Source Picker */
.topbar{display:flex;align-items:center;gap:12px;padding:10px 18px;background:var(--panel);border-bottom:1px solid var(--border);flex-wrap:wrap;}
.brand{font-weight:800;font-size:15px;display:flex;align-items:center;gap:8px;white-space:nowrap;}
.brand-badge{background:var(--card);border:1px solid var(--creality);color:var(--creality);font-size:11px;padding:2px 8px;border-radius:999px;}
.path-bar{display:flex;flex:1;min-width:280px;gap:8px;align-items:center;}
.path-bar input{flex:1;background:var(--bg);border:1px solid var(--border);color:var(--fg);padding:7px 12px;border-radius:8px;font:inherit;}
.btn{border:0;border-radius:8px;padding:7px 14px;font:inherit;font-weight:700;cursor:pointer;white-space:nowrap;transition:filter .12s;}
.btn:hover{filter:brightness(1.12);}
.btn-primary{background:linear-gradient(135deg, #00c853, #00e5ff);color:#061318;}
.btn-secondary{background:var(--card);color:var(--fg);border:1px solid var(--border);}

/* Prominent Category Navigation Tabs */
.cat-nav{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 18px;background:var(--panel);border-bottom:2px solid var(--border);flex-shrink:0;flex-wrap:wrap;}
.cat-tabs-left{display:flex;gap:10px;overflow-x:auto;}
.cat-tab{display:flex;align-items:center;gap:10px;padding:8px 16px;border-radius:10px;border:2px solid var(--border);background:var(--card);color:var(--muted);font:inherit;font-weight:700;font-size:13.5px;cursor:pointer;transition:all .14s;}
.cat-tab:hover{color:var(--fg);border-color:var(--rl-border-strong);}
.cat-tab.active{background:var(--card);border-color:var(--creality);color:var(--fg);box-shadow:0 0 10px color-mix(in srgb,var(--creality) 15%,transparent);}
.count-pill{background:var(--bg);color:var(--muted);padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;}
.cat-tab.active .count-pill{background:#00e676;color:#05140b;}

/* Legend & Origin Filter Pills */
.legend-bar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
.origin-pill{display:inline-flex;align-items:center;gap:6px;padding:5px 11px;border-radius:999px;font-size:11.5px;font-weight:700;cursor:pointer;border:1px solid var(--border);background:var(--card);color:var(--muted);}
.origin-pill.active{color:var(--fg);border-color:var(--fg);}
.origin-pill.creality-pill{border-color:var(--creality-border);color:var(--creality);background:var(--card);}
.origin-pill.orca-pill{border-color:var(--oc-border);color:var(--oc);background:var(--card);}
.dot{width:8px;height:8px;border-radius:50%;display:inline-block;}
.dot-creality{background:var(--creality);box-shadow:0 0 6px var(--creality);}
.dot-orca{background:var(--oc);box-shadow:0 0 6px var(--oc);}

/* Main Split Workspace */
.workspace{display:flex;flex:1;min-height:0;}
.list-pane{width:265px;background:var(--panel);border-right:1px solid var(--border);padding:12px;overflow-y:auto;flex-shrink:0;}
.list-head{font-size:11px;text-transform:uppercase;letter-spacing:0.6px;color:var(--muted);font-weight:700;margin-bottom:8px;padding:0 4px;}
.prof-item{width:100%;text-align:left;background:transparent;border:1px solid transparent;color:var(--fg);padding:9px 11px;border-radius:8px;cursor:pointer;margin-bottom:4px;display:flex;flex-direction:column;gap:2px;font:inherit;}
.prof-item:hover{background:var(--card);}
.prof-item.active{background:var(--card);border-color:var(--creality);}
.prof-name{font-weight:600;font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--creality-soft);}
.prof-sub{font-size:11px;color:var(--oc-soft);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}

.editor-pane{flex:1;display:flex;flex-direction:column;min-width:0;overflow:hidden;}
.subnav-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 20px;background:var(--panel);border-bottom:1px solid var(--border);flex-wrap:wrap;flex-shrink:0;}
.subtabs{display:flex;gap:6px;flex-wrap:wrap;}
.subtab-btn{background:var(--card);border:1px solid var(--border);color:var(--muted);padding:6px 12px;border-radius:7px;font:inherit;font-weight:600;font-size:12px;cursor:pointer;}
.subtab-btn:hover{color:var(--fg);}
.subtab-btn.active{background:var(--card);color:var(--oc);border-color:var(--oc);font-weight:700;}
.filter-box{min-width:260px;background:var(--bg);border:1px solid var(--border);color:var(--fg);padding:6px 11px;border-radius:7px;font:inherit;font-size:12px;}
.filter-box:focus{outline:none;border-color:var(--oc);}

/* Single-Line Aligned Setting Rows with Gradients & Contrasting Input Boxes */
.editor-scroll{flex:1;overflow-y:auto;padding:16px 20px;background:var(--bg);}
.section-title{font-size:13px;font-weight:800;color:var(--oc);margin:16px 0 10px 0;padding-bottom:6px;border-bottom:1px solid var(--border);text-transform:uppercase;letter-spacing:0.5px;}
.section-title:first-child{margin-top:0;}

.grid-fields{
  display:grid;
  grid-template-columns:repeat(auto-fill, minmax(460px, 1fr));
  gap:10px 14px;
  margin-bottom:18px;
}

.field-row{
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:14px;
  background:var(--card);
  border:1px solid var(--border);
  border-left:4px solid var(--border);
  border-radius:8px;
  padding:8px 12px;
  min-height:52px;
}
.field-row.origin-creality{
  border-left-color: var(--creality);
  background: linear-gradient(90deg, color-mix(in srgb,var(--creality) 15%,transparent) 0%, var(--card) 60%);
}
.field-row.origin-orca{
  border-left-color: var(--oc);
  background: linear-gradient(90deg, color-mix(in srgb,var(--oc) 15%,transparent) 0%, var(--card) 60%);
}

.field-meta{
  display:flex;
  flex-direction:column;
  gap:3px;
  min-width:0;
  flex:1;
}
.field-title{
  font-size:12.5px;
  font-weight:700;
  white-space:nowrap;
  overflow:hidden;
  text-overflow:ellipsis;
}
.origin-creality .field-title{color:var(--creality);}
.origin-orca .field-title{color:var(--oc);}

.field-sub{
  display:flex;
  align-items:center;
  gap:6px;
  min-width:0;
}
.field-key{
  font-family:ui-monospace,Consolas,monospace;
  font-size:11px;
  color:var(--muted);
  white-space:nowrap;
  overflow:hidden;
  text-overflow:ellipsis;
}
.badge-mini{
  font-size:9.5px;
  font-weight:800;
  padding:1px 6px;
  border-radius:4px;
  letter-spacing:0.3px;
  flex-shrink:0;
}
.badge-creality{background:color-mix(in srgb,var(--creality) 10%,var(--card));color:var(--creality);border:1px solid var(--creality-border);}
.badge-orca{background:color-mix(in srgb,var(--oc) 10%,var(--card));color:var(--oc);border:1px solid var(--oc-border);}

.field-control{
  width:205px;
  flex-shrink:0;
}
.field-control input, .field-control select{
  width:100%;
  background: var(--rl-field);
  border: 1px solid var(--rl-border-strong);
  color: var(--fg);
  padding: 7px 10px;
  border-radius: 6px;
  font: inherit;
  font-weight: 600;
}
.origin-creality .field-control input, .origin-creality .field-control select{color:var(--creality-soft);}
.origin-orca .field-control input, .origin-orca .field-control select{color:var(--oc-soft);}
.field-control input:focus, .field-control select:focus, .field-gcode textarea:focus{
  outline:none;
  border-color:var(--fg);
}

/* Full-width G-code & Notes Blocks with Gradients & Contrasting Textarea */
.field-gcode{
  grid-column:1 / -1;
  display:flex;
  flex-direction:column;
  gap:7px;
  background:var(--card);
  border:1px solid var(--border);
  border-left:4px solid var(--border);
  border-radius:8px;
  padding:10px 14px;
}
.field-gcode.origin-creality{
  border-left-color: var(--creality);
  background: linear-gradient(90deg, color-mix(in srgb,var(--creality) 12%,transparent) 0%, var(--card) 40%);
}
.field-gcode.origin-orca{
  border-left-color: var(--oc);
  background: linear-gradient(90deg, color-mix(in srgb,var(--oc) 12%,transparent) 0%, var(--card) 40%);
}
.field-gcode-head{
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:10px;
}
.field-gcode textarea{
  width:100%;
  background: var(--rl-field);
  border: 1px solid var(--rl-border-strong);
  color: var(--fg);
  padding: 9px 11px;
  border-radius: 6px;
  font-family:ui-monospace,Consolas,monospace;
  font-size:12px;
  min-height:92px;
  resize:vertical;
}
.field-gcode.origin-creality textarea{color:var(--creality-soft);}
.field-gcode.origin-orca textarea{color:var(--oc-soft);}

/* Report Table */
.rep-table{width:100%;border-collapse:collapse;background:var(--card);border-radius:10px;overflow:hidden;border:1px solid var(--border);}
.rep-table th,.rep-table td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--border);font-size:12px;}
.rep-table th{background:var(--panel);color:var(--muted);font-size:11px;text-transform:uppercase;}
.tag{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;}
.tag-conv{background:var(--oc-bg);color:var(--oc);border:1px solid var(--oc-border);}
.tag-skip{background:color-mix(in srgb,var(--warn) 16%,transparent);color:var(--pb-warn-text);border:1px solid color-mix(in srgb,var(--warn) 40%,transparent);}

/* Footer Save-on-Demand Bar */
.footer{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 18px;background:var(--panel);border-top:1px solid var(--border);flex-shrink:0;}
.status-msg{font-size:12.5px;font-weight:600;color:var(--muted);}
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
.brand .ver{font-size:11px;color:var(--rl-muted);font-weight:600;}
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
  <header class="topbar">
    <div class="brand"><span class="bt">Profile Bridge for Creality Print</span> <span class="ver" translate="no">v__VERSION__</span> <span class="unoff">Unofficial</span> <span class="brand-badge"></span></div>
    <span id="rlMoreBox"></span>
    <span id="rlLangBox"></span>
    <div class="path-bar">
      <input id="sourcePathInput" type="text" placeholder="Auto-detected Creality Print user folder...">
      <button id="browseBtn" class="btn btn-secondary" type="button">Select Creality Print Folder</button>
      <button id="scanBtn" class="btn btn-secondary" type="button">Scan</button>
    </div>
  </header>

  <nav class="cat-nav">
    <div class="cat-tabs-left">
      <button class="cat-tab active" data-tab="machine" type="button">
        <span>🖥️ Machine</span><span class="count-pill" id="cnt-machine">0</span>
      </button>
      <button class="cat-tab" data-tab="filament" type="button">
        <span>🧵 Filament</span><span class="count-pill" id="cnt-filament">0</span>
      </button>
      <button class="cat-tab" data-tab="process" type="button">
        <span>⚙️ Process</span><span class="count-pill" id="cnt-process">0</span>
      </button>
      <button class="cat-tab" data-tab="report" type="button">
        <span>📋 Migration Report</span><span class="count-pill" id="cnt-report">0</span>
      </button>
    </div>
    <div class="legend-bar" id="legendBar">
      <button class="origin-pill active" data-origin="all" type="button">All Settings</button>
      <button class="origin-pill creality-pill" data-origin="creality" type="button"><span class="dot dot-creality"></span>Creality Source (Green)</button>
      <button class="origin-pill orca-pill" data-origin="orca" type="button"><span class="dot dot-orca"></span>Orca Mapped / Inherited (Aqua)</button>
    </div>
  </nav>

  <div class="workspace">
    <aside class="list-pane" id="listPane">
      <div class="list-head" id="listHead">Machine Profiles</div>
      <div id="profileList"></div>
    </aside>
    <main class="editor-pane" id="editorPane">
      <div class="subnav-bar" id="subnavBar">
        <div class="subtabs" id="subtabHost"></div>
        <input id="fieldFilterInput" class="filter-box" type="text" placeholder="Filter settings (e.g. pause, layer_change, jerk, tree)...">
      </div>
      <div class="editor-scroll" id="editorScroll">
        <div style="color:var(--muted);padding:30px 0;">Scanning Creality Print profiles...</div>
      </div>
    </main>
  </div>

  <footer class="footer">
    <span class="status-msg" id="statusMsg">Buffer Mode: Edits stay in memory until you click Save &amp; Import.</span>
    <div style="display:flex;gap:10px;" id="footerBtns">
      <button id="saveCategoryBtn" class="btn btn-secondary" type="button">Save &amp; Import All in Category</button>
      <button id="saveSelectedBtn" class="btn btn-primary" type="button">Save &amp; Import Selected</button>
    </div>
  </footer>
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

const SCHEMA = {
  machine: [
    {
      id: "basic",
      title: "Basic Information",
      fields: [
        ["name", "OrcaSlicer Preset Name", "text"],
        ["inherits", "Base Inherits Profile", "text"],
        ["printer_model", "Printer Model", "text"],
        ["printer_variant", "Printer Variant / Nozzle", "text"],
        ["printer_structure", "Kinematics Structure (corexy / i3)", "text"],
        ["printer_technology", "Technology (FFF)", "text"],
        ["gcode_flavor", "G-code Flavor (klipper / marlin)", "text"],
        ["bed_x", "Bed Width X (mm)", "text"],
        ["bed_y", "Bed Depth Y (mm)", "text"],
        ["printable_height", "Max Z Height (mm)", "text"],
        ["printable_area", "Printable Area Polygon Coordinates", "text"],
        ["bed_exclude_area", "Bed Exclude Area", "text"],
        ["curr_bed_type", "Current Bed Type", "text"],
        ["bed_temperature_mode", "Bed Temperature Mode", "text"],
        ["bed_custom_texture", "Custom Bed Texture Path", "text"],
        ["bed_custom_model", "Custom Bed 3D Model Path", "text"],
        ["best_object_pos", "Best Object Position", "text"],
        ["preferred_orientation", "Preferred Orientation", "text"],
        ["default_print_profile", "Default Process Profile", "text"],
        ["default_filament_profile", "Default Filament Profile", "text"],
        ["print_host", "Print Host URL / IP (Mainsail / Fluidd)", "text"],
        ["host_type", "Host Type (octoprint / klipper)", "text"],
        ["printhost_authorization_type", "Print Host Auth Type", "text"],
        ["printhost_ssl_ignore_revoke", "Ignore SSL Revoke", "bool"],
        ["bbl_use_printhost", "Use Print Host", "bool"],
        ["thumbnails", "G-code Thumbnails (e.g. 90x90/PNG, 300x300/PNG)", "text"],
        ["thumbnails_format", "Thumbnails Format", "text"],
        ["use_firmware_retraction", "Use Firmware Retraction (G10/G11)", "bool"],
        ["use_relative_e_distances", "Relative Extruder Distances (M83)", "bool"],
        ["disable_m73", "Disable M73 Progress", "bool"],
        ["emit_machine_limits_to_gcode", "Emit Machine Limits to G-code", "bool"],
        ["silent_mode", "Silent Mode", "bool"],
        ["scan_first_layer", "Scan First Layer", "bool"],
        ["time_cost", "Machine Hourly Cost", "text"],
        ["z_offset", "Global Z Offset (mm)", "text"],
        ["auxiliary_fan", "Auxiliary Part Cooling Fan", "bool"],
        ["fan_kickstart", "Fan Kickstart Duration (s)", "text"],
        ["fan_speedup_time", "Fan Speedup Time (s)", "text"],
        ["fan_speedup_overhangs", "Fan Speedup on Overhangs", "bool"],
        ["support_chamber_temp_control", "Support Chamber Temp Control", "bool"],
        ["support_air_filtration", "Support Air Filtration", "bool"],
        ["support_multi_bed_types", "Support Multiple Bed Types", "bool"],
        ["adaptive_bed_mesh_margin", "Adaptive Bed Mesh Margin (mm)", "text"],
        ["bed_mesh_min", "Bed Mesh Min (X,Y)", "text"],
        ["bed_mesh_max", "Bed Mesh Max (X,Y)", "text"],
        ["bed_mesh_probe_distance", "Bed Mesh Probe Distance (X,Y)", "text"]
      ]
    },
    {
      id: "gcode",
      title: "Machine G-code",
      fields: [
        ["machine_start_gcode", "Machine start G-code", "gcode"],
        ["machine_end_gcode", "Machine end G-code", "gcode"],
        ["before_layer_change_gcode", "Before layer change G-code", "gcode"],
        ["layer_change_gcode", "Layer change G-code (After layer change)", "gcode"],
        ["time_lapse_gcode", "Time-lapse G-code", "gcode"],
        ["change_filament_gcode", "Change filament G-code", "gcode"],
        ["change_extrusion_role_gcode", "Change extrusion role G-code", "gcode"],
        ["machine_pause_gcode", "Pause G-code", "gcode"],
        ["printing_by_object_gcode", "Printing by object G-code", "gcode"],
        ["template_custom_gcode", "Template custom G-code", "gcode"]
      ]
    },
    {
      id: "motion",
      title: "Motion Ability",
      fields: [
        ["machine_max_speed_x", "Max Speed X (mm/s) [Normal, Silent]", "text"],
        ["machine_max_speed_y", "Max Speed Y (mm/s) [Normal, Silent]", "text"],
        ["machine_max_speed_z", "Max Speed Z (mm/s) [Normal, Silent]", "text"],
        ["machine_max_speed_e", "Max Speed E (mm/s) [Normal, Silent]", "text"],
        ["machine_max_acceleration_x", "Max Acceleration X (mm/s²)", "text"],
        ["machine_max_acceleration_y", "Max Acceleration Y (mm/s²)", "text"],
        ["machine_max_acceleration_z", "Max Acceleration Z (mm/s²)", "text"],
        ["machine_max_acceleration_e", "Max Acceleration E (mm/s²)", "text"],
        ["machine_max_acceleration_extruding", "Max Acceleration Extruding (mm/s²)", "text"],
        ["machine_max_acceleration_retracting", "Max Acceleration Retracting (mm/s²)", "text"],
        ["machine_max_acceleration_travel", "Max Acceleration Travel (mm/s²)", "text"],
        ["machine_max_jerk_x", "Max Jerk X (mm/s)", "text"],
        ["machine_max_jerk_y", "Max Jerk Y (mm/s)", "text"],
        ["machine_max_jerk_z", "Max Jerk Z (mm/s)", "text"],
        ["machine_max_jerk_e", "Max Jerk E (mm/s)", "text"],
        ["machine_min_extruding_rate", "Min Extruding Rate (mm/s)", "text"],
        ["machine_min_travel_rate", "Min Travel Rate (mm/s)", "text"],
        ["xy_step_dist", "XY Step Distance", "text"],
        ["e_step_dist", "E Step Distance", "text"]
      ]
    },
    {
      id: "extruder",
      title: "Extruder & Retraction",
      fields: [
        ["nozzle_diameter", "Nozzle Diameter (mm)", "text"],
        ["nozzle_type", "Nozzle Material / Type", "text"],
        ["nozzle_height", "Nozzle Height (mm)", "text"],
        ["nozzle_hrc", "Nozzle HRC Hardness", "text"],
        ["nozzle_volume", "Nozzle Internal Volume (mm³)", "text"],
        ["min_layer_height", "Min Layer Height (mm)", "text"],
        ["max_layer_height", "Max Layer Height (mm)", "text"],
        ["extruder_type", "Extruder Drive Type", "text"],
        ["extruder_colour", "Extruder Swatch Color", "text"],
        ["extruder_offset", "Extruder Offset (XxY)", "text"],
        ["printer_extruder_id", "Extruder ID", "text"],
        ["extruder_clearance_radius", "Extruder Clearance Radius (mm)", "text"],
        ["extruder_clearance_height_to_rod", "Clearance Height to Rod (mm)", "text"],
        ["extruder_clearance_height_to_lid", "Clearance Height to Lid (mm)", "text"],
        ["retraction_length", "Retraction Length (mm)", "text"],
        ["retraction_speed", "Retraction Speed (mm/s)", "text"],
        ["deretraction_speed", "Deretraction Speed (mm/s)", "text"],
        ["retraction_minimum_travel", "Minimum Travel After Retraction (mm)", "text"],
        ["retract_before_wipe", "Retract Amount Before Wipe (%)", "text"],
        ["wipe", "Wipe While Retracting", "bool"],
        ["wipe_distance", "Wipe Distance (mm)", "text"],
        ["retract_when_changing_layer", "Retract When Changing Layer", "bool"],
        ["retract_restart_extra", "Extra Length on Restart (mm)", "text"],
        ["z_hop", "Z Hop When Retracting (mm)", "text"],
        ["z_hop_types", "Z Hop Type (Normal / Slope / Spiral)", "text"],
        ["travel_slope", "Z Hop Travel Slope Angle (°)", "text"],
        ["retract_lift_above", "Only Lift Z Above (mm)", "text"],
        ["retract_lift_below", "Only Lift Z Below (mm)", "text"],
        ["retract_lift_enforce", "Enforce Z Hop on Surfaces", "text"]
      ]
    },
    {
      id: "multimaterial",
      title: "Multimaterial",
      fields: [
        ["single_extruder_multi_material", "Single Extruder Multi-Material (MMU)", "bool"],
        ["manual_filament_change", "Manual Filament Change", "bool"],
        ["filament_can_change", "Allow Filament Change", "bool"],
        ["multicolor_method", "Multicolor Method", "text"],
        ["purge_in_prime_tower", "Purge in Prime Tower", "bool"],
        ["prime_tower_position_type", "Prime Tower Position", "text"],
        ["default_flush_multiplier", "Default Flush Multiplier", "text"],
        ["cooling_tube_length", "Cooling Tube Length (mm)", "text"],
        ["cooling_tube_retraction", "Cooling Tube Position (mm)", "text"],
        ["parking_pos_retraction", "Filament Parking Position (mm)", "text"],
        ["extra_loading_move", "Extra Loading Distance (mm)", "text"],
        ["high_current_on_filament_swap", "High Current on Filament Swap", "bool"],
        ["enable_filament_ramming", "Enable Filament Ramming", "bool"],
        ["machine_load_filament_time", "Filament Load Time (s)", "text"],
        ["machine_unload_filament_time", "Filament Unload Time (s)", "text"],
        ["machine_tool_change_time", "Tool Change Time (s)", "text"],
        ["retract_length_toolchange", "Retraction Length on Toolchange (mm)", "text"],
        ["retract_restart_extra_toolchange", "Extra Restart on Toolchange (mm)", "text"],
        ["enable_long_retraction_when_cut", "Long Retraction When Cut", "text"],
        ["retraction_distances_when_cut", "Retraction Distance When Cut (mm)", "text"],
        ["long_retractions_when_cut", "Long Retractions When Cut", "text"]
      ]
    }
  ],
  filament: [
    {
      id: "basic",
      title: "Filament & Temps",
      fields: [
        ["name", "OrcaSlicer Preset Name", "text"],
        ["inherits", "Base Inherits Profile", "text"],
        ["filament_type", "Material Type (PLA / PETG / ABS / ASA / TPU)", "text"],
        ["filament_vendor", "Filament Vendor", "text"],
        ["filament_id", "Filament ID", "text"],
        ["default_filament_colour", "Default Color (#RRGGBB)", "text"],
        ["filament_cost", "Price per kg", "text"],
        ["filament_diameter", "Diameter (mm)", "text"],
        ["filament_density", "Density (g/cm³)", "text"],
        ["filament_shrink", "XY Shrinkage Compensation (%)", "text"],
        ["filament_shrinkage_compensation_z", "Z Shrinkage Compensation (%)", "text"],
        ["filament_flow_ratio", "Flow Ratio", "text"],
        ["filament_max_volumetric_speed", "Max Volumetric Speed (mm³/s)", "text"],
        ["enable_pressure_advance", "Enable Pressure Advance", "bool"],
        ["pressure_advance", "Pressure Advance Value", "text"],
        ["material_flow_temp_graph", "Dynamic Flow-Temp Graph [[flow, temp], ...]", "text"],
        ["nozzle_temperature_initial_layer", "Nozzle Temp First Layer (°C)", "text"],
        ["nozzle_temperature", "Nozzle Temp Other Layers (°C)", "text"],
        ["nozzle_temperature_range_low", "Nozzle Temp Range Min (°C)", "text"],
        ["nozzle_temperature_range_high", "Nozzle Temp Range Max (°C)", "text"],
        ["hot_plate_temp_initial_layer", "Smooth / High Temp Plate First Layer (°C)", "text"],
        ["hot_plate_temp", "Smooth / High Temp Plate Other Layers (°C)", "text"],
        ["textured_plate_temp_initial_layer", "Textured PEI Plate First Layer (°C)", "text"],
        ["textured_plate_temp", "Textured PEI Plate Other Layers (°C)", "text"],
        ["cool_plate_temp_initial_layer", "Cool / Custom Plate First Layer (°C)", "text"],
        ["cool_plate_temp", "Cool / Custom Plate Other Layers (°C)", "text"],
        ["eng_plate_temp_initial_layer", "Engineering Plate First Layer (°C)", "text"],
        ["eng_plate_temp", "Engineering Plate Other Layers (°C)", "text"],
        ["epoxy_resin_plate_temp_initial_layer", "Epoxy Resin Plate First Layer (°C)", "text"],
        ["epoxy_resin_plate_temp", "Epoxy Resin Plate Other Layers (°C)", "text"],
        ["chamber_temperature", "Chamber Temperature (°C)", "text"],
        ["temperature_vitrification", "Softening / Vitrification Temp (°C)", "text"],
        ["idle_temperature", "Idle Temperature (°C)", "text"],
        ["filament_soluble", "Soluble Material", "bool"],
        ["filament_is_support", "Support Material", "bool"],
        ["required_nozzle_HRC", "Required Nozzle HRC", "text"],
        ["compatible_printers", "Compatible Printers", "text"],
        ["compatible_printers_condition", "Compatible Printers Condition", "text"]
      ]
    },
    {
      id: "cooling",
      title: "Cooling & Exhaust",
      fields: [
        ["fan_min_speed", "Min Fan Speed (%)", "text"],
        ["fan_max_speed", "Max Fan Speed (%)", "text"],
        ["close_fan_the_first_x_layers", "No Cooling for First X Layers", "text"],
        ["full_fan_speed_layer", "Full Fan Speed at Layer", "text"],
        ["fan_cooling_layer_time", "Min Fan Speed Layer Time Threshold (s)", "text"],
        ["slow_down_for_layer_cooling", "Slow Printing Down for Layer Cooling", "bool"],
        ["cooling_slowdown_logic", "Cooling Slowdown Logic (uniform / consistent)", "text"],
        ["slow_down_layer_time", "Max Fan Speed / Slowdown Layer Time (s)", "text"],
        ["slow_down_min_speed", "Min Print Speed (mm/s)", "text"],
        ["reduce_fan_stop_start_freq", "Keep Fan Always On / Reduce Stop-Start", "bool"],
        ["enable_overhang_bridge_fan", "Force Cooling for Overhangs & Bridges", "bool"],
        ["overhang_fan_speed", "Overhang / Bridge Fan Speed (%)", "text"],
        ["overhang_fan_threshold", "Overhang Fan Threshold (%)", "text"],
        ["support_material_interface_fan_speed", "Support Interface Fan Speed (%)", "text"],
        ["additional_cooling_fan_speed", "Auxiliary / CDS Part Cooling Fan Speed (%)", "text"],
        ["cooling_perimeter_transition_distance", "Cooling Perimeter Transition Distance (mm)", "text"],
        ["activate_air_filtration", "Activate Air Filtration / Exhaust", "bool"],
        ["during_print_exhaust_fan_speed", "Exhaust Fan Speed During Print (%)", "text"],
        ["complete_print_exhaust_fan_speed", "Exhaust Fan Speed Complete Print (%)", "text"],
        ["activate_chamber_temp_control", "Activate Active Chamber Heating", "bool"],
        ["activate_chamber_layer", "Activate Chamber at Layer", "text"]
      ]
    },
    {
      id: "overrides",
      title: "Setting Overrides",
      fields: [
        ["filament_retraction_length", "Retraction Length Override (mm / nil)", "text"],
        ["filament_retraction_speed", "Retraction Speed Override (mm/s / nil)", "text"],
        ["filament_deretraction_speed", "Deretraction Speed Override (mm/s / nil)", "text"],
        ["filament_retraction_minimum_travel", "Min Travel After Retraction Override", "text"],
        ["filament_retract_before_wipe", "Retract Amount Before Wipe Override", "text"],
        ["filament_wipe", "Wipe While Retracting Override", "text"],
        ["filament_wipe_distance", "Wipe Distance Override (mm / nil)", "text"],
        ["filament_retract_when_changing_layer", "Retract on Layer Change Override", "text"],
        ["filament_retract_restart_extra", "Extra Restart Length Override", "text"],
        ["filament_z_hop", "Z Hop Override (mm / nil)", "text"],
        ["filament_z_hop_types", "Z Hop Type Override", "text"],
        ["filament_retract_lift_above", "Lift Z Above Override", "text"],
        ["filament_retract_lift_below", "Lift Z Below Override", "text"],
        ["filament_retract_lift_enforce", "Enforce Z Hop Override", "text"]
      ]
    },
    {
      id: "multimaterial",
      title: "Multimaterial & Ramming",
      fields: [
        ["filament_minimal_purge_on_wipe_tower", "Minimal Purge on Wipe Tower (mm³)", "text"],
        ["filament_multitool_ramming", "Enable Multitool Ramming", "bool"],
        ["filament_multitool_ramming_volume", "Multitool Ramming Volume (mm³)", "text"],
        ["filament_multitool_ramming_flow", "Multitool Ramming Flow (mm³/s)", "text"],
        ["filament_ramming_parameters", "Ramming Parameters String", "text"],
        ["filament_loading_speed_start", "Loading Speed at Start (mm/s)", "text"],
        ["filament_loading_speed", "Loading Speed (mm/s)", "text"],
        ["filament_unloading_speed_start", "Unloading Speed at Start (mm/s)", "text"],
        ["filament_unloading_speed", "Unloading Speed (mm/s)", "text"],
        ["filament_load_time", "Filament Load Time (s)", "text"],
        ["filament_unload_time", "Filament Unload Time (s)", "text"],
        ["filament_toolchange_delay", "Delay After Unloading (s)", "text"],
        ["filament_cooling_moves", "Number of Cooling Moves", "text"],
        ["filament_cooling_initial_speed", "Speed of First Cooling Move (mm/s)", "text"],
        ["filament_cooling_final_speed", "Speed of Last Cooling Move (mm/s)", "text"],
        ["filament_stamping_distance", "Stamping Distance (mm)", "text"],
        ["filament_stamping_loading_speed", "Stamping Loading Speed (mm/s)", "text"],
        ["filament_long_retractions_when_cut", "Long Retractions When Cut Override", "text"],
        ["filament_retraction_distances_when_cut", "Retraction Distance When Cut Override", "text"],
        ["filament_retract_length_toolchange", "Retraction Length Toolchange Override", "text"],
        ["filament_retract_restart_extra_toolchange", "Extra Restart Toolchange Override", "text"]
      ]
    },
    {
      id: "gcode",
      title: "Filament G-code & Notes",
      fields: [
        ["filament_start_gcode", "Filament start G-code", "gcode"],
        ["filament_end_gcode", "Filament end G-code", "gcode"],
        ["filament_notes", "Filament Notes", "gcode"]
      ]
    }
  ],
  process: [
    {
      id: "quality",
      title: "Quality",
      fields: [
        ["name", "OrcaSlicer Preset Name", "text"],
        ["inherits", "Base Inherits Profile", "text"],
        ["layer_height", "Layer Height (mm)", "text"],
        ["initial_layer_print_height", "First Layer Height (mm)", "text"],
        ["line_width", "Default Line Width (mm or %)", "text"],
        ["initial_layer_line_width", "First Layer Line Width (mm or %)", "text"],
        ["outer_wall_line_width", "Outer Wall Line Width (mm or %)", "text"],
        ["inner_wall_line_width", "Inner Wall Line Width (mm or %)", "text"],
        ["top_surface_line_width", "Top Surface Line Width (mm or %)", "text"],
        ["sparse_infill_line_width", "Sparse Infill Line Width (mm or %)", "text"],
        ["internal_solid_infill_line_width", "Internal Solid Infill Line Width (mm or %)", "text"],
        ["support_line_width", "Support Line Width (mm or %)", "text"],
        ["automatic_extrusion_widths", "Automatic Extrusion Widths", "bool"],
        ["seam_position", "Seam Position (aligned / back / nearest / random)", "text"],
        ["seam_gap", "Seam Gap (% or mm)", "text"],
        ["staggered_inner_seams", "Staggered Inner Seams", "bool"],
        ["role_based_wipe_speed", "Role-Based Wipe Speed", "bool"],
        ["wipe_speed", "Wipe Speed (mm/s or %)", "text"],
        ["wipe_on_loops", "Wipe on Loops", "bool"],
        ["wipe_before_external_loop", "Wipe Before External Loop", "bool"],
        ["seam_slope_type", "Scarf Joint Seam Type (none / contour / all)", "text"],
        ["seam_slope_conditional", "Conditional Scarf Joint", "bool"],
        ["seam_slope_entire_loop", "Scarf Around Entire Wall", "bool"],
        ["seam_slope_inner_walls", "Scarf Inner Walls", "bool"],
        ["seam_slope_start_height", "Scarf Start Height (% or mm)", "text"],
        ["seam_slope_steps", "Scarf Steps", "text"],
        ["seam_slope_min_length", "Scarf Min Length (mm)", "text"],
        ["scarf_angle_threshold", "Scarf Angle Threshold (°)", "text"],
        ["scarf_joint_speed", "Scarf Joint Speed (% or mm/s)", "text"],
        ["scarf_joint_flow_ratio", "Scarf Joint Flow Ratio", "text"],
        ["scarf_overhang_threshold", "Scarf Overhang Threshold (%)", "text"],
        ["slice_closing_radius", "Slice Gap Closing Radius (mm)", "text"],
        ["resolution", "Resolution (mm)", "text"],
        ["arc_tolerance", "Arc Fitting Tolerance", "text"],
        ["enable_arc_fitting", "Arc Fitting (G2/G3)", "bool"],
        ["xy_hole_compensation", "X-Y Hole Compensation (mm)", "text"],
        ["xy_contour_compensation", "X-Y Contour Compensation (mm)", "text"],
        ["elefant_foot_compensation", "Elephant Foot Compensation (mm)", "text"],
        ["elefant_foot_compensation_layers", "Elephant Foot Layers", "text"],
        ["precise_z_height", "Precise Z Height", "bool"],
        ["precise_outer_wall", "Precise Outer Wall", "bool"],
        ["slicing_mode", "Slicing Mode (regular / even_odd / close_holes)", "text"],
        ["hole_to_polyhole", "Convert Holes to Polyholes", "bool"],
        ["hole_to_polyhole_threshold", "Polyhole Threshold (mm)", "text"],
        ["hole_to_polyhole_twisted", "Twisted Polyholes", "bool"],
        ["ironing_type", "Ironing Type (no ironing / top surfaces / topmost)", "text"],
        ["ironing_pattern", "Ironing Pattern (rectilinear / concentric / zig-zag)", "text"],
        ["ironing_speed", "Ironing Speed (mm/s)", "text"],
        ["ironing_flow", "Ironing Flow (%)", "text"],
        ["ironing_spacing", "Ironing Line Spacing (mm)", "text"],
        ["ironing_angle", "Ironing Angle (°)", "text"],
        ["wall_generator", "Wall Generator (arachne / classic)", "text"],
        ["wall_transition_length", "Arachne Wall Transition Length (%)", "text"],
        ["wall_transition_filter_deviation", "Arachne Transition Filter Margin (%)", "text"],
        ["wall_transition_angle", "Arachne Transition Threshold Angle (°)", "text"],
        ["wall_distribution_count", "Arachne Transitioning Wall Count", "text"],
        ["min_bead_width", "Min Wall Width (%)", "text"],
        ["initial_layer_min_bead_width", "First Layer Min Wall Width (%)", "text"],
        ["min_feature_size", "Min Feature Size (%)", "text"],
        ["wall_sequence", "Wall Printing Order (inner/outer / outer/inner)", "text"],
        ["wall_direction", "Wall Direction (auto / ccw / cw)", "text"],
        ["is_infill_first", "Print Infill Before Walls", "bool"],
        ["only_one_wall_top", "Only One Wall on Top Surfaces", "bool"],
        ["only_one_wall_first_layer", "Only One Wall on First Layer", "bool"],
        ["min_width_top_surface", "One Wall Threshold (%)", "text"],
        ["bridge_flow", "Bridge Flow Ratio", "text"],
        ["internal_bridge_flow", "Internal Bridge Flow Ratio", "text"],
        ["bridge_density", "Bridge Density (%)", "text"],
        ["thick_bridges", "Thick Bridges", "bool"],
        ["thick_internal_bridges", "Thick Internal Bridges", "bool"],
        ["dont_filter_internal_bridges", "Filter Out Small Internal Bridges", "text"],
        ["bridge_angle", "Bridge Direction (°)", "text"],
        ["max_bridge_length", "Max Bridge Length (mm)", "text"],
        ["counterbore_hole_bridging", "Counterbore Hole Bridging", "text"],
        ["detect_overhang_wall", "Detect Overhang Walls", "bool"],
        ["make_overhang_printable", "Make Overhangs Printable", "bool"],
        ["make_overhang_printable_angle", "Printable Overhang Max Angle (°)", "text"],
        ["make_overhang_printable_hole_size", "Printable Overhang Max Hole Area (mm²)", "text"],
        ["extra_perimeters_on_overhangs", "Extra Perimeters on Overhangs", "bool"],
        ["overhang_reverse", "Reverse on Even / Odd Overhangs", "bool"],
        ["overhang_reverse_internal_only", "Reverse Internal Only", "bool"],
        ["overhang_reverse_threshold", "Reverse Overhang Threshold", "text"],
        ["compatible_printers", "Compatible Printers", "text"],
        ["compatible_printers_condition", "Compatible Printers Condition", "text"]
      ]
    },
    {
      id: "strength",
      title: "Strength",
      fields: [
        ["wall_loops", "Wall Loops", "text"],
        ["alternate_extra_wall", "Alternate Extra Wall", "bool"],
        ["detect_thin_wall", "Detect Thin Walls", "bool"],
        ["top_shell_layers", "Top Shell Layers", "text"],
        ["top_shell_thickness", "Top Shell Thickness (mm)", "text"],
        ["bottom_shell_layers", "Bottom Shell Layers", "text"],
        ["bottom_shell_thickness", "Bottom Shell Thickness (mm)", "text"],
        ["top_surface_pattern", "Top Surface Pattern", "text"],
        ["bottom_surface_pattern", "Bottom Surface Pattern", "text"],
        ["internal_solid_infill_pattern", "Internal Solid Infill Pattern", "text"],
        ["ensure_vertical_shell_thickness", "Ensure Vertical Shell Thickness", "text"],
        ["detect_narrow_internal_solid_infill", "Detect Narrow Internal Solid Infill", "bool"],
        ["top_solid_infill_flow_ratio", "Top Surface Flow Ratio", "text"],
        ["bottom_solid_infill_flow_ratio", "Bottom Surface Flow Ratio", "text"],
        ["sparse_infill_density", "Sparse Infill Density (%)", "text"],
        ["sparse_infill_pattern", "Sparse Infill Pattern", "text"],
        ["infill_direction", "Infill Direction (°)", "text"],
        ["solid_infill_direction", "Solid Infill Direction (°)", "text"],
        ["rotate_solid_infill_direction", "Rotate Solid Infill Direction", "bool"],
        ["infill_wall_overlap", "Infill / Wall Overlap (%)", "text"],
        ["top_bottom_infill_wall_overlap", "Top/Bottom Solid Infill / Wall Overlap (%)", "text"],
        ["infill_anchor", "Maximum Length of Infill Anchor (% or mm)", "text"],
        ["infill_anchor_max", "Maximum Infill Anchor Distance (mm)", "text"],
        ["minimum_sparse_infill_area", "Minimum Sparse Infill Threshold (mm²)", "text"],
        ["infill_combination", "Infill Combination (Multi-Line)", "bool"],
        ["reduce_infill_retraction", "Reduce Infill Retraction", "bool"],
        ["align_infill_direction_to_model", "Align Infill Direction to Model", "bool"],
        ["symmetric_infill_y_axis", "Symmetric Infill Y Axis", "bool"],
        ["filter_out_gap_fill", "Filter Out Tiny Gaps", "text"],
        ["gap_fill_target", "Apply Gap Fill", "text"],
        ["small_area_infill_flow_compensation", "Small Area Flow Compensation", "bool"],
        ["small_area_infill_flow_compensation_model", "Small Area Flow Compensation Curve", "text"]
      ]
    },
    {
      id: "speed",
      title: "Speed",
      fields: [
        ["initial_layer_speed", "First Layer Speed (mm/s)", "text"],
        ["initial_layer_infill_speed", "First Layer Infill Speed (mm/s)", "text"],
        ["initial_layer_travel_speed", "First Layer Travel Speed (mm/s or %)", "text"],
        ["outer_wall_speed", "Outer Wall Speed (mm/s)", "text"],
        ["inner_wall_speed", "Inner Wall Speed (mm/s)", "text"],
        ["small_perimeter_speed", "Small Perimeters Speed (mm/s or %)", "text"],
        ["small_perimeter_threshold", "Small Perimeters Threshold (mm)", "text"],
        ["sparse_infill_speed", "Sparse Infill Speed (mm/s)", "text"],
        ["internal_solid_infill_speed", "Internal Solid Infill Speed (mm/s)", "text"],
        ["top_surface_speed", "Top Surface Speed (mm/s)", "text"],
        ["gap_infill_speed", "Gap Infill Speed (mm/s)", "text"],
        ["support_speed", "Support Speed (mm/s)", "text"],
        ["support_interface_speed", "Support Interface Speed (mm/s)", "text"],
        ["bridge_speed", "Bridge Speed (mm/s)", "text"],
        ["internal_bridge_speed", "Internal Bridge Speed (mm/s or %)", "text"],
        ["skirt_speed", "Skirt Speed (mm/s)", "text"],
        ["travel_speed", "Travel Speed (mm/s)", "text"],
        ["travel_speed_z", "Z Travel Speed (mm/s)", "text"],
        ["enable_overhang_speed", "Slow Down for Overhangs", "bool"],
        ["overhang_speed_classic", "Classic Overhang Speed Mode", "bool"],
        ["overhang_1_4_speed", "Overhang Speed 10% - 25% (mm/s or %)", "text"],
        ["overhang_2_4_speed", "Overhang Speed 25% - 50% (mm/s or %)", "text"],
        ["overhang_3_4_speed", "Overhang Speed 50% - 75% (mm/s or %)", "text"],
        ["overhang_4_4_speed", "Overhang Speed 75% - 100% (mm/s or %)", "text"],
        ["overhang_totally_speed", "Bridge / 100% Overhang Speed (mm/s)", "text"],
        ["slow_down_layers", "Slow Down for First X Layers", "text"],
        ["slowdown_for_curled_perimeters", "Slow Down for Curled Perimeters", "bool"],
        ["z_direction_outwall_speed_continuous", "Z-Direction Outer Wall Speed Continuous", "bool"],
        ["smooth_speed_discontinuity_area", "Smooth Speed Discontinuity Area", "text"],
        ["smooth_coefficient", "Smooth Speed Coefficient", "text"],
        ["max_volumetric_extrusion_rate_slope", "Max Volumetric Speed Slope (mm³/s/mm)", "text"],
        ["max_volumetric_extrusion_rate_slope_segment_length", "Max Volumetric Slope Segment (mm)", "text"],
        ["default_acceleration", "Normal Printing Acceleration (mm/s²)", "text"],
        ["outer_wall_acceleration", "Outer Wall Acceleration (mm/s²)", "text"],
        ["inner_wall_acceleration", "Inner Wall Acceleration (mm/s²)", "text"],
        ["initial_layer_acceleration", "First Layer Acceleration (mm/s²)", "text"],
        ["initial_layer_travel_acceleration", "First Layer Travel Acceleration (mm/s²)", "text"],
        ["top_surface_acceleration", "Top Surface Acceleration (mm/s²)", "text"],
        ["sparse_infill_acceleration", "Sparse Infill Acceleration (mm/s² or %)", "text"],
        ["internal_solid_infill_acceleration", "Internal Solid Infill Acceleration (%)", "text"],
        ["travel_acceleration", "Travel Acceleration (mm/s²)", "text"],
        ["bridge_acceleration", "Bridge Acceleration (mm/s² or %)", "text"],
        ["accel_to_decel_enable", "Enable Accel_to_Decel (Minimum Cruise Ratio)", "bool"],
        ["accel_to_decel_factor", "Accel_to_Decel Factor (%)", "text"],
        ["default_jerk", "Default Jerk (mm/s)", "text"],
        ["outer_wall_jerk", "Outer Wall Jerk (mm/s)", "text"],
        ["inner_wall_jerk", "Inner Wall Jerk (mm/s)", "text"],
        ["infill_jerk", "Infill Jerk (mm/s)", "text"],
        ["top_surface_jerk", "Top Surface Jerk (mm/s)", "text"],
        ["initial_layer_jerk", "First Layer Jerk (mm/s)", "text"],
        ["travel_jerk", "Travel Jerk (mm/s)", "text"]
      ]
    },
    {
      id: "support",
      title: "Support",
      fields: [
        ["enable_support", "Enable Support", "bool"],
        ["support_type", "Support Type (normal(auto) / tree(auto))", "text"],
        ["support_style", "Support Style (default / grid / snug / tree_slim / tree_strong / tree_hybrid)", "text"],
        ["support_threshold_angle", "Threshold Angle (°)", "text"],
        ["support_on_build_plate_only", "On Build Plate Only", "bool"],
        ["support_critical_regions_only", "Support Critical Regions Only", "bool"],
        ["support_remove_small_overhang", "Remove Small Overhangs", "bool"],
        ["enforce_support_layers", "Enforce Support for First N Layers", "text"],
        ["independent_support_layer_height", "Independent Support Layer Height", "bool"],
        ["bridge_no_support", "Don't Support Bridges", "bool"],
        ["support_expansion", "First Layer Expansion / Support Expansion (mm)", "text"],
        ["minimum_support_area", "Minimum Support Area (mm²)", "text"],
        ["support_top_z_distance", "Top Z Distance (mm)", "text"],
        ["support_bottom_z_distance", "Bottom Z Distance (mm)", "text"],
        ["support_object_xy_distance", "Support / Object XY Distance (mm)", "text"],
        ["support_object_first_layer_gap", "Support / Object First Layer Gap (mm)", "text"],
        ["support_xy_overrides_z", "Z / XY Priority", "text"],
        ["support_base_pattern", "Base Pattern", "text"],
        ["support_base_pattern_spacing", "Base Pattern Spacing (mm)", "text"],
        ["support_angle", "Pattern Angle (°)", "text"],
        ["support_interface_top_layers", "Top Interface Layers", "text"],
        ["support_interface_bottom_layers", "Bottom Interface Layers", "text"],
        ["support_interface_pattern", "Interface Pattern", "text"],
        ["support_interface_spacing", "Top Interface Spacing (mm)", "text"],
        ["support_bottom_interface_spacing", "Bottom Interface Spacing (mm)", "text"],
        ["support_interface_loop_pattern", "Normal Support Expansion / Loop Pattern", "bool"],
        ["support_interface_not_for_body", "Support Interface Only", "bool"],
        ["support_interface_min_area", "Interface Min Area (mm²)", "text"],
        ["support_ironing", "Ironing Support Interface", "bool"],
        ["support_ironing_pattern", "Support Ironing Pattern", "text"],
        ["support_ironing_flow", "Support Ironing Flow (%)", "text"],
        ["support_ironing_spacing", "Support Ironing Spacing (mm)", "text"],
        ["tree_support_branch_angle", "Tree Support Branch Angle (°)", "text"],
        ["tree_support_branch_angle_organic", "Organic Branch Angle (°)", "text"],
        ["tree_support_branch_distance", "Tree Support Branch Distance (mm)", "text"],
        ["tree_support_branch_distance_organic", "Organic Branch Distance (mm)", "text"],
        ["tree_support_branch_diameter", "Tree Support Branch Diameter (mm)", "text"],
        ["tree_support_branch_diameter_organic", "Organic Branch Diameter (mm)", "text"],
        ["tree_support_branch_diameter_angle", "Branch Diameter Angle (°)", "text"],
        ["tree_support_branch_diameter_double_wall", "Double Wall Branch Diameter (mm)", "text"],
        ["tree_support_tip_diameter", "Tip Diameter (mm)", "text"],
        ["tree_support_top_rate", "Tree Support Top Rate (%)", "text"],
        ["tree_support_wall_count", "Tree Support Wall Loops", "text"],
        ["tree_support_adaptive_layer_height", "Adaptive Tree Layer Height", "bool"],
        ["tree_support_auto_brim", "Auto Brim for Tree Support", "bool"],
        ["tree_support_brim_width", "Tree Support Brim Width (mm)", "text"],
        ["raft_layers", "Raft Layers", "text"],
        ["raft_contact_distance", "Raft Contact Z Distance (mm)", "text"],
        ["raft_expansion", "Raft Expansion (mm)", "text"],
        ["raft_first_layer_density", "Raft First Layer Density (%)", "text"],
        ["raft_first_layer_expansion", "Raft First Layer Expansion (mm)", "text"]
      ]
    },
    {
      id: "multimaterial",
      title: "Multimaterial",
      fields: [
        ["enable_prime_tower", "Enable Prime Tower", "bool"],
        ["prime_tower_width", "Prime Tower Width (mm)", "text"],
        ["prime_volume", "Prime Volume (mm³)", "text"],
        ["prime_tower_brim_width", "Prime Tower Brim Width (mm)", "text"],
        ["wipe_tower_bridging", "Max Bridging Distance on Wipe Tower (mm)", "text"],
        ["wipe_tower_cone_angle", "Stabilization Cone Apex Angle (°)", "text"],
        ["wipe_tower_extra_flow", "Extra Flow for Purge (%)", "text"],
        ["wipe_tower_extra_spacing", "Line Width / Spacing on Wipe Tower (%)", "text"],
        ["wipe_tower_filament", "Filament for Wipe Tower Perimeter", "text"],
        ["wipe_tower_max_purge_speed", "Max Purge Speed on Wipe Tower (mm/s)", "text"],
        ["wipe_tower_no_sparse_layers", "No Sparse Layers (Minimize Wipe Tower)", "bool"],
        ["wipe_tower_rotation_angle", "Wipe Tower Rotation Angle (°)", "text"],
        ["wiping_volumes_extruders", "Wiping Volumes Extruders Matrix", "text"],
        ["flush_into_infill", "Flush into Objects' Infill", "bool"],
        ["flush_into_objects", "Flush into This Object", "bool"],
        ["flush_into_support", "Flush into Objects' Support", "bool"],
        ["purge_in_prime_tower", "Purge in Prime Tower", "bool"],
        ["wall_filament", "Filament for Wall", "text"],
        ["sparse_infill_filament", "Filament for Infill", "text"],
        ["solid_infill_filament", "Filament for Solid Infill", "text"],
        ["support_filament", "Filament for Support Base", "text"],
        ["support_interface_filament", "Filament for Support Interface", "text"],
        ["single_extruder_multi_material_priming", "Single Extruder MMU Priming", "bool"],
        ["ooze_prevention", "Ooze Prevention Shield", "bool"],
        ["standby_temperature_delta", "Temperature Variation / Standby Delta (°C)", "text"],
        ["preheat_time", "Preheat Time (s)", "text"],
        ["preheat_steps", "Preheat Steps", "text"],
        ["preheat_temperature_delta", "Preheat Temp Delta (°C)", "text"],
        ["interface_shells", "Interface Shells", "bool"],
        ["interlocking_beam", "Use Beam Interlocking", "bool"],
        ["interlocking_beam_layer_count", "Interlocking Layer Count", "text"],
        ["interlocking_beam_width", "Interlocking Beam Width (mm)", "text"],
        ["interlocking_boundary_avoidance", "Interlocking Boundary Avoidance (mm)", "text"],
        ["interlocking_depth", "Interlocking Depth (Layers)", "text"],
        ["interlocking_orientation", "Interlocking Direction (°)", "text"],
        ["mmu_segmented_region_interlocking_depth", "MMU Segmented Interlocking Depth (mm)", "text"],
        ["mmu_segmented_region_max_width", "MMU Segmented Max Width (mm)", "text"]
      ]
    },
    {
      id: "others",
      title: "Others",
      fields: [
        ["skirt_type", "Skirt Type (combined / h_skirt)", "text"],
        ["skirt_loops", "Skirt Loops", "text"],
        ["skirt_distance", "Skirt Distance (mm)", "text"],
        ["skirt_height", "Skirt Height (Layers)", "text"],
        ["min_skirt_length", "Minimum Skirt Length (mm)", "text"],
        ["draft_shield", "Draft Shield (disabled / limited / enabled)", "text"],
        ["brim_type", "Brim Type (auto_brim / outer_only / inner_only / no_brim / mouse_ear)", "text"],
        ["brim_width", "Brim Width (mm)", "text"],
        ["brim_object_gap", "Brim-Object Gap (mm)", "text"],
        ["brim_ears_max_angle", "Brim Ears Max Angle (°)", "text"],
        ["brim_ears_detection_length", "Brim Ears Detection Length (mm)", "text"],
        ["fuzzy_skin", "Fuzzy Skin (none / external / all / allwalls)", "text"],
        ["fuzzy_skin_first_layer", "Fuzzy Skin on First Layer", "bool"],
        ["fuzzy_skin_mode", "Fuzzy Skin Mode (displacement / extrusion)", "text"],
        ["fuzzy_skin_noise_type", "Fuzzy Skin Noise Type (classic / perlin / billow / ridged / voronoi)", "text"],
        ["fuzzy_skin_thickness", "Fuzzy Skin Thickness (mm)", "text"],
        ["fuzzy_skin_point_distance", "Fuzzy Skin Point Distance (mm)", "text"],
        ["fuzzy_skin_scale", "Fuzzy Skin Noise Scale", "text"],
        ["fuzzy_skin_octaves", "Fuzzy Skin Noise Octaves", "text"],
        ["fuzzy_skin_persistence", "Fuzzy Skin Noise Persistence", "text"],
        ["spiral_mode", "Spiral Vase Mode", "bool"],
        ["spiral_mode_smooth", "Smooth Spiral Mode", "bool"],
        ["spiral_mode_max_xy_smoothing", "Max XY Smoothing (%)", "text"],
        ["filename_format", "Output Filename Format", "text"],
        ["exclude_object", "Exclude Objects (Klipper [exclude_object])", "bool"],
        ["gcode_label_objects", "Label Objects", "bool"],
        ["gcode_comments", "Verbose G-code Comments", "bool"],
        ["gcode_add_line_number", "Add Line Numbers to G-code", "bool"],
        ["print_sequence", "Print Sequence (by layer / by object)", "text"],
        ["print_order", "Object Print Order", "text"],
        ["timelapse_type", "Timelapse Type (0 Traditional / 1 Smooth / -1 Off)", "text"],
        ["reduce_crossing_wall", "Avoid Crossing Walls", "bool"],
        ["max_travel_detour_distance", "Max Detour Length (mm or %)", "text"],
        ["print_flow_ratio", "Global Print Flow Ratio", "text"]
      ]
    }
  ]
};

const state = {
  activeTab: "machine",
  activeSubTab: {machine: "basic", filament: "basic", process: "quality"},
  originFilter: "all",
  filterText: "",
  sourceDir: "",
  targetDir: "",
  profiles: {machine: [], filament: [], process: []},
  selectedIdx: {machine: 0, filament: 0, process: 0},
  report: []
};

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function updateCounts() {
  document.getElementById("cnt-machine").textContent = state.profiles.machine.length;
  document.getElementById("cnt-filament").textContent = state.profiles.filament.length;
  document.getElementById("cnt-process").textContent = state.profiles.process.length;
  document.getElementById("cnt-report").textContent = state.report.length;
}

function renderList() {
  const lp = document.getElementById("listPane");
  if (state.activeTab === "report") {
    lp.style.display = "none";
    return;
  }
  lp.style.display = "block";
  const titles = {machine: "Machine Profiles", filament: "Filament Profiles", process: "Process Profiles"};
  document.getElementById("listHead").textContent = titles[state.activeTab];

  const host = document.getElementById("profileList");
  host.innerHTML = "";
  const arr = state.profiles[state.activeTab] || [];
  if (!arr.length) {
    host.innerHTML = '<div style="color:var(--muted);font-size:12px;padding:6px;">No profiles found in this category.</div>';
    return;
  }
  const activeIdx = state.selectedIdx[state.activeTab] || 0;
  arr.forEach((p, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "prof-item" + (idx === activeIdx ? " active" : "");
    const nm = (p.values && p.values.name) || p.name || "Untitled";
    const inh = (p.values && p.values.inherits) || p.inherits || "Standalone";
    btn.innerHTML = `<div class="prof-name">${escapeHtml(nm)}</div><div class="prof-sub">${escapeHtml(inh)}</div>`;
    btn.onclick = () => {
      state.selectedIdx[state.activeTab] = idx;
      renderList();
      renderEditor();
    };
    host.appendChild(btn);
  });
}

function renderFieldControl(key, label, type, val, origin) {
  const safeVal = val ?? "";
  const isCreality = origin === "creality";
  const rowCls = isCreality ? "origin-creality" : "origin-orca";
  const badgeHtml = isCreality
    ? `<span class="badge-mini badge-creality">CREALITY</span>`
    : `<span class="badge-mini badge-orca">ORCA</span>`;

  if (type === "gcode") {
    return `<div class="field-gcode ${rowCls}">
      <div class="field-gcode-head">
        <span class="field-title" title="${escapeHtml(label)}">${escapeHtml(label)}</span>
        <div class="field-sub">${badgeHtml}<code class="field-key">${escapeHtml(key)}</code></div>
      </div>
      <textarea data-key="${escapeHtml(key)}">${escapeHtml(safeVal)}</textarea>
    </div>`;
  }

  let controlHtml = "";
  if (type === "bool") {
    const isOn = String(safeVal).trim() === "1" || String(safeVal).toLowerCase() === "true";
    controlHtml = `<select data-key="${escapeHtml(key)}">
      <option value="1" ${isOn ? "selected" : ""}>Enabled (1)</option>
      <option value="0" ${!isOn ? "selected" : ""}>Disabled (0)</option>
    </select>`;
  } else {
    controlHtml = `<input data-key="${escapeHtml(key)}" type="text" value="${escapeHtml(safeVal)}">`;
  }

  return `<div class="field-row ${rowCls}">
    <div class="field-meta">
      <div class="field-title" title="${escapeHtml(label)}">${escapeHtml(label)}</div>
      <div class="field-sub">${badgeHtml}<code class="field-key" title="${escapeHtml(key)}">${escapeHtml(key)}</code></div>
    </div>
    <div class="field-control">${controlHtml}</div>
  </div>`;
}

function bindEditorInputs(prof) {
  document.querySelectorAll("#editorScroll [data-key]").forEach(el => {
    el.oninput = el.onchange = () => {
      const k = el.dataset.key;
      prof.values[k] = el.value;
      if (prof.origins) prof.origins[k] = "orca";
      if (k === "name") {
        prof.name = el.value;
        renderList();
      } else if (k === "inherits") {
        prof.inherits = el.value;
        renderList();
      } else if (k === "bed_x" || k === "bed_y") {
        const bx = parseFloat(prof.values.bed_x) || 220;
        const by = parseFloat(prof.values.bed_y) || 220;
        prof.values.printable_area = `0x0, ${bx}x0, ${bx}x${by}, 0x${by}`;
        const paInput = document.querySelector('#editorScroll [data-key="printable_area"]');
        if (paInput) paInput.value = prof.values.printable_area;
      }
    };
  });
}

function buildExtraFieldsSection(cat, prof) {
  const sections = SCHEMA[cat] || [];
  const known = new Set();
  sections.forEach(s => s.fields.forEach(f => known.add(f[0])));
  const extras = [];
  Object.keys(prof.values || {}).sort().forEach(k => {
    if (!known.has(k)) {
      const isGcode = (k.endsWith("_gcode") && k !== "emit_machine_limits_to_gcode") || k === "filament_notes";
      const tp = isGcode ? "gcode" : "text";
      extras.push([k, k.replace(/_/g, " "), tp]);
    }
  });
  return {id: "extra", title: `Additional Profile Keys (${extras.length})`, fields: extras};
}

function renderSubTabs(cat, prof) {
  const bar = document.getElementById("subnavBar");
  const leg = document.getElementById("legendBar");
  if (cat === "report" || !prof) {
    bar.style.display = "none";
    leg.style.display = "none";
    return [];
  }
  bar.style.display = "flex";
  leg.style.display = "flex";
  const baseSections = SCHEMA[cat] || [];
  const extraSec = buildExtraFieldsSection(cat, prof);
  const allSections = extraSec.fields.length ? [...baseSections, extraSec, {id: "all", title: "All Settings", fields: []}] : [...baseSections, {id: "all", title: "All Settings", fields: []}];

  if (!allSections.some(s => s.id === state.activeSubTab[cat])) {
    state.activeSubTab[cat] = allSections[0].id;
  }

  const host = document.getElementById("subtabHost");
  host.innerHTML = "";
  allSections.forEach(sec => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "subtab-btn" + (state.activeSubTab[cat] === sec.id && !state.filterText ? " active" : "");
    btn.textContent = sec.title;
    btn.onclick = () => {
      state.activeSubTab[cat] = sec.id;
      state.filterText = "";
      document.getElementById("fieldFilterInput").value = "";
      renderEditor();
    };
    host.appendChild(btn);
  });
  return allSections;
}

function renderEditor() {
  const scroll = document.getElementById("editorScroll");
  const cat = state.activeTab;

  if (cat === "report") {
    document.getElementById("subnavBar").style.display = "none";
    document.getElementById("legendBar").style.display = "none";
    if (!state.report.length) {
      scroll.innerHTML = '<div style="color:var(--muted);">No compatibility warnings or conversions logged yet.</div>';
      return;
    }
    let rows = state.report.map(r => {
      const cls = r.status.includes("Orca") ? "tag-conv" : "tag-skip";
      return `<tr><td>${escapeHtml(r.category)}</td><td><code style="color:var(--oc-soft);">${escapeHtml(r.field)}</code></td><td><span class="tag ${cls}">${escapeHtml(r.status)}</span></td><td>${escapeHtml(r.detail)}</td></tr>`;
    }).join("");
    scroll.innerHTML = `<h3 style="margin-top:0;color:var(--oc);">Compatibility &amp; Migration Report</h3>
      <table class="rep-table"><thead><tr><th>Category</th><th>Field / Mapping</th><th>Status</th><th>Notes</th></tr></thead><tbody>${rows}</tbody></table>`;
    return;
  }

  const arr = state.profiles[cat] || [];
  const idx = state.selectedIdx[cat] || 0;
  const prof = arr[idx];
  const allSections = renderSubTabs(cat, prof);
  if (!prof) {
    scroll.innerHTML = '<div style="color:var(--muted);padding:20px 0;">Select a Creality Print folder containing profiles, or pick a category tab above.</div>';
    return;
  }

  const q = state.filterText.trim().toLowerCase();
  const activeSub = state.activeSubTab[cat];
  const sectionsToRender = (q || activeSub === "all")
    ? allSections.filter(s => s.id !== "all")
    : allSections.filter(s => s.id === activeSub);

  const originsMap = prof.origins || {};
  let html = "";
  sectionsToRender.forEach(sec => {
    const matching = sec.fields.filter(([key, label]) => {
      const orig = originsMap[key] || "orca";
      if (state.originFilter !== "all" && orig !== state.originFilter) return false;
      if (!q) return true;
      const valStr = String(prof.values[key] ?? "").toLowerCase();
      return key.toLowerCase().includes(q) || label.toLowerCase().includes(q) || T(label).toLowerCase().includes(q) || valStr.includes(q);
    });
    if (!matching.length) return;
    html += `<div class="section-title">${escapeHtml(sec.title)}</div><div class="grid-fields">`;
    matching.forEach(([key, label, type]) => {
      const orig = originsMap[key] || "orca";
      html += renderFieldControl(key, label, type, prof.values[key] ?? "", orig);
    });
    html += `</div>`;
  });

  if (!html) {
    html = `<div style="color:var(--muted);padding:20px 0;">No fields matched your current filter. Click "All Settings" or clear the search box above.</div>`;
  }
  scroll.innerHTML = html;
  bindEditorInputs(prof);
}

document.getElementById("fieldFilterInput").oninput = (e) => {
  state.filterText = e.target.value || "";
  renderEditor();
};

document.querySelectorAll(".origin-pill").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll(".origin-pill").forEach(x => x.classList.remove("active"));
    btn.classList.add("active");
    state.originFilter = btn.dataset.origin || "all";
    renderEditor();
  };
});

document.querySelectorAll(".cat-tab").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll(".cat-tab").forEach(x => x.classList.remove("active"));
    btn.classList.add("active");
    state.activeTab = btn.dataset.tab;
    document.getElementById("footerBtns").style.display = state.activeTab === "report" ? "none" : "flex";
    renderList();
    renderEditor();
  };
});

document.getElementById("browseBtn").onclick = () => orca.postMessage({action: "browse_folder"});
document.getElementById("scanBtn").onclick = () => {
  orca.postMessage({action: "scan_folder", path: document.getElementById("sourcePathInput").value.trim()});
};

document.getElementById("saveSelectedBtn").onclick = () => {
  const cat = state.activeTab;
  if (cat === "report") return;
  const prof = (state.profiles[cat] || [])[state.selectedIdx[cat] || 0];
  if (!prof) {
    document.getElementById("statusMsg").textContent = "No profile selected to import.";
    return;
  }
  document.getElementById("statusMsg").textContent = `Writing ${prof.name} to OrcaSlicer...`;
  orca.postMessage({action: "save_import", category: cat, profile: prof});
};

document.getElementById("saveCategoryBtn").onclick = () => {
  const cat = state.activeTab;
  if (cat === "report") return;
  const list = state.profiles[cat] || [];
  if (!list.length) {
    document.getElementById("statusMsg").textContent = "No profiles in this category to import.";
    return;
  }
  document.getElementById("statusMsg").textContent = `Writing all ${list.length} ${cat} profiles to OrcaSlicer...`;
  orca.postMessage({action: "save_import_all", category: cat, profiles: list});
};

orca.onMessage(msg => {
  if (rlI18nMessage(msg)) return;
  if (msg.type === "scan_result") {
    state.sourceDir = msg.sourceDir || "";
    state.targetDir = msg.targetDir || "";
    document.getElementById("sourcePathInput").value = state.sourceDir;
    state.profiles = msg.profiles || {machine: [], filament: [], process: []};
    state.report = msg.report || [];
    state.selectedIdx = {machine: 0, filament: 0, process: 0};
    updateCounts();
    renderList();
    renderEditor();
    const st = document.getElementById("statusMsg");
    if (msg.error) {
      st.textContent = msg.error;
      st.style.color = "var(--danger)";
    } else {
      const tot = state.profiles.machine.length + state.profiles.filament.length + state.profiles.process.length;
      st.textContent = `Loaded ${tot} profiles into memory buffer. Target: ${state.targetDir}`;
      st.style.color = "var(--creality)";
    }
  } else if (msg.type === "save_result") {
    const st = document.getElementById("statusMsg");
    st.textContent = msg.error || msg.message || "Saved!";
    st.style.color = msg.error ? "var(--danger)" : "var(--oc)";
  }
});

orca.postMessage({action: "ready"});
</script>
<script>
// ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
// The button in <span id="rlMoreBox">. The page sends only a plugin id; the plugin's Python opens its page.
(function () {
    const LIST = [
        ["56485060-8704-482c-bc19-b7a6ab3368df", "Cloud Uploader for Creality", "Send sliced G-code to Creality Cloud and start the print.", "Envie o G-code fatiado para a Creality Cloud e inicie a impressão."],
        ["58125aac-0db4-4f11-891a-692891cb2708", "Model Browser for Creality Cloud", "Search Creality Cloud and put models on your plate.", "Pesquise na Creality Cloud e coloque modelos na placa."],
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
</body>
</html>
"""


# ------------------------------------------------------------------
# OrcaSlicer Plugin Capability (Main-Thread + Pre-Approved Targets)
# ------------------------------------------------------------------

if orca is not None:
    class CrealityProfileBridgePage(orca.pages.PagesPluginCapabilityBase):
        def get_name(self):
            return "Profile Bridge"

        def get_icon(self):
            try:
                icon = Path(orca.host.plugin.storage()) / "creality_profile_bridge_v1.svg"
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
            if not isinstance(data, dict):
                return
            if more_plugins_on_message(data):
                return
            if i18n_on_message(self, data):
                return
            action = data.get("action")
            target_dir = get_orcaslicer_user_dir()

            if action == "ready":
                if _BOOT_SCAN_PAYLOAD is not None:
                    self.post_message(_BOOT_SCAN_PAYLOAD)
                    return
                det = auto_detect_creality_source()
                if det["found"]:
                    scanned = scan_creality_profiles(det["source_dir"])
                    self.post_message({
                        "type": "scan_result",
                        "sourceDir": det["source_dir"],
                        "targetDir": target_dir,
                        "profiles": {
                            "machine": scanned["machine"],
                            "filament": scanned["filament"],
                            "process": scanned["process"],
                        },
                        "report": scanned["report"],
                    })
                else:
                    self.post_message({
                        "type": "scan_result",
                        "sourceDir": det["root"],
                        "targetDir": target_dir,
                        "profiles": {"machine": [], "filament": [], "process": []},
                        "report": [],
                        "error": "No Creality Print folder auto-detected. Click 'Select Creality Print Folder' to browse manually.",
                    })

            elif action == "browse_folder":
                chosen = browse_for_folder_native("Select Creality Print Folder")
                if not chosen:
                    return
                try:
                    resolved = resolve_user_chosen_source(chosen)
                    scanned = scan_creality_profiles(resolved)
                    self.post_message({
                        "type": "scan_result",
                        "sourceDir": resolved,
                        "targetDir": target_dir,
                        "profiles": {
                            "machine": scanned["machine"],
                            "filament": scanned["filament"],
                            "process": scanned["process"],
                        },
                        "report": scanned["report"],
                    })
                except Exception as exc:
                    self.post_message({
                        "type": "scan_result",
                        "sourceDir": chosen,
                        "targetDir": target_dir,
                        "profiles": {"machine": [], "filament": [], "process": []},
                        "report": [],
                        "error": f"Scan failed: {exc}",
                    })

            elif action == "scan_folder":
                raw_path = str(data.get("path") or "").strip()
                if not raw_path:
                    return
                try:
                    resolved = resolve_user_chosen_source(raw_path)
                    scanned = scan_creality_profiles(resolved)
                    self.post_message({
                        "type": "scan_result",
                        "sourceDir": resolved,
                        "targetDir": target_dir,
                        "profiles": {
                            "machine": scanned["machine"],
                            "filament": scanned["filament"],
                            "process": scanned["process"],
                        },
                        "report": scanned["report"],
                    })
                except Exception as exc:
                    self.post_message({
                        "type": "scan_result",
                        "sourceDir": raw_path,
                        "targetDir": target_dir,
                        "profiles": {"machine": [], "filament": [], "process": []},
                        "report": [],
                        "error": f"Scan failed: {exc}",
                    })

            elif action == "save_import":
                cat = str(data.get("category") or "")
                prof = data.get("profile")
                if cat not in ("machine", "filament", "process") or not isinstance(prof, dict):
                    self.post_message({"type": "save_result", "error": "Invalid profile payload."})
                    return
                try:
                    out_path = export_profile_to_orcaslicer(cat, prof, target_dir)
                    self.post_message({
                        "type": "save_result",
                        "message": f"Saved & Imported '{prof.get('name')}' -> {out_path} (Restart OrcaSlicer or refresh presets to see it).",
                    })
                except Exception as exc:
                    self.post_message({"type": "save_result", "error": f"Export failed: {exc}"})

            elif action == "save_import_all":
                cat = str(data.get("category") or "")
                profs = data.get("profiles")
                if cat not in ("machine", "filament", "process") or not isinstance(profs, list):
                    self.post_message({"type": "save_result", "error": "Invalid batch payload."})
                    return
                try:
                    count = 0
                    for prof in profs:
                        if isinstance(prof, dict):
                            export_profile_to_orcaslicer(cat, prof, target_dir)
                            count += 1
                    self.post_message({
                        "type": "save_result",
                        "message": f"Saved & Imported {count} {cat} profile(s) -> {os.path.join(target_dir, cat)} (Restart OrcaSlicer to see them).",
                    })
                except Exception as exc:
                    self.post_message({"type": "save_result", "error": f"Batch export failed: {exc}"})


    @orca.plugin
    class CrealityProfileBridgePlugin(orca.base):
        def register_capabilities(self):
            # One approval when OrcaSlicer loads the plugin: each Creality Print folder
            # that exists, plus "<folder>\\*" (the folder and everything inside it).
            # Writing presets goes into OrcaSlicer's own user folder, which needs no permission.
            read_targets = creality_root_fs_targets()
            if read_targets:
                orca.request_permissions(fs_read=read_targets)
            orca.register_capability(CrealityProfileBridgePage)