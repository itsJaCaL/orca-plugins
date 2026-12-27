# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
#
# [tool.orcaslicer.plugin]
# name = "MagForge"
# description = "Find magnet holes, match magnets to your printer's clearance, plan pockets and add the pause to seal magnets in."
# author = "JaCaL"
# version = "1.2.0"
# ///
"""MagForge for OrcaSlicer (v1.2.0).

Detects magnet holes and sealed voids in your models, ranks magnets from an 800+ size library
(plus your own) against your printer's calibrated clearance, plans new or resized pockets
as negative parts, and adds the magnet pauses, park and messages to the G-code.

Plugin type: Pages tab + slicing pipeline. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
Built from the modules in src/magforge by tools/build.py.
"""

from __future__ import annotations

import types as _types

# ==================================================================================================
# magforge/i18n.py
# ==================================================================================================

"""Languages: English (as written) and Portuguese (Brazil).

The block between the "3D RoyaL Lab languages" markers is shared by all of 3D RoyaL Lab's plugins (copied
from _shared/i18n_block.py; keep it identical). The pages (ui/app.html, ui/dock.html) translate themselves
from PT_BR; the Python side uses tr() only for OrcaSlicer pop-ups. Logs stay in English.
tests/test_language.py checks nothing is missing.
"""

orca = None  # set by plugin.py (the only module that imports orca)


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
# (G-code, Orca's menu names, file and printer names) as they are. tests/test_language.py checks nothing is missing.
PT_BR = {
    "Starting…": "Iniciando…",
    "Read the plate from OrcaSlicer again": "Ler a placa do OrcaSlicer de novo",
    "⟳ Reload plate": "⟳ Recarregar placa",
    "Object": "Objeto",
    "Top": "Topo",
    "Front": "Frente",
    "Side": "Lado",
    "Fit": "Ajuste",
    "snug fit": "ajuste justo",
    "loose fit": "ajuste folgado",
    "too tight / none": "apertado demais / nenhum",
    "planned pocket": "cavidade planejada",
    "negative part in Orca": "peça negativa no Orca",
    "Drag to turn · right-drag or Shift-drag to pan · wheel to zoom · click a face to place a pocket (Add tab)": "Arraste para girar · arraste com o botão direito ou com Shift para mover · roda para zoom · clique numa face para colocar uma cavidade (aba Adicionar)",
    "Working…": "Trabalhando…",
    "Detect": "Detectar",
    "Add / Edit": "Adicionar / Editar",
    "Library": "Biblioteca",
    "My Magnets": "Meus ímãs",
    "Calibrate": "Calibrar",
    "Settings": "Configurações",
    "Find magnet holes": "Encontrar furos de ímã",
    "all objects": "todos os objetos",
    "MagForge looks for round, hex and rectangular holes (blind, through, at any angle) and sealed voids, then matches them to magnets with your printer's clearance.": "O MagForge procura furos redondos, sextavados e retangulares (cegos, passantes, em qualquer ângulo) e vazios fechados, e depois os combina com ímãs usando a folga da sua impressora.",
    "Press": "Clique em",
    "Add a pocket": "Adicionar uma cavidade",
    "Magnet:": "Ímã:",
    "Choose…": "Escolher…",
    "Fit:": "Ajuste:",
    "Press-fit": "Pressão",
    "Glue": "Cola",
    "Sealed": "Selado",
    "Side slot": "Fenda lateral",
    "press-fit": "pressão",
    "glue": "cola",
    "sealed": "selado",
    "side slot": "fenda lateral",
    "Click a face in the 3D view.": "Clique numa face na vista 3D.",
    "Options": "Opções",
    "Pocket shape": "Formato da cavidade",
    "hex (vents at corners)": "sextavada (respiros nos cantos)",
    "Turn": "Girar",
    "Cover over magnet": "Cobertura sobre o ímã",
    "Entry chamfer": "Chanfro de entrada",
    "Depth offset": "Ajuste de profundidade",
    "Crush ribs": "Nervuras de pressão",
    "glue channel": "canal de cola",
    "corner vents (rect)": "respiros nos cantos (retangular)",
    "Pole facing out of the face": "Polo voltado para fora da face",
    "not tracked": "não acompanhado",
    "Pockets": "Cavidades",
    "Look for the negative parts in Orca": "Procurar as peças negativas no Orca",
    "Check parts": "Verificar peças",
    "One STL with every selected pocket": "Um STL com todas as cavidades selecionadas",
    "STL of selected": "STL dos selecionados",
    "No pockets yet.": "Nenhuma cavidade ainda.",
    "Search: 6x3, ring, countersunk m3, N52…": "Pesquisar: 6x3, ring, countersunk m3, N52…",
    "all shapes": "todos os formatos",
    "disc": "disco",
    "rod": "cilindro",
    "block": "bloco",
    "cube": "cubo",
    "ring": "anel",
    "sphere": "esfera",
    "arc": "arco",
    "countersunk ring": "anel escareado",
    "countersunk block": "bloco escareado",
    "pot / cup": "pote / copo",
    "any material": "qualquer material",
    "any grade": "qualquer grau",
    "any tag": "qualquer etiqueta",
    "tabletop / wargaming": "jogos de mesa / wargaming",
    "high temperature": "alta temperatura",
    "Magnet": "Ímã",
    "Grade": "Grau",
    "Pull*": "Força*",
    "Show more": "Mostrar mais",
    "* Pull force is a rough estimate on thick steel, not a rating.": "* A força de atração é uma estimativa aproximada sobre aço grosso, não uma especificação.",
    "+ New magnet": "+ Novo ímã",
    "Import JSON/CSV…": "Importar JSON/CSV…",
    "Export JSON": "Exportar JSON",
    "Export CSV": "Exportar CSV",
    "Your magnets are saved in MagForge's data folder and are never changed by catalogue updates.": "Seus ímãs ficam salvos na pasta de dados do MagForge e nunca são alterados pelas atualizações do catálogo.",
    "Clearance now in use (per side)": "Folga em uso agora (por lado)",
    "Round": "Redondo",
    "Rect": "Retangular",
    "From": "Origem",
    "calibrated": "calibrada",
    "calibrated (type)": "calibrada (tipo)",
    "override": "manual",
    "default": "padrão",
    "measured": "medida",
    "Calibration coupon": "Peça de calibração",
    "Holes": "Furos",
    "Make coupon": "Criar peça",
    "Print it, press the magnet into the holes, and pick the number that fits best.": "Imprima, pressione o ímã nos furos e escolha o número que encaixa melhor.",
    "Set clearances by hand": "Definir folgas à mão",
    "Save for this printer": "Salvar para esta impressora",
    "Forget this printer's calibration": "Esquecer a calibração desta impressora",
    "Refresh": "Atualizar",
    "Export text": "Exportar texto",
    "Pauses": "Pausas",
    "Last G-code export": "Última exportação de G-code",
    "Nothing yet.": "Nada ainda.",
    "Pause and pocket options are in": "As opções de pausa e de cavidade ficam em",
    "MagForge adds the pauses to the G-code": "O MagForge adiciona as pausas ao G-code",
    "Just tell me the layers (I add them on Orca's slider)": "Só me diga as camadas (eu as adiciono no controle deslizante do Orca)",
    "show the message on the printer (M117)": "mostrar a mensagem na impressora (M117)",
    "BOM as G-code comments": "Lista de materiais como comentários no G-code",
    "park the head during the pause": "estacionar o cabeçote durante a pausa",
    "after resume: purge": "depois de retomar: purgar",
    "retract": "retração",
    "Printer pause G-code": "G-code de pausa da impressora",
    "Sealed voids": "Vazios fechados",
    "plan sealed voids automatically": "planejar vazios fechados automaticamente",
    "When a model has a hidden void a magnet fits in, MagForge plans it and its pause by itself, every time the plate changes. Off: use Detect and press Use.": "Quando um modelo tem um vazio escondido onde cabe um ímã, o MagForge o planeja junto com a pausa sozinho, toda vez que a placa muda. Desligado: use Detectar e clique em Usar.",
    "Bring back automatic pockets I deleted": "Trazer de volta as cavidades automáticas que apaguei",
    "default cover over sealed magnets": "cobertura padrão sobre ímãs selados",
    "warn when walls are under": "avisar quando as paredes tiverem menos de",
    "show screw holes in Detect": "mostrar furos de parafuso em Detectar",
    "Window": "Janela",
    "side panel in Prepare / Preview": "painel lateral em Preparar / Pré-visualizar",
    "Save settings": "Salvar configurações",
    "{cmd} took too long": "{cmd} demorou demais",
    "Reading the plate…": "Lendo a placa…",
    "The plate is empty. Add a model in OrcaSlicer, then Reload.": "A placa está vazia. Adicione um modelo no OrcaSlicer e depois Recarregue.",
    "{printer} · {filament} · layer {lh} mm (first {fl})": "{printer} · {filament} · camada {lh} mm (primeira {fl})",
    "{printer} · {filament} · layer {lh} mm (first {fl}) · hole compensation {hc} mm (allowed for)": "{printer} · {filament} · camada {lh} mm (primeira {fl}) · compensação de furo {hc} mm (já considerada)",
    "Fix pause G-code": "Corrigir G-code de pausa",
    "The plate changed in OrcaSlicer. Press Reload plate to update the 3D view.": "A placa mudou no OrcaSlicer. Clique em Recarregar placa para atualizar a vista 3D.",
    "Looking for holes…": "Procurando furos…",
    "{n} sealed void(s) planned automatically, with their pauses.": "{n} vazio(s) fechado(s) planejado(s) automaticamente, com as pausas.",
    "fits snug": "encaixe justo",
    "fits loose": "encaixe folgado",
    "too tight": "apertado demais",
    "No magnet-sized holes found.": "Nenhum furo do tamanho de um ímã encontrado.",
    "best:": "melhor:",
    "({c} mm per side)": "({c} mm por lado)",
    "({c} mm per side, {d} mm spare depth)": "({c} mm por lado, {d} mm de profundidade sobrando)",
    "no magnet fits": "nenhum ímã serve",
    "Low-poly ({n} sides): usable Ø{u} (corners at Ø{k})": "Poucos polígonos ({n} lados): Ø útil {u} (cantos em Ø{k})",
    "Nothing on the plate.": "Nada na placa.",
    "Use": "Usar",
    "all {n} matching holes": "todos os {n} furos iguais",
    "see Calibrate": "veja Calibrar",
    "Fits snug": "Encaixe justo",
    "Fits loose": "Encaixe folgado",
    "Too tight": "Apertado demais",
    "{hole} — magnets that fit": "{hole} — ímãs que servem",
    "Clearance per side as printed (your printer's target for {fit}: {c} mm).": "Folga por lado como impresso (o alvo da sua impressora para {fit}: {c} mm).",
    "spare depth": "profundidade sobrando",
    "mm/side": "mm/lado",
    "Use another magnet from the Library…": "Usar outro ímã da Biblioteca…",
    "\"Use\": a snug magnet uses the hole as it is (nothing to add in Orca; a sealed hole gets its pause). Too tight: MagForge plans a bigger pocket. Too loose: a filler part plus a smaller pocket.": "\"Usar\": um ímã justo usa o furo como está (nada a adicionar no Orca; um furo fechado ganha a pausa). Apertado demais: o MagForge planeja uma cavidade maior. Folgado demais: uma peça de preenchimento mais uma cavidade menor.",
    "Pick a magnet and press Use.": "Escolha um ímã e clique em Usar.",
    "Planning…": "Planejando…",
    "{n} hole(s) used as they are. Nothing to add in Orca.": "{n} furo(s) usado(s) como estão. Nada a adicionar no Orca.",
    "{n} pocket(s) planned. Add them in Orca from the cards.": "{n} cavidade(s) planejada(s). Adicione-as no Orca a partir dos cartões.",
    "{n} pocket(s) planned; {f} need a filler part first (see the card). Add them in Orca from the cards.": "{n} cavidade(s) planejada(s); {f} precisam antes de uma peça de preenchimento (veja o cartão). Adicione-as no Orca a partir dos cartões.",
    "Open recess. Press the magnet in after printing. No pause.": "Rebaixo aberto. Pressione o ímã depois de imprimir. Sem pausa.",
    "Open recess with room for glue. No pause.": "Rebaixo aberto com espaço para cola. Sem pausa.",
    "Magnet sealed inside. MagForge pauses the print so you can drop it in. Top, bottom or upright side faces.": "Ímã selado por dentro. O MagForge pausa a impressão para você colocá-lo. Faces de cima, de baixo ou laterais na vertical.",
    "A slot from a side wall: the magnet slides in after printing. Click an upright side face. No pause.": "Uma fenda numa parede lateral: o ímã desliza para dentro depois de imprimir. Clique numa face lateral vertical. Sem pausa.",
    "Choose a magnet first (step 1).": "Escolha um ímã primeiro (passo 1).",
    "Save pocket #{n}": "Salvar cavidade nº {n}",
    "Cancel": "Cancelar",
    "Add pocket": "Adicionar cavidade",
    "Cavity": "Vazio",
    "Z {z1} – {z2} mm, cover {cv} mm": "Z {z1} – {z2} mm, cobertura {cv} mm",
    "Pause": "Pausa",
    "before layer at Z {z} mm": "antes da camada em Z {z} mm",
    "Polarity": "Polaridade",
    "{pole} side UP": "lado {pole} PARA CIMA",
    "as printed": "como impresso",
    "{pole} facing out": "{pole} voltado para fora",
    "Pocket": "Cavidade",
    "{size} × {depth} mm deep": "{size} × {depth} mm de profundidade",
    "(clearance +{c} / side, {src})": "(folga +{c} / lado, {src})",
    "Adding…": "Adicionando…",
    "Pocket #{n} planned. Add its negative part in Orca (instructions below).": "Cavidade nº {n} planejada. Adicione a peça negativa dela no Orca (instruções abaixo).",
    "Saving…": "Salvando…",
    "Pocket #{n} updated. Update its part in Orca to the new values.": "Cavidade nº {n} atualizada. Atualize a peça dela no Orca com os novos valores.",
    "✓ hole in the model": "✓ furo no modelo",
    "✓ in Orca": "✓ no Orca",
    "wrong size: {what}": "tamanho errado: {what}",
    "not added yet": "ainda não adicionada",
    "No pockets yet. Pick a magnet and click a face, or use Detect.": "Nenhuma cavidade ainda. Escolha um ímã e clique numa face, ou use Detectar.",
    "Diameter {d}": "Diâmetro {d}",
    "Height {h}": "Altura {h}",
    "Diameter {d}, Height {h}": "Diâmetro {d}, Altura {h}",
    "Found automatically: a sealed void in the model.": "Encontrado automaticamente: um vazio fechado no modelo.",
    "Uses the hole that is already in the model.": "Usa o furo que já existe no modelo.",
    "Nothing to add in Orca.": "Nada a adicionar no Orca.",
    "Its pause is added.": "A pausa dele está adicionada.",
    "Not for a magnet?": "Não é para ímã?",
    "Press ✕ and it stays gone.": "Clique em ✕ e ele não volta.",
    "Not for a magnet? Press ✕ and it stays gone.": "Não é para ímã? Clique em ✕ e ele não volta.",
    "Your own negative part “{name}”.": "Sua própria peça negativa “{name}”.",
    "Rotation °": "Rotação °",
    "Then press": "Depois pressione",
    "(Rotate) and type the rotation the same way.": "(Girar) e digite a rotação do mesmo jeito.",
    "In Orca's Prepare tab, right-click": "Na aba Preparar do Orca, clique com o botão direito em",
    ". In the box that opens: {size}.": ". Na caixa que abrir: {size}.",
    "With the new part selected, press": "Com a peça nova selecionada, pressione",
    "(Move), set the menu to": "(Mover), coloque o menu em",
    "and type Position:": "e digite a Position:",
    "Optional: rename the part to": "Opcional: renomeie a peça para",
    ". MagForge also finds it by position. Or load the STL instead:": ". O MagForge também a encontra pela posição. Ou carregue o STL em vez disso:",
    "open folder": "abrir pasta",
    "This pocket has a shape Orca's Cylinder/Cube can't make. In Orca: right-click": "Esta cavidade tem um formato que o Cylinder/Cube do Orca não faz. No Orca: clique com o botão direito em",
    "and pick": "e escolha",
    "). Then press": "). Depois pressione",
    "First": "Primeiro",
    "fill the old hole: right-click": "preencha o furo antigo: clique com o botão direito em",
    "), then": "), depois",
    "This object is scaled unevenly: type the numbers with Orca's coordinates set to World, or use the STL.": "Este objeto tem escala desigual: digite os números com as coordenadas do Orca em World, ou use o STL.",
    "Found and planned automatically": "Encontrado e planejado automaticamente",
    "Delete pocket #{n}": "Apagar cavidade nº {n}",
    "Copy values": "Copiar valores",
    "Edit": "Editar",
    "Pattern…": "Padrão…",
    "Mate…": "Par…",
    "Delete": "Apagar",
    "Delete pocket #{n} from the plan? (Delete its part in Orca too.)": "Apagar a cavidade nº {n} do plano? (Apague também a peça dela no Orca.)",
    "{n} pocket(s) for objects that are not on this plate": "{n} cavidade(s) de objetos que não estão nesta placa",
    "{names}. They come back when that object is on the plate again.": "{names}. Elas voltam quando esse objeto estiver na placa de novo.",
    "Delete them": "Apagá-las",
    "Delete {n} pocket(s) for objects that are not on the plate?": "Apagar {n} cavidade(s) de objetos que não estão na placa?",
    "Copied.": "Copiado.",
    "Copy failed: select the values by hand.": "Falha ao copiar: selecione os valores à mão.",
    "Edit pocket #{n}": "Editar cavidade nº {n}",
    "Grid": "Grade",
    "Mirror": "Espelhar",
    "Make copies": "Fazer cópias",
    "mm angle": "mm ângulo",
    "mm (around the face centre)": "mm (em volta do centro da face)",
    "Placing copies…": "Colocando cópias…",
    "{n} copies added. Tip: tick them and use \"STL of selected\" to load them in one go.": "{n} cópias adicionadas. Dica: marque-as e use \"STL dos selecionados\" para carregá-las de uma vez.",
    "{n} copies added, {k} skipped (off the face). Tip: tick them and use \"STL of selected\" to load them in one go.": "{n} cópias adicionadas, {k} puladas (fora da face). Dica: marque-as e use \"STL dos selecionados\" para carregá-las de uma vez.",
    "Put the mating part on the plate first.": "Coloque a peça par na placa primeiro.",
    "Copy this object's pockets to its mate, with opposite poles so they attract.": "Copiar as cavidades deste objeto para o par dele, com polos opostos para que se atraiam.",
    "mating face": "face de encaixe",
    "on top": "em cima",
    "on the bed": "na mesa",
    "about Y (mirror X)": "em torno de Y (espelha X)",
    "about X (mirror Y)": "em torno de X (espelha Y)",
    "not flipped": "sem virar",
    "Make mate pockets": "Criar cavidades do par",
    "Placing…": "Colocando…",
    "{n} mate pocket(s) added ({how}).": "{n} cavidade(s) do par adicionada(s) ({how}).",
    "Negative parts not from MagForge": "Peças negativas que não são do MagForge",
    "Use as magnet pocket (current magnet)": "Usar como cavidade de ímã (ímã atual)",
    "Choose a magnet first.": "Escolha um ímã primeiro.",
    "Checking Orca's parts…": "Verificando as peças do Orca…",
    "{found} of {total} pockets found in Orca.": "{found} de {total} cavidades encontradas no Orca.",
    "Tick the pockets first.": "Marque as cavidades primeiro.",
    "Saved {file}. Load it as one negative part and set Position {pos}.": "{file} salvo. Carregue-o como uma peça negativa e defina Position {pos}.",
    "Pin as favourite": "Fixar como favorito",
    "No magnets match.": "Nenhum ímã corresponde.",
    "{magnet} selected. Click a face in the 3D view.": "{magnet} selecionado. Clique numa face na vista 3D.",
    "{a}×{b} disc": "disco {a}×{b}",
    "{a}×{b} rod": "cilindro {a}×{b}",
    "{l}×{w}×{h} block": "bloco {l}×{w}×{h}",
    "{a} mm cube": "cubo de {a} mm",
    "{od}×{id}×{t} ring": "anel {od}×{id}×{t}",
    "{od}×{t} countersunk {screw}": "escareado {od}×{t} {screw}",
    "{od}×{t} countersunk": "escareado {od}×{t}",
    "{l}×{w}×{h} countersunk block": "bloco escareado {l}×{w}×{h}",
    "Ø{d} sphere": "esfera Ø{d}",
    "Ø{d}×{h} pot": "pote Ø{d}×{h}",
    "arc R{r}": "arco R{r}",
    "Diameter": "Diâmetro",
    "Thickness": "Espessura",
    "Length": "Comprimento",
    "Width": "Largura",
    "Height": "Altura",
    "Outer Ø": "Ø externo",
    "Inner Ø": "Ø interno",
    "Outer R": "R externo",
    "Inner R": "R interno",
    "Countersink °": "Escareado °",
    "Screw": "Parafuso",
    "Screw (M3…)": "Parafuso (M3…)",
    "Angle °": "Ângulo °",
    "Mount (cs, thread_m4…)": "Fixação (cs, thread_m4…)",
    "Duplicate": "Duplicar",
    "No magnets of your own yet. Use": "Nenhum ímã seu ainda. Use",
    ", or Duplicate one from the Library and change it.": ", ou Duplique um da Biblioteca e altere.",
    "Delete this magnet?": "Apagar este ímã?",
    "Edit magnet": "Editar ímã",
    "New magnet": "Novo ímã",
    "optional, e.g. Amazon 6x3 pack": "opcional, ex.: pacote 6x3 da Amazon",
    "tabletop, fridge": "jogos de mesa, geladeira",
    "Name": "Nome",
    "Shape": "Formato",
    "Tolerance ±": "Tolerância ±",
    "Coating": "Revestimento",
    "Magnetised": "Magnetização",
    "Pull ≈": "Força ≈",
    "kg (estimate)": "kg (estimativa)",
    "Tags": "Etiquetas",
    "Notes": "Notas",
    "Save": "Salvar",
    "Saved.": "Salvo.",
    "Imported {n} magnet(s).": "{n} ímã(s) importado(s).",
    "Imported {n} magnet(s); {k} row(s) skipped: {why}.": "{n} ímã(s) importado(s); {k} linha(s) pulada(s): {why}.",
    "Saved {file} in MagForge's exports folder.": "{file} salvo na pasta de exportações do MagForge.",
    "Saved for": "Salvo para",
    "Orca's X-Y hole compensation ({c} mm) is taken off the pocket size, so it is not counted twice.": "A compensação de furo X-Y do Orca ({c} mm) é descontada do tamanho da cavidade, para não contar duas vezes.",
    "Orca's X-Y hole compensation is 0.": "A compensação de furo X-Y do Orca é 0.",
    "Pick the magnet for the coupon and press Use.": "Escolha o ímã para a peça de calibração e clique em Usar.",
    "Making the coupon…": "Criando a peça de calibração…",
    "Drag": "Arraste",
    "onto the plate (": "para a placa (",
    "This one fits best": "Este encaixa melhor",
    "Coupon for {magnet} ({fit})": "Peça de calibração para {magnet} ({fit})",
    "No.": "Nº",
    "Clearance per side": "Folga por lado",
    "Press-fit: the hole where the magnet goes in with firm thumb pressure. Glue: slides in freely. Sealed: drops in by itself.": "Pressão: o furo onde o ímã entra com pressão firme do polegar. Cola: desliza livremente. Selado: cai sozinho.",
    "Saved for this printer and filament.": "Salvo para esta impressora e filamento.",
    "Forget the calibration saved for this printer?": "Esquecer a calibração salva para esta impressora?",
    "Qty": "Qtd",
    "pockets {list}": "cavidades {list}",
    "Total: {n} magnets": "Total: {n} ímãs",
    "Pocket(s) {list} are planned but not added in Orca yet. Until you add them they are not cut and get no pause.": "Cavidade(s) {list} planejada(s), mas ainda não adicionada(s) no Orca. Até você adicioná-las, não são cortadas e não ganham pausa.",
    "Waiting for pocket(s) {list} to be added in Orca.": "Esperando a(s) cavidade(s) {list} ser(em) adicionada(s) no Orca.",
    "In Orca's Preview, right-click the + on the layer slider at": "Na Pré-visualização do Orca, clique com o botão direito no + do controle de camadas em",
    "Pause {n}": "Pausa {n}",
    "· layer {l} · before Z {z} mm": "· camada {l} · antes de Z {z} mm",
    "No sealed pockets, so no pauses.": "Nenhuma cavidade selada, então nenhuma pausa.",
    "MagForge keeps its files in {path}": "O MagForge guarda os arquivos em {path}",
    "✓ pause step is on for this process preset": "✓ a etapa de pausa está ligada neste perfil de processo",
    "The pause step is": "A etapa de pausa está",
    "off": "desligada",
    "for this process preset, so no pauses are added. Turn it on once: Prepare → Process (Global) → Others → Slicing Pipeline Plugin →": "neste perfil de processo, então nenhuma pausa é adicionada. Ligue uma vez: Prepare → Process (Global) → Others → Slicing Pipeline Plugin →",
    ", then save the process preset.": ", depois salve o perfil de processo.",
    "Looking for voids…": "Procurando vazios…",
    "{n} automatic pocket(s) brought back.": "{n} cavidade(s) automática(s) trazida(s) de volta.",
    "skipped: {why}": "pulado: {why}",
    "{time}: {n} pause(s) added": "{time}: {n} pausa(s) adicionada(s)",
    "Settings saved.": "Configurações salvas.",
    "Your printer pauses with": "Sua impressora pausa com",
    "Your printer profile has no pause G-code.": "O perfil da sua impressora não tem G-code de pausa.",
    "(firmware: {fw})": "(firmware: {fw})",
    "or type it": "ou digite",
    "Put in printer preset": "Colocar no perfil da impressora",
    "This changes Printer settings → Machine G-code → Pause G-code. Orca marks the preset as changed; save it to keep it.": "Isto muda Printer settings → Machine G-code → Pause G-code. O Orca marca o perfil como alterado; salve-o para manter.",
    "Set the printer's pause G-code to: {gcode}": "Definir o G-code de pausa da impressora como: {gcode}",
    "{n} catalogue magnets, {k} of yours": "{n} ímãs do catálogo, {k} seus",
    "Could not reach the plugin. Reopen the tab.": "Não foi possível falar com o plugin. Reabra a aba.",
    "Klipper PAUSE macro (needs [pause_resume])": "Macro PAUSE do Klipper (precisa de [pause_resume])",
    "M600 (only if your config has an M600 macro)": "M600 (só se a sua config tiver uma macro M600)",
    "M0: stop and wait for the button": "M0: parar e esperar o botão",
    "M601: pause print": "M601: pausar impressão",
    "M600: filament change (needs ADVANCED_PAUSE_FEATURE)": "M600: troca de filamento (precisa de ADVANCED_PAUSE_FEATURE)",
    "Bambu pause (M400 U1)": "Pausa Bambu (M400 U1)",
    "M226: pause": "M226: pausa",
    "MagForge panel": "Painel do MagForge",
    "Magnets to have ready": "Ímãs para deixar à mão",
    "Open the MagForge tab to plan pockets.": "Abra a aba MagForge para planejar cavidades.",
    "None.": "Nenhuma.",
    "Pockets in Orca": "Cavidades no Orca",
    "Check parts again": "Verificar peças de novo",
    "Plan and edit pockets in the": "Planeje e edite cavidades na aba",
    "tab at the top.": "lá em cima.",
    "None yet.": "Nenhum ainda.",
    "{n} total": "{n} no total",
    "Z {z} (layer {l})": "Z {z} (camada {l})",
    "(auto)": "(automática)",
    "Add this pause on Orca's slider.": "Adicione esta pausa no controle deslizante do Orca.",
    "not added": "não adicionada",
    "too small by {d} mm": "pequena demais por {d} mm",
    "too big by {d} mm": "grande demais por {d} mm",
    "off by {d} mm": "deslocada {d} mm",
    "matches": "confere",
    "object not on the plate": "objeto fora da placa",
    "the hole is already in the model": "o furo já existe no modelo",
    "not added in Orca yet": "ainda não adicionada no Orca",
    "your own negative part": "sua própria peça negativa",
    "{what} must be between 0 and 500 mm": "{what} precisa estar entre 0 e 500 mm",
    "not an object": "não é um objeto",
    "unknown shape {shape}": "formato desconhecido {shape}",
    "ring inner diameter must be smaller than the outer": "o diâmetro interno do anel precisa ser menor que o externo",
    "arc inner radius must be smaller than the outer": "o raio interno do arco precisa ser menor que o externo",
    "only your own magnets can be edited; duplicate a catalogue magnet first": "só os seus próprios ímãs podem ser editados; duplique primeiro um ímã do catálogo",
    "magnet not found": "ímã não encontrado",
    "{field} must be a number": "{field} precisa ser um número",
    "only your own magnets can be deleted": "só os seus próprios ímãs podem ser apagados",
    "arc angle must be 1-360°": "o ângulo do arco precisa ser de 1 a 360°",
    "MagForge only opens its own folder.": "O MagForge só abre a própria pasta.",
    "Planned {n} sealed void(s) automatically ({names}). Delete any that are not for magnets.": "{n} vazio(s) fechado(s) planejado(s) automaticamente ({names}). Apague os que não forem para ímãs.",
    "Print sequence is 'by object', so magnet pauses are not added.": "A sequência de impressão é 'por objeto', então as pausas de ímã não são adicionadas.",
    "Your printer profile has no pause G-code. Sealed magnets will not get a pause. Open MagForge > BOM > Fix pause G-code.": "O perfil da sua impressora não tem G-code de pausa. Ímãs selados não vão ganhar pausa. Abra MagForge > BOM > Corrigir G-code de pausa.",
    "The 'MagForge pauses' step is not switched on for this process preset, so no magnet pauses will be added. Process > Others > Slicing Pipeline Plugin > Add plugin > MagForge pauses.": "A etapa 'MagForge pauses' não está ligada neste perfil de processo, então nenhuma pausa de ímã será adicionada. Process > Others > Slicing Pipeline Plugin > Add plugin > MagForge pauses.",
    "Pocket(s) {list} have no negative part in Orca yet. Add them, or they will not be cut.": "A(s) cavidade(s) {list} ainda não tem(têm) peça negativa no Orca. Adicione-as, ou não serão cortadas.",
    "unknown pocket shape {shape}": "formato de cavidade desconhecido {shape}",
    "That object is not on the plate any more. Press Reload.": "Esse objeto não está mais na placa. Clique em Recarregar.",
    "Run Detect again: that hole is no longer in the list.": "Rode Detectar de novo: esse furo não está mais na lista.",
    "Pocket {n} is not in the plan.": "A cavidade {n} não está no plano.",
    "The 3D data is out of date. Press Reload.": "Os dados 3D estão desatualizados. Clique em Recarregar.",
    "Pick a magnet first.": "Escolha um ímã primeiro.",
    "Unknown fit {fit}.": "Ajuste desconhecido {fit}.",
    "That negative part is gone. Press Reload.": "Essa peça negativa sumiu. Clique em Recarregar.",
    "Add pockets to the first part first.": "Adicione cavidades à primeira peça antes.",
    "Pick or type a pause command.": "Escolha ou digite um comando de pausa.",
    "Pick pockets on one object.": "Escolha cavidades de um só objeto.",
    "Your printer profile has no pause G-code, so sealed magnets would not stop the printer. Use Fix pause G-code.": "O perfil da sua impressora não tem G-code de pausa, então ímãs selados não parariam a impressora. Use Corrigir G-code de pausa.",
    "Print sequence is 'by object'. Sealed pockets are blocked because a layer pause would stop the wrong object.": "A sequência de impressão é 'por objeto'. Cavidades seladas ficam bloqueadas porque uma pausa de camada pararia o objeto errado.",
    "A raft is on. Sealed pockets are blocked (the raft moves every layer up).": "Há uma jangada (raft) ligada. Cavidades seladas ficam bloqueadas (a jangada sobe todas as camadas).",
    "MagForge's pause step is off for this process preset, so sealed magnets get no pause. Turn it on once: Prepare > Process (Global) > Others > Slicing Pipeline Plugin > + Add plugin > MagForge pauses, then save the process preset.": "A etapa de pausa do MagForge está desligada neste perfil de processo, então ímãs selados não ganham pausa. Ligue uma vez: Prepare > Process (Global) > Others > Slicing Pipeline Plugin > + Add plugin > MagForge pauses, depois salve o perfil de processo.",
    "'Convert holes to polyholes' is on. Round pockets will print as polygons; calibrate with it on.": "'Convert holes to polyholes' está ligado. Cavidades redondas vão sair como polígonos; calibre com ele ligado.",
    "Pocket {n} has no STL. Edit it once to make one.": "A cavidade {n} não tem STL. Edite-a uma vez para criar um.",
}
# Whole paragraphs with links or code inside, for page elements marked data-i18n="key".
PT_HTML = {
    "fit_view": "Enquadrar",
}

class _TopLevel_i18n:
    def __getattr__(self, key):
        try:
            return globals()[key]
        except KeyError:
            raise AttributeError(key) from None

    def __setattr__(self, key, value):
        globals()[key] = value


_mod_i18n = _TopLevel_i18n()

# ==================================================================================================
# magforge/moreplugins.py
# ==================================================================================================

def _module_moreplugins():
    """The More plugins list: opens one of JaCaL's other plugins in the web browser."""
    # ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
    RL_MORE_URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"
    RL_MORE_IDS = (
        "56485060-8704-482c-bc19-b7a6ab3368df",
        "58125aac-0db4-4f11-891a-692891cb2708",
        "52f6c3bb-a15e-40a9-9d78-bc07eaa9778f",
        "547349b5-7598-40ba-80dc-bc7ed65e0aad",
        "5e8d3425-234e-488e-8a09-c62d048597db",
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
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_moreplugins = _module_moreplugins()

# ==================================================================================================
# magforge/assets.py
# ==================================================================================================

def _module_assets():
    """Packaged files (catalogue, page). In the single-file build they are embedded; in the wheel or a
    source checkout they are read from the package folder."""

    import os

    EMBEDDED: dict[str, str] = {}


    def text(name: str) -> str:
        if name in EMBEDDED:
            return EMBEDDED[name]
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, *name.split("/")), encoding="utf-8") as fh:
            return fh.read()
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_assets = _module_assets()
_mod_assets.EMBEDDED['data/magnets.json'] = r'''{
"format":"magforge-catalogue/1",
"version":"2026.11.1",
"note":"Generated by tools/build_catalogue.py. Pull forces are rough estimates.",
"magnets":[
{
"id":"disc-1x0p5",
"shape":"disc",
"dims":{
"d":1,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.03,
"pull_is_estimate":true
},
{
"id":"disc-1x1",
"shape":"disc",
"dims":{
"d":1,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.05,
"pull_is_estimate":true
},
{
"id":"disc-1p5x0p5",
"shape":"disc",
"dims":{
"d":1.5,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.04,
"pull_is_estimate":true
},
{
"id":"disc-1p5x1",
"shape":"disc",
"dims":{
"d":1.5,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.09,
"pull_is_estimate":true
},
{
"id":"disc-1p5x1p5",
"shape":"disc",
"dims":{
"d":1.5,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.11,
"pull_is_estimate":true
},
{
"id":"disc-2x0p5",
"shape":"disc",
"dims":{
"d":2,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.05,
"pull_is_estimate":true
},
{
"id":"disc-2x0p8",
"shape":"disc",
"dims":{
"d":2,
"t":0.8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.1,
"pull_is_estimate":true
},
{
"id":"disc-2x1",
"shape":"disc",
"dims":{
"d":2,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"disc-2x1p5",
"shape":"disc",
"dims":{
"d":2,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.18,
"pull_is_estimate":true
},
{
"id":"disc-2x2",
"shape":"disc",
"dims":{
"d":2,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"disc-2p5x0p5",
"shape":"disc",
"dims":{
"d":2.5,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.05,
"pull_is_estimate":true
},
{
"id":"disc-2p5x1",
"shape":"disc",
"dims":{
"d":2.5,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.16,
"pull_is_estimate":true
},
{
"id":"disc-2p5x1p5",
"shape":"disc",
"dims":{
"d":2.5,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.23,
"pull_is_estimate":true
},
{
"id":"disc-2p5x2",
"shape":"disc",
"dims":{
"d":2.5,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.29,
"pull_is_estimate":true
},
{
"id":"disc-3x0p5",
"shape":"disc",
"dims":{
"d":3,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"disc-3x0p8",
"shape":"disc",
"dims":{
"d":3,
"t":0.8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"disc-3x1",
"shape":"disc",
"dims":{
"d":3,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.18,
"pull_is_estimate":true
},
{
"id":"disc-3x1p5",
"shape":"disc",
"dims":{
"d":3,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.29,
"pull_is_estimate":true
},
{
"id":"disc-3x2",
"shape":"disc",
"dims":{
"d":3,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.37,
"pull_is_estimate":true
},
{
"id":"disc-3x3",
"shape":"disc",
"dims":{
"d":3,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.46,
"pull_is_estimate":true
},
{
"id":"disc-4x0p5",
"shape":"disc",
"dims":{
"d":4,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"disc-4x0p8",
"shape":"disc",
"dims":{
"d":4,
"t":0.8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.14,
"pull_is_estimate":true
},
{
"id":"disc-4x1",
"shape":"disc",
"dims":{
"d":4,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"disc-4x1p5",
"shape":"disc",
"dims":{
"d":4,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.37,
"pull_is_estimate":true
},
{
"id":"disc-4x2",
"shape":"disc",
"dims":{
"d":4,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.51,
"pull_is_estimate":true
},
{
"id":"disc-4x3",
"shape":"disc",
"dims":{
"d":4,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.7,
"pull_is_estimate":true
},
{
"id":"disc-4x4",
"shape":"disc",
"dims":{
"d":4,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.81,
"pull_is_estimate":true
},
{
"id":"disc-5x0p5",
"shape":"disc",
"dims":{
"d":5,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"disc-5x0p8",
"shape":"disc",
"dims":{
"d":5,
"t":0.8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.15,
"pull_is_estimate":true
},
{
"id":"disc-5x1",
"shape":"disc",
"dims":{
"d":5,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.22,
"pull_is_estimate":true
},
{
"id":"disc-5x1p5",
"shape":"disc",
"dims":{
"d":5,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.42,
"pull_is_estimate":true
},
{
"id":"disc-5x2",
"shape":"disc",
"dims":{
"d":5,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.62,
"pull_is_estimate":true
},
{
"id":"disc-5x2p5",
"shape":"disc",
"dims":{
"d":5,
"t":2.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.8,
"pull_is_estimate":true
},
{
"id":"disc-5x3",
"shape":"disc",
"dims":{
"d":5,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.94,
"pull_is_estimate":true
},
{
"id":"disc-5x4",
"shape":"disc",
"dims":{
"d":5,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.14,
"pull_is_estimate":true
},
{
"id":"disc-5x5",
"shape":"disc",
"dims":{
"d":5,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.27,
"pull_is_estimate":true
},
{
"id":"disc-6x0p5",
"shape":"disc",
"dims":{
"d":6,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"disc-6x0p8",
"shape":"disc",
"dims":{
"d":6,
"t":0.8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.15,
"pull_is_estimate":true
},
{
"id":"disc-6x1",
"shape":"disc",
"dims":{
"d":6,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.23,
"pull_is_estimate":true
},
{
"id":"disc-6x1p5",
"shape":"disc",
"dims":{
"d":6,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.46,
"pull_is_estimate":true
},
{
"id":"disc-6x2",
"shape":"disc",
"dims":{
"d":6,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.7,
"pull_is_estimate":true
},
{
"id":"disc-6x3",
"shape":"disc",
"dims":{
"d":6,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.15,
"pull_is_estimate":true
},
{
"id":"disc-6x4",
"shape":"disc",
"dims":{
"d":6,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.47,
"pull_is_estimate":true
},
{
"id":"disc-6x5",
"shape":"disc",
"dims":{
"d":6,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.68,
"pull_is_estimate":true
},
{
"id":"disc-7x0p5",
"shape":"disc",
"dims":{
"d":7,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"disc-7x1",
"shape":"disc",
"dims":{
"d":7,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"disc-7x1p5",
"shape":"disc",
"dims":{
"d":7,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.48,
"pull_is_estimate":true
},
{
"id":"disc-7x2",
"shape":"disc",
"dims":{
"d":7,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.77,
"pull_is_estimate":true
},
{
"id":"disc-7x3",
"shape":"disc",
"dims":{
"d":7,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.32,
"pull_is_estimate":true
},
{
"id":"disc-7x4",
"shape":"disc",
"dims":{
"d":7,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.77,
"pull_is_estimate":true
},
{
"id":"disc-7x5",
"shape":"disc",
"dims":{
"d":7,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.09,
"pull_is_estimate":true
},
{
"id":"disc-8x0p5",
"shape":"disc",
"dims":{
"d":8,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"disc-8x0p8",
"shape":"disc",
"dims":{
"d":8,
"t":0.8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.16,
"pull_is_estimate":true
},
{
"id":"disc-8x1",
"shape":"disc",
"dims":{
"d":8,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"disc-8x1p5",
"shape":"disc",
"dims":{
"d":8,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.5,
"pull_is_estimate":true
},
{
"id":"disc-8x2",
"shape":"disc",
"dims":{
"d":8,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.81,
"pull_is_estimate":true
},
{
"id":"disc-8x2p5",
"shape":"disc",
"dims":{
"d":8,
"t":2.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.14,
"pull_is_estimate":true
},
{
"id":"disc-8x3",
"shape":"disc",
"dims":{
"d":8,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.47,
"pull_is_estimate":true
},
{
"id":"disc-8x4",
"shape":"disc",
"dims":{
"d":8,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.04,
"pull_is_estimate":true
},
{
"id":"disc-8x5",
"shape":"disc",
"dims":{
"d":8,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.48,
"pull_is_estimate":true
},
{
"id":"disc-8x6",
"shape":"disc",
"dims":{
"d":8,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.82,
"pull_is_estimate":true
},
{
"id":"disc-9x0p5",
"shape":"disc",
"dims":{
"d":9,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"disc-9x1",
"shape":"disc",
"dims":{
"d":9,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"disc-9x1p5",
"shape":"disc",
"dims":{
"d":9,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.52,
"pull_is_estimate":true
},
{
"id":"disc-9x2",
"shape":"disc",
"dims":{
"d":9,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.85,
"pull_is_estimate":true
},
{
"id":"disc-9x3",
"shape":"disc",
"dims":{
"d":9,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.59,
"pull_is_estimate":true
},
{
"id":"disc-9x4",
"shape":"disc",
"dims":{
"d":9,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.27,
"pull_is_estimate":true
},
{
"id":"disc-9x5",
"shape":"disc",
"dims":{
"d":9,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.85,
"pull_is_estimate":true
},
{
"id":"disc-9x6",
"shape":"disc",
"dims":{
"d":9,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.3,
"pull_is_estimate":true
},
{
"id":"disc-10x0p5",
"shape":"disc",
"dims":{
"d":10,
"t":0.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"disc-10x0p8",
"shape":"disc",
"dims":{
"d":10,
"t":0.8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.16,
"pull_is_estimate":true
},
{
"id":"disc-10x1",
"shape":"disc",
"dims":{
"d":10,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"disc-10x1p5",
"shape":"disc",
"dims":{
"d":10,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.53,
"pull_is_estimate":true
},
{
"id":"disc-10x2",
"shape":"disc",
"dims":{
"d":10,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular",
"tabletop"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.88,
"pull_is_estimate":true
},
{
"id":"disc-10x2p5",
"shape":"disc",
"dims":{
"d":10,
"t":2.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.27,
"pull_is_estimate":true
},
{
"id":"disc-10x3",
"shape":"disc",
"dims":{
"d":10,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.68,
"pull_is_estimate":true
},
{
"id":"disc-10x4",
"shape":"disc",
"dims":{
"d":10,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.48,
"pull_is_estimate":true
},
{
"id":"disc-10x5",
"shape":"disc",
"dims":{
"d":10,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.18,
"pull_is_estimate":true
},
{
"id":"disc-10x6",
"shape":"disc",
"dims":{
"d":10,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.76,
"pull_is_estimate":true
},
{
"id":"disc-12x1",
"shape":"disc",
"dims":{
"d":12,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"disc-12x1p5",
"shape":"disc",
"dims":{
"d":12,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"disc-12x2",
"shape":"disc",
"dims":{
"d":12,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.92,
"pull_is_estimate":true
},
{
"id":"disc-12x2p5",
"shape":"disc",
"dims":{
"d":12,
"t":2.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.36,
"pull_is_estimate":true
},
{
"id":"disc-12x3",
"shape":"disc",
"dims":{
"d":12,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.83,
"pull_is_estimate":true
},
{
"id":"disc-12x4",
"shape":"disc",
"dims":{
"d":12,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.82,
"pull_is_estimate":true
},
{
"id":"disc-12x5",
"shape":"disc",
"dims":{
"d":12,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.76,
"pull_is_estimate":true
},
{
"id":"disc-12x6",
"shape":"disc",
"dims":{
"d":12,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.58,
"pull_is_estimate":true
},
{
"id":"disc-12x8",
"shape":"disc",
"dims":{
"d":12,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.86,
"pull_is_estimate":true
},
{
"id":"disc-12x10",
"shape":"disc",
"dims":{
"d":12,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.74,
"pull_is_estimate":true
},
{
"id":"disc-13x1",
"shape":"disc",
"dims":{
"d":13,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"disc-13x1p5",
"shape":"disc",
"dims":{
"d":13,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"disc-13x2",
"shape":"disc",
"dims":{
"d":13,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.93,
"pull_is_estimate":true
},
{
"id":"disc-13x3",
"shape":"disc",
"dims":{
"d":13,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.89,
"pull_is_estimate":true
},
{
"id":"disc-13x4",
"shape":"disc",
"dims":{
"d":13,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.95,
"pull_is_estimate":true
},
{
"id":"disc-13x5",
"shape":"disc",
"dims":{
"d":13,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.0,
"pull_is_estimate":true
},
{
"id":"disc-13x6",
"shape":"disc",
"dims":{
"d":13,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.95,
"pull_is_estimate":true
},
{
"id":"disc-13x8",
"shape":"disc",
"dims":{
"d":13,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.48,
"pull_is_estimate":true
},
{
"id":"disc-13x10",
"shape":"disc",
"dims":{
"d":13,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.56,
"pull_is_estimate":true
},
{
"id":"disc-14x1",
"shape":"disc",
"dims":{
"d":14,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"disc-14x1p5",
"shape":"disc",
"dims":{
"d":14,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.55,
"pull_is_estimate":true
},
{
"id":"disc-14x2",
"shape":"disc",
"dims":{
"d":14,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.94,
"pull_is_estimate":true
},
{
"id":"disc-14x3",
"shape":"disc",
"dims":{
"d":14,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.94,
"pull_is_estimate":true
},
{
"id":"disc-14x4",
"shape":"disc",
"dims":{
"d":14,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.07,
"pull_is_estimate":true
},
{
"id":"disc-14x5",
"shape":"disc",
"dims":{
"d":14,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.21,
"pull_is_estimate":true
},
{
"id":"disc-14x6",
"shape":"disc",
"dims":{
"d":14,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.28,
"pull_is_estimate":true
},
{
"id":"disc-14x8",
"shape":"disc",
"dims":{
"d":14,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.06,
"pull_is_estimate":true
},
{
"id":"disc-14x10",
"shape":"disc",
"dims":{
"d":14,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.37,
"pull_is_estimate":true
},
{
"id":"disc-15x1",
"shape":"disc",
"dims":{
"d":15,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"disc-15x1p5",
"shape":"disc",
"dims":{
"d":15,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.55,
"pull_is_estimate":true
},
{
"id":"disc-15x2",
"shape":"disc",
"dims":{
"d":15,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.95,
"pull_is_estimate":true
},
{
"id":"disc-15x2p5",
"shape":"disc",
"dims":{
"d":15,
"t":2.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.43,
"pull_is_estimate":true
},
{
"id":"disc-15x3",
"shape":"disc",
"dims":{
"d":15,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.97,
"pull_is_estimate":true
},
{
"id":"disc-15x4",
"shape":"disc",
"dims":{
"d":15,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.17,
"pull_is_estimate":true
},
{
"id":"disc-15x5",
"shape":"disc",
"dims":{
"d":15,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.4,
"pull_is_estimate":true
},
{
"id":"disc-15x6",
"shape":"disc",
"dims":{
"d":15,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.59,
"pull_is_estimate":true
},
{
"id":"disc-15x8",
"shape":"disc",
"dims":{
"d":15,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.62,
"pull_is_estimate":true
},
{
"id":"disc-15x10",
"shape":"disc",
"dims":{
"d":15,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.16,
"pull_is_estimate":true
},
{
"id":"disc-16x1",
"shape":"disc",
"dims":{
"d":16,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"disc-16x1p5",
"shape":"disc",
"dims":{
"d":16,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.55,
"pull_is_estimate":true
},
{
"id":"disc-16x2",
"shape":"disc",
"dims":{
"d":16,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"disc-16x3",
"shape":"disc",
"dims":{
"d":16,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.01,
"pull_is_estimate":true
},
{
"id":"disc-16x4",
"shape":"disc",
"dims":{
"d":16,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.26,
"pull_is_estimate":true
},
{
"id":"disc-16x5",
"shape":"disc",
"dims":{
"d":16,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.58,
"pull_is_estimate":true
},
{
"id":"disc-16x6",
"shape":"disc",
"dims":{
"d":16,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.86,
"pull_is_estimate":true
},
{
"id":"disc-16x8",
"shape":"disc",
"dims":{
"d":16,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.14,
"pull_is_estimate":true
},
{
"id":"disc-16x10",
"shape":"disc",
"dims":{
"d":16,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.93,
"pull_is_estimate":true
},
{
"id":"disc-18x1",
"shape":"disc",
"dims":{
"d":18,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"disc-18x1p5",
"shape":"disc",
"dims":{
"d":18,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.56,
"pull_is_estimate":true
},
{
"id":"disc-18x2",
"shape":"disc",
"dims":{
"d":18,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.97,
"pull_is_estimate":true
},
{
"id":"disc-18x3",
"shape":"disc",
"dims":{
"d":18,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.06,
"pull_is_estimate":true
},
{
"id":"disc-18x4",
"shape":"disc",
"dims":{
"d":18,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.4,
"pull_is_estimate":true
},
{
"id":"disc-18x5",
"shape":"disc",
"dims":{
"d":18,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.86,
"pull_is_estimate":true
},
{
"id":"disc-18x6",
"shape":"disc",
"dims":{
"d":18,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.34,
"pull_is_estimate":true
},
{
"id":"disc-18x8",
"shape":"disc",
"dims":{
"d":18,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.1,
"pull_is_estimate":true
},
{
"id":"disc-18x10",
"shape":"disc",
"dims":{
"d":18,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.39,
"pull_is_estimate":true
},
{
"id":"disc-20x1",
"shape":"disc",
"dims":{
"d":20,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"disc-20x1p5",
"shape":"disc",
"dims":{
"d":20,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.56,
"pull_is_estimate":true
},
{
"id":"disc-20x2",
"shape":"disc",
"dims":{
"d":20,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.98,
"pull_is_estimate":true
},
{
"id":"disc-20x2p5",
"shape":"disc",
"dims":{
"d":20,
"t":2.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"disc-20x3",
"shape":"disc",
"dims":{
"d":20,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.1,
"pull_is_estimate":true
},
{
"id":"disc-20x4",
"shape":"disc",
"dims":{
"d":20,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.51,
"pull_is_estimate":true
},
{
"id":"disc-20x5",
"shape":"disc",
"dims":{
"d":20,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.09,
"pull_is_estimate":true
},
{
"id":"disc-20x6",
"shape":"disc",
"dims":{
"d":20,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.74,
"pull_is_estimate":true
},
{
"id":"disc-20x8",
"shape":"disc",
"dims":{
"d":20,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.93,
"pull_is_estimate":true
},
{
"id":"disc-20x10",
"shape":"disc",
"dims":{
"d":20,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.73,
"pull_is_estimate":true
},
{
"id":"disc-22x1p5",
"shape":"disc",
"dims":{
"d":22,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.56,
"pull_is_estimate":true
},
{
"id":"disc-22x2",
"shape":"disc",
"dims":{
"d":22,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.99,
"pull_is_estimate":true
},
{
"id":"disc-22x3",
"shape":"disc",
"dims":{
"d":22,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.13,
"pull_is_estimate":true
},
{
"id":"disc-22x4",
"shape":"disc",
"dims":{
"d":22,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.6,
"pull_is_estimate":true
},
{
"id":"disc-22x5",
"shape":"disc",
"dims":{
"d":22,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.27,
"pull_is_estimate":true
},
{
"id":"disc-22x6",
"shape":"disc",
"dims":{
"d":22,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.06,
"pull_is_estimate":true
},
{
"id":"disc-22x8",
"shape":"disc",
"dims":{
"d":22,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":10.65,
"pull_is_estimate":true
},
{
"id":"disc-22x10",
"shape":"disc",
"dims":{
"d":22,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.93,
"pull_is_estimate":true
},
{
"id":"disc-25x1p5",
"shape":"disc",
"dims":{
"d":25,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.56,
"pull_is_estimate":true
},
{
"id":"disc-25x2",
"shape":"disc",
"dims":{
"d":25,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.99,
"pull_is_estimate":true
},
{
"id":"disc-25x3",
"shape":"disc",
"dims":{
"d":25,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.17,
"pull_is_estimate":true
},
{
"id":"disc-25x4",
"shape":"disc",
"dims":{
"d":25,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.69,
"pull_is_estimate":true
},
{
"id":"disc-25x5",
"shape":"disc",
"dims":{
"d":25,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.49,
"pull_is_estimate":true
},
{
"id":"disc-25x6",
"shape":"disc",
"dims":{
"d":25,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.45,
"pull_is_estimate":true
},
{
"id":"disc-25x8",
"shape":"disc",
"dims":{
"d":25,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.56,
"pull_is_estimate":true
},
{
"id":"disc-25x10",
"shape":"disc",
"dims":{
"d":25,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":15.52,
"pull_is_estimate":true
},
{
"id":"disc-26x1p5",
"shape":"disc",
"dims":{
"d":26,
"t":1.5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.57,
"pull_is_estimate":true
},
{
"id":"disc-26x2",
"shape":"disc",
"dims":{
"d":26,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.99,
"pull_is_estimate":true
},
{
"id":"disc-26x3",
"shape":"disc",
"dims":{
"d":26,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.17,
"pull_is_estimate":true
},
{
"id":"disc-26x4",
"shape":"disc",
"dims":{
"d":26,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.72,
"pull_is_estimate":true
},
{
"id":"disc-26x5",
"shape":"disc",
"dims":{
"d":26,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.54,
"pull_is_estimate":true
},
{
"id":"disc-26x6",
"shape":"disc",
"dims":{
"d":26,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.55,
"pull_is_estimate":true
},
{
"id":"disc-26x8",
"shape":"disc",
"dims":{
"d":26,
"t":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.81,
"pull_is_estimate":true
},
{
"id":"disc-26x10",
"shape":"disc",
"dims":{
"d":26,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":15.99,
"pull_is_estimate":true
},
{
"id":"disc-27x1p5",
"shape":"disc",
"dims":{
"d":27,
"t":1.5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.57,
"pull_is_estimate":true
},
{
"id":"disc-27x2",
"shape":"disc",
"dims":{
"d":27,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.0,
"pull_is_estimate":true
},
{
"id":"disc-27x3",
"shape":"disc",
"dims":{
"d":27,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.18,
"pull_is_estimate":true
},
{
"id":"disc-27x4",
"shape":"disc",
"dims":{
"d":27,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.74,
"pull_is_estimate":true
},
{
"id":"disc-27x5",
"shape":"disc",
"dims":{
"d":27,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.6,
"pull_is_estimate":true
},
{
"id":"disc-27x6",
"shape":"disc",
"dims":{
"d":27,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.65,
"pull_is_estimate":true
},
{
"id":"disc-27x8",
"shape":"disc",
"dims":{
"d":27,
"t":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.06,
"pull_is_estimate":true
},
{
"id":"disc-27x10",
"shape":"disc",
"dims":{
"d":27,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":16.43,
"pull_is_estimate":true
},
{
"id":"disc-30x1p5",
"shape":"disc",
"dims":{
"d":30,
"t":1.5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.57,
"pull_is_estimate":true
},
{
"id":"disc-30x2",
"shape":"disc",
"dims":{
"d":30,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.0,
"pull_is_estimate":true
},
{
"id":"disc-30x3",
"shape":"disc",
"dims":{
"d":30,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.2,
"pull_is_estimate":true
},
{
"id":"disc-30x4",
"shape":"disc",
"dims":{
"d":30,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.8,
"pull_is_estimate":true
},
{
"id":"disc-30x5",
"shape":"disc",
"dims":{
"d":30,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.73,
"pull_is_estimate":true
},
{
"id":"disc-30x6",
"shape":"disc",
"dims":{
"d":30,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.9,
"pull_is_estimate":true
},
{
"id":"disc-30x8",
"shape":"disc",
"dims":{
"d":30,
"t":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.68,
"pull_is_estimate":true
},
{
"id":"disc-30x10",
"shape":"disc",
"dims":{
"d":30,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":17.62,
"pull_is_estimate":true
},
{
"id":"disc-32x2",
"shape":"disc",
"dims":{
"d":32,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.0,
"pull_is_estimate":true
},
{
"id":"disc-32x3",
"shape":"disc",
"dims":{
"d":32,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.21,
"pull_is_estimate":true
},
{
"id":"disc-32x4",
"shape":"disc",
"dims":{
"d":32,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.83,
"pull_is_estimate":true
},
{
"id":"disc-32x5",
"shape":"disc",
"dims":{
"d":32,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.8,
"pull_is_estimate":true
},
{
"id":"disc-32x6",
"shape":"disc",
"dims":{
"d":32,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.03,
"pull_is_estimate":true
},
{
"id":"disc-32x8",
"shape":"disc",
"dims":{
"d":32,
"t":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.03,
"pull_is_estimate":true
},
{
"id":"disc-32x10",
"shape":"disc",
"dims":{
"d":32,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":18.3,
"pull_is_estimate":true
},
{
"id":"disc-35x2",
"shape":"disc",
"dims":{
"d":35,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.0,
"pull_is_estimate":true
},
{
"id":"disc-35x3",
"shape":"disc",
"dims":{
"d":35,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.23,
"pull_is_estimate":true
},
{
"id":"disc-35x4",
"shape":"disc",
"dims":{
"d":35,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.87,
"pull_is_estimate":true
},
{
"id":"disc-35x5",
"shape":"disc",
"dims":{
"d":35,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.88,
"pull_is_estimate":true
},
{
"id":"disc-35x6",
"shape":"disc",
"dims":{
"d":35,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.2,
"pull_is_estimate":true
},
{
"id":"disc-35x8",
"shape":"disc",
"dims":{
"d":35,
"t":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.47,
"pull_is_estimate":true
},
{
"id":"disc-35x10",
"shape":"disc",
"dims":{
"d":35,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":19.19,
"pull_is_estimate":true
},
{
"id":"disc-40x2",
"shape":"disc",
"dims":{
"d":40,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.01,
"pull_is_estimate":true
},
{
"id":"disc-40x3",
"shape":"disc",
"dims":{
"d":40,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.24,
"pull_is_estimate":true
},
{
"id":"disc-40x4",
"shape":"disc",
"dims":{
"d":40,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.92,
"pull_is_estimate":true
},
{
"id":"disc-40x5",
"shape":"disc",
"dims":{
"d":40,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.99,
"pull_is_estimate":true
},
{
"id":"disc-40x6",
"shape":"disc",
"dims":{
"d":40,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.41,
"pull_is_estimate":true
},
{
"id":"disc-40x8",
"shape":"disc",
"dims":{
"d":40,
"t":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":14.04,
"pull_is_estimate":true
},
{
"id":"disc-40x10",
"shape":"disc",
"dims":{
"d":40,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":20.36,
"pull_is_estimate":true
},
{
"id":"disc-45x3",
"shape":"disc",
"dims":{
"d":45,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.25,
"pull_is_estimate":true
},
{
"id":"disc-45x4",
"shape":"disc",
"dims":{
"d":45,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.95,
"pull_is_estimate":true
},
{
"id":"disc-45x5",
"shape":"disc",
"dims":{
"d":45,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.06,
"pull_is_estimate":true
},
{
"id":"disc-45x6",
"shape":"disc",
"dims":{
"d":45,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.55,
"pull_is_estimate":true
},
{
"id":"disc-45x8",
"shape":"disc",
"dims":{
"d":45,
"t":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":14.46,
"pull_is_estimate":true
},
{
"id":"disc-45x10",
"shape":"disc",
"dims":{
"d":45,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":21.25,
"pull_is_estimate":true
},
{
"id":"disc-50x3",
"shape":"disc",
"dims":{
"d":50,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.26,
"pull_is_estimate":true
},
{
"id":"disc-50x4",
"shape":"disc",
"dims":{
"d":50,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.97,
"pull_is_estimate":true
},
{
"id":"disc-50x5",
"shape":"disc",
"dims":{
"d":50,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.12,
"pull_is_estimate":true
},
{
"id":"disc-50x6",
"shape":"disc",
"dims":{
"d":50,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.66,
"pull_is_estimate":true
},
{
"id":"disc-50x8",
"shape":"disc",
"dims":{
"d":50,
"t":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":14.78,
"pull_is_estimate":true
},
{
"id":"disc-50x10",
"shape":"disc",
"dims":{
"d":50,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":21.94,
"pull_is_estimate":true
},
{
"id":"rod-1x2",
"shape":"rod",
"dims":{
"d":1,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"rod-1x3",
"shape":"rod",
"dims":{
"d":1,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"rod-1x4",
"shape":"rod",
"dims":{
"d":1,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"rod-1x5",
"shape":"rod",
"dims":{
"d":1,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"rod-1x6",
"shape":"rod",
"dims":{
"d":1,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"rod-1x8",
"shape":"rod",
"dims":{
"d":1,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"rod-1x10",
"shape":"rod",
"dims":{
"d":1,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"rod-1x12",
"shape":"rod",
"dims":{
"d":1,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"rod-1p5x2",
"shape":"rod",
"dims":{
"d":1.5,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-1p5x3",
"shape":"rod",
"dims":{
"d":1.5,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-1p5x4",
"shape":"rod",
"dims":{
"d":1.5,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-1p5x5",
"shape":"rod",
"dims":{
"d":1.5,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-1p5x6",
"shape":"rod",
"dims":{
"d":1.5,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-1p5x8",
"shape":"rod",
"dims":{
"d":1.5,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-1p5x10",
"shape":"rod",
"dims":{
"d":1.5,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-1p5x12",
"shape":"rod",
"dims":{
"d":1.5,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-1p5x15",
"shape":"rod",
"dims":{
"d":1.5,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"rod-2x3",
"shape":"rod",
"dims":{
"d":2,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.23,
"pull_is_estimate":true
},
{
"id":"rod-2x4",
"shape":"rod",
"dims":{
"d":2,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"rod-2x5",
"shape":"rod",
"dims":{
"d":2,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"rod-2x6",
"shape":"rod",
"dims":{
"d":2,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"rod-2x8",
"shape":"rod",
"dims":{
"d":2,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"rod-2x10",
"shape":"rod",
"dims":{
"d":2,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"rod-2x12",
"shape":"rod",
"dims":{
"d":2,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"rod-2x15",
"shape":"rod",
"dims":{
"d":2,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"rod-2x20",
"shape":"rod",
"dims":{
"d":2,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"rod-3x4",
"shape":"rod",
"dims":{
"d":3,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.5,
"pull_is_estimate":true
},
{
"id":"rod-3x5",
"shape":"rod",
"dims":{
"d":3,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.53,
"pull_is_estimate":true
},
{
"id":"rod-3x6",
"shape":"rod",
"dims":{
"d":3,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"rod-3x8",
"shape":"rod",
"dims":{
"d":3,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"rod-3x10",
"shape":"rod",
"dims":{
"d":3,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"rod-3x12",
"shape":"rod",
"dims":{
"d":3,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"rod-3x15",
"shape":"rod",
"dims":{
"d":3,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"rod-3x20",
"shape":"rod",
"dims":{
"d":3,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"rod-3x25",
"shape":"rod",
"dims":{
"d":3,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"rod-3x30",
"shape":"rod",
"dims":{
"d":3,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"rod-4x5",
"shape":"rod",
"dims":{
"d":4,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.88,
"pull_is_estimate":true
},
{
"id":"rod-4x6",
"shape":"rod",
"dims":{
"d":4,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.92,
"pull_is_estimate":true
},
{
"id":"rod-4x8",
"shape":"rod",
"dims":{
"d":4,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"rod-4x10",
"shape":"rod",
"dims":{
"d":4,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"rod-4x12",
"shape":"rod",
"dims":{
"d":4,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"rod-4x15",
"shape":"rod",
"dims":{
"d":4,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"rod-4x20",
"shape":"rod",
"dims":{
"d":4,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"rod-4x25",
"shape":"rod",
"dims":{
"d":4,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"rod-4x30",
"shape":"rod",
"dims":{
"d":4,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"rod-4x40",
"shape":"rod",
"dims":{
"d":4,
"t":40
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"rod-5x6",
"shape":"rod",
"dims":{
"d":5,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.36,
"pull_is_estimate":true
},
{
"id":"rod-5x8",
"shape":"rod",
"dims":{
"d":5,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.45,
"pull_is_estimate":true
},
{
"id":"rod-5x10",
"shape":"rod",
"dims":{
"d":5,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"rod-5x12",
"shape":"rod",
"dims":{
"d":5,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"rod-5x15",
"shape":"rod",
"dims":{
"d":5,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"rod-5x20",
"shape":"rod",
"dims":{
"d":5,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"rod-5x25",
"shape":"rod",
"dims":{
"d":5,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"rod-5x30",
"shape":"rod",
"dims":{
"d":5,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"rod-5x40",
"shape":"rod",
"dims":{
"d":5,
"t":40
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"rod-5x50",
"shape":"rod",
"dims":{
"d":5,
"t":50
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"rod-6x8",
"shape":"rod",
"dims":{
"d":6,
"t":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.01,
"pull_is_estimate":true
},
{
"id":"rod-6x10",
"shape":"rod",
"dims":{
"d":6,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.1,
"pull_is_estimate":true
},
{
"id":"rod-6x12",
"shape":"rod",
"dims":{
"d":6,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.16,
"pull_is_estimate":true
},
{
"id":"rod-6x15",
"shape":"rod",
"dims":{
"d":6,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.16,
"pull_is_estimate":true
},
{
"id":"rod-6x20",
"shape":"rod",
"dims":{
"d":6,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.16,
"pull_is_estimate":true
},
{
"id":"rod-6x25",
"shape":"rod",
"dims":{
"d":6,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.16,
"pull_is_estimate":true
},
{
"id":"rod-6x30",
"shape":"rod",
"dims":{
"d":6,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.16,
"pull_is_estimate":true
},
{
"id":"rod-6x40",
"shape":"rod",
"dims":{
"d":6,
"t":40
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.16,
"pull_is_estimate":true
},
{
"id":"rod-6x50",
"shape":"rod",
"dims":{
"d":6,
"t":50
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.16,
"pull_is_estimate":true
},
{
"id":"rod-8x10",
"shape":"rod",
"dims":{
"d":8,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.51,
"pull_is_estimate":true
},
{
"id":"rod-8x12",
"shape":"rod",
"dims":{
"d":8,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.66,
"pull_is_estimate":true
},
{
"id":"rod-8x15",
"shape":"rod",
"dims":{
"d":8,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.8,
"pull_is_estimate":true
},
{
"id":"rod-8x20",
"shape":"rod",
"dims":{
"d":8,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.83,
"pull_is_estimate":true
},
{
"id":"rod-8x25",
"shape":"rod",
"dims":{
"d":8,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.83,
"pull_is_estimate":true
},
{
"id":"rod-8x30",
"shape":"rod",
"dims":{
"d":8,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.83,
"pull_is_estimate":true
},
{
"id":"rod-8x40",
"shape":"rod",
"dims":{
"d":8,
"t":40
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.83,
"pull_is_estimate":true
},
{
"id":"rod-8x50",
"shape":"rod",
"dims":{
"d":8,
"t":50
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.83,
"pull_is_estimate":true
},
{
"id":"rod-10x12",
"shape":"rod",
"dims":{
"d":10,
"t":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.42,
"pull_is_estimate":true
},
{
"id":"rod-10x15",
"shape":"rod",
"dims":{
"d":10,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.73,
"pull_is_estimate":true
},
{
"id":"rod-10x20",
"shape":"rod",
"dims":{
"d":10,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.99,
"pull_is_estimate":true
},
{
"id":"rod-10x25",
"shape":"rod",
"dims":{
"d":10,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.99,
"pull_is_estimate":true
},
{
"id":"rod-10x30",
"shape":"rod",
"dims":{
"d":10,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.99,
"pull_is_estimate":true
},
{
"id":"rod-10x40",
"shape":"rod",
"dims":{
"d":10,
"t":40
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.99,
"pull_is_estimate":true
},
{
"id":"rod-10x50",
"shape":"rod",
"dims":{
"d":10,
"t":50
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.99,
"pull_is_estimate":true
},
{
"id":"rod-12x15",
"shape":"rod",
"dims":{
"d":12,
"t":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.9,
"pull_is_estimate":true
},
{
"id":"rod-12x20",
"shape":"rod",
"dims":{
"d":12,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.41,
"pull_is_estimate":true
},
{
"id":"rod-12x25",
"shape":"rod",
"dims":{
"d":12,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.62,
"pull_is_estimate":true
},
{
"id":"rod-12x30",
"shape":"rod",
"dims":{
"d":12,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.62,
"pull_is_estimate":true
},
{
"id":"rod-12x40",
"shape":"rod",
"dims":{
"d":12,
"t":40
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.62,
"pull_is_estimate":true
},
{
"id":"rod-12x50",
"shape":"rod",
"dims":{
"d":12,
"t":50
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.62,
"pull_is_estimate":true
},
{
"id":"rod-15x20",
"shape":"rod",
"dims":{
"d":15,
"t":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.55,
"pull_is_estimate":true
},
{
"id":"rod-15x25",
"shape":"rod",
"dims":{
"d":15,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.13,
"pull_is_estimate":true
},
{
"id":"rod-15x30",
"shape":"rod",
"dims":{
"d":15,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.47,
"pull_is_estimate":true
},
{
"id":"rod-15x40",
"shape":"rod",
"dims":{
"d":15,
"t":40
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.47,
"pull_is_estimate":true
},
{
"id":"rod-15x50",
"shape":"rod",
"dims":{
"d":15,
"t":50
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.47,
"pull_is_estimate":true
},
{
"id":"rod-20x25",
"shape":"rod",
"dims":{
"d":20,
"t":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":21.94,
"pull_is_estimate":true
},
{
"id":"rod-20x30",
"shape":"rod",
"dims":{
"d":20,
"t":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":22.91,
"pull_is_estimate":true
},
{
"id":"rod-20x40",
"shape":"rod",
"dims":{
"d":20,
"t":40
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":23.95,
"pull_is_estimate":true
},
{
"id":"rod-20x50",
"shape":"rod",
"dims":{
"d":20,
"t":50
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":23.95,
"pull_is_estimate":true
},
{
"id":"block-5x2x1",
"shape":"block",
"dims":{
"l":5,
"w":2,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.19,
"pull_is_estimate":true
},
{
"id":"block-5x2x1p5",
"shape":"block",
"dims":{
"l":5,
"w":2,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.34,
"pull_is_estimate":true
},
{
"id":"block-5x2x2",
"shape":"block",
"dims":{
"l":5,
"w":2,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.45,
"pull_is_estimate":true
},
{
"id":"block-5x3x1",
"shape":"block",
"dims":{
"l":5,
"w":3,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.21,
"pull_is_estimate":true
},
{
"id":"block-5x3x1p5",
"shape":"block",
"dims":{
"l":5,
"w":3,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.39,
"pull_is_estimate":true
},
{
"id":"block-5x3x2",
"shape":"block",
"dims":{
"l":5,
"w":3,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.55,
"pull_is_estimate":true
},
{
"id":"block-5x3x3",
"shape":"block",
"dims":{
"l":5,
"w":3,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.79,
"pull_is_estimate":true
},
{
"id":"block-5x5x1",
"shape":"block",
"dims":{
"l":5,
"w":5,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.23,
"pull_is_estimate":true
},
{
"id":"block-5x5x1p5",
"shape":"block",
"dims":{
"l":5,
"w":5,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.45,
"pull_is_estimate":true
},
{
"id":"block-5x5x2",
"shape":"block",
"dims":{
"l":5,
"w":5,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.68,
"pull_is_estimate":true
},
{
"id":"block-5x5x3",
"shape":"block",
"dims":{
"l":5,
"w":5,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.07,
"pull_is_estimate":true
},
{
"id":"block-5x5x4",
"shape":"block",
"dims":{
"l":5,
"w":5,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.35,
"pull_is_estimate":true
},
{
"id":"block-6x3x1",
"shape":"block",
"dims":{
"l":6,
"w":3,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.22,
"pull_is_estimate":true
},
{
"id":"block-6x3x1p5",
"shape":"block",
"dims":{
"l":6,
"w":3,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.41,
"pull_is_estimate":true
},
{
"id":"block-6x3x2",
"shape":"block",
"dims":{
"l":6,
"w":3,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.6,
"pull_is_estimate":true
},
{
"id":"block-6x3x3",
"shape":"block",
"dims":{
"l":6,
"w":3,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.89,
"pull_is_estimate":true
},
{
"id":"block-6x6x1",
"shape":"block",
"dims":{
"l":6,
"w":6,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.23,
"pull_is_estimate":true
},
{
"id":"block-6x6x1p5",
"shape":"block",
"dims":{
"l":6,
"w":6,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.48,
"pull_is_estimate":true
},
{
"id":"block-6x6x2",
"shape":"block",
"dims":{
"l":6,
"w":6,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.75,
"pull_is_estimate":true
},
{
"id":"block-6x6x3",
"shape":"block",
"dims":{
"l":6,
"w":6,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.28,
"pull_is_estimate":true
},
{
"id":"block-6x6x4",
"shape":"block",
"dims":{
"l":6,
"w":6,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.7,
"pull_is_estimate":true
},
{
"id":"block-6x6x5",
"shape":"block",
"dims":{
"l":6,
"w":6,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.0,
"pull_is_estimate":true
},
{
"id":"block-8x4x1",
"shape":"block",
"dims":{
"l":8,
"w":4,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.23,
"pull_is_estimate":true
},
{
"id":"block-8x4x1p5",
"shape":"block",
"dims":{
"l":8,
"w":4,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.47,
"pull_is_estimate":true
},
{
"id":"block-8x4x2",
"shape":"block",
"dims":{
"l":8,
"w":4,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.73,
"pull_is_estimate":true
},
{
"id":"block-8x4x3",
"shape":"block",
"dims":{
"l":8,
"w":4,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.22,
"pull_is_estimate":true
},
{
"id":"block-8x4x4",
"shape":"block",
"dims":{
"l":8,
"w":4,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.58,
"pull_is_estimate":true
},
{
"id":"block-8x8x1",
"shape":"block",
"dims":{
"l":8,
"w":8,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"block-8x8x1p5",
"shape":"block",
"dims":{
"l":8,
"w":8,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.52,
"pull_is_estimate":true
},
{
"id":"block-8x8x2",
"shape":"block",
"dims":{
"l":8,
"w":8,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.85,
"pull_is_estimate":true
},
{
"id":"block-8x8x3",
"shape":"block",
"dims":{
"l":8,
"w":8,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.59,
"pull_is_estimate":true
},
{
"id":"block-8x8x4",
"shape":"block",
"dims":{
"l":8,
"w":8,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.28,
"pull_is_estimate":true
},
{
"id":"block-8x8x5",
"shape":"block",
"dims":{
"l":8,
"w":8,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.86,
"pull_is_estimate":true
},
{
"id":"block-8x8x6",
"shape":"block",
"dims":{
"l":8,
"w":8,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.31,
"pull_is_estimate":true
},
{
"id":"block-10x2x1",
"shape":"block",
"dims":{
"l":10,
"w":2,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.22,
"pull_is_estimate":true
},
{
"id":"block-10x2x1p5",
"shape":"block",
"dims":{
"l":10,
"w":2,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.42,
"pull_is_estimate":true
},
{
"id":"block-10x2x2",
"shape":"block",
"dims":{
"l":10,
"w":2,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.63,
"pull_is_estimate":true
},
{
"id":"block-10x3x1",
"shape":"block",
"dims":{
"l":10,
"w":3,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.23,
"pull_is_estimate":true
},
{
"id":"block-10x3x1p5",
"shape":"block",
"dims":{
"l":10,
"w":3,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.46,
"pull_is_estimate":true
},
{
"id":"block-10x3x2",
"shape":"block",
"dims":{
"l":10,
"w":3,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.72,
"pull_is_estimate":true
},
{
"id":"block-10x3x3",
"shape":"block",
"dims":{
"l":10,
"w":3,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.18,
"pull_is_estimate":true
},
{
"id":"block-10x4x1",
"shape":"block",
"dims":{
"l":10,
"w":4,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"block-10x4x1p5",
"shape":"block",
"dims":{
"l":10,
"w":4,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.49,
"pull_is_estimate":true
},
{
"id":"block-10x4x2",
"shape":"block",
"dims":{
"l":10,
"w":4,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.77,
"pull_is_estimate":true
},
{
"id":"block-10x4x3",
"shape":"block",
"dims":{
"l":10,
"w":4,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.34,
"pull_is_estimate":true
},
{
"id":"block-10x4x4",
"shape":"block",
"dims":{
"l":10,
"w":4,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.8,
"pull_is_estimate":true
},
{
"id":"block-10x5x1",
"shape":"block",
"dims":{
"l":10,
"w":5,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"block-10x5x1p5",
"shape":"block",
"dims":{
"l":10,
"w":5,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.5,
"pull_is_estimate":true
},
{
"id":"block-10x5x2",
"shape":"block",
"dims":{
"l":10,
"w":5,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.81,
"pull_is_estimate":true
},
{
"id":"block-10x5x3",
"shape":"block",
"dims":{
"l":10,
"w":5,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.46,
"pull_is_estimate":true
},
{
"id":"block-10x5x4",
"shape":"block",
"dims":{
"l":10,
"w":5,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.03,
"pull_is_estimate":true
},
{
"id":"block-10x5x5",
"shape":"block",
"dims":{
"l":10,
"w":5,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.47,
"pull_is_estimate":true
},
{
"id":"block-10x10x1p5",
"shape":"block",
"dims":{
"l":10,
"w":10,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.53,
"pull_is_estimate":true
},
{
"id":"block-10x10x2",
"shape":"block",
"dims":{
"l":10,
"w":10,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.9,
"pull_is_estimate":true
},
{
"id":"block-10x10x3",
"shape":"block",
"dims":{
"l":10,
"w":10,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.79,
"pull_is_estimate":true
},
{
"id":"block-10x10x4",
"shape":"block",
"dims":{
"l":10,
"w":10,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.71,
"pull_is_estimate":true
},
{
"id":"block-10x10x5",
"shape":"block",
"dims":{
"l":10,
"w":10,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.56,
"pull_is_estimate":true
},
{
"id":"block-10x10x6",
"shape":"block",
"dims":{
"l":10,
"w":10,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.3,
"pull_is_estimate":true
},
{
"id":"block-10x10x8",
"shape":"block",
"dims":{
"l":10,
"w":10,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.41,
"pull_is_estimate":true
},
{
"id":"block-12x4x1",
"shape":"block",
"dims":{
"l":12,
"w":4,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"block-12x4x1p5",
"shape":"block",
"dims":{
"l":12,
"w":4,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.5,
"pull_is_estimate":true
},
{
"id":"block-12x4x2",
"shape":"block",
"dims":{
"l":12,
"w":4,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.81,
"pull_is_estimate":true
},
{
"id":"block-12x4x3",
"shape":"block",
"dims":{
"l":12,
"w":4,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.44,
"pull_is_estimate":true
},
{
"id":"block-12x4x4",
"shape":"block",
"dims":{
"l":12,
"w":4,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.99,
"pull_is_estimate":true
},
{
"id":"block-12x6x1",
"shape":"block",
"dims":{
"l":12,
"w":6,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"block-12x6x1p5",
"shape":"block",
"dims":{
"l":12,
"w":6,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.52,
"pull_is_estimate":true
},
{
"id":"block-12x6x2",
"shape":"block",
"dims":{
"l":12,
"w":6,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.87,
"pull_is_estimate":true
},
{
"id":"block-12x6x3",
"shape":"block",
"dims":{
"l":12,
"w":6,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.64,
"pull_is_estimate":true
},
{
"id":"block-12x6x4",
"shape":"block",
"dims":{
"l":12,
"w":6,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.4,
"pull_is_estimate":true
},
{
"id":"block-12x6x5",
"shape":"block",
"dims":{
"l":12,
"w":6,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.04,
"pull_is_estimate":true
},
{
"id":"block-12x6x6",
"shape":"block",
"dims":{
"l":12,
"w":6,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.56,
"pull_is_estimate":true
},
{
"id":"block-12x12x1p5",
"shape":"block",
"dims":{
"l":12,
"w":12,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.55,
"pull_is_estimate":true
},
{
"id":"block-12x12x2",
"shape":"block",
"dims":{
"l":12,
"w":12,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.94,
"pull_is_estimate":true
},
{
"id":"block-12x12x3",
"shape":"block",
"dims":{
"l":12,
"w":12,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.91,
"pull_is_estimate":true
},
{
"id":"block-12x12x4",
"shape":"block",
"dims":{
"l":12,
"w":12,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.02,
"pull_is_estimate":true
},
{
"id":"block-12x12x5",
"shape":"block",
"dims":{
"l":12,
"w":12,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.12,
"pull_is_estimate":true
},
{
"id":"block-12x12x6",
"shape":"block",
"dims":{
"l":12,
"w":12,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.13,
"pull_is_estimate":true
},
{
"id":"block-12x12x8",
"shape":"block",
"dims":{
"l":12,
"w":12,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.8,
"pull_is_estimate":true
},
{
"id":"block-12x12x10",
"shape":"block",
"dims":{
"l":12,
"w":12,
"h":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.0,
"pull_is_estimate":true
},
{
"id":"block-15x5x1",
"shape":"block",
"dims":{
"l":15,
"w":5,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"block-15x5x1p5",
"shape":"block",
"dims":{
"l":15,
"w":5,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.52,
"pull_is_estimate":true
},
{
"id":"block-15x5x2",
"shape":"block",
"dims":{
"l":15,
"w":5,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.87,
"pull_is_estimate":true
},
{
"id":"block-15x5x3",
"shape":"block",
"dims":{
"l":15,
"w":5,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.66,
"pull_is_estimate":true
},
{
"id":"block-15x5x4",
"shape":"block",
"dims":{
"l":15,
"w":5,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.44,
"pull_is_estimate":true
},
{
"id":"block-15x5x5",
"shape":"block",
"dims":{
"l":15,
"w":5,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.11,
"pull_is_estimate":true
},
{
"id":"block-15x10x1p5",
"shape":"block",
"dims":{
"l":15,
"w":10,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.55,
"pull_is_estimate":true
},
{
"id":"block-15x10x2",
"shape":"block",
"dims":{
"l":15,
"w":10,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.94,
"pull_is_estimate":true
},
{
"id":"block-15x10x3",
"shape":"block",
"dims":{
"l":15,
"w":10,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.93,
"pull_is_estimate":true
},
{
"id":"block-15x10x4",
"shape":"block",
"dims":{
"l":15,
"w":10,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.05,
"pull_is_estimate":true
},
{
"id":"block-15x10x5",
"shape":"block",
"dims":{
"l":15,
"w":10,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.18,
"pull_is_estimate":true
},
{
"id":"block-15x10x6",
"shape":"block",
"dims":{
"l":15,
"w":10,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.22,
"pull_is_estimate":true
},
{
"id":"block-15x10x8",
"shape":"block",
"dims":{
"l":15,
"w":10,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.96,
"pull_is_estimate":true
},
{
"id":"block-15x10x10",
"shape":"block",
"dims":{
"l":15,
"w":10,
"h":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.22,
"pull_is_estimate":true
},
{
"id":"block-15x15x2",
"shape":"block",
"dims":{
"l":15,
"w":15,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"block-15x15x3",
"shape":"block",
"dims":{
"l":15,
"w":15,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.03,
"pull_is_estimate":true
},
{
"id":"block-15x15x4",
"shape":"block",
"dims":{
"l":15,
"w":15,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.33,
"pull_is_estimate":true
},
{
"id":"block-15x15x5",
"shape":"block",
"dims":{
"l":15,
"w":15,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.72,
"pull_is_estimate":true
},
{
"id":"block-15x15x6",
"shape":"block",
"dims":{
"l":15,
"w":15,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.1,
"pull_is_estimate":true
},
{
"id":"block-15x15x8",
"shape":"block",
"dims":{
"l":15,
"w":15,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.6,
"pull_is_estimate":true
},
{
"id":"block-15x15x10",
"shape":"block",
"dims":{
"l":15,
"w":15,
"h":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":10.62,
"pull_is_estimate":true
},
{
"id":"block-20x5x1",
"shape":"block",
"dims":{
"l":20,
"w":5,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"block-20x5x1p5",
"shape":"block",
"dims":{
"l":20,
"w":5,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.53,
"pull_is_estimate":true
},
{
"id":"block-20x5x2",
"shape":"block",
"dims":{
"l":20,
"w":5,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.9,
"pull_is_estimate":true
},
{
"id":"block-20x5x3",
"shape":"block",
"dims":{
"l":20,
"w":5,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.79,
"pull_is_estimate":true
},
{
"id":"block-20x5x4",
"shape":"block",
"dims":{
"l":20,
"w":5,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.71,
"pull_is_estimate":true
},
{
"id":"block-20x5x5",
"shape":"block",
"dims":{
"l":20,
"w":5,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.56,
"pull_is_estimate":true
},
{
"id":"block-20x10x1p5",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.55,
"pull_is_estimate":true
},
{
"id":"block-20x10x2",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.96,
"pull_is_estimate":true
},
{
"id":"block-20x10x3",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.01,
"pull_is_estimate":true
},
{
"id":"block-20x10x4",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.25,
"pull_is_estimate":true
},
{
"id":"block-20x10x5",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.57,
"pull_is_estimate":true
},
{
"id":"block-20x10x6",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.85,
"pull_is_estimate":true
},
{
"id":"block-20x10x8",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.12,
"pull_is_estimate":true
},
{
"id":"block-20x10x10",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.9,
"pull_is_estimate":true
},
{
"id":"block-20x15x2",
"shape":"block",
"dims":{
"l":20,
"w":15,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.98,
"pull_is_estimate":true
},
{
"id":"block-20x15x3",
"shape":"block",
"dims":{
"l":20,
"w":15,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.09,
"pull_is_estimate":true
},
{
"id":"block-20x15x4",
"shape":"block",
"dims":{
"l":20,
"w":15,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.49,
"pull_is_estimate":true
},
{
"id":"block-20x15x5",
"shape":"block",
"dims":{
"l":20,
"w":15,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.04,
"pull_is_estimate":true
},
{
"id":"block-20x15x6",
"shape":"block",
"dims":{
"l":20,
"w":15,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.65,
"pull_is_estimate":true
},
{
"id":"block-20x15x8",
"shape":"block",
"dims":{
"l":20,
"w":15,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.75,
"pull_is_estimate":true
},
{
"id":"block-20x15x10",
"shape":"block",
"dims":{
"l":20,
"w":15,
"h":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.43,
"pull_is_estimate":true
},
{
"id":"block-20x20x3",
"shape":"block",
"dims":{
"l":20,
"w":20,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.14,
"pull_is_estimate":true
},
{
"id":"block-20x20x4",
"shape":"block",
"dims":{
"l":20,
"w":20,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.62,
"pull_is_estimate":true
},
{
"id":"block-20x20x5",
"shape":"block",
"dims":{
"l":20,
"w":20,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.32,
"pull_is_estimate":true
},
{
"id":"block-20x20x6",
"shape":"block",
"dims":{
"l":20,
"w":20,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.14,
"pull_is_estimate":true
},
{
"id":"block-20x20x8",
"shape":"block",
"dims":{
"l":20,
"w":20,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":10.84,
"pull_is_estimate":true
},
{
"id":"block-20x20x10",
"shape":"block",
"dims":{
"l":20,
"w":20,
"h":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":14.25,
"pull_is_estimate":true
},
{
"id":"block-25x5x1",
"shape":"block",
"dims":{
"l":25,
"w":5,
"h":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"block-25x5x2",
"shape":"block",
"dims":{
"l":25,
"w":5,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.93,
"pull_is_estimate":true
},
{
"id":"block-25x5x3",
"shape":"block",
"dims":{
"l":25,
"w":5,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.87,
"pull_is_estimate":true
},
{
"id":"block-25x5x4",
"shape":"block",
"dims":{
"l":25,
"w":5,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.9,
"pull_is_estimate":true
},
{
"id":"block-25x5x5",
"shape":"block",
"dims":{
"l":25,
"w":5,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.91,
"pull_is_estimate":true
},
{
"id":"block-25x10x2",
"shape":"block",
"dims":{
"l":25,
"w":10,
"h":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.97,
"pull_is_estimate":true
},
{
"id":"block-25x10x3",
"shape":"block",
"dims":{
"l":25,
"w":10,
"h":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.06,
"pull_is_estimate":true
},
{
"id":"block-25x10x4",
"shape":"block",
"dims":{
"l":25,
"w":10,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.39,
"pull_is_estimate":true
},
{
"id":"block-25x10x5",
"shape":"block",
"dims":{
"l":25,
"w":10,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.84,
"pull_is_estimate":true
},
{
"id":"block-25x10x6",
"shape":"block",
"dims":{
"l":25,
"w":10,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.31,
"pull_is_estimate":true
},
{
"id":"block-25x10x8",
"shape":"block",
"dims":{
"l":25,
"w":10,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.03,
"pull_is_estimate":true
},
{
"id":"block-25x10x10",
"shape":"block",
"dims":{
"l":25,
"w":10,
"h":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.28,
"pull_is_estimate":true
},
{
"id":"block-25x25x4",
"shape":"block",
"dims":{
"l":25,
"w":25,
"h":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.77,
"pull_is_estimate":true
},
{
"id":"block-25x25x5",
"shape":"block",
"dims":{
"l":25,
"w":25,
"h":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.65,
"pull_is_estimate":true
},
{
"id":"block-25x25x6",
"shape":"block",
"dims":{
"l":25,
"w":25,
"h":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.76,
"pull_is_estimate":true
},
{
"id":"block-25x25x8",
"shape":"block",
"dims":{
"l":25,
"w":25,
"h":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.32,
"pull_is_estimate":true
},
{
"id":"block-25x25x10",
"shape":"block",
"dims":{
"l":25,
"w":25,
"h":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":16.94,
"pull_is_estimate":true
},
{
"id":"block-30x5x1",
"shape":"block",
"dims":{
"l":30,
"w":5,
"h":1
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"block-30x5x2",
"shape":"block",
"dims":{
"l":30,
"w":5,
"h":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.94,
"pull_is_estimate":true
},
{
"id":"block-30x5x3",
"shape":"block",
"dims":{
"l":30,
"w":5,
"h":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.93,
"pull_is_estimate":true
},
{
"id":"block-30x5x4",
"shape":"block",
"dims":{
"l":30,
"w":5,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.05,
"pull_is_estimate":true
},
{
"id":"block-30x5x5",
"shape":"block",
"dims":{
"l":30,
"w":5,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.18,
"pull_is_estimate":true
},
{
"id":"block-30x10x2",
"shape":"block",
"dims":{
"l":30,
"w":10,
"h":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.98,
"pull_is_estimate":true
},
{
"id":"block-30x10x3",
"shape":"block",
"dims":{
"l":30,
"w":10,
"h":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.09,
"pull_is_estimate":true
},
{
"id":"block-30x10x4",
"shape":"block",
"dims":{
"l":30,
"w":10,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.49,
"pull_is_estimate":true
},
{
"id":"block-30x10x5",
"shape":"block",
"dims":{
"l":30,
"w":10,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.04,
"pull_is_estimate":true
},
{
"id":"block-30x10x6",
"shape":"block",
"dims":{
"l":30,
"w":10,
"h":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.65,
"pull_is_estimate":true
},
{
"id":"block-30x10x8",
"shape":"block",
"dims":{
"l":30,
"w":10,
"h":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.75,
"pull_is_estimate":true
},
{
"id":"block-30x10x10",
"shape":"block",
"dims":{
"l":30,
"w":10,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.43,
"pull_is_estimate":true
},
{
"id":"block-30x15x2",
"shape":"block",
"dims":{
"l":30,
"w":15,
"h":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.99,
"pull_is_estimate":true
},
{
"id":"block-30x15x3",
"shape":"block",
"dims":{
"l":30,
"w":15,
"h":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.16,
"pull_is_estimate":true
},
{
"id":"block-30x15x4",
"shape":"block",
"dims":{
"l":30,
"w":15,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.66,
"pull_is_estimate":true
},
{
"id":"block-30x15x5",
"shape":"block",
"dims":{
"l":30,
"w":15,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.42,
"pull_is_estimate":true
},
{
"id":"block-30x15x6",
"shape":"block",
"dims":{
"l":30,
"w":15,
"h":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.32,
"pull_is_estimate":true
},
{
"id":"block-30x15x8",
"shape":"block",
"dims":{
"l":30,
"w":15,
"h":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.26,
"pull_is_estimate":true
},
{
"id":"block-30x15x10",
"shape":"block",
"dims":{
"l":30,
"w":15,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":14.99,
"pull_is_estimate":true
},
{
"id":"block-30x20x3",
"shape":"block",
"dims":{
"l":30,
"w":20,
"h":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.19,
"pull_is_estimate":true
},
{
"id":"block-30x20x4",
"shape":"block",
"dims":{
"l":30,
"w":20,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.76,
"pull_is_estimate":true
},
{
"id":"block-30x20x5",
"shape":"block",
"dims":{
"l":30,
"w":20,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.63,
"pull_is_estimate":true
},
{
"id":"block-30x20x6",
"shape":"block",
"dims":{
"l":30,
"w":20,
"h":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.71,
"pull_is_estimate":true
},
{
"id":"block-30x20x8",
"shape":"block",
"dims":{
"l":30,
"w":20,
"h":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.2,
"pull_is_estimate":true
},
{
"id":"block-30x20x10",
"shape":"block",
"dims":{
"l":30,
"w":20,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":16.7,
"pull_is_estimate":true
},
{
"id":"block-40x10x2",
"shape":"block",
"dims":{
"l":40,
"w":10,
"h":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.99,
"pull_is_estimate":true
},
{
"id":"block-40x10x3",
"shape":"block",
"dims":{
"l":40,
"w":10,
"h":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.14,
"pull_is_estimate":true
},
{
"id":"block-40x10x4",
"shape":"block",
"dims":{
"l":40,
"w":10,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.62,
"pull_is_estimate":true
},
{
"id":"block-40x10x5",
"shape":"block",
"dims":{
"l":40,
"w":10,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.32,
"pull_is_estimate":true
},
{
"id":"block-40x10x6",
"shape":"block",
"dims":{
"l":40,
"w":10,
"h":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.14,
"pull_is_estimate":true
},
{
"id":"block-40x10x8",
"shape":"block",
"dims":{
"l":40,
"w":10,
"h":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":10.84,
"pull_is_estimate":true
},
{
"id":"block-40x10x10",
"shape":"block",
"dims":{
"l":40,
"w":10,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":14.25,
"pull_is_estimate":true
},
{
"id":"block-40x20x3",
"shape":"block",
"dims":{
"l":40,
"w":20,
"h":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.21,
"pull_is_estimate":true
},
{
"id":"block-40x20x4",
"shape":"block",
"dims":{
"l":40,
"w":20,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.83,
"pull_is_estimate":true
},
{
"id":"block-40x20x5",
"shape":"block",
"dims":{
"l":40,
"w":20,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.79,
"pull_is_estimate":true
},
{
"id":"block-40x20x6",
"shape":"block",
"dims":{
"l":40,
"w":20,
"h":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.03,
"pull_is_estimate":true
},
{
"id":"block-40x20x8",
"shape":"block",
"dims":{
"l":40,
"w":20,
"h":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.02,
"pull_is_estimate":true
},
{
"id":"block-40x20x10",
"shape":"block",
"dims":{
"l":40,
"w":20,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":18.27,
"pull_is_estimate":true
},
{
"id":"block-50x10x2",
"shape":"block",
"dims":{
"l":50,
"w":10,
"h":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.99,
"pull_is_estimate":true
},
{
"id":"block-50x10x3",
"shape":"block",
"dims":{
"l":50,
"w":10,
"h":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.17,
"pull_is_estimate":true
},
{
"id":"block-50x10x4",
"shape":"block",
"dims":{
"l":50,
"w":10,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.7,
"pull_is_estimate":true
},
{
"id":"block-50x10x5",
"shape":"block",
"dims":{
"l":50,
"w":10,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.5,
"pull_is_estimate":true
},
{
"id":"block-50x10x6",
"shape":"block",
"dims":{
"l":50,
"w":10,
"h":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.47,
"pull_is_estimate":true
},
{
"id":"block-50x10x8",
"shape":"block",
"dims":{
"l":50,
"w":10,
"h":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.62,
"pull_is_estimate":true
},
{
"id":"block-50x10x10",
"shape":"block",
"dims":{
"l":50,
"w":10,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":15.63,
"pull_is_estimate":true
},
{
"id":"block-50x25x4",
"shape":"block",
"dims":{
"l":50,
"w":25,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.91,
"pull_is_estimate":true
},
{
"id":"block-50x25x5",
"shape":"block",
"dims":{
"l":50,
"w":25,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.99,
"pull_is_estimate":true
},
{
"id":"block-50x25x6",
"shape":"block",
"dims":{
"l":50,
"w":25,
"h":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.4,
"pull_is_estimate":true
},
{
"id":"block-50x25x8",
"shape":"block",
"dims":{
"l":50,
"w":25,
"h":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":14.03,
"pull_is_estimate":true
},
{
"id":"block-50x25x10",
"shape":"block",
"dims":{
"l":50,
"w":25,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":20.34,
"pull_is_estimate":true
},
{
"id":"block-60x10x2",
"shape":"block",
"dims":{
"l":60,
"w":10,
"h":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.0,
"pull_is_estimate":true
},
{
"id":"block-60x10x3",
"shape":"block",
"dims":{
"l":60,
"w":10,
"h":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.19,
"pull_is_estimate":true
},
{
"id":"block-60x10x4",
"shape":"block",
"dims":{
"l":60,
"w":10,
"h":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.76,
"pull_is_estimate":true
},
{
"id":"block-60x10x5",
"shape":"block",
"dims":{
"l":60,
"w":10,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.63,
"pull_is_estimate":true
},
{
"id":"block-60x10x6",
"shape":"block",
"dims":{
"l":60,
"w":10,
"h":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":7.71,
"pull_is_estimate":true
},
{
"id":"block-60x10x8",
"shape":"block",
"dims":{
"l":60,
"w":10,
"h":8
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.2,
"pull_is_estimate":true
},
{
"id":"block-60x10x10",
"shape":"block",
"dims":{
"l":60,
"w":10,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":16.7,
"pull_is_estimate":true
},
{
"id":"cube-1",
"shape":"cube",
"dims":{
"a":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.06,
"pull_is_estimate":true
},
{
"id":"cube-2",
"shape":"cube",
"dims":{
"a":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.25,
"pull_is_estimate":true
},
{
"id":"cube-3",
"shape":"cube",
"dims":{
"a":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.55,
"pull_is_estimate":true
},
{
"id":"cube-4",
"shape":"cube",
"dims":{
"a":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.98,
"pull_is_estimate":true
},
{
"id":"cube-5",
"shape":"cube",
"dims":{
"a":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.54,
"pull_is_estimate":true
},
{
"id":"cube-6",
"shape":"cube",
"dims":{
"a":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.21,
"pull_is_estimate":true
},
{
"id":"cube-8",
"shape":"cube",
"dims":{
"a":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.93,
"pull_is_estimate":true
},
{
"id":"cube-10",
"shape":"cube",
"dims":{
"a":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.15,
"pull_is_estimate":true
},
{
"id":"cube-12",
"shape":"cube",
"dims":{
"a":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.85,
"pull_is_estimate":true
},
{
"id":"cube-15",
"shape":"cube",
"dims":{
"a":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.83,
"pull_is_estimate":true
},
{
"id":"cube-20",
"shape":"cube",
"dims":{
"a":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":24.58,
"pull_is_estimate":true
},
{
"id":"cube-25",
"shape":"cube",
"dims":{
"a":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":38.41,
"pull_is_estimate":true
},
{
"id":"cube-30",
"shape":"cube",
"dims":{
"a":30
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":55.31,
"pull_is_estimate":true
},
{
"id":"ring-5x2x1",
"shape":"ring",
"dims":{
"od":5,
"id":2,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.17,
"pull_is_estimate":true
},
{
"id":"ring-5x2x1p5",
"shape":"ring",
"dims":{
"od":5,
"id":2,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.32,
"pull_is_estimate":true
},
{
"id":"ring-5x2x2",
"shape":"ring",
"dims":{
"od":5,
"id":2,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.46,
"pull_is_estimate":true
},
{
"id":"ring-6x2x1",
"shape":"ring",
"dims":{
"od":6,
"id":2,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.18,
"pull_is_estimate":true
},
{
"id":"ring-6x2x1p5",
"shape":"ring",
"dims":{
"od":6,
"id":2,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.36,
"pull_is_estimate":true
},
{
"id":"ring-6x2x2",
"shape":"ring",
"dims":{
"od":6,
"id":2,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"ring-6x2x3",
"shape":"ring",
"dims":{
"od":6,
"id":2,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.86,
"pull_is_estimate":true
},
{
"id":"ring-6x2p5x1",
"shape":"ring",
"dims":{
"od":6,
"id":2.5,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.18,
"pull_is_estimate":true
},
{
"id":"ring-6x2p5x1p5",
"shape":"ring",
"dims":{
"od":6,
"id":2.5,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.35,
"pull_is_estimate":true
},
{
"id":"ring-6x2p5x2",
"shape":"ring",
"dims":{
"od":6,
"id":2.5,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.53,
"pull_is_estimate":true
},
{
"id":"ring-6x2p5x3",
"shape":"ring",
"dims":{
"od":6,
"id":2.5,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.83,
"pull_is_estimate":true
},
{
"id":"ring-6x3x1",
"shape":"ring",
"dims":{
"od":6,
"id":3,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.18,
"pull_is_estimate":true
},
{
"id":"ring-6x3x1p5",
"shape":"ring",
"dims":{
"od":6,
"id":3,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.34,
"pull_is_estimate":true
},
{
"id":"ring-6x3x2",
"shape":"ring",
"dims":{
"od":6,
"id":3,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.51,
"pull_is_estimate":true
},
{
"id":"ring-6x3x3",
"shape":"ring",
"dims":{
"od":6,
"id":3,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.79,
"pull_is_estimate":true
},
{
"id":"ring-8x2x1",
"shape":"ring",
"dims":{
"od":8,
"id":2,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.19,
"pull_is_estimate":true
},
{
"id":"ring-8x2x1p5",
"shape":"ring",
"dims":{
"od":8,
"id":2,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.4,
"pull_is_estimate":true
},
{
"id":"ring-8x2x2",
"shape":"ring",
"dims":{
"od":8,
"id":2,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.64,
"pull_is_estimate":true
},
{
"id":"ring-8x2x3",
"shape":"ring",
"dims":{
"od":8,
"id":2,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.15,
"pull_is_estimate":true
},
{
"id":"ring-8x2x4",
"shape":"ring",
"dims":{
"od":8,
"id":2,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.58,
"pull_is_estimate":true
},
{
"id":"ring-8x3x1",
"shape":"ring",
"dims":{
"od":8,
"id":3,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.19,
"pull_is_estimate":true
},
{
"id":"ring-8x3x1p5",
"shape":"ring",
"dims":{
"od":8,
"id":3,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.39,
"pull_is_estimate":true
},
{
"id":"ring-8x3x2",
"shape":"ring",
"dims":{
"od":8,
"id":3,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.63,
"pull_is_estimate":true
},
{
"id":"ring-8x3x3",
"shape":"ring",
"dims":{
"od":8,
"id":3,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.11,
"pull_is_estimate":true
},
{
"id":"ring-8x3x4",
"shape":"ring",
"dims":{
"od":8,
"id":3,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.51,
"pull_is_estimate":true
},
{
"id":"ring-8x4x1",
"shape":"ring",
"dims":{
"od":8,
"id":4,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.19,
"pull_is_estimate":true
},
{
"id":"ring-8x4x1p5",
"shape":"ring",
"dims":{
"od":8,
"id":4,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.39,
"pull_is_estimate":true
},
{
"id":"ring-8x4x2",
"shape":"ring",
"dims":{
"od":8,
"id":4,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.61,
"pull_is_estimate":true
},
{
"id":"ring-8x4x3",
"shape":"ring",
"dims":{
"od":8,
"id":4,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.05,
"pull_is_estimate":true
},
{
"id":"ring-8x4x4",
"shape":"ring",
"dims":{
"od":8,
"id":4,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.4,
"pull_is_estimate":true
},
{
"id":"ring-10x2x1",
"shape":"ring",
"dims":{
"od":10,
"id":2,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-10x2x1p5",
"shape":"ring",
"dims":{
"od":10,
"id":2,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.42,
"pull_is_estimate":true
},
{
"id":"ring-10x2x2",
"shape":"ring",
"dims":{
"od":10,
"id":2,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.7,
"pull_is_estimate":true
},
{
"id":"ring-10x2x3",
"shape":"ring",
"dims":{
"od":10,
"id":2,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.33,
"pull_is_estimate":true
},
{
"id":"ring-10x2x4",
"shape":"ring",
"dims":{
"od":10,
"id":2,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.95,
"pull_is_estimate":true
},
{
"id":"ring-10x2x5",
"shape":"ring",
"dims":{
"od":10,
"id":2,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.49,
"pull_is_estimate":true
},
{
"id":"ring-10x3x1",
"shape":"ring",
"dims":{
"od":10,
"id":3,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-10x3x1p5",
"shape":"ring",
"dims":{
"od":10,
"id":3,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.42,
"pull_is_estimate":true
},
{
"id":"ring-10x3x2",
"shape":"ring",
"dims":{
"od":10,
"id":3,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.69,
"pull_is_estimate":true
},
{
"id":"ring-10x3x3",
"shape":"ring",
"dims":{
"od":10,
"id":3,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.31,
"pull_is_estimate":true
},
{
"id":"ring-10x3x4",
"shape":"ring",
"dims":{
"od":10,
"id":3,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.91,
"pull_is_estimate":true
},
{
"id":"ring-10x3x5",
"shape":"ring",
"dims":{
"od":10,
"id":3,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.43,
"pull_is_estimate":true
},
{
"id":"ring-10x4x1",
"shape":"ring",
"dims":{
"od":10,
"id":4,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.19,
"pull_is_estimate":true
},
{
"id":"ring-10x4x1p5",
"shape":"ring",
"dims":{
"od":10,
"id":4,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.41,
"pull_is_estimate":true
},
{
"id":"ring-10x4x2",
"shape":"ring",
"dims":{
"od":10,
"id":4,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.68,
"pull_is_estimate":true
},
{
"id":"ring-10x4x3",
"shape":"ring",
"dims":{
"od":10,
"id":4,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.28,
"pull_is_estimate":true
},
{
"id":"ring-10x4x4",
"shape":"ring",
"dims":{
"od":10,
"id":4,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.85,
"pull_is_estimate":true
},
{
"id":"ring-10x4x5",
"shape":"ring",
"dims":{
"od":10,
"id":4,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.32,
"pull_is_estimate":true
},
{
"id":"ring-10x5x1",
"shape":"ring",
"dims":{
"od":10,
"id":5,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.19,
"pull_is_estimate":true
},
{
"id":"ring-10x5x1p5",
"shape":"ring",
"dims":{
"od":10,
"id":5,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.41,
"pull_is_estimate":true
},
{
"id":"ring-10x5x2",
"shape":"ring",
"dims":{
"od":10,
"id":5,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.67,
"pull_is_estimate":true
},
{
"id":"ring-10x5x3",
"shape":"ring",
"dims":{
"od":10,
"id":5,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.24,
"pull_is_estimate":true
},
{
"id":"ring-10x5x4",
"shape":"ring",
"dims":{
"od":10,
"id":5,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.76,
"pull_is_estimate":true
},
{
"id":"ring-10x5x5",
"shape":"ring",
"dims":{
"od":10,
"id":5,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.18,
"pull_is_estimate":true
},
{
"id":"ring-12x4x1",
"shape":"ring",
"dims":{
"od":12,
"id":4,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-12x4x1p5",
"shape":"ring",
"dims":{
"od":12,
"id":4,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.43,
"pull_is_estimate":true
},
{
"id":"ring-12x4x2",
"shape":"ring",
"dims":{
"od":12,
"id":4,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.72,
"pull_is_estimate":true
},
{
"id":"ring-12x4x3",
"shape":"ring",
"dims":{
"od":12,
"id":4,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.43,
"pull_is_estimate":true
},
{
"id":"ring-12x4x4",
"shape":"ring",
"dims":{
"od":12,
"id":4,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.17,
"pull_is_estimate":true
},
{
"id":"ring-12x4x5",
"shape":"ring",
"dims":{
"od":12,
"id":4,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.86,
"pull_is_estimate":true
},
{
"id":"ring-12x5x1",
"shape":"ring",
"dims":{
"od":12,
"id":5,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-12x5x1p5",
"shape":"ring",
"dims":{
"od":12,
"id":5,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.43,
"pull_is_estimate":true
},
{
"id":"ring-12x5x2",
"shape":"ring",
"dims":{
"od":12,
"id":5,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.72,
"pull_is_estimate":true
},
{
"id":"ring-12x5x3",
"shape":"ring",
"dims":{
"od":12,
"id":5,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.41,
"pull_is_estimate":true
},
{
"id":"ring-12x5x4",
"shape":"ring",
"dims":{
"od":12,
"id":5,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.12,
"pull_is_estimate":true
},
{
"id":"ring-12x5x5",
"shape":"ring",
"dims":{
"od":12,
"id":5,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.77,
"pull_is_estimate":true
},
{
"id":"ring-12x6x1",
"shape":"ring",
"dims":{
"od":12,
"id":6,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-12x6x1p5",
"shape":"ring",
"dims":{
"od":12,
"id":6,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.42,
"pull_is_estimate":true
},
{
"id":"ring-12x6x2",
"shape":"ring",
"dims":{
"od":12,
"id":6,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.71,
"pull_is_estimate":true
},
{
"id":"ring-12x6x3",
"shape":"ring",
"dims":{
"od":12,
"id":6,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.37,
"pull_is_estimate":true
},
{
"id":"ring-12x6x4",
"shape":"ring",
"dims":{
"od":12,
"id":6,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.05,
"pull_is_estimate":true
},
{
"id":"ring-12x6x5",
"shape":"ring",
"dims":{
"od":12,
"id":6,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.64,
"pull_is_estimate":true
},
{
"id":"ring-14x6x1",
"shape":"ring",
"dims":{
"od":14,
"id":6,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-14x6x1p5",
"shape":"ring",
"dims":{
"od":14,
"id":6,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.43,
"pull_is_estimate":true
},
{
"id":"ring-14x6x2",
"shape":"ring",
"dims":{
"od":14,
"id":6,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.74,
"pull_is_estimate":true
},
{
"id":"ring-14x6x3",
"shape":"ring",
"dims":{
"od":14,
"id":6,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"ring-14x6x4",
"shape":"ring",
"dims":{
"od":14,
"id":6,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.33,
"pull_is_estimate":true
},
{
"id":"ring-14x6x5",
"shape":"ring",
"dims":{
"od":14,
"id":6,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.13,
"pull_is_estimate":true
},
{
"id":"ring-15x5x1",
"shape":"ring",
"dims":{
"od":15,
"id":5,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-15x5x1p5",
"shape":"ring",
"dims":{
"od":15,
"id":5,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.44,
"pull_is_estimate":true
},
{
"id":"ring-15x5x2",
"shape":"ring",
"dims":{
"od":15,
"id":5,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.75,
"pull_is_estimate":true
},
{
"id":"ring-15x5x3",
"shape":"ring",
"dims":{
"od":15,
"id":5,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.55,
"pull_is_estimate":true
},
{
"id":"ring-15x5x4",
"shape":"ring",
"dims":{
"od":15,
"id":5,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.47,
"pull_is_estimate":true
},
{
"id":"ring-15x5x5",
"shape":"ring",
"dims":{
"od":15,
"id":5,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.39,
"pull_is_estimate":true
},
{
"id":"ring-15x5x6",
"shape":"ring",
"dims":{
"od":15,
"id":5,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.26,
"pull_is_estimate":true
},
{
"id":"ring-15x6x1",
"shape":"ring",
"dims":{
"od":15,
"id":6,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-15x6x1p5",
"shape":"ring",
"dims":{
"od":15,
"id":6,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.44,
"pull_is_estimate":true
},
{
"id":"ring-15x6x2",
"shape":"ring",
"dims":{
"od":15,
"id":6,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.75,
"pull_is_estimate":true
},
{
"id":"ring-15x6x3",
"shape":"ring",
"dims":{
"od":15,
"id":6,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.54,
"pull_is_estimate":true
},
{
"id":"ring-15x6x4",
"shape":"ring",
"dims":{
"od":15,
"id":6,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.43,
"pull_is_estimate":true
},
{
"id":"ring-15x6x5",
"shape":"ring",
"dims":{
"od":15,
"id":6,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.33,
"pull_is_estimate":true
},
{
"id":"ring-15x6x6",
"shape":"ring",
"dims":{
"od":15,
"id":6,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.16,
"pull_is_estimate":true
},
{
"id":"ring-15x8x1",
"shape":"ring",
"dims":{
"od":15,
"id":8,
"t":1
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ring-15x8x1p5",
"shape":"ring",
"dims":{
"od":15,
"id":8,
"t":1.5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.43,
"pull_is_estimate":true
},
{
"id":"ring-15x8x2",
"shape":"ring",
"dims":{
"od":15,
"id":8,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.74,
"pull_is_estimate":true
},
{
"id":"ring-15x8x3",
"shape":"ring",
"dims":{
"od":15,
"id":8,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.5,
"pull_is_estimate":true
},
{
"id":"ring-15x8x4",
"shape":"ring",
"dims":{
"od":15,
"id":8,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.33,
"pull_is_estimate":true
},
{
"id":"ring-15x8x5",
"shape":"ring",
"dims":{
"od":15,
"id":8,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.14,
"pull_is_estimate":true
},
{
"id":"ring-15x8x6",
"shape":"ring",
"dims":{
"od":15,
"id":8,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.87,
"pull_is_estimate":true
},
{
"id":"ring-16x8x2",
"shape":"ring",
"dims":{
"od":16,
"id":8,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.75,
"pull_is_estimate":true
},
{
"id":"ring-16x8x3",
"shape":"ring",
"dims":{
"od":16,
"id":8,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.54,
"pull_is_estimate":true
},
{
"id":"ring-16x8x4",
"shape":"ring",
"dims":{
"od":16,
"id":8,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.44,
"pull_is_estimate":true
},
{
"id":"ring-16x8x5",
"shape":"ring",
"dims":{
"od":16,
"id":8,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.35,
"pull_is_estimate":true
},
{
"id":"ring-16x8x6",
"shape":"ring",
"dims":{
"od":16,
"id":8,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.19,
"pull_is_estimate":true
},
{
"id":"ring-18x8x2",
"shape":"ring",
"dims":{
"od":18,
"id":8,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.77,
"pull_is_estimate":true
},
{
"id":"ring-18x8x3",
"shape":"ring",
"dims":{
"od":18,
"id":8,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.61,
"pull_is_estimate":true
},
{
"id":"ring-18x8x4",
"shape":"ring",
"dims":{
"od":18,
"id":8,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.61,
"pull_is_estimate":true
},
{
"id":"ring-18x8x5",
"shape":"ring",
"dims":{
"od":18,
"id":8,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.68,
"pull_is_estimate":true
},
{
"id":"ring-18x8x6",
"shape":"ring",
"dims":{
"od":18,
"id":8,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.72,
"pull_is_estimate":true
},
{
"id":"ring-20x5x2",
"shape":"ring",
"dims":{
"od":20,
"id":5,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.78,
"pull_is_estimate":true
},
{
"id":"ring-20x5x3",
"shape":"ring",
"dims":{
"od":20,
"id":5,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.67,
"pull_is_estimate":true
},
{
"id":"ring-20x5x4",
"shape":"ring",
"dims":{
"od":20,
"id":5,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.78,
"pull_is_estimate":true
},
{
"id":"ring-20x5x5",
"shape":"ring",
"dims":{
"od":20,
"id":5,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.02,
"pull_is_estimate":true
},
{
"id":"ring-20x5x6",
"shape":"ring",
"dims":{
"od":20,
"id":5,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.3,
"pull_is_estimate":true
},
{
"id":"ring-20x5x10",
"shape":"ring",
"dims":{
"od":20,
"id":5,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.85,
"pull_is_estimate":true
},
{
"id":"ring-20x6x2",
"shape":"ring",
"dims":{
"od":20,
"id":6,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.78,
"pull_is_estimate":true
},
{
"id":"ring-20x6x3",
"shape":"ring",
"dims":{
"od":20,
"id":6,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.67,
"pull_is_estimate":true
},
{
"id":"ring-20x6x4",
"shape":"ring",
"dims":{
"od":20,
"id":6,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.77,
"pull_is_estimate":true
},
{
"id":"ring-20x6x5",
"shape":"ring",
"dims":{
"od":20,
"id":6,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.99,
"pull_is_estimate":true
},
{
"id":"ring-20x6x6",
"shape":"ring",
"dims":{
"od":20,
"id":6,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.25,
"pull_is_estimate":true
},
{
"id":"ring-20x6x10",
"shape":"ring",
"dims":{
"od":20,
"id":6,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.7,
"pull_is_estimate":true
},
{
"id":"ring-20x8x2",
"shape":"ring",
"dims":{
"od":20,
"id":8,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.78,
"pull_is_estimate":true
},
{
"id":"ring-20x8x3",
"shape":"ring",
"dims":{
"od":20,
"id":8,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.66,
"pull_is_estimate":true
},
{
"id":"ring-20x8x4",
"shape":"ring",
"dims":{
"od":20,
"id":8,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.74,
"pull_is_estimate":true
},
{
"id":"ring-20x8x5",
"shape":"ring",
"dims":{
"od":20,
"id":8,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.92,
"pull_is_estimate":true
},
{
"id":"ring-20x8x6",
"shape":"ring",
"dims":{
"od":20,
"id":8,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.13,
"pull_is_estimate":true
},
{
"id":"ring-20x8x10",
"shape":"ring",
"dims":{
"od":20,
"id":8,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.3,
"pull_is_estimate":true
},
{
"id":"ring-20x10x2",
"shape":"ring",
"dims":{
"od":20,
"id":10,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.77,
"pull_is_estimate":true
},
{
"id":"ring-20x10x3",
"shape":"ring",
"dims":{
"od":20,
"id":10,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.64,
"pull_is_estimate":true
},
{
"id":"ring-20x10x4",
"shape":"ring",
"dims":{
"od":20,
"id":10,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.68,
"pull_is_estimate":true
},
{
"id":"ring-20x10x5",
"shape":"ring",
"dims":{
"od":20,
"id":10,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.82,
"pull_is_estimate":true
},
{
"id":"ring-20x10x6",
"shape":"ring",
"dims":{
"od":20,
"id":10,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.95,
"pull_is_estimate":true
},
{
"id":"ring-20x10x10",
"shape":"ring",
"dims":{
"od":20,
"id":10,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":8.73,
"pull_is_estimate":true
},
{
"id":"ring-22x10x2",
"shape":"ring",
"dims":{
"od":22,
"id":10,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.78,
"pull_is_estimate":true
},
{
"id":"ring-22x10x3",
"shape":"ring",
"dims":{
"od":22,
"id":10,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.68,
"pull_is_estimate":true
},
{
"id":"ring-22x10x4",
"shape":"ring",
"dims":{
"od":22,
"id":10,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.79,
"pull_is_estimate":true
},
{
"id":"ring-22x10x5",
"shape":"ring",
"dims":{
"od":22,
"id":10,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.04,
"pull_is_estimate":true
},
{
"id":"ring-22x10x6",
"shape":"ring",
"dims":{
"od":22,
"id":10,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.33,
"pull_is_estimate":true
},
{
"id":"ring-22x10x10",
"shape":"ring",
"dims":{
"od":22,
"id":10,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":9.97,
"pull_is_estimate":true
},
{
"id":"ring-25x8x2",
"shape":"ring",
"dims":{
"od":25,
"id":8,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.79,
"pull_is_estimate":true
},
{
"id":"ring-25x8x3",
"shape":"ring",
"dims":{
"od":25,
"id":8,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.72,
"pull_is_estimate":true
},
{
"id":"ring-25x8x4",
"shape":"ring",
"dims":{
"od":25,
"id":8,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.92,
"pull_is_estimate":true
},
{
"id":"ring-25x8x5",
"shape":"ring",
"dims":{
"od":25,
"id":8,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.32,
"pull_is_estimate":true
},
{
"id":"ring-25x8x6",
"shape":"ring",
"dims":{
"od":25,
"id":8,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.83,
"pull_is_estimate":true
},
{
"id":"ring-25x8x10",
"shape":"ring",
"dims":{
"od":25,
"id":8,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.89,
"pull_is_estimate":true
},
{
"id":"ring-25x10x2",
"shape":"ring",
"dims":{
"od":25,
"id":10,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.79,
"pull_is_estimate":true
},
{
"id":"ring-25x10x3",
"shape":"ring",
"dims":{
"od":25,
"id":10,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.71,
"pull_is_estimate":true
},
{
"id":"ring-25x10x4",
"shape":"ring",
"dims":{
"od":25,
"id":10,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.9,
"pull_is_estimate":true
},
{
"id":"ring-25x10x5",
"shape":"ring",
"dims":{
"od":25,
"id":10,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.28,
"pull_is_estimate":true
},
{
"id":"ring-25x10x6",
"shape":"ring",
"dims":{
"od":25,
"id":10,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.75,
"pull_is_estimate":true
},
{
"id":"ring-25x10x10",
"shape":"ring",
"dims":{
"od":25,
"id":10,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.56,
"pull_is_estimate":true
},
{
"id":"ring-25x12x2",
"shape":"ring",
"dims":{
"od":25,
"id":12,
"t":2
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.79,
"pull_is_estimate":true
},
{
"id":"ring-25x12x3",
"shape":"ring",
"dims":{
"od":25,
"id":12,
"t":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.7,
"pull_is_estimate":true
},
{
"id":"ring-25x12x4",
"shape":"ring",
"dims":{
"od":25,
"id":12,
"t":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.88,
"pull_is_estimate":true
},
{
"id":"ring-25x12x5",
"shape":"ring",
"dims":{
"od":25,
"id":12,
"t":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.21,
"pull_is_estimate":true
},
{
"id":"ring-25x12x6",
"shape":"ring",
"dims":{
"od":25,
"id":12,
"t":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.64,
"pull_is_estimate":true
},
{
"id":"ring-25x12x10",
"shape":"ring",
"dims":{
"od":25,
"id":12,
"t":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":11.12,
"pull_is_estimate":true
},
{
"id":"ring-30x10x2",
"shape":"ring",
"dims":{
"od":30,
"id":10,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.8,
"pull_is_estimate":true
},
{
"id":"ring-30x10x3",
"shape":"ring",
"dims":{
"od":30,
"id":10,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.75,
"pull_is_estimate":true
},
{
"id":"ring-30x10x4",
"shape":"ring",
"dims":{
"od":30,
"id":10,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.02,
"pull_is_estimate":true
},
{
"id":"ring-30x10x5",
"shape":"ring",
"dims":{
"od":30,
"id":10,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.52,
"pull_is_estimate":true
},
{
"id":"ring-30x10x6",
"shape":"ring",
"dims":{
"od":30,
"id":10,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.21,
"pull_is_estimate":true
},
{
"id":"ring-30x10x10",
"shape":"ring",
"dims":{
"od":30,
"id":10,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":13.57,
"pull_is_estimate":true
},
{
"id":"ring-30x15x2",
"shape":"ring",
"dims":{
"od":30,
"id":15,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.8,
"pull_is_estimate":true
},
{
"id":"ring-30x15x3",
"shape":"ring",
"dims":{
"od":30,
"id":15,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.74,
"pull_is_estimate":true
},
{
"id":"ring-30x15x4",
"shape":"ring",
"dims":{
"od":30,
"id":15,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.98,
"pull_is_estimate":true
},
{
"id":"ring-30x15x5",
"shape":"ring",
"dims":{
"od":30,
"id":15,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.43,
"pull_is_estimate":true
},
{
"id":"ring-30x15x6",
"shape":"ring",
"dims":{
"od":30,
"id":15,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.04,
"pull_is_estimate":true
},
{
"id":"ring-30x15x10",
"shape":"ring",
"dims":{
"od":30,
"id":15,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":12.78,
"pull_is_estimate":true
},
{
"id":"ring-40x20x2",
"shape":"ring",
"dims":{
"od":40,
"id":20,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.8,
"pull_is_estimate":true
},
{
"id":"ring-40x20x3",
"shape":"ring",
"dims":{
"od":40,
"id":20,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.78,
"pull_is_estimate":true
},
{
"id":"ring-40x20x4",
"shape":"ring",
"dims":{
"od":40,
"id":20,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.09,
"pull_is_estimate":true
},
{
"id":"ring-40x20x5",
"shape":"ring",
"dims":{
"od":40,
"id":20,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.7,
"pull_is_estimate":true
},
{
"id":"ring-40x20x6",
"shape":"ring",
"dims":{
"od":40,
"id":20,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.54,
"pull_is_estimate":true
},
{
"id":"ring-40x20x10",
"shape":"ring",
"dims":{
"od":40,
"id":20,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":15.27,
"pull_is_estimate":true
},
{
"id":"ring-50x30x2",
"shape":"ring",
"dims":{
"od":50,
"id":30,
"t":2
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.81,
"pull_is_estimate":true
},
{
"id":"ring-50x30x3",
"shape":"ring",
"dims":{
"od":50,
"id":30,
"t":3
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.79,
"pull_is_estimate":true
},
{
"id":"ring-50x30x4",
"shape":"ring",
"dims":{
"od":50,
"id":30,
"t":4
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.13,
"pull_is_estimate":true
},
{
"id":"ring-50x30x5",
"shape":"ring",
"dims":{
"od":50,
"id":30,
"t":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.79,
"pull_is_estimate":true
},
{
"id":"ring-50x30x6",
"shape":"ring",
"dims":{
"od":50,
"id":30,
"t":6
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":6.72,
"pull_is_estimate":true
},
{
"id":"ring-50x30x10",
"shape":"ring",
"dims":{
"od":50,
"id":30,
"t":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":16.29,
"pull_is_estimate":true
},
{
"id":"csring-6x2-m2",
"shape":"cs_ring",
"dims":{
"od":6,
"t":2,
"cs_angle":90,
"screw":"M2"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.53,
"pull_is_estimate":true
},
{
"id":"csring-6x3-m2",
"shape":"cs_ring",
"dims":{
"od":6,
"t":3,
"cs_angle":90,
"screw":"M2"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.86,
"pull_is_estimate":true
},
{
"id":"csring-8x2-m2",
"shape":"cs_ring",
"dims":{
"od":8,
"t":2,
"cs_angle":90,
"screw":"M2"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.61,
"pull_is_estimate":true
},
{
"id":"csring-8x3-m2",
"shape":"cs_ring",
"dims":{
"od":8,
"t":3,
"cs_angle":90,
"screw":"M2"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.1,
"pull_is_estimate":true
},
{
"id":"csring-10x2-m2",
"shape":"cs_ring",
"dims":{
"od":10,
"t":2,
"cs_angle":90,
"screw":"M2"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":0.66,
"pull_is_estimate":true
},
{
"id":"csring-10x3-m2",
"shape":"cs_ring",
"dims":{
"od":10,
"t":3,
"cs_angle":90,
"screw":"M2"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.26,
"pull_is_estimate":true
},
{
"id":"csring-8x3-m3",
"shape":"cs_ring",
"dims":{
"od":8,
"t":3,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.1,
"pull_is_estimate":true
},
{
"id":"csring-10x3-m3",
"shape":"cs_ring",
"dims":{
"od":10,
"t":3,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.26,
"pull_is_estimate":true
},
{
"id":"csring-10x4-m3",
"shape":"cs_ring",
"dims":{
"od":10,
"t":4,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.86,
"pull_is_estimate":true
},
{
"id":"csring-12x3-m3",
"shape":"cs_ring",
"dims":{
"od":12,
"t":3,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.37,
"pull_is_estimate":true
},
{
"id":"csring-12x4-m3",
"shape":"cs_ring",
"dims":{
"od":12,
"t":4,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.11,
"pull_is_estimate":true
},
{
"id":"csring-15x3-m3",
"shape":"cs_ring",
"dims":{
"od":15,
"t":3,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.48,
"pull_is_estimate":true
},
{
"id":"csring-15x4-m3",
"shape":"cs_ring",
"dims":{
"od":15,
"t":4,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.38,
"pull_is_estimate":true
},
{
"id":"csring-15x5-m3",
"shape":"cs_ring",
"dims":{
"od":15,
"t":5,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.3,
"pull_is_estimate":true
},
{
"id":"csring-20x3-m3",
"shape":"cs_ring",
"dims":{
"od":20,
"t":3,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.58,
"pull_is_estimate":true
},
{
"id":"csring-20x4-m3",
"shape":"cs_ring",
"dims":{
"od":20,
"t":4,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.63,
"pull_is_estimate":true
},
{
"id":"csring-12x4-m4",
"shape":"cs_ring",
"dims":{
"od":12,
"t":4,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.11,
"pull_is_estimate":true
},
{
"id":"csring-15x4-m4",
"shape":"cs_ring",
"dims":{
"od":15,
"t":4,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.38,
"pull_is_estimate":true
},
{
"id":"csring-15x5-m4",
"shape":"cs_ring",
"dims":{
"od":15,
"t":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.3,
"pull_is_estimate":true
},
{
"id":"csring-20x4-m4",
"shape":"cs_ring",
"dims":{
"od":20,
"t":4,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.63,
"pull_is_estimate":true
},
{
"id":"csring-20x5-m4",
"shape":"cs_ring",
"dims":{
"od":20,
"t":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.82,
"pull_is_estimate":true
},
{
"id":"csring-25x5-m4",
"shape":"cs_ring",
"dims":{
"od":25,
"t":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.11,
"pull_is_estimate":true
},
{
"id":"csring-30x5-m4",
"shape":"cs_ring",
"dims":{
"od":30,
"t":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.29,
"pull_is_estimate":true
},
{
"id":"csring-20x5-m5",
"shape":"cs_ring",
"dims":{
"od":20,
"t":5,
"cs_angle":90,
"screw":"M5"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.82,
"pull_is_estimate":true
},
{
"id":"csring-25x5-m5",
"shape":"cs_ring",
"dims":{
"od":25,
"t":5,
"cs_angle":90,
"screw":"M5"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.11,
"pull_is_estimate":true
},
{
"id":"csring-25x6-m5",
"shape":"cs_ring",
"dims":{
"od":25,
"t":6,
"cs_angle":90,
"screw":"M5"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.58,
"pull_is_estimate":true
},
{
"id":"csring-30x6-m5",
"shape":"cs_ring",
"dims":{
"od":30,
"t":6,
"cs_angle":90,
"screw":"M5"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.92,
"pull_is_estimate":true
},
{
"id":"csring-25x6-m6",
"shape":"cs_ring",
"dims":{
"od":25,
"t":6,
"cs_angle":90,
"screw":"M6"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.58,
"pull_is_estimate":true
},
{
"id":"csring-30x6-m6",
"shape":"cs_ring",
"dims":{
"od":30,
"t":6,
"cs_angle":90,
"screw":"M6"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":5.92,
"pull_is_estimate":true
},
{
"id":"csring-40x8-m6",
"shape":"cs_ring",
"dims":{
"od":40,
"t":8,
"cs_angle":90,
"screw":"M6"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":10.53,
"pull_is_estimate":true
},
{
"id":"csring-40x10-m6",
"shape":"cs_ring",
"dims":{
"od":40,
"t":10,
"cs_angle":90,
"screw":"M6"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":15.27,
"pull_is_estimate":true
},
{
"id":"csblock-10x10x3-m3",
"shape":"cs_block",
"dims":{
"l":10,
"w":10,
"h":3,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.43,
"pull_is_estimate":true
},
{
"id":"csblock-15x10x3-m3",
"shape":"cs_block",
"dims":{
"l":15,
"w":10,
"h":3,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.54,
"pull_is_estimate":true
},
{
"id":"csblock-20x10x3-m3",
"shape":"cs_block",
"dims":{
"l":20,
"w":10,
"h":3,
"cs_angle":90,
"screw":"M3"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":1.61,
"pull_is_estimate":true
},
{
"id":"csblock-20x10x4-m4",
"shape":"cs_block",
"dims":{
"l":20,
"w":10,
"h":4,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.6,
"pull_is_estimate":true
},
{
"id":"csblock-20x10x5-m4",
"shape":"cs_block",
"dims":{
"l":20,
"w":10,
"h":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.65,
"pull_is_estimate":true
},
{
"id":"csblock-25x10x5-m4",
"shape":"cs_block",
"dims":{
"l":25,
"w":10,
"h":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":3.87,
"pull_is_estimate":true
},
{
"id":"csblock-30x10x5-m4",
"shape":"cs_block",
"dims":{
"l":30,
"w":10,
"h":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.03,
"pull_is_estimate":true
},
{
"id":"csblock-40x10x4-m4",
"shape":"cs_block",
"dims":{
"l":40,
"w":10,
"h":4,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":2.89,
"pull_is_estimate":true
},
{
"id":"csblock-40x10x5-m4",
"shape":"cs_block",
"dims":{
"l":40,
"w":10,
"h":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.25,
"pull_is_estimate":true
},
{
"id":"csblock-40x20x5-m5",
"shape":"cs_block",
"dims":{
"l":40,
"w":20,
"h":5,
"cs_angle":90,
"screw":"M5"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.64,
"pull_is_estimate":true
},
{
"id":"csblock-50x10x5-m4",
"shape":"cs_block",
"dims":{
"l":50,
"w":10,
"h":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.4,
"pull_is_estimate":true
},
{
"id":"csblock-60x10x5-m4",
"shape":"cs_block",
"dims":{
"l":60,
"w":10,
"h":5,
"cs_angle":90,
"screw":"M4"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
],
"pull_kg_est":4.5,
"pull_is_estimate":true
},
{
"id":"sphere-3",
"shape":"sphere",
"dims":{
"d":3
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":0.13,
"pull_is_estimate":true
},
{
"id":"sphere-4",
"shape":"sphere",
"dims":{
"d":4
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":0.24,
"pull_is_estimate":true
},
{
"id":"sphere-5",
"shape":"sphere",
"dims":{
"d":5
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":0.37,
"pull_is_estimate":true
},
{
"id":"sphere-6",
"shape":"sphere",
"dims":{
"d":6
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":0.53,
"pull_is_estimate":true
},
{
"id":"sphere-8",
"shape":"sphere",
"dims":{
"d":8
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":0.94,
"pull_is_estimate":true
},
{
"id":"sphere-10",
"shape":"sphere",
"dims":{
"d":10
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[
"popular"
],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":1.47,
"pull_is_estimate":true
},
{
"id":"sphere-12",
"shape":"sphere",
"dims":{
"d":12
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":2.12,
"pull_is_estimate":true
},
{
"id":"sphere-12p7",
"shape":"sphere",
"dims":{
"d":12.7
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":2.37,
"pull_is_estimate":true
},
{
"id":"sphere-15",
"shape":"sphere",
"dims":{
"d":15
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":3.31,
"pull_is_estimate":true
},
{
"id":"sphere-19",
"shape":"sphere",
"dims":{
"d":19
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":5.31,
"pull_is_estimate":true
},
{
"id":"sphere-20",
"shape":"sphere",
"dims":{
"d":20
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":5.88,
"pull_is_estimate":true
},
{
"id":"sphere-25",
"shape":"sphere",
"dims":{
"d":25
},
"tol":0.05,
"material":"NdFeB",
"grade":"N42",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N52"
],
"pull_kg_est":9.19,
"pull_is_estimate":true
},
{
"id":"pot-10x4p5-cs",
"shape":"pot",
"dims":{
"d":10,
"h":4.5,
"mount":"cs"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":5.21,
"pull_is_estimate":true
},
{
"id":"pot-10x4p5-thread_m3",
"shape":"pot",
"dims":{
"d":10,
"h":4.5,
"mount":"thread_m3"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":5.21,
"pull_is_estimate":true
},
{
"id":"pot-12x4p5-cs",
"shape":"pot",
"dims":{
"d":12,
"h":4.5,
"mount":"cs"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":6.03,
"pull_is_estimate":true
},
{
"id":"pot-12x4p5-thread_m3",
"shape":"pot",
"dims":{
"d":12,
"h":4.5,
"mount":"thread_m3"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":6.03,
"pull_is_estimate":true
},
{
"id":"pot-13x4p5-cs",
"shape":"pot",
"dims":{
"d":13,
"h":4.5,
"mount":"cs"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":6.37,
"pull_is_estimate":true
},
{
"id":"pot-13x4p5-thread_m3",
"shape":"pot",
"dims":{
"d":13,
"h":4.5,
"mount":"thread_m3"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":6.37,
"pull_is_estimate":true
},
{
"id":"pot-16x5-cs",
"shape":"pot",
"dims":{
"d":16,
"h":5,
"mount":"cs"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"pull_kg_est":8.37,
"pull_is_estimate":true
},
{
"id":"pot-16x5-thread_m3",
"shape":"pot",
"dims":{
"d":16,
"h":5,
"mount":"thread_m3"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":8.37,
"pull_is_estimate":true
},
{
"id":"pot-20x7-cs",
"shape":"pot",
"dims":{
"d":20,
"h":7,
"mount":"cs"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"pull_kg_est":15.3,
"pull_is_estimate":true
},
{
"id":"pot-20x7-thread_m4",
"shape":"pot",
"dims":{
"d":20,
"h":7,
"mount":"thread_m4"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":15.3,
"pull_is_estimate":true
},
{
"id":"pot-25x8-cs",
"shape":"pot",
"dims":{
"d":25,
"h":8,
"mount":"cs"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[
"popular"
],
"pull_kg_est":21.13,
"pull_is_estimate":true
},
{
"id":"pot-25x8-thread_m4",
"shape":"pot",
"dims":{
"d":25,
"h":8,
"mount":"thread_m4"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":21.13,
"pull_is_estimate":true
},
{
"id":"pot-32x8-cs",
"shape":"pot",
"dims":{
"d":32,
"h":8,
"mount":"cs"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":23.82,
"pull_is_estimate":true
},
{
"id":"pot-32x8-thread_m5",
"shape":"pot",
"dims":{
"d":32,
"h":8,
"mount":"thread_m5"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":23.82,
"pull_is_estimate":true
},
{
"id":"pot-36x8-cs",
"shape":"pot",
"dims":{
"d":36,
"h":8,
"mount":"cs"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":24.87,
"pull_is_estimate":true
},
{
"id":"pot-36x8-thread_m5",
"shape":"pot",
"dims":{
"d":36,
"h":8,
"mount":"thread_m5"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":24.87,
"pull_is_estimate":true
},
{
"id":"pot-42x9-cs",
"shape":"pot",
"dims":{
"d":42,
"h":9,
"mount":"cs"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":31.84,
"pull_is_estimate":true
},
{
"id":"pot-42x9-thread_m6",
"shape":"pot",
"dims":{
"d":42,
"h":9,
"mount":"thread_m6"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":31.84,
"pull_is_estimate":true
},
{
"id":"pot-48x11p5-cs",
"shape":"pot",
"dims":{
"d":48,
"h":11.5,
"mount":"cs"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":50.05,
"pull_is_estimate":true
},
{
"id":"pot-48x11p5-thread_m8",
"shape":"pot",
"dims":{
"d":48,
"h":11.5,
"mount":"thread_m8"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":50.05,
"pull_is_estimate":true
},
{
"id":"pot-60x15-cs",
"shape":"pot",
"dims":{
"d":60,
"h":15,
"mount":"cs"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":83.76,
"pull_is_estimate":true
},
{
"id":"pot-60x15-thread_m8",
"shape":"pot",
"dims":{
"d":60,
"h":15,
"mount":"thread_m8"
},
"tol":0.1,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":83.76,
"pull_is_estimate":true
},
{
"id":"pot-16x4p5-through",
"shape":"pot",
"dims":{
"d":16,
"h":4.5,
"mount":"through"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":7.16,
"pull_is_estimate":true
},
{
"id":"pot-20x6-through",
"shape":"pot",
"dims":{
"d":20,
"h":6,
"mount":"through"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":12.32,
"pull_is_estimate":true
},
{
"id":"pot-25x7-through",
"shape":"pot",
"dims":{
"d":25,
"h":7,
"mount":"through"
},
"tol":0.05,
"material":"NdFeB",
"grade":"N38",
"coating":"NiCuNi",
"magnetisation":"axial",
"tags":[],
"pull_kg_est":17.36,
"pull_is_estimate":true
},
{
"id":"arc-r10-7-45x5",
"shape":"arc",
"dims":{
"ro":10,
"ri":7,
"angle":45,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
]
},
{
"id":"arc-r15-11-30x5",
"shape":"arc",
"dims":{
"ro":15,
"ri":11,
"angle":30,
"h":5
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
]
},
{
"id":"arc-r20-15-45x10",
"shape":"arc",
"dims":{
"ro":20,
"ri":15,
"angle":45,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
]
},
{
"id":"arc-r25-20-30x10",
"shape":"arc",
"dims":{
"ro":25,
"ri":20,
"angle":30,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
]
},
{
"id":"arc-r30-25-45x10",
"shape":"arc",
"dims":{
"ro":30,
"ri":25,
"angle":45,
"h":10
},
"tol":0.1,
"material":"NdFeB",
"grade":"N52",
"coating":"NiCuNi",
"magnetisation":"diametric",
"tags":[],
"grades":[
"N35",
"N38",
"N42",
"N45",
"N48",
"N50",
"N52"
]
},
{
"id":"ferrite-disc-10x3",
"shape":"disc",
"dims":{
"d":10,
"t":3
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.12,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-10x5",
"shape":"disc",
"dims":{
"d":10,
"t":5
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.23,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-12x4",
"shape":"disc",
"dims":{
"d":12,
"t":4
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.2,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-15x3",
"shape":"disc",
"dims":{
"d":15,
"t":3
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.14,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-15x5",
"shape":"disc",
"dims":{
"d":15,
"t":5
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.32,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-18x5",
"shape":"disc",
"dims":{
"d":18,
"t":5
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.35,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-20x5",
"shape":"disc",
"dims":{
"d":20,
"t":5
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.37,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-20x10",
"shape":"disc",
"dims":{
"d":20,
"t":10
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.92,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-22x5",
"shape":"disc",
"dims":{
"d":22,
"t":5
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.38,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-25x5",
"shape":"disc",
"dims":{
"d":25,
"t":5
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.4,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-25x6",
"shape":"disc",
"dims":{
"d":25,
"t":6
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.54,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-30x5",
"shape":"disc",
"dims":{
"d":30,
"t":5
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.41,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-30x10",
"shape":"disc",
"dims":{
"d":30,
"t":10
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.27,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-40x10",
"shape":"disc",
"dims":{
"d":40,
"t":10
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.47,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-45x10",
"shape":"disc",
"dims":{
"d":45,
"t":10
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.54,
"pull_is_estimate":true
},
{
"id":"ferrite-disc-50x10",
"shape":"disc",
"dims":{
"d":50,
"t":10
},
"tol":0.2,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.59,
"pull_is_estimate":true
},
{
"id":"ferrite-block-10x5x3",
"shape":"block",
"dims":{
"l":10,
"w":5,
"h":3
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.11,
"pull_is_estimate":true
},
{
"id":"ferrite-block-20x10x5",
"shape":"block",
"dims":{
"l":20,
"w":10,
"h":5
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.33,
"pull_is_estimate":true
},
{
"id":"ferrite-block-25x15x5",
"shape":"block",
"dims":{
"l":25,
"w":15,
"h":5
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.38,
"pull_is_estimate":true
},
{
"id":"ferrite-block-30x20x5",
"shape":"block",
"dims":{
"l":30,
"w":20,
"h":5
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":0.41,
"pull_is_estimate":true
},
{
"id":"ferrite-block-40x20x10",
"shape":"block",
"dims":{
"l":40,
"w":20,
"h":10
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.32,
"pull_is_estimate":true
},
{
"id":"ferrite-block-40x25x10",
"shape":"block",
"dims":{
"l":40,
"w":25,
"h":10
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.4,
"pull_is_estimate":true
},
{
"id":"ferrite-block-50x25x10",
"shape":"block",
"dims":{
"l":50,
"w":25,
"h":10
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.47,
"pull_is_estimate":true
},
{
"id":"ferrite-block-60x20x10",
"shape":"block",
"dims":{
"l":60,
"w":20,
"h":10
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.46,
"pull_is_estimate":true
},
{
"id":"ferrite-block-100x20x10",
"shape":"block",
"dims":{
"l":100,
"w":20,
"h":10
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"through_thickness",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
],
"pull_kg_est":1.59,
"pull_is_estimate":true
},
{
"id":"ferrite-ring-15x6x5",
"shape":"ring",
"dims":{
"od":15,
"id":6,
"t":5
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
]
},
{
"id":"ferrite-ring-20x8x5",
"shape":"ring",
"dims":{
"od":20,
"id":8,
"t":5
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
]
},
{
"id":"ferrite-ring-25x10x5",
"shape":"ring",
"dims":{
"od":25,
"id":10,
"t":5
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
]
},
{
"id":"ferrite-ring-30x15x5",
"shape":"ring",
"dims":{
"od":30,
"id":15,
"t":5
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
]
},
{
"id":"ferrite-ring-40x20x8",
"shape":"ring",
"dims":{
"od":40,
"id":20,
"t":8
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
]
},
{
"id":"ferrite-ring-60x32x10",
"shape":"ring",
"dims":{
"od":60,
"id":32,
"t":10
},
"tol":0.3,
"material":"Ferrite",
"grade":"Y30",
"coating":"none",
"magnetisation":"axial",
"tags":[],
"grades":[
"Y30",
"Y35",
"C8"
]
},
{
"id":"smco-disc-3x1",
"shape":"disc",
"dims":{
"d":3,
"t":1
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":0.1,
"pull_is_estimate":true
},
{
"id":"smco-disc-5x2",
"shape":"disc",
"dims":{
"d":5,
"t":2
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":0.34,
"pull_is_estimate":true
},
{
"id":"smco-disc-6x3",
"shape":"disc",
"dims":{
"d":6,
"t":3
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":0.64,
"pull_is_estimate":true
},
{
"id":"smco-disc-8x3",
"shape":"disc",
"dims":{
"d":8,
"t":3
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":0.81,
"pull_is_estimate":true
},
{
"id":"smco-disc-10x3",
"shape":"disc",
"dims":{
"d":10,
"t":3
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":0.93,
"pull_is_estimate":true
},
{
"id":"smco-disc-10x5",
"shape":"disc",
"dims":{
"d":10,
"t":5
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":1.76,
"pull_is_estimate":true
},
{
"id":"smco-disc-12x5",
"shape":"disc",
"dims":{
"d":12,
"t":5
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":2.08,
"pull_is_estimate":true
},
{
"id":"smco-disc-15x5",
"shape":"disc",
"dims":{
"d":15,
"t":5
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":2.44,
"pull_is_estimate":true
},
{
"id":"smco-disc-20x5",
"shape":"disc",
"dims":{
"d":20,
"t":5
},
"tol":0.05,
"material":"SmCo",
"grade":"SmCo 2:17",
"coating":"none",
"magnetisation":"axial",
"tags":[
"high-temp"
],
"pull_kg_est":2.82,
"pull_is_estimate":true
}
]
}
'''
_mod_assets.EMBEDDED['ui/app.html'] = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MagForge</title>
<style>
:root{
  --bg:var(--orca-bg,#1f2124);--fg:var(--orca-fg,#e6e6e6);--muted:var(--orca-muted,#9aa0a6);
  --accent:var(--orca-accent,#009688);--accent-fg:var(--orca-accent-fg,#fff);--border:var(--orca-border,#3a3d42);
  --font:var(--orca-font,system-ui,-apple-system,"Segoe UI",sans-serif);
  --panel:color-mix(in srgb,var(--bg) 92%,var(--fg) 8%);
  --panel2:color-mix(in srgb,var(--bg) 85%,var(--fg) 15%);
  --ok:#2e9e5b;--warn:#c98a12;--bad:#d0473a;
  /* status colours as text: the fills above match the 3D view, these stay readable on the background */
  --ok-text:#3fbf73;--warn-text:#e0a030;--bad-text:#ef6b5f;
}
/* rl: no-look */
:root[data-orca-theme="light"]{--ok-text:#1e7b45;--warn-text:#8a5a00;--bad-text:#b42318}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);font:13px/1.4 var(--font)}
button,input,select,textarea{font:inherit;color:inherit}
/* Orca styles every <button> with its accent colour; these rules win so states stay readable */
#app button,#toast button{background:var(--panel2)!important;color:var(--fg)!important;border:1px solid var(--border)!important;border-radius:5px;padding:4px 10px;cursor:pointer;box-shadow:none!important;outline:none}
#app button:hover{border-color:var(--accent)!important}
#app button:focus-visible{outline:2px solid var(--accent)}
#app button.primary{background:var(--accent)!important;color:var(--accent-fg)!important;border-color:var(--accent)!important}
#app .seg button.on{background:var(--accent)!important;color:var(--accent-fg)!important}
#app #tabs button{background:transparent!important;border:0!important;border-bottom:2px solid transparent!important;border-radius:0}
#app #tabs button.on{border-bottom-color:var(--accent)!important;color:var(--accent)!important}
button.small{padding:1px 7px;font-size:12px}
button:disabled{opacity:.5;cursor:default}
input,select,textarea{background:var(--bg);border:1px solid var(--border);border-radius:4px;padding:3px 6px}
input[type=number]{width:72px}
input[type=checkbox],input[type=radio]{accent-color:var(--accent)}
label{display:inline-flex;gap:5px;align-items:center}
h3{margin:12px 0 6px;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.muted{color:var(--muted)}
a,a:visited{color:var(--accent);text-decoration:underline;cursor:pointer}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:4px 0}
.grow{flex:1}
#app{display:grid;grid-template-columns:minmax(300px,1fr) minmax(400px,44%);grid-template-rows:auto 1fr;height:100%}
header{grid-column:1/3;display:flex;gap:12px;align-items:center;padding:6px 10px;border-bottom:1px solid var(--border)}
header .brand{font-weight:700;font-size:15px}
header .brand span{color:var(--accent)}
header .brand .bv{color:var(--muted);font-weight:400;font-size:11px;margin-left:6px}
#printerLine{color:var(--muted);flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#viewWrap{position:relative;border-right:1px solid var(--border);min-height:0}
#gl{width:100%;height:100%;display:block;cursor:crosshair}
#viewBar{position:absolute;top:8px;left:8px;display:flex;gap:6px;flex-wrap:wrap}
#viewHint{position:absolute;bottom:8px;left:8px;right:8px;color:var(--muted);font-size:12px;pointer-events:none}
#legend{position:absolute;top:8px;right:8px;background:var(--panel);border:1px solid var(--border);border-radius:6px;padding:6px 8px;font-size:12px}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:4px;vertical-align:-1px}
#side{display:flex;flex-direction:column;min-height:0}
#tabs{display:flex;border-bottom:1px solid var(--border)}
#tabs button{flex:1;border:0;border-bottom:2px solid transparent;border-radius:0;background:none;padding:8px 2px}
#tabs button.on{border-bottom-color:var(--accent);color:var(--accent);font-weight:600}
.tab{display:none;overflow:auto;padding:10px 12px;flex:1}
.tab.on{display:block}
.banner{margin:6px 10px 0;padding:7px 10px;border-radius:6px;border:1px solid var(--warn);background:color-mix(in srgb,var(--warn) 14%,var(--bg))}
.banner.bad{border-color:var(--bad);background:color-mix(in srgb,var(--bad) 14%,var(--bg))}
.card{border:1px solid var(--border);border-radius:7px;padding:8px 10px;margin:6px 0;background:var(--panel)}
.card.sel{border-color:var(--accent)}
.card h4{margin:0 0 4px;font-size:13px}
.chip{display:inline-block;padding:0 7px;border-radius:9px;font-size:11px;border:1px solid var(--border);margin-right:4px}
.chip.ok{border-color:var(--ok);color:var(--ok-text)}.chip.warn{border-color:var(--warn);color:var(--warn-text)}.chip.bad{border-color:var(--bad);color:var(--bad-text)}
.chip.acc{border-color:var(--accent);color:var(--accent)}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:3px 5px;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:12px}
tr.click:hover td{background:var(--panel2);cursor:pointer}
.kv{display:grid;grid-template-columns:auto 1fr;gap:2px 10px}
code,.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px}
.steps{counter-reset:s;padding-left:0;list-style:none;margin:4px 0}
.steps li{counter-increment:s;margin:3px 0;padding-left:22px;position:relative}
.steps li::before{content:counter(s);position:absolute;left:0;top:1px;width:16px;height:16px;border-radius:50%;background:var(--accent);color:var(--accent-fg);font-size:10px;text-align:center;line-height:16px}
.orca{background:var(--panel2);border-radius:6px;padding:6px 8px;margin:6px 0}
.orca .vals{display:grid;grid-template-columns:70px repeat(3,1fr);gap:2px 6px;font-family:ui-monospace,Consolas,monospace;font-size:12px}
.warnline{color:var(--warn-text);font-size:12px}.badline{color:var(--bad-text);font-size:12px}
#toast{position:fixed;bottom:14px;right:14px;max-width:420px;background:var(--panel2);border:1px solid var(--border);border-radius:8px;padding:8px 12px;display:none;z-index:9}
#toast.bad{border-color:var(--bad)}
#busy{position:absolute;inset:0;display:none;align-items:center;justify-content:center;background:color-mix(in srgb,var(--bg) 60%,transparent);font-size:14px}
.seg{display:inline-flex;border:1px solid var(--border);border-radius:6px;overflow:hidden}
.seg button{border:0;border-radius:0;border-right:1px solid var(--border)}
.seg button:last-child{border-right:0}
.seg button.on{background:var(--accent);color:var(--accent-fg)}
details summary{cursor:pointer;color:var(--muted);margin:6px 0}
.fitdesc{font-size:12px;color:var(--muted);margin:2px 0 6px}
.empty{color:var(--muted);padding:12px 0;text-align:center}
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
</style>
</head>
<body>
<div id="app">
  <header>
    <div class="brand" translate="no">Mag<span>Forge</span><span class="bv" id="mfVer"></span></div>
    <div id="printerLine">Starting…</div>
    <span id="rlMoreBox"></span>
    <span id="rlLangBox"></span>
    <button id="btnReload" title="Read the plate from OrcaSlicer again">⟳ Reload plate</button>
  </header>
  <div id="viewWrap">
    <canvas id="gl"></canvas>
    <div id="viewBar">
      <select id="objSel" title="Object"></select>
      <button class="small" data-view="iso">3D</button><button class="small" data-view="top">Top</button>
      <button class="small" data-view="front">Front</button><button class="small" data-view="side">Side</button>
      <button class="small" id="btnFit" data-i18n="fit_view">Fit</button>
    </div>
    <div id="legend">
      <div><span class="dot" data-colour style="background:var(--ok)"></span>snug fit</div>
      <div><span class="dot" data-colour style="background:var(--warn)"></span>loose fit</div>
      <div><span class="dot" data-colour style="background:var(--bad)"></span>too tight / none</div>
      <div><span class="dot" data-colour style="background:#4aa3ff"></span>planned pocket</div>
      <div><span class="dot" data-colour style="background:#b05cff"></span>negative part in Orca</div>
    </div>
    <div id="viewHint">Drag to turn · right-drag or Shift-drag to pan · wheel to zoom · click a face to place a pocket (Add tab)</div>
    <div id="busy">Working…</div>
  </div>
  <div id="side">
    <div id="banners"></div>
    <div id="tabs">
      <button data-tab="detect" class="on">Detect</button><button data-tab="add">Add / Edit</button>
      <button data-tab="lib">Library</button><button data-tab="mine">My Magnets</button>
      <button data-tab="cal">Calibrate</button><button data-tab="bom">BOM</button><button data-tab="set" title="Settings">⚙</button>
    </div>

    <!-- DETECT -->
    <section class="tab on" id="t-detect">
      <div class="row"><button class="primary" id="btnDetect">Find magnet holes</button>
        <label><input type="checkbox" id="detAll" checked> all objects</label></div>
      <div class="fitdesc">MagForge looks for round, hex and rectangular holes (blind, through, at any angle) and sealed voids, then matches them to magnets with your printer's clearance.</div>
      <div id="detList"><div class="empty">Press <b>Find magnet holes</b>.</div></div>
      <div id="detDetail"></div>
    </section>

    <!-- ADD / EDIT -->
    <section class="tab" id="t-add">
      <div class="card">
        <h4 id="addTitle">Add a pocket</h4>
        <ol class="steps">
          <li>Magnet: <b id="curMag">none</b> <button class="small" id="btnPickMag">Choose…</button></li>
          <li>Fit:
            <div class="seg" id="fitSeg"><button data-fit="press" class="on">Press-fit</button><button data-fit="glue">Glue</button><button data-fit="sealed">Sealed</button><button data-fit="side_slot">Side slot</button></div>
            <div class="fitdesc" id="fitDesc"></div></li>
          <li>Click a face in the 3D view.</li>
        </ol>
        <details id="optBox"><summary>Options</summary>
          <div class="row"><label>Pocket shape <select id="oShape"><option value="">auto</option><option value="round">round</option><option value="hex">hex (vents at corners)</option><option value="rect">rectangle</option></select></label>
            <label>Turn <input type="number" id="oSpin" value="0" step="15">°</label></div>
          <div class="row" data-fits="sealed"><label>Cover over magnet <input type="number" id="oCover" value="1.0" step="0.2" min="0.2"> mm</label></div>
          <div class="row" data-fits="press glue"><label>Entry chamfer <input type="number" id="oChamfer" value="0" step="0.1" min="0"> mm</label>
            <label>Depth offset <input type="number" id="oDepth" value="0" step="0.1"> mm</label></div>
          <div class="row" data-fits="press"><label>Crush ribs <select id="oRibs"><option value="0">none</option><option>3</option><option>4</option><option>6</option></select></label></div>
          <div class="row" data-fits="glue"><label><input type="checkbox" id="oGlue"> glue channel</label></div>
          <div class="row"><label><input type="checkbox" id="oVents"> corner vents (rect)</label></div>
          <div class="row"><label>Pole facing out of the face <select id="oPole"><option value="">not tracked</option><option>N</option><option>S</option></select></label></div>
        </details>
        <div id="preview"></div>
      </div>
      <div class="row"><h3 class="grow">Pockets <span class="muted" id="pkCount"></span></h3>
        <button class="small" id="btnCheck" title="Look for the negative parts in Orca">Check parts</button>
        <button class="small" id="btnStlAll" title="One STL with every selected pocket">STL of selected</button></div>
      <div id="pkList"><div class="empty">No pockets yet.</div></div>
      <div id="unmatched"></div>
    </section>

    <!-- LIBRARY -->
    <section class="tab" id="t-lib">
      <div class="row"><input id="lText" class="grow" placeholder="Search: 6x3, ring, countersunk m3, N52…"></div>
      <div class="row">
        <select id="lShape"><option value="">all shapes</option><option value="disc">disc</option><option value="rod">rod</option><option value="block">block</option><option value="cube">cube</option><option value="ring">ring</option><option value="cs_ring">countersunk ring</option><option value="cs_block">countersunk block</option><option value="sphere">sphere</option><option value="pot">pot / cup</option><option value="arc">arc</option></select>
        <label>size <input type="number" id="lMin" placeholder="min" step="1"> – <input type="number" id="lMax" placeholder="max" step="1"> mm</label>
      </div>
      <div class="row">
        <select id="lMat"><option value="">any material</option><option>NdFeB</option><option>Ferrite</option><option>SmCo</option></select>
        <select id="lGrade"><option value="">any grade</option><option>N35</option><option>N42</option><option>N45</option><option>N48</option><option>N50</option><option>N52</option><option>Y30</option></select>
        <select id="lTag"><option value="">any tag</option><option value="popular">popular</option><option value="tabletop">tabletop / wargaming</option><option value="high-temp">high temperature</option></select>
        <label><input type="checkbox" id="lFav"> ★ only</label>
      </div>
      <div class="muted" id="lCount"></div>
      <table><thead><tr><th>Magnet</th><th>Grade</th><th>Pull*</th><th></th></tr></thead><tbody id="lBody"></tbody></table>
      <div class="row"><button class="small" id="lMore" style="display:none">Show more</button></div>
      <div class="muted" style="font-size:11px">* Pull force is a rough estimate on thick steel, not a rating.</div>
    </section>

    <!-- MY MAGNETS -->
    <section class="tab" id="t-mine">
      <div class="row"><button class="primary" id="mNew">+ New magnet</button>
        <label class="grow" style="justify-content:flex-end"><button class="small" id="mImportBtn">Import JSON/CSV…</button><input type="file" id="mFile" accept=".json,.csv,text/csv,application/json" hidden></label>
        <button class="small" id="mExpJson">Export JSON</button><button class="small" id="mExpCsv">Export CSV</button></div>
      <div id="mForm"></div>
      <div id="mList"></div>
      <div class="muted" style="font-size:12px">Your magnets are saved in MagForge's data folder and are never changed by catalogue updates.</div>
    </section>

    <!-- CALIBRATE -->
    <section class="tab" id="t-cal">
      <div id="calPrinter" class="muted"></div>
      <h3>Clearance now in use (per side)</h3>
      <table><thead><tr><th>Fit</th><th>Round</th><th>Rect</th><th>Depth (Z)</th><th>From</th></tr></thead><tbody id="calTable"></tbody></table>
      <div class="muted" style="font-size:12px;margin-top:4px" id="calComp"></div>
      <h3>Calibration coupon</h3>
      <ol class="steps">
        <li>Magnet: <b id="calMag">none</b> <button class="small" id="calPick">Choose…</button>, fit
          <select id="calFit"><option value="press">press-fit</option><option value="glue">glue</option><option value="sealed">sealed</option><option value="side_slot">side slot</option></select></li>
        <li><label>Holes <select id="calCount"><option>5</option><option>7</option><option selected>9</option><option>11</option></select></label>
          <label>step <select id="calStep"><option>0.025</option><option selected>0.05</option><option>0.1</option></select> mm</label>
          <button class="primary" id="calMake">Make coupon</button></li>
        <li>Print it, press the magnet into the holes, and pick the number that fits best.</li>
      </ol>
      <div id="calResult"></div>
      <details><summary>Set clearances by hand</summary>
        <div class="row"><select id="ovFit"><option value="press">press-fit</option><option value="glue">glue</option><option value="sealed">sealed</option><option value="side_slot">side slot</option></select>
          <label>round <input type="number" id="ovRound" step="0.01"></label><label>rect <input type="number" id="ovRect" step="0.01"></label><label>Z <input type="number" id="ovZ" step="0.05"></label>
          <button class="small" id="ovSave">Save for this printer</button></div>
        <div class="row"><button class="small" id="calReset">Forget this printer's calibration</button></div>
      </details>
    </section>

    <!-- BOM -->
    <section class="tab" id="t-bom">
      <div class="row"><button class="small" id="bRefresh">Refresh</button><span class="grow"></span>
        <button class="small" id="bCsv">Export CSV</button><button class="small" id="bTxt">Export text</button></div>
      <div id="bTable"></div>
      <h3>Pauses</h3>
      <div id="bPauses"></div>
      <h3>Last G-code export</h3>
      <div id="lastG" class="muted">Nothing yet.</div>
      <div class="muted" style="font-size:12px;margin-top:10px">Pause and pocket options are in <a href="#" onclick="showTab('set');return false">Settings</a>.</div>
    </section>

    <!-- SETTINGS -->
    <section class="tab" id="t-set">
      <h3>Pauses</h3>
      <div class="row"><label><input type="radio" name="pmode" value="auto"> MagForge adds the pauses to the G-code</label></div>
      <div class="row"><label><input type="radio" name="pmode" value="layer_only"> Just tell me the layers (I add them on Orca's slider)</label></div>
      <div class="row"><label><input type="checkbox" id="sMsg"> show the message on the printer (M117)</label>
        <label><input type="checkbox" id="sBomC"> BOM as G-code comments</label></div>
      <div class="row"><label><input type="checkbox" id="sPark"> park the head during the pause</label></div>
      <div class="row" style="padding-left:22px"><label>X <input type="number" id="sPx" step="5"></label><label>Y <input type="number" id="sPy" step="5"></label>
        <label>Z hop <input type="number" id="sHop" step="1"> mm</label></div>
      <div class="row" style="padding-left:22px"><label>after resume: purge <input type="number" id="sPurge" step="1" min="0"> mm</label><label>retract <input type="number" id="sRet" step="0.2" min="0"> mm</label></div>
      <div class="row" id="pipeInfo"></div>
      <h3>Printer pause G-code</h3>
      <div id="pgInfo"></div>
      <h3>Sealed voids</h3>
      <div class="row"><label><input type="checkbox" id="sAuto"> plan sealed voids automatically</label></div>
      <div class="fitdesc">When a model has a hidden void a magnet fits in, MagForge plans it and its pause by itself, every time the plate changes. Off: use Detect and press Use.</div>
      <div class="row"><button class="small" id="sRestore">Bring back automatic pockets I deleted</button></div>
      <h3>Pockets</h3>
      <div class="row"><label>default cover over sealed magnets <input type="number" id="sCover" step="0.2" min="0.2"> mm</label></div>
      <div class="row"><label>warn when walls are under <input type="number" id="sWall" step="0.1" min="0.2"> mm</label></div>
      <div class="row"><label><input type="checkbox" id="sScrew"> show screw holes in Detect</label></div>
      <h3>Window</h3>
      <div class="row"><label><input type="checkbox" id="sDock"> side panel in Prepare / Preview</label></div>
      <div class="row" style="margin-top:12px"><button class="primary" id="sSave">Save settings</button></div>
      <div class="muted" style="font-size:12px;margin-top:10px" id="sInfo"></div>
    </section>
  </div>
</div>
<div id="toast"></div>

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
/* ---------------- bridge ---------------- */
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
let reqId = 0; const pending = new Map();
function call(cmd, args = {}) {
  return new Promise((res, rej) => {
    const id = ++reqId; pending.set(id, {res, rej});
    try { orca.postMessage({type: "cmd", id, cmd, args}); }
    catch (e) { pending.delete(id); rej({code: "bridge", detail: String(e)}); }
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); rej({code: "timeout", detail: `${cmd} took too long`}); } }, 180000);
  });
}
function onMsg(m) {
  if (typeof m === "string") { try { m = JSON.parse(m); } catch (e) { return; } }
  if (!m) return;
  if (rlI18nMessage(m)) return;
  if (m.type === "reply" && pending.has(m.id)) {
    const p = pending.get(m.id); pending.delete(m.id);
    m.error ? p.rej(m.error) : p.res(m.result);
  } else if (m.type === "event") onEvent(m.name, m.data);
}
try { orca.onMessage(onMsg); } catch (e) { console.warn("no orca bridge", e); }
function toast(text, bad) {
  const t = $("toast"); t.textContent = text; t.className = bad ? "bad" : ""; t.style.display = "block";
  clearTimeout(toast.t); toast.t = setTimeout(() => t.style.display = "none", bad ? 9000 : 4000);
}
function fail(e) { toast((e && e.detail) || String(e), true); busy(false); }
let busyN = 0;
function busy(on, text) { busyN = Math.max(0, busyN + (on ? 1 : -1)); $("busy").style.display = busyN ? "flex" : "none"; if (text) $("busy").textContent = text; }
async function run(cmd, args, text) { busy(true, text || "Working…"); try { return await call(cmd, args); } finally { busy(false); } }

/* ---------------- state ---------------- */
const S = {printer: null, settings: {}, objects: [], meshes: {}, cav: [], selCav: null, pockets: [], unmatched: [],
  magnet: null, fit: "press", preview: null, sel: new Set(), editing: null, libOffset: 0, calMagnet: null, coupon: null};

/* ---------------- WebGL viewer ---------------- */
const gl = $("gl").getContext("webgl", {antialias: true, alpha: false});
const V = {yaw: -0.7, pitch: 0.6, dist: 200, target: [0, 0, 0], items: [], lines: []};
const vsSrc = `attribute vec3 p; attribute vec3 n; uniform mat4 mvp; varying vec3 vn; void main(){ vn=n; gl_Position=mvp*vec4(p,1.0);} `;
const fsSrc = `precision mediump float; varying vec3 vn; uniform vec4 col; uniform vec3 ld; uniform float lit;
 void main(){ float d=abs(dot(normalize(vn),ld)); float k=mix(1.0,0.35+0.65*d,lit); gl_FragColor=vec4(col.rgb*k,col.a);} `;
function shader(type, src) { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; }
const prog = gl.createProgram();
gl.attachShader(prog, shader(gl.VERTEX_SHADER, vsSrc)); gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, fsSrc)); gl.linkProgram(prog);
const loc = {p: gl.getAttribLocation(prog, "p"), n: gl.getAttribLocation(prog, "n"), mvp: gl.getUniformLocation(prog, "mvp"),
  col: gl.getUniformLocation(prog, "col"), ld: gl.getUniformLocation(prog, "ld"), lit: gl.getUniformLocation(prog, "lit")};
const ext32 = gl.getExtension("OES_element_index_uint");

function cssColor(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
  const c = document.createElement("canvas").getContext("2d"); c.fillStyle = v; const h = c.fillStyle;
  if (h[0] === "#") return [parseInt(h.slice(1,3),16)/255, parseInt(h.slice(3,5),16)/255, parseInt(h.slice(5,7),16)/255];
  const m = h.match(/[\d.]+/g); return m ? [m[0]/255, m[1]/255, m[2]/255] : [0.12, 0.13, 0.14];
}
function makeItem(pos, idx, color, alpha, tag) {
  // flat shading: expand to one vertex per corner with the face normal
  const nt = idx.length / 3, P = new Float32Array(nt * 9), N = new Float32Array(nt * 9);
  for (let t = 0; t < nt; t++) {
    const a = idx[3*t]*3, b = idx[3*t+1]*3, c = idx[3*t+2]*3;
    const ux = pos[b]-pos[a], uy = pos[b+1]-pos[a+1], uz = pos[b+2]-pos[a+2];
    const vx = pos[c]-pos[a], vy = pos[c+1]-pos[a+1], vz = pos[c+2]-pos[a+2];
    let nx = uy*vz-uz*vy, ny = uz*vx-ux*vz, nz = ux*vy-uy*vx; const l = Math.hypot(nx, ny, nz) || 1; nx/=l; ny/=l; nz/=l;
    for (let k = 0; k < 3; k++) { const s = idx[3*t+k]*3; P.set([pos[s], pos[s+1], pos[s+2]], 9*t+3*k); N.set([nx, ny, nz], 9*t+3*k); }
  }
  const pb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, pb); gl.bufferData(gl.ARRAY_BUFFER, P, gl.STATIC_DRAW);
  const nb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, nb); gl.bufferData(gl.ARRAY_BUFFER, N, gl.STATIC_DRAW);
  return {pb, nb, count: nt * 3, color, alpha, tag, pos, idx};
}
function dropItems(pred) { V.items = V.items.filter(it => { if (pred(it)) { gl.deleteBuffer(it.pb); gl.deleteBuffer(it.nb); return false; } return true; }); }
function setLines(list) { // list of {pts:[x,y,z,...], color}
  V.lines.forEach(l => gl.deleteBuffer(l.b)); V.lines = [];
  for (const l of list) { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(l.pts), gl.STATIC_DRAW); V.lines.push({b, n: l.pts.length / 3, color: l.color, strip: l.strip !== false}); }
  draw();
}
function mat4mul(a, b) { const o = new Float32Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k*4+j] * b[i*4+k]; o[i*4+j] = s; } return o; }
function camera() {
  const cw = $("gl").clientWidth, ch = $("gl").clientHeight;
  const eye = [V.target[0] + V.dist*Math.cos(V.pitch)*Math.cos(V.yaw), V.target[1] + V.dist*Math.cos(V.pitch)*Math.sin(V.yaw), V.target[2] + V.dist*Math.sin(V.pitch)];
  const f = norm(sub(V.target, eye)); let up = [0, 0, 1]; if (Math.abs(f[2]) > 0.999) up = [0, 1, 0];
  const s = norm(cross(f, up)), u = cross(s, f);
  const view = new Float32Array([s[0],u[0],-f[0],0, s[1],u[1],-f[1],0, s[2],u[2],-f[2],0, -dot(s,eye),-dot(u,eye),dot(f,eye),1]);
  const near = Math.max(0.1, V.dist/100), far = V.dist*20, fov = 0.7, asp = cw/Math.max(1,ch), t = 1/Math.tan(fov/2);
  const proj = new Float32Array([t/asp,0,0,0, 0,t,0,0, 0,0,(far+near)/(near-far),-1, 0,0,2*far*near/(near-far),0]);
  return {mvp: mat4mul(proj, view), eye, f, s, u, fov, asp};
}
const sub=(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]], add=(a,b)=>[a[0]+b[0],a[1]+b[1],a[2]+b[2]], mul=(a,k)=>[a[0]*k,a[1]*k,a[2]*k];
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2], cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const norm=a=>{const l=Math.hypot(a[0],a[1],a[2])||1;return [a[0]/l,a[1]/l,a[2]/l];};
function draw() {
  const c = $("gl"), dpr = window.devicePixelRatio || 1;
  if (c.width !== c.clientWidth*dpr || c.height !== c.clientHeight*dpr) { c.width = c.clientWidth*dpr; c.height = c.clientHeight*dpr; }
  gl.viewport(0, 0, c.width, c.height);
  const bg = cssColor("--bg", "#1f2124"); gl.clearColor(bg[0], bg[1], bg[2], 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.useProgram(prog); const cam = camera(); gl.uniformMatrix4fv(loc.mvp, false, cam.mvp);
  gl.uniform3fv(loc.ld, norm([-cam.f[0]+0.3, -cam.f[1]+0.2, -cam.f[2]+0.5])); gl.enable(gl.DEPTH_TEST);
  const pass = (opaque) => { for (const it of V.items) { if ((it.alpha >= 1) !== opaque) continue;
    gl.bindBuffer(gl.ARRAY_BUFFER, it.pb); gl.enableVertexAttribArray(loc.p); gl.vertexAttribPointer(loc.p, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, it.nb); gl.enableVertexAttribArray(loc.n); gl.vertexAttribPointer(loc.n, 3, gl.FLOAT, false, 0, 0);
    gl.uniform4f(loc.col, it.color[0], it.color[1], it.color[2], it.alpha); gl.uniform1f(loc.lit, 1); gl.drawArrays(gl.TRIANGLES, 0, it.count); } };
  gl.disable(gl.BLEND); gl.depthMask(true); pass(true);
  gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); pass(false); gl.depthMask(true);
  gl.disable(gl.DEPTH_TEST);
  for (const l of V.lines) { gl.bindBuffer(gl.ARRAY_BUFFER, l.b); gl.enableVertexAttribArray(loc.p); gl.vertexAttribPointer(loc.p, 3, gl.FLOAT, false, 0, 0);
    gl.disableVertexAttribArray(loc.n); gl.vertexAttrib3f(loc.n, 0, 0, 1); gl.uniform4f(loc.col, l.color[0], l.color[1], l.color[2], 1); gl.uniform1f(loc.lit, 0);
    gl.drawArrays(l.strip ? gl.LINE_STRIP : gl.LINES, 0, l.n); }
}
window.addEventListener("resize", draw);
// mouse
let drag = null;
$("gl").addEventListener("contextmenu", e => e.preventDefault());
$("gl").addEventListener("mousedown", e => { drag = {x: e.clientX, y: e.clientY, b: e.button, shift: e.shiftKey, moved: false}; });
window.addEventListener("mouseup", e => { if (drag && !drag.moved && drag.b === 0) pick(e); drag = null; });
window.addEventListener("mousemove", e => {
  if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
  drag.x = e.clientX; drag.y = e.clientY;
  if (drag.b === 2 || drag.shift) { const cam = camera(), k = V.dist * 0.0015; V.target = add(V.target, add(mul(cam.s, -dx*k), mul(cam.u, dy*k))); }
  else { V.yaw -= dx * 0.008; V.pitch = Math.max(-1.55, Math.min(1.55, V.pitch + dy * 0.008)); }
  draw();
});
// Orca changes data-orca-theme (and its colours) live: redraw so the 3D background follows.
new MutationObserver(() => draw()).observe(document.documentElement, {attributes: true, attributeFilter: ["data-orca-theme"]});
$("gl").addEventListener("wheel", e => { e.preventDefault(); V.dist *= Math.exp(e.deltaY * 0.001); draw(); }, {passive: false});
document.querySelectorAll("[data-view]").forEach(b => b.onclick = () => {
  const v = b.dataset.view; if (v === "top") { V.yaw = -Math.PI/2; V.pitch = 1.5; } else if (v === "front") { V.yaw = -Math.PI/2; V.pitch = 0.05; }
  else if (v === "side") { V.yaw = 0; V.pitch = 0.05; } else { V.yaw = -0.7; V.pitch = 0.6; } draw(); });
$("btnFit").onclick = () => fitView();
function fitView(obj) {
  let lo = [1e9,1e9,1e9], hi = [-1e9,-1e9,-1e9]; const list = obj ? [obj] : S.objects;
  for (const o of list) if (o.bbox) for (let i = 0; i < 3; i++) { lo[i] = Math.min(lo[i], o.bbox[0][i]); hi[i] = Math.max(hi[i], o.bbox[1][i]); }
  if (lo[0] > hi[0]) { lo = [-50,-50,0]; hi = [50,50,20]; }
  V.target = mul(add(lo, hi), 0.5); V.dist = Math.max(20, Math.hypot(hi[0]-lo[0], hi[1]-lo[1], hi[2]-lo[2]) * 1.4); draw();
}
function rayFromMouse(e) {
  const r = $("gl").getBoundingClientRect(), cam = camera();
  const x = ((e.clientX - r.left) / r.width) * 2 - 1, y = 1 - ((e.clientY - r.top) / r.height) * 2, t = Math.tan(cam.fov/2);
  return {o: cam.eye, d: norm(add(cam.f, add(mul(cam.s, x*t*cam.asp), mul(cam.u, y*t))))};
}
function pick(e) {
  const ray = rayFromMouse(e); let best = null;
  for (const it of V.items) {
    if (it.tag.kind !== "model") continue; const P = it.pos, I = it.idx;
    for (let t = 0; t < I.length; t += 3) {
      const a = I[t]*3, b = I[t+1]*3, c = I[t+2]*3;
      const v0 = [P[a],P[a+1],P[a+2]], e1 = [P[b]-P[a],P[b+1]-P[a+1],P[b+2]-P[a+2]], e2 = [P[c]-P[a],P[c+1]-P[a+1],P[c+2]-P[a+2]];
      const p = cross(ray.d, e2), det = dot(e1, p); if (Math.abs(det) < 1e-12) continue; const inv = 1/det;
      const s = sub(ray.o, v0), u = dot(s, p)*inv; if (u < 0 || u > 1) continue; const q = cross(s, e1), v = dot(ray.d, q)*inv; if (v < 0 || u+v > 1) continue;
      const tt = dot(e2, q)*inv; if (tt > 1e-6 && (!best || tt < best.t)) best = {t: tt, n: norm(cross(e1, e2)), obj: it.tag.obj};
    }
  }
  if (!best) return;
  const point = add(ray.o, mul(ray.d, best.t));
  if (dot(best.n, ray.d) > 0) best.n = mul(best.n, -1);
  onFaceClick(best.obj, point, best.n);
}

/* ---------------- scene ---------------- */
function b64bytes(s) { const bin = atob(s), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u; }
async function fetchMesh(m) {
  const parts = []; let total = 0;
  for (let i = 0; i < m.chunks; i++) { const r = await call("mesh.chunk", {key: m.key, i}); const b = b64bytes(r.data); parts.push(b); total += b.length; }
  const all = new Uint8Array(total); let off = 0; for (const p of parts) { all.set(p, off); off += p.length; }
  const dv = new DataView(all.buffer), nv = dv.getUint32(0, true), nf = dv.getUint32(4, true);
  const pos = new Float32Array(all.buffer.slice(8, 8 + nv*12)), idx = new Uint32Array(all.buffer.slice(8 + nv*12, 8 + nv*12 + nf*12));
  return {pos, idx};
}
const COL = {model: [0.62,0.66,0.70], neg: [0.69,0.36,1.0], pocket: [0.29,0.64,1.0], ok: [0.18,0.62,0.36], warn: [0.79,0.54,0.07], bad: [0.82,0.28,0.23], sel: [1,1,1]};
async function loadScene() {
  try {
    busy(true, "Reading the plate…");
    const r = await call("scene.load");
    S.objects = r.objects; S.pockets = r.pockets; S.unmatched = r.unmatched;
    S.cav = []; S.selCav = null; $("detList").innerHTML = '<div class="empty">Press <b>Find magnet holes</b>.</div>'; $("detDetail").innerHTML = "";
    dropItems(() => true);
    const sel = $("objSel"); sel.innerHTML = '<option value="">all objects</option>' + S.objects.map(o => `<option value="${o.id}">${esc(o.name)}${o.instances>1?` (×${o.instances})`:""}</option>`).join("");
    for (const o of S.objects) for (const m of o.meshes) {
      const g = await fetchMesh(m);
      V.items.push(makeItem(g.pos, g.idx, m.kind === "model" ? COL.model : COL.neg, m.kind === "model" ? 1 : 0.45, {kind: m.kind, obj: o.id, name: m.name}));
    }
    if (!S.objects.length) toast("The plate is empty. Add a model in OrcaSlicer, then Reload.");
    fitView(); renderPockets(); drawMarkers(); busy(false);
  } catch (e) { fail(e); }
}
$("btnReload").onclick = () => loadScene();
$("objSel").onchange = () => { const id = +$("objSel").value; fitView(S.objects.find(o => o.id === id)); };

function circlePts(c, axis, r, n = 40) {
  const a = norm(axis), ref = Math.abs(a[0]) < 0.9 ? [1,0,0] : [0,1,0], u = norm(cross(a, ref)), v = cross(a, u), pts = [];
  for (let i = 0; i <= n; i++) { const t = i/n*2*Math.PI; pts.push(...add(c, add(mul(u, r*Math.cos(t)), mul(v, r*Math.sin(t))))); }
  return pts;
}
function outlinePts(at, u, v, ol, grow) {
  const pts = [];
  for (let i = 0; i <= ol.length; i++) { const q = ol[i % ol.length], r = Math.hypot(q[0], q[1]) || 1, k = (r + grow) / r;
    pts.push(...add(at, add(mul(u, q[0]*k), mul(v, q[1]*k)))); }
  return pts;
}
function cornerIdx(ol) { // vertical edges only at real corners (few-sided holes); round holes get 4 guide lines
  if (ol.length <= 12) return ol.map((_, i) => i);
  return [0, 1, 2, 3].map(i => Math.floor(i * ol.length / 4));
}
function drawMarkers() {
  const L = [];
  for (const c of S.cav) {
    const col = !c.best ? COL.bad : c.best.verdict === "snug" ? COL.ok : c.best.verdict === "loose" ? COL.warn : COL.bad;
    const color = S.selCav && S.selCav.id === c.id && S.selCav.object_id === c.object_id ? COL.sel : col;
    if (c.outline && c.outline.length >= 3) {
      // the hole's own shape, traced at its opening and floor, pushed 0.25 mm out so it sits on the edge
      for (const at of [c.opening, c.floor]) L.push({pts: outlinePts(at, c.u, c.v, c.outline, 0.25), color});
      for (const k of cornerIdx(c.outline)) {
        const q = c.outline[k], a = add(c.opening, add(mul(c.u, q[0]), mul(c.v, q[1]))), b = add(c.floor, add(mul(c.u, q[0]), mul(c.v, q[1])));
        L.push({pts: [...a, ...b], color});
      }
    } else {
      const r = (c.d_usable || Math.max(c.length || 0, c.width || 0)) / 2 + 0.3;
      L.push({pts: circlePts(c.opening, c.axis, r), color}); L.push({pts: circlePts(c.floor, c.axis, r), color});
    }
  }
  for (const p of S.pockets.filter(onPlate)) {
    const r = Math.max(...(p.footprint && p.footprint.length ? p.footprint : [3])) / 2;
    const col = p.status === "ok" ? COL.ok : p.status === "missing" ? COL.pocket : COL.warn;
    L.push({pts: circlePts(p.point, p.normal, r + 0.5), color: col});
  }
  setLines(L);
}

/* ---------------- tabs, banners ---------------- */
document.querySelectorAll("#tabs button").forEach(b => b.onclick = () => showTab(b.dataset.tab));
function showTab(t) {
  document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === t));
  document.querySelectorAll(".tab").forEach(s => s.classList.toggle("on", s.id === "t-" + t));
  if (t === "bom") loadBom(); if (t === "set") { loadSettings(); loadPauseG(); } if (t === "lib" && !$("lBody").children.length) search(); if (t === "mine") loadMine(); if (t === "cal") loadCal();
}
function renderBanners() {
  const pr = S.printer; if (!pr) return;
  $("printerLine").textContent = `${pr.printer} · ${pr.filament || pr.filament_type} · layer ${pr.layer_height} mm (first ${pr.first_layer})` +
    (pr.xy_hole_compensation ? ` · hole compensation ${pr.xy_hole_compensation} mm (allowed for)` : "");
  const sealed = S.pockets.some(p => p.fit === "sealed");
  $("banners").innerHTML = pr.warnings.filter(w => w.code !== "pipeline_off" || sealed).map(w => `<div class="banner ${w.code === "by_object" ? "bad" : ""}">${esc(w.text)}
    ${w.code === "no_pause_gcode" ? ' <button class="small" onclick="showTab(\'set\')">Fix pause G-code</button>' : ""}</div>`).join("");
}
function onEvent(name, data) {
  if (name === "model_changed") { S.pockets = data.pockets; S.unmatched = data.unmatched; renderPockets(); drawMarkers();
    if (["ObjectTransformed","ObjectChanged","ObjectAdded","ObjectDeleted","ProjectOpened","NewProject"].includes(data.event)) toast("The plate changed in OrcaSlicer. Press Reload plate to update the 3D view.");
    if (data.event === "PresetSelected") call("printer.get").then(p => { S.printer = p; renderBanners(); }); }
}

/* ---------------- detect ---------------- */
$("btnDetect").onclick = async () => {
  try {
    if (!S.objects.length) await loadScene();
    const id = $("detAll").checked ? "all" : (+$("objSel").value || "all");
    const r = await run("detect.run", {object_id: id}, "Looking for holes…");
    S.printer = r.printer; renderBanners();
    S.cav = r.objects.flatMap(o => o.cavities); S.selCav = null; renderDetect(r);
    if (r.auto_added && r.auto_added.length) { S.pockets = (await call("pocket.list")).pockets; renderPockets(); toast(`${r.auto_added.length} sealed void(s) planned automatically, with their pauses.`); }
    drawMarkers();
  } catch (e) { fail(e); }
};
function verdictChip(v) { return v === "snug" ? '<span class="chip ok">fits snug</span>' : v === "loose" ? '<span class="chip warn">fits loose</span>' : '<span class="chip bad">too tight</span>'; }
function renderDetect(r) {
  const html = [];
  for (const o of r.objects) {
    html.push(`<h3>${esc(o.object_name)} — ${o.cavities.length} hole${o.cavities.length === 1 ? "" : "s"}</h3>`);
    if (!o.cavities.length) { html.push('<div class="muted">No magnet-sized holes found.</div>'); continue; }
    const shown = new Set();
    for (const c of o.cavities) {
      if (shown.has(c.id)) continue; c.group.forEach(i => shown.add(i));
      const n = c.group.length, b = c.best;
      html.push(`<div class="card click" data-o="${o.object_id}" data-c="${c.id}"><h4>${n > 1 ? n + " × " : ""}${esc(c.label)} <span class="chip">${esc(c.kind)}</span>${c.countersink ? `<span class="chip">countersunk ${c.countersink.angle}°</span>` : ""}</h4>
        <div>${b ? `${verdictChip(b.verdict)} best: <b>${esc(b.label)}</b> (${b.clear >= 0 ? "+" : ""}${b.clear.toFixed(2)} mm per side${b.spare_depth != null ? `, ${b.spare_depth.toFixed(2)} mm spare depth` : ""})` : '<span class="chip bad">no magnet fits</span>'}</div>
        ${c.kind === "round" && c.sides < 48 ? `<div class="muted" style="font-size:12px">Low-poly (${c.sides} sides): usable Ø${c.d_usable.toFixed(2)} (corners at Ø${c.d_fit.toFixed(2)})</div>` : ""}
        ${b && b.note ? `<div class="warnline">${esc(b.note)}</div>` : ""}</div>`);
    }
  }
  $("detList").innerHTML = html.join("") || '<div class="empty">Nothing on the plate.</div>'; $("detDetail").innerHTML = "";
  $("detList").querySelectorAll(".card").forEach(el => el.onclick = () => selectCavity(+el.dataset.o, +el.dataset.c));
}
async function selectCavity(oid, cid, fit) {
  const c = S.cav.find(x => x.object_id === oid && x.id === cid); S.selCav = c; drawMarkers();
  document.querySelectorAll("#detList .card").forEach(el => el.classList.toggle("sel", +el.dataset.o === oid && +el.dataset.c === cid));
  V.target = c.centre.slice(); draw();
  try {
    const r = await call("detect.matches", {object_id: oid, cavity_id: cid, fit});
    const row = (x) => `<tr class="click" data-m="${esc(x.magnet_id)}"><td>${esc(x.label)} <span class="muted">${esc(x.magnet.grade || "")}</span>${x.note ? `<div class="warnline">${esc(x.note)}</div>` : ""}</td>
      <td class="mono">${x.clear >= 0 ? "+" : ""}${x.clear.toFixed(2)}</td><td class="mono">${x.spare_depth == null ? "–" : x.spare_depth.toFixed(2)}</td>
      <td><button class="small" data-use="${esc(x.magnet_id)}">Use</button></td></tr>`;
    const block = (k, title) => r[k].length ? `<tr><th colspan="4">${title}</th></tr>` + r[k].map(row).join("") : "";
    $("detDetail").innerHTML = `<div class="card sel"><h4>${esc(c.label)} — magnets that fit</h4>
      <div class="row">Fit: <div class="seg" id="detFit">${["press","glue","sealed"].map(f => `<button data-f="${f}" class="${f === r.fit ? "on" : ""}">${f === "press" ? "press-fit" : f}</button>`).join("")}</div>
      ${c.group.length > 1 ? `<label><input type="checkbox" id="detAllMatch" checked> all ${c.group.length} matching holes</label>` : ""}</div>
      <div class="muted" style="font-size:12px">Clearance per side as printed (your printer's target for ${esc(r.fit)}: ${r.snug[0] ? "+" + r.snug[0].target.toFixed(2) : "see Calibrate"} mm).</div>
      <table><thead><tr><th>Magnet</th><th>mm/side</th><th>spare depth</th><th></th></tr></thead><tbody>
      ${block("snug", "Fits snug")}${block("loose", "Fits loose")}${block("tight", "Too tight")}</tbody></table>
      <div class="row"><button class="small" id="detOther">Use another magnet from the Library…</button></div>
      <div class="muted" style="font-size:12px">"Use": a snug magnet uses the hole as it is (nothing to add in Orca; a sealed hole gets its pause). Too tight: MagForge plans a bigger pocket. Too loose: a filler part plus a smaller pocket.</div></div>`;
    $("detDetail").querySelectorAll("[data-f]").forEach(b => b.onclick = () => selectCavity(oid, cid, b.dataset.f));
    $("detDetail").querySelectorAll("[data-use]").forEach(b => b.onclick = ev => { ev.stopPropagation(); useHole(c, b.dataset.use, r.fit); });
    $("detOther").onclick = () => { S.pickFor = {cav: c, fit: r.fit}; showTab("lib"); toast("Pick a magnet and press Use."); };
  } catch (e) { fail(e); }
}
async function useHole(c, magnetId, fit) {
  try {
    const all = $("detAllMatch") ? $("detAllMatch").checked : false;
    const r = await run("hole.use", {object_id: c.object_id, cavity_id: c.id, magnet_id: magnetId, fit, all_matching: all, pole: ""}, "Planning…");
    S.pockets = (await call("pocket.list")).pockets; renderPockets(); drawMarkers(); showTab("add");
    const m = await call("library.get", {id: magnetId}).catch(() => null); if (m) { m.label = m.name || labelOf(m); setMagnet(m); }
    const f = r.pockets.filter(p => p.filler).length;
    const ex = r.pockets.filter(p => p.source === "existing").length;
    toast(ex === r.pockets.length ? `${ex} hole(s) used as they are. Nothing to add in Orca.`
      : `${r.pockets.length} pocket(s) planned${f ? `; ${f} need a filler part first (see the card)` : ""}. Add them in Orca from the cards.`);
  } catch (e) { fail(e); }
}

/* ---------------- add / edit ---------------- */
const FITDESC = {press: "Open recess. Press the magnet in after printing. No pause.",
  glue: "Open recess with room for glue. No pause.",
  sealed: "Magnet sealed inside. MagForge pauses the print so you can drop it in. Top, bottom or upright side faces.",
  side_slot: "A slot from a side wall: the magnet slides in after printing. Click an upright side face. No pause."};
function setFit(f) { S.fit = f; document.querySelectorAll("#fitSeg button").forEach(b => b.classList.toggle("on", b.dataset.fit === f)); $("fitDesc").textContent = FITDESC[f];
  document.querySelectorAll("[data-fits]").forEach(el => el.style.display = el.dataset.fits.split(" ").includes(f) ? "" : "none"); repreview(); }
document.querySelectorAll("#fitSeg button").forEach(b => b.onclick = () => setFit(b.dataset.fit));
function setMagnet(m) { S.magnet = m; $("curMag").textContent = m ? m.label + (m.grade ? " " + m.grade : "") : "none"; repreview(); }
$("btnPickMag").onclick = () => { S.pickFor = {add: true}; showTab("lib"); };
function options() { return {pocket_shape: $("oShape").value || undefined, spin: +$("oSpin").value || 0, cover: +$("oCover").value || 1,
  chamfer: +$("oChamfer").value || 0, depth_offset: +$("oDepth").value || 0, ribs: +$("oRibs").value || 0, glue_channel: $("oGlue").checked, vents: $("oVents").checked}; }
["oShape","oSpin","oCover","oChamfer","oDepth","oRibs","oGlue","oVents","oPole"].forEach(id => $(id).onchange = () => repreview());
let lastClick = null;
async function onFaceClick(obj, point, normal) {
  if (!document.getElementById("t-add").classList.contains("on")) { showTab("add"); }
  if (!S.magnet) { toast("Choose a magnet first (step 1)."); return; }
  lastClick = {obj, point, normal}; repreview();
}
async function repreview() {
  if (!lastClick || !S.magnet) return;
  try {
    const r = await call("pocket.preview", {object_id: lastClick.obj, magnet_id: S.magnet.id, fit: S.fit, point: lastClick.point, normal: lastClick.normal, options: options(), pole: $("oPole").value});
    S.preview = r; dropItems(it => it.tag.kind === "preview");
    if (r.mesh) { const pos = new Float32Array(b64bytes(r.mesh.v).buffer), idx = new Uint32Array(b64bytes(r.mesh.f).buffer);
      V.items.push(makeItem(pos, idx, r.blocked ? COL.bad : COL.pocket, 0.55, {kind: "preview"})); }
    draw();
    $("preview").innerHTML = `<div class="card ${r.blocked ? "" : "sel"}"><h4>${esc(S.magnet.label)} · ${esc(fitName(S.fit))} · ${esc(r.face)} face</h4>
      ${r.blocked ? `<div class="badline">${esc(r.blocked_text)}</div>` : ""}
      ${pocketFacts(r)}${r.warning_text.map(w => `<div class="warnline">⚠ ${esc(w)}</div>`).join("")}
      <div class="row">${S.editing ? `<button class="primary" id="pvSave" ${r.blocked ? "disabled" : ""}>Save pocket #${S.editing}</button><button id="pvCancel">Cancel</button>`
        : `<button class="primary" id="pvAdd" ${r.blocked ? "disabled" : ""}>Add pocket</button>`}</div></div>`;
    if ($("pvAdd")) $("pvAdd").onclick = addPocket; if ($("pvSave")) $("pvSave").onclick = savePocket; if ($("pvCancel")) $("pvCancel").onclick = cancelEdit;
  } catch (e) { fail(e); }
}
function fitName(f) { return {press: "press-fit", glue: "glue", sealed: "sealed", side_slot: "side slot"}[f] || f; }
function pocketFacts(p) {
  const fp = p.footprint || []; const size = fp.length === 2 ? `${fp[0].toFixed(2)} × ${fp[1].toFixed(2)}` : fp.length ? `Ø${fp[0].toFixed(2)}` : "";
  return `<div class="kv"><span class="muted">Pocket</span><span>${size} × ${(+p.depth).toFixed(2)} mm deep <span class="muted">(clearance +${p.clearance ? p.clearance.xy.toFixed(2) : "?"} / side, ${esc(p.clearance ? p.clearance.source : "")})</span></span>
    ${p.cavity_world ? `<span class="muted">Cavity</span><span>Z ${p.cavity_world[0].toFixed(2)} – ${p.cavity_world[1].toFixed(2)} mm, cover ${(+p.cover).toFixed(2)} mm</span>` : ""}
    ${p.pause_z != null ? `<span class="muted">Pause</span><span>before layer at Z ${p.pause_z.toFixed(2)} mm</span>` : ""}
    ${p.pole_up ? `<span class="muted">Polarity</span><span><b>${p.pole_up} side UP</b> as printed</span>` : p.pole_out ? `<span class="muted">Polarity</span><span>${p.pole_out} facing out</span>` : ""}</div>`;
}
async function addPocket() {
  try { const r = await run("pocket.add", {object_id: lastClick.obj, magnet_id: S.magnet.id, fit: S.fit, point: lastClick.point, normal: lastClick.normal, options: options(), pole: $("oPole").value}, "Adding…");
    S.pockets.push(r); afterPocketChange(); toast(`Pocket #${r.n} planned. Add its negative part in Orca (instructions below).`); } catch (e) { fail(e); }
}
async function savePocket() {
  try { const r = await run("pocket.update", {n: S.editing, changes: {magnet_id: S.magnet.id, fit: S.fit, point: lastClick.point, normal: lastClick.normal, options: options(), pole_out: $("oPole").value}}, "Saving…");
    S.pockets = S.pockets.map(p => p.n === r.n ? r : p); cancelEdit(); afterPocketChange(); toast(`Pocket #${r.n} updated. Update its part in Orca to the new values.`); } catch (e) { fail(e); }
}
function cancelEdit() { S.editing = null; $("addTitle").textContent = "Add a pocket"; $("preview").innerHTML = ""; dropItems(it => it.tag.kind === "preview"); lastClick = null; draw(); }
function afterPocketChange() { renderBanners(); dropItems(it => it.tag.kind === "preview"); $("preview").innerHTML = ""; lastClick = S.editing ? lastClick : null; renderPockets(); drawMarkers(); }
function fmt3(a) { return a.map(x => `<span>${(+x).toFixed(2)}</span>`).join(""); }
function statusChip(p) {
  if (p.source === "existing" && p.status === "ok") return `<span class="chip ok">✓ hole in the model</span>`;
  if (p.status === "ok") return `<span class="chip ok">✓ in Orca</span>`;
  if (p.status === "size") return `<span class="chip warn">wrong size: ${esc(p.status_detail)}</span>`;
  if (p.status === "moved") return `<span class="chip warn">${esc(p.status_detail)}</span>`;
  return `<span class="chip">not added yet</span>`;
}
function onPlate(p) { return !S.objects.length || S.objects.some(o => o.id === p.object_id); }
function renderPockets() {
  const all = S.pockets, away = all.filter(p => !onPlate(p));
  const shown = all.filter(onPlate);
  $("pkCount").textContent = shown.length ? `(${shown.length})` : "";
  renderAway(away);
  if (!shown.length) { $("pkList").innerHTML = '<div class="empty">No pockets yet. Pick a magnet and click a face, or use Detect.</div>'; renderUnmatched(); return; }
  $("pkList").innerHTML = shown.map(p => {
    const c = p.card || {}; const obj = esc(p.object_name);
    const rotNonZero = c.rotation && c.rotation.some(x => Math.abs(x) > 0.005);
    const sizeLine = !c.primitive ? "" : c.primitive === "Cylinder"
      ? `<b>Diameter ${(+c.size[0]).toFixed(2)}</b>, <b>Height ${(+c.size[2]).toFixed(2)}</b>`
      : `size <b>${c.size.map(x => (+x).toFixed(2)).join(" × ")}</b>`;
    const how = c.existing ? `<div class="orca">${p.auto ? "Found automatically: a sealed void in the model. " : ""}Uses the hole that is already in the model. Nothing to add in Orca.${p.fit === "sealed" ? " Its pause is added." : ""}${p.auto ? " Not for a magnet? Press ✕ and it stays gone." : ""}</div>` : c.adopted ? `<div class="muted">Your own negative part “${esc(c.name)}”.</div>` : c.primitive ? `
      <div class="orca"><ol class="steps" style="margin:0">
        <li>In Orca's Prepare tab, right-click <b>${obj}</b> → <b>Add Negative Part</b> → <b>${c.primitive}</b>. In the box that opens: ${sizeLine}.</li>
        <li>With the new part selected, press <b>M</b> (Move), set the menu to <b>Object</b> and type Position:</li></ol>
      <div class="vals"><span class="muted">Position</span>${fmt3(c.position)}${rotNonZero ? `<span class="muted">Rotation °</span>${fmt3(c.rotation)}` : ""}</div>
      ${rotNonZero ? `<div class="muted" style="font-size:12px">Then press <b>R</b> (Rotate) and type the rotation the same way.</div>` : ""}
      <div class="muted" style="font-size:12px">Optional: rename the part to <code>${esc(c.name)}</code>. MagForge also finds it by position. Or load the STL instead: <a href="#" data-stl="${p.n}">open folder</a>, Add Negative Part → Load…, Position ${c.stl_position.map(x => (+x).toFixed(2)).join(", ")}</div></div>` : `
      <div class="orca"><div>This pocket has a shape Orca's Cylinder/Cube can't make. In Orca: right-click <b>${obj}</b> → <b>Add Negative Part</b> → <b>Load…</b> and pick <code>${esc((p.stl || "").split(/[\/]/).pop())}</code> (<a href="#" data-folder="${p.n}">open folder</a>). Then press <b>M</b>, menu <b>Object</b>, Position:</div>
      <div class="vals"><span class="muted">Position</span>${fmt3(c.stl_position || [0,0,0])}</div>
      <div class="muted" style="font-size:12px">Optional: rename the part to <code>${esc(c.name)}</code>.</div></div>`;
    const filler = p.filler ? `<div class="orca"><div><b>First</b> fill the old hole: right-click <b>${obj}</b> → <b>Add Part</b> → <b>${p.filler.primitive}</b> (${p.filler.primitive === "Cylinder" ? `Diameter ${(+p.filler.size[0]).toFixed(2)}, Height ${(+p.filler.size[2]).toFixed(2)}` : p.filler.size.map(x => (+x).toFixed(2)).join(" × ")}), then <b>M</b>, menu <b>Object</b>:</div>
      <div class="vals"><span class="muted">Position</span>${fmt3(p.filler.position)}<span class="muted">Rotation °</span>${fmt3(p.filler.rotation)}</div></div>` : "";
    const sc = c.uniform_scale === false ? `<div class="warnline">This object is scaled unevenly: type the numbers with Orca's coordinates set to World, or use the STL.</div>` : "";
    return `<div class="card ${S.sel.has(p.n) ? "sel" : ""}"><div class="row"><input type="checkbox" data-sel="${p.n}" ${S.sel.has(p.n) ? "checked" : ""}>
      <h4 class="grow">#${p.n} ${esc(p.label)} · ${esc(fitName(p.fit))} · ${obj}${p.instances > 1 ? ` (×${p.instances})` : ""}${p.auto ? ' <span class="chip acc" title="Found and planned automatically">auto</span>' : ""}</h4>${statusChip(p)}
      <button class="small" data-del="${p.n}" title="Delete pocket #${p.n}">✕</button></div>
      ${pocketFacts(p)}${(p.warning_text || []).map(w => `<div class="warnline">⚠ ${esc(w)}</div>`).join("")}${p.note ? `<div class="muted">${esc(p.note)}</div>` : ""}
      ${filler}${how}${sc}
      <div class="row"><button class="small" data-copy="${p.n}">Copy values</button><button class="small" data-edit="${p.n}">Edit</button>
        <button class="small" data-pat="${p.n}">Pattern…</button><button class="small" data-mate="${p.n}">Mate…</button><button class="small" data-del="${p.n}">Delete</button></div>
      <div data-patbox="${p.n}"></div></div>`; }).join("");
  const q = s => $("pkList").querySelectorAll(s);
  q("[data-sel]").forEach(el => el.onchange = () => { el.checked ? S.sel.add(+el.dataset.sel) : S.sel.delete(+el.dataset.sel); });
  q("[data-del]").forEach(el => el.onclick = async () => { const n = +el.dataset.del, pk = S.pockets.find(p => p.n === n);
    if (!(pk && pk.source === "existing") && !confirm(`Delete pocket #${n} from the plan? (Delete its part in Orca too.)`)) return;
    try { await call("pocket.delete", {n}); S.pockets = S.pockets.filter(p => p.n !== n); S.sel.delete(n); renderPockets(); drawMarkers(); } catch (e) { fail(e); } });
  q("[data-copy]").forEach(el => el.onclick = () => copyCard(S.pockets.find(p => p.n === +el.dataset.copy)));
  q("[data-edit]").forEach(el => el.onclick = () => editPocket(S.pockets.find(p => p.n === +el.dataset.edit)));
  q("[data-pat]").forEach(el => el.onclick = () => patternBox(+el.dataset.pat));
  q("[data-mate]").forEach(el => el.onclick = () => mateBox(+el.dataset.mate));
  q("[data-folder]").forEach(el => el.onclick = e => { e.preventDefault(); call("folder.open", {which: "pockets"}).catch(fail); });
  q("[data-stl]").forEach(el => el.onclick = e => { e.preventDefault(); call("folder.open", {which: "pockets"}).catch(fail); });
  renderUnmatched();
}
function renderAway(away) {
  let box = $("pkAway");
  if (!box) { box = document.createElement("div"); box.id = "pkAway"; $("unmatched").before(box); }
  box.innerHTML = away.length ? `<details class="card"><summary>${away.length} pocket(s) for objects that are not on this plate</summary>
    <div class="muted" style="font-size:12px">${[...new Set(away.map(p => esc(p.object_name)))].join(", ")}. They come back when that object is on the plate again.</div>
    <div class="row"><button class="small" id="pkAwayDel">Delete them</button></div></details>` : "";
  if ($("pkAwayDel")) $("pkAwayDel").onclick = async () => { if (!confirm(`Delete ${away.length} pocket(s) for objects that are not on the plate?`)) return;
    try { await call("pocket.delete", {ns: away.map(p => p.n)}); S.pockets = S.pockets.filter(p => onPlate(p)); renderPockets(); drawMarkers(); } catch (e) { fail(e); } };
}
function copyCard(p) {
  const c = p.card; let t;
  if (c.primitive) t = `${c.name}\nAdd negative part > ${c.primitive}\nSize: ${c.size.map(x=>(+x).toFixed(3)).join(", ")}\nPosition: ${c.position.map(x=>(+x).toFixed(3)).join(", ")}\nRotation: ${c.rotation.join(", ")}`;
  else t = `${c.name}\nAdd negative part > Load: ${p.stl}\nPosition: ${c.stl_position.join(", ")}`;
  if (p.filler) t = `FILLER ${p.filler.name}: Add part > ${p.filler.primitive}, size ${p.filler.size.join(", ")}, position ${p.filler.position.join(", ")}, rotation ${p.filler.rotation.join(", ")}\n` + t;
  const ta = document.createElement("textarea"); ta.value = t; document.body.appendChild(ta); ta.select();
  try { document.execCommand("copy"); toast("Copied."); } catch (e) { toast("Copy failed: select the values by hand.", true); } ta.remove();
}
async function editPocket(p) {
  S.editing = p.n; $("addTitle").textContent = `Edit pocket #${p.n}`; setFit(p.fit);
  const m = await call("library.get", {id: p.magnet_id}).catch(() => null); if (m) setMagnet(Object.assign(m, {label: p.label}));
  const o = p.options || {}; $("oShape").value = o.pocket_shape || ""; $("oSpin").value = o.spin || 0; $("oCover").value = o.cover || 1; $("oChamfer").value = o.chamfer || 0;
  $("oDepth").value = o.depth_offset || 0; $("oRibs").value = String(o.ribs || 0); $("oGlue").checked = !!o.glue_channel; $("oVents").checked = !!o.vents; $("oPole").value = p.pole_out || "";
  lastClick = {obj: p.object_id, point: p.point, normal: p.normal}; $("optBox").open = true; $("t-add").scrollTop = 0; repreview();
}
function patternBox(n) {
  const box = $("pkList").querySelector(`[data-patbox="${n}"]`);
  box.innerHTML = `<div class="orca"><div class="row"><select id="pt${n}"><option value="linear">Linear</option><option value="grid">Grid</option><option value="circular">Circular</option><option value="mirror">Mirror</option></select>
    <span id="pp${n}"></span></div><div class="row"><label><input type="checkbox" id="pa${n}"> alternate N/S</label><button class="small primary" id="pg${n}">Make copies</button></div></div>`;
  const params = () => { const t = $("pt" + n).value; $("pp" + n).innerHTML = t === "linear" ? `count <input type="number" id="pc${n}" value="3" min="2"> spacing <input type="number" id="ps${n}" value="15"> mm angle <input type="number" id="pn${n}" value="0">°`
    : t === "grid" ? `<input type="number" id="pc${n}" value="2" min="1"> × <input type="number" id="py${n}" value="2" min="1"> spacing <input type="number" id="ps${n}" value="15"> × <input type="number" id="pz${n}" value="15"> mm`
    : t === "circular" ? `count <input type="number" id="pc${n}" value="4" min="2"> radius <input type="number" id="pr${n}" placeholder="auto"> mm (around the face centre)`
    : `across <select id="pm${n}"><option value="x">X middle</option><option value="y">Y middle</option></select>`; };
  $("pt" + n).onchange = params; params();
  $("pg" + n).onclick = async () => { const t = $("pt" + n).value, v = id => $(id + n) ? +$(id + n).value : undefined;
    const a = {n, type: t, alternate: $("pa" + n).checked, count: v("pc"), spacing: v("ps"), angle: v("pn"), nx: v("pc"), ny: v("py"), sx: v("ps"), sy: v("pz"), radius: v("pr") || undefined, axis: $("pm" + n) ? $("pm" + n).value : "x"};
    try { const r = await run("pocket.pattern", a, "Placing copies…"); S.pockets = (await call("pocket.list")).pockets; renderPockets(); drawMarkers();
      toast(`${r.pockets.length} copies added${r.skipped ? `, ${r.skipped} skipped (off the face)` : ""}. Tip: tick them and use "STL of selected" to load them in one go.`); } catch (e) { fail(e); } };
}
function mateBox(n) {
  const p = S.pockets.find(x => x.n === n), box = $("pkList").querySelector(`[data-patbox="${n}"]`);
  const others = S.objects.filter(o => o.id !== p.object_id);
  if (!others.length) { toast("Put the mating part on the plate first."); return; }
  box.innerHTML = `<div class="orca"><div>Copy this object's pockets to its mate, with opposite poles so they attract.</div>
    <div class="row">mate <select id="mo${n}">${others.map(o => `<option value="${o.id}">${esc(o.name)}</option>`).join("")}</select>
    mating face <select id="mf${n}"><option value="top">on top</option><option value="bottom">on the bed</option></select>
    flipped <select id="mx${n}"><option value="x">about Y (mirror X)</option><option value="y">about X (mirror Y)</option><option value="none">not flipped</option></select>
    <label><input type="checkbox" id="mr${n}"> repel</label><button class="small primary" id="mg${n}">Make mate pockets</button></div></div>`;
  $("mg" + n).onclick = async () => { try { const r = await run("pocket.mate", {src: p.object_id, dst: +$("mo" + n).value, face: $("mf" + n).value, flip: $("mx" + n).value, attract: !$("mr" + n).checked}, "Placing…");
    S.pockets = (await call("pocket.list")).pockets; renderPockets(); drawMarkers(); toast(`${r.pockets.length} mate pocket(s) added (${r.pair}).`); } catch (e) { fail(e); } };
}
function renderUnmatched() {
  if (!S.unmatched.length) { $("unmatched").innerHTML = ""; return; }
  $("unmatched").innerHTML = `<h3>Negative parts not from MagForge</h3>` + S.unmatched.map((u, i) => `<div class="card"><b>${esc(u.part)}</b> in ${esc(u.object_name)} <span class="muted">${u.size.map(x => x.toFixed(2)).join(" × ")} mm</span>
    <div class="row"><button class="small" data-adopt="${i}">Use as magnet pocket (current magnet)</button></div></div>`).join("");
  $("unmatched").querySelectorAll("[data-adopt]").forEach(el => el.onclick = async () => { if (!S.magnet) { toast("Choose a magnet first."); return; }
    const u = S.unmatched[+el.dataset.adopt]; try { await run("pocket.adopt", {object_id: u.object_id, part: u.part, magnet_id: S.magnet.id, pole: $("oPole").value});
      const r = await call("parts.check"); S.pockets = r.pockets; S.unmatched = r.unmatched; renderPockets(); drawMarkers(); } catch (e) { fail(e); } });
}
$("btnCheck").onclick = async () => { try { const r = await run("parts.check", {}, "Checking Orca's parts…"); S.pockets = r.pockets; S.unmatched = r.unmatched; renderPockets(); drawMarkers();
  const ok = S.pockets.filter(p => p.status === "ok").length; toast(`${ok} of ${S.pockets.length} pockets found in Orca.`); } catch (e) { fail(e); } };
$("btnStlAll").onclick = async () => { const ns = [...S.sel]; if (ns.length < 1) { toast("Tick the pockets first."); return; }
  try { const r = await run("pocket.stl_many", {ns}); toast(`Saved ${r.path.split(/[\\/]/).pop()}. Load it as one negative part and set Position ${r.position.join(", ")}.`); call("folder.open", {which: "pockets"}); } catch (e) { fail(e); } };

/* ---------------- library ---------------- */
let libTimer = null;
["lText","lShape","lMin","lMax","lMat","lGrade","lTag","lFav"].forEach(id => $(id).addEventListener("input", () => { clearTimeout(libTimer); libTimer = setTimeout(() => search(), 200); }));
async function search(more) {
  S.libOffset = more ? S.libOffset + 150 : 0;
  const a = {text: $("lText").value, shapes: $("lShape").value ? [$("lShape").value] : null, size_min: $("lMin").value, size_max: $("lMax").value,
    material: $("lMat").value || null, grade: $("lGrade").value || null, tag: $("lTag").value || null, favourites_only: $("lFav").checked, offset: S.libOffset, limit: 150};
  try { const r = await call("library.search", a);
    const rows = r.items.map(m => `<tr><td>${m.favourite ? "★ " : ""}${esc(m.label)} ${m.source === "user" ? '<span class="chip acc">mine</span>' : ""}${(m.tags || []).includes("popular") ? '<span class="chip">popular</span>' : ""}
      <div class="muted" style="font-size:11px">±${m.tol} mm · ${esc(m.material)} · ${esc(m.magnetisation)}</div></td><td>${esc(m.grade)}</td><td class="mono">${m.pull_kg_est != null ? "≈" + m.pull_kg_est + " kg" : "–"}</td>
      <td style="white-space:nowrap"><button class="small" data-fav="${esc(m.id)}" data-on="${m.favourite ? 0 : 1}" title="Pin as favourite">${m.favourite ? "★" : "☆"}</button> <button class="small primary" data-pick="${esc(m.id)}">Use</button></td></tr>`).join("");
    if (more) $("lBody").insertAdjacentHTML("beforeend", rows); else $("lBody").innerHTML = rows || '<tr><td colspan="4" class="empty">No magnets match.</td></tr>';
    $("lCount").textContent = `${r.total} magnets`; $("lMore").style.display = S.libOffset + 150 < r.total ? "" : "none";
    $("lBody").querySelectorAll("[data-pick]").forEach(b => b.onclick = () => pickMagnet(b.dataset.pick));
    $("lBody").querySelectorAll("[data-fav]").forEach(b => b.onclick = async () => { await call("library.favourite", {id: b.dataset.fav, on: b.dataset.on === "1"}).catch(fail); search(); });
  } catch (e) { fail(e); }
}
$("lMore").onclick = () => search(true);
async function pickMagnet(id) {
  const m = await call("library.get", {id}).catch(fail); if (!m) return;
  m.label = m.name || labelOf(m);
  const pf = S.pickFor; S.pickFor = null;
  if (pf && pf.cav) { showTab("detect"); useHole(pf.cav, id, pf.fit); return; }
  if (pf && pf.cal) { S.calMagnet = m; $("calMag").textContent = m.label; showTab("cal"); return; }
  setMagnet(m); showTab("add"); toast(`${m.label} selected. Click a face in the 3D view.`);
}
function labelOf(m) { const d = m.dims, g = x => +(+x).toFixed(3);
  return {disc: `${g(d.d)}×${g(d.t)} disc`, rod: `${g(d.d)}×${g(d.t)} rod`, block: `${g(d.l)}×${g(d.w)}×${g(d.h)} block`, cube: `${g(d.a)} mm cube`,
    ring: `${g(d.od)}×${g(d.id)}×${g(d.t)} ring`, cs_ring: `${g(d.od)}×${g(d.t)} countersunk ${d.screw || ""}`, cs_block: `${g(d.l)}×${g(d.w)}×${g(d.h)} countersunk block`,
    sphere: `Ø${g(d.d)} sphere`, pot: `Ø${g(d.d)}×${g(d.h)} pot`, arc: `arc R${g(d.ro)}`}[m.shape] || m.id; }

/* ---------------- my magnets ---------------- */
const DIMS = {disc: [["d","Diameter"],["t","Thickness"]], rod: [["d","Diameter"],["t","Length"]], block: [["l","Length"],["w","Width"],["h","Height"]], cube: [["a","Side"]],
  ring: [["od","Outer Ø"],["id","Inner Ø"],["t","Thickness"]], cs_ring: [["od","Outer Ø"],["t","Thickness"],["cs_angle","Countersink °"],["screw","Screw (M3…)"]],
  cs_block: [["l","Length"],["w","Width"],["h","Height"],["cs_angle","Countersink °"],["screw","Screw"]], sphere: [["d","Diameter"]],
  arc: [["ro","Outer R"],["ri","Inner R"],["angle","Angle °"],["h","Height"]], pot: [["d","Diameter"],["h","Height"],["mount","Mount (cs, thread_m4…)"]]};
async function loadMine() {
  try { const r = await call("library.search", {source: "user", limit: 500});
    $("mList").innerHTML = r.items.length ? `<table><thead><tr><th>Magnet</th><th>Grade</th><th></th></tr></thead><tbody>` + r.items.map(m => `<tr><td>${m.favourite ? "★ " : ""}${esc(m.label)}${m.notes ? `<div class="muted" style="font-size:11px">${esc(m.notes)}</div>` : ""}</td><td>${esc(m.grade)}</td>
      <td style="white-space:nowrap"><button class="small" data-mfav="${m.id}" data-on="${m.favourite ? 0 : 1}">${m.favourite ? "★" : "☆"}</button> <button class="small" data-medit="${m.id}">Edit</button> <button class="small" data-mdup="${m.id}">Duplicate</button> <button class="small" data-mdel="${m.id}">Delete</button> <button class="small primary" data-mpick="${m.id}">Use</button></td></tr>`).join("") + "</tbody></table>"
      : '<div class="empty">No magnets of your own yet. Use <b>+ New magnet</b>, or Duplicate one from the Library and change it.</div>';
    const q = s => $("mList").querySelectorAll(s);
    q("[data-medit]").forEach(b => b.onclick = async () => mineForm(await call("library.get", {id: b.dataset.medit})));
    q("[data-mdup]").forEach(b => b.onclick = async () => { await call("mine.duplicate", {id: b.dataset.mdup}).catch(fail); loadMine(); });
    q("[data-mdel]").forEach(b => b.onclick = async () => { if (confirm("Delete this magnet?")) { await call("mine.delete", {id: b.dataset.mdel}).catch(fail); loadMine(); } });
    q("[data-mfav]").forEach(b => b.onclick = async () => { await call("library.favourite", {id: b.dataset.mfav, on: b.dataset.on === "1"}).catch(fail); loadMine(); });
    q("[data-mpick]").forEach(b => b.onclick = () => pickMagnet(b.dataset.mpick));
  } catch (e) { fail(e); }
}
function mineForm(m) {
  m = m || {shape: "disc", dims: {}, tol: 0.05, material: "NdFeB", grade: "N52", coating: "NiCuNi", magnetisation: "axial", tags: []};
  const f = $("mForm");
  const dimInputs = shape => DIMS[shape].map(([k, l]) => `<label>${l} <input data-dim="${k}" ${["screw","mount"].includes(k) ? 'type="text" style="width:90px"' : 'type="number" step="0.1"'} value="${esc(m.dims[k] ?? "")}"></label>`).join(" ");
  f.innerHTML = `<div class="card sel"><h4>${m.id ? "Edit magnet" : "New magnet"}</h4>
    <div class="row"><label>Name <input id="mfName" value="${esc(m.name || "")}" placeholder="optional, e.g. Amazon 6x3 pack"></label></div>
    <div class="row"><label>Shape <select id="mfShape">${Object.keys(DIMS).map(s => `<option value="${s}" ${s === m.shape ? "selected" : ""}>${s.replace("_", " ")}</option>`).join("")}</select></label></div>
    <div class="row" id="mfDims">${dimInputs(m.shape)}</div>
    <div class="row"><label>Tolerance ± <input type="number" id="mfTol" step="0.01" value="${m.tol}"> mm</label>
      <label>Material <select id="mfMat">${["NdFeB","Ferrite","SmCo"].map(x => `<option ${x === m.material ? "selected" : ""}>${x}</option>`).join("")}</select></label>
      <label>Grade <input id="mfGrade" value="${esc(m.grade)}" style="width:70px"></label></div>
    <div class="row"><label>Coating <input id="mfCoat" value="${esc(m.coating)}" style="width:90px"></label>
      <label>Magnetised <select id="mfMag">${["axial","diametric","through_thickness"].map(x => `<option ${x === m.magnetisation ? "selected" : ""}>${x}</option>`).join("")}</select></label>
      <label>Pull ≈ <input type="number" id="mfPull" step="0.1" value="${m.pull_kg_est ?? ""}"> kg (estimate)</label></div>
    <div class="row"><label>Tags <input id="mfTags" value="${esc((m.tags || []).join(", "))}" placeholder="tabletop, fridge"></label><label><input type="checkbox" id="mfFav" ${m.favourite ? "checked" : ""}> ★ favourite</label></div>
    <div class="row"><label class="grow">Notes <input id="mfNotes" class="grow" value="${esc(m.notes || "")}"></label></div>
    <div class="row"><button class="primary" id="mfSave">Save</button><button id="mfCancel">Cancel</button></div></div>`;
  $("mfShape").onchange = () => { m.shape = $("mfShape").value; $("mfDims").innerHTML = dimInputs(m.shape); };
  $("mfCancel").onclick = () => f.innerHTML = "";
  $("mfSave").onclick = async () => {
    const dims = {}; f.querySelectorAll("[data-dim]").forEach(i => dims[i.dataset.dim] = i.type === "number" ? +i.value : i.value);
    const mag = {shape: $("mfShape").value, dims, name: $("mfName").value, tol: +$("mfTol").value, material: $("mfMat").value, grade: $("mfGrade").value, coating: $("mfCoat").value,
      magnetisation: $("mfMag").value, pull_kg_est: $("mfPull").value, tags: $("mfTags").value.split(",").map(s => s.trim()).filter(Boolean), favourite: $("mfFav").checked, notes: $("mfNotes").value};
    try { if (m.id && m.source === "user") await call("mine.update", {id: m.id, magnet: mag}); else await call("mine.add", {magnet: mag}); f.innerHTML = ""; loadMine(); toast("Saved."); } catch (e) { fail(e); }
  };
}
$("mNew").onclick = () => mineForm(null);
$("mImportBtn").onclick = () => $("mFile").click();
$("mFile").onchange = () => { const file = $("mFile").files[0]; if (!file) return; const rd = new FileReader();
  rd.onload = async () => { try { const r = await call("mine.import", {text: rd.result, filename: file.name}); toast(`Imported ${r.added} magnet(s)${r.errors.length ? `; ${r.errors.length} row(s) skipped: ${r.errors.slice(0, 3).join("; ")}` : ""}.`, r.errors.length > 0); loadMine(); } catch (e) { fail(e); } $("mFile").value = ""; };
  rd.readAsText(file); };
async function exportMine(fmt) { try { const r = await call("mine.export", {format: fmt}); download(r.name, r.text); toast(`Saved ${r.name} in MagForge's exports folder.`); call("folder.open", {which: "exports"}); } catch (e) { fail(e); } }
$("mExpJson").onclick = () => exportMine("json"); $("mExpCsv").onclick = () => exportMine("csv");
function download(name, text) { try { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], {type: "text/plain"})); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); } catch (e) {} }

/* ---------------- calibrate ---------------- */
async function loadCal() {
  try { const t = await call("calibrate.table"); const pr = S.printer || await call("printer.get");
    $("calPrinter").innerHTML = `Saved for <b>${esc(pr.printer)}</b> + <b>${esc(pr.filament || pr.filament_type)}</b> (${esc(pr.filament_family)}).`;
    $("calTable").innerHTML = Object.entries(t).map(([fit, v]) => `<tr><td>${fitName(fit)}</td><td class="mono">+${v.round.xy.toFixed(2)}</td><td class="mono">+${v.rect.xy.toFixed(2)}</td><td class="mono">+${v.round.z.toFixed(2)}</td><td class="muted">${esc(v.round.source)}</td></tr>`).join("");
    $("calComp").textContent = pr.xy_hole_compensation ? `Orca's X-Y hole compensation (${pr.xy_hole_compensation} mm) is taken off the pocket size, so it is not counted twice.` : "Orca's X-Y hole compensation is 0.";
  } catch (e) { fail(e); }
}
$("calPick").onclick = () => { S.pickFor = {cal: true}; showTab("lib"); toast("Pick the magnet for the coupon and press Use."); };
$("calMake").onclick = async () => {
  if (!S.calMagnet && S.magnet) { S.calMagnet = S.magnet; $("calMag").textContent = S.magnet.label; }
  if (!S.calMagnet) { toast("Choose a magnet first."); return; }
  try { const r = await run("calibrate.coupon", {magnet_id: S.calMagnet.id, fit: $("calFit").value, count: +$("calCount").value, step: +$("calStep").value}, "Making the coupon…");
    S.coupon = r;
    $("calResult").innerHTML = `<div class="card sel"><h4>Coupon for ${esc(r.magnet)} (${fitName(r.fit)})</h4>
      <div>${`Drag <code>${esc(r.path.split(/[\\/]/).pop())}</code> onto the plate (<a href="#" id="calFolder">open folder</a>).`}</div>
      <table><thead><tr><th>No.</th><th>Clearance per side</th><th></th></tr></thead><tbody>${r.layout.map(l => `<tr><td><b>${l.n}</b></td><td class="mono">${l.clear >= 0 ? "+" : ""}${l.clear.toFixed(3)} mm</td><td><button class="small" data-best="${l.clear}">This one fits best</button></td></tr>`).join("")}</tbody></table>
      <div class="muted" style="font-size:12px">Press-fit: the hole where the magnet goes in with firm thumb pressure. Glue: slides in freely. Sealed: drops in by itself.</div></div>`;
    if ($("calFolder")) $("calFolder").onclick = e => { e.preventDefault(); call("folder.open", {which: "coupons"}); };
    $("calResult").querySelectorAll("[data-best]").forEach(b => b.onclick = async () => { try { await call("calibrate.save", {fit: r.fit, kind: r.kind, clear: +b.dataset.best}); toast("Saved for this printer and filament."); loadCal(); } catch (e) { fail(e); } });
  } catch (e) { fail(e); }
};
$("ovSave").onclick = async () => { const v = {}; if ($("ovRound").value) v.round = +$("ovRound").value; if ($("ovRect").value) v.rect = +$("ovRect").value; if ($("ovZ").value) v.z = +$("ovZ").value;
  try { await call("calibrate.override", {fit: $("ovFit").value, values: v}); loadCal(); toast("Saved."); } catch (e) { fail(e); } };
$("calReset").onclick = async () => { if (confirm("Forget the calibration saved for this printer?")) { await call("calibrate.reset").catch(fail); loadCal(); } };

/* ---------------- BOM ---------------- */
async function loadBom() {
  try { const b = await call("bom.get");
    $("bTable").innerHTML = b.rows.length ? `<table><thead><tr><th>Qty</th><th>Magnet</th><th>Fit</th><th>Polarity</th><th>Pause</th></tr></thead><tbody>${b.rows.map(r => `<tr><td><b>${r.qty}</b></td><td>${esc(r.magnet)} <span class="muted">${esc(r.grade)} ${esc(r.material)}</span><div class="muted" style="font-size:11px">pockets ${esc(r.pockets)} · ${esc(r.objects)}</div></td><td>${fitName(r.fit)}</td><td>${esc(r.polarity || "–")}</td><td>${esc(r.pauses)}</td></tr>`).join("")}</tbody></table><div class="row"><b>Total: ${b.total} magnets</b></div>`
      : '<div class="empty">No pockets yet.</div>';
    if (b.missing.length) $("bTable").insertAdjacentHTML("beforeend", `<div class="warnline">Pocket(s) ${b.missing.join(", ")} are planned but not added in Orca yet. Until you add them they are not cut and get no pause.</div>`);
    const mode = (S.settings.pause_mode || "auto");
    $("bPauses").innerHTML = b.pauses.length ? b.pauses.map(p => `<div class="card"><b>Pause ${p.number}</b> · layer ${p.layer} · before Z ${p.z.toFixed(2)} mm<div>${esc(p.message.replace(/^MagForge pause \d+\/\d+: /, ""))}</div>
      ${p.pending.length ? `<div class="warnline">Waiting for pocket(s) ${p.pending.join(", ")} to be added in Orca.</div>` : ""}
      ${mode === "layer_only" ? `<div class="muted">In Orca's Preview, right-click the + on the layer slider at <b>${p.z.toFixed(2)}</b> → Add pause.</div>` : ""}</div>`).join("") : '<div class="muted">No sealed pockets, so no pauses.</div>';
  } catch (e) { fail(e); }
  loadLastG();
}
$("bRefresh").onclick = loadBom;
async function exportBom(fmt) { try { const r = await call("bom.export", {format: fmt}); download(r.name, r.text); toast(`Saved ${r.name} in MagForge's exports folder.`); call("folder.open", {which: "exports"}); } catch (e) { fail(e); } }
$("bCsv").onclick = () => exportBom("csv"); $("bTxt").onclick = () => exportBom("txt");
function loadSettings() { const s = S.settings; document.querySelectorAll('[name=pmode]').forEach(r => r.checked = r.value === s.pause_mode);
  $("sMsg").checked = s.message; $("sBomC").checked = s.bom_comments; $("sPark").checked = s.park; $("sPx").value = s.park_x; $("sPy").value = s.park_y; $("sHop").value = s.zhop;
  $("sPurge").value = s.purge_mm; $("sRet").value = s.retract_mm; $("sWall").value = s.min_wall; $("sDock").checked = s.dock_panel !== false;
  $("sCover").value = s.cover; $("sScrew").checked = !!s.show_screw_holes; $("sAuto").checked = s.auto_voids !== false;
  $("sInfo").textContent = S.storage ? `MagForge keeps its files in ${S.storage}` : "";
  const on = S.printer ? S.printer.pipeline_on : true;
  $("pipeInfo").innerHTML = on ? '<span class="chip ok">✓ pause step is on for this process preset</span>'
    : '<div class="banner" style="margin:0">The pause step is <b>off</b> for this process preset, so no pauses are added. Turn it on once: Prepare → Process (Global) → Others → Slicing Pipeline Plugin → <b>+ Add plugin</b> → <b>MagForge pauses</b>, then save the process preset.</div>'; }
$("sRestore").onclick = async () => { try { const r = await run("voids.restore", {}, "Looking for voids…");
  S.pockets = (await call("pocket.list")).pockets; renderPockets(); drawMarkers(); toast(`${r.added} automatic pocket(s) brought back.`); } catch (e) { fail(e); } };
function loadLastG() {
  const lg = S.lastG; if (lg && lg.report) { const r = lg.report; $("lastG").innerHTML = `${esc(lg.time)}: ${r.inserted.length} pause(s) added${r.inserted.map(i => `<div>Z ${i.z}: ${esc(i.message)}</div>`).join("")}${r.errors.map(e => `<div class="badline">${esc(e)}</div>`).join("")}${r.skipped.map(e => `<div class="warnline">skipped: ${esc(e.why)}</div>`).join("")}`; } }
$("sSave").onclick = async () => {
  const s = {pause_mode: document.querySelector('[name=pmode]:checked')?.value || "auto", message: $("sMsg").checked, bom_comments: $("sBomC").checked, park: $("sPark").checked,
    park_x: +$("sPx").value, park_y: +$("sPy").value, zhop: +$("sHop").value, purge_mm: +$("sPurge").value, retract_mm: +$("sRet").value, min_wall: +$("sWall").value,
    cover: +$("sCover").value || 1, show_screw_holes: $("sScrew").checked, auto_voids: $("sAuto").checked};
  try { const r = await call("settings.save", {settings: s}); S.settings = r.settings; await call("dock.toggle", {on: $("sDock").checked}).catch(() => {}); toast("Settings saved."); $("oCover").value = r.settings.cover; } catch (e) { fail(e); }
};
async function loadPauseG() {
  try { const r = await call("pauses.presets"); const opts = (r.presets[r.suggested] || []).concat(...Object.entries(r.presets).filter(([k]) => k !== r.suggested).map(([, v]) => v));
    $("pgInfo").innerHTML = `<div>${r.current.trim() ? `Your printer pauses with <code>${esc(r.current.trim())}</code>.` : '<span class="badline">Your printer profile has no pause G-code.</span>'} <span class="muted">(firmware: ${esc(r.flavor)})</span></div>
      <div class="row"><select id="pgSel">${opts.map(([v, d]) => `<option value="${esc(v)}">${esc(d)}</option>`).join("")}</select><input id="pgVal" placeholder="or type it" style="width:110px"><button class="small" id="pgSet">Put in printer preset</button></div>
      <div class="muted" style="font-size:12px">This changes Printer settings → Machine G-code → Pause G-code. Orca marks the preset as changed; save it to keep it.</div>`;
    $("pgSet").onclick = async () => { const v = $("pgVal").value.trim() || $("pgSel").value; if (!confirm(`Set the printer's pause G-code to:\n\n${v}`)) return;
      try { const x = await call("pauses.set_gcode", {value: v}); toast(x.message, !x.ok); S.printer = await call("printer.get"); renderBanners(); loadPauseG(); } catch (e) { fail(e); } };
  } catch (e) { fail(e); }
}

/* ---------------- start ---------------- */
(async function start() {
  setFit("press");
  try { const h = await call("hello"); S.printer = h.printer; S.settings = h.settings; S.storage = h.storage; $("mfVer").textContent = h.version ? "v" + h.version : ""; $("oCover").value = h.settings.cover; S.pockets = h.pockets; S.lastG = h.last_gcode; renderBanners(); renderPockets();
    $("lCount").textContent = `${h.catalogue.count} catalogue magnets, ${h.catalogue.user} of yours`;
    await loadScene();
  } catch (e) { fail(e); $("printerLine").textContent = "Could not reach the plugin. Reopen the tab."; }
})();
</script>
<script>
// ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
// The button in <span id="rlMoreBox">. The page sends only a plugin id; the plugin's Python opens its page.
(function () {
    const LIST = [
        ["56485060-8704-482c-bc19-b7a6ab3368df", "Cloud Uploader for Creality", "Send sliced G-code to Creality Cloud and start the print.", "Envie o G-code fatiado para a Creality Cloud e inicie a impressão."],
        ["58125aac-0db4-4f11-891a-692891cb2708", "Model Browser for Creality Cloud", "Search Creality Cloud and put models on your plate.", "Pesquise na Creality Cloud e coloque modelos na placa."],
        ["52f6c3bb-a15e-40a9-9d78-bc07eaa9778f", "Profile Bridge for Creality Print", "Bring your Creality Print profiles into OrcaSlicer.", "Traga seus perfis do Creality Print para o OrcaSlicer."],
        ["547349b5-7598-40ba-80dc-bc7ed65e0aad", "Local Model Library", "Every 3D model on your PC, one click from the plate.", "Todos os modelos 3D do seu PC, a um clique da placa."],
        ["5e8d3425-234e-488e-8a09-c62d048597db", "Dynamic Flow Temp", "Nozzle temperature that follows your flow.", "Temperatura do bico que acompanha o fluxo."],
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
'''
_mod_assets.EMBEDDED['ui/dock.html'] = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MagForge panel</title>
<style>
:root{--bg:var(--orca-bg,#1f2124);--fg:var(--orca-fg,#e6e6e6);--muted:var(--orca-muted,#9aa0a6);--accent:var(--orca-accent,#009688);
  --border:var(--orca-border,#3a3d42);--font:var(--orca-font,system-ui,"Segoe UI",sans-serif);--ok:#2e9e5b;--warn:#c98a12;--bad:#d0473a}
html,body{margin:0;background:var(--bg);color:var(--fg);font:12px/1.4 var(--font)}
.wrap{padding:8px 10px}
h2{font-size:13px;margin:0 0 6px}h2 span{color:var(--accent)}
h3{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:10px 0 4px}
.item{border:1px solid var(--border);border-radius:6px;padding:5px 7px;margin:4px 0}
.muted{color:var(--muted)}.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}
:root{--okt:#3fbf73;--warnt:#e0a030;--badt:#ef6b5f}:root[data-orca-theme="light"]{--okt:#1e7b45;--warnt:#8a5a00;--badt:#b42318}
.ok{color:var(--okt)}.warn{color:var(--warnt)}.bad{color:var(--badt)}
button{font:inherit;color:inherit;background:none;border:1px solid var(--border);border-radius:5px;padding:2px 8px;cursor:pointer}
label{display:flex;gap:6px;align-items:flex-start}
input{accent-color:var(--accent);margin-top:2px}
.pkrow{display:flex;gap:4px;align-items:baseline}.pkrow .x{margin-left:auto;border:0;padding:0 4px;color:var(--muted)}
.pkrow .x:hover{color:var(--bad)}
</style>
</head>
<body><div class="wrap">
<h2>Mag<span>Forge</span></h2>
<div id="warn"></div>
<h3>Magnets to have ready</h3><div id="bom" class="muted">Open the MagForge tab to plan pockets.</div>
<h3>Pauses</h3><div id="pauses" class="muted">None.</div>
<h3>Pockets in Orca</h3><div id="pk" class="muted">None.</div>
<div style="margin-top:8px"><button id="chk">Check parts again</button></div>
<div class="muted" style="margin-top:8px">Plan and edit pockets in the <b>MagForge</b> tab at the top.</div>
<div id="diag" class="muted" style="margin-top:8px;font-size:11px"></div>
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

const $ = id => document.getElementById(id), esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
let ticks = {};
try { ticks = JSON.parse(localStorage.getItem("mf_ticks") || "{}") || {}; } catch (e) { ticks = {}; }  // storage can be blocked in a panel
function render(s) {
  if (!s || !s.ready) return;
  $("warn").innerHTML = (s.warnings || []).map(w => `<div class="item warn">${esc(w.text)}</div>`).join("");
  const b = s.bom;
  $("bom").innerHTML = b.rows.length ? b.rows.map(r => `<div>${r.qty} × ${esc(r.magnet)} <span class="muted">${esc(r.fit)}${r.polarity ? ", " + esc(r.polarity) : ""}</span></div>`).join("") + `<div><b>${b.total} total</b></div>` : "None yet.";
  $("pauses").innerHTML = b.pauses.length ? b.pauses.map(p => { const k = p.number + "@" + p.z;
    return `<label class="item"><input type="checkbox" data-k="${k}" ${ticks[k] ? "checked" : ""}><span><b>#${p.number}</b> Z ${p.z.toFixed(2)} (layer ${p.layer})<br>${esc(p.message.replace(/^MagForge pause \d+\/\d+: /, ""))}${s.mode === "layer_only" ? '<br><span class="warn">Add this pause on Orca\'s slider.</span>' : ""}</span></label>`; }).join("") : "None.";
  document.querySelectorAll("[data-k]").forEach(c => c.onchange = () => { ticks[c.dataset.k] = c.checked; try { localStorage.setItem("mf_ticks", JSON.stringify(ticks)); } catch (e) {} });
  $("pk").innerHTML = s.pockets.length ? s.pockets.map(p => `<div class="pkrow">#${p.n} ${esc(p.label)}${p.auto ? ' <span class="muted">(auto)</span>' : ""} <span class="${p.status === "ok" ? "ok" : p.status === "missing" ? "muted" : "warn"}">${p.status === "ok" ? "✓" : p.status === "missing" ? "not added" : esc(p.detail)}</span> <button class="x" data-del="${p.n}" title="Delete pocket #${p.n}">✕</button></div>`).join("") : "None.";
  document.querySelectorAll("[data-del]").forEach(b => b.onclick = () => send({type: "delete", n: +b.dataset.del}));
  const lg = s.last_gcode && s.last_gcode.report;
  if (lg && lg.errors && lg.errors.length) $("warn").insertAdjacentHTML("beforeend", lg.errors.map(e => `<div class="item bad">${esc(e)}</div>`).join(""));
}
// window.orca is injected by OrcaSlicer, possibly after this script runs: wait for it, then keep
// asking for the state until it arrives (a post right after the panel opens can be dropped).
let got = false, tries = 0;
function bridge() { return window.orca && typeof window.orca.postMessage === "function" ? window.orca : null; }
function send(o) { const b = bridge(); if (!b) return false; try { b.postMessage(o); return true; } catch (e) { $("diag").textContent = "send failed: " + e; return false; } }
function hook() {
  const b = bridge();
  if (!b) { if (++tries < 100) return setTimeout(hook, 100); $("diag").textContent = "Orca bridge not found."; return; }
  try { b.onMessage(m => { try { if (typeof m === "string") m = JSON.parse(m); if (rlI18nMessage(m)) return; if (m && m.type === "state") { got = true; $("diag").textContent = ""; render(m.state); } } catch (e) { $("diag").textContent = "bad message: " + e; } }); }
  catch (e) { $("diag").textContent = "onMessage failed: " + e; }
  const ask = () => { if (got) return; send({type: "hello"}); setTimeout(ask, 1500); };
  ask();
}
hook();
$("chk").onclick = () => { if (!send({type: "check"})) $("diag").textContent = "Orca bridge not ready."; };
</script>
</body>
</html>
'''
_mod_assets.EMBEDDED['ui/icon.svg'] = r'''<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><rect x="232" y="700" width="560" height="59" rx="28" fill="#19b3a3" opacity="1"/><rect x="246" y="764" width="532" height="59" rx="28" fill="#00796b" opacity="0.85"/><rect x="260" y="828" width="504" height="59" rx="28" fill="#00796b" opacity="0.65"/><path d="M382 210V430A130 130 0 0 0 642 430V210" fill="none" stroke="#ef4444" stroke-width="161"/><path d="M382 210V300M642 210V300" stroke="#e5e7eb" stroke-width="161"/><path d="M382 210V232M642 210V232" stroke="#ffffff" stroke-width="161" opacity="0.6"/></svg>
'''

# ==================================================================================================
# magforge/meshio.py
# ==================================================================================================

def _module_meshio():
    """Small triangle-mesh helpers: STL read/write, merge, transform, weld, normals, volume, ray casts.

    Everything is numpy: vertices are (N, 3) float64, triangles are (M, 3) int64.
    """

    import struct
    from dataclasses import dataclass

    import numpy as np


    @dataclass
    class Mesh:
        V: np.ndarray
        F: np.ndarray

        def __post_init__(self):
            self.V = np.asarray(self.V, dtype=np.float64).reshape(-1, 3)
            self.F = np.asarray(self.F, dtype=np.int64).reshape(-1, 3)

        # ---- basic facts -------------------------------------------------
        @property
        def tris(self) -> np.ndarray:
            """(M, 3, 3) triangle corner coordinates."""
            return self.V[self.F]

        def normals(self) -> np.ndarray:
            t = self.tris
            n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            ln = np.linalg.norm(n, axis=1, keepdims=True)
            ln[ln == 0] = 1.0
            return n / ln

        def areas(self) -> np.ndarray:
            t = self.tris
            return 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)

        def volume(self) -> float:
            t = self.tris
            return float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6.0)

        def bbox(self) -> tuple[np.ndarray, np.ndarray]:
            if len(self.V) == 0:
                z = np.zeros(3)
                return z, z
            return self.V.min(axis=0), self.V.max(axis=0)

        def is_watertight(self) -> bool:
            """Every edge used exactly twice, in opposite directions."""
            e = np.concatenate([self.F[:, [0, 1]], self.F[:, [1, 2]], self.F[:, [2, 0]]])
            fwd = {tuple(x) for x in e.tolist()}
            if len(fwd) != len(e):
                return False
            return all((b, a) in fwd for a, b in fwd)

        # ---- edits ---------------------------------------------------------
        def transformed(self, M: np.ndarray) -> "Mesh":
            M = np.asarray(M, dtype=np.float64)
            V = self.V @ M[:3, :3].T + M[:3, 3]
            F = self.F if np.linalg.det(M[:3, :3]) >= 0 else self.F[:, ::-1]
            return Mesh(V, F.copy())

        def translated(self, d) -> "Mesh":
            return Mesh(self.V + np.asarray(d, dtype=np.float64), self.F.copy())

        def flipped(self) -> "Mesh":
            return Mesh(self.V.copy(), self.F[:, ::-1].copy())

        def welded(self, tol: float = 1e-5) -> "Mesh":
            key = np.round(self.V / tol).astype(np.int64)
            _, idx, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
            inv = inv.reshape(-1)
            F = inv[self.F]
            keep = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0])
            return Mesh(self.V[idx], F[keep])


    def merge(meshes) -> Mesh:
        Vs, Fs, off = [], [], 0
        for m in meshes:
            Vs.append(m.V)
            Fs.append(m.F + off)
            off += len(m.V)
        if not Vs:
            return Mesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
        return Mesh(np.concatenate(Vs), np.concatenate(Fs))


    # ---- STL ----------------------------------------------------------------

    def write_stl(path, mesh: Mesh, name: str = "MagForge") -> None:
        n = mesh.normals().astype(np.float32)
        t = mesh.tris.astype(np.float32)
        rec = np.zeros(len(mesh.F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        rec["n"] = n
        rec["v"] = t
        head = name.encode("ascii", "replace")[:80].ljust(80, b" ")
        with open(path, "wb") as fh:
            fh.write(head)
            fh.write(struct.pack("<I", len(mesh.F)))
            fh.write(rec.tobytes())


    def read_stl(path) -> Mesh:
        with open(path, "rb") as fh:
            data = fh.read()
        if len(data) >= 84:
            count = struct.unpack_from("<I", data, 80)[0]
            if 84 + count * 50 == len(data):
                rec = np.frombuffer(data, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")],
                                    count=count, offset=84)
                V = rec["v"].reshape(-1, 3).astype(np.float64)
                F = np.arange(len(V)).reshape(-1, 3)
                return Mesh(V, F).welded()
        # ASCII
        pts = []
        for line in data.decode("ascii", "replace").splitlines():
            s = line.strip().split()
            if len(s) == 4 and s[0] == "vertex":
                pts.append([float(s[1]), float(s[2]), float(s[3])])
        V = np.array(pts, dtype=np.float64).reshape(-1, 3)
        return Mesh(V, np.arange(len(V)).reshape(-1, 3)).welded()


    # ---- ray casting ---------------------------------------------------------

    def ray_hits(mesh: Mesh, origin, direction, tris: np.ndarray | None = None, eps: float = 1e-9):
        """All hit distances t > eps of one ray against the mesh (Moller-Trumbore, vectorised).

        Returns (t, face_index) sorted by t.
        """
        o = np.asarray(origin, dtype=np.float64)
        d = np.asarray(direction, dtype=np.float64)
        d = d / np.linalg.norm(d)
        T = mesh.tris if tris is None else tris
        if len(T) == 0:
            return np.zeros(0), np.zeros(0, dtype=np.int64)
        v0 = T[:, 0]
        e1 = T[:, 1] - v0
        e2 = T[:, 2] - v0
        p = np.cross(d, e2)
        det = np.einsum("ij,ij->i", e1, p)
        ok = np.abs(det) > 1e-12
        inv = np.zeros_like(det)
        inv[ok] = 1.0 / det[ok]
        s = o - v0
        u = np.einsum("ij,ij->i", s, p) * inv
        q = np.cross(s, e1)
        v = (q @ d) * inv
        t = np.einsum("ij,ij->i", e2, q) * inv
        hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > eps)
        idx = np.nonzero(hit)[0]
        order = np.argsort(t[idx])
        return t[idx][order], idx[order]


    def point_inside(mesh: Mesh, point, direction=(0.5773, 0.5774, 0.5775)) -> bool:
        """Parity test. A slightly skewed ray avoids hitting edges exactly."""
        t, _ = ray_hits(mesh, point, direction)
        if len(t) == 0:
            return False
        # merge duplicate hits on shared edges
        uniq = 1 + int(np.count_nonzero(np.diff(t) > 1e-7))
        return uniq % 2 == 1


    def rotation_between(a, b) -> np.ndarray:
        """3x3 rotation taking unit vector a onto unit vector b."""
        a = np.asarray(a, float) / np.linalg.norm(a)
        b = np.asarray(b, float) / np.linalg.norm(b)
        v = np.cross(a, b)
        c = float(np.dot(a, b))
        if c > 1 - 1e-12:
            return np.eye(3)
        if c < -1 + 1e-12:
            axis = np.cross(a, [1.0, 0, 0])
            if np.linalg.norm(axis) < 1e-6:
                axis = np.cross(a, [0, 1.0, 0])
            axis /= np.linalg.norm(axis)
            return 2 * np.outer(axis, axis) - np.eye(3)
        vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        return np.eye(3) + vx + vx @ vx * (1.0 / (1.0 + c))


    def frame_from_normal(n, spin_deg: float = 0.0) -> np.ndarray:
        """3x3 matrix whose columns are (x, y, z) with z = n. x prefers world X projected on the plane."""
        z = np.asarray(n, float)
        z = z / np.linalg.norm(z)
        ref = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
        x = ref - z * np.dot(ref, z)
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        if spin_deg:
            a = np.radians(spin_deg)
            x, y = np.cos(a) * x + np.sin(a) * y, -np.sin(a) * x + np.cos(a) * y
        return np.column_stack([x, y, z])
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_meshio = _module_meshio()

# ==================================================================================================
# magforge/pocket.py
# ==================================================================================================

def _module_pocket():
    """Pocket solids.

    A pocket is described in its own frame: local z is the face's outward normal, z = 0 is the surface,
    the pocket goes into -z. Every shape is a star-shaped 2D outline (polar r(theta), corners included
    exactly) extruded through a list of rings, so one pocket is always one closed, non-self-overlapping solid.
    That matters: one negative part that overlaps itself can slice wrongly.
    """

    import math
    from dataclasses import dataclass, field

    import numpy as np

    Mesh = _mod_meshio.Mesh

    TAU = 2 * math.pi
    BASE_SAMPLES = 192


    # ---- outlines ---------------------------------------------------------------

    class Outline:
        """A star-shaped outline around the origin: a sum of primitives combined by max (union)
        and adjusted by subtractive ribs."""

        def __init__(self):
            self.parts = []      # (kind, params)
            self.ribs = None     # (count, depth, half_angle)

        # primitives ------------------------------------------------------------
        def circle(self, radius):
            self.parts.append(("circle", (float(radius),)))
            return self

        def rect(self, length, width):
            self.parts.append(("rect", (float(length), float(width))))
            return self

        def hexagon(self, across_flats):
            self.parts.append(("hex", (float(across_flats),)))
            return self

        def strip(self, angle_rad, half_width, length):
            self.parts.append(("strip", (float(angle_rad), float(half_width), float(length))))
            return self

        def disc_at(self, cx, cy, radius):
            self.parts.append(("disc_at", (float(cx), float(cy), float(radius))))
            return self

        def with_ribs(self, count, depth, half_angle_deg=6.0):
            self.ribs = (int(count), float(depth), math.radians(half_angle_deg))
            return self

        # sampling -------------------------------------------------------------
        def angles(self, samples=BASE_SAMPLES) -> np.ndarray:
            th = list(np.linspace(0, TAU, samples, endpoint=False))
            for kind, p in self.parts:
                if kind == "rect":
                    a = math.atan2(p[1], p[0])
                    th += [a, math.pi - a, math.pi + a, TAU - a]
                elif kind == "hex":
                    th += [k * math.pi / 3 for k in range(6)]
                elif kind == "strip":
                    phi, hw, ln = p
                    a = math.atan2(hw, ln)
                    th += [(phi + a) % TAU, (phi - a) % TAU, (phi + math.pi / 2) % TAU, (phi - math.pi / 2) % TAU]
            th = np.unique(np.round(np.mod(th, TAU), 10))
            return th

        def radii(self, th: np.ndarray, grow: float = 0.0) -> np.ndarray:
            r = np.zeros_like(th)
            n = len(th)
            # a polygon through samples on a circle of radius R lies inside the circle;
            # widen by the worst chord sag so the outline is never undersized.
            gaps = np.diff(np.concatenate([th, th[:1] + TAU]))
            sag = 1.0 / np.cos(min(gaps.max(), math.pi / 3) / 2)
            for kind, p in self.parts:
                if kind == "circle":
                    rr = np.full(n, p[0] * sag)
                elif kind == "rect":
                    c = np.abs(np.cos(th))
                    s = np.abs(np.sin(th))
                    with np.errstate(divide="ignore"):
                        rr = np.minimum(np.where(c > 1e-12, p[0] / 2 / c, np.inf),
                                        np.where(s > 1e-12, p[1] / 2 / s, np.inf))
                elif kind == "hex":
                    a = p[0] / 2
                    local = np.mod(th, math.pi / 3) - math.pi / 6
                    rr = a / np.cos(local)
                elif kind == "strip":
                    phi, hw, ln = p
                    t = th - phi
                    c = np.cos(t)
                    s = np.abs(np.sin(t))
                    with np.errstate(divide="ignore"):
                        rr = np.where(c > 1e-9, np.minimum(ln / np.maximum(c, 1e-12), np.where(s > 1e-12, hw / s, np.inf)), 0.0)
                    rr = np.where(np.abs(np.abs(t % TAU - math.pi) - math.pi / 2) < 1e-9, hw, rr)
                elif kind == "disc_at":
                    cx, cy, rad = p
                    rad *= sag
                    dx, dy = np.cos(th), np.sin(th)
                    b = dx * cx + dy * cy
                    disc = b * b - (cx * cx + cy * cy) + rad * rad
                    rr = np.where(disc >= 0, b + np.sqrt(np.maximum(disc, 0)), 0.0)
                else:
                    raise ValueError(kind)
                r = np.maximum(r, rr)
            if self.ribs:
                count, depth, half = self.ribs
                ang = np.mod(th, TAU / count)
                ang = np.minimum(ang, TAU / count - ang)
                bump = np.clip(1 - ang / half, 0, 1) * depth
                r = r - bump
            return r + grow


    # ---- lofting ------------------------------------------------------------------

    def loft(outline: Outline, rings, samples=BASE_SAMPLES) -> Mesh:
        """rings: list of (z, grow) bottom to top. Returns a closed solid (outward normals)."""
        th = outline.angles(samples)
        n = len(th)
        c, s = np.cos(th), np.sin(th)
        V, F = [], []
        for z, grow in rings:
            r = outline.radii(th, grow)
            V.append(np.column_stack([r * c, r * s, np.full(n, z)]))
        V = np.concatenate(V)
        k = len(rings)
        for i in range(k - 1):
            a = i * n
            b = (i + 1) * n
            for j in range(n):
                j2 = (j + 1) % n
                F.append((a + j, a + j2, b + j2))
                F.append((a + j, b + j2, b + j))
        bot = len(V)
        top = bot + 1
        V = np.vstack([V, [0, 0, rings[0][0]], [0, 0, rings[-1][0]]])
        last = (k - 1) * n
        for j in range(n):
            j2 = (j + 1) % n
            F.append((bot, j2, j))
            F.append((top, last + j, last + j2))
        return Mesh(V, np.array(F))


    def box(size, center=(0, 0, 0)) -> Mesh:
        sx, sy, sz = (np.asarray(size, float) / 2)
        cx, cy, cz = center
        v = np.array([[cx + x, cy + y, cz + z] for x in (-sx, sx) for y in (-sy, sy) for z in (-sz, sz)])
        f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
        return Mesh(v, np.array(f))


    def cylinder(d, h, segments=64, z0=0.0) -> Mesh:
        o = Outline().circle(d / 2)
        return loft(o, [(z0, 0.0), (z0 + h, 0.0)], samples=segments)


    # ---- pocket spec ----------------------------------------------------------------

    FITS = ("press", "glue", "sealed", "side_slot")


    @dataclass
    class PocketSpec:
        """What the user asked for. Sizes are the magnet's; clearance is added here."""
        shape: str                 # "round", "rect", "hex"
        size: tuple                # round/hex: (d,), rect: (l, w)
        thickness: float           # magnet height along the pocket axis
        fit: str = "press"
        clear_xy: float = 0.15     # per side
        clear_z: float = 0.15
        cover: float = 1.0         # sealed: material over the magnet
        depth_offset: float = 0.0  # open: extra depth (+) or less (-)
        chamfer: float = 0.0       # open: entry chamfer
        ribs: int = 0              # press-fit crush ribs (round/hex)
        rib_depth: float = 0.15
        glue_channel: bool = False
        vents: bool = False        # rect: corner relief
        spin: float = 0.0          # degrees about the axis
        slot_angle: float = 0.0    # side slot: direction of the mouth in the local XY plane (radians)
        slot_length: float = 0.0   # side slot: centre to the wall + overshoot
        extra: dict = field(default_factory=dict)

        @property
        def cavity_height(self) -> float:
            return self.thickness + self.clear_z

        def footprint(self) -> tuple:
            c = 2 * self.clear_xy
            if self.shape == "rect":
                return (self.size[0] + c, self.size[1] + c)
            return (self.size[0] + c,)


    def outline_for(spec: PocketSpec) -> Outline:
        o = Outline()
        fp = spec.footprint()
        if spec.shape == "round":
            o.circle(fp[0] / 2)
        elif spec.shape == "hex":
            o.hexagon(fp[0])
        elif spec.shape == "rect":
            o.rect(fp[0], fp[1])
            if spec.vents:
                vr = min(0.5, 0.45 * min(fp))
                for sx in (-1, 1):
                    for sy in (-1, 1):
                        o.disc_at(sx * fp[0] / 2, sy * fp[1] / 2, vr)
        else:
            raise ValueError(f"unknown pocket shape {spec.shape!r}")
        if spec.ribs and spec.shape in ("round", "hex") and spec.fit == "press":
            o.with_ribs(spec.ribs, spec.rib_depth + spec.clear_xy)
        if spec.glue_channel:
            half = 0.4
            reach = (max(fp) / 2) + 1.2
            o.strip(math.pi / 4, half, reach)
        if spec.fit == "side_slot":
            half = (fp[1] if spec.shape == "rect" else fp[0]) / 2
            o.strip(spec.slot_angle, half, max(spec.slot_length, max(fp) / 2 + 0.5))
        return o


    def rings_for(spec: PocketSpec, cavity=None):
        """Rings (z, grow) in the local frame. cavity=(z_bottom, z_top) overrides for sealed/slot pockets."""
        if spec.fit in ("sealed", "side_slot"):
            if cavity is None:
                top = -spec.cover
                cavity = (top - spec.cavity_height, top)
            return [(cavity[0], 0.0), (cavity[1], 0.0)]
        depth = spec.cavity_height + spec.depth_offset
        over = 1.0  # reach out of the surface so the cut is clean
        if spec.chamfer > 0:
            ch = min(spec.chamfer, depth * 0.5)
            return [(-depth, 0.0), (-ch, 0.0), (0.0, ch), (over, ch + over)]
        return [(-depth, 0.0), (over, 0.0)]


    def pocket_mesh(spec: PocketSpec, cavity=None, samples=BASE_SAMPLES) -> Mesh:
        """The pocket solid in its local frame (z = outward normal, z = 0 at the surface)."""
        o = outline_for(spec)
        m = loft(o, rings_for(spec, cavity), samples=samples)
        if spec.spin:
            a = math.radians(spec.spin)
            R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
            m = Mesh(m.V @ R.T, m.F)
        return m


    def simple_primitive(spec: PocketSpec, cavity=None):
        """If Orca's own negative Cylinder/Cube can make this pocket, return ("Cylinder"|"Cube", size, local
        centre z). Otherwise None (the pocket needs the STL)."""
        if spec.chamfer > 0 or spec.ribs or spec.glue_channel or spec.vents or spec.fit == "side_slot":
            return None
        if spec.shape == "hex":
            return None
        rings = rings_for(spec, cavity)
        z0, z1 = rings[0][0], rings[-1][0]
        fp = spec.footprint()
        if spec.shape == "round":
            # Orca's cylinder primitive is finely faceted; give the footprint as-is.
            return ("Cylinder", (fp[0], fp[0], z1 - z0), (z0 + z1) / 2)
        return ("Cube", (fp[0], fp[1], z1 - z0), (z0 + z1) / 2)
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_pocket = _module_pocket()

# ==================================================================================================
# magforge/solids.py
# ==================================================================================================

def _module_solids():
    """Closed solids with holes, without booleans. Used for the calibration coupon and the test models.

    A "cell" is a convex outer prism with one star-shaped hole through its top face. The hole may be
    blind (with a floor), through, or the cell may carry a fully enclosed cavity instead.
    """

    import math

    import numpy as np

    Mesh, merge = _mod_meshio.Mesh, _mod_meshio.merge


    def regular_polygon(radius, sides, phase=0.0):
        a = phase + np.arange(sides) * 2 * math.pi / sides
        return np.column_stack([radius * np.cos(a), radius * np.sin(a)])


    def rect_polygon(length, width):
        x, y = length / 2, width / 2
        return np.array([[x, -y], [x, y], [-x, y], [-x, -y]], float)


    def _ray_poly(poly, ang):
        """Distance from the origin along angle ang to a star-shaped polygon."""
        d = np.array([math.cos(ang), math.sin(ang)])
        best = None
        n = len(poly)
        for i in range(n):
            p, q = poly[i], poly[(i + 1) % n]
            e = q - p
            den = d[0] * (-e[1]) - d[1] * (-e[0])
            if abs(den) < 1e-14:
                continue
            t = (p[0] * (-e[1]) - p[1] * (-e[0])) / den
            s = (d[0] * p[1] - d[1] * p[0]) / den
            if t > 1e-12 and -1e-9 <= s <= 1 + 1e-9:
                best = t if best is None else min(best, t)
        return best if best is not None else 0.0


    def _rings(inner, outer):
        angs = np.concatenate([np.arctan2(inner[:, 1], inner[:, 0]), np.arctan2(outer[:, 1], outer[:, 0])])
        angs = np.unique(np.round(np.mod(angs, 2 * math.pi), 10))
        ri = np.array([_ray_poly(inner, a) for a in angs])
        ro = np.array([_ray_poly(outer, a) for a in angs])
        c, s = np.cos(angs), np.sin(angs)
        return np.column_stack([ri * c, ri * s]), np.column_stack([ro * c, ro * s])


    def cell(outer_poly, hole_poly, height, depth, mode="blind", centre=(0.0, 0.0)) -> Mesh:
        """mode: "blind" (hole from the top, `depth` deep), "through", or "enclosed" (cavity of height
        `depth` whose top is 1 x `centre`-free cover below the surface: give depth=(z0, z1))."""
        if mode == "enclosed":
            z0, z1 = depth
            outer = _prism(outer_poly, 0.0, height)
            void = _prism(hole_poly, z0, z1).flipped()
            m = merge([outer, void])
            return m.translated([centre[0], centre[1], 0])
        hi, ho = _rings(hole_poly, outer_poly)
        n = len(hi)
        V, F = [], []

        def add(pts2, z):
            V.append(np.column_stack([pts2, np.full(len(pts2), z)]))
            return sum(len(v) for v in V) - len(pts2)

        o_top = add(ho, height)
        i_top = add(hi, height)
        o_bot = add(ho, 0.0)
        floor_z = height - depth if mode == "blind" else 0.0
        i_bot = add(hi, floor_z)
        for j in range(n):
            k = (j + 1) % n
            # top annulus (normal +z): outer -> inner
            F += [(o_top + j, o_top + k, i_top + k), (o_top + j, i_top + k, i_top + j)]
            # outer wall (normal out)
            F += [(o_bot + j, o_bot + k, o_top + k), (o_bot + j, o_top + k, o_top + j)]
            # hole wall (normal towards the axis)
            F += [(i_top + j, i_top + k, i_bot + k), (i_top + j, i_bot + k, i_bot + j)]
        Vs = np.concatenate(V)
        if mode == "blind":
            cfl = len(Vs)
            cbo = cfl + 1
            Vs = np.vstack([Vs, [0, 0, floor_z], [0, 0, 0]])
            for j in range(n):
                k = (j + 1) % n
                F.append((cfl, i_bot + j, i_bot + k))        # floor faces up (+z, into the hole)
                F.append((cbo, o_bot + k, o_bot + j))        # bottom faces down
        else:
            for j in range(n):
                k = (j + 1) % n
                F += [(o_bot + j, i_bot + k, o_bot + k), (o_bot + j, i_bot + j, i_bot + k)]
        m = Mesh(Vs, np.array(F))
        return m.translated([centre[0], centre[1], 0])


    def _prism(poly, z0, z1) -> Mesh:
        n = len(poly)
        V = np.vstack([np.column_stack([poly, np.full(n, z0)]), np.column_stack([poly, np.full(n, z1)]),
                       [[0, 0, z0], [0, 0, z1]]])
        F = []
        for j in range(n):
            k = (j + 1) % n
            F += [(j, k, n + k), (j, n + k, n + j)]
            F += [(2 * n, k, j), (2 * n + 1, n + j, n + k)]
        m = Mesh(V, np.array(F))
        if m.volume() < 0:
            m = m.flipped()
        return m


    def plain_box(size, centre=(0, 0, 0)) -> Mesh:
        box = _mod_pocket.box
        return box(size, centre)
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_solids = _module_solids()

# ==================================================================================================
# magforge/clearance.py
# ==================================================================================================

def _module_clearance():
    """Fit types, clearance defaults, calibration storage and Orca's hole compensation.

    All clearances are per side, in mm. A round pocket's diameter is magnet + 2 x clear_xy (+ 2 x tolerance).
    """

    import json
    import os
    import threading
    import time
    from dataclasses import dataclass, asdict

    FIT_TYPES = ("press", "glue", "sealed", "side_slot")

    FIT_LABELS = {
        "press": "Press-fit (open recess)",
        "glue": "Glue-in (open recess)",
        "sealed": "Sealed inside (auto pause)",
        "side_slot": "Side slot (slides in, no pause)",
    }

    # Defaults for PLA, per side.
    # A 6.2 mm hole for a 6 mm magnet (0.1 per side) is the classic press-fit; these are tuned around that.
    DEFAULTS = {
        "press":     {"round": 0.08, "rect": 0.06, "z": 0.10},
        "glue":      {"round": 0.18, "rect": 0.15, "z": 0.15},
        "sealed":    {"round": 0.12, "rect": 0.10, "z": 0.20},
        "side_slot": {"round": 0.18, "rect": 0.15, "z": 0.20},
    }

    # Filament families shrink and ooze differently: added per side.
    FILAMENT_ADJUST = {
        "PLA": 0.0, "PLA+": 0.0, "PETG": 0.05, "PCTG": 0.05, "ABS": 0.03, "ASA": 0.03,
        "TPU": 0.10, "PA": 0.05, "PC": 0.04, "HIPS": 0.03,
    }

    # Window either side of the target clearance for the "snug" verdict, per fit.
    SNUG_WINDOW = {"press": (-0.07, 0.08), "glue": (-0.10, 0.12), "sealed": (-0.07, 0.15), "side_slot": (-0.07, 0.15)}
    LOOSE_LIMIT = 0.6


    def family(filament_type: str | None) -> str:
        t = (filament_type or "PLA").upper().strip()
        for key in sorted(FILAMENT_ADJUST, key=len, reverse=True):
            if t.startswith(key):
                return key
        return t


    @dataclass
    class Clearance:
        xy: float        # per side
        z: float
        source: str      # "calibrated", "calibrated (type)", "override", "default"

        def to_dict(self):
            return asdict(self)


    class ClearanceStore:
        """calibration.json:
        {"printers": {"<printer>": {"override": {fit: {round, rect, z}},
                                    "filaments": {"<filament preset>": {fit: {...}}},
                                    "types": {"PETG": {fit: {...}}}}},
         "history": [...]}"""

        def __init__(self, path):
            self.path = path
            self._lock = threading.Lock()
            self.data = {"printers": {}, "history": []}
            self.load()

        def load(self):
            try:
                with open(self.path, encoding="utf-8") as fh:
                    d = json.load(fh)
                if isinstance(d, dict):
                    d.setdefault("printers", {})
                    d.setdefault("history", [])
                    self.data = d
            except (OSError, ValueError):
                pass

        def save(self):
            with self._lock:
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(self.data, fh, indent=1)
                os.replace(tmp, self.path)

        def lookup(self, printer: str, filament: str, filament_type: str, fit: str, kind: str) -> Clearance:
            """kind: "round" or "rect"."""
            kind = "rect" if kind == "rect" else "round"
            p = self.data["printers"].get(printer or "", {})
            fam = family(filament_type)
            for src, table in (("calibrated", p.get("filaments", {}).get(filament or "", {})),
                               ("calibrated (type)", p.get("types", {}).get(fam, {})),
                               ("override", p.get("override", {}))):
                entry = table.get(fit)
                if entry and kind in entry:
                    return Clearance(float(entry[kind]), float(entry.get("z", DEFAULTS[fit]["z"])), src)
            d = DEFAULTS.get(fit, DEFAULTS["press"])
            adj = FILAMENT_ADJUST.get(fam, 0.03)
            return Clearance(round(d[kind] + adj, 3), d["z"], "default")

        def set_calibrated(self, printer, filament, filament_type, fit, kind, xy, z=None):
            kind = "rect" if kind == "rect" else "round"
            p = self.data["printers"].setdefault(printer or "", {})
            for table in (p.setdefault("filaments", {}).setdefault(filament or "", {}),
                          p.setdefault("types", {}).setdefault(family(filament_type), {})):
                e = table.setdefault(fit, {})
                e[kind] = round(float(xy), 3)
                if z is not None:
                    e["z"] = round(float(z), 3)
            self.data["history"].append({"t": time.strftime("%Y-%m-%d %H:%M"), "printer": printer, "filament": filament,
                                         "fit": fit, "kind": kind, "xy": xy, "z": z})
            self.data["history"] = self.data["history"][-200:]
            self.save()

        def set_override(self, printer, fit, values: dict):
            p = self.data["printers"].setdefault(printer or "", {})
            p.setdefault("override", {})[fit] = {k: float(v) for k, v in values.items() if k in ("round", "rect", "z")}
            self.save()

        def clear_printer(self, printer):
            self.data["printers"].pop(printer or "", None)
            self.save()


    def modelled_clearance(wanted_xy: float, xy_hole_compensation: float | None) -> float:
        """Orca grows every hole in the sliced layer by xy_hole_compensation (per side). A pocket's
        negative part becomes such a hole, so model it smaller by that amount to avoid counting it twice."""
        return round(wanted_xy - float(xy_hole_compensation or 0.0), 4)


    def coupon_steps(target: float, count: int = 9, step: float = 0.05) -> list[float]:
        """Clearances for a calibration coupon, centred on the current target."""
        start = target - step * (count // 2)
        return [round(start + i * step, 3) for i in range(count)]
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_clearance = _module_clearance()

# ==================================================================================================
# magforge/layers.py
# ==================================================================================================

def _module_layers():
    """Layer grid, sealed-cavity snapping and the pause rule.

    Orca prints layer k (1-based) with its top at first + (k-1) * h and slices it at the middle of the
    layer. A cavity whose top is T is still open in a layer if that layer's slice plane is below T, so the
    first layer that covers the magnet is the first one whose middle is above T. The pause goes right
    before that layer.
    """

    import math
    from dataclasses import dataclass

    EPS = 1e-6


    @dataclass
    class Grid:
        first: float = 0.2     # initial layer height
        h: float = 0.2         # layer height
        z_offset: float = 0.0  # raft or z offset added under the object (0 when none)

        def top(self, k: int) -> float:
            """Top of layer k (1-based)."""
            return self.z_offset + self.first + (k - 1) * self.h

        def index_at_or_below(self, z: float) -> int:
            return max(0, math.floor((z - self.z_offset - self.first) / self.h + EPS) + 1)

        def snap_down(self, z: float) -> float:
            k = self.index_at_or_below(z)
            return self.z_offset if k <= 0 else self.top(k)

        def snap_up(self, z: float) -> float:
            k = math.ceil((z - self.z_offset - self.first) / self.h - EPS) + 1
            return self.top(max(1, k))


    @dataclass
    class Cavity:
        bottom: float
        top: float
        cover: float      # actual material over (or under) the magnet after snapping
        warnings: list


    def sealed_cavity(grid: Grid, surface_z: float, faces_up: bool, height: float, cover: float) -> Cavity:
        """Cavity in world Z for a magnet sealed under a top face (faces_up) or over a bottom face.

        Ends are snapped to layer tops so the cover is never thinner than asked and the cavity is never
        shorter than the magnet."""
        warnings = []
        if faces_up:
            top = grid.snap_down(surface_z - cover)
            bottom = grid.snap_down(top - height)
            if top - bottom < height - EPS:
                bottom = grid.snap_down(bottom - grid.h)
            real_cover = surface_z - top
        else:
            bottom = grid.snap_up(surface_z + cover)
            top = grid.snap_up(bottom + height)
            real_cover = bottom - surface_z
        if real_cover < 2 * grid.h - EPS:
            warnings.append("thin_cover")
        if bottom < grid.top(1) - EPS:
            warnings.append("no_floor")
        return Cavity(round(bottom, 5), round(top, 5), round(real_cover, 4), warnings)


    def pause_layer_z(cavity_top: float, layer_tops: list[float] | None = None, grid: Grid | None = None) -> float | None:
        """Z (layer top) of the first layer that covers the cavity, i.e. where the pause goes.

        With real layer tops from G-code (any heights, variable layers too), it is the first layer whose
        slice plane (middle) is above the cavity top. With only a grid, it is cavity top + one layer."""
        if layer_tops:
            prev = 0.0
            for z in layer_tops:
                mid = (prev + z) / 2
                if mid > cavity_top + EPS:
                    return z
                prev = z
            return None
        if grid is None:
            grid = Grid()
        n = grid.index_at_or_below(cavity_top) + 3
        tops = [grid.z_offset] + [grid.top(k) for k in range(1, n + 1)]
        for a, b in zip(tops, tops[1:]):
            if (a + b) / 2 > cavity_top + EPS:
                return round(b, 5)
        return None


    def group_pauses(items: list[dict], key="pause_z", tol=1e-4) -> list[dict]:
        """Group items that pause on the same layer. Returns [{"z": z, "items": [...]}] sorted by z."""
        out = []
        for it in sorted(items, key=lambda x: x[key]):
            if out and abs(out[-1]["z"] - it[key]) < tol:
                out[-1]["items"].append(it)
            else:
                out.append({"z": it[key], "items": [it]})
        return out
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_layers = _module_layers()

# ==================================================================================================
# magforge/match.py
# ==================================================================================================

def _module_match():
    """Rank library magnets against a detected cavity, with the printer's clearance."""

    SNUG_WINDOW, LOOSE_LIMIT = _mod_clearance.SNUG_WINDOW, _mod_clearance.LOOSE_LIMIT

    ROUND_SHAPES = ("disc", "rod", "ring", "cs_ring", "pot", "sphere")
    RECT_SHAPES = ("block", "cube", "cs_block", "arc")


    def magnet_footprint(m: dict):
        """(kind, sizes, height): kind "round" -> sizes (d,), "rect" -> (l, w)."""
        s, d = m["shape"], m["dims"]
        if s in ("disc", "rod"):
            return "round", (d["d"],), d["t"]
        if s == "ring":
            return "round", (d["od"],), d["t"]
        if s == "cs_ring":
            return "round", (d["od"],), d["t"]
        if s == "pot":
            return "round", (d["d"],), d["h"]
        if s == "sphere":
            return "round", (d["d"],), d["d"]
        if s == "cube":
            return "rect", (d["a"], d["a"]), d["a"]
        if s in ("block", "cs_block"):
            return "rect", (max(d["l"], d["w"]), min(d["l"], d["w"])), d["h"]
        if s == "arc":
            import math
            ro, ri, ang = d["ro"], d["ri"], math.radians(d["angle"])
            chord = 2 * ro * math.sin(min(ang, math.pi) / 2)
            sag = ro - ri * math.cos(min(ang, math.pi) / 2)
            return "rect", (max(chord, sag), min(chord, sag)), d["h"]
        raise ValueError(s)


    def magnet_label(m: dict) -> str:
        s, d = m["shape"], m["dims"]
        f = lambda x: f"{x:g}"
        if s in ("disc", "rod"):
            return f"{f(d['d'])}×{f(d['t'])} {s}"
        if s == "ring":
            return f"{f(d['od'])}×{f(d['id'])}×{f(d['t'])} ring"
        if s == "cs_ring":
            return f"{f(d['od'])}×{f(d['t'])} countersunk {d.get('screw', '')}".strip()
        if s == "cs_block":
            return f"{f(d['l'])}×{f(d['w'])}×{f(d['h'])} countersunk block {d.get('screw', '')}".strip()
        if s == "block":
            return f"{f(d['l'])}×{f(d['w'])}×{f(d['h'])} block"
        if s == "cube":
            return f"{f(d['a'])} mm cube"
        if s == "sphere":
            return f"Ø{f(d['d'])} sphere"
        if s == "pot":
            return f"Ø{f(d['d'])}×{f(d['h'])} pot ({d.get('mount', '')})"
        if s == "arc":
            return f"arc R{f(d['ro'])}/{f(d['ri'])} {f(d['angle'])}° ×{f(d['h'])}"
        return m.get("id", "?")


    def fit_for_cavity(cav: dict) -> str:
        return "sealed" if cav["ends"] == "enclosed" else "press"


    def match(cav: dict, magnets: list[dict], clearance_for, hole_comp: float = 0.0, fit: str | None = None,
              limit: int = 8) -> dict:
        """clearance_for(fit, kind) -> Clearance. Returns {"fit": fit, "snug": [...], "loose": [...], "tight": [...]}.

        Each result: {"magnet": m, "clear": per-side mm (as printed), "spare_depth": mm, "verdict": ..., "note": ...}."""
        fit = fit or fit_for_cavity(cav)
        kind = cav["kind"]
        lo_w, hi_w = SNUG_WINDOW.get(fit, (-0.05, 0.1))
        out = {"fit": fit, "snug": [], "loose": [], "tight": []}
        for m in magnets:
            try:
                mk, sizes, height = magnet_footprint(m)
            except (KeyError, ValueError):
                continue
            tol = float(m.get("tol", 0.05) or 0.0) / 2  # half the band: typical, not worst case
            c = None
            slack = None
            note = ""
            if kind == "sphere" and m.get("shape") != "sphere":
                continue  # a round void only takes a sphere
            if kind in ("round", "sphere"):
                if mk == "round":
                    c = (cav["d_usable"] - sizes[0] - tol) / 2
                    if kind == "sphere" and m["shape"] != "sphere":
                        continue
                else:
                    import math
                    diag = math.hypot(*sizes)
                    c = (cav["d_usable"] - diag - tol) / 2
                    note = "block in a round hole (touches at the corners)"
            elif kind == "hex":
                if mk != "round":
                    continue
                c = (cav["d_usable"] - sizes[0] - tol) / 2
            elif kind in ("rect", "irregular", "void"):
                L, W = cav.get("length", 0), cav.get("width", 0)
                if mk == "rect":
                    c = min(L - sizes[0], W - sizes[1]) / 2 - tol / 2
                    slack = max(L - sizes[0], W - sizes[1]) / 2 - tol / 2  # the looser direction
                else:
                    c = (min(L, W) - sizes[0] - tol) / 2
                    note = "round magnet in a rectangular hole: it can move"
            if c is None:
                continue
            c_print = c + float(hole_comp or 0.0)
            if c_print > LOOSE_LIMIT or c_print < -0.4:
                continue
            if cav["ends"] != "through" and height > cav["depth"] * 1.6 + 0.5:
                continue  # far too tall for this hole
            spare = None
            if cav["ends"] != "through":
                spare = cav["depth"] - height - tol
            target = clearance_for(fit, "rect" if kind in ("rect", "irregular", "void") else "round").xy
            odd_shape = bool(note)  # block in a round hole, or a disc in a rectangle
            if c_print < target + lo_w or (spare is not None and spare < -0.05 and cav["ends"] == "enclosed"):
                verdict = "tight"
            elif c_print <= target + hi_w and not odd_shape:
                verdict = "snug"
            else:
                verdict = "loose"
            if spare is not None and spare < -0.05 and cav["ends"] != "enclosed":
                note = (note + "; " if note else "") + f"sticks out {abs(spare):.2f} mm"
            if cav["ends"] == "through":
                note = (note + "; " if note else "") + "through hole: needs glue or a stop"
            score = abs(c_print - target) + (0.5 if spare is not None and spare < -0.05 else 0) + (0.3 if odd_shape else 0)
            if spare is not None and spare >= -0.05:
                score += 0.04 * spare  # prefer a magnet that fills the depth
            if slack is not None and slack > c + 0.05:
                score += 0.5 * (slack - c)  # a small block in a long pocket rattles along it
                if slack > LOOSE_LIMIT and verdict == "snug":
                    verdict = "loose"
            if cav["ends"] == "through":
                score += 0.04 * abs(cav["depth"] - height)  # prefer a magnet as thick as the part
            score -= 0.02 if "popular" in m.get("tags", ()) else 0
            score -= 0.03 if m.get("favourite") else 0
            if m.get("shape") in ("rod",) and kind == "round" and cav["depth"] < height:
                score += 0.2
            out[verdict].append({"magnet": m, "label": magnet_label(m), "clear": round(c_print, 3),
                                 "target": round(target, 3),
                                 "spare_depth": None if spare is None else round(spare, 3),
                                 "verdict": verdict, "note": note, "score": round(score, 4)})
        for k in ("snug", "loose", "tight"):
            out[k].sort(key=lambda r: r["score"])
            if k == "tight":
                # closest to going in first; a magnet that is too tall goes last
                out[k] = sorted(out[k], key=lambda r: ((r["spare_depth"] or 0) < -0.05, r["target"] - r["clear"]))
            out[k] = out[k][:limit]
        return out
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_match = _module_match()

# ==================================================================================================
# magforge/library.py
# ==================================================================================================

def _module_library():
    """Magnet library: the generated catalogue plus the user's own magnets (My Magnets)."""

    import csv
    import io
    import json
    import os
    import re
    import threading
    import time
    import uuid

    assets = _mod_assets
    magnet_footprint, magnet_label = _mod_match.magnet_footprint, _mod_match.magnet_label

    SHAPES = {
        "disc": ("d", "t"),
        "rod": ("d", "t"),
        "block": ("l", "w", "h"),
        "cube": ("a",),
        "ring": ("od", "id", "t"),
        "cs_ring": ("od", "t", "cs_angle", "screw"),
        "cs_block": ("l", "w", "h", "cs_angle", "screw"),
        "sphere": ("d",),
        "arc": ("ro", "ri", "angle", "h"),
        "pot": ("d", "h", "mount"),
    }
    TEXT_DIMS = {"screw", "mount"}
    SHAPE_ORDER = {"disc": 0, "block": 1, "ring": 2, "cs_ring": 3, "cube": 4, "rod": 5, "sphere": 6, "cs_block": 7,
                   "pot": 8, "arc": 9}
    SHAPE_LABELS = {
        "disc": "Disc", "rod": "Rod", "block": "Block", "cube": "Cube", "ring": "Ring",
        "cs_ring": "Countersunk ring", "cs_block": "Countersunk block", "sphere": "Sphere",
        "arc": "Arc / segment", "pot": "Pot / cup",
    }
    MATERIALS = ("NdFeB", "Ferrite", "SmCo")
    MAGNETISATION = ("axial", "diametric", "through_thickness")
    CSV_FIELDS = ["id", "name", "shape", "d", "t", "l", "w", "h", "a", "od", "id_mm", "cs_angle", "screw", "ro", "ri",
                  "angle", "mount", "tol", "material", "grade", "coating", "magnetisation", "pull_kg_est", "tags",
                  "favourite", "notes"]


    class ValidationError(ValueError):
        pass


    def _num(v, name):
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise ValidationError(f"{name} must be a number")
        if not (0 < x <= 500):
            raise ValidationError(f"{name} must be between 0 and 500 mm")
        return round(x, 4)


    def validate(m: dict, user: bool = True) -> dict:
        """Clean one magnet entry; raises ValidationError with a plain message."""
        if not isinstance(m, dict):
            raise ValidationError("not an object")
        shape = str(m.get("shape", "")).strip().lower()
        if shape not in SHAPES:
            raise ValidationError(f"unknown shape {shape!r}")
        dims_in = m.get("dims") or {}
        dims = {}
        for k in SHAPES[shape]:
            v = dims_in.get(k, m.get("id_mm") if k == "id" else m.get(k))
            if k in TEXT_DIMS:
                dims[k] = str(v or "").strip()[:20]
            elif k == "cs_angle":
                dims[k] = float(v or 90)
            elif k == "angle":
                a = float(v or 0)
                if not 1 <= a <= 360:
                    raise ValidationError("arc angle must be 1-360°")
                dims[k] = a
            else:
                dims[k] = _num(v, k)
        if shape == "ring" and dims["id"] >= dims["od"]:
            raise ValidationError("ring inner diameter must be smaller than the outer")
        if shape == "arc" and dims["ri"] >= dims["ro"]:
            raise ValidationError("arc inner radius must be smaller than the outer")
        if shape == "disc" and dims["t"] > dims["d"]:
            shape = "rod"
        out = {
            "id": str(m.get("id") or "")[:60],
            "shape": shape,
            "dims": dims,
            "tol": max(0.0, min(1.0, float(m.get("tol", 0.05) or 0.0))),
            "material": m.get("material") if m.get("material") in MATERIALS else "NdFeB",
            "grade": str(m.get("grade") or ("N52" if m.get("material", "NdFeB") == "NdFeB" else "Y30"))[:12],
            "coating": str(m.get("coating") or "NiCuNi")[:20],
            "magnetisation": m.get("magnetisation") if m.get("magnetisation") in MAGNETISATION else "axial",
            "tags": [str(t).strip().lower()[:24] for t in (m.get("tags") or []) if str(t).strip()][:12],
            "name": str(m.get("name") or "")[:80],
            "notes": str(m.get("notes") or "")[:300],
            "favourite": bool(m.get("favourite")),
        }
        if m.get("pull_kg_est") not in (None, ""):
            try:
                out["pull_kg_est"] = round(max(0.0, float(m["pull_kg_est"])), 3)
                out["pull_is_estimate"] = True
            except (TypeError, ValueError):
                pass
        if m.get("grades"):
            out["grades"] = list(m["grades"])[:12]
        out["source"] = "user" if user else "catalogue"
        if user and not out["id"].startswith("u-"):
            out["id"] = "u-" + uuid.uuid4().hex[:10]
        magnet_footprint(out)  # final shape check
        return out


    def text_key(m: dict) -> str:
        d = m["dims"]
        nums = "x".join(f"{d[k]:g}" for k in SHAPES[m["shape"]] if k in d and not isinstance(d[k], str)
                        and k not in ("cs_angle", "angle"))
        return " ".join([nums, m["shape"], SHAPE_LABELS[m["shape"]].lower(), m.get("grade", ""), m.get("material", ""),
                         m.get("name", ""), " ".join(m.get("tags", [])), m.get("dims", {}).get("screw", "")]).lower()


    def main_size(m: dict) -> float:
        _, sizes, _ = magnet_footprint(m)
        return sizes[0]


    class Library:
        def __init__(self, storage_dir: str | None):
            cat = json.loads(assets.text("data/magnets.json"))
            self.catalogue_version = cat.get("version", "?")
            self.catalogue = cat["magnets"]
            for m in self.catalogue:
                m["source"] = "catalogue"
            self.path = os.path.join(storage_dir, "my_magnets.json") if storage_dir else None
            self._lock = threading.Lock()
            self.user: list[dict] = []
            self.pins: set[str] = set()   # catalogue favourites
            self.load_user()

        # ---- persistence -------------------------------------------------
        def load_user(self):
            if not self.path or not os.path.exists(self.path):
                return
            try:
                with open(self.path, encoding="utf-8") as fh:
                    d = json.load(fh)
                self.user = [validate(m) for m in d.get("magnets", []) if isinstance(m, dict)]
                self.pins = set(d.get("pinned_catalogue", []))
            except (OSError, ValueError):
                # keep a copy of an unreadable file rather than losing it
                try:
                    os.replace(self.path, self.path + f".broken-{int(time.time())}")
                except OSError:
                    pass

        def save_user(self):
            if not self.path:
                return
            with self._lock:
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({"format": "magforge-my-magnets/1", "magnets": self.user,
                               "pinned_catalogue": sorted(self.pins)}, fh, indent=1)
                os.replace(tmp, self.path)

        # ---- queries -------------------------------------------------------
        def all(self) -> list[dict]:
            out = []
            for m in self.user:
                out.append(m)
            for m in self.catalogue:
                if m["id"] in self.pins:
                    m = dict(m, favourite=True)
                out.append(m)
            return out

        def get(self, mid: str) -> dict | None:
            for m in self.user:
                if m["id"] == mid:
                    return m
            for m in self.catalogue:
                if m["id"] == mid:
                    return dict(m, favourite=m["id"] in self.pins)
            return None

        def search(self, text="", shapes=None, size_min=None, size_max=None, grade=None, material=None, tag=None,
                   source=None, favourites_only=False, offset=0, limit=200) -> dict:
            terms = [t for t in re.split(r"\s+", (text or "").lower().replace("×", "x").replace("*", "x")) if t]
            res = []
            for m in self.all():
                if shapes and m["shape"] not in shapes:
                    continue
                if source and m.get("source") != source:
                    continue
                if favourites_only and not m.get("favourite"):
                    continue
                if grade and m.get("grade", "").upper() != grade.upper() and grade.upper() not in [g.upper() for g in m.get("grades", [])]:
                    continue
                if material and m.get("material") != material:
                    continue
                if tag and tag not in m.get("tags", []):
                    continue
                ms = main_size(m)
                if size_min not in (None, "") and ms < float(size_min):
                    continue
                if size_max not in (None, "") and ms > float(size_max):
                    continue
                if terms:
                    key = text_key(m)
                    if not all(t in key for t in terms):
                        continue
                res.append(m)
            res.sort(key=lambda m: (not m.get("favourite"), m.get("source") != "user", "popular" not in m.get("tags", []),
                                    SHAPE_ORDER.get(m["shape"], 99), main_size(m), magnet_footprint(m)[2]))
            total = len(res)
            page = [dict(m, label=(f"{m['name']} ({magnet_label(m)})" if m.get("name") else magnet_label(m)))
                    for m in res[offset:offset + limit]]
            return {"total": total, "items": page}

        # ---- edits ---------------------------------------------------------
        def add(self, m: dict) -> dict:
            m = dict(m)
            m["id"] = ""
            v = validate(m)
            self.user.append(v)
            self.save_user()
            return v

        def update(self, mid: str, m: dict) -> dict:
            for i, old in enumerate(self.user):
                if old["id"] == mid:
                    m = dict(m, id=mid)
                    v = validate(m)
                    v["id"] = mid
                    self.user[i] = v
                    self.save_user()
                    return v
            raise ValidationError("only your own magnets can be edited; duplicate a catalogue magnet first")

        def duplicate(self, mid: str) -> dict:
            src = self.get(mid)
            if not src:
                raise ValidationError("magnet not found")
            copy = dict(src, id="", name=(src.get("name") or magnet_label(src)) + " (copy)", favourite=False)
            copy["tags"] = [t for t in src.get("tags", []) if t != "popular"]
            return self.add(copy)

        def delete(self, mid: str):
            before = len(self.user)
            self.user = [m for m in self.user if m["id"] != mid]
            if len(self.user) == before:
                raise ValidationError("only your own magnets can be deleted")
            self.save_user()

        def set_favourite(self, mid: str, on: bool):
            for m in self.user:
                if m["id"] == mid:
                    m["favourite"] = bool(on)
                    self.save_user()
                    return
            if any(m["id"] == mid for m in self.catalogue):
                (self.pins.add if on else self.pins.discard)(mid)
                self.save_user()
                return
            raise ValidationError("magnet not found")

        # ---- import / export -----------------------------------------------
        def export_json(self) -> str:
            return json.dumps({"format": "magforge-my-magnets/1", "magnets": self.user}, indent=1)

        def export_csv(self) -> str:
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
            w.writeheader()
            for m in self.user:
                row = {k: "" for k in CSV_FIELDS}
                row.update({k: m.get(k, "") for k in ("id", "name", "shape", "tol", "material", "grade", "coating",
                                                        "magnetisation", "notes")})
                for k, v in m["dims"].items():
                    row["id_mm" if k == "id" else k] = v
                row["pull_kg_est"] = m.get("pull_kg_est", "")
                row["tags"] = ";".join(m.get("tags", []))
                row["favourite"] = "yes" if m.get("favourite") else ""
                w.writerow(row)
            return buf.getvalue()

        def import_text(self, text: str, filename: str = "") -> dict:
            """JSON or CSV. Returns {"added": n, "errors": ["row 3: ...", ...]}. Never replaces existing magnets."""
            rows = []
            t = text.lstrip("﻿").strip()
            if filename.lower().endswith(".json") or t.startswith("{") or t.startswith("["):
                d = json.loads(t)
                rows = d.get("magnets", []) if isinstance(d, dict) else d
            else:
                for r in csv.DictReader(io.StringIO(t)):
                    r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
                    r["tags"] = [x for x in re.split(r"[;,]", r.get("tags", "")) if x]
                    r["favourite"] = r.get("favourite", "").lower() in ("1", "yes", "true", "y")
                    rows.append({k: v for k, v in r.items() if v not in ("", None)})
            added, errors = 0, []
            for i, r in enumerate(rows, start=1):
                try:
                    v = validate(dict(r, id=""))
                    self.user.append(v)
                    added += 1
                except (ValidationError, ValueError, KeyError, TypeError) as exc:
                    errors.append(f"row {i}: {exc}")
            if added:
                self.save_user()
            return {"added": added, "errors": errors[:50]}
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_library = _module_library()

# ==================================================================================================
# magforge/detect.py
# ==================================================================================================

def _module_detect():
    """Find magnet cavities in a mesh.

    Steps
    1. weld, then split the mesh into flat facets (adjacent triangles within PLANAR_DEG);
    2. link neighbouring facets across shared edges; a prism wall (round, hex or rect hole, at any angle)
       is a ring of facets linked across edges that are all parallel to one axis;
    3. fit each ring: circle (with the low-poly inscribed correction), rectangle or hexagon;
       keep only rings whose normals point towards the axis (a hole, not a peg);
    4. cast rays along the axis from inside the hole to see which ends are closed:
       blind (one), through (none) or enclosed (both, a sealed void);
    5. separate inward-facing shells (voids) that have no prism walls are fitted as spheres.

    Units are the mesh's (mm). Works in any frame; callers pass object or world coordinates.
    """

    import math
    from collections import defaultdict

    import numpy as np

    Mesh, ray_hits = _mod_meshio.Mesh, _mod_meshio.ray_hits

    PLANAR_DEG = 0.35
    MAX_WALL_DIHEDRAL_DEG = 91.0
    AXIS_PARALLEL_COS = math.cos(math.radians(2.0))
    MIN_D, MAX_D = 0.8, 80.0


    # ---- small numeric tools ------------------------------------------------------------

    def components(n: int, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        """Connected-component labels for n nodes joined by edges (a[i], b[i]). Vectorised."""
        lab = np.arange(n)
        if len(a) == 0:
            return lab
        while True:
            la, lb = lab[a], lab[b]
            m = np.minimum(la, lb)
            new = lab.copy()
            np.minimum.at(new, la, m)
            np.minimum.at(new, lb, m)
            new = new[new]
            new = new[new]
            if np.array_equal(new, lab):
                break
            lab = new
        # compress to 0..k-1
        _, inv = np.unique(lab, return_inverse=True)
        return inv.reshape(-1)


    def fit_circle(pts: np.ndarray):
        """Kasa algebraic fit, refined with Gauss-Newton on geometric distance. pts (N, 2).
        Returns (cx, cy, r, rms)."""
        x, y = pts[:, 0], pts[:, 1]
        A = np.column_stack([x, y, np.ones_like(x)])
        sol, *_ = np.linalg.lstsq(A, x * x + y * y, rcond=None)
        cx, cy = sol[0] / 2, sol[1] / 2
        r = math.sqrt(max(sol[2] + cx * cx + cy * cy, 1e-12))
        for _ in range(10):
            dx, dy = x - cx, y - cy
            d = np.sqrt(dx * dx + dy * dy)
            d[d == 0] = 1e-12
            res = d - r
            J = np.column_stack([-dx / d, -dy / d, -np.ones_like(d)])
            step, *_ = np.linalg.lstsq(J, -res, rcond=None)
            cx, cy, r = cx + step[0], cy + step[1], r + step[2]
            if np.abs(step).max() < 1e-9:
                break
        d = np.hypot(x - cx, y - cy)
        rms = float(np.sqrt(np.mean((d - r) ** 2)))
        return float(cx), float(cy), float(abs(r)), rms


    def fit_sphere(pts: np.ndarray):
        A = np.column_stack([2 * pts, np.ones(len(pts))])
        sol, *_ = np.linalg.lstsq(A, (pts ** 2).sum(axis=1), rcond=None)
        c = sol[:3]
        r = math.sqrt(max(sol[3] + c @ c, 1e-12))
        rms = float(np.sqrt(np.mean((np.linalg.norm(pts - c, axis=1) - r) ** 2)))
        return c, r, rms


    def basis(axis):
        a = np.asarray(axis, float)
        a = a / np.linalg.norm(a)
        ref = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
        u = ref - a * (ref @ a)
        u /= np.linalg.norm(u)
        v = np.cross(a, u)
        return u, v, a


    def canonical(axis):
        a = np.asarray(axis, float)
        a = a / np.linalg.norm(a)
        i = int(np.argmax(np.abs(a)))
        return a if a[i] > 0 else -a


    # ---- mesh structure -------------------------------------------------------------------

    class Structure:
        def __init__(self, mesh: Mesh):
            m = mesh.welded(1e-4)
            self.mesh = m
            self.V, self.F = m.V, m.F
            self.N = m.normals()
            self.A = m.areas()
            M = len(self.F)
            e = np.concatenate([self.F[:, [0, 1]], self.F[:, [1, 2]], self.F[:, [2, 0]]])
            fid = np.concatenate([np.arange(M)] * 3)
            lo, hi = np.minimum(e[:, 0], e[:, 1]), np.maximum(e[:, 0], e[:, 1])
            key = lo * (len(self.V) + 1) + hi
            order = np.argsort(key, kind="stable")
            key, lo, hi, fid = key[order], lo[order], hi[order], fid[order]
            same = np.nonzero(key[1:] == key[:-1])[0]
            # manifold pairs only: key appears exactly twice
            if len(key):
                counts = np.bincount(np.unique(key, return_inverse=True)[1].reshape(-1))
                ukey_idx = np.unique(key, return_inverse=True)[1].reshape(-1)
                twice = counts[ukey_idx] == 2
            else:
                twice = np.zeros(0, bool)
            same = same[twice[same]]
            self.ea, self.eb = fid[same], fid[same + 1]
            self.ev0, self.ev1 = lo[same], hi[same]
            # shells (connected through any shared edge)
            self.shell = components(M, self.ea, self.eb)
            # flat facets
            cosp = math.cos(math.radians(PLANAR_DEG))
            dots = np.einsum("ij,ij->i", self.N[self.ea], self.N[self.eb])
            flat = dots > cosp
            self.facet = components(M, self.ea[flat], self.eb[flat])
            K = int(self.facet.max()) + 1 if M else 0
            self.K = K
            fa = np.zeros(K)
            np.add.at(fa, self.facet, self.A)
            fn = np.zeros((K, 3))
            np.add.at(fn, self.facet, self.N * self.A[:, None])
            ln = np.linalg.norm(fn, axis=1, keepdims=True)
            ln[ln == 0] = 1
            self.fnorm = fn / ln
            self.farea = fa
            cent = self.mesh.tris.mean(axis=1)
            fc = np.zeros((K, 3))
            np.add.at(fc, self.facet, cent * self.A[:, None])
            self.fcent = fc / np.maximum(fa, 1e-15)[:, None]
            # facet links across non-flat edges
            nf = ~flat
            la, lb = self.facet[self.ea[nf]], self.facet[self.eb[nf]]
            d = self.V[self.ev1[nf]] - self.V[self.ev0[nf]]
            dl = np.linalg.norm(d, axis=1, keepdims=True)
            dl[dl == 0] = 1
            d = d / dl
            cosw = math.cos(math.radians(MAX_WALL_DIHEDRAL_DEG))
            ang_ok = dots[nf] > cosw
            self.links = defaultdict(list)  # facet -> [(other, dir)]
            for x, y, dd, ok in zip(la.tolist(), lb.tolist(), d, ang_ok):
                if ok and x != y:
                    self.links[x].append((y, dd))
                    self.links[y].append((x, dd))
            # vertices per facet (lazily)
            self._fverts = None

        def facet_vertices(self, k):
            if self._fverts is None:
                fv = defaultdict(set)
                for f, lab in enumerate(self.facet.tolist()):
                    fv[lab].update(self.F[f].tolist())
                self._fverts = {k2: np.fromiter(v, dtype=np.int64) for k2, v in fv.items()}
            return self._fverts.get(k, np.zeros(0, np.int64))


    # ---- ring growing ----------------------------------------------------------------------

    def _candidate_axes(st: Structure, k):
        dirs = [canonical(d) for _, d in st.links.get(k, [])]
        out = []
        for i, a in enumerate(dirs):
            if any(abs(a @ b) > AXIS_PARALLEL_COS for b in out):
                continue
            if sum(1 for b in dirs if abs(a @ b) > AXIS_PARALLEL_COS) >= 2:
                out.append(a)
        return out


    def _grow(st: Structure, seed, axis):
        group = {seed}
        stack = [seed]
        while stack:
            k = stack.pop()
            if abs(st.fnorm[k] @ axis) > 0.05:
                continue
            for other, d in st.links.get(k, []):
                if other in group:
                    continue
                if abs(d @ axis) < AXIS_PARALLEL_COS:
                    continue
                if abs(st.fnorm[other] @ axis) > 0.05:
                    continue
                group.add(other)
                stack.append(other)
        return group


    def _angles_about(normals2d):
        return np.sort(np.mod(np.arctan2(normals2d[:, 1], normals2d[:, 0]), 2 * math.pi))


    def _analyse_ring(st: Structure, group, axis):
        g = np.fromiter(group, dtype=np.int64)
        if len(g) < 3:
            return None
        u, v, a = basis(axis)
        vid = np.unique(np.concatenate([st.facet_vertices(k) for k in g]))
        P = st.V[vid]
        p2 = np.column_stack([P @ u, P @ v])
        s = P @ a
        n2 = np.column_stack([st.fnorm[g] @ u, st.fnorm[g] @ v])
        n2 /= np.maximum(np.linalg.norm(n2, axis=1, keepdims=True), 1e-12)
        ang = _angles_about(n2)
        gaps = np.diff(np.concatenate([ang, ang[:1] + 2 * math.pi]))
        max_gap = float(gaps.max())
        coverage = 2 * math.pi - max_gap if len(ang) > 1 else 0.0
        if coverage < math.radians(150):
            return None
        cx, cy, R, rms = fit_circle(p2)
        c2 = np.array([cx, cy])
        fc2 = np.column_stack([st.fcent[g] @ u, st.fcent[g] @ v])
        inward = np.einsum("ij,ij->i", n2, c2 - fc2)
        if not np.all(inward > 0):
            return None  # a boss / peg / outer wall, not a hole
        full = max_gap < math.radians(100)
        K = len(g)
        res = {"axis": a, "u": u, "v": v, "facets": K, "full": full, "coverage_deg": round(math.degrees(coverage), 1),
               "s0": float(s.min()), "s1": float(s.max()), "c2": c2, "group": g, "p2": p2}
        # classify
        steps = np.degrees(gaps)
        if full and K == 4 and np.all(np.abs(steps - 90) < 3):
            res["kind"] = "rect"
            res.update(_rect_dims(st, g, c2, u, v))
        elif full and K == 6 and np.all(np.abs(steps - 60) < 3):
            res["kind"] = "hex"
            res["across_flats"] = 2 * float(np.mean(inward))
            res["d_fit"] = 2 * R
            res["d_usable"] = res["across_flats"]
        elif K >= 7 or not full:
            # Fit to the facet planes, not the vertices: n_i . c - r = n_i . p_i. For a polygon this
            # gives the inscribed radius (what a magnet actually touches), for a fine mesh ~ the circle.
            A = np.column_stack([n2, -np.ones(len(n2))])
            b = np.einsum("ij,ij->i", n2, fc2)
            sol, *_ = np.linalg.lstsq(A, b, rcond=None)
            pc, r_in = sol[:2], float(sol[2])
            plane_rms = float(np.sqrt(np.mean((A @ sol - b) ** 2)))
            n_est = K if full else max(7, round(K * 2 * math.pi / max(coverage, 1e-6)))
            regular = full and np.std(steps) < 2.0
            rel = min(rms / max(R, 1e-9), plane_rms / max(abs(r_in), 1e-9))
            if full and rel > 0.03:
                res["kind"] = "irregular"
                res.update(_obb2d(p2))
            else:
                res["kind"] = "round"
                if regular or not full:
                    if full:
                        res["c2"] = pc
                    res["d_usable"] = 2 * abs(r_in) if full else 2 * R * math.cos(math.pi / n_est)
                    res["d_fit"] = res["d_usable"] / math.cos(math.pi / n_est) if full else 2 * R
                else:
                    res["d_fit"] = 2 * R
                    res["d_usable"] = 2 * R * math.cos(math.pi / n_est) if n_est < 400 else 2 * R
                res["sides"] = int(n_est)
                res["rms"] = min(rms, plane_rms)
        else:
            res["kind"] = "irregular"
            res.update(_obb2d(p2))
        if res["kind"] in ("rect", "irregular"):
            c2 = np.array(res.pop("c2_new", c2))
            res["c2"] = c2
        d_char = res.get("d_usable") or min(res.get("length", 0), res.get("width", 0)) or 0
        if not (MIN_D <= d_char <= MAX_D):
            return None
        # a magnet hole has depth: thin bands (e.g. the equator of a round void) are not holes
        if res["s1"] - res["s0"] < max(0.4, (0.1 if full else 0.3) * d_char):
            return None
        return res


    def _rect_dims(st, g, c2, u, v):
        n = st.fnorm[g]
        fc = st.fcent[g]
        # pair facets with opposite normals
        used, dims, mids, dirs = set(), [], [], []
        for i in range(len(g)):
            if i in used:
                continue
            j = int(np.argmin(n[i] @ n.T))
            used |= {i, j}
            dist = abs((fc[i] - fc[j]) @ n[i])
            dims.append(dist)
            mids.append((fc[i] + fc[j]) / 2)
            dirs.append(n[i])
        order = np.argsort(dims)[::-1]
        L, W = float(dims[order[0]]), float(dims[order[1]])
        xdir = dirs[order[0]]
        centre3 = (mids[0] + mids[1]) / 2
        return {"length": L, "width": W, "xdir": xdir, "c2_new": [centre3 @ u, centre3 @ v]}


    def _obb2d(p2):
        """Minimum-area bounding rectangle via the convex hull's edge directions."""
        pts = np.unique(np.round(p2, 6), axis=0)
        hull = _hull(pts)
        best = None
        for i in range(len(hull)):
            e = hull[(i + 1) % len(hull)] - hull[i]
            ln = np.linalg.norm(e)
            if ln < 1e-9:
                continue
            e /= ln
            nrm = np.array([-e[1], e[0]])
            a = hull @ e
            b = hull @ nrm
            area = (a.max() - a.min()) * (b.max() - b.min())
            if best is None or area < best[0]:
                c = e * (a.max() + a.min()) / 2 + nrm * (b.max() + b.min()) / 2
                best = (area, a.max() - a.min(), b.max() - b.min(), c)
        if best is None:
            return {"length": 0, "width": 0}
        _, L, W, c = best
        return {"length": float(max(L, W)), "width": float(min(L, W)), "c2_new": [float(c[0]), float(c[1])]}


    def _hull(p):
        p = p[np.lexsort((p[:, 1], p[:, 0]))]
        if len(p) < 3:
            return p

        def cross(o, a, b):
            return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
        lower, upper = [], []
        for q in p:
            while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
                lower.pop()
            lower.append(q)
        for q in p[::-1]:
            while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
                upper.pop()
            upper.append(q)
        return np.array(lower[:-1] + upper[:-1])


    # ---- ends ------------------------------------------------------------------------------

    def _end_closed(st: Structure, origin, direction, expect):
        t, idx = ray_hits(st.mesh, origin, direction)
        if len(t) == 0:
            return False
        tol = 0.35 + 0.03 * expect
        first = t[0]
        if first > expect + tol:
            return False
        return float(st.N[idx[0]] @ direction) < 0 and first >= expect - tol - 0.5


    def _countersink(st: Structure, ring, open_sign):
        """Look for a cone ring touching the wall at the open end."""
        a = ring["axis"] * open_sign
        near = set()
        for k in ring["group"].tolist():
            for other, _ in st.links.get(k, []):
                near.add(other)
        # also the facets bordering by any edge
        cands = []
        for k in near:
            c = float(st.fnorm[k] @ a)
            if 0.25 < c < 0.97:
                cands.append(k)
        if len(cands) < 3:
            return None
        cosv = np.array([st.fnorm[k] @ a for k in cands])
        if cosv.std() > 0.05:
            return None
        half = 90 - math.degrees(math.acos(float(cosv.mean())))
        u, v = ring["u"], ring["v"]
        vid = np.unique(np.concatenate([st.facet_vertices(k) for k in cands]))
        P = st.V[vid]
        r = np.hypot(P @ u - ring["c2"][0], P @ v - ring["c2"][1]).max()
        return {"angle": round(2 * half, 1), "outer_d": round(2 * float(r), 3)}


    # ---- main entry --------------------------------------------------------------------------

    def detect(mesh: Mesh, max_seeds: int = 20000, progress=None) -> list[dict]:
        st = Structure(mesh)
        if len(st.F) == 0:
            return []
        found = []
        taken = set()
        # seeds: facets with at least two parallel link edges, smaller ones first (walls are small)
        seeds = [k for k in st.links if len(st.links[k]) >= 2]
        seeds.sort(key=lambda k: st.farea[k])
        for n, k in enumerate(seeds[:max_seeds]):
            if progress and n % 500 == 0:
                progress(n, len(seeds))
            if k in taken:
                continue
            for axis in _candidate_axes(st, k):
                grp = _grow(st, k, axis)
                if len(grp) < 3 or grp & taken:
                    continue
                ring = _analyse_ring(st, grp, axis)
                if ring is None:
                    continue
                taken |= grp
                found.append(_finish(st, ring))
                break
        found += _sphere_voids(st, taken)
        found = [c for c in found if c]
        found.sort(key=lambda c: (c["ends"] != "blind", -c["size_key"]))
        for i, c in enumerate(found):
            c["id"] = i + 1
        return found


    def _finish(st: Structure, ring):
        a, u, v = ring["axis"], ring["u"], ring["v"]
        s0, s1 = ring["s0"], ring["s1"]
        c2 = ring["c2"]
        mid_s = (s0 + s1) / 2
        centre = u * c2[0] + v * c2[1] + a * mid_s
        half = (s1 - s0) / 2
        if not ring["full"]:
            ends = "side"
            closed_lo = _end_closed(st, centre, -a, half)
            closed_hi = _end_closed(st, centre, a, half)
        else:
            closed_hi = _end_closed(st, centre, a, half)
            closed_lo = _end_closed(st, centre, -a, half)
            ends = {(True, True): "enclosed", (False, False): "through"}.get((closed_lo, closed_hi), "blind")
        open_sign = 1.0
        if ends == "blind" or ends == "side":
            open_sign = 1.0 if not closed_hi else -1.0
        out_dir = a * open_sign
        opening = centre + out_dir * half
        floor = centre - out_dir * half
        kind = ring["kind"]
        d = {
            "kind": kind, "ends": ends,
            "axis": a.round(6).tolist(), "open_dir": out_dir.round(6).tolist(),
            "centre": centre.round(4).tolist(), "opening": opening.round(4).tolist(), "floor": floor.round(4).tolist(),
            "depth": round(s1 - s0, 4), "facets": ring["facets"], "coverage_deg": ring["coverage_deg"],
            "u": u.round(6).tolist(), "v": v.round(6).tolist(),
            "outline": _outline(ring["p2"], c2),
        }
        if kind == "round":
            d.update(d_fit=round(ring["d_fit"], 4), d_usable=round(ring["d_usable"], 4), sides=ring["sides"],
                     rms=round(ring["rms"], 5))
            d["size_key"] = d["d_usable"]
            d["confidence"] = round(max(0.0, 1 - ring["rms"] / max(ring["d_fit"] * 0.05, 1e-9)) *
                                    (1.0 if ring["full"] else 0.7), 3)
        elif kind == "hex":
            d.update(across_flats=round(ring["across_flats"], 4), d_usable=round(ring["across_flats"], 4),
                     d_fit=round(ring["d_fit"], 4))
            d["size_key"] = d["d_usable"]
            d["confidence"] = 0.95
        else:
            d.update(length=round(ring["length"], 4), width=round(ring["width"], 4))
            if "xdir" in ring:
                d["xdir"] = np.asarray(ring["xdir"]).round(6).tolist()
            d["size_key"] = d["length"]
            d["confidence"] = 0.9 if kind == "rect" else 0.6
        if kind == "round" and ends in ("blind", "through"):
            cs = _countersink(st, ring, open_sign)
            if cs:
                d["countersink"] = cs
        if ends == "through" and kind == "round" and d["depth"] > 3 * d["d_usable"] and d["d_usable"] < 7:
            d["maybe_screw_hole"] = True
        return d


    def _outline(p2, c2, max_pts=256):
        """The hole's own outline in its (u, v) plane, relative to the centre: the wall's corner points
        sorted round the axis. Drawn in the 3D view so a marker has the hole's real shape."""
        q = np.unique(np.round(np.asarray(p2) - np.asarray(c2), 4), axis=0)
        if len(q) < 3:
            return []
        ang = np.arctan2(q[:, 1], q[:, 0])
        q = q[np.argsort(ang)]
        # drop points on a straight edge (inserted vertices), keep corners
        keep = []
        n = len(q)
        for i in range(n):
            a, b, c = q[i - 1], q[i], q[(i + 1) % n]
            cr = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
            if cr > 1e-3 * max(np.hypot(*(c - a)), 1e-9) ** 2 * 0.5 + 1e-6:
                keep.append(b)
        q = np.array(keep) if len(keep) >= 3 else q
        if len(q) > max_pts:
            q = q[np.linspace(0, len(q) - 1, max_pts).astype(int)]
        return q.round(4).tolist()


    def _sphere_voids(st: Structure, taken) -> list[dict]:
        """Inward-facing shells with no prism walls: try a sphere."""
        out = []
        labels = np.unique(st.shell)
        if len(labels) < 2:
            return out
        taken_faces = np.isin(st.facet, np.fromiter(taken, dtype=np.int64)) if taken else np.zeros(len(st.F), bool)
        for lab in labels:
            fm = st.shell == lab
            if fm.sum() < 8:
                continue
            sub = Mesh(st.V, st.F[fm])
            if not sub.is_watertight():
                continue  # pieces of touching bodies are not voids
            vol = sub.volume()
            if vol >= 0 or taken_faces[fm].any():
                continue
            vid = np.unique(st.F[fm])
            c, r, rms = fit_sphere(st.V[vid])
            if not (MIN_D <= 2 * r <= MAX_D):
                continue
            if rms / r < 0.03:
                # low-poly sphere: vertices on the sphere, faces inside; usable radius is a bit smaller
                tri_c = st.mesh.tris[fm].mean(axis=1)
                r_in = float(np.linalg.norm(tri_c - c, axis=1).min())
                out.append({"kind": "sphere", "ends": "enclosed", "axis": [0, 0, 1.0], "open_dir": [0, 0, 1.0],
                            "centre": c.round(4).tolist(), "opening": (c + [0, 0, r]).round(4).tolist(),
                            "floor": (c - [0, 0, r]).round(4).tolist(), "depth": round(2 * r, 4),
                            "d_fit": round(2 * r, 4), "d_usable": round(2 * r_in, 4), "size_key": 2 * r_in,
                            "facets": int(fm.sum()), "coverage_deg": 360.0, "confidence": round(1 - rms / r / 0.03, 3)})
            else:
                lo, hi = st.V[vid].min(axis=0), st.V[vid].max(axis=0)
                size = hi - lo
                out.append({"kind": "void", "ends": "enclosed", "axis": [0, 0, 1.0], "open_dir": [0, 0, 1.0],
                            "centre": ((lo + hi) / 2).round(4).tolist(), "opening": [float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2), float(hi[2])],
                            "floor": [float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2), float(lo[2])],
                            "depth": round(float(size[2]), 4), "length": round(float(max(size[:2])), 4),
                            "width": round(float(min(size[:2])), 4), "size_key": float(max(size[:2])),
                            "facets": int(fm.sum()), "coverage_deg": 360.0, "confidence": 0.4})
        return out


    def describe(c: dict) -> str:
        k = c["kind"]
        if k == "round":
            s = f"Ø{c['d_usable']:.2f}"
        elif k == "hex":
            s = f"hex {c['across_flats']:.2f} AF"
        elif k == "sphere":
            s = f"sphere Ø{c['d_usable']:.2f}"
        else:
            s = f"{c['length']:.2f}×{c['width']:.2f}"
        return f"{s} × {c['depth']:.2f} {c['ends']}"
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_detect = _module_detect()

# ==================================================================================================
# magforge/live.py
# ==================================================================================================

def _module_live():
    """Read Orca's live model (read-only) into plain numpy data, and match negative parts to planned pockets."""

    import math
    import re

    import numpy as np

    Mesh, merge = _mod_meshio.Mesh, _mod_meshio.merge

    NAME_RE = re.compile(r"MagForge #(\d+)")


    def _mat(m):
        a = np.asarray(m, dtype=np.float64)
        if a.shape == (4, 4):
            return a
        return np.eye(4)


    def _vtype(vol) -> str:
        try:
            if vol.is_negative_volume():
                return "negative"
            if vol.is_modifier():
                return "modifier"
            if vol.is_model_part():
                return "model"
        except Exception:
            pass
        t = str(getattr(vol, "type", lambda: "")() if callable(getattr(vol, "type", None)) else "")
        t = t.lower()
        for k in ("negative", "modifier", "support", "model"):
            if k in t:
                return "negative" if k == "negative" else k
        return "other"


    def snapshot(model, full: bool = True) -> list[dict]:
        """[{id, name, instances: [4x4], volumes: [{id, name, type, matrix, V, F}]}].
        full=False reads only the (small) negative-part meshes, for quick re-checks."""
        out = []
        for oi, obj in enumerate(model.objects()):
            try:
                name = obj.name
            except Exception:
                name = f"Object {oi + 1}"
            insts = []
            for inst in obj.instances():
                try:
                    insts.append(_mat(inst.matrix()))
                except Exception:
                    insts.append(np.eye(4))
            vols = []
            for vi, vol in enumerate(obj.volumes()):
                vtype = _vtype(vol)
                try:
                    if not full and vtype != "negative":
                        raise LookupError
                    mesh = vol.mesh()
                    V = np.array(mesh.vertices(), dtype=np.float64).reshape(-1, 3)
                    F = np.array(mesh.triangles(), dtype=np.int64).reshape(-1, 3)
                except Exception:
                    V, F = np.zeros((0, 3)), np.zeros((0, 3), np.int64)
                try:
                    vid = int(vol.id())
                except Exception:
                    vid = vi
                vols.append({"index": vi, "id": vid, "name": getattr(vol, "name", f"Part {vi + 1}"), "type": vtype, "loaded": full or vtype == "negative",
                             "matrix": _mat(vol.matrix()), "V": V, "F": F})
            try:
                oid = int(obj.id())
            except Exception:
                oid = oi
            out.append({"index": oi, "id": oid, "name": name, "instances": insts or [np.eye(4)], "volumes": vols})
        return out


    def object_mesh(obj: dict, types=("model",), frame="object") -> Mesh:
        """Merge the object's volumes of the given types, in object or world (first instance) frame."""
        parts = []
        for v in obj["volumes"]:
            if v["type"] not in types or len(v["F"]) == 0:
                continue
            parts.append(Mesh(v["V"], v["F"]).transformed(v["matrix"]))
        m = merge(parts)
        if frame == "world":
            m = m.transformed(obj["instances"][0])
        return m


    def volume_mesh(obj: dict, vol: dict, frame="object") -> Mesh:
        m = Mesh(vol["V"], vol["F"]).transformed(vol["matrix"])
        if frame == "world":
            m = m.transformed(obj["instances"][0])
        return m


    def measure_negative(obj: dict, vol: dict) -> dict:
        """Size and placement of a negative part in world (first instance) coordinates, by PCA of its
        vertices: works for Orca's Cylinder/Box primitives and loaded STLs."""
        m = volume_mesh(obj, vol, "world")
        V = m.V
        if len(V) < 4:
            return {}
        c = V.mean(axis=0)
        lo, hi = V.min(axis=0), V.max(axis=0)
        centre = (lo + hi) / 2
        # principal axes from the part matrix (columns) if it is a primitive; fall back to PCA
        R = (obj["instances"][0][:3, :3] @ vol["matrix"][:3, :3])
        axes = R / np.maximum(np.linalg.norm(R, axis=0), 1e-12)
        loc = (V - centre) @ axes
        size = loc.max(axis=0) - loc.min(axis=0)
        centre = centre + axes @ ((loc.max(axis=0) + loc.min(axis=0)) / 2)
        return {"centre": centre, "axes": axes, "size": size, "lo": lo, "hi": hi, "mesh": m}


    def check_parts(pockets: list[dict], objects: list[dict], tol=0.06) -> dict:
        """Match each planned pocket to a negative part in its object. Sets pocket["status"]:
        "ok", "size" (wrong size), "moved", "missing". Returns {"unmatched": [negative parts not in the plan]}."""
        by_obj = {o["id"]: o for o in objects}
        used = set()
        for p in pockets:
            if p.get("source") == "existing":
                continue  # uses a hole that is already in the model: nothing to find
            p["status"], p["status_detail"], p["part"] = "missing", "", None
        unmatched = []
        for o in objects:
            negs = [v for v in o["volumes"] if v["type"] == "negative"]
            mine = [p for p in pockets if p["object_id"] == o["id"] and p.get("source") != "existing"]
            for v in negs:
                m = NAME_RE.search(v.get("name") or "")
                target = None
                if m:
                    target = next((p for p in mine if p["n"] == int(m.group(1)) and p["part"] is None), None)
                meas = measure_negative(o, v)
                if not meas:
                    continue
                if target is None:
                    best, bd = None, 1e9
                    for p in mine:
                        if p["part"] is not None:
                            continue
                        want = np.asarray(p["card"].get("world_centre") or p["point"], float)
                        d = float(np.linalg.norm(meas["centre"] - want))
                        if d < bd:
                            best, bd = p, d
                    if best is not None and bd < max(2.0, 0.5 * max(best["footprint"] or [1])):
                        target = best
                if target is None:
                    unmatched.append({"object_id": o["id"], "object_name": o["name"], "part": v["name"],
                                      "centre": meas["centre"].round(3).tolist(),
                                      "size": np.sort(meas["size"]).round(3).tolist()})
                    continue
                target["part"] = v["name"]
                used.add((o["id"], v["index"]))
                _compare(target, meas, tol)
        for p in pockets:
            if p["object_id"] not in by_obj:
                p["status"], p["status_detail"] = "missing", "object not on the plate"
            elif p.get("source") == "existing":
                p["status"], p["status_detail"] = "ok", "the hole is already in the model"
        return {"unmatched": unmatched}


    def _compare(p, meas, tol):
        card = p["card"]
        if card.get("primitive"):
            want_c = np.asarray(card["world_centre"], float) if card.get("world_centre") else None
            want_size = card.get("world_size")
        else:  # loaded STL: compare the bounding box in the object's axes
            want_c = np.asarray(card["stl_world_centre"], float) if card.get("stl_world_centre") else None
            want_size = card.get("stl_world_size")
        got = np.sort(meas["size"])
        detail = []
        status = "ok"
        if want_size:
            ws = np.sort(np.asarray(want_size, float))
            diff = got - ws
            worst = float(diff[np.argmax(np.abs(diff))])
            if abs(worst) > tol:
                status = "size"
                detail.append(f"{'too small' if worst < 0 else 'too big'} by {abs(worst):.2f} mm")
        if want_c is not None:
            d = float(np.linalg.norm(meas["centre"] - want_c))
            if d > max(0.1, tol * 2):
                status = "moved" if status == "ok" else status
                detail.append(f"off by {d:.2f} mm")
        p["status"] = status
        p["status_detail"] = "; ".join(detail) if detail else "matches"
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_live = _module_live()

# ==================================================================================================
# magforge/plan.py
# ==================================================================================================

def _module_plan():
    """Plan one pocket: from a clicked face and a magnet to a solid, a cavity, a pause height, the values
    to type into Orca for a negative Cylinder/Box, and warnings.

    Frames
    - world: plate frame of the object's first instance (what MagForge's 3D view shows, Z up from the bed)
    - object: the ModelObject frame Orca uses for part positions (world = instance_matrix @ object)
    - local: the pocket frame, z = outward face normal, origin on the surface
    """

    import math
    from dataclasses import dataclass, field, asdict

    import numpy as np

    Grid, sealed_cavity, pause_layer_z = _mod_layers.Grid, _mod_layers.sealed_cavity, _mod_layers.pause_layer_z
    magnet_footprint, magnet_label = _mod_match.magnet_footprint, _mod_match.magnet_label
    Mesh, frame_from_normal, ray_hits = _mod_meshio.Mesh, _mod_meshio.frame_from_normal, _mod_meshio.ray_hits
    PocketSpec, pocket_mesh, simple_primitive = _mod_pocket.PocketSpec, _mod_pocket.pocket_mesh, _mod_pocket.simple_primitive

    FLAT_DEG = 5.0


    @dataclass
    class Pocket:
        """A planned pocket. Coordinates are lists so it serialises straight to JSON."""
        n: int
        object_id: int
        object_name: str
        magnet_id: str
        label: str
        fit: str
        shape: str
        point: list            # world, on the surface
        normal: list           # world, outward
        spin: float = 0.0
        options: dict = field(default_factory=dict)
        pole_out: str = ""     # "N"/"S": the pole facing out of the face ("" = not tracked)
        pair: str = ""         # pair group name
        source: str = "added"  # "added", "resize", "pattern", "mate"
        detected_id: int | None = None
        # computed
        face: str = ""
        cavity_world: list | None = None   # [z_bottom, z_top] for sealed
        pause_z: float | None = None
        cover: float | None = None
        warnings: list = field(default_factory=list)
        blocked: str = ""
        card: dict = field(default_factory=dict)
        footprint: list = field(default_factory=list)
        depth: float = 0.0

        def to_dict(self):
            return asdict(self)

        @property
        def pole_up(self) -> str:
            """Pole facing up as printed."""
            if not self.pole_out:
                return ""
            nz = self.normal[2]
            if self.face == "side":
                return ""
            return self.pole_out if nz > 0 else {"N": "S", "S": "N"}[self.pole_out]


    def face_class(normal_world) -> str:
        nz = float(normal_world[2])
        if nz > math.cos(math.radians(FLAT_DEG)):
            return "top"
        if nz < -math.cos(math.radians(FLAT_DEG)):
            return "bottom"
        if abs(nz) < math.sin(math.radians(FLAT_DEG)):
            return "side"
        return "tilted"


    def spec_for(magnet: dict, fit: str, clear_xy: float, clear_z: float, opts: dict) -> PocketSpec:
        kind, sizes, height = magnet_footprint(magnet)
        shape = opts.get("pocket_shape") or ("rect" if kind == "rect" else "round")
        if shape == "hex" and kind == "rect":
            shape = "rect"
        size = sizes if shape == "rect" else (sizes[0],)
        return PocketSpec(
            shape=shape, size=tuple(size), thickness=height, fit=fit, clear_xy=clear_xy + magnet.get("tol", 0) / 2,
            clear_z=clear_z, cover=float(opts.get("cover", 1.0)), depth_offset=float(opts.get("depth_offset", 0.0)),
            chamfer=float(opts.get("chamfer", 0.0)) if fit in ("press", "glue") else 0.0,
            ribs=int(opts.get("ribs", 0)) if fit == "press" else 0, rib_depth=float(opts.get("rib_depth", 0.15)),
            glue_channel=bool(opts.get("glue_channel")) and fit == "glue", vents=bool(opts.get("vents")),
            spin=float(opts.get("spin", 0.0)),
        )


    def euler_xyz(R: np.ndarray) -> tuple:
        """Angles (deg) with R = Rz(c) @ Ry(b) @ Rx(a), the order Orca's rotation fields use."""
        b = -math.asin(max(-1.0, min(1.0, R[2, 0])))
        if abs(math.cos(b)) > 1e-6:
            a = math.atan2(R[2, 1], R[2, 2])
            c = math.atan2(R[1, 0], R[0, 0])
        else:
            a = math.atan2(-R[1, 2], R[1, 1])
            c = 0.0
        out = []
        for x in (a, b, c):
            d = math.degrees(x)
            d = round(d, 2) + 0.0
            if abs(d) < 0.005:
                d = 0.0
            out.append(d)
        return tuple(out)


    def plan(p: Pocket, magnet: dict, clearance, grid: Grid, inst_matrix: np.ndarray, world_mesh: Mesh,
             hole_comp: float = 0.0, min_wall: float = 0.8, slot_wall_dir=None, sequential: bool = False) -> tuple:
        """Fill the computed fields of p. Returns (p, world_solid Mesh, object_solid Mesh)."""
        p.warnings, p.blocked = [], ""
        n = np.asarray(p.normal, float)
        n /= np.linalg.norm(n)
        pt = np.asarray(p.point, float)
        p.face = face_class(n)
        modelled_clearance = _mod_clearance.modelled_clearance
        kind = magnet_footprint(magnet)[0]
        model_xy = modelled_clearance(clearance.xy, hole_comp)
        spec = spec_for(magnet, p.fit, model_xy, clearance.z, p.options)
        p.shape = spec.shape
        p.footprint = [round(x, 3) for x in spec.footprint()]
        cavity_local = None
        R = frame_from_normal(n, spec.spin if p.fit not in ("sealed", "side_slot") else 0.0)
        if p.fit == "sealed":
            if sequential:
                p.blocked = "by_object"
            if p.face in ("top", "bottom"):
                cav = sealed_cavity(grid, float(pt[2]), p.face == "top", spec.cavity_height, spec.cover)
                p.warnings += cav.warnings
                p.cavity_world = [cav.bottom, cav.top]
                p.cover = cav.cover
                # world z -> local z along the outward normal (+z or -z)
                s = 1.0 if p.face == "top" else -1.0
                lz = sorted([(cav.bottom - pt[2]) * s, (cav.top - pt[2]) * s])
                cavity_local = (lz[0], lz[1])
                R = frame_from_normal(n, spec.spin)
            elif p.face == "side":
                # upright slot behind the wall: magnet stands on edge, dropped in from above
                up = np.array([0, 0, 1.0])
                depth_axis = -n
                width_axis = np.cross(up, n)
                mag_d = spec.size[0]
                slot_l = (mag_d if spec.shape != "rect" else spec.size[0]) + 2 * model_xy
                slot_w = spec.thickness + spec.clear_z
                slot_h = (mag_d if spec.shape != "rect" else spec.size[1]) + spec.clear_z
                cov = spec.cover
                zc = pt[2]
                bottom = grid.snap_down(zc - slot_h / 2)
                top = grid.snap_up(bottom + slot_h)
                spec = PocketSpec(shape="rect", size=(slot_l - 2 * model_xy, slot_w - 2 * model_xy), thickness=top - bottom,
                                  fit="sealed", clear_xy=model_xy, clear_z=0.0, cover=cov)
                centre = pt + depth_axis * (cov + slot_w / 2)
                R = np.column_stack([width_axis, np.cross(up, width_axis), up])
                pt_local_origin = np.array([centre[0], centre[1], 0.0])
                p.cavity_world = [round(bottom, 5), round(top, 5)]
                p.cover = cov
                cavity_local = (bottom, top)
                pt = pt_local_origin
                if bottom < grid.top(1) - 1e-6:
                    p.warnings.append("no_floor")
                if cov < 0.8:
                    p.warnings.append("thin_cover")
                p.footprint = [round(slot_l, 3), round(slot_w, 3)]
            else:
                p.blocked = "tilted_face"
        elif p.fit == "side_slot":
            # magnet lies flat (axis vertical) at the clicked height, slides in through the wall
            if p.face != "side":
                p.blocked = "side_slot_needs_side_face"
            else:
                up = np.array([0, 0, 1.0])
                h = spec.cavity_height
                bottom = grid.snap_down(pt[2] - h / 2)
                top = grid.snap_up(bottom + h)
                inset = spec.footprint()[0] / 2 + float(p.options.get("slot_inset", 0.6))
                centre = pt - n * inset
                # slot mouth direction in the local XY frame
                R = np.column_stack([np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), up])
                ang = math.atan2(n[1], n[0])
                spec.fit = "side_slot"
                spec.slot_angle = ang
                spec.slot_length = inset + 1.0
                spec.spin = 0.0
                pt = np.array([centre[0], centre[1], 0.0])
                cavity_local = (bottom, top)
                p.cavity_world = None
        else:
            if p.face == "tilted":
                p.warnings.append("tilted_face")
        if p.blocked:
            return p, None, None
        local = pocket_mesh(spec, cavity=cavity_local)
        M = np.eye(4)
        M[:3, :3] = R
        M[:3, 3] = pt
        world = local.transformed(M)
        inv = np.linalg.inv(inst_matrix)
        obj = world.transformed(inv)
        p.depth = round(spec.cavity_height + spec.depth_offset, 3) if p.fit in ("press", "glue") else round(
            (cavity_local[1] - cavity_local[0]) if cavity_local else 0, 3)
        # pause
        if p.fit == "sealed" and p.cavity_world:
            p.pause_z = pause_layer_z(p.cavity_world[1], grid=grid)
            if p.pause_z is not None and p.pause_z <= grid.top(1) + 1e-6:
                p.blocked = "pause_too_low"
        # card
        p.card = make_card(p, spec, cavity_local, M, inst_matrix, obj)
        llo, lhi = local.bbox()
        p.card["world_centre"] = [round(float(x), 4) for x in M[:3, :3] @ ((llo + lhi) / 2) + M[:3, 3]]
        p.card["world_size"] = [round(float(x), 4) for x in (lhi - llo)]
        sc = np.linalg.norm(inst_matrix[:3, :3], axis=0)
        olo, ohi = obj.bbox()
        p.card["stl_world_centre"] = [round(float(x), 4) for x in inst_matrix[:3, :3] @ ((olo + ohi) / 2) + inst_matrix[:3, 3]]
        p.card["stl_world_size"] = [round(float(x), 4) for x in (ohi - olo) * sc]
        # wall check
        if world_mesh is not None and len(world_mesh.F):
            thin, breaks = wall_check(world_mesh, world, M, p.fit, ignore=p.options.get("_old_hole"))
            if breaks:
                p.warnings.append("breaks_surface")
            elif thin is not None and thin < min_wall:
                p.warnings.append(f"thin_wall:{thin:.2f}")
        return p, world, obj


    def make_card(p: Pocket, spec: PocketSpec, cavity_local, M_local_world, inst, obj_mesh: Mesh) -> dict:
        Rinst = inst[:3, :3]
        sc = np.linalg.norm(Rinst, axis=0)
        Rpure = Rinst / sc
        uniform = bool(np.allclose(sc, sc[0], rtol=1e-4))
        prim = simple_primitive(spec, cavity_local)
        inv = np.linalg.inv(inst)
        card = {"uniform_scale": uniform, "scale": [round(float(x), 5) for x in sc]}
        if prim:
            kind, size, zc = prim
            centre_world = M_local_world[:3, :3] @ np.array([0, 0, zc]) + M_local_world[:3, 3]
            centre_obj = inv[:3, :3] @ centre_world + inv[:3, 3]
            R_obj = Rpure.T @ M_local_world[:3, :3]
            rot = euler_xyz(R_obj)
            size_obj = [float(s) / float(sc[0]) for s in size] if uniform else [float(s) for s in size]
            card.update(primitive=kind, size=[round(s, 3) for s in size_obj],
                        position=[round(float(x), 3) for x in centre_obj], rotation=list(rot))
        lo, hi = obj_mesh.bbox()
        card["stl_position"] = [round(float(x), 3) for x in (lo + hi) / 2]
        card["stl_size"] = [round(float(x), 3) for x in hi - lo]
        card["name"] = part_name(p)
        return card


    def part_name(p: Pocket) -> str:
        pole = f" {p.pole_up}-up" if p.pole_up else (f" {p.pole_out}-out" if p.pole_out else "")
        return f"MagForge #{p.n} {p.label}{pole}".replace("×", "x")


    def _in_old_hole(pt, hole, pad=0.03):
        """Is a point inside a detected hole that a filler part will fill (so it counts as material)?"""
        if not hole:
            return False
        c = np.asarray(hole["centre"], float)
        a = np.asarray(hole["axis"], float)
        d = np.asarray(pt, float) - c
        s = float(d @ a)
        r = float(np.linalg.norm(d - a * s))
        return abs(s) <= hole["half"] + pad and r <= hole["r"] + pad


    def _first_real_hit(model, start, d, tris, nrm, hole):
        """First hit outside the old hole (hits on the old hole's own wall are skipped)."""
        t, f = ray_hits(model, start, d, tris=tris)
        for ti, fi in zip(t, f):
            if hole and _in_old_hole(start + d * ti, hole):
                continue
            return ti, fi
        return None, None


    def wall_check(model: Mesh, pocket_world: Mesh, M_local_world, fit, ignore=None) -> tuple:
        """Thinnest material around the pocket (mm), and whether the pocket leaves the part where it
        should not. Rays go outwards from points on the pocket's wall, floor and (sealed) roof."""
        R = M_local_world[:3, :3]
        o = M_local_world[:3, 3]
        V = pocket_world.V
        local_z = (V - o) @ R[:, 2]
        keep = local_z < -0.05
        if fit in ("sealed", "side_slot"):
            keep = np.ones(len(V), bool)
        idx = np.nonzero(keep)[0]
        if len(idx) == 0:
            return None, False
        step = max(1, len(idx) // 40)
        sample = idx[::step]
        centre = V[idx].mean(axis=0)
        # only triangles near the pocket: keeps big models fast. A ray that finds nothing within
        # REACH mm is counted as thick material, not as a break-out.
        REACH = 25.0
        plo, phi = V.min(axis=0) - REACH, V.max(axis=0) + REACH
        allt = model.tris
        near = np.all((allt.max(axis=1) >= plo) & (allt.min(axis=1) <= phi), axis=1)
        tris = allt[near]
        nrm_model = model.normals()[near]
        cropped = not near.all()
        thinnest, breaks = None, False
        if fit == "side_slot":
            # the slot mouth is meant to open through the wall: only test the round/rect seat
            horiz = V[sample] - centre
            horiz[:, 2] = 0
            rad = np.linalg.norm(horiz, axis=1)
            sample = sample[rad <= np.percentile(rad, 60)]
            centre = V[idx][np.linalg.norm((V[idx] - V[idx].mean(axis=0))[:, :2], axis=1) <= np.percentile(rad, 60)].mean(axis=0)
        for vi in sample:
            q = V[vi]
            if fit not in ("sealed", "side_slot"):
                # lift off the floor plane: a ray that grazes an existing hole's floor gives false hits
                q = q + R[:, 2] * min(0.15, max(0.0, -float((q - o) @ R[:, 2]) * 0.5))
            d = q - centre
            # push direction outwards from the pocket, keep it in the face plane for walls
            if fit not in ("sealed", "side_slot"):
                d = d - R[:, 2] * (d @ R[:, 2])
                if np.linalg.norm(d) < 1e-6:
                    continue  # the floor centre: the floor ray below covers it
            if np.linalg.norm(d) < 1e-9:
                continue
            d = d / np.linalg.norm(d)
            start = q + d * 1e-3
            t0, f0 = _first_real_hit(model, start, d, tris, nrm_model, ignore)
            if t0 is None:
                if not cropped or _first_real_hit(model, start, d, model.tris, model.normals(), ignore)[0] is None:
                    breaks = True
                continue
            if nrm_model[f0] @ d < 0:
                if fit in ("sealed", "side_slot") and t0 < 1e-2:
                    continue
                breaks = True
                continue
            thinnest = t0 if thinnest is None else min(thinnest, t0)
        # floor / roof straight along the axis
        for sgn in (-1.0, 1.0) if fit in ("sealed",) else (-1.0,):
            a = R[:, 2] * sgn
            ext = (V - centre) @ a
            q = centre + a * (ext.max() + 1e-3)
            t0, f0 = _first_real_hit(model, q, a, tris, nrm_model, ignore)
            if t0 is None:
                if not cropped or _first_real_hit(model, q, a, model.tris, model.normals(), ignore)[0] is None:
                    breaks = True
            elif nrm_model[f0] @ a < 0:
                breaks = True
            else:
                thinnest = t0 if thinnest is None else min(thinnest, t0)
        return (None if thinnest is None else round(float(thinnest), 3)), breaks


    WARNING_TEXT = {
        "thin_cover": "The cover over the magnet is under two layers. It may break through.",
        "no_floor": "There is no printed layer under the pocket.",
        "tilted_face": "This face is tilted. An open pocket works, a sealed one does not.",
        "breaks_surface": "The pocket breaks out of the part somewhere. Move it or use a smaller magnet.",
        "by_object": "Print sequence is 'by object': layer pauses would stop the wrong object.",
        "pause_too_low": "The pause would be on the first layer. Raise the pocket.",
        "side_slot_needs_side_face": "Side slots go on an upright side face.",
    }


    def warning_text(code: str) -> str:
        if code.startswith("thin_wall:"):
            return f"Thinnest wall is {code.split(':', 1)[1]} mm. It may crack or show through."
        return WARNING_TEXT.get(code, code)


    def snap_to_surface(world_mesh: Mesh, point, normal, reach=5.0):
        """Project a point onto the mesh along -normal. Returns (point, normal) or (None, None)."""
        n = np.asarray(normal, float)
        start = np.asarray(point, float) + n * reach
        t, f = ray_hits(world_mesh, start, -n)
        if len(t) == 0:
            return None, None
        hit = start - n * t[0]
        return hit, world_mesh.normals()[f[0]]
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_plan = _module_plan()

# ==================================================================================================
# magforge/patterns.py
# ==================================================================================================

def _module_patterns():
    """Arrays (linear, circular, mirror) and mating pairs. All in world coordinates."""

    import math

    import numpy as np

    frame_from_normal = _mod_meshio.frame_from_normal


    def linear(point, normal, count, spacing, angle_deg=0.0, centred=False):
        R = frame_from_normal(normal)
        a = math.radians(angle_deg)
        d = R[:, 0] * math.cos(a) + R[:, 1] * math.sin(a)
        start = -(count - 1) / 2 * spacing if centred else 0.0
        return [np.asarray(point, float) + d * (start + i * spacing) for i in range(int(count))]


    def circular(centre, normal, count, radius, start_deg=0.0):
        R = frame_from_normal(normal)
        out = []
        for i in range(int(count)):
            a = math.radians(start_deg) + 2 * math.pi * i / count
            out.append(np.asarray(centre, float) + radius * (R[:, 0] * math.cos(a) + R[:, 1] * math.sin(a)))
        return out


    def grid(point, normal, nx, ny, sx, sy, angle_deg=0.0):
        R = frame_from_normal(normal)
        a = math.radians(angle_deg)
        u = R[:, 0] * math.cos(a) + R[:, 1] * math.sin(a)
        v = np.cross(R[:, 2], u)
        p0 = np.asarray(point, float) - u * (nx - 1) / 2 * sx - v * (ny - 1) / 2 * sy
        return [p0 + u * i * sx + v * j * sy for j in range(int(ny)) for i in range(int(nx))]


    def mirror(points_normals, plane_point, plane_normal):
        c = np.asarray(plane_point, float)
        m = np.asarray(plane_normal, float)
        m /= np.linalg.norm(m)
        out = []
        for p, n in points_normals:
            p = np.asarray(p, float)
            n = np.asarray(n, float)
            out.append((p - 2 * ((p - c) @ m) * m, n - 2 * (n @ m) * m))
        return out


    def mate_points(points_normals, src_bbox, dst_bbox, flip="x", dst_face="top"):
        """Map pockets from part A to its mate B. The mate is assumed to be printed with its mating face
        `dst_face` (top: facing up, bottom: on the bed), turned over about the given axis when assembled.
        XY positions are taken relative to each part's bounding-box centre."""
        sa = (np.asarray(src_bbox[0]) + np.asarray(src_bbox[1])) / 2
        sb = (np.asarray(dst_bbox[0]) + np.asarray(dst_bbox[1])) / 2
        out = []
        for p, n in points_normals:
            r = np.asarray(p, float) - sa
            if flip == "x":
                r[0] = -r[0]
            elif flip == "y":
                r[1] = -r[1]
            q = sb + r
            q[2] = dst_bbox[1][2] + 5 if dst_face == "top" else dst_bbox[0][2] - 5
            nn = np.array([0, 0, 1.0]) if dst_face == "top" else np.array([0, 0, -1.0])
            out.append((q, nn))
        return out


    def opposite(pole: str) -> str:
        return {"N": "S", "S": "N"}.get(pole, "")
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_patterns = _module_patterns()

# ==================================================================================================
# magforge/bom.py
# ==================================================================================================

def _module_bom():
    """Bill of materials and pause groups from the planned (and checked) pockets."""

    import csv
    import io

    group_pauses = _mod_layers.group_pauses


    def pause_groups(pockets: list[dict], include_missing: bool = False) -> list[dict]:
        """Sealed, unblocked pockets grouped by pause Z. Each group gets a number and a message.
        Pockets whose negative part is not in Orca yet are left out unless include_missing."""
        items = [p for p in pockets if p.get("fit") == "sealed" and p.get("pause_z") is not None and not p.get("blocked")
                 and (include_missing or p.get("status", "ok") != "missing")]
        groups = group_pauses(items, key="pause_z")
        total = len(groups)
        for i, g in enumerate(groups, start=1):
            g["number"] = i
            g["message"] = pause_message(g["items"], i, total)
            g["cavity_top"] = max(p["cavity_world"][1] for p in g["items"])
            g["objects"] = sorted({p["object_name"] for p in g["items"]})
            g["pending"] = [p["n"] for p in g["items"] if p.get("status") == "missing"]
        return groups


    def _count_by_label(items):
        out = {}
        for p in items:
            k = p["label"]
            out.setdefault(k, {"n": 0, "N": 0, "S": 0, "ids": []})
            q = p.get("instances", 1)
            out[k]["n"] += q
            up = p.get("pole_up", "")
            if up in ("N", "S"):
                out[k][up] += q
            out[k]["ids"].append(p["n"])
        return out


    def _ids(ids):
        ids = sorted(ids)
        if len(ids) > 2 and ids == list(range(ids[0], ids[-1] + 1)):
            return f"{ids[0]}–{ids[-1]}"
        return ", ".join(str(i) for i in ids)


    def pause_message(items, number, total) -> str:
        parts = []
        for label, c in _count_by_label(items).items():
            pol = []
            if c["N"]:
                pol.append(f"{c['N']} N side UP")
            if c["S"]:
                pol.append(f"{c['S']} S side UP")
            s = f"{c['n']} x {label}"
            if pol:
                s += " (" + ", ".join(pol) + ")"
            s += f" - magnet {_ids(c['ids'])}" if len(c["ids"]) == 1 else f" - magnets {_ids(c['ids'])}"
            parts.append(s)
        return f"MagForge pause {number}/{total}: insert " + "; ".join(parts)


    def bom(pockets: list[dict], magnets_by_id: dict, include_missing: bool = False) -> list[dict]:
        groups = pause_groups(pockets, include_missing)
        pause_of = {}
        for g in groups:
            for p in g["items"]:
                pause_of[p["n"]] = g
        rows = {}
        for p in pockets:
            if p.get("blocked") or (p.get("status") == "missing" and not include_missing):
                continue
            m = magnets_by_id.get(p["magnet_id"], {})
            key = (p["magnet_id"], p["fit"])
            r = rows.setdefault(key, {"magnet": p["label"], "shape": m.get("shape", ""), "grade": m.get("grade", ""),
                                      "material": m.get("material", ""), "fit": p["fit"], "qty": 0, "n_up": 0, "s_up": 0,
                                      "pockets": [], "pauses": set(), "objects": set(),
                                      "pull_kg_est": m.get("pull_kg_est")})
            q = p.get("instances", 1)
            r["qty"] += q
            if p.get("pole_up") == "N":
                r["n_up"] += q
            elif p.get("pole_up") == "S":
                r["s_up"] += q
            r["pockets"].append(p["n"])
            r["objects"].add(p["object_name"])
            g = pause_of.get(p["n"])
            if g:
                r["pauses"].add(f"#{g['number']} @ Z{g['z']:g}")
        out = []
        for r in rows.values():
            r["pockets"] = _ids(r["pockets"])
            r["pauses"] = ", ".join(sorted(r["pauses"])) or ("none (open)" if r["fit"] != "sealed" else "")
            r["objects"] = ", ".join(sorted(r["objects"]))
            pol = []
            if r["n_up"]:
                pol.append(f"{r['n_up']} N up")
            if r["s_up"]:
                pol.append(f"{r['s_up']} S up")
            r["polarity"] = ", ".join(pol)
            out.append(r)
        out.sort(key=lambda r: (r["fit"] != "sealed", r["magnet"]))
        return out


    FIELDS = ["magnet", "shape", "grade", "material", "qty", "fit", "polarity", "pauses", "pockets", "objects"]


    def to_csv(rows) -> str:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
        return buf.getvalue()


    def to_text(rows, groups) -> str:
        L = ["MagForge bill of materials", ""]
        total = sum(r["qty"] for r in rows)
        for r in rows:
            line = f"{r['qty']:>3} x {r['magnet']}  [{r['grade']} {r['material']}]  {r['fit']}"
            if r["polarity"]:
                line += f"  ({r['polarity']})"
            if r["pauses"]:
                line += f"  pause {r['pauses']}"
            L.append(line)
        L += ["", f"Total magnets: {total}", ""]
        if groups:
            L.append("Pauses:")
            for g in groups:
                L.append(f"  #{g['number']} at Z {g['z']:g} mm: {g['message']}")
        return "\n".join(L) + "\n"


    def gcode_comment_lines(rows, groups) -> list[str]:
        return ["MAGFORGE BOM: " + ln for ln in to_text(rows, groups).splitlines() if ln.strip()]
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_bom = _module_bom()

# ==================================================================================================
# magforge/coupon.py
# ==================================================================================================

def _module_coupon():
    """Calibration coupon: a strip of cells, each with one pocket at a stepped clearance, numbered with
    raised 7-segment digits so you can tell which one fitted best."""

    import numpy as np

    magnet_footprint = _mod_match.magnet_footprint
    Mesh, merge = _mod_meshio.Mesh, _mod_meshio.merge
    box = _mod_pocket.box
    cell, rect_polygon, regular_polygon = _mod_solids.cell, _mod_solids.rect_polygon, _mod_solids.regular_polygon

    SEGMENTS = {  # a b c d e f g
        "0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc",
        "8": "abcdefg", "9": "abcdfg",
    }


    def digit(ch, w=2.4, h=4.0, t=0.5, z=0.0, raise_=0.6, origin=(0, 0)) -> Mesh:
        ox, oy = origin
        segs = {
            "a": ((0, h), (w, h)), "b": ((w, h / 2), (w, h)), "c": ((w, 0), (w, h / 2)), "d": ((0, 0), (w, 0)),
            "e": ((0, 0), (0, h / 2)), "f": ((0, h / 2), (0, h)), "g": ((0, h / 2), (w, h / 2)),
        }
        parts = []
        for s in SEGMENTS[ch]:
            (x0, y0), (x1, y1) = segs[s]
            sx = abs(x1 - x0) + t
            sy = abs(y1 - y0) + t
            parts.append(box((sx, sy, raise_ + 0.02), (ox + (x0 + x1) / 2, oy + (y0 + y1) / 2, z + raise_ / 2 - 0.01)))
        return merge(parts)


    def number(text, z, origin, w=2.4, h=4.0, gap=1.0):
        parts = []
        x = origin[0]
        for ch in text:
            parts.append(digit(ch, w, h, z=z, origin=(x, origin[1])))
            x += w + gap
        return merge(parts)


    def coupon(magnet: dict, steps: list[float], fit: str = "press", clear_z: float = 0.15, sides: int = 96):
        """Returns (mesh, layout). layout: [{"n": 1, "clear": 0.05, "x": ...}, ...]."""
        kind, sizes, height = magnet_footprint(magnet)
        tol = float(magnet.get("tol", 0.05) or 0)
        depth = height + clear_z
        base = 1.2 if fit != "sealed" else 1.2
        H = depth + base
        big = max(sizes) + 2 * max(steps) + tol
        wall = max(2.0, 0.15 * big)
        cw = big + 2 * wall
        label = 6.0
        cd = big + 2 * wall + label
        parts, layout = [], []
        for i, c in enumerate(steps):
            cx = i * (cw - 0.02)
            if kind == "round":
                r = (sizes[0] + tol) / 2 + c
                hole = regular_polygon(r / np.cos(np.pi / sides), sides)
            else:
                hole = rect_polygon(sizes[0] + tol + 2 * c, sizes[1] + tol + 2 * c)
            outer = rect_polygon(cw, cd)
            # hole sits towards the back; the label strip is at the front (-y)
            hole = hole + np.array([0, label / 2])
            m = cell(outer, hole, H, depth, "blind", centre=(cx, 0))
            parts.append(m)
            txt = str(i + 1)
            tw = len(txt) * 2.4 + (len(txt) - 1) * 1.0
            parts.append(number(txt, H, (cx - tw / 2, -cd / 2 + 1.0)))
            layout.append({"n": i + 1, "clear": round(c, 3), "x": round(cx, 3)})
        return merge(parts), layout
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_coupon = _module_coupon()

# ==================================================================================================
# magforge/gcode_post.py
# ==================================================================================================

def _module_gcode_post():
    """G-code post-processing: put each magnet pause before the first layer that covers its cavity.

    Works on Orca's own markers (";LAYER_CHANGE", ";Z:", ";HEIGHT:"). Reads the settings from the
    CONFIG block Orca writes at the end of the file. Never runs twice on one file.
    """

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
        pause_layer_z = _mod_layers.pause_layer_z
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
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_gcode_post = _module_gcode_post()

# ==================================================================================================
# magforge/session.py
# ==================================================================================================

def _module_session():
    """MagForge's state and commands. No `orca` import: the host is an adapter object (see plugin.py and
    tests/fake_host.py) so all of this runs in tests.

    Host adapter methods used:
      storage() -> str                 plugin data folder
      model_snapshot(full: bool) -> list[dict]   (live.snapshot)
      config(key) -> str|None          resolved preset value
      printer_name() -> str ; filament_names() -> [str]
      project_path() -> str
      notify(level, text)              level: "info"|"warning"|"error"
      open_in_orca(paths) -> (ok, msg) ; reveal(path)
      set_printer_setting(key, value) -> (ok, msg)
    """

    import base64
    import json
    import math
    import os
    import re
    import threading
    import time
    import traceback

    import numpy as np

    bom_mod = _mod_bom
    detect_mod = _mod_detect
    live, patterns = _mod_live, _mod_patterns
    ClearanceStore, FIT_LABELS, coupon_steps, family = _mod_clearance.ClearanceStore, _mod_clearance.FIT_LABELS, _mod_clearance.coupon_steps, _mod_clearance.family
    make_coupon = _mod_coupon.coupon
    PAUSE_PRESETS = _mod_gcode_post.PAUSE_PRESETS
    Grid = _mod_layers.Grid
    Library, ValidationError = _mod_library.Library, _mod_library.ValidationError
    magnet_label, match_magnets, magnet_footprint = _mod_match.magnet_label, _mod_match.match, _mod_match.magnet_footprint
    Mesh, write_stl = _mod_meshio.Mesh, _mod_meshio.write_stl
    Pocket, plan_pocket, warning_text, snap_to_surface = _mod_plan.Pocket, _mod_plan.plan, _mod_plan.warning_text, _mod_plan.snap_to_surface

    VERSION = "1.2.0"
    CHUNK = 192 * 1024

    DEFAULT_SETTINGS = {
        "pause_mode": "auto",          # "auto": MagForge adds pauses to the G-code; "layer_only": tell me the layer
        "message": True,
        "park": False, "park_x": 10.0, "park_y": 10.0, "zhop": 5.0, "purge_mm": 0.0, "retract_mm": 1.0,
        "bom_comments": True,
        "cover": 1.0,
        "min_wall": 0.8,
        "default_fit": "press",
        "show_screw_holes": False,
        "dock_panel": True,
        "auto_voids": True,            # plan sealed voids found in models automatically
    }


    class CommandError(Exception):
        def __init__(self, code, detail=""):
            super().__init__(detail or code)
            self.code, self.detail = code, detail or code


    def _b64(a: np.ndarray) -> str:
        return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode("ascii")


    def _num(x, default=None):
        try:
            if x is None or x == "":
                return default
            if isinstance(x, (list, tuple)):
                x = x[0]
            s = str(x).split(",")[0].split(";")[0].strip().rstrip("%")
            return float(s)
        except (TypeError, ValueError):
            return default


    class Session:
        def __init__(self, host):
            self.host = host
            self.dir = host.storage()
            for sub in ("pockets", "exports", "coupons"):
                os.makedirs(os.path.join(self.dir, sub), exist_ok=True)
            self.lock = threading.RLock()
            self.library = Library(self.dir)
            self.clear = ClearanceStore(os.path.join(self.dir, "calibration.json"))
            self.settings = dict(DEFAULT_SETTINGS)
            self._load_json("settings.json", self.settings)
            self.plans = {}
            self._load_json("plan.json", self.plans)
            self.objects = []          # last snapshot
            self.world = {}            # object id -> world Mesh (model parts)
            self.cavities = {}         # object id -> [cavity dicts]
            self.unmatched = []
            self.blobs = {}            # mesh key -> bytes for chunked transfer
            self.last_report = None
            self.plan_version = 0

        # ---- persistence ---------------------------------------------------------
        def _load_json(self, name, target):
            try:
                with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
                    d = json.load(fh)
                if isinstance(d, dict):
                    target.update(d)
            except (OSError, ValueError):
                pass

        def _save_json(self, name, data):
            path = os.path.join(self.dir, name)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1, default=float)
            os.replace(tmp, path)

        def project_key(self):
            if threading.current_thread() is not threading.main_thread() and getattr(self, "_key", None):
                return self._key
            try:
                p = self.host.project_path() or ""
            except Exception:
                p = ""
            self._key = p or "(unsaved project)"
            return self._key

        @property
        def pockets(self) -> list[dict]:
            return self.plans.setdefault(self.project_key(), {"pockets": [], "next": 1})["pockets"]

        def _plan_rec(self):
            return self.plans.setdefault(self.project_key(), {"pockets": [], "next": 1})

        def save_plan(self):
            with self.lock:
                self.plan_version += 1
                # keep the 50 most recent projects
                if len(self.plans) > 50:
                    for k in list(self.plans)[:-50]:
                        self.plans.pop(k, None)
                self._save_json("plan.json", self.plans)

        # ---- printer facts -----------------------------------------------------------
        def printer(self) -> dict:
            h = self.host
            fil_names = []
            try:
                fil_names = list(h.filament_names() or [])
            except Exception:
                pass
            ftype = str(h.config("filament_type") or "PLA").split(";")[0].strip('"[] ')
            pause = h.config("machine_pause_gcode") or ""
            flavor = str(h.config("gcode_flavor") or "marlin").lower()
            seq = str(h.config("print_sequence") or "by layer").lower()
            out = {
                "printer": h.printer_name() or "(no printer)",
                "filament": fil_names[0] if fil_names else "",
                "filament_type": ftype,
                "filament_family": family(ftype),
                "pause_gcode": str(pause).replace("\\n", "\n"),
                "gcode_flavor": flavor,
                "print_sequence": seq,
                "sequential": seq.startswith("by object"),
                "layer_height": _num(h.config("layer_height"), 0.2),
                "first_layer": _num(h.config("initial_layer_print_height"), _num(h.config("layer_height"), 0.2)),
                "xy_hole_compensation": _num(h.config("xy_hole_compensation"), 0.0),
                "xy_contour_compensation": _num(h.config("xy_contour_compensation"), 0.0),
                "hole_to_polyhole": str(h.config("hole_to_polyhole") or "0").strip() in ("1", "true"),
                "pipeline_on": _pipeline_on(h),
                "raft_layers": int(_num(h.config("raft_layers"), 0) or 0),
                "line_width": _num(h.config("line_width"), 0.42) or 0.42,
                "bed": h.config("printable_area") or "",
            }
            out["warnings"] = []
            if not out["pause_gcode"].strip():
                out["warnings"].append({"code": "no_pause_gcode",
                                        "text": "Your printer profile has no pause G-code, so sealed magnets would not "
                                                "stop the printer. Use Fix pause G-code."})
            if out["sequential"]:
                out["warnings"].append({"code": "by_object",
                                        "text": "Print sequence is 'by object'. Sealed pockets are blocked because a "
                                                "layer pause would stop the wrong object."})
            if out["raft_layers"]:
                out["warnings"].append({"code": "raft", "text": "A raft is on. Sealed pockets are blocked (the raft "
                                                                "moves every layer up)."})
            if not out["pipeline_on"]:
                out["warnings"].append({"code": "pipeline_off",
                                        "text": "MagForge's pause step is off for this process preset, so sealed magnets "
                                                "get no pause. Turn it on once: Prepare > Process (Global) > Others > "
                                                "Slicing Pipeline Plugin > + Add plugin > MagForge pauses, then save the "
                                                "process preset."})
            if out["hole_to_polyhole"]:
                out["warnings"].append({"code": "polyhole", "text": "'Convert holes to polyholes' is on. Round pockets "
                                                                    "will print as polygons; calibrate with it on."})
            return out

        def grid(self, obj=None) -> Grid:
            pr = self.printer()
            return Grid(first=pr["first_layer"] or 0.2, h=pr["layer_height"] or 0.2)

        def clearance_for(self, fit, kind):
            pr = self.printer()
            return self.clear.lookup(pr["printer"], pr["filament"], pr["filament_type"], fit, kind)

        # ---- scene -------------------------------------------------------------------
        def refresh(self, full=False):
            objs = self.host.model_snapshot(full)
            with self.lock:
                self.objects = objs
                if full:
                    self.world = {}
                    for o in objs:
                        self.world[o["id"]] = live.object_mesh(o, ("model",), "world")
                self._rebind_objects()
                if full:
                    self._replan_moved()
                    self._update_existing()
                res = live.check_parts(self.pockets, objs)
                self.unmatched = res["unmatched"]
            return objs

        def _replan_moved(self):
            """An object was moved or turned on the bed: re-plan its pockets from their object-frame anchor."""
            ids = {o["id"]: o for o in self.objects}
            changed = False
            for i, p in enumerate(list(self.pockets)):
                o = ids.get(p["object_id"])
                a = p.get("anchor")
                if not o or not a or p.get("source") == "adopted":
                    continue
                inst = o["instances"][0]
                if np.allclose(np.asarray(a["inst"]), inst, atol=1e-5) and p.get("v") == VERSION:
                    continue  # not moved, and planned by this version
                pt = inst[:3, :3] @ np.asarray(a["point"]) + inst[:3, 3]
                nrm = _unit(np.linalg.inv(inst[:3, :3]).T @ np.asarray(a["normal"]))
                try:
                    m = self.library.get(p["magnet_id"])
                    q, _, _ = self._new_pocket(o["id"], p["magnet_id"], p["fit"], pt, nrm, p.get("options"),
                                               p.get("pole_out", ""), p.get("source", "added"), p.get("detected_id"),
                                               p.get("pair", ""))
                    q.n = p["n"]
                    d, world, obj = self._compute(q, m, o)
                    for k in ("status", "status_detail", "part", "stl", "filler", "resize", "note"):
                        if k in p:
                            d[k] = p[k]
                    self._write_stl(d, obj)
                    self.pockets[i] = d
                    changed = True
                except Exception:
                    p["warnings"] = list(p.get("warnings", [])) + ["replan_failed"]
            if changed:
                self.save_plan()
            return changed

        def _rebind_objects(self):
            """Object ids change between Orca sessions: rebind pockets by name when needed."""
            ids = {o["id"]: o for o in self.objects}
            by_name = {}
            for o in self.objects:
                by_name.setdefault(o["name"], o)
            for p in self.pockets:
                if p["object_id"] not in ids and p["object_name"] in by_name:
                    p["object_id"] = by_name[p["object_name"]]["id"]
                o = ids.get(p["object_id"]) or by_name.get(p["object_name"])
                p["instances"] = len(o["instances"]) if o else 1

        def _obj(self, oid):
            for o in self.objects:
                if o["id"] == oid:
                    return o
            raise CommandError("no_object", "That object is not on the plate any more. Press Reload.")

        def _world(self, oid) -> Mesh:
            if oid not in self.world or len(self.world[oid].F) == 0:
                o = self._obj(oid)
                self.world[oid] = live.object_mesh(o, ("model",), "world")
            return self.world[oid]

        def scene(self, refresh=True):
            objs = self.refresh(full=True) if refresh else self.objects
            self.blobs = {}
            try:
                self.auto_voids()
            except Exception:
                traceback.print_exc()
            out = []
            for o in objs:
                wm = self.world.get(o["id"])
                entry = {"id": o["id"], "name": o["name"], "instances": len(o["instances"]), "meshes": []}
                if wm is not None and len(wm.F):
                    key = f"o{o['id']}"
                    self._blob(key, wm)
                    lo, hi = wm.bbox()
                    entry["meshes"].append({"key": key, "kind": "model", "chunks": self._chunks(key),
                                            "tris": int(len(wm.F))})
                    entry["bbox"] = [lo.round(3).tolist(), hi.round(3).tolist()]
                for v in o["volumes"]:
                    if v["type"] == "negative" and len(v["F"]):
                        key = f"n{o['id']}_{v['index']}"
                        self._blob(key, live.volume_mesh(o, v, "world"))
                        entry["meshes"].append({"key": key, "kind": "negative", "name": v["name"],
                                                "chunks": self._chunks(key)})
                out.append(entry)
            return {"objects": out, "pockets": self.pocket_rows(), "unmatched": self.unmatched}

        def _blob(self, key, mesh: Mesh):
            V = mesh.V.astype(np.float32)
            F = mesh.F.astype(np.uint32)
            self.blobs[key] = (struct_pack(len(V), len(F)) + V.tobytes() + F.tobytes())

        def _chunks(self, key):
            return max(1, math.ceil(len(self.blobs[key]) / CHUNK))

        def chunk(self, key, i):
            b = self.blobs.get(key)
            if b is None:
                raise CommandError("stale", "The 3D data is out of date. Press Reload.")
            part = b[i * CHUNK:(i + 1) * CHUNK]
            return {"key": key, "i": i, "chunks": self._chunks(key), "data": base64.b64encode(part).decode("ascii")}

        # ---- detection -----------------------------------------------------------------
        def detect(self, object_id=None, progress=None):
            if not self.world:
                self.refresh(full=True)
            targets = [o for o in self.objects if object_id in (None, "all", o["id"])]
            pr = self.printer()
            all_res = []
            mags = self.library.all()
            for o in targets:
                wm = self._world(o["id"])
                cavs = detect_mod.detect(wm, progress=progress)
                if not self.settings.get("show_screw_holes"):
                    cavs = [c for c in cavs if not c.get("maybe_screw_hole")]
                for c in cavs:
                    c["object_id"] = o["id"]
                    c["object_name"] = o["name"]
                    c["label"] = detect_mod.describe(c)
                    res = match_magnets(c, mags, self.clearance_for, pr["xy_hole_compensation"])
                    c["best"] = _best(res)
                    c["fit"] = res["fit"]
                    c["counts"] = {k: len(res[k]) for k in ("snug", "loose", "tight")}
                # group identical holes
                groups = {}
                for c in cavs:
                    gkey = (c["kind"], c["ends"], round(c.get("size_key", 0), 1), round(c["depth"], 1))
                    groups.setdefault(gkey, []).append(c["id"])
                for c in cavs:
                    gkey = (c["kind"], c["ends"], round(c.get("size_key", 0), 1), round(c["depth"], 1))
                    c["group"] = groups[gkey]
                self.cavities[o["id"]] = cavs
                all_res.append({"object_id": o["id"], "object_name": o["name"], "cavities": cavs})
            auto = self.auto_voids()
            return {"objects": all_res, "printer": pr, "auto_added": [p["n"] for p in auto]}

        def matches(self, object_id, cavity_id, fit=None, limit=12):
            c = self._cavity(object_id, cavity_id)
            pr = self.printer()
            res = match_magnets(c, self.library.all(), self.clearance_for, pr["xy_hole_compensation"], fit=fit,
                                limit=limit)
            for k in ("snug", "loose", "tight"):
                for r in res[k]:
                    r["magnet_id"] = r["magnet"]["id"]
                    r["magnet"] = {"id": r["magnet"]["id"], "shape": r["magnet"]["shape"], "grade": r["magnet"].get("grade"),
                                   "pull_kg_est": r["magnet"].get("pull_kg_est")}
            return res

        def _cavity(self, object_id, cavity_id):
            for c in self.cavities.get(object_id, []):
                if c["id"] == cavity_id:
                    return c
            raise CommandError("no_cavity", "Run Detect again: that hole is no longer in the list.")

        # ---- pockets ---------------------------------------------------------------------
        def _new_pocket(self, object_id, magnet_id, fit, point, normal, options=None, pole="", source="added",
                        detected_id=None, pair=""):
            m = self.library.get(magnet_id)
            if not m:
                raise CommandError("no_magnet", "Pick a magnet first.")
            if fit not in FIT_LABELS:
                raise CommandError("bad_fit", f"Unknown fit {fit!r}.")
            o = self._obj(object_id)
            rec = self._plan_rec()
            opts = dict(options or {})
            opts.setdefault("cover", self.settings["cover"])
            p = Pocket(n=rec["next"], object_id=o["id"], object_name=o["name"], magnet_id=m["id"],
                       label=_short_label(m), fit=fit, shape="", point=[float(x) for x in point],
                       normal=[float(x) for x in normal], options=opts, pole_out=pole or "", source=source,
                       detected_id=detected_id, pair=pair)
            return p, m, o

        def _compute(self, p: Pocket, m, o):
            pr = self.printer()
            inst = o["instances"][0]
            inv = np.linalg.inv(inst)
            anchor = {"point": (inv[:3, :3] @ np.asarray(p.point) + inv[:3, 3]).tolist(),
                      # normals map with the inverse transpose; object -> world uses inv(A).T, so back is A.T
                      "normal": _unit(inst[:3, :3].T @ np.asarray(p.normal)).tolist(),
                      "inst": np.asarray(inst).round(6).tolist()}
            kind = magnet_footprint(m)[0]
            cl = self.clearance_for(p.fit, kind)
            p, world, obj = plan_pocket(p, m, cl, self.grid(o), o["instances"][0], self._world(o["id"]),
                                        hole_comp=pr["xy_hole_compensation"],
                                        min_wall=self.settings["min_wall"], sequential=pr["sequential"])
            if p.fit == "sealed" and pr["raft_layers"]:
                p.blocked = p.blocked or "raft"
            d = p.to_dict()
            d["v"] = VERSION
            d["anchor"] = anchor
            d["pole_up"] = p.pole_up
            d["clearance"] = cl.to_dict()
            d["instances"] = len(o["instances"])
            d["warning_text"] = [warning_text(w) for w in p.warnings]
            d.setdefault("status", "missing")
            d.setdefault("status_detail", "not added in Orca yet")
            d["blocked_text"] = warning_text(p.blocked) if p.blocked else ""
            if p.blocked == "raft":
                d["blocked_text"] = "A raft is on: sealed pockets need it off."
            return d, world, obj

        def preview(self, a):
            p, m, o = self._new_pocket(a["object_id"], a["magnet_id"], a.get("fit", "press"), a["point"], a["normal"],
                                       a.get("options"), a.get("pole", ""))
            d, world, _ = self._compute(p, m, o)
            if world is not None:
                d["mesh"] = {"v": _b64(world.V.astype(np.float32)), "f": _b64(world.F.astype(np.uint32))}
            return d

        def add(self, a):
            p, m, o = self._new_pocket(a["object_id"], a["magnet_id"], a.get("fit", "press"), a["point"], a["normal"],
                                       a.get("options"), a.get("pole", ""), a.get("source", "added"),
                                       a.get("detected_id"), a.get("pair", ""))
            d, world, obj = self._compute(p, m, o)
            if p.blocked:
                raise CommandError("blocked", d["blocked_text"])
            with self.lock:
                rec = self._plan_rec()
                rec["next"] += 1
                self.pockets.append(d)
            self._write_stl(d, obj)
            self.save_plan()
            return d

        def _write_stl(self, d, obj_mesh: Mesh):
            """The STL is in object coordinates, moved so its bounding-box centre is the origin: load it as a
            negative part and set its position to card.stl_position."""
            if obj_mesh is None:
                return
            lo, hi = obj_mesh.bbox()
            path = os.path.join(self.dir, "pockets", f"pocket-{d['n']:03d}.stl")
            write_stl(path, obj_mesh.translated(-(lo + hi) / 2), d["card"]["name"])
            d["stl"] = path

        def update(self, n, changes):
            old = self._pocket(n)
            merged = dict(old)
            for k in ("magnet_id", "fit", "point", "normal", "pole_out", "pair"):
                if k in changes:
                    merged[k] = changes[k]
            opts = dict(old.get("options", {}))
            opts.update(changes.get("options") or {})
            p, m, o = self._new_pocket(merged["object_id"], merged["magnet_id"], merged["fit"], merged["point"],
                                       merged["normal"], opts, merged.get("pole_out", ""), old.get("source", "added"),
                                       old.get("detected_id"), merged.get("pair", ""))
            p.n = n
            d, world, obj = self._compute(p, m, o)
            if p.blocked:
                raise CommandError("blocked", d["blocked_text"])
            with self.lock:
                lst = self.pockets
                lst[[i for i, q in enumerate(lst) if q["n"] == n][0]] = d
            self._write_stl(d, obj)
            self.save_plan()
            return d

        def delete(self, ns):
            ns = set(ns if isinstance(ns, list) else [ns])
            with self.lock:
                rec = self._plan_rec()
                for p in rec["pockets"]:
                    if p["n"] in ns and p.get("obj_cavity") and p.get("fit") == "sealed":
                        # remember it, so automatic planning does not add it again
                        rec.setdefault("dismissed", []).append({"object": p["object_name"],
                                                                "centre": p["obj_cavity"]["centre"]})
                rec["pockets"] = [p for p in rec["pockets"] if p["n"] not in ns]
            self.save_plan()
            return {"deleted": sorted(ns)}

        def _pocket(self, n):
            for p in self.pockets:
                if p["n"] == n:
                    return p
            raise CommandError("no_pocket", f"Pocket {n} is not in the plan.")

        def pocket_rows(self):
            return [{k: v for k, v in p.items() if k != "mesh"} for p in self.pockets]

        # ---- from detection: use or resize a detected hole ----------------------------------
        def use_hole(self, a):
            """Put a magnet into detected hole(s). Bigger than the hole: a negative part of the new size.
            Smaller: a filler (normal part, the old hole + 0.05 mm) plus the new negative part.
            Same size: nothing to cut; the hole is listed so it gets a pause (sealed) and shows in the BOM."""
            oid = a["object_id"]
            ids = a.get("cavity_ids") or [a["cavity_id"]]
            if a.get("all_matching"):
                c0 = self._cavity(oid, ids[0])
                ids = list(c0["group"])
            out = []
            for cid in ids:
                c = self._cavity(oid, cid)
                fit = a.get("fit") or ("sealed" if c["ends"] == "enclosed" else self.settings["default_fit"])
                od = np.asarray(c["open_dir"], float)
                if c["ends"] == "enclosed":
                    # sealed void: the "surface" is the model's top above the void
                    wm = self._world(oid)
                    hit, n = snap_to_surface(wm, np.asarray(c["centre"]) + od * 200, od, reach=0.0)
                    point = hit if hit is not None else np.asarray(c["opening"])
                    normal = np.array([0, 0, 1.0])
                    fit = "sealed"
                else:
                    point, normal = np.asarray(c["opening"]), od
                m = self.library.get(a["magnet_id"])
                if not m:
                    raise CommandError("no_magnet", "Pick a magnet first.")
                pr = self.printer()
                # same judgement as Detect: snug = use the hole as it is, too tight = enlarge, loose = shrink
                res = match_magnets(c, [m], self.clearance_for, pr["xy_hole_compensation"], fit=fit, limit=1)
                verdict = next((k for k in ("snug", "loose", "tight") if res[k]), "tight")
                action = {"snug": "fits", "tight": "enlarge", "loose": "shrink"}[verdict]
                if action == "fits":
                    out.append(self._existing_hole(oid, c, m, fit, a.get("pole", ""), res["snug"][0]))
                    continue
                opts = dict(a.get("options") or {})
                if action in ("shrink", "fits"):
                    # the old hole will be filled (or is the pocket): the wall check treats it as material
                    opts["_old_hole"] = {"centre": c["centre"], "axis": c["axis"], "half": c["depth"] / 2,
                                         "r": (c.get("d_fit") or c.get("d_usable") or max(c.get("length", 0), c.get("width", 0))) / 2}
                if fit == "sealed" and c["ends"] == "enclosed":
                    # keep the existing void height position: cover = distance from void top to surface
                    opts["cover"] = max(0.4, float(point[2]) - (float(c["centre"][2]) + c["depth"] / 2))
                d = self.add({"object_id": oid, "magnet_id": a["magnet_id"], "fit": fit, "point": point.tolist(),
                              "normal": np.asarray(normal).tolist(), "options": opts, "pole": a.get("pole", ""),
                              "source": "resize", "detected_id": cid})
                d["resize"] = action
                if action == "shrink":
                    d["filler"] = self._filler_card(oid, c)
                self._replace(d)
                out.append(d)
            return {"pockets": out}

        def _existing_hole(self, oid, c, m, fit, pole, match_row, auto=False):
            """The magnet fits a hole that is already in the model: nothing to add in Orca. The pocket is
            planned straight away (status ok) so it counts in the BOM and, when sealed, gets its pause.
            `c` is the cavity in world coordinates; it is also kept in object coordinates so the pocket
            follows the object when it is moved or turned."""
            pause_layer_z = _mod_layers.pause_layer_z
            o = self._obj(oid)
            sealed = c["ends"] == "enclosed"
            fit = "sealed" if sealed else (fit if fit in ("press", "glue") else "press")
            bottom, top = _span_z(c)
            flip = {"N": "S", "S": "N"}
            pole_up = pole if (pole and float(c["open_dir"][2]) >= 0) else flip.get(pole, "")
            pocket = {"n": self._plan_rec()["next"], "object_id": o["id"], "object_name": o["name"], "magnet_id": m["id"],
                      "label": _short_label(m), "fit": fit, "shape": c["kind"], "point": list(c["opening"]),
                      "normal": list(c["open_dir"]), "options": {}, "pole_out": pole, "pair": "", "source": "existing",
                      "detected_id": c["id"], "face": "top", "warnings": [], "blocked": "",
                      "card": {"existing": True, "name": f"hole {c['id']} in {o['name']}"},
                      "footprint": [round(c.get("d_usable") or c.get("length", 0), 3)], "depth": round(c["depth"], 3),
                      "instances": len(o["instances"]), "pole_up": pole_up, "warning_text": [], "blocked_text": "",
                      "status": "ok", "status_detail": "the hole is already in the model", "resize": "fits",
                      "clearance": {"xy": match_row["clear"], "z": 0, "source": "measured"},
                      "cavity_world": [round(bottom, 4), round(top, 4)] if sealed else None, "pause_z": None,
                      "cover": None, "v": VERSION, "auto": bool(auto), "obj_cavity": _cavity_to(c, np.linalg.inv(o["instances"][0]))}
            if auto:
                pocket["card"]["name"] = f"sealed void in {o['name']}"
                if match_row.get("verdict") != "snug":
                    pocket["warning_text"] = [f"Best magnet found is {match_row.get('verdict', 'not a snug fit')} "
                                              f"({match_row['clear']:+.2f} mm per side). Check it, or pick another magnet."]
            if sealed:
                if self.printer()["sequential"]:
                    pocket["blocked"], pocket["blocked_text"] = "by_object", warning_text("by_object")
                pocket["pause_z"] = pause_layer_z(top, grid=self.grid(o))
            with self.lock:
                self._plan_rec()["next"] += 1
                self.pockets.append(pocket)
            self.save_plan()
            return pocket

        def _update_existing(self):
            """Pockets that use a hole already in the model: recompute their world cavity and pause from the
            object-frame cavity, so turning or moving the object keeps the pause right."""
            pause_layer_z = _mod_layers.pause_layer_z
            ids = {o["id"]: o for o in self.objects}
            for p in self.pockets:
                co = p.get("obj_cavity")
                o = ids.get(p["object_id"])
                if p.get("source") != "existing" or not co or not o:
                    continue
                cw = _cavity_to(co, o["instances"][0])
                p["point"], p["normal"] = cw["opening"], cw["open_dir"]
                p["instances"] = len(o["instances"])
                if p["fit"] == "sealed":
                    bottom, top = _span_z(cw)
                    p["cavity_world"] = [round(bottom, 4), round(top, 4)]
                    p["pause_z"] = pause_layer_z(top, grid=self.grid(o))

        def auto_voids(self, progress=None) -> list:
            """Plan every sealed void found in the models on the plate (setting "auto_voids"). Voids that are
            already planned, or that the user deleted, are left alone. Returns the new pockets."""
            if not self.settings.get("auto_voids", True):
                return []
            rec = self._plan_rec()
            dismissed = rec.setdefault("dismissed", [])
            if not hasattr(self, "_void_cache"):
                self._void_cache = {}
            pr = self.printer()
            mags = self.library.all()
            added = []
            for o in self.objects:
                mesh = live.object_mesh(o, ("model",), "object")
                if len(mesh.F) == 0:
                    continue
                key = (len(mesh.V), len(mesh.F), round(float(mesh.V.sum()), 2))
                cav_obj = self._void_cache.get(key)
                if cav_obj is None:
                    cav_obj = [c for c in detect_mod.detect(mesh) if c["ends"] == "enclosed"]
                    self._void_cache[key] = cav_obj
                    if len(self._void_cache) > 200:
                        self._void_cache.pop(next(iter(self._void_cache)))
                inst = o["instances"][0]
                for c in cav_obj:
                    centre = np.asarray(c["centre"], float)
                    taken = any(p["object_id"] == o["id"] and p.get("obj_cavity") and
                                np.linalg.norm(np.asarray(p["obj_cavity"]["centre"]) - centre) < 1.0 for p in self.pockets)
                    gone = any(d.get("object") == o["name"] and np.linalg.norm(np.asarray(d["centre"]) - centre) < 1.0
                               for d in dismissed)
                    cw = _cavity_to(c, inst)
                    if not taken:
                        # also any sealed pocket already at this spot (older plans, or one placed by hand)
                        lo_w, hi_w = _span_z(cw)
                        for p in self.pockets:
                            cv = p.get("cavity_world")
                            if p["object_id"] != o["id"] or not cv:
                                continue
                            near = np.linalg.norm(np.asarray(p["point"][:2], float) - np.asarray(cw["centre"][:2])) < \
                                max(2.0, (cw.get("d_fit") or cw.get("length") or 4) / 2)
                            if near and cv[0] < hi_w + 0.2 and cv[1] > lo_w - 0.2:
                                taken = True
                                break
                    if taken or gone:
                        continue
                    cw["object_id"], cw["object_name"] = o["id"], o["name"]
                    res = match_magnets(cw, mags, self.clearance_for, pr["xy_hole_compensation"], fit="sealed", limit=3)
                    best = _best(res)
                    if not best:
                        continue
                    row = next(r for k in ("snug", "loose", "tight") for r in res[k] if r["magnet"]["id"] == best["magnet_id"])
                    m = self.library.get(best["magnet_id"])
                    added.append(self._existing_hole(o["id"], cw, m, "sealed", "", row, auto=True))
            return added

        def restore_dismissed(self):
            self._plan_rec()["dismissed"] = []
            self.save_plan()
            return {"added": len(self.auto_voids())}

        def _filler_card(self, oid, c):
            o = self._obj(oid)
            inv = np.linalg.inv(o["instances"][0])
            centre = inv[:3, :3] @ np.asarray(c["centre"]) + inv[:3, 3]
            axis_obj = inv[:3, :3] @ np.asarray(c["axis"])
            axis_obj /= np.linalg.norm(axis_obj)
            rotation_between = _mod_meshio.rotation_between
            euler_xyz = _mod_plan.euler_xyz
            R = rotation_between([0, 0, 1], axis_obj)
            if c["kind"] in ("round", "hex", "sphere"):
                d = (c.get("d_fit") or c["d_usable"]) + 0.1
                size = [d, d, c["depth"] - 0.02]
                prim = "Cylinder"
            else:
                size = [c.get("length", 0) + 0.1, c.get("width", 0) + 0.1, c["depth"] - 0.02]
                prim = "Cube"
            return {"primitive": prim, "type": "Part", "size": [round(x, 3) for x in size],
                    "position": [round(float(x), 3) for x in centre], "rotation": list(euler_xyz(R)),
                    "name": f"MagForge filler #{c['id']}"}

        def _replace(self, d):
            lst = self.pockets
            for i, q in enumerate(lst):
                if q["n"] == d["n"]:
                    lst[i] = d
            self.save_plan()

        def adopt(self, a):
            """Use a negative part the user made themselves as a magnet pocket."""
            o = self._obj(a["object_id"])
            vol = next((v for v in o["volumes"] if v["type"] == "negative" and v["name"] == a["part"]), None)
            if vol is None:
                raise CommandError("no_part", "That negative part is gone. Press Reload.")
            meas = live.measure_negative(o, vol)
            wm = self._world(o["id"])
            top = float(meas["hi"][2])
            c = meas["centre"]
            hit, n = snap_to_surface(wm, [c[0], c[1], top + 200], [0, 0, 1], reach=0.0)
            enclosed = hit is not None and float(hit[2]) > top + 0.05
            m = self.library.get(a["magnet_id"])
            pocket = {"n": self._plan_rec()["next"], "object_id": o["id"], "object_name": o["name"], "magnet_id": m["id"],
                      "label": _short_label(m), "fit": "sealed" if enclosed else "press", "shape": "custom",
                      "point": c.tolist(), "normal": [0, 0, 1.0], "options": {}, "pole_out": a.get("pole", ""),
                      "pair": "", "source": "adopted", "detected_id": None, "face": "top",
                      "cavity_world": [float(meas["lo"][2]), top] if enclosed else None, "pause_z": None,
                      "cover": (float(hit[2]) - top) if enclosed else None, "warnings": [], "blocked": "",
                      "card": {"name": vol["name"], "adopted": True}, "footprint": np.sort(meas["size"])[::-1][:2].round(3).tolist(),
                      "depth": float(meas["hi"][2] - meas["lo"][2]), "instances": len(o["instances"]),
                      "pole_up": a.get("pole", ""), "warning_text": [], "blocked_text": "", "part": vol["name"],
                      "status": "ok", "status_detail": "your own negative part"}
            if enclosed:
                pause_layer_z = _mod_layers.pause_layer_z
                pocket["pause_z"] = pause_layer_z(top, grid=self.grid(o))
            with self.lock:
                self._plan_rec()["next"] += 1
                self.pockets.append(pocket)
            self.save_plan()
            return pocket

        # ---- patterns and mates -------------------------------------------------------------
        def pattern(self, a):
            base = self._pocket(a["n"])
            wm = self._world(base["object_id"])
            pt, nrm = np.asarray(base["point"]), np.asarray(base["normal"])
            kind = a["type"]
            if kind == "linear":
                pts = patterns.linear(pt, nrm, int(a["count"]), float(a["spacing"]), float(a.get("angle", 0)))[1:]
                pn = [(q, nrm) for q in pts]
            elif kind == "grid":
                pts = patterns.grid(pt, nrm, int(a["nx"]), int(a["ny"]), float(a["sx"]), float(a["sy"]), float(a.get("angle", 0)))
                pn = [(q, nrm) for q in pts if np.linalg.norm(q - pt) > 1e-6]
            elif kind == "circular":
                centre = np.asarray(a.get("centre") or self._face_centre(base), float)
                r = float(a.get("radius") or np.linalg.norm((pt - centre) - nrm * ((pt - centre) @ nrm)))
                pts = patterns.circular(centre, nrm, int(a["count"]), r, float(a.get("start", 0)))
                pn = [(q, nrm) for q in pts if np.linalg.norm(q - pt) > 0.05]
            elif kind == "mirror":
                o = self._obj(base["object_id"])
                lo, hi = wm.bbox()
                c = (lo + hi) / 2
                axis = {"x": [1, 0, 0], "y": [0, 1, 0]}[a.get("axis", "x")]
                pn = patterns.mirror([(pt, nrm)], c, axis)
            else:
                raise CommandError("bad_pattern", kind)
            made, skipped = [], 0
            for q, n in pn:
                hit, hn = snap_to_surface(wm, q, n, reach=3.0)
                if hit is None or hn @ n < math.cos(math.radians(5)):
                    skipped += 1
                    continue
                pole = base.get("pole_out", "")
                if a.get("alternate") and pole:
                    pole = pole if len(made) % 2 else patterns.opposite(pole)
                try:
                    made.append(self.add({"object_id": base["object_id"], "magnet_id": base["magnet_id"], "fit": base["fit"],
                                          "point": hit.tolist(), "normal": n.tolist() if hasattr(n, "tolist") else list(n),
                                          "options": base.get("options"), "pole": pole, "source": "pattern"}))
                except CommandError:
                    skipped += 1
            return {"pockets": made, "skipped": skipped}

        def _face_centre(self, p):
            wm = self._world(p["object_id"])
            lo, hi = wm.bbox()
            c = (lo + hi) / 2
            n = np.asarray(p["normal"])
            pt = np.asarray(p["point"])
            return c + n * ((pt - c) @ n)

        def mate(self, a):
            src = [self._pocket(n) for n in a["ns"]] if a.get("ns") else [p for p in self.pockets
                                                                          if p["object_id"] == a["src"]]
            if not src:
                raise CommandError("nothing", "Add pockets to the first part first.")
            wa, wb = self._world(src[0]["object_id"]), self._world(a["dst"])
            pairs = patterns.mate_points([(p["point"], p["normal"]) for p in src], wa.bbox(), wb.bbox(),
                                         a.get("flip", "x"), a.get("face", "top"))
            group = a.get("pair") or f"pair-{int(time.time()) % 100000}"
            made, skipped = [], 0
            for p, (q, n) in zip(src, pairs):
                hit, hn = snap_to_surface(wb, q, n, reach=0.0)
                if hit is None:
                    skipped += 1
                    continue
                if not p.get("pole_out"):
                    p["pole_out"] = "N"
                p["pair"] = group
                pole = patterns.opposite(p["pole_out"]) if a.get("attract", True) else p["pole_out"]
                try:
                    made.append(self.add({"object_id": a["dst"], "magnet_id": p["magnet_id"], "fit": a.get("fit") or p["fit"],
                                          "point": hit.tolist(), "normal": list(n), "options": p.get("options"),
                                          "pole": pole, "source": "mate", "pair": group}))
                except CommandError:
                    skipped += 1
            for p in src:
                self.update(p["n"], {"pole_out": p["pole_out"], "pair": group})
            return {"pockets": made, "skipped": skipped, "pair": group}

        # ---- pauses, BOM ---------------------------------------------------------------------
        def pause_groups(self, include_missing=False):
            live_pockets = [dict(p, pole_up=p.get("pole_up", "")) for p in self.pockets]
            return bom_mod.pause_groups(live_pockets, include_missing)

        def gcode_plan(self) -> dict:
            """What the G-code step needs. Called from the slicing thread: plain data only."""
            with self.lock:
                groups = self.pause_groups()
                rows = bom_mod.bom(self.pockets, {m["id"]: m for m in self.library.all()})
                s = dict(self.settings)
            return {
                "version": self.plan_version,
                "pauses": [{"cavity_top": g["cavity_top"], "message": g["message"], "objects": g["objects"],
                            "items": [p["n"] for p in g["items"]]} for g in groups],
                "options": {"mode": s["pause_mode"], "park": s["park"], "park_x": s["park_x"], "park_y": s["park_y"],
                            "zhop": s["zhop"], "purge_mm": s["purge_mm"], "retract_mm": s["retract_mm"],
                            "message": s["message"], "bom_comments": s["bom_comments"]},
                "bom_lines": bom_mod.gcode_comment_lines(rows, groups) if rows else [],
            }

        def on_plate(self):
            """Pockets whose object is on the plate (all of them before the plate has been read)."""
            ids = {o["id"] for o in self.objects}
            return [p for p in self.pockets if not ids or p["object_id"] in ids]

        def bom(self):
            """The plan for this plate (pockets not yet added in Orca included, and flagged)."""
            here = self.on_plate()
            live_pockets = [dict(p, pole_up=p.get("pole_up", "")) for p in here]
            groups = bom_mod.pause_groups(live_pockets, True)
            rows = bom_mod.bom(here, {m["id"]: m for m in self.library.all()}, include_missing=True)
            return {"rows": rows, "pauses": [{"number": g["number"], "z": g["z"], "message": g["message"],
                                              "layer": self._layer_no(g["z"]), "objects": g["objects"],
                                              "pending": g["pending"]} for g in groups],
                    "missing": [p["n"] for p in here if p.get("status") == "missing"],
                    "total": sum(r["qty"] for r in rows)}

        def _layer_no(self, z):
            g = self.grid()
            return int(round((z - g.first) / g.h)) + 1

        def export_bom(self, fmt):
            b = self.bom()
            groups = self.pause_groups(include_missing=True)
            text = bom_mod.to_csv(b["rows"]) if fmt == "csv" else bom_mod.to_text(b["rows"], groups)
            name = f"magforge-bom-{time.strftime('%Y%m%d-%H%M%S')}.{'csv' if fmt == 'csv' else 'txt'}"
            path = os.path.join(self.dir, "exports", name)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            return {"path": path, "text": text, "name": name}

        # ---- calibration ----------------------------------------------------------------------
        def make_coupon(self, a):
            m = self.library.get(a["magnet_id"])
            if not m:
                raise CommandError("no_magnet", "Pick a magnet first.")
            fit = a.get("fit", "press")
            kind = magnet_footprint(m)[0]
            cl = self.clearance_for(fit, kind)
            pr = self.printer()
            steps = coupon_steps(cl.xy, int(a.get("count", 9)), float(a.get("step", 0.05)))
            model_steps = [s - pr["xy_hole_compensation"] for s in steps]
            mesh, layout = make_coupon(m, model_steps, fit, cl.z)
            for row, s in zip(layout, steps):
                row["clear"] = s
            name = f"MagForge coupon {_short_label(m).replace('×', 'x')} {fit}.stl"
            path = os.path.join(self.dir, "coupons", name)
            write_stl(path, mesh, "MagForge coupon")
            loaded, msg = (False, "")
            if a.get("load", True):
                try:
                    loaded, msg = self.host.open_in_orca([path])
                except Exception as exc:  # never fatal
                    loaded, msg = False, str(exc)
            return {"path": path, "layout": layout, "loaded": loaded, "load_msg": msg, "fit": fit, "kind": kind,
                    "magnet": _short_label(m), "target": cl.to_dict()}

        def save_calibration(self, a):
            pr = self.printer()
            self.clear.set_calibrated(pr["printer"], pr["filament"], pr["filament_type"], a["fit"], a["kind"],
                                      float(a["clear"]), a.get("z"))
            return {"saved": True, "clearances": self.clearance_table()}

        def clearance_table(self):
            out = {}
            for fit in FIT_LABELS:
                out[fit] = {k: self.clearance_for(fit, k).to_dict() for k in ("round", "rect")}
            return out

        # ---- pause G-code fix -----------------------------------------------------------------
        def pause_presets(self):
            pr = self.printer()
            fl = pr["gcode_flavor"]
            key = "klipper" if "klipper" in fl else "bambu" if "bambu" in fl or "bbl" in fl else \
                "reprapfirmware" if "reprap" in fl else "marlin"
            return {"flavor": fl, "suggested": key, "presets": PAUSE_PRESETS, "current": pr["pause_gcode"]}

        def set_pause_gcode(self, value):
            value = (value or "").strip()
            if not value:
                raise CommandError("empty", "Pick or type a pause command.")
            ok, msg = self.host.set_printer_setting("machine_pause_gcode", value)
            return {"ok": ok, "message": msg}

        # ---- STL helpers ------------------------------------------------------------------------
        def pattern_stl(self, ns):
            """One STL with several pockets (same object), for a single Load."""
            ps = [self._pocket(n) for n in ns]
            oid = ps[0]["object_id"]
            if any(p["object_id"] != oid for p in ps):
                raise CommandError("mixed", "Pick pockets on one object.")
            read_stl, mmerge = _mod_meshio.read_stl, _mod_meshio.merge
            meshes = []
            for p in ps:
                if not p.get("stl") or not os.path.exists(p["stl"]):
                    raise CommandError("no_stl", f"Pocket {p['n']} has no STL. Edit it once to make one.")
                c = np.asarray(p["card"]["stl_position"], float)
                meshes.append(read_stl(p["stl"]).translated(c))
            m = mmerge(meshes)
            lo, hi = m.bbox()
            path = os.path.join(self.dir, "pockets", f"pockets-{'-'.join(str(n) for n in ns[:6])}.stl")
            write_stl(path, m.translated(-(lo + hi) / 2), "MagForge pockets")
            return {"path": path, "position": [round(float(x), 3) for x in (lo + hi) / 2]}


    def _span_z(c) -> tuple:
        """Lowest and highest Z a cavity reaches (world frame)."""
        cz = float(c["centre"][2])
        az = abs(float(c["axis"][2]))
        if c["kind"] == "sphere":
            r_side, half = (c.get("d_fit") or c["d_usable"]) / 2, 0.0
        elif c["kind"] in ("round", "hex"):
            r_side, half = (c.get("d_fit") or c["d_usable"]) / 2, c["depth"] / 2
        else:
            r_side, half = math.hypot(c.get("length", 0), c.get("width", 0)) / 2, c["depth"] / 2
        reach = az * half + r_side * math.sqrt(max(0.0, 1 - az * az))
        return cz - reach, cz + reach


    def _cavity_to(c, M) -> dict:
        """A cavity dict moved by a 4x4 matrix (points moved, directions turned). Sizes are kept."""
        M = np.asarray(M, float)
        R = M[:3, :3] / np.cbrt(max(abs(np.linalg.det(M[:3, :3])), 1e-12))
        out = dict(c)
        for k in ("centre", "opening", "floor"):
            if k in c:
                out[k] = (M[:3, :3] @ np.asarray(c[k], float) + M[:3, 3]).round(5).tolist()
        for k in ("axis", "open_dir", "u", "v", "xdir"):
            if k in c:
                d = R @ np.asarray(c[k], float)
                out[k] = (d / max(np.linalg.norm(d), 1e-12)).round(6).tolist()
        out.pop("best", None)
        out.pop("group", None)
        return out


    def _pipeline_on(host) -> bool:
        """Is 'MagForge pauses' in the process preset's slicing pipeline plugins? (Orca runs only those.)"""
        getter = getattr(host, "config_raw", None)
        v = getter("slicing_pipeline_plugin") if getter else host.config("slicing_pipeline_plugin")
        if v is None:
            return True  # unknown (older Orca): do not nag
        items = v if isinstance(v, (list, tuple)) else re.split(r"[;,\s]+", str(v).replace("MagForge pauses", "MagForge_pauses"))
        return any("MagForge pauses" in str(x) or "MagForge_pauses" in str(x) for x in items)


    def _unit(v):
        v = np.asarray(v, float)
        n = np.linalg.norm(v)
        return v / n if n > 0 else v


    def struct_pack(nv, nf):
        import struct
        return struct.pack("<II", nv, nf)


    def _short_label(m):
        lab = magnet_label(m)
        if m.get("source") == "user" and m.get("name"):
            return m["name"]
        return lab


    def _best(res):
        """Best suggestion: a snug fit; else a loose fit of the right shape; else the closest same-shape magnet
        that is a little tight (so the user can enlarge the hole); else anything that goes in."""
        odd = lambda r: "touches at the corners" in r["note"] or "can move" in r["note"]
        order = [("snug", lambda r: True), ("loose", lambda r: not odd(r) and r["clear"] <= r["target"] + 0.25),
                 ("tight", lambda r: not odd(r) and r["clear"] >= -0.05), ("loose", lambda r: not odd(r)),
                 ("loose", lambda r: True), ("tight", lambda r: True)]
        for k, ok in order:
            for r in res[k]:
                if ok(r):
                    return {"verdict": k, "label": r["label"], "clear": r["clear"], "magnet_id": r["magnet"]["id"],
                            "spare_depth": r["spare_depth"], "note": r["note"]}
        return None


    def safe_call(fn, *a, **kw):
        """Run fn; turn any exception into (None, {code, detail}) and keep the traceback for the log."""
        try:
            return fn(*a, **kw), None
        except CommandError as exc:
            return None, {"code": exc.code, "detail": exc.detail}
        except ValidationError as exc:
            return None, {"code": "invalid", "detail": str(exc)}
        except Exception as exc:
            return None, {"code": "internal", "detail": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_session = _module_session()

# ==================================================================================================
# magforge/plugin.py
# ==================================================================================================

def _module_plugin():
    """OrcaSlicer glue: the only module that imports `orca`.

    Capabilities
    - MagForgePage (Pages tab): the main UI. Also opens the small dock panel (BOM and pause checklist).
    - MagForgePauses (slicing pipeline, psGCodePostProcess): adds the magnet pauses to the exported G-code.

    Threads
    - Host reads (model snapshot, presets) happen on the UI thread (on_message and lifecycle events).
    - Heavy work (detection, planning, STL writing) runs on a worker thread and posts its reply.
    - The slicing step reads only plain data the session already holds.
    """

    import json
    import os
    import subprocess
    import sys
    import threading
    import time
    import traceback

    try:
        import orca
    except ImportError:  # tests
        orca = None

    assets, gcode_post, i18n, live, moreplugins = _mod_assets, _mod_gcode_post, _mod_i18n, _mod_live, _mod_moreplugins
    Session, safe_call, VERSION, CommandError = _mod_session.Session, _mod_session.safe_call, _mod_session.VERSION, _mod_session.CommandError

    i18n.orca = orca
    PLUGIN_NAME = "MagForge"
    TAB_ICON_SVG = assets.EMBEDDED.get("ui/icon.svg") or ""

    _SESSION_LOCK = threading.Lock()
    _PAGES = []      # live page capabilities (to push events)
    _DOCK = {"panel": None}
    _LAST_GCODE = {"report": None, "time": None}


    _LOG_PATH = {"p": None}


    def log(msg):
        """stderr (Orca's Python log) and <storage>/magforge.log (kept under 1 MB)."""
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        try:
            sys.stderr.write(f"[MagForge] {line}\n")
        except Exception:
            pass
        try:
            if _LOG_PATH["p"] is None:
                _LOG_PATH["p"] = os.path.join(OrcaHost().storage(), "magforge.log") if orca is not None else ""
            p = _LOG_PATH["p"]
            if p:
                if os.path.exists(p) and os.path.getsize(p) > 1_000_000:
                    os.replace(p, p + ".old")
                with open(p, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
        except Exception:
            pass


    # ---------------------------------------------------------------------------
    # Host adapter
    # ---------------------------------------------------------------------------

    def _guess_storage():
        try:
            here = os.path.abspath(__file__)
        except NameError:
            return None
        parts = here.replace("\\", "/").split("/")
        if "orca_plugins" in parts:
            i = parts.index("orca_plugins")
            root = "/".join(parts[:i + 1])
            return os.path.join(root, "plugin_data", "MagForge")
        return None


    class OrcaHost:
        def storage(self):
            path = None
            try:
                path = orca.host.plugin.storage()
            except Exception:
                path = _guess_storage()
            if not path:
                path = os.path.join(os.path.expanduser("~"), ".magforge")
            os.makedirs(path, exist_ok=True)
            return path

        def model_snapshot(self, full):
            return live.snapshot(orca.host.model(), full)

        def config(self, key):
            try:
                v = orca.host.preset_bundle().full_config_value(key)
            except Exception:
                return None
            if isinstance(v, (list, tuple)):
                v = v[0] if v else None
            return None if v is None else str(v)

        def config_raw(self, key):
            try:
                return orca.host.preset_bundle().full_config_value(key)
            except Exception:
                return None

        def printer_name(self):
            try:
                p = orca.host.preset_bundle().current_printer_preset()
                return p.name
            except Exception:
                return ""

        def filament_names(self):
            try:
                return list(orca.host.preset_bundle().current_filament_preset_names())
            except Exception:
                return []

        def project_path(self):
            try:
                return orca.host.plater().project_path() or ""
            except Exception:
                return ""

        def notify(self, level, text):
            try:
                lv = {"error": "ErrorNotificationLevel", "warning": "WarningNotificationLevel"}.get(
                    level, "RegularNotificationLevel")
                orca.host.ui.push_notification(getattr(orca.host.ui.NotificationLevel, lv,
                                                       getattr(orca.host.ui, lv)), f"MagForge: {i18n.tr(text)}")
            except Exception:
                log(f"{level}: {text}")

        def open_in_orca(self, paths):
            return False, ""  # the user drags the file onto the plate

        def reveal(self, path):
            reveal_in_file_manager(path)

        def set_printer_setting(self, key, value):
            """Stage a change in the selected printer preset (Orca marks it changed; you save it)."""
            try:
                editor = orca.host.preset.printer
            except Exception:
                return False, "This OrcaSlicer has no preset editor API. Paste the command into Printer settings > " \
                              "Machine G-code > Pause G-code yourself."
            result = {}

            def work():
                try:
                    editor.update(key, value)
                    result["ok"] = True
                except Exception as exc:
                    result["err"] = str(exc)
            t = threading.Thread(target=work, daemon=True)
            t.start()
            t.join(30)
            if result.get("ok"):
                return True, "Staged in your printer preset. Save the printer preset to keep it."
            return False, ("Orca refused the change (" + result.get("err", "timeout") + "). Paste it into Printer "
                           "settings > Machine G-code > Pause G-code yourself.")


    def _explorer_exe():
        return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe")


    def _xdg_open_exe():
        import shutil
        return shutil.which("xdg-open") or "/usr/bin/xdg-open"


    def open_folder_process():
        """The one program MagForge may start (File Explorer / Finder / the desktop's file
        manager, for Open folder). Declared when the plugin loads so it is part of the one
        approval instead of a prompt the first time Open folder is clicked."""
        if os.name == "nt":
            return [_explorer_exe()]
        if sys.platform == "darwin":
            return ["/usr/bin/open"]
        return [_xdg_open_exe()]


    def reveal_in_file_manager(path):
        """Show one of MagForge's own folders in the file manager (only when you click Open folder)."""
        try:
            if os.name == "nt":
                exe = _explorer_exe()
                if os.path.isdir(path):
                    subprocess.Popen([exe, path])
                else:
                    subprocess.Popen([exe, "/select,", path])
            elif sys.platform == "darwin":
                subprocess.Popen(["/usr/bin/open", "-R", path])
            else:
                subprocess.Popen([_xdg_open_exe(), path if os.path.isdir(path) else os.path.dirname(path)])
        except Exception as exc:
            log(f"reveal failed: {exc}")


    # ---------------------------------------------------------------------------
    # Session and command dispatch
    # ---------------------------------------------------------------------------

    _HOLD = {}


    def session(host=None) -> Session:
        with _SESSION_LOCK:
            if _HOLD.get("s") is None:
                _HOLD["s"] = Session(host or OrcaHost())
            return _HOLD["s"]


    # commands that read the live model first (on the UI thread), then run on a worker
    NEEDS_MODEL = {"scene.load": True, "detect.run": True, "parts.check": False}
    WORKER = {"scene.load", "detect.run", "pocket.preview", "pocket.add", "pocket.update", "hole.use", "pocket.pattern",
              "pocket.mate", "calibrate.coupon", "pocket.stl_many", "pocket.adopt", "parts.check"}


    def command_table(s: Session, host):
        lib = s.library

        def hello(a):
            pr = s.printer()
            return {"version": VERSION, "settings": s.settings, "printer": pr, "catalogue": {
                "count": len(lib.catalogue), "version": lib.catalogue_version, "user": len(lib.user)},
                "clearances": s.clearance_table(), "pockets": s.pocket_rows(), "project": s.project_key(),
                "storage": s.dir, "last_gcode": _LAST_GCODE}

        def export_mine(a):
            fmt = a.get("format", "json")
            text = lib.export_csv() if fmt == "csv" else lib.export_json()
            name = f"my-magnets-{time.strftime('%Y%m%d-%H%M%S')}.{fmt}"
            path = os.path.join(s.dir, "exports", name)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            return {"path": path, "name": name, "text": text}

        def save_settings(a):
            new = a.get("settings") or {}
            for k, v in new.items():
                if k in s.settings:
                    s.settings[k] = type(s.settings[k])(v) if not isinstance(s.settings[k], bool) else bool(v)
            s._save_json("settings.json", s.settings)
            return {"settings": s.settings}

        def open_folder(a):
            which = a.get("which", "")
            path = a.get("path") or os.path.join(s.dir, which)
            real = os.path.realpath(path)
            if not real.startswith(os.path.realpath(s.dir)):
                raise CommandError("bad_path", "MagForge only opens its own folder.")
            host.reveal(real)
            return {"opened": real}

        def dock_toggle(a):
            s.settings["dock_panel"] = bool(a.get("on", True))
            s._save_json("settings.json", s.settings)
            if s.settings["dock_panel"]:
                open_dock()
            elif _DOCK.get("panel") is not None:
                try:
                    _DOCK["panel"].close()
                except Exception:
                    pass
            return {"on": s.settings["dock_panel"]}

        def check(a):
            s.refresh(full=False)
            return {"pockets": s.pocket_rows(), "unmatched": s.unmatched}

        return {
            "hello": hello,
            "scene.load": lambda a: s.scene(refresh=False),
            "mesh.chunk": lambda a: s.chunk(a["key"], int(a["i"])),
            "detect.run": lambda a: s.detect(a.get("object_id")),
            "detect.matches": lambda a: s.matches(a["object_id"], a["cavity_id"], a.get("fit"), a.get("limit", 12)),
            "hole.use": s.use_hole,
            "pocket.preview": s.preview,
            "pocket.add": s.add,
            "pocket.update": lambda a: s.update(a["n"], a.get("changes") or {}),
            "pocket.delete": lambda a: s.delete(a["ns"] if "ns" in a else a["n"]),
            "pocket.list": lambda a: {"pockets": s.pocket_rows(), "unmatched": s.unmatched},
            "pocket.pattern": s.pattern,
            "pocket.mate": s.mate,
            "pocket.adopt": s.adopt,
            "pocket.stl_many": lambda a: s.pattern_stl(a["ns"]),
            "parts.check": check,
            "library.search": lambda a: lib.search(**{k: a[k] for k in ("text", "shapes", "size_min", "size_max", "grade",
                                                                        "material", "tag", "source", "favourites_only",
                                                                        "offset", "limit") if k in a}),
            "library.get": lambda a: lib.get(a["id"]),
            "library.favourite": lambda a: lib.set_favourite(a["id"], a.get("on", True)) or {"ok": True},
            "mine.add": lambda a: lib.add(a["magnet"]),
            "mine.update": lambda a: lib.update(a["id"], a["magnet"]),
            "mine.duplicate": lambda a: lib.duplicate(a["id"]),
            "mine.delete": lambda a: lib.delete(a["id"]) or {"ok": True},
            "mine.import": lambda a: lib.import_text(a["text"], a.get("filename", "")),
            "mine.export": export_mine,
            "calibrate.coupon": s.make_coupon,
            "calibrate.save": s.save_calibration,
            "calibrate.table": lambda a: s.clearance_table(),
            "calibrate.override": lambda a: s.clear.set_override(s.printer()["printer"], a["fit"], a["values"]) or
            {"clearances": s.clearance_table()},
            "calibrate.reset": lambda a: s.clear.clear_printer(s.printer()["printer"]) or {"clearances": s.clearance_table()},
            "bom.get": lambda a: s.bom(),
            "bom.export": lambda a: s.export_bom(a.get("format", "csv")),
            "pauses.presets": lambda a: s.pause_presets(),
            "pauses.set_gcode": lambda a: s.set_pause_gcode(a.get("value")),
            "settings.save": save_settings,
            "folder.open": open_folder,
            "printer.get": lambda a: s.printer(),
            "dock.toggle": dock_toggle,
            "voids.restore": lambda a: s.restore_dismissed(),
        }


    def jsonable(x):
        import numpy as np
        if isinstance(x, dict):
            return {str(k): jsonable(v) for k, v in x.items()}
        if isinstance(x, (list, tuple, set)):
            return [jsonable(v) for v in x]
        if isinstance(x, np.ndarray):
            return x.tolist()
        if isinstance(x, (np.floating,)):
            return float(x)
        if isinstance(x, (np.integer,)):
            return int(x)
        if isinstance(x, (np.bool_,)):
            return bool(x)
        return x


    def dispatch(post, data, host=None):
        """Handle one page message. post(obj) sends to the page."""
        if isinstance(data, (str, bytes)):
            try:
                data = json.loads(data)
            except ValueError:
                return
        if not isinstance(data, dict) or data.get("type") != "cmd":
            return
        rid, cmd, args = data.get("id"), data.get("cmd"), data.get("args") or {}
        try:
            s = session(host)
        except Exception as exc:
            post({"type": "reply", "id": rid, "error": {"code": "start_failed", "detail": str(exc)}})
            log(traceback.format_exc())
            return
        table = command_table(s, s.host)
        fn = table.get(cmd)
        if fn is None:
            post({"type": "reply", "id": rid, "error": {"code": "unknown_command", "detail": cmd}})
            return

        def reply(result, err):
            if err and err.get("trace"):
                log(err.pop("trace"))
            try:
                post(jsonable({"type": "reply", "id": rid, "result": result} if err is None else
                              {"type": "reply", "id": rid, "error": err}))
            except Exception:
                log(traceback.format_exc())

        if cmd in NEEDS_MODEL:
            _, err = safe_call(s.refresh, full=NEEDS_MODEL[cmd])
            if err:
                reply(None, err)
                return
        if cmd in WORKER:
            def work():
                result, err = safe_call(fn, args)
                reply(result, err)
                push_dock()
            threading.Thread(target=work, daemon=True, name=f"MagForge {cmd}").start()
        else:
            result, err = safe_call(fn, args)
            reply(result, err)
            if cmd.startswith(("pocket.", "hole.", "settings.")):
                push_dock()


    _AUTO = {"busy": False, "again": False}


    def _auto_voids_later(s):
        """Run automatic void planning on a worker; collapse bursts of events into one run."""
        if _AUTO["busy"]:
            _AUTO["again"] = True
            return

        def work():
            try:
                while True:
                    _AUTO["again"] = False
                    added = s.auto_voids()
                    if added:
                        names = sorted({p["object_name"] for p in added})
                        log(f"auto-planned {len(added)} sealed void(s): {', '.join(names)}")
                        s.host.notify("info", f"Planned {len(added)} sealed void(s) automatically "
                                              f"({', '.join(names)[:120]}). Delete any that are not for magnets.")
                        push_event("model_changed", {"event": "auto_voids", "pockets": s.pocket_rows(),
                                                     "unmatched": s.unmatched})
                        push_dock()
                    if not _AUTO["again"]:
                        break
            except Exception:
                log("auto voids failed: " + traceback.format_exc())
            finally:
                _AUTO["busy"] = False
        _AUTO["busy"] = True
        threading.Thread(target=work, daemon=True, name="MagForge auto voids").start()


    def push_event(name, data):
        for page in list(_PAGES):
            try:
                page.post_message(jsonable({"type": "event", "name": name, "data": data}))
            except Exception:
                pass


    # ---------------------------------------------------------------------------
    # Dock panel: BOM + pause checklist for Prepare/Preview
    # ---------------------------------------------------------------------------

    def dock_state():
        s = _HOLD.get("s")
        if s is None:
            return {"ready": False}
        try:
            b = s.bom()
            pr = s.printer()
            return {"ready": True, "bom": b, "warnings": pr["warnings"], "last_gcode": _LAST_GCODE,  # plan incl. not-yet-added
                    "pockets": [{"n": p["n"], "label": p["label"], "status": p.get("status", ""), "auto": p.get("auto", False),
                                 "sealed": p.get("fit") == "sealed",
                                 "detail": p.get("status_detail", ""), "object": p["object_name"]} for p in s.on_plate()],
                    "mode": s.settings["pause_mode"]}
        except Exception as exc:
            return {"ready": False, "error": str(exc)}


    def push_dock():
        panel = _DOCK.get("panel")
        if panel is None:
            return
        try:
            panel.post({"type": "rl_language", "lang": i18n.UI_LANG, "setting": i18n._RL_LANG_SETTING or "auto"})
        except Exception:
            pass
        try:
            st = dock_state()
            if not st.get("ready"):
                log(f"dock state not ready: {st.get('error', 'no session')}")
            panel.post(jsonable({"type": "state", "state": st}))
        except Exception:
            log("dock post failed: " + traceback.format_exc())


    def open_dock():
        if orca is None:
            return
        panel = _DOCK.get("panel")
        try:
            if panel is not None and panel.is_open():
                panel.show()
                return
        except Exception:
            pass

        def on_msg(msg):
            try:
                log(f"dock message: {str(msg)[:200]}")
                if isinstance(msg, (str, bytes)):
                    msg = json.loads(msg)
                if not isinstance(msg, dict):
                    return
                if msg.get("rl_i18n") or msg.get("type") == "hello":
                    if _HOLD.get("s") is not None:
                        _HOLD["s"].refresh(full=False)
                    push_dock()
                elif msg.get("type") == "delete":
                    s = session()
                    s.delete([int(msg.get("n"))])
                    push_event("model_changed", {"event": "deleted", "pockets": s.pocket_rows(), "unmatched": s.unmatched})
                    push_dock()
                elif msg.get("type") == "check":
                    s = session()
                    s.refresh(full=False)
                    push_dock()
            except Exception:
                log(traceback.format_exc())

        def on_close(*_):
            _DOCK["panel"] = None

        log("opening dock panel")
        try:
            _DOCK["panel"] = orca.host.ui.create_dock_panel(html=i18n.i18n_page(assets.text("ui/dock.html")), title="MagForge",
                                                            width=300, height=460, on_message=on_msg,
                                                            on_close=on_close, dock="right")
        except Exception:
            log("dock panel unavailable: " + traceback.format_exc())


    # ---------------------------------------------------------------------------
    # Capabilities
    # ---------------------------------------------------------------------------

    LIVE_EVENTS = ("ObjectAdded", "ObjectDeleted", "ObjectChanged", "ObjectTransformed", "ObjectRenamed",
                   "ProjectOpened", "NewProject", "PresetSelected", "PlateSelected")

    if orca is not None:
        class MagForgePage(orca.pages.PagesPluginCapabilityBase):
            def get_name(self):
                return PLUGIN_NAME

            def get_icon(self):
                try:
                    path = os.path.join(OrcaHost().storage(), "magforge_tab.svg")
                    data = assets.text("ui/icon.svg").encode("utf-8")
                    if not os.path.exists(path) or open(path, "rb").read() != data:
                        with open(path, "wb") as fh:
                            fh.write(data)
                    return path
                except Exception:
                    return "menu_obj_cube"

            def has_config_ui(self):
                return False

            def get_ui(self):
                return i18n.i18n_page(assets.text("ui/app.html"))

            def on_load(self):
                log(f"MagForge {VERSION} loading (Python {sys.version.split()[0]})")
                if self not in _PAGES:
                    _PAGES.append(self)
                try:  # the saved Language setting, so the side panel opens in the right language
                    i18n._set_ui_lang(i18n.resolve_language(i18n._rl_read_setting(self)))
                except Exception:
                    log(traceback.format_exc())
                try:
                    s = session()
                    if s.settings.get("dock_panel", True):
                        open_dock()
                except Exception:
                    log(traceback.format_exc())

            def on_unload(self):
                if self in _PAGES:
                    _PAGES.remove(self)

            def on_message(self, data):
                try:
                    if isinstance(data, str) and '"rl_i18n"' in data:
                        data = json.loads(data)
                    if moreplugins.more_plugins_on_message(data):
                        return
                    if i18n.i18n_on_message(self, data):
                        push_dock()  # the side panel follows the tab's language
                        return
                    dispatch(self.post_message, data)
                except Exception:
                    log(traceback.format_exc())

            def on_lifecycle_event(self, event, ctx):
                try:
                    name = getattr(event, "name", str(event))
                    if _HOLD.get("s") is None or name not in LIVE_EVENTS + ("SliceStarted",):
                        return
                    s = _HOLD.get("s")
                    s.project_key()
                    geometry = name in ("ObjectTransformed", "ObjectChanged", "ObjectAdded", "ObjectDeleted",
                                        "ProjectOpened", "NewProject")
                    if geometry and s.settings.get("auto_voids", True):
                        s.refresh(full=True)       # host reads stay on the UI thread
                        _auto_voids_later(s)       # detection runs on a worker
                    else:
                        s.refresh(full=False)
                        if geometry:
                            s.world = {}  # geometry may have changed: the 3D view reloads on the page's request
                    push_event("model_changed", {"event": name, "pockets": s.pocket_rows(), "unmatched": s.unmatched})
                    if name == "SliceStarted":
                        pr = s.printer()
                        if pr["sequential"] and any(p["fit"] == "sealed" for p in s.pockets):
                            s.host.notify("warning", "Print sequence is 'by object', so magnet pauses are not added.")
                        if not pr["pause_gcode"].strip() and any(p["fit"] == "sealed" for p in s.pockets):
                            s.host.notify("warning", "Your printer profile has no pause G-code. Sealed magnets "
                                                     "will not get a pause. Open MagForge > BOM > Fix pause G-code.")
                        if not pr["pipeline_on"] and any(p["fit"] == "sealed" for p in s.pockets):
                            s.host.notify("warning", "The 'MagForge pauses' step is not switched on for this process "
                                                     "preset, so no magnet pauses will be added. Process > Others > "
                                                     "Slicing Pipeline Plugin > Add plugin > MagForge pauses.")
                        missing = [p["n"] for p in s.pockets if p.get("status") == "missing"]
                        if missing:
                            s.host.notify("warning", f"Pocket(s) {', '.join(map(str, missing))} have no negative part in "
                                                     f"Orca yet. Add them, or they will not be cut.")
                    push_dock()
                except Exception:
                    log(traceback.format_exc())

        class MagForgePauses(orca.slicing.SlicingPipelineCapabilityBase):
            def get_name(self):
                return "MagForge pauses"

            def has_config_ui(self):
                return False

            def execute(self, ctx):
                try:
                    step = getattr(ctx, "step", None)
                    if step != orca.slicing.Step.psGCodePostProcess:
                        return orca.ExecutionResult.skipped("")
                    log(f"G-code step: {getattr(ctx, 'gcode_path', None)}")
                    s = _HOLD.get("s")
                    if s is None:
                        try:
                            s = session()
                        except Exception:
                            return orca.ExecutionResult.skipped("MagForge not started")
                    plan = s.gcode_plan()
                    log(f"G-code plan: {len(plan['pauses'])} pause(s), {len(plan['bom_lines'])} BOM line(s)")
                    if not plan["pauses"] and not plan["bom_lines"]:
                        return orca.ExecutionResult.skipped("No MagForge pockets")
                    path = getattr(ctx, "gcode_path", None)
                    if not path or not os.path.exists(path):
                        return orca.ExecutionResult.skipped("No G-code file")
                    report = gcode_post.process_file(path, plan)
                    log(f"G-code result: {json.dumps(report)[:600]}")
                    _LAST_GCODE["report"] = report
                    _LAST_GCODE["time"] = time.strftime("%H:%M:%S")
                    if report["errors"]:
                        return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError,
                                                            "MagForge: " + " ".join(report["errors"]))
                    n = len(report["inserted"])
                    return orca.ExecutionResult.success(f"MagForge added {n} pause(s)." if n else "MagForge: no pauses.")
                except Exception as exc:
                    log(traceback.format_exc())
                    return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError, f"MagForge failed: {exc}")
    return _types.SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith('__')})


_mod_plugin = _module_plugin()

try:
    import orca
except ImportError:  # outside OrcaSlicer
    orca = None

if orca is not None:
    @orca.plugin
    class MagForgePlugin(orca.base):
        def register_capabilities(self):
            try:
                orca.request_permissions(threading=True, process=_mod_plugin.open_folder_process())
            except Exception:
                pass
            orca.register_capability(_mod_plugin.MagForgePage)
            orca.register_capability(_mod_plugin.MagForgePauses)
