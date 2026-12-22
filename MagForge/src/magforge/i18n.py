"""Languages: English (as written) and Portuguese (Brazil).

The block between the "3D RoyaL Lab languages" markers is shared by all of 3D RoyaL Lab's plugins (copied
from _shared/i18n_block.py; keep it identical). The pages (ui/app.html, ui/dock.html) translate themselves
from PT_BR; the Python side uses tr() only for OrcaSlicer pop-ups. Logs stay in English.
tests/test_language.py checks nothing is missing.
"""
from __future__ import annotations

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
