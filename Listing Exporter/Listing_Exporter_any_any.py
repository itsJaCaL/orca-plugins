# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Listing Exporter"
# description = "Write your model listing from the sliced plate, post it to Thingiverse, and fill the upload forms on every other site."
# author = "JaCaL"
# version = "1.3.4"
# ///
"""Listing Exporter for OrcaSlicer (v1.3.4).

Reads the sliced plate (preview picture, print time, filament, settings) and writes
the title, summary, description, print settings and tags for each model site.
Upload to all: posts to Thingiverse through its official API after you confirm; an
optional browser helper fills the Printables, MakerWorld, Creality Cloud and Cults3D forms.

Plugin type: Pages tab. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import base64
import http.server
import json
import os
import re
import socketserver
import struct
import subprocess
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
except ImportError:  # tests and the preview server run without OrcaSlicer
    orca = None

VERSION = "1.3.4"


# ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
RL_MORE_URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"
RL_MORE_IDS = (
    "56485060-8704-482c-bc19-b7a6ab3368df",
    "58125aac-0db4-4f11-891a-692891cb2708",
    "52f6c3bb-a15e-40a9-9d78-bc07eaa9778f",
    "547349b5-7598-40ba-80dc-bc7ed65e0aad",
    "5e8d3425-234e-488e-8a09-c62d048597db",
    "55759785-848b-4abe-8942-3d4d456f3f01",
    "58199527-b821-47ba-abe8-401b34c98155",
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
    # Price quote (1.3.0)
    "💲 Quote": "💲 Orçamento",
    "From the plate": "Da placa",
    "Prices per kg come from your filament presets in OrcaSlicer. Type your own price to use it instead.": "Os preços por kg vêm dos seus perfis de filamento no OrcaSlicer. Digite o seu próprio preço para usá-lo no lugar.",
    "Machine": "Máquina",
    "I know my hourly rate": "Eu sei o meu valor por hora",
    "Work it out for me": "Calcule para mim",
    "Machine cost per hour": "Custo da máquina por hora",
    "Purchase price": "Preço de compra",
    "Lifetime (hours)": "Vida útil (horas)",
    "Maintenance over its life (nozzles, belts, parts)": "Manutenção durante a vida útil (bicos, correias, peças)",
    "Average power (watts)": "Potência média (watts)",
    "Electricity price per kWh": "Preço da energia por kWh",
    "Labour and extras": "Mão de obra e extras",
    "Labour per plate": "Mão de obra por placa",
    "Labour per part": "Mão de obra por peça",
    "Failed prints (%)": "Impressões que falham (%)",
    "Filament waste (%)": "Desperdício de filamento (%)",
    "Packaging": "Embalagem",
    "Price": "Preço",
    "Target margin (%)": "Margem desejada (%)",
    "Round the price up to": "Arredondar o preço para cima até",
    "No rounding": "Sem arredondamento",
    "Quote": "Orçamento",
    "Customer": "Cliente",
    "Name or business": "Nome ou empresa",
    "Notes on the quote": "Observações no orçamento",
    "e.g. Colours as discussed. Pick-up or post.": "ex.: Cores conforme combinado. Retirada ou envio.",
    "Valid for (days)": "Válido por (dias)",
    "Show the cost breakdown on the PDF": "Mostrar a composição do custo no PDF",
    "Save PDF": "Salvar PDF",
    "Same quote number with -R1, -R2… after you change it": "O mesmo número de orçamento com -R1, -R2… depois de alterar",
    "New revision": "Nova revisão",
    "Start the next quote number": "Começar o próximo número de orçamento",
    "New quote": "Novo orçamento",
    "Your business": "Sua empresa",
    "Business name": "Nome da empresa",
    "Details (address, phone, email, ABN…)": "Dados (endereço, telefone, e-mail, CNPJ…)",
    "Logo (optional)": "Logo (opcional)",
    "Choose a logo": "Escolher um logo",
    "Grams": "Gramas",
    "Price per kg": "Preço por kg",
    "Cost": "Custo",
    "Currency sign": "Símbolo da moeda",
    "no price": "sem preço",
    "1 part": "1 peça",
    "{n} parts": "{n} peças",
    "3D print": "Impressão 3D",
    "Filament ({g} g)": "Filamento ({g} g)",
    "Machine time ({time} at {rate} an hour)": "Tempo de máquina ({time} a {rate} por hora)",
    "Filament waste": "Desperdício de filamento",
    "Labour": "Mão de obra",
    "Failed prints allowance": "Reserva para impressões que falham",
    "A filament has no price: type one in.": "Um filamento está sem preço: digite um.",
    "Machine cost: {rate} an hour": "Custo da máquina: {rate} por hora",
    "{price} per part": "{price} por peça",
    "Profit ({pct}% of the price)": "Lucro ({pct}% do preço)",
    "(new: the number is kept when you save the PDF)": "(novo: o número fica reservado quando você salva o PDF)",
    "Quote {number}": "Orçamento {number}",
    "For: {name}": "Para: {name}",
    "Print time {time} · {parts}": "Tempo de impressão {time} · {parts}",
    "Price: {price}": "Preço: {price}",
    "Valid for {days} days, until {date}.": "Válido por {days} dias, até {date}.",
    "Date: {date}": "Data: {date}",
    "Valid until {date}": "Válido até {date}",
    "For": "Para",
    "Margin": "Margem",
    "Thank you!": "Obrigado!",
    "Slice a plate in OrcaSlicer first.": "Fatie uma placa no OrcaSlicer primeiro.",
    "That picture couldn't be read.": "Não foi possível ler essa imagem.",
    "Saved {number} as a PDF.": "{number} salvo como PDF.",
    "Saved as {number}. {old} was kept.": "Salvo como {number}. {old} foi mantido.",
    "Show it": "Mostrar",
    "no JPEG frame header": "a imagem JPEG está incompleta",
    "not a JPEG": "não é um JPEG",
    "The quote picture didn't arrive.": "A imagem do orçamento não chegou.",
    "The quote picture is too big.": "A imagem do orçamento é grande demais.",
    "Bad quote number.": "Número de orçamento inválido.",
    "The quote number changed. Press Save PDF again.": "O número do orçamento mudou. Clique em Salvar PDF de novo.",
    "That logo picture is too big. Pick a smaller one.": "Essa imagem de logo é grande demais. Escolha uma menor.",
    "Save this quote as a PDF first, then make a revision of it.": "Salve este orçamento como PDF primeiro e depois faça uma revisão dele.",
    "Thingiverse sign-in": "Entrar no Thingiverse",
    "Finishing sign-in…": "Concluindo a entrada…",
    "One moment.": "Só um momento.",
    "Signed in to Thingiverse": "Conectado ao Thingiverse",
    "Sign-in didn't finish": "A entrada não foi concluída",
    "You can close this tab and go back to OrcaSlicer.": "Você pode fechar esta aba e voltar ao OrcaSlicer.",
    "Go back to OrcaSlicer and try again.": "Volte ao OrcaSlicer e tente de novo.",
    "Listing Exporter helper": "Ajudante do Listing Exporter",
    "Listing Exporter is running": "O Listing Exporter está rodando",
    "This address only works on this computer. It hands your listing to the": "Este endereço só funciona neste computador. Ele entrega o seu anúncio ao script de navegador",
    "browser script.": ".",
    "✍️ Write": "✍️ Escrever",
    "🚀 Upload": "🚀 Publicar",
    "Look for new slices": "Procurar novos fatiamentos",
    "⟳ Refresh": "⟳ Atualizar",
    "Your words": "Seu texto",
    "Title": "Título",
    "Name of the model": "Nome do modelo",
    "One-line summary": "Resumo de uma linha",
    "What it is, in one sentence": "O que é, em uma frase",
    "About this model": "Sobre este modelo",
    "Print tips": "Dicas de impressão",
    "What it's for, why you made it, how it goes together…": "Para que serve, por que você fez, como se monta…",
    "One tip per line, e.g. Print it on its back.": "Uma dica por linha, ex.: Imprima deitado de costas.",
    "Sign-off": "Despedida",
    "Tags (comma separated)": "Tags (separadas por vírgula)",
    "Every listing": "Todos os anúncios",
    "Category (picked for you on Thingiverse, MakerWorld and Creality Cloud)": "Categoria (escolhida para você no Thingiverse, MakerWorld e Creality Cloud)",
    "Licence": "Licença",
    "CC0 (public domain)": "CC0 (domínio público)",
    "Standard Digital File License": "Licença padrão de arquivo digital",
    "All rights reserved": "Todos os direitos reservados",
    "(leave out)": "(não incluir)",
    "Links (one per line, e.g. Ko-fi, shop, Discord)": "Links (um por linha, ex.: Ko-fi, loja, Discord)",
    "e.g. Happy printing! – 3D RoyaL Lab": "ex.: Boas impressões! – 3D RoyaL Lab",
    "Emoji headings": "Títulos com emoji",
    "Slice a plate in OrcaSlicer, then press ⟳ Refresh.": "Fatie uma placa no OrcaSlicer e depois clique em ⟳ Atualizar.",
    "Copy everything": "Copiar tudo",
    "Save as Markdown + picture": "Salvar como Markdown + imagem",
    "1. Model files": "1. Arquivos do modelo",
    "Make the STLs and copy the saved 3MF again (after you change or save the project)": "Gerar os STLs e copiar o 3MF salvo de novo (depois de alterar ou salvar o projeto)",
    "⟳ From the plate": "⟳ Da placa",
    "＋ Add files": "＋ Adicionar arquivos",
    "Add your 3MF and/or STL files (and any extra photos).": "Adicione seus arquivos 3MF e/ou STL (e fotos extras, se quiser).",
    "Include the slicer preview picture": "Incluir a imagem de prévia do fatiador",
    "2. Where to post it": "2. Onde publicar",
    "Review & upload…": "Revisar e publicar…",
    "Nothing is posted until you check every listing and click": "Nada é publicado até você conferir cada anúncio e clicar em",
    "Confirm": "Confirmar",
    "Check before posting": "Confira antes de publicar",
    "Cancel": "Cancelar",
    "Confirm & upload": "Confirmar e publicar",
    "Printables: paste the <b>Summary</b> and <b>Description</b> into their boxes. The print settings block goes at the end of the description.": "Printables: cole o <b>Resumo</b> e a <b>Descrição</b> nas caixas correspondentes. O bloco de configurações de impressão vai no fim da descrição.",
    "MakerWorld reads the print profile from your 3MF, so the description stays short. MakerWorld only accepts Bambu Studio 3MF files: save a Bambu-compatible copy first (the <b>MakerWorld Export</b> plugin does this).": "O MakerWorld lê o perfil de impressão do seu 3MF, então a descrição fica curta. O MakerWorld só aceita arquivos 3MF do Bambu Studio: salve antes uma cópia compatível com Bambu (o plugin <b>MakerWorld Export</b> faz isso).",
    "Creality Cloud: paste the <b>Description</b> into the model description. Tags go in one at a time.": "Creality Cloud: cole a <b>Descrição</b> na descrição do modelo. As tags entram uma de cada vez.",
    "Thingiverse: the description takes Markdown. The <b>Print settings fields</b> match the boxes in Thingiverse's Print Settings section. You can also post it for real from the 🚀 Upload view.": "Thingiverse: a descrição aceita Markdown. Os <b>Campos de configurações de impressão</b> correspondem às caixas da seção Print Settings do Thingiverse. Você também pode publicar de verdade pela aba 🚀 Publicar.",
    "Cults3D: paste the <b>Description</b>. The print settings are included in it.": "Cults3D: cole a <b>Descrição</b>. As configurações de impressão já estão nela.",
    "Plain Markdown for GitHub, Discord, Reddit or your own site.": "Markdown simples para GitHub, Discord, Reddit ou o seu próprio site.",
    "Summary": "Resumo",
    "Description": "Descrição",
    "Print settings fields": "Campos de configurações de impressão",
    "Print settings": "Configurações de impressão",
    "Links": "Links",
    "Tags": "Tags",
    "Filament": "Filamento",
    "Objects": "Objetos",
    "Time": "Tempo",
    "Printer": "Impressora",
    "The New Model page opens (sign in first if asked).": "A página New Model abre (entre na conta antes, se pedir).",
    "The Publish Model page opens (sign in first if asked). MakerWorld needs a Bambu Studio 3MF.": "A página Publish Model abre (entre na conta antes, se pedir). O MakerWorld precisa de um 3MF do Bambu Studio.",
    "The Upload 3D Models page opens (sign in first if asked).": "A página Upload 3D Models abre (entre na conta antes, se pedir).",
    "Sign in. The upload page opens directly.": "Entre na conta. A página de envio abre direto.",
    "3D printer parts": "Peças de impressora 3D",
    "3D printer accessories": "Acessórios de impressora 3D",
    "Test & calibration": "Teste e calibração",
    "Art": "Arte",
    "Cosplay & props": "Cosplay e adereços",
    "Education": "Educação",
    "Fashion & jewellery": "Moda e joias",
    "Gadgets": "Gadgets",
    "Hobby & DIY": "Hobby e faça você mesmo",
    "Household": "Casa",
    "Miniatures & models": "Miniaturas e maquetes",
    "Organisers & storage": "Organizadores e armazenamento",
    "Tools": "Ferramentas",
    "Toys & games": "Brinquedos e jogos",
    "Other (pick it on each site)": "Outra (escolha em cada site)",
    "Copied.": "Copiado.",
    "Copy failed: select the text and press Ctrl+C.": "Falha ao copiar: selecione o texto e pressione Ctrl+C.",
    "No sliced plate found. Slice a plate in OrcaSlicer, then press ⟳ Refresh.": "Nenhuma placa fatiada encontrada. Fatie uma placa no OrcaSlicer e depois clique em ⟳ Atualizar.",
    "Copy": "Copiar",
    "{n} characters": "{n} caracteres",
    "No preview picture in this G-code": "Sem imagem de prévia neste G-code",
    "Getting the models from the plate…": "Pegando os modelos da placa…",
    "Slice a plate: its models are added here as STLs, plus your saved 3MF. Add photos or other files with ＋ Add files.": "Fatie uma placa: os modelos dela entram aqui como STLs, junto com o seu 3MF salvo. Adicione fotos ou outros arquivos com ＋ Adicionar arquivos.",
    "Remove": "Remover",
    "Posts for you": "Publica para você",
    "Signed in{who}. Creates the listing, uploads your files and publishes it.": "Conectado{who}. Cria o anúncio, envia seus arquivos e publica.",
    "Sign out": "Sair",
    "Sign in once to let this plugin post to your Thingiverse account.": "Entre uma vez para deixar este plugin publicar na sua conta do Thingiverse.",
    "Needs a one-time setup (Thingiverse app), then sign in.": "Precisa de uma configuração única (app do Thingiverse) e depois entrar na conta.",
    "Sign in": "Entrar",
    "Thingiverse setup and options": "Configuração e opções do Thingiverse",
    "Client ID": "Client ID",
    "Options": "Opções",
    "Publish straight away (untick to keep it as a draft on Thingiverse)": "Publicar na hora (desmarque para deixar como rascunho no Thingiverse)",
    "Your own Thingiverse app": "Seu próprio app do Thingiverse",
    "(optional: the plugin has one built in)": "(opcional: o plugin já tem um embutido)",
    "Create one at": "Crie um em",
    "with the Callback URL": "com a Callback URL",
    ", then paste its": "e depois cole o",
    "You post it": "Você publica",
    "Opens the upload page with your files and each text box ready to copy. No sign-in stored.": "Abre a página de envio com seus arquivos e cada caixa de texto pronta para copiar. Nenhum login fica salvo.",
    "Open it": "Abrir",
    "Slice a plate first.": "Fatie uma placa primeiro.",
    "Tick at least one site.": "Marque pelo menos um site.",
    "Still reading your files, one moment.": "Ainda lendo seus arquivos, um momento.",
    "No files added. The listings will have no model files.": "Nenhum arquivo adicionado. Os anúncios ficarão sem arquivos de modelo.",
    "posted publicly to your account": "publicado publicamente na sua conta",
    "saved as a draft on your account": "salvo como rascunho na sua conta",
    "you post it yourself": "você mesmo publica",
    "Not signed in to Thingiverse. Sign in or untick it.": "Você não entrou no Thingiverse. Entre na conta ou desmarque-o.",
    "no licence": "sem licença",
    "Thingiverse doesn't offer \"{lic}\". Pick another licence on the left (for example CC BY-NC-SA 4.0).": "O Thingiverse não oferece \"{lic}\". Escolha outra licença à esquerda (por exemplo CC BY-NC-SA 4.0).",
    "Category: {cat} · Licence code: {lic} · Files: {files}": "Categoria: {cat} · Código da licença: {lic} · Arquivos: {files}",
    "Files to drag in: {files}": "Arquivos para arrastar: {files}",
    "none": "nenhum",
    "Fix the warnings above first.": "Corrija os avisos acima primeiro.",
    "Starting…": "Iniciando…",
    "Opening… the helper fills the form.": "Abrindo… o assistente preenche o formulário.",
    "Opening the upload page…": "Abrindo a página de envio…",
    "🪄 Browser helper": "🪄 Assistente do navegador",
    "Connected": "Conectado",
    "Open & fill puts your files, title, summary, description and tags into each site's form. You still check it and click Publish.": "Abrir e preencher coloca seus arquivos, título, resumo, descrição e tags no formulário de cada site. Você ainda confere e clica em Publish.",
    "Reinstall / update helper": "Reinstalar / atualizar assistente",
    "Optional": "Opcional",
    "Let the plugin fill the upload forms for you (files, title, description, tags). Set up once:": "Deixe o plugin preencher os formulários de envio por você (arquivos, título, descrição, tags). Configure uma vez:",
    "Add the free Tampermonkey extension to your browser. In Chrome or Edge, also turn on Allow User Scripts on its Details page (Extensions → Tampermonkey → Details).": "Adicione a extensão gratuita Tampermonkey ao seu navegador. No Chrome ou Edge, ative também Allow User Scripts na página de detalhes dela (Extensões → Tampermonkey → Detalhes).",
    "Get Tampermonkey": "Obter o Tampermonkey",
    "Install the helper script and click Install in the tab that opens.": "Instale o script do assistente e clique em Install na aba que abrir.",
    "Install helper": "Instalar assistente",
    "Click Open & fill below. This card shows Connected once the helper has run.": "Clique em Abrir e preencher abaixo. Este cartão mostra Conectado depois que o assistente rodar.",
    "Post these yourself": "Publique estes você mesmo",
    "Done": "Feito",
    "Posted (you marked it done).": "Publicado (você marcou como feito).",
    "Open & fill": "Abrir e preencher",
    "Opens the upload page and the helper fills it in.": "Abre a página de envio e o assistente a preenche.",
    "Opens the upload page.": "Abre a página de envio.",
    "The upload page opens directly.": "A página de envio abre direto.",
    "Choose the category and licence, check everything, then click the site's own Publish button.": "Escolha a categoria e a licença, confira tudo e clique no botão Publish do próprio site.",
    "Anything not filled?": "Algo não foi preenchido?",
    "Show files to drag in": "Mostrar arquivos para arrastar",
    "Getting the files ready…": "Preparando os arquivos…",
    "Copy {what}": "Copiar {what}",
    "Nothing to copy yet.": "Nada para copiar ainda.",
    "Nothing to save yet.": "Nada para salvar ainda.",
    "No sliced plates yet": "Nenhuma placa fatiada ainda",
    "Saved.": "Salvo.",
    "Show in folder": "Mostrar na pasta",
    "Browser helper connected.": "Assistente do navegador conectado.",
    "Posted on Thingiverse.": "Publicado no Thingiverse.",
    "Saved as a draft on Thingiverse.": "Salvo como rascunho no Thingiverse.",
    "Thingiverse: done.": "Thingiverse: feito.",
    "Failed:": "Falhou:",
    "Failed: {why}": "Falhou: {why}",
    "Thingiverse upload failed.": "Falha no envio ao Thingiverse.",
    "Thingiverse didn't return a thing id: {reply}": "O Thingiverse não devolveu um id do modelo: {reply}",
    "{code} from {site}: {msg}": "{code} de {site}: {msg}",
    "Thingiverse didn't give an upload address for {name}.": "O Thingiverse não deu um endereço de envio para {name}.",
    "{name} is over {mb} MB.": "{name} passa de {mb} MB.",
    "Unknown site: {site}": "Site desconhecido: {site}",
    "Add your Thingiverse app's Client ID first (Upload → Thingiverse → Setup).": "Adicione primeiro o Client ID do seu app do Thingiverse (Publicar → Thingiverse → Configuração).",
    "Port {port} is busy, so Thingiverse can't send you back ({err}). Close whatever uses it and try again.": "A porta {port} está ocupada, então o Thingiverse não consegue te mandar de volta ({err}). Feche o que estiver usando a porta e tente de novo.",
    "Port {port} is busy, so the browser helper can't start ({err}). Close other OrcaSlicer windows running Listing Exporter, or restart OrcaSlicer.": "A porta {port} está ocupada, então o assistente do navegador não consegue iniciar ({err}). Feche outras janelas do OrcaSlicer com o Listing Exporter abertas ou reinicie o OrcaSlicer.",
    "Sign in to Thingiverse first.": "Entre no Thingiverse primeiro.",
    "Signed in to Thingiverse{who}.": "Conectado ao Thingiverse{who}.",
    "Couldn't open your browser. Open this address yourself: {url}": "Não foi possível abrir o seu navegador. Abra este endereço você mesmo: {url}",
    "Couldn't make {name}.stl: {err}": "Não foi possível gerar {name}.stl: {err}",
    "Creating the listing…": "Criando o anúncio…",
    "Uploading {name} ({i}/{n})…": "Enviando {name} ({i}/{n})…",
    "Publishing…": "Publicando…",
}
# Whole paragraphs with links or code inside, for page elements marked data-i18n="key".
PT_HTML = {
}

TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><rect x="232" y="150" width="560" height="724" rx="70" fill="none" stroke="#fb923c" stroke-width="62"/><path d="M340 330H684" stroke="#fdba74" stroke-width="62" stroke-linecap="round"/><path d="M340 450H684" stroke="#fdba74" stroke-width="62" stroke-linecap="round"/><path d="M340 570H560" stroke="#fdba74" stroke-width="62" stroke-linecap="round"/><path d="M560 700l70 70 130-150" fill="none" stroke="#fdba74" stroke-width="62" stroke-linecap="round" stroke-linejoin="round"/></svg>"""

_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------- storage
_STORAGE = None
MOVED_NOTE = "copied_from_temp.txt"


def temp_storage() -> Path:
    """Where versions up to 1.3.2 could end up saving (Windows may clean this folder)."""
    return Path(tempfile.gettempdir()) / "listing_exporter"


def _guess_orca_storage():
    """Where Orca keeps this plugin's data, worked out from the install folder:
    orca_plugins/Listing_Exporter_any_any.py/<file>  -> plugin_data/Listing_Exporter_any_any
    orca_plugins/_subscribed/<user>/<plugin>/<file> -> plugin_data/_subscribed/<user>/<plugin>
    orca.host.plugin.storage() refuses while Orca starts up and isn't signed in yet."""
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


def storage_dir(create=True):
    # Resolved once, so the folder Orca approved at start-up is the one used later.
    global _STORAGE
    path = _STORAGE
    if path is None and orca is not None:
        try:
            path = Path(orca.host.plugin.storage())
        except Exception:
            path = _guess_orca_storage()
    if path is None:
        path = Path(os.environ.get("LISTING_EXPORTER_STORAGE") or temp_storage())
    _STORAGE = path
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def has_temp_files() -> bool:
    """True while saved quotes or listings from an older version still need copying out of the temp folder."""
    old, new = temp_storage(), storage_dir(create=False)
    return old != new and not (new / MOVED_NOTE).exists() and any((old / d).is_dir() for d in ("quotes", "listings"))


def copy_temp_files() -> int:
    """Copy quotes and listings saved in the temp folder into the plugin's own folder, once. Never replaces
    or deletes a file: a different file with the same name is kept beside it. Returns how many were copied."""
    if not has_temp_files():
        return 0
    old, new, count = temp_storage(), storage_dir(), 0

    def stop(err):
        raise err   # os.walk skips folders it can't read; that must not count as done

    for sub in ("quotes", "listings"):
        if not (old / sub).is_dir():
            continue
        for folder, dirs, names in os.walk(old / sub, onerror=stop):
            if "upload these" in dirs:   # made again each time by "Show files to drag in"
                dirs.remove("upload these")
            for name in names:
                src = Path(folder) / name
                blob = src.read_bytes()
                dst = new / src.relative_to(old)
                n = 1
                while dst.exists() and dst.read_bytes() != blob:
                    n += 1
                    dst = new / src.relative_to(old).with_name(f"{src.stem} ({n}){src.suffix}")
                if dst.exists():
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                part = dst.with_name(dst.name + ".part")   # so a half-written copy never looks finished
                part.write_bytes(blob)
                os.replace(part, dst)
                count += 1
    (new / MOVED_NOTE).write_text(f"{count} file(s) copied from {old}\n", encoding="utf-8")
    return count


def orca_temp_root() -> str:
    return os.path.join(tempfile.gettempdir(), "orcaslicer_model")


# ---------------------------------------------------------------- finding sliced plates
SESSION_LOOKBACK_DAYS = 31


def find_session_gcodes() -> list[str]:
    """Orca writes each sliced plate to <temp>/orcaslicer_model/<Day_Mon_DD>/<session>/Metadata/.<pid>.<plate>.gcode."""
    base = orca_temp_root()
    # Each Orca window has its own session folder "HH_MM_SS#<process id>#N": prefer this window's.
    own_ids = {str(os.getpid())}
    try:
        own_ids.add(str(os.getppid()))
    except Exception:
        pass
    # The day in the path is when Orca made the folder, not when the plate was sliced: a window left open for
    # days keeps writing to its first day's folder. So look back a month for this window's own folders, and
    # only at today and yesterday for anyone else's.
    own, others = [], []
    now = time.localtime(time.time())
    for back in range(SESSION_LOOKBACK_DAYS + 1):
        t = time.localtime(time.mktime((now.tm_year, now.tm_mon, now.tm_mday - back, 12, 0, 0, 0, 0, -1)))
        folder = os.path.join(base, f"{_DAYS[t.tm_wday]}_{_MONTHS[t.tm_mon - 1]}_{t.tm_mday:02d}")
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            path = os.path.join(folder, name)
            parts = name.split("#")
            is_own = len(parts) > 1 and parts[1] in own_ids
            if (is_own or back <= 1) and os.path.isdir(path):
                (own if is_own else others).append(path)
    sessions = sorted(own or others, key=os.path.getmtime, reverse=True)
    for session in sessions:
        found = []
        meta = os.path.join(session, "Metadata")
        try:
            for f in os.listdir(meta):
                if f.endswith(".gcode"):
                    found.append(os.path.join(meta, f))
        except OSError:
            pass
        if found:
            return sorted(found, key=os.path.getmtime, reverse=True)
    return []


# ---------------------------------------------------------------- reading G-code
_THUMB_RE = re.compile(r"^; (thumbnail(?:_PNG|_JPG)?) begin (\d+)x(\d+) \d+\s*\n(.*?)^; \1 end", re.M | re.S)
_OBJ_LINE = re.compile(r"^; printing object (.+?) id:\d+ copy \d+\s*$", re.M)
_OBJ_DEFINE = re.compile(r"^EXCLUDE_OBJECT_DEFINE NAME=(\S+?)(?:_id_\d+_copy_\d+)?\s", re.M)
_KV_RE = re.compile(r"^;\s*([A-Za-z0-9_ \[\]()]+?)\s*[=:]\s*(.*?)\s*$")

COLOUR_NAMES = [
    ("Black", (20, 20, 20)), ("White", (245, 245, 245)), ("Grey", (128, 128, 128)), ("Silver", (192, 192, 192)),
    ("Red", (220, 30, 30)), ("Orange", (245, 130, 30)), ("Yellow", (245, 220, 40)), ("Green", (40, 170, 60)),
    ("Lime", (150, 220, 50)), ("Teal", (0, 150, 136)), ("Blue", (30, 80, 220)), ("Light blue", (110, 180, 240)),
    ("Navy", (20, 30, 100)), ("Purple", (130, 50, 190)), ("Pink", (240, 120, 180)), ("Brown", (120, 75, 40)),
    ("Beige", (225, 205, 165)), ("Gold", (200, 165, 50)),
]

BED_TEMP_KEYS = {
    "Cool Plate": "cool_plate_temp", "Textured Cool Plate": "textured_cool_plate_temp",
    "Engineering Plate": "eng_plate_temp", "High Temp Plate": "hot_plate_temp",
    "Textured PEI Plate": "textured_plate_temp", "Supertack Plate": "supertack_plate_temp",
}

SUPPORT_NAMES = {"normal(auto)": "normal (auto)", "tree(auto)": "tree (auto)",
                 "normal(manual)": "normal (painted)", "tree(manual)": "tree (painted)"}
BRIM_NAMES = {"no_brim": "", "auto_brim": "auto", "outer_only": "outer", "inner_only": "inner",
              "outer_and_inner": "outer and inner", "brim_ears": "brim ears", "painted": "painted"}


def colour_name(hex_colour: str) -> str:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})(?:[0-9a-fA-F]{2})?", (hex_colour or "").strip())
    if not m:
        return ""
    v = int(m.group(1), 16)
    rgb = ((v >> 16) & 255, (v >> 8) & 255, v & 255)
    return min(COLOUR_NAMES, key=lambda c: sum((a - b) ** 2 for a, b in zip(c[1], rgb)))[0]


def _split(v: str) -> list[str]:
    return [x.strip().strip('"') for x in re.split(r"[;,]", v or "")] if v else []


def _num(v, default=0.0):
    try:
        return float(str(v).strip().rstrip("%"))
    except (TypeError, ValueError):
        return default


def _fmt_num(x: float, digits=2) -> str:
    """'0.2' for 0.20; '' for zero, so unknown values drop out of the listing."""
    if not x:
        return ""
    return f"{x:.{digits}f}".rstrip("0").rstrip(".")


def read_gcode(path: str) -> tuple[str, str]:
    size = os.path.getsize(path)
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        head = f.read(3_000_000)
        if size > 3_000_000:
            f.seek(max(0, size - 200_000))
            tail = f.read()
        else:
            tail = head[-200_000:]
    return head, tail


def parse_settings(head: str, tail: str) -> dict:
    """Every '; key = value' line from the header block and the config footer."""
    cfg = {}
    hb = re.search(r"; HEADER_BLOCK_START(.*?); HEADER_BLOCK_END", head, re.S)
    for line in (hb.group(1) if hb else head[:4000]).splitlines():
        m = _KV_RE.match(line)
        if m:
            cfg[m.group(1).strip()] = m.group(2)
    for line in tail.splitlines():
        if not line.startswith(";") or "=" not in line:
            continue
        k, v = line.lstrip(";").split("=", 1)
        cfg[k.strip()] = v.strip()
    return cfg


def best_thumbnail(head: str) -> str:
    """The biggest PNG or JPG preview Orca embedded, as a data URL ('' if none)."""
    best, best_px = "", 0
    for m in _THUMB_RE.finditer(head):
        kind, w, h, body = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
        data = "".join(l[1:].strip() for l in body.splitlines() if l.startswith(";"))
        try:
            raw = base64.b64decode(data, validate=False)
        except Exception:
            continue
        if raw[:8] == b"\x89PNG\r\n\x1a\n":
            mime = "image/png"
        elif raw[:3] == b"\xff\xd8\xff":
            mime = "image/jpeg"
        else:  # QOI and friends: a browser can't show them
            continue
        if w * h > best_px:
            best, best_px = f"data:{mime};base64,{base64.b64encode(raw).decode()}", w * h
    return best


def clean_name(name: str) -> str:
    name = str(name).strip().strip("'\"")
    name = re.sub(r"[ ._](stl|3mf|obj|step|stp|amf|drc|ply)$", "", name, flags=re.I)
    name = re.sub(r"[_]+", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def printer_name(cfg: dict) -> str:
    groups = [g.strip().strip('"') for g in (cfg.get("inherits_group") or "").split(";")]
    for g in reversed(groups):
        if g and "@" not in g:
            return re.sub(r"\s*\d+(\.\d+)?\s*nozzle$", "", g).strip()
    dpp = cfg.get("default_print_profile", "")
    if "@" in dpp:
        return re.sub(r"\s*\d+(\.\d+)?\s*nozzle$", "", dpp.split("@", 1)[1]).strip()
    return re.sub(r"\s*-\s*Copy$", "", (cfg.get("printer_settings_id") or "").strip('"')).strip()


def describe_plate(path: str) -> dict:
    """Everything a listing needs from one sliced plate."""
    head, tail = read_gcode(path)
    cfg = parse_settings(head, tail)

    objs = []
    for n in _OBJ_LINE.findall(head) or [n.replace("_", " ") for n in _OBJ_DEFINE.findall(head)]:
        n = clean_name(n)
        if n and n not in objs:
            objs.append(n)

    types = _split(cfg.get("filament_type"))
    colours = _split(cfg.get("filament_colour"))
    vendors = _split(cfg.get("filament_vendor"))
    grams = [_num(x) for x in _split(cfg.get("filament used [g]"))]
    mm = [_num(x) for x in _split(cfg.get("filament used [mm]"))]
    temps = _split(cfg.get("nozzle_temperature"))
    costs = [_num(x) for x in _split(cfg.get("filament_cost"))]
    bed_type = cfg.get("curr_bed_type", "")
    bed_temps = _split(cfg.get(BED_TEMP_KEYS.get(bed_type, "hot_plate_temp")))

    filaments = []
    n = max(len(types), len(grams), 1)
    for i in range(n):
        g = grams[i] if i < len(grams) else 0.0
        if grams and g <= 0:
            continue  # loaded in a slot but not used on this plate
        vendor = vendors[i] if i < len(vendors) else ""
        filaments.append({
            "slot": i + 1,
            "type": types[i] if i < len(types) else "",
            "colour": colours[i] if i < len(colours) else "",
            "colour_name": colour_name(colours[i] if i < len(colours) else ""),
            "vendor": "" if vendor in ("(Unknown)", "Generic") else vendor,
            "grams": round(g, 2),
            "meters": round((mm[i] if i < len(mm) else 0.0) / 1000, 2),
            "nozzle_temp": temps[i] if i < len(temps) else "",
            "bed_temp": bed_temps[i] if i < len(bed_temps) else "",
            "cost_per_kg": round(costs[i], 2) if i < len(costs) else 0.0,   # the filament preset's price
        })

    support = "none"
    if cfg.get("enable_support") == "1":
        st = cfg.get("support_type", "")
        support = SUPPORT_NAMES.get(st, st.replace("(", " (")) or "yes"
        if cfg.get("support_on_build_plate_only") == "1":
            support += ", build plate only"

    gen = re.search(r"generated by (\S+) ([\d.]+\S*)", head[:400])
    plate_m = re.match(r"^\.\d+\.(\d+)\.gcode$", os.path.basename(path))
    total_g = _num(cfg.get("total filament used [g]")) or sum(f["grams"] for f in filaments)

    return {
        "path": path,
        "plate": int(plate_m.group(1)) + 1 if plate_m else None,
        "sliced": os.path.getmtime(path),
        "objects": objs,
        "thumbnail": best_thumbnail(head),
        "slicer": f"{gen.group(1)} {gen.group(2)}" if gen else "OrcaSlicer",
        "printer": printer_name(cfg),
        "nozzle": _fmt_num(_num(_split(cfg.get("nozzle_diameter"))[0] if cfg.get("nozzle_diameter") else 0)),
        "layer_height": _fmt_num(_num(cfg.get("layer_height"))),
        "first_layer": _fmt_num(_num(cfg.get("initial_layer_print_height"))),
        "walls": cfg.get("wall_loops", ""),
        "top_layers": cfg.get("top_shell_layers", ""),
        "bottom_layers": cfg.get("bottom_shell_layers", ""),
        "infill": cfg.get("sparse_infill_density", ""),
        "infill_pattern": cfg.get("sparse_infill_pattern", "").replace("_", " "),
        "support": support,
        "brim": BRIM_NAMES.get(cfg.get("brim_type", ""), cfg.get("brim_type", "")),
        "raft": cfg.get("raft_layers", "0") not in ("", "0"),
        "ironing": cfg.get("ironing", "1") != "0" and cfg.get("ironing_type", "no ironing") not in ("", "no ironing"),
        "prime_tower": cfg.get("enable_prime_tower") == "1",
        "bed_type": bed_type,
        "time": cfg.get("estimated printing time (normal mode)", "").strip(),
        "seconds": parse_duration(cfg.get("estimated printing time (normal mode)", "")),
        "parts": count_parts(head, objs),
        "layers": cfg.get("total layer number") or cfg.get("total layers count", ""),
        "height": _fmt_num(_num(cfg.get("max_z_height"))),
        "total_grams": round(total_g, 1),
        "total_meters": round(sum(f["meters"] for f in filaments), 2),
        "filaments": filaments,
    }


_PART_LINE = re.compile(r"^; printing object .+? id:(\d+) copy (\d+)\s*$", re.M)


def parse_duration(text: str) -> int:
    """'1d 2h 3m 4s' (Orca's estimated time) -> seconds."""
    total = 0
    for n, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([dhms])", text or ""):
        total += float(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[unit]
    return int(round(total))


def count_parts(head: str, objs) -> int:
    """How many parts the plate prints: each object and each copy of it counts once."""
    parts = set(_PART_LINE.findall(head))
    if parts:
        return len(parts)
    defined = _OBJ_DEFINE.findall(head)
    return len(defined) or len(objs) or 1


def plate_label(info: dict) -> str:
    objs = info["objects"]
    what = ", ".join(objs[:3]) + (f" +{len(objs) - 3} more" if len(objs) > 3 else "") if objs else "Plate"
    bits = ([f"Plate {info['plate']}"] if info.get("plate") else []) + [what]
    if info["time"]:
        bits.append(info["time"])
    if info["total_grams"]:
        bits.append(f"{info['total_grams']} g")
    bits.append("sliced " + time.strftime("%H:%M", time.localtime(info["sliced"])))
    return " · ".join(bits)


def project_name() -> str:
    if orca is None:
        return ""
    try:
        p = orca.host.plater().project_path()
        if p:
            return clean_name(os.path.basename(p))
    except Exception:
        pass
    return ""


# ---------------------------------------------------------------- saving
def slug(text: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", text, flags=re.U).strip()
    return re.sub(r"\s+", " ", s)[:80] or "listing"


def save_listing(title: str, platform: str, markdown: str, thumbnail: str) -> str:
    folder = storage_dir() / "listings" / slug(title)
    folder.mkdir(parents=True, exist_ok=True)
    md = folder / f"{slug(title)} - {slug(platform)}.md"
    md.write_text(markdown, encoding="utf-8")
    m = re.match(r"data:image/(png|jpeg);base64,(.+)", thumbnail or "")
    if m:
        ext = "png" if m.group(1) == "png" else "jpg"
        (folder / f"preview.{ext}").write_bytes(base64.b64decode(m.group(2)))
    return str(md)


# ---------------------------------------------------------------- price quotes
# The page asks for a quote whenever a box changes; the sums live here so they can be tested. The PDF is a
# picture the page draws on a canvas (so no PDF library is needed), wrapped in a one-page PDF here.
QUOTE_DEFAULTS = {
    "rate_mode": "typed",     # "typed": the hourly rate as typed. "worked": from the machine's costs below
    "rate": 1.5,              # machine cost per hour
    "purchase": 0.0, "life_hours": 5000.0, "maintenance": 0.0, "watts": 150.0, "kwh_price": 0.30,
    "labour_plate": 0.0, "labour_part": 0.0,
    "failure_pct": 10.0, "waste_pct": 5.0, "packaging": 0.0,
    "margin_pct": 40.0, "rounding": "0.5",
    "filament_prices": {},    # slot number -> your price per kg, used instead of the preset's
    "currency": "$", "business": "", "details": "", "customer": "", "notes": "", "valid_days": 30,
    "show_breakdown": False,
}
QUOTE_ROUNDING = ("0", "0.05", "0.1", "0.5", "1", "5", "10")
MAX_MARGIN_PCT = 95.0
MAX_LOGO_CHARS = 400_000
MAX_QUOTE_JPEG_BYTES = 8 * 1024 * 1024


def _amount(v, default=0.0, top=None) -> float:
    """A typed number: commas allowed as the decimal mark, never below 0."""
    try:
        x = float(str(v).strip().replace(",", ".")) if str(v).strip() != "" else float(default)
    except (TypeError, ValueError):
        x = float(default)
    if x != x or x < 0:   # NaN or negative
        x = 0.0
    return min(x, top) if top is not None else x


def quote_inputs(given) -> dict:
    """The quote settings with defaults filled in and anything unknown dropped."""
    given = given if isinstance(given, dict) else {}
    out = {}
    for k, default in QUOTE_DEFAULTS.items():
        v = given.get(k, default)
        if isinstance(default, bool):
            out[k] = bool(v)
        elif isinstance(default, (int, float)):
            out[k] = _amount(v, default)
        elif isinstance(default, dict):
            out[k] = {str(s): str(p)[:20] for s, p in (v.items() if isinstance(v, dict) else []) if str(p).strip()}
        else:
            out[k] = str(v if v is not None else "")[:2000]
    if out["rate_mode"] not in ("typed", "worked"):
        out["rate_mode"] = "typed"
    if out["rounding"] not in QUOTE_ROUNDING:
        out["rounding"] = QUOTE_DEFAULTS["rounding"]
    out["currency"] = out["currency"][:6]
    out["valid_days"] = int(min(out["valid_days"], 3650))
    return out


def machine_rate(q: dict) -> float:
    """Machine cost per hour: as typed, or (purchase + maintenance) / lifetime hours + power used."""
    if q.get("rate_mode") != "worked":
        return _amount(q.get("rate"))
    life = _amount(q.get("life_hours"))
    wear = (_amount(q.get("purchase")) + _amount(q.get("maintenance"))) / life if life > 0 else 0.0
    power = _amount(q.get("watts")) / 1000 * _amount(q.get("kwh_price"))
    return wear + power


def round_up(x: float, step: float) -> float:
    """Round a price up to the next step (0.5 -> 12.10 becomes 12.50). Step 0 only rounds to cents."""
    import math
    if step <= 0:
        return round(x, 2)
    return round(math.ceil(round(x / step, 6)) * step, 2)


def quote_breakdown(plate: dict, given) -> dict:
    """Everything the quote shows, worked out from the sliced plate and the quote settings."""
    q = quote_inputs(given)
    plate = plate or {}
    hours = (plate.get("seconds") or 0) / 3600
    parts = max(int(plate.get("parts") or 1), 1)
    rate = machine_rate(q)
    lines, filament, unpriced = [], 0.0, 0
    for fil in plate.get("filaments") or []:
        mine = q["filament_prices"].get(str(fil.get("slot")), "")
        price = _amount(mine) if mine else _amount(fil.get("cost_per_kg"))
        source = "yours" if mine else ("preset" if price else "none")
        unpriced += source == "none"
        cost = (fil.get("grams") or 0) / 1000 * price
        filament += cost
        lines.append({"slot": fil.get("slot"), "type": fil.get("type") or "", "colour": fil.get("colour") or "",
                      "colour_name": fil.get("colour_name") or "", "grams": fil.get("grams") or 0,
                      "price_kg": round(price, 2), "preset_kg": fil.get("cost_per_kg") or 0, "source": source,
                      "cost": round(cost, 4)})
    machine = hours * rate
    waste = filament * q["waste_pct"] / 100
    labour = q["labour_plate"] + q["labour_part"] * parts
    making = machine + filament + waste + labour
    failure = making * q["failure_pct"] / 100
    cost = making + failure + q["packaging"]
    margin = min(q["margin_pct"], MAX_MARGIN_PCT)
    raw = cost / (1 - margin / 100) if cost else 0.0
    price = round_up(raw, float(q["rounding"]))
    return {
        "hours": hours, "parts": parts, "rate": rate, "filaments": lines, "unpriced": unpriced,
        "grams": round(sum(l["grams"] for l in lines), 2),
        "machine": machine, "filament": filament, "waste": waste, "labour": labour, "failure": failure,
        "packaging": q["packaging"], "cost": cost, "margin_pct": margin, "price_before_rounding": raw,
        "price": price, "profit": price - cost, "per_part": round(price / parts, 2),
        "real_margin_pct": (price - cost) / price * 100 if price else 0.0,
    }


def quote_label(number: int, revision: int = 0) -> str:
    return f"Q-{int(number):04d}" + (f"-R{int(revision)}" if revision else "")


def jpeg_size(data: bytes) -> tuple[int, int]:
    """(width, height) from a JPEG's frame header. Raises ValueError for anything else."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + seg
    raise ValueError("no JPEG frame header")


def pdf_from_jpeg(jpeg: bytes) -> bytes:
    """A one-page PDF showing the picture across a full A4-wide page (height follows the picture)."""
    w, h = jpeg_size(jpeg)
    pw = 595.28
    ph = round(pw * h / w, 2)
    content = f"q {pw} 0 0 {ph} 0 0 cm /Im0 Do Q".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw} {ph}] /Resources << /XObject << /Im0 4 0 R >> >> "
        f"/Contents 5 0 R >>".encode(),
        f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB /BitsPerComponent 8 "
        f"/Filter /DCTDecode /Length {len(jpeg)} >>\nstream\n".encode() + jpeg + b"\nendstream",
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def quote_exists(label: str) -> bool:
    return (storage_dir(create=False) / "quotes" / f"{label}.pdf").exists()


def save_quote(label: str, jpeg_data_url: str, summary: str) -> str:
    """Write <storage>/quotes/<label>.pdf (and the copy-summary text beside it). Returns the PDF's path."""
    m = re.match(r"data:image/jpeg;base64,(.+)", jpeg_data_url or "", re.S)
    if not m:
        raise ValueError("The quote picture didn't arrive.")
    jpeg = base64.b64decode(m.group(1))
    if len(jpeg) > MAX_QUOTE_JPEG_BYTES:
        raise ValueError("The quote picture is too big.")
    if not re.fullmatch(r"Q-\d{4,}(?:-R\d+)?", label):
        raise ValueError("Bad quote number.")
    folder = storage_dir() / "quotes"
    folder.mkdir(parents=True, exist_ok=True)
    pdf = folder / f"{label}.pdf"
    pdf.write_bytes(pdf_from_jpeg(jpeg))
    (folder / f"{label}.txt").write_text(summary or "", encoding="utf-8")
    return str(pdf)


def _explorer_exe() -> str:
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe")


def reveal_in_file_manager(path: str):
    if os.name == "nt":
        subprocess.Popen([_explorer_exe(), "/select,", path])
    elif sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


# ---------------------------------------------------------------- model files from the plate
def _flat(seq):
    out = []
    for x in seq:
        if isinstance(x, (list, tuple)):
            out.extend(x)
        else:
            try:
                out.extend(list(x))
            except TypeError:
                out.append(x)
    return out


def _mat4(m):
    try:
        rows = [list(r) for r in m]
        if len(rows) == 4 and all(len(r) == 4 for r in rows):
            return [[float(v) for v in r] for r in rows]
        flat = _flat(m)
        if len(flat) == 16:
            return [[float(v) for v in flat[i * 4:i * 4 + 4]] for i in range(4)]
    except Exception:
        pass
    return [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]


def _matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _is_model_part(vol) -> bool:
    for attr in ("is_negative_volume", "is_modifier", "is_support_blocker", "is_support_enforcer"):
        try:
            if getattr(vol, attr)():
                return False
        except Exception:
            pass
    return True


def read_plate_meshes(wanted_names) -> list[tuple[str, list]]:
    """[(object name, [(x,y,z) x3 per triangle in world size/orientation])] for the objects in
    OrcaSlicer's model whose names match the sliced plate (all objects if none match).
    Must run on the thread that delivers page messages (it reads Orca's live model)."""
    model = orca.host.model() if hasattr(orca.host, "model") else orca.host.plater().model()
    objs = list(model.objects())
    wanted = {clean_name(n).lower() for n in wanted_names or []}
    pick = [o for o in objs if clean_name(getattr(o, "name", "")).lower() in wanted] or objs
    out = []
    for o in pick:
        name = clean_name(getattr(o, "name", "") or "model") or "model"
        insts = list(o.instances())
        inst = _mat4(insts[0].matrix()) if insts else _mat4(None)
        tris = []
        for vol in o.volumes():
            if not _is_model_part(vol):
                continue
            mesh = vol.mesh()
            V = _flat(mesh.vertices())
            F = _flat(mesh.triangles())
            M = _matmul(inst, _mat4(vol.matrix()))
            pts = [(M[0][0] * V[i] + M[0][1] * V[i + 1] + M[0][2] * V[i + 2] + M[0][3],
                    M[1][0] * V[i] + M[1][1] * V[i + 1] + M[1][2] * V[i + 2] + M[1][3],
                    M[2][0] * V[i] + M[2][1] * V[i + 1] + M[2][2] * V[i + 2] + M[2][3]) for i in range(0, len(V) - 2, 3)]
            det = (M[0][0] * (M[1][1] * M[2][2] - M[1][2] * M[2][1]) - M[0][1] * (M[1][0] * M[2][2] - M[1][2] * M[2][0])
                   + M[0][2] * (M[1][0] * M[2][1] - M[1][1] * M[2][0]))
            for i in range(0, len(F) - 2, 3):
                a, b, c = pts[int(F[i])], pts[int(F[i + 1])], pts[int(F[i + 2])]
                tris.append((a, c, b) if det < 0 else (a, b, c))
        if tris:
            out.append((name, tris))
    return out


def stl_bytes(tris, name="model") -> bytes:
    """Binary STL, moved so the model sits on z=0 centred on x/y (as most sites expect)."""
    xs = [p[0] for t in tris for p in t]; ys = [p[1] for t in tris for p in t]; zs = [p[2] for t in tris for p in t]
    dx, dy, dz = -(min(xs) + max(xs)) / 2, -(min(ys) + max(ys)) / 2, -min(zs)
    buf = bytearray(name.encode("ascii", "replace")[:80].ljust(80, b" "))
    buf += struct.pack("<I", len(tris))
    pack = struct.Struct("<12fH").pack
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
        buf += pack(nx / ln, ny / ln, nz / ln, a[0] + dx, a[1] + dy, a[2] + dz,
                    b[0] + dx, b[1] + dy, b[2] + dz, c[0] + dx, c[1] + dy, c[2] + dz, 0)
    return bytes(buf)


# ---------------------------------------------------------------- Thingiverse (official API)
# Thingiverse needs an "app" for sign-in. Create one at https://www.thingiverse.com/apps/create
# with the Callback URL http://127.0.0.1:12345/ and paste its Client ID here (or in the
# plugin's Upload view). Sign-in uses the token ("implicit") flow, so no client secret is needed.
THINGIVERSE_CLIENT_ID = "520d37fccfbebbeba581"  # app 12531 "Listing Exporter for OrcaSlicer" (public ID, no secret used)
TV_API = "https://api.thingiverse.com"
TV_WEB = "https://www.thingiverse.com"
TV_PORT = 12345
TV_LOGIN_TIMEOUT_S = 300
USER_AGENT = f"ListingExporter/{VERSION} (OrcaSlicer plugin)"

# The licence codes Thingiverse accepts (from its API's PostThingsBodyLicense)
TV_LICENSES = {
    "CC BY 4.0": "cc", "CC BY-SA 4.0": "cc-sa", "CC BY-ND 4.0": "cc-nd",
    "CC BY-NC-SA 4.0": "cc-nc-sa", "CC BY-NC-ND 4.0": "cc-nc-nd", "CC0 (public domain)": "pd0",
    "GPL": "gpl", "LGPL": "lgpl", "BSD": "bsd",
}

_TV_DONE_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Thingiverse sign-in</title>
<style>body{background:#16181c;color:#e6e6e6;font-family:Segoe UI,Arial,sans-serif;display:flex;
align-items:center;justify-content:center;height:100vh;margin:0}.c{text-align:center;background:#1f2329;
border:1px solid #343942;border-radius:12px;padding:32px 40px}h2{margin:0 0 8px;color:#fb923c}p{margin:0;color:#9aa3af}</style>
</head><body><div class="c"><h2 id="h">Finishing sign-in…</h2><p id="p">One moment.</p></div>
<script>
const q = new URLSearchParams(location.hash.slice(1));
const t = q.get("access_token");
fetch("/token?" + new URLSearchParams({access_token: t || "", error: q.get("error") || ""}))
  .then(r => r.ok ? r.text() : Promise.reject())
  .then(() => { h.textContent = t ? "Signed in to Thingiverse" : "Sign-in didn't finish";
               p.textContent = t ? "You can close this tab and go back to OrcaSlicer." : "Go back to OrcaSlicer and try again."; })
  .catch(() => { h.textContent = "Sign-in didn't finish"; p.textContent = "Go back to OrcaSlicer and try again."; });
</script></body></html>"""
_TV_DONE_TEXTS = ("Thingiverse sign-in", "Finishing sign-in…", "One moment.", "Signed in to Thingiverse",
                  "Sign-in didn't finish", "You can close this tab and go back to OrcaSlicer.",
                  "Go back to OrcaSlicer and try again.")


def _in_ui_language(page: str, texts) -> str:
    """A page served to the web browser, in the language the tab is using."""
    for text in texts:
        page = page.replace(text, tr(text))
    return page


class ThingiverseLogin:
    """One sign-in attempt. Thingiverse sends the browser back to http://127.0.0.1:12345/
    with the token in the part of the address a server can't see (#access_token=...),
    so the page we serve reads it and hands it to /token. Calls on_token(token) or
    on_error(message) once, from a worker thread."""

    def __init__(self, client_id, on_token, on_error):
        self.client_id = client_id
        self._on_token, self._on_error = on_token, on_error
        self._server = None
        self._done = threading.Event()

    def url(self) -> str:
        return f"{TV_WEB}/login/oauth/authorize?" + urllib.parse.urlencode({
            "client_id": self.client_id, "redirect_uri": f"http://127.0.0.1:{TV_PORT}/",
            "response_type": "token"})

    def start(self) -> str:
        outer = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def _send(self, code, body, ctype="text/html; charset=utf-8"):
                data = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path == "/":
                    self._send(200, _in_ui_language(_TV_DONE_PAGE, _TV_DONE_TEXTS))
                elif parsed.path == "/token":
                    qs = urllib.parse.parse_qs(parsed.query)
                    token = (qs.get("access_token") or [""])[0]
                    self._send(200, "ok", "text/plain")
                    if token:
                        outer._finish(lambda: outer._on_token(token))
                    else:
                        err = (qs.get("error") or [""])[0] or "Thingiverse didn't send a sign-in token."
                        outer._finish(lambda: outer._on_error(err))
                else:
                    self._send(404, "not found", "text/plain")

            def log_message(self, *args):
                pass

        try:
            srv = socketserver.TCPServer(("127.0.0.1", TV_PORT), _Handler, bind_and_activate=False)
            srv.allow_reuse_address = False
            srv.server_bind()
            srv.server_activate()
        except OSError as exc:
            raise RuntimeError(f"Port {TV_PORT} is busy, so Thingiverse can't send you back ({exc}). "
                               "Close whatever uses it and try again.")
        self._server = srv
        threading.Thread(target=lambda: srv.serve_forever(poll_interval=0.3), daemon=True).start()
        threading.Thread(target=self._watchdog, daemon=True).start()
        return self.url()

    def _watchdog(self):
        if not self._done.wait(TV_LOGIN_TIMEOUT_S):
            self._finish(lambda: self._on_error("Thingiverse sign-in timed out. Click Sign in to try again."))

    def cancel(self):
        self._finish(None)

    def _finish(self, callback):
        if self._done.is_set():
            return
        self._done.set()
        srv = self._server
        if srv is not None:
            threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
        if callback is not None:
            threading.Thread(target=callback, daemon=True).start()


def _multipart(fields: dict, file_field: str, filename: str, data: bytes) -> tuple[bytes, str]:
    boundary = "----ListingExporter" + uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode("utf-8")
    out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode("utf-8")
    out += data + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def http_request(method, url, token="", json_body=None, form=None, raw=None, ctype=None, timeout=60):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if json_body is not None:
        data, headers["Content-Type"] = json.dumps(json_body).encode("utf-8"), "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif raw is not None:
        data, headers["Content-Type"] = raw, ctype
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        try:
            j = json.loads(detail)
            detail = j.get("error") or j.get("message") or detail
        except Exception:
            pass
        raise RuntimeError(f"{exc.code} from {urllib.parse.urlparse(url).netloc}: {detail}") from None
    try:
        return json.loads(body) if body.strip() else {}
    except ValueError:
        return {"raw": body}


def safe_url(url: str) -> str:
    """Encode spaces and other unsafe characters a server may leave in a URL it hands back."""
    return urllib.parse.quote(url, safe=":/?&=%#@+,;~!$'()*[]")


def tv_me(token: str) -> str:
    me = http_request("GET", f"{TV_API}/users/me", token)
    return str(me.get("name") or me.get("full_name") or "")


def tv_upload(token, thing: dict, files: list[tuple[str, bytes]], publish: bool, progress, approve_host) -> dict:
    """Create the thing as a draft, upload every file, then publish it if asked.
    progress(text) reports each step; approve_host(url) gets OrcaSlicer's OK for the
    storage server Thingiverse hands out for each file."""
    progress("Creating the listing…")
    created = http_request("POST", f"{TV_API}/things", token, json_body={**thing, "is_wip": True})
    thing_id = created.get("id")
    if not thing_id:
        raise RuntimeError(f"Thingiverse didn't return a thing id: {str(created)[:200]}")
    for i, (name, data) in enumerate(files, 1):
        progress(f"Uploading {name} ({i}/{len(files)})…")
        prep = http_request("POST", f"{TV_API}/things/{thing_id}/files", token, json_body={"filename": name})
        action, fields = prep.get("action"), prep.get("fields") or {}
        if not action or "success_action_redirect" not in fields:
            raise RuntimeError(f"Thingiverse didn't give an upload address for {name}.")
        approve_host(action)
        body, ctype = _multipart(fields, "file", name, data)
        http_request("POST", safe_url(action), raw=body, ctype=ctype, timeout=600)
        http_request("POST", safe_url(fields["success_action_redirect"]), token, form=fields)
    if publish:
        progress("Publishing…")
        http_request("POST", f"{TV_API}/things/{thing_id}/publish", token)
    return {"id": thing_id, "url": f"{TV_WEB}/thing:{thing_id}", "published": publish}


def open_in_system_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open_new_tab(url))
    except Exception:
        return False


def approve_host_on_ui_thread(url: str) -> None:
    """OrcaSlicer asks the user about a new web address when a request to it is audited
    on the UI thread (the same trick the Cloud Uploader uses)."""
    p = urllib.parse.urlparse(url)
    if p.scheme and p.netloc:
        sys.audit("urllib.Request", f"{p.scheme}://{p.netloc}", None, {}, "POST")


# ---------------------------------------------------------------- assisted upload (no API)
ASSISTED = {
    "printables": {"url": "https://www.printables.com/model/create", "step": "The New Model page opens (sign in first if asked)."},
    "makerworld": {"url": "https://makerworld.com/en/my/models/publish?type=original", "step": "The Publish Model page opens (sign in first if asked). MakerWorld needs a Bambu Studio 3MF."},
    "creality": {"url": "https://www.crealitycloud.com/create-model", "step": "The Upload 3D Models page opens (sign in first if asked)."},
    "cults": {"url": "https://cults3d.com/en/creations/new", "step": "Sign in. The upload page opens directly."},
}

# ---------------------------------------------------------------- browser helper (fills the upload forms)
# The plugin keeps the listing and files on a tiny server that only this PC can reach
# (127.0.0.1:12346). The "Listing Exporter Helper" userscript (Tampermonkey) runs on the
# sites' upload pages, asks for the listing and fills the form. The user still clicks Publish.
# Every data request must carry the X-Listing-Exporter header: a web page can't add that
# header without the server's permission (which it never gives), so only the userscript can read.
HELPER_PORT = 12346
HELPER_HEADER = "X-Listing-Exporter"
HELPER_SCRIPT_NAME = "listing-exporter-helper.user.js"
HELPER_JOB_TTL_S = 3 * 3600
HELPER_AUTOFILL_S = 20 * 60
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")


class HelperServer:
    """Serves the userscript and the current listing per site. One per OrcaSlicer session."""

    def __init__(self, on_seen=None):
        self.jobs = {}          # site -> {"fields", "files": [(name, bytes)], "opened": t, "claimed": bool}
        self.on_seen = on_seen  # called with (site, version) when the userscript says hello
        self.seen_version = ""
        self._server = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self):
        if self._server is not None:
            return
        # Reinstalling the plugin loads a fresh copy of this file while the old copy's server
        # still holds the port: shut that one down first (it is remembered on the sys module).
        old = getattr(sys, "_listing_exporter_helper", None)
        if old is not None and old is not self:
            try:
                old.stop(wait=True)
            except Exception:
                pass
        outer = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def _send(self, code, body, ctype="application/json; charset=utf-8"):
                data = body if isinstance(body, bytes) else body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                host = (self.headers.get("Host") or "").lower()
                if host not in (f"127.0.0.1:{HELPER_PORT}", f"localhost:{HELPER_PORT}"):
                    return self._send(403, '{"error":"wrong host"}')  # blocks DNS-rebinding tricks
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                site = (qs.get("site") or [""])[0]
                if parsed.path == "/" + HELPER_SCRIPT_NAME:
                    return self._send(200, helper_userscript(), "text/javascript; charset=utf-8")
                if parsed.path == "/":
                    return self._send(200, _in_ui_language(_HELPER_INFO_PAGE, _HELPER_INFO_TEXTS),
                                      "text/html; charset=utf-8")
                if not self.headers.get(HELPER_HEADER):
                    return self._send(403, '{"error":"helper only"}')
                if parsed.path == "/hello":
                    outer.seen_version = (qs.get("v") or [""])[0]
                    if outer.on_seen:
                        threading.Thread(target=outer.on_seen, args=(site, outer.seen_version), daemon=True).start()
                    return self._send(200, json.dumps({"ok": True, "version": VERSION}))
                job = outer.job(site)
                if parsed.path == "/job":
                    if not job:
                        return self._send(404, '{"error":"no listing for this site"}')
                    return self._send(200, json.dumps(outer.describe(site, job)))
                if parsed.path == "/claimed" and job:
                    job["claimed"] = True
                    return self._send(200, '{"ok":true}')
                if parsed.path == "/file" and job:
                    try:
                        _name, blob = job["files"][int((qs.get("i") or ["-1"])[0])]
                        return self._send(200, blob, "application/octet-stream")
                    except (ValueError, IndexError):
                        pass
                return self._send(404, '{"error":"not found"}')

            def log_message(self, *args):
                pass

        try:
            srv = socketserver.ThreadingTCPServer(("127.0.0.1", HELPER_PORT), _Handler, bind_and_activate=False)
            srv.daemon_threads = True
            srv.allow_reuse_address = False
            srv.server_bind()
            srv.server_activate()
        except OSError as exc:
            raise RuntimeError(f"Port {HELPER_PORT} is busy, so the browser helper can't start ({exc}). "
                               "Close other OrcaSlicer windows running Listing Exporter, or restart OrcaSlicer.")
        self._server = srv
        sys._listing_exporter_helper = self
        threading.Thread(target=lambda: srv.serve_forever(poll_interval=0.5), daemon=True).start()

    def set_job(self, site, fields, files):
        with self._lock:
            self.jobs[site] = {"fields": fields, "files": list(files), "opened": time.time(), "claimed": False}

    def job(self, site):
        j = self.jobs.get(site)
        if j and time.time() - j["opened"] > HELPER_JOB_TTL_S:
            self.jobs.pop(site, None)
            return None
        return j

    @staticmethod
    def describe(site, job) -> dict:
        files = []
        for i, (name, blob) in enumerate(job["files"]):
            files.append({"i": i, "name": name, "size": len(blob),
                          "kind": "image" if name.lower().endswith(IMAGE_EXTS) else "model"})
        return {"site": site, "fields": job["fields"], "files": files,
                "autofill": not job["claimed"] and time.time() - job["opened"] < HELPER_AUTOFILL_S}

    def stop(self, wait=False):
        srv, self._server = self._server, None
        if srv is not None:
            if wait:
                srv.shutdown()
                srv.server_close()
            else:
                threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()


_HELPER_INFO_PAGE = """<!doctype html><meta charset="utf-8"><title>Listing Exporter helper</title>
<body style="background:#16181c;color:#e6e6e6;font-family:Segoe UI,Arial,sans-serif;padding:40px">
<h2 style="color:#fb923c">Listing Exporter is running</h2>
<p>This address only works on this computer. It hands your listing to the
<a style="color:#fdba74" href="/listing-exporter-helper.user.js">Listing Exporter Helper</a> browser script.</p></body>"""
_HELPER_INFO_TEXTS = ("Listing Exporter helper", "Listing Exporter is running",
                      "This address only works on this computer. It hands your listing to the", "browser script.")


# ---------------------------------------------------------------- page ⇄ Python
DEFAULT_PREFS = {
    "license": "CC BY 4.0",
    "signoff": "",
    "links": "",
    "platform": "printables",
    "emoji": True,
    "tv_client_id": "",
    "tv_category": "Other",   # read once to carry an old choice over to "category"
    "category": "",
    "tv_publish": True,
}
SECRET_KEYS = ("tv_token",)
_HELPER = None  # the HelperServer, shared by every page instance in this OrcaSlicer session
MAX_UPLOAD_BYTES = 200 * 1024 * 1024


class ListingController:
    """All page messages go through here, so tests can drive it without OrcaSlicer."""

    def __init__(self, page):
        self.page = page
        self._plates = {}
        self._incoming = {}  # file id -> {"name", "parts": [...], "total"}
        self._files = {}     # file id -> (name, bytes). Kept in memory: OrcaSlicer only lets plugins
                             # open files from its main thread, and uploads run in the background.
        self._login = None
        self._approvals = {}  # host -> threading.Event

    # -- config
    def config(self) -> dict:
        try:
            cfg = json.loads(self.page.get_config() or "{}")
        except Exception:
            cfg = {}
        return {**DEFAULT_PREFS, **cfg}

    def save(self, **changes):
        cfg = self.config()
        cfg.update(changes)
        self.page.save_config(json.dumps(cfg))

    def prefs(self) -> dict:
        cfg = self.config()
        out = {k: v for k, v in cfg.items() if k not in SECRET_KEYS}
        out["tv_signed_in"] = bool(cfg.get("tv_token"))
        out["tv_user"] = cfg.get("tv_user", "")
        out["tv_client_builtin"] = bool(THINGIVERSE_CLIENT_ID)
        return out

    def send(self, msg: dict):
        self.page.post_message(msg)

    def client_id(self) -> str:
        return (self.config().get("tv_client_id") or THINGIVERSE_CLIENT_ID).strip()

    # -- messages
    def handle(self, data):
        if not isinstance(data, dict):
            return
        action = data.get("action")
        try:
            if action in ("ready", "refresh"):
                self.send_plates(data.get("path") or "")
            elif action == "load":
                self.send_plate(data.get("path") or "")
            elif action == "save_prefs":
                given = data.get("prefs", {})
                self.save(**{k: given[k] for k in DEFAULT_PREFS if k in given})
            elif action == "quote":
                self.quote(data)
            elif action == "quote_new":
                self.save(quote_cur=None)
                self.quote(data)
            elif action == "quote_revision":
                cur = self.config().get("quote_cur")
                if isinstance(cur, dict) and cur.get("n"):
                    n, rev = int(cur["n"]), int(cur.get("rev") or 0) + 1
                    while quote_exists(quote_label(n, rev)):
                        rev += 1
                    self.save(quote_cur={"n": n, "rev": rev})
                else:
                    self.send({"type": "toast", "text": "Save this quote as a PDF first, then make a revision of it."})
                self.quote(data)
            elif action == "quote_logo":
                logo = data.get("logo") or ""
                if logo and (len(logo) > MAX_LOGO_CHARS or not re.match(r"data:image/(png|jpeg);base64,", logo)):
                    raise ValueError("That logo picture is too big. Pick a smaller one.")
                self.save(quote_logo=logo)
            elif action == "quote_pdf":
                self.quote_pdf(data)
            elif action == "save":
                plate = self._plates.get(data.get("path") or "") or {}
                out = save_listing(data.get("title") or "listing", data.get("platform") or "listing",
                                   data.get("markdown") or "", plate.get("thumbnail", ""))
                self.send({"type": "saved", "path": out})
            elif action == "reveal":
                path = data.get("path") or ""
                if path and os.path.exists(path):
                    reveal_in_file_manager(path)
            elif action == "open_url":
                url = data.get("url") or ""
                if url.startswith("https://"):
                    open_in_system_browser(url)
            elif action == "file_chunk":
                self.file_chunk(data)
            elif action == "remove_file":
                self._files.pop(data.get("id") or "", None)
            elif action == "tv_sign_in":
                self.tv_sign_in()
            elif action == "tv_sign_out":
                if self._login:
                    self._login.cancel()
                self.save(tv_token="", tv_user="")
                self.send({"type": "prefs", "prefs": self.prefs()})
            elif action == "approve_host":
                host = data.get("host") or ""
                approve_host_on_ui_thread(host)
                ev = self._approvals.get(host)
                if ev:
                    ev.set()
            elif action == "upload":
                self.start_uploads(data)
            elif action == "stage_files":
                self.send({"type": "staged", "path": self.stage_files(data)})
            elif action == "auto_files":
                self.auto_files(data)
            elif action == "helper_job":
                self.helper_job(data)
            elif action == "helper_install":
                self.helper().start()
                url = f"http://127.0.0.1:{HELPER_PORT}/{HELPER_SCRIPT_NAME}"
                if not open_in_system_browser(url):
                    self.send({"type": "error", "error": "Couldn't open your browser. Open this address yourself: " + url})
            elif action == "open_link":  # fixed, known pages only
                url = {"tampermonkey": "https://www.tampermonkey.net/"}.get(data.get("which") or "")
                if url:
                    open_in_system_browser(url)
        except Exception as exc:
            self.send({"type": "error", "error": f"{type(exc).__name__}: {exc}"})

    # -- price quotes
    def quote_number(self) -> tuple[int, int, bool]:
        """(number, revision, saved): the quote being worked on, or the next free number if none is."""
        cfg = self.config()
        cur = cfg.get("quote_cur")
        if isinstance(cur, dict) and cur.get("n"):
            return int(cur["n"]), int(cur.get("rev") or 0), True
        n = int(cfg.get("quote_last") or 0) + 1
        while quote_exists(quote_label(n)):   # saved before the settings were reset, or copied from the temp folder
            n += 1
        return n, 0, False

    def quote(self, data):
        inputs = quote_inputs(data.get("inputs") if "inputs" in data else self.config().get("quote"))
        if "inputs" in data:
            self.save(quote=inputs)
        plate = self._plates.get(data.get("path") or "") or {}
        n, rev, saved = self.quote_number()
        self.send({"type": "quote", "result": quote_breakdown(plate, inputs), "number": quote_label(n, rev),
                   "saved": saved, "inputs": inputs})

    def quote_pdf(self, data):
        n, rev, saved = self.quote_number()
        label = quote_label(n, rev)
        if data.get("number") and data.get("number") != label:
            raise ValueError("The quote number changed. Press Save PDF again.")
        key = str(data.get("key") or "")[:1000]
        if saved and quote_exists(label) and (self.config().get("quote_cur") or {}).get("key") != key:
            # Another job, customer or day: never replace the saved quote. The number is drawn in the picture,
            # so the page draws it again with the next number and sends it back.
            self.save(quote_cur=None)
            self.send({"type": "quote_renumber", "number": quote_label(self.quote_number()[0]), "old": label})
            return
        path = save_quote(label, data.get("jpeg") or "", data.get("summary") or "")
        self.save(quote_last=max(n, int(self.config().get("quote_last") or 0)),
                  quote_cur={"n": n, "rev": rev, "key": key})
        self.send({"type": "quote_saved", "path": path, "number": label})

    # -- plates
    def send_plates(self, wanted: str):
        plates = []
        for p in find_session_gcodes():
            try:
                info = describe_plate(p)
            except Exception:
                continue
            self._plates[p] = info
            plates.append({"path": p, "label": plate_label(info), "sliced": info["sliced"], "plate": info["plate"]})
        newest = max((p["sliced"] for p in plates), default=0)
        batch = [p for p in plates if newest - p["sliced"] < 120 and p.get("plate")]
        if len(batch) > 1:  # "Slice all": show the batch in plate order
            plates = sorted(batch, key=lambda p: p["plate"]) + [p for p in plates if p not in batch]
        chosen = next((p["path"] for p in plates if p["path"] == wanted), plates[0]["path"] if plates else "")
        self.send({"type": "init", "version": VERSION, "prefs": self.prefs(), "project": project_name(),
                   "plates": plates, "plate": self._plates.get(chosen)})

    def send_plate(self, path: str):
        info = self._plates.get(path)
        if info is None and path and os.path.exists(path):
            info = describe_plate(path)
            self._plates[path] = info
        self.send({"type": "plate", "plate": info})

    # -- files picked in the page arrive in base64 chunks
    def file_chunk(self, data):
        fid = re.sub(r"[^\w-]", "", str(data.get("id") or ""))[:40]
        if not fid:
            return
        entry = self._incoming.setdefault(fid, {"name": "", "parts": [], "size": 0})
        entry["name"] = os.path.basename(str(data.get("name") or "model"))
        chunk = base64.b64decode(data.get("data") or "")
        entry["size"] += len(chunk)
        if entry["size"] > MAX_UPLOAD_BYTES:
            self._incoming.pop(fid, None)
            raise RuntimeError(f"{entry['name']} is over {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
        entry["parts"].append(chunk)
        if int(data.get("index", 0)) + 1 >= int(data.get("total", 1)):
            blob = b"".join(entry["parts"])
            self._incoming.pop(fid, None)
            self._files[fid] = (entry["name"], blob)
            self.send({"type": "file_ready", "id": fid, "name": entry["name"], "size": len(blob)})

    def upload_files(self, ids, include_preview, plate) -> list[tuple[str, bytes]]:
        files = []
        for fid in ids or []:
            if fid in self._files:
                files.append(self._files[fid])
        m = re.match(r"data:image/(png|jpeg);base64,(.+)", (plate or {}).get("thumbnail") or "")
        if include_preview and m:
            files.append((f"preview.{'png' if m.group(1) == 'png' else 'jpg'}", base64.b64decode(m.group(2))))
        return files

    def stage_files(self, data) -> str:
        """Copy the picked files and the preview into one folder to drag into a website."""
        plate = self._plates.get(data.get("path") or "") or {}
        folder = storage_dir() / "listings" / slug(data.get("title") or "listing") / "upload these"
        folder.mkdir(parents=True, exist_ok=True)
        for name, blob in self.upload_files(data.get("files"), True, plate):
            (folder / name).write_bytes(blob)
        return str(folder)

    # -- files from the plate: STL per object + the saved project 3MF (all in memory)
    def _register(self, fid, name, blob, note):
        self._files[fid] = (name, blob)
        self.send({"type": "file_ready", "id": fid, "name": name, "size": len(blob), "auto": True, "note": note})

    def auto_files(self, data):
        plate = self._plates.get(data.get("path") or "") or {}
        tag = re.sub(r"[^\w-]", "", str(data.get("tag") or "auto"))[:40] or "auto"
        notes = []
        # 1. the saved project (.3mf), read here on OrcaSlicer's main thread (Orca may ask you once)
        try:
            plater = orca.host.plater()
            proj = plater.project_path() or ""
            if proj.lower().endswith(".3mf") and os.path.exists(proj):
                dirty = False
                try:
                    dirty = bool(plater.is_project_dirty())
                except Exception:
                    pass
                self._register(f"{tag}-3mf", Path(proj).name, Path(proj).read_bytes(),
                               "project, last saved version" + (" (you have unsaved changes: save with Ctrl+S, then ⟳)" if dirty else ""))
            else:
                notes.append("Save your project (Ctrl+S) to include the 3MF too.")
        except Exception as exc:
            notes.append(f"Couldn't read the project file ({exc}).")
        # 2. one STL per object on the sliced plate, read from OrcaSlicer's live model
        try:
            meshes = read_plate_meshes(plate.get("objects") or [])
        except Exception as exc:
            meshes = []
            notes.append(f"Couldn't read the models from OrcaSlicer ({type(exc).__name__}: {exc}).")

        def work():  # only number crunching here, no files
            used = set()
            for i, (name, tris) in enumerate(meshes):
                base = slug(name) or f"model-{i + 1}"
                fn, n = base, 2
                while fn in used:
                    fn, n = f"{base}-{n}", n + 1
                used.add(fn)
                try:
                    self._register(f"{tag}-stl{i}", f"{fn}.stl", stl_bytes(tris, name), "STL made from the plate")
                except Exception as exc:
                    self.send({"type": "error", "error": f"Couldn't make {fn}.stl: {exc}"})
            self.send({"type": "auto_done", "tag": tag, "notes": notes})

        threading.Thread(target=work, daemon=True).start()

    # -- browser helper
    def helper(self) -> "HelperServer":
        global _HELPER
        if _HELPER is None:
            _HELPER = HelperServer()
        def seen(site, version):
            if self.config().get("helper_seen") != version:
                self.save(helper_seen=version)
            self.send({"type": "helper_seen", "site": site, "version": version})
        _HELPER.on_seen = seen
        return _HELPER

    def helper_job(self, data):
        """Hand one site's listing and files to the helper, then open that site's upload page."""
        site = data.get("site") or ""
        if site not in ASSISTED:
            raise RuntimeError(f"Unknown site: {site}")
        f = data.get("fields") or {}
        fields = {k: str(f.get(k) or "") for k in ("title", "summary", "description", "category")}
        fields["tags"] = [str(t) for t in (f.get("tags") or []) if str(t).strip()][:30]
        plate = self._plates.get(data.get("path") or "") or {}
        files = self.upload_files(data.get("files"), data.get("include_preview", True), plate)
        # models first, pictures after (sites take the first picture as the cover)
        files.sort(key=lambda f: (f[0].lower().endswith(IMAGE_EXTS), f[0] != "preview.png"))
        helper = self.helper()
        helper.start()
        helper.set_job(site, fields, files)
        open_in_system_browser(ASSISTED[site]["url"])

    # -- Thingiverse
    def tv_sign_in(self):
        cid = self.client_id()
        if not cid:
            raise RuntimeError("Add your Thingiverse app's Client ID first (Upload → Thingiverse → Setup).")
        if self._login:
            self._login.cancel()
        approve_host_on_ui_thread(TV_API)

        def on_token(token):
            try:
                name = tv_me(token)
            except Exception:
                name = ""
            self.save(tv_token=token, tv_user=name)
            self.send({"type": "prefs", "prefs": self.prefs()})
            self.send({"type": "toast", "text": f"Signed in to Thingiverse{(' as ' + name) if name else ''}."})

        def on_error(msg):
            self.send({"type": "error", "error": msg})

        self._login = ThingiverseLogin(cid, on_token, on_error)
        url = self._login.start()
        if not open_in_system_browser(url):
            self.send({"type": "error", "error": "Couldn't open your browser. Open this address yourself: " + url})

    def _wait_for_host(self, url):
        p = urllib.parse.urlparse(url)
        host = f"{p.scheme}://{p.netloc}"
        ev = self._approvals.setdefault(host, threading.Event())
        if not ev.is_set():
            self.send({"type": "need_host", "host": host})
            ev.wait(120)

    def start_uploads(self, data):
        jobs = data.get("jobs") or {}
        plate = self._plates.get(data.get("path") or "") or {}
        if "thingiverse" in jobs:
            token = self.config().get("tv_token", "")
            if not token:
                raise RuntimeError("Sign in to Thingiverse first.")
            job = jobs["thingiverse"]
            files = self.upload_files(data.get("files"), data.get("include_preview", True), plate)
            approve_host_on_ui_thread(TV_API)

            def progress(text):
                self.send({"type": "upload_progress", "site": "thingiverse", "text": text})

            def work():
                try:
                    res = tv_upload(token, job["thing"], files, bool(job.get("publish")), progress, self._wait_for_host)
                    self.send({"type": "upload_done", "site": "thingiverse", **res})
                except Exception as exc:
                    self.send({"type": "upload_failed", "site": "thingiverse", "error": str(exc)})

            threading.Thread(target=work, daemon=True).start()


def helper_userscript() -> str:
    return HELPER_USERJS.replace("__PORT__", str(HELPER_PORT)).replace("__VERSION__", VERSION)


HELPER_USERJS = r"""// ==UserScript==
// @name         Listing Exporter Helper
// @namespace    https://github.com/JaCaL/listing-exporter
// @version      __VERSION__
// @description  Fills model upload forms (Printables, MakerWorld, Creality Cloud, Cults3D) with the listing from the Listing Exporter plugin for OrcaSlicer. You still check it and click Publish yourself.
// @author       JaCaL
// @match        https://www.printables.com/*
// @match        https://makerworld.com/*
// @match        https://www.crealitycloud.com/*
// @match        https://cults3d.com/*
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// @updateURL    http://127.0.0.1:__PORT__/listing-exporter-helper.user.js
// @downloadURL  http://127.0.0.1:__PORT__/listing-exporter-helper.user.js
// @run-at       document-idle
// @noframes
// ==/UserScript==
/* Talks only to http://127.0.0.1:__PORT__ (the plugin, on this computer). Never clicks Publish. */
(function () {
  "use strict";
  const BASE = "http://127.0.0.1:__PORT__", VER = "__VERSION__";
  const SITES = [
    ["printables", /^www\.printables\.com$/, /^\/([a-z]{2}\/)?model\/create/],
    ["makerworld", /^makerworld\.com$/, /^\/([a-z]{2}(-[a-z]{2})?\/)?my\/models\/(publish|drafts\/\d+\/edit)/],
    ["creality", /^www\.crealitycloud\.com$/, /^\/([a-z]{2}\/)?create-model/],
    ["cults", /^cults3d\.com$/, /^\/[a-z]{2}\/creations\/new/],
  ];
  const siteNow = () => (SITES.find(([, h, p]) => h.test(location.hostname) && p.test(location.pathname)) || [])[0];

  /* ---------- talking to the plugin ---------- */
  function ask(path, binary) {
    return new Promise((ok, bad) => GM_xmlhttpRequest({
      method: "GET", url: BASE + path, headers: {"X-Listing-Exporter": VER},
      responseType: binary ? "arraybuffer" : "text", timeout: binary ? 600000 : 4000,
      onload: r => r.status === 200 ? ok(binary ? r.response : JSON.parse(r.responseText)) : bad(new Error("HTTP " + r.status)),
      onerror: () => bad(new Error("plugin not running")), ontimeout: () => bad(new Error("timeout")),
    }));
  }

  /* ---------- finding fields ---------- */
  const visible = e => { for (let n = e; n; n = n.parentElement) { if (n.offsetParent !== null || n === document.body) { const r = n.getBoundingClientRect(); return r.width > 0 && r.height > 0; } } return false; };
  function hint(e) {
    const bits = [e.placeholder, e.getAttribute("aria-label"), e.name, e.id, e.getAttribute("data-placeholder")];
    if (e.id) { const l = document.querySelector('label[for="' + CSS.escape(e.id) + '"]'); if (l) bits.push(l.innerText); }
    const lab = e.closest("label"); if (lab) bits.push(lab.innerText);
    let p = e.parentElement;
    for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
      const l = p.querySelector("label, legend, h2, h3, h4, [class*='label' i], [class*='title' i]");
      if (l && !l.contains(e) && l.innerText && l.innerText.length < 80) { bits.push(l.innerText); break; }
    }
    return bits.filter(Boolean).join(" | ");
  }
  const SKIP = /search|url|link|price|email|password|coupon|comment/i;
  function pick(selector, want, avoid) {
    const all = [...document.querySelectorAll(selector)].filter(e => visible(e) && !e.disabled && !e.readOnly);
    return all.find(e => want.test(hint(e)) && !(avoid && avoid.test(hint(e))) && !SKIP.test(e.type === "search" ? "search" : ""));
  }
  const TEXT_IN = "input:not([type]), input[type=text]";
  // Exact boxes where a site has stable ids (checked 2026-11-29); everything else is found by its label.
  const EXACT = {cults: {title: "#creation_name", description: "#creation_description", tags: "#creation_flat_keywords"}};
  const PLAIN_TAGS = {cults: true};   // one text box, comma-separated
  const exact = k => { const sel = (EXACT[JOB && JOB.site] || {})[k]; const e = sel && document.querySelector(sel); return e && visible(e) ? e : null; };
  const FIND0 = {
    // Creality's name box says "...names are easier to search for", so "model name" wins over the "search" rule.
    title: () => document.querySelector("input[placeholder^='Descriptive names']") ||
                 pick(TEXT_IN, /model name/i, /tag|user|licen|price|url|link|file|setting|categor/i) ||
                 pick(TEXT_IN, /title|name/i, /tag|search|user|licen|price|url|link|file|setting|categor/i),
    summary: () => document.querySelector("textarea.summary") || pick("textarea, " + TEXT_IN, /summary|short description|brief/i),
    description: () => {
      const eds = [...document.querySelectorAll("[contenteditable=true], .ProseMirror, .ql-editor, textarea")].filter(visible);
      const want = eds.find(e => /description|detail|about|describe/i.test(hint(e)) && !/summary|comment/i.test(hint(e)));
      if (want) return want;
      const rich = eds.filter(e => e.isContentEditable);
      if (rich.length === 1) return rich[0];
      for (const f of document.querySelectorAll("iframe")) {           // TinyMCE-style editors
        try { const b = f.contentDocument && f.contentDocument.body; if (b && b.isContentEditable && visible(f)) return b; } catch (_) {}
      }
      return null;
    },
    // "tag" first: Category boxes often say "search by keywords", and tags typed there get thrown away.
    tags: () => pick(TEXT_IN, /tag/i, /categor/i) || pick(TEXT_IN, /keyword/i, /categor|search/i),
    category: () => pick(TEXT_IN, /categor/i, /tag/i),
  };
  const FIND = Object.fromEntries(Object.entries(FIND0).map(([k, f]) => [k, () => exact(k) || f()]));

  /* ---------- filling ---------- */
  function setValue(el, v) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", {bubbles: true}));
    el.dispatchEvent(new Event("change", {bubbles: true}));
  }
  // Text the user typed, ignoring editor widgets (image frames, resize handles, buttons).
  const textOf = el => { if (!el.isContentEditable) return el.value.trim();
    const c = el.cloneNode(true); c.querySelectorAll("[contenteditable=false], figure, img, button, svg").forEach(n => n.remove());
    return c.textContent.trim(); };
  const isEmpty = el => !textOf(el);
  const esc = s => s.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  function toHtml(text) {
    const out = []; let list = null;
    for (const raw of text.split("\n")) {
      const line = raw.trimEnd(), m = line.match(/^\s*[•\-*]\s+(.*)$/);
      if (m) { (list = list || []).push("<li>" + esc(m[1]) + "</li>"); continue; }
      if (list) { out.push("<ul>" + list.join("") + "</ul>"); list = null; }
      if (line.trim()) out.push("<p>" + esc(line) + "</p>");
    }
    if (list) out.push("<ul>" + list.join("") + "</ul>");
    return out.join("");
  }
  async function fillRich(el, text) {
    const doc = el.ownerDocument, win = doc.defaultView;
    el.focus();
    const range = doc.createRange(); range.selectNodeContents(el);
    const sel = win.getSelection(); sel.removeAllRanges(); sel.addRange(range);
    const dt = new DataTransfer(); dt.setData("text/html", toHtml(text)); dt.setData("text/plain", text);
    el.dispatchEvent(new ClipboardEvent("paste", {clipboardData: dt, bubbles: true, cancelable: true}));
    await sleep(150);
    if (!textOf(el)) doc.execCommand("insertHTML", false, toHtml(text));
    await sleep(50);
    return !!textOf(el);
  }
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  function key(el, k) {
    const o = {key: k, code: k === "Enter" ? "Enter" : "Comma", keyCode: k === "Enter" ? 13 : 188, which: k === "Enter" ? 13 : 188, bubbles: true, cancelable: true};
    el.dispatchEvent(new KeyboardEvent("keydown", o)); el.dispatchEvent(new KeyboardEvent("keypress", o)); el.dispatchEvent(new KeyboardEvent("keyup", o));
  }
  async function fillTags(el, tags) {
    let added = 0;
    for (const t of tags) {
      el.focus(); setValue(el, t); await sleep(120); key(el, "Enter"); await sleep(200);
      if (el.value.trim()) { setValue(el, t + ","); await sleep(200); }
      if (!el.value.trim()) added++; else { setValue(el, ""); }
    }
    if (!added) { setValue(el, tags.join(", ")); return "typed as one line, check it"; }
    return added === tags.length ? true : `${added} of ${tags.length} added`;
  }

  // Category: type the name into the site's category search, then click the suggestion with exactly that name
  // (Creality Cloud shows "Group / Name", MakerWorld shows "Name"). Never guesses a near match.
  async function fillCategory(el, want) {
    const norm = t => (t || "").replace(/\s+/g, " ").trim().toLowerCase();
    const leaf = want.split(" / ").pop();
    el.click(); el.focus(); await sleep(300);
    setValue(el, leaf);
    for (let i = 0; i < 12; i++) {
      await sleep(250);
      const opt = [...document.querySelectorAll(".el-cascader__suggestion-item, [role=option], .ant-select-item-option")]
        .find(o => visible(o) && norm(o.innerText) === norm(want));
      if (opt) { opt.click(); await sleep(400); el.blur(); return true; }
    }
    setValue(el, ""); el.blur();
    return `"${want}" isn't in its list, pick it yourself`;
  }

  /* ---------- files ---------- */
  const FILE_CACHE = {};
  async function getFile(f) {
    if (!FILE_CACHE[f.i]) {
      const buf = await ask(`/file?site=${JOB.site}&i=${f.i}`, true);
      const ext = f.name.split(".").pop().toLowerCase();
      const type = {png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp", gif: "image/gif"}[ext] || "application/octet-stream";
      FILE_CACHE[f.i] = new File([buf], f.name, {type});
    }
    return FILE_CACHE[f.i];
  }
  // What surrounds a file box: its label, nearby class names and short texts, its section heading.
  const ctx = e => { const bits = [hint(e)]; let n = e.parentElement;
    for (let i = 0; i < 3 && n; i++, n = n.parentElement) { bits.push(String(n.className)); const t = n.innerText || ""; if (t.length < 300) bits.push(t); }
    const sec = e.closest("section, fieldset"), h = sec && sec.querySelector("h1, h2, h3, h4, legend"); if (h) bits.push(h.innerText);
    return bits.join(" "); };
  // Never the site's search bar (MakerWorld has a hidden "search by picture" box), a profile
  // picture, or a text editor's picture button (that would put the picture inside the description).
  const offLimits = e => !!e.closest("header, nav, [role=search], [role=menu], [role=listbox], [aria-hidden=true], [class*='search' i], [class*='avatar' i], [class*='Modal-hidden']") ||
                         (e.parentElement && getComputedStyle(e.parentElement).visibility === "hidden") ||
                         /search|ctrl\s*\+\s*v|paste|avatar|profile|toolbar|editor/i.test(ctx(e));
  const acc = e => (e.accept || "").toLowerCase();
  // File inputs are hidden on purpose (display:none, or a 0x0 wrapper), so look for the nearest sized box around one
  // and skip it if anything on the way is display:none (another step, a closed menu).
  const boxShown = e => { for (let n = e.parentElement, i = 0; n && i < 8; n = n.parentElement, i++) {
      if (getComputedStyle(n).display === "none") return false;
      const r = n.getBoundingClientRect(); if (r.width > 0 && r.height > 0) return getComputedStyle(n).visibility !== "hidden"; }
    return false; };
  function allFileInputs() {
    return [...document.querySelectorAll("input[type=file]")].filter(e => !e.disabled && boxShown(e) && !offLimits(e));
  }
  // Creality Cloud's "Creality Print file (Print Settings)" box takes an OrcaSlicer 3MF and converts it.
  const settingsInput = () => allFileInputs().find(e => /print settings|creality print file|print config/i.test(ctx(e)) && /3mf/.test(acc(e)));
  function fileInputs(kind) {
    const ins = allFileInputs();
    if (kind === "model") {
      return ins.filter(e => (!acc(e) || /stl|3mf|obj|step|zip|octet/.test(acc(e))) &&
                             !/print settings|creality print file|print config|cover|instruction/i.test(ctx(e)))
                .sort((a, b) => (b.multiple - a.multiple) || (/model|raw|files/i.test(hint(b)) - /model|raw|files/i.test(hint(a))));
    }
    const score = e => /image|photo|gallery|cover|picture|media/i.test(ctx(e)) ? 1 : 0;
    return ins.filter(e => acc(e) && /image|png|jpe?g|webp/.test(acc(e)) && !/stl|3mf|pdf|txt|doc/.test(acc(e)) &&
                           !/real.?(life|picture|photo)|video|avatar/i.test(ctx(e)))
              .sort((a, b) => score(b) - score(a));
  }
  // Where pictures go: the main cover box (one picture; not the 3:4 app cover) and the gallery box (all pictures).
  function imageTargets() {
    const ins = fileInputs("image");
    if (!ins.length) return [];
    const inDom = [...ins].sort((a, b) => a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
    const cover = inDom.find(e => !e.multiple && /cover/i.test(ctx(e)) && !/appUpload|app.?cover|3\s*:\s*4/i.test(String(e.parentElement.className) + " " + hint(e)));
    const gallery = inDom.find(e => e.multiple && e !== cover);
    const out = [cover, gallery].filter(Boolean);
    return out.length ? out : [ins[0]];
  }
  // Cover boxes on MakerWorld and Creality Cloud open a cropping window first: press its Submit / Confirm.
  async function confirmCrop() {
    for (let i = 0; i < 16; i++) {
      await sleep(250);
      const d = [...document.querySelectorAll("[role=dialog], .el-dialog, .MuiDialog-root, .ant-modal")]
        .find(x => visible(x) && (x.querySelector("[class*=crop i], .cropper-container") || /crop/i.test(x.innerText.slice(0, 200))));
      if (!d) continue;
      await sleep(1200);   // let the cropper load the picture: pressing too early uploads nothing (stuck at 0%)
      const b = [...d.querySelectorAll("button")].find(x => /^(confirm|submit|ok|save|done|apply|crop)$/i.test(x.innerText.trim()));
      if (b) { b.click(); await sleep(800); return true; }
    }
    return false;
  }
  // Wait while the box around a file input shows an upload percentage (one upload at a time is safer).
  async function waitUploaded(input) {
    let box = input.parentElement;
    for (let i = 0; i < 6 && box && box.getBoundingClientRect().width === 0; i++) box = box.parentElement;
    for (let i = 0; i < 60 && box && /\b\d{1,2}\s?%/.test(box.innerText || ""); i++) await sleep(500);
  }
  async function attach(input, files) {
    const dt = new DataTransfer();
    for (const f of input.multiple ? files : files.slice(0, 1)) dt.items.add(await getFile(f));
    input.files = dt.files;
    input.dispatchEvent(new Event("input", {bubbles: true}));
    input.dispatchEvent(new Event("change", {bubbles: true}));
    return input.multiple ? files.length : 1;
  }

  /* ---------- panel ---------- */
  let JOB = null, STATE = {}, BOX = null, ROWS = {}, OBS = null, BUSY = false;
  const LABEL = {models: "Model files", images: "Pictures", title: "Title", summary: "Summary", description: "Description", category: "Category", tags: "Tags"};
  function panel() {
    if (BOX) return;
    const host = document.createElement("div"); host.id = "listing-exporter-helper";
    host.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483647;all:initial;";
    const root = host.attachShadow({mode: "open"});
    root.innerHTML = `<style>
      .p{position:fixed;right:16px;bottom:16px;width:300px;background:#1c2025;color:#eef1f4;border:1px solid #fb923c;border-radius:12px;
         box-shadow:0 8px 30px rgba(0,0,0,.45);font:13px/1.4 system-ui,Segoe UI,sans-serif;overflow:hidden}
      .h{display:flex;align-items:center;gap:8px;padding:9px 12px;background:#23282f;font-weight:700}
      .h b{color:#fb923c}.sp{flex:1}.x{cursor:pointer;color:#98a1ad;background:none;border:0;font-size:16px}
      .b{padding:8px 12px}.r{display:flex;align-items:center;gap:8px;padding:3px 0}.r .n{flex:1}
      .s{font-size:12px;color:#98a1ad}.ok{color:#4caf50}.no{color:#f0b429}
      button.f{background:#2b3139;color:#eef1f4;border:1px solid #343942;border-radius:7px;padding:2px 9px;cursor:pointer;font:inherit;font-size:12px}
      button.f:hover{border-color:#fb923c}button.main{background:#f97316;border-color:#fb923c;color:#1a1006;font-weight:700;width:100%;margin-top:8px;padding:6px}
      .foot{font-size:11.5px;color:#98a1ad;margin-top:8px}.min .b{display:none}</style>
      <div class="p"><div class="h"><span>📝</span><span><b>Listing Exporter</b></span><span class="sp"></span>
      <button class="x" id="min" title="Shrink">–</button><button class="x" id="close" title="Hide">✕</button></div>
      <div class="b"><div class="s" id="t"></div><div id="rows"></div>
      <button class="f main" id="all">Fill everything</button>
      <div class="foot">Fills empty boxes only. Choose the licence yourself (and anything left yellow), check everything, then click the site's own Publish button.</div></div></div>`;
    document.documentElement.append(host);
    BOX = root;
    root.getElementById("close").onclick = () => { host.remove(); BOX = null; if (OBS) OBS.disconnect(); };
    root.getElementById("min").onclick = () => root.querySelector(".p").classList.toggle("min");
    root.getElementById("all").onclick = () => fillAll(true);
  }
  function draw() {
    if (!BOX) return;
    BOX.getElementById("t").textContent = JOB.fields.title || "";
    const rows = BOX.getElementById("rows"); rows.innerHTML = "";
    for (const k of Object.keys(LABEL)) {
      if (k === "models" && !JOB.files.some(f => f.kind === "model")) continue;
      if (k === "images" && !JOB.files.some(f => f.kind === "image")) continue;
      if (!["models", "images"].includes(k) && !(k === "tags" ? JOB.fields.tags.length : JOB.fields[k])) continue;
      const st = STATE[k], r = document.createElement("div"); r.className = "r";
      const n = document.createElement("span"); n.className = "n"; n.textContent = LABEL[k];
      const s = document.createElement("span"); s.className = "s " + (st === true ? "ok" : st ? "no" : "");
      s.textContent = st === true ? "✓ filled" : st || "waiting for its box";
      const b = document.createElement("button"); b.className = "f"; b.textContent = "Fill"; b.onclick = () => fillOne(k, true);
      r.append(n, s, b); rows.append(r);
    }
  }

  async function fillOne(k, force) {
    if (STATE[k] !== undefined && !force) return;   // automatic fills try each box once; "Fill" forces
    try {
      if (k === "models" || k === "images") {
        let files = JOB.files.filter(f => f.kind === (k === "models" ? "model" : "image"));
        if (k === "models") {
          const set = settingsInput(), proj = files.find(f => /\.3mf$/i.test(f.name));
          if (set && proj) {                       // Creality Cloud: 3MF → Print Settings, the rest → Model files
            STATE[k] = "downloading…"; draw();
            await attach(set, [proj]);
            files = files.filter(f => f !== proj);
            if (!files.length) { STATE[k] = true; draw(); return; }
            await sleep(500);
          }
        }
        if (k === "images") {
          const boxes = imageTargets();
          if (!boxes.length) { if (force) STATE[k] = "no picture box on this step yet"; return; }
          STATE[k] = "downloading…"; draw();
          for (const box of boxes) {
            await attach(box, box.multiple ? files : files.slice(0, 1));
            await confirmCrop(); await sleep(600); await waitUploaded(box);
          }
          STATE[k] = true; draw(); return;
        }
        const ins = fileInputs("model");
        if (!ins.length) { if (force) STATE[k] = "no upload box on this step yet"; return; }
        STATE[k] = "downloading…"; draw();
        const n = await attach(ins[0], files);
        STATE[k] = n === files.length ? true : `${n} of ${files.length} (this box takes one)`;
      } else {
        const el = FIND[k]();
        if (!el) { if (force) STATE[k] = "box not found on this step"; return; }
        if (!force && !isEmpty(el)) { STATE[k] = "already has text (left alone)"; return; }
        const v = JOB.fields[k];
        if (k === "category") STATE[k] = await fillCategory(el, v);
        else if (k === "tags" && PLAIN_TAGS[JOB.site]) { setValue(el, v.join(", ")); STATE[k] = true; }
        else if (k === "tags") STATE[k] = await fillTags(el, v);
        else if (el.isContentEditable) STATE[k] = (await fillRich(el, v)) || "couldn't type into it, use Copy in the plugin";
        else { setValue(el, v); STATE[k] = true; }
      }
    } catch (e) { STATE[k] = "failed: " + e.message; }
    draw();
  }
  // MakerWorld asks "Do you have a Bambu Studio file?" before it shows the file box. If nothing is
  // picked yet, answer "I have STL/CAD files or other types of 3MF files" (you can change it).
  function answerMakerWorld() {
    if (JOB.site !== "makerworld") return;
    const r = [...document.querySelectorAll("input[type=radio]")].find(e => /STL\/CAD/i.test(hint(e) + " " + ((e.closest("label") || {}).innerText || "")));
    if (r && ![...document.querySelectorAll(`input[type=radio][name="${CSS.escape(r.name)}"]`)].some(x => x.checked)) r.click();
  }
  async function fillAll(force) {
    if (BUSY) return; BUSY = true;
    answerMakerWorld(); await sleep(400);
    for (const k of ["models", "title", "summary", "description", "category", "tags", "images"]) {
      const has = k === "models" ? JOB.files.some(f => f.kind === "model") : k === "images" ? JOB.files.some(f => f.kind === "image")
                : k === "tags" ? JOB.fields.tags.length : JOB.fields[k];
      if (has) await fillOne(k, force);
    }
    BUSY = false;
  }

  /* ---------- start ---------- */
  let started = "";
  async function start() {
    const site = siteNow();
    if (!site || started === location.pathname) return;
    started = location.pathname;
    try { JOB = await ask(`/job?site=${site}`); } catch (_) { started = ""; return; }   // plugin closed or nothing to fill
    ask(`/hello?site=${site}&v=${VER}`).catch(() => {});
    STATE = {}; panel(); draw();
    if (!JOB.autofill) return;                       // old listing: wait for a click on "Fill everything"
    ask(`/claimed?site=${site}`).catch(() => {});
    await sleep(800); await fillAll(false);
    // Multi-step forms (MakerWorld, Creality Cloud) show more boxes later: keep filling the new ones for 20 minutes.
    let t = null; const until = Date.now() + 20 * 60 * 1000;
    OBS = new MutationObserver(() => { clearTimeout(t); t = setTimeout(() => { if (Date.now() > until) return OBS.disconnect(); if (!BUSY && Object.keys(LABEL).some(k => STATE[k] === undefined)) fillAll(false); }, 700); });
    OBS.observe(document.body, {childList: true, subtree: true});
  }
  start();
  setInterval(start, 1500);   // single-page sites change the address without reloading
})();
"""


PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Listing Exporter</title>
<style>
/* rl: no-look */
/* Colours come from the shared theme block (_shared/theme.css) at the end of this style.
   Listing Exporter keeps its own orange design; html:root outranks the shared :root. */
html:root{
  --rl-accent:#fb923c; --rl-accent-2:#f97316; --rl-accent-text:#fdba74; --rl-accent-soft:rgba(251,146,60,.16);
  --le-ok-text:#8fd694;
}
html:root[data-orca-theme="light"]{
  --rl-accent:#c2410c; --rl-accent-2:#ea580c; --rl-accent-text:#9a3412; --rl-accent-soft:rgba(234,88,12,.10);
  --le-ok-text:#166534;
}
:root{
  --bg: var(--rl-field); --panel:var(--rl-panel); --card:var(--rl-card); --card2:var(--rl-card2);
  --border: var(--rl-border); --fg: var(--rl-fg); --muted: var(--rl-muted);
  --accent:var(--rl-accent); --accent-hi:var(--rl-accent-text); --accent-soft:var(--rl-accent-soft); --ok:var(--rl-ok); --danger:var(--rl-danger); --warn:var(--rl-warn);
  --mono: ui-monospace,"Cascadia Mono",Consolas,monospace;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--rl-canvas);color:var(--fg);font:13px/1.45 var(--rl-font)}
/* "html" makes these win over Orca's own plugin defaults (button{color:white}), which can load after this
   sheet and left white words on white buttons in light mode. Classes like .btn.primary still win over these. */
html button,html input,html select,html textarea{font:inherit;color:inherit}
button{cursor:pointer}
button:disabled{opacity:.5;cursor:default}
.app{display:flex;flex-direction:column;height:100vh;overflow:hidden}
.top{display:flex;align-items:center;gap:12px;padding:9px 16px;background:var(--panel);border-bottom:1px solid var(--border)}
.brand{font-weight:700;font-size:14.5px;background:linear-gradient(90deg,var(--accent-hi),var(--accent));-webkit-background-clip:text;background-clip:text;color:transparent}
.brand small{color:var(--muted);-webkit-text-fill-color:var(--muted);font-weight:500;margin-left:6px}
.spacer{flex:1}
.body{display:flex;flex:1;min-height:0}
.left{width:380px;flex-shrink:0;overflow:auto;padding:14px 16px 40px;border-right:1px solid var(--border);background:var(--panel)}
.right{flex:1;overflow:auto;padding:14px 20px 40px;min-width:0}
h3{margin:14px 0 6px;font-size:11.5px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted)}
h3:first-child{margin-top:0}
.btn{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:5px 12px;font-weight:600}
.btn:hover:not(:disabled){border-color:var(--accent)}
.btn.primary{background:linear-gradient(90deg,#f97316,#fb923c);border-color:var(--accent);color:#1a1006}
.btn.small{padding:2px 9px;font-size:11.5px}
.inp,select,textarea{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:6px 10px;outline:none}
.inp:focus,select:focus,textarea:focus{border-color:var(--accent)}
textarea{resize:vertical;min-height:58px}
label{display:block;margin:8px 0 3px;color:var(--muted);font-size:12px}
label.chk{display:flex;gap:6px;align-items:center;margin-top:10px;color:var(--fg)}
label.chk input{width:auto}
.thumb{display:flex;gap:12px;align-items:center;background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px}
.thumb img{width:96px;height:96px;object-fit:contain;border-radius:8px;background:var(--rl-well)}
.thumb .noimg{width:96px;height:96px;border-radius:8px;background:var(--rl-well);display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:11px;text-align:center;padding:6px}
.facts{font-size:12px;color:var(--muted)}
.facts b{color:var(--fg);font-weight:600}
.seg{display:flex;background:var(--card);border:1px solid var(--border);border-radius:999px;padding:2px}
.seg button{background:transparent;border:0;border-radius:999px;padding:4px 14px;color:var(--muted);font-weight:600}
.seg button.on{background:var(--accent-soft);color:var(--accent-hi)}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}
.tabs button{background:var(--card);border:1px solid var(--border);border-radius:999px;padding:4px 13px}
.tabs button.on{background:var(--accent-soft);border-color:var(--accent);color:var(--accent-hi);font-weight:600}
.hint{background:var(--card);border-left:3px solid var(--accent);border-radius:6px;padding:8px 12px;color:var(--muted);margin-bottom:12px}
.field,.card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin-bottom:10px}
.field .hd,.row{display:flex;align-items:center;gap:8px}
.field .hd{margin-bottom:6px}
.field .hd b{font-size:12.5px}
.count{color:var(--muted);font-size:11px}
.field textarea{font-family:var(--mono);font-size:12px;min-height:34px}
.empty{color:var(--muted);text-align:center;padding:60px 20px}
.toast{position:fixed;right:16px;bottom:16px;background:var(--card2);border:1px solid var(--accent);border-radius:8px;padding:8px 14px;display:none;max-width:60%;z-index:30}
.toast.err{border-color:var(--danger)}
a{color:var(--accent-hi);cursor:pointer}
.site{display:grid;grid-template-columns:22px 1fr auto;gap:4px 10px;align-items:center;padding:9px 0;border-bottom:1px solid var(--rl-border)}
.site:last-child{border-bottom:0}
.site .name{font-weight:600}
.site .how{font-size:11.5px;color:var(--muted)}
.badge{font-size:11px;border-radius:999px;padding:1px 8px;border:1px solid var(--border);color:var(--muted)}
.badge.auto{border-color:var(--ok);color:var(--le-ok-text)}
.qgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:10px;align-items:start}
.qgrid .card{margin:0}
.q2{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.qtab{width:100%;border-collapse:collapse;margin:6px 0;font-size:12.5px}
.qtab th{text-align:left;color:var(--muted);font-weight:600;padding:3px 4px}
.qtab td{padding:3px 4px;border-top:1px solid var(--border)}
.qtab td.n{text-align:right;white-space:nowrap}
.qtab tr.tot td{font-weight:700}
.qtab .inp{padding:3px 6px;width:90px}
.qtab .sw{display:inline-block;width:12px;height:12px;border-radius:3px;border:1px solid var(--border)}
.qprice{font-size:28px;font-weight:800;color:var(--accent);margin:10px 0 4px}
.qprice small{font-size:12px;color:var(--muted);font-weight:600;margin-left:8px}
.qnum{font-weight:700;color:var(--accent)}
.card.helper{border-color:color-mix(in srgb,var(--rl-accent) 55%,transparent)}
.status{grid-column:2/4;font-size:12px}
.status.ok{color:var(--le-ok-text)}.status.err{color:var(--danger)}.status.busy{color:var(--accent-hi)}
.files .f{display:flex;gap:8px;align-items:center;padding:3px 0}
.files .f span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.setup{display:none;grid-column:1/-1;margin-top:8px;padding:8px 10px;background:var(--bg);border-radius:8px;font-size:12px;color:var(--muted)}
.setup.on{display:block}
.modal{position:fixed;inset:0;background:var(--rl-overlay);display:none;align-items:center;justify-content:center;z-index:20}
.modal.on{display:flex}
.modal .box{background:var(--panel);border:1px solid var(--border);border-radius:12px;width:min(860px,94vw);max-height:90vh;display:flex;flex-direction:column}
.modal .hd{padding:12px 16px;border-bottom:1px solid var(--border);font-weight:700;font-size:14px}
.modal .bd{padding:12px 16px;overflow:auto}
.modal .ft{padding:10px 16px;border-top:1px solid var(--border);display:flex;gap:8px;justify-content:flex-end;align-items:center}
.rv{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin-bottom:10px}
.rv h4{margin:0 0 6px;font-size:13px}
.rv pre{white-space:pre-wrap;word-break:break-word;font-family:var(--mono);font-size:11.5px;margin:4px 0 0;max-height:160px;overflow:auto;background:var(--bg);border-radius:6px;padding:6px 8px}
.warnbox{border:1px solid var(--warn);background:color-mix(in srgb,var(--rl-warn) 8%,transparent);border-radius:8px;padding:8px 12px;margin-bottom:10px}
.step{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:6px 0}
.step .n{width:20px;height:20px;border-radius:50%;background:var(--accent-soft);color:var(--accent-hi);display:inline-flex;align-items:center;justify-content:center;font-size:11px;font-weight:700}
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
<div class="app">
  <div class="top">
    <div class="brand">Listing Exporter<small id="ver"></small></div>
    <div class="seg"><button id="vWrite" class="on">✍️ Write</button><button id="vUpload">🚀 Upload</button><button id="vQuote">💲 Quote</button></div>
    <div class="spacer"></div>
    <span id="rlMoreBox"></span>
    <span id="rlLangBox"></span>
    <select id="plate" style="max-width:480px"></select>
    <button class="btn" id="refresh" title="Look for new slices">⟳ Refresh</button>
  </div>
  <div class="body">
    <div class="left">
      <div id="thumbBox"></div>
      <h3>Your words</h3>
      <label>Title</label><input class="inp" id="title" placeholder="Name of the model">
      <label>One-line summary</label><input class="inp" id="summary" placeholder="What it is, in one sentence">
      <label>About this model</label><textarea id="about" rows="4" placeholder="What it's for, why you made it, how it goes together…"></textarea>
      <label>Print tips</label><textarea id="tips" rows="3" placeholder="One tip per line, e.g. Print it on its back."></textarea>
      <label>Tags (comma separated)</label><input class="inp" id="tags">
      <h3>Every listing</h3>
      <label>Category (picked for you on Thingiverse, MakerWorld and Creality Cloud)</label><select id="category"></select>
      <label>Licence</label>
      <select id="license">
        <option>CC BY 4.0</option><option>CC BY-SA 4.0</option><option>CC BY-NC 4.0</option><option>CC BY-NC-SA 4.0</option>
        <option>CC BY-ND 4.0</option><option>CC BY-NC-ND 4.0</option><option>CC0 (public domain)</option>
        <option>Standard Digital File License</option><option>All rights reserved</option><option value="">(leave out)</option>
      </select>
      <label>Links (one per line, e.g. Ko-fi, shop, Discord)</label><textarea id="links" rows="2"></textarea>
      <label>Sign-off</label><input class="inp" id="signoff" placeholder="e.g. Happy printing! – 3D RoyaL Lab">
      <label class="chk"><input type="checkbox" id="emoji"> Emoji headings</label>
    </div>

    <div class="right" id="writeView">
      <div class="tabs" id="tabs"></div>
      <div class="hint" id="hint"></div>
      <div id="fields"><div class="empty">Slice a plate in OrcaSlicer, then press ⟳ Refresh.</div></div>
      <div style="display:flex;gap:8px;margin-top:6px">
        <button class="btn primary" id="copyAll">Copy everything</button>
        <button class="btn" id="save">Save as Markdown + picture</button>
        <span id="savedAt" class="facts" style="align-self:center"></span>
      </div>
    </div>

    <div class="right" id="uploadView" style="display:none">
      <div class="card">
        <div class="row"><b>1. Model files</b><span class="spacer"></span>
          <button class="btn small" id="autoAgain" title="Make the STLs and copy the saved 3MF again (after you change or save the project)">⟳ From the plate</button>
          <label class="btn small" style="margin:0;color:var(--fg)">＋ Add files<input type="file" id="pick" multiple accept=".3mf,.stl,.step,.stp,.obj,.zip,.png,.jpg,.jpeg" style="display:none"></label></div>
        <div class="files" id="fileList"><div class="facts" style="padding:6px 0">Add your 3MF and/or STL files (and any extra photos).</div></div>
        <label class="chk"><input type="checkbox" id="incPreview" checked> Include the slicer preview picture</label>
      </div>
      <div class="card">
        <b>2. Where to post it</b>
        <div id="sites"></div>
      </div>
      <div class="row" style="gap:10px">
        <button class="btn primary" id="review">Review &amp; upload…</button>
        <span class="facts">Nothing is posted until you check every listing and click <b>Confirm</b>.</span>
      </div>
      <div id="assist" style="margin-top:16px"></div>
    </div>

    <div class="right" id="quoteView" style="display:none">
      <div class="qgrid">
        <div class="card">
          <b>From the plate</b>
          <div class="facts" id="qPlate">Slice a plate in OrcaSlicer, then press ⟳ Refresh.</div>
          <table class="qtab" id="qFil"></table>
          <div class="facts">Prices per kg come from your filament presets in OrcaSlicer. Type your own price to use it instead.</div>
        </div>
        <div class="card">
          <b>Machine</b>
          <label class="chk"><input type="radio" name="qMode" id="qModeTyped" value="typed" checked> I know my hourly rate</label>
          <label class="chk"><input type="radio" name="qMode" id="qModeWorked" value="worked"> Work it out for me</label>
          <div id="qTyped"><label>Machine cost per hour</label><input class="inp q" id="q_rate" inputmode="decimal"></div>
          <div id="qWorked" style="display:none">
            <div class="q2"><div><label>Purchase price</label><input class="inp q" id="q_purchase" inputmode="decimal"></div>
              <div><label>Lifetime (hours)</label><input class="inp q" id="q_life_hours" inputmode="decimal"></div></div>
            <label>Maintenance over its life (nozzles, belts, parts)</label><input class="inp q" id="q_maintenance" inputmode="decimal">
            <div class="q2"><div><label>Average power (watts)</label><input class="inp q" id="q_watts" inputmode="decimal"></div>
              <div><label>Electricity price per kWh</label><input class="inp q" id="q_kwh_price" inputmode="decimal"></div></div>
          </div>
          <div class="facts" id="qRate"></div>
        </div>
        <div class="card">
          <b>Labour and extras</b>
          <div class="q2"><div><label>Labour per plate</label><input class="inp q" id="q_labour_plate" inputmode="decimal"></div>
            <div><label>Labour per part</label><input class="inp q" id="q_labour_part" inputmode="decimal"></div></div>
          <div class="q2"><div><label>Failed prints (%)</label><input class="inp q" id="q_failure_pct" inputmode="decimal"></div>
            <div><label>Filament waste (%)</label><input class="inp q" id="q_waste_pct" inputmode="decimal"></div></div>
          <label>Packaging</label><input class="inp q" id="q_packaging" inputmode="decimal">
        </div>
        <div class="card">
          <b>Price</b>
          <div class="q2"><div><label>Target margin (%)</label><input class="inp q" id="q_margin_pct" inputmode="decimal"></div>
            <div><label>Round the price up to</label><select class="q" id="q_rounding">
              <option value="0">No rounding</option><option value="0.05">0.05</option><option value="0.1">0.10</option>
              <option value="0.5">0.50</option><option value="1">1</option><option value="5">5</option><option value="10">10</option></select></div></div>
          <label>Currency sign</label><input class="inp q" id="q_currency" style="width:90px">
          <div class="qprice" id="qPrice">–</div>
          <table class="qtab" id="qLines"></table>
        </div>
        <div class="card">
          <b>Quote</b> <span class="qnum" id="qNum" translate="no"></span> <span class="facts" id="qNumNote"></span>
          <label>Customer</label><input class="inp q" id="q_customer" placeholder="Name or business">
          <label>Notes on the quote</label><textarea class="q" id="q_notes" rows="2" placeholder="e.g. Colours as discussed. Pick-up or post."></textarea>
          <div class="q2"><div><label>Valid for (days)</label><input class="inp q" id="q_valid_days" inputmode="numeric"></div><div></div></div>
          <label class="chk"><input type="checkbox" class="q" id="q_show_breakdown"> Show the cost breakdown on the PDF</label>
          <div class="row" style="gap:8px;margin-top:10px;flex-wrap:wrap">
            <button class="btn primary" id="qPdf">Save PDF</button>
            <button class="btn" id="qCopy">Copy summary</button>
            <button class="btn" id="qRev" title="Same quote number with -R1, -R2… after you change it">New revision</button>
            <button class="btn" id="qNew" title="Start the next quote number">New quote</button>
          </div>
          <div class="facts" id="qSaved" style="margin-top:6px"></div>
        </div>
        <div class="card">
          <b>Your business</b>
          <label>Business name</label><input class="inp q" id="q_business">
          <label>Details (address, phone, email, ABN…)</label><textarea class="q" id="q_details" rows="3"></textarea>
          <label>Logo (optional)</label>
          <div class="row" style="gap:8px;align-items:center">
            <label class="btn small" style="margin:0;color:var(--fg)">Choose a logo<input type="file" id="qLogoPick" accept=".png,.jpg,.jpeg" style="display:none"></label>
            <button class="btn small" id="qLogoClear">Remove</button>
            <img id="qLogo" alt="" style="max-height:40px;max-width:160px;display:none">
          </div>
        </div>
      </div>
      <canvas id="qCanvas" width="1240" height="1754" style="display:none"></canvas>
    </div>
  </div>
</div>

<div class="modal" id="modal"><div class="box">
  <div class="hd">Check before posting</div>
  <div class="bd" id="reviewBody"></div>
  <div class="ft"><span class="facts spacer" id="reviewNote"></span>
    <button class="btn" id="cancelReview">Cancel</button><button class="btn primary" id="confirm">Confirm &amp; upload</button></div>
</div></div>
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

const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
let PLATE = null, PROJECT = "", PREFS = {}, PLATFORM = "printables", LAST_TITLE_GUESS = "", LAST_TAGS_GUESS = "";
let FILES = [];               // {id, name, size, ready, auto, note}
let AUTO_FOR = "", AUTO_NOTES = [], AUTO_BUSY = false;
let SELECTED = {thingiverse:false, printables:true, makerworld:true, creality:true, cults:true};
let STATUS = {};              // site -> {cls, text, url}

const PLATFORMS = {
  printables: {name:"Printables", md:false, auto:false,
    hint:"Printables: paste the <b>Summary</b> and <b>Description</b> into their boxes. The print settings block goes at the end of the description."},
  makerworld: {name:"MakerWorld", md:false, auto:false,
    hint:"MakerWorld reads the print profile from your 3MF, so the description stays short. MakerWorld only accepts Bambu Studio 3MF files: save a Bambu-compatible copy first (the <b>MakerWorld Export</b> plugin does this)."},
  creality: {name:"Creality Cloud", md:false, auto:false,
    hint:"Creality Cloud: paste the <b>Description</b> into the model description. Tags go in one at a time."},
  thingiverse: {name:"Thingiverse", md:true, auto:true,
    hint:"Thingiverse: the description takes Markdown. The <b>Print settings fields</b> match the boxes in Thingiverse's Print Settings section. You can also post it for real from the 🚀 Upload view."},
  cults: {name:"Cults3D", md:false, auto:false,
    hint:"Cults3D: paste the <b>Description</b>. The print settings are included in it."},
  markdown: {name:"Markdown", md:true, auto:false, noUpload:true,
    hint:"Plain Markdown for GitHub, Discord, Reddit or your own site."},
};
const ASSIST_STEP = {
  printables: ["https://www.printables.com/model/create", "The New Model page opens (sign in first if asked)."],
  makerworld: ["https://makerworld.com/en/my/models/publish?type=original", "The Publish Model page opens (sign in first if asked). MakerWorld needs a Bambu Studio 3MF."],
  creality: ["https://www.crealitycloud.com/create-model", "The Upload 3D Models page opens (sign in first if asked)."],
  cults: ["https://cults3d.com/en/creations/new", "Sign in. The upload page opens directly."],
};
const TV_LICENSES = {"CC BY 4.0":"cc","CC BY-SA 4.0":"cc-sa","CC BY-ND 4.0":"cc-nd","CC BY-NC-SA 4.0":"cc-nc-sa",
  "CC BY-NC-ND 4.0":"cc-nc-nd","CC0 (public domain)":"pd0"};
// One category choice, mapped to each site's own list (checked on the live pages 2026-11-29).
// creality = the text of Creality Cloud's search suggestion; makerworld = the option name. "" = you pick it there.
const CATEGORIES = {
  "3D printer parts":       {tv:"3D Printing",  creality:"3D Printers / 3D Printer Parts",       makerworld:"3D Printer Parts"},
  "3D printer accessories": {tv:"3D Printing",  creality:"3D Printers / 3D Printer Accessories", makerworld:"3D Printer Accessories"},
  "Test & calibration":     {tv:"3D Printing",  creality:"3D Printers / Test Models",            makerworld:"Test Models"},
  "Art":                    {tv:"Art",          creality:"Art & Design / Other",                 makerworld:"Other Art Models"},
  "Cosplay & props":        {tv:"Fashion",      creality:"Fashion / Cosplay",                    makerworld:"Other Props & Cosplays"},
  "Education":              {tv:"Learning",     creality:"Education / Other",                    makerworld:"Other Education Models"},
  "Fashion & jewellery":    {tv:"Fashion",      creality:"Fashion / Other",                      makerworld:"Other Fashion Models"},
  "Gadgets":                {tv:"Gadgets",      creality:"Household / Other",                    makerworld:"Gadgets"},
  "Hobby & DIY":            {tv:"Hobby",        creality:"Hobbies & DIY / Other",                makerworld:"Other Hobby & DIY"},
  "Household":              {tv:"Household",    creality:"Household / Other",                    makerworld:"Other House Models"},
  "Miniatures & models":    {tv:"Models",       creality:"Miniatures / Other",                   makerworld:"Other Miniatures"},
  "Organisers & storage":   {tv:"Household",    creality:"Household / Other",                    makerworld:"Organizers"},
  "Tools":                  {tv:"Tools",        creality:"Household / Tools & Spare Parts",      makerworld:"Other Tools"},
  "Toys & games":           {tv:"Toys & Games", creality:"Toys & Games / Other",                 makerworld:"Other Toys & Games"},
  "Other (pick it on each site)": {tv:"Other", creality:"", makerworld:""},
};
const OTHER_CAT = "Other (pick it on each site)";
const catNow = () => CATEGORIES[$("category").value] || CATEGORIES[OTHER_CAT];

function toast(t, err){ const e=$("toast"); e.textContent=t; e.className="toast"+(err?" err":""); e.style.display="block"; clearTimeout(e._t); e._t=setTimeout(()=>e.style.display="none", err?6000:2600); }
async function copyText(t){
  try{ await navigator.clipboard.writeText(t); toast("Copied."); }
  catch(e){ const ta=document.createElement("textarea"); ta.value=t; document.body.append(ta); ta.select();
    try{ document.execCommand("copy"); toast("Copied."); }catch(_){ toast("Copy failed: select the text and press Ctrl+C.", true); } ta.remove(); }
}
function send(m){ orca.postMessage(m); }

/* ---------- guesses from the plate ---------- */
const STOP = new Set(["the","and","for","with","a","an","of","to","v1","v2","v3","plate","copy","final","test","print","model","new"]);
function titleGuess(){
  const o = (PLATE && PLATE.objects) || [];
  if (o.length === 1) return niceTitle(o[0]);
  if (PROJECT) return niceTitle(PROJECT);
  return o.length ? niceTitle(o[0]) : "";
}
function niceTitle(s){ return s.replace(/[-_]+/g," ").replace(/\s+/g," ").trim().replace(/\b([a-z])/g, c=>c.toUpperCase()); }
function tagsGuess(){
  if (!PLATE) return "";
  const out = [];
  const add = t => { t=t.trim().toLowerCase(); if (t && !out.includes(t)) out.push(t); };
  ($("title").value || titleGuess()).split(/\s+/).forEach(w => { w=w.replace(/[^\w-]/g,""); if (w.length>2 && !STOP.has(w.toLowerCase()) && !/^\d+$/.test(w)) add(w); });
  PLATE.filaments.forEach(f => f.type && add(f.type));
  if (PLATE.filaments.length > 1) add("multicolor");
  if (PLATE.support === "none") add("no supports");
  add("3d printing");
  return out.slice(0, 10).join(", ");
}

/* ---------- building the text ---------- */
function E(sym){ return $("emoji").checked ? sym+" " : ""; }
function filamentLine(f){
  const bits = [f.vendor, f.colour_name, f.type].filter(Boolean).join(" ");
  const amt = f.grams ? ` (${f.grams} g${f.meters ? ", "+f.meters+" m" : ""})` : "";
  return (bits || "Filament "+f.slot) + amt;
}
function settingsRows(){
  const p = PLATE, rows = [];
  if (p.printer) rows.push(["Printer", p.printer + (p.nozzle ? `, ${p.nozzle} mm nozzle` : "")]);
  if (p.layer_height) rows.push(["Layer height", `${p.layer_height} mm` + (p.first_layer && p.first_layer !== p.layer_height ? ` (first layer ${p.first_layer} mm)` : "")]);
  if (p.walls) rows.push(["Walls", p.walls + (p.top_layers ? `, top ${p.top_layers} / bottom ${p.bottom_layers} layers` : "")]);
  if (p.infill) rows.push(["Infill", `${p.infill}${p.infill_pattern ? " "+p.infill_pattern : ""}`]);
  rows.push(["Supports", p.support === "none" ? "None needed" : p.support]);
  if (p.brim) rows.push(["Brim", p.brim]);
  if (p.raft) rows.push(["Raft", "yes"]);
  if (p.ironing) rows.push(["Ironing", "yes"]);
  if (p.filaments.length === 1) rows.push(["Filament", filamentLine(p.filaments[0])]);
  else p.filaments.forEach((f,i) => rows.push([`Filament ${i+1}`, filamentLine(f)]));
  const t = p.filaments.find(f => f.nozzle_temp), b = p.filaments.find(f => f.bed_temp);
  if (t || b) rows.push(["Temperatures", [t && `nozzle ${t.nozzle_temp} °C`, b && `bed ${b.bed_temp} °C`].filter(Boolean).join(", ") + (p.bed_type ? ` (${p.bed_type})` : "")]);
  const tot = [p.time && `${p.time}`, p.total_grams && `${p.total_grams} g`, p.layers && `${p.layers} layers`, p.height && `${p.height} mm tall`].filter(Boolean);
  if (tot.length) rows.push(["Print time", tot.join(" · ")]);
  rows.push(["Sliced with", p.slicer]);
  return rows;
}
function block(title, lines, md){
  if (!lines.length) return "";
  return (md ? `## ${title}\n\n` : `${title}\n`) + lines.join("\n") + "\n";
}
function list(items, md){ return items.map(i => (md ? "- " : "• ") + i); }
function words(){
  return {
    title: $("title").value.trim() || titleGuess() || "Untitled",
    summary: $("summary").value.trim(), about: $("about").value.trim(),
    tips: $("tips").value.split("\n").map(s=>s.trim()).filter(Boolean),
    tags: $("tags").value.split(",").map(s=>s.trim()).filter(Boolean),
    links: $("links").value.split("\n").map(s=>s.trim()).filter(Boolean),
    lic: $("license").value, sign: $("signoff").value.trim(),
  };
}

/* Returns [[field name, text], ...] for one site. */
function build(site){
  if (!PLATE) return [];
  const md = PLATFORMS[site].md, w = words();
  const settings = list(settingsRows().map(r => md ? `**${r[0]}:** ${r[1]}` : `${r[0]}: ${r[1]}`), md);
  const parts = [];
  if (site !== "printables" && w.summary) parts.push(w.summary + "\n");
  if (w.about) parts.push(w.about + "\n");
  if (site === "makerworld") {
    const short = [PLATE.time && `Print time: ${PLATE.time}`, PLATE.total_grams && `Filament: ${PLATE.total_grams} g`,
                   `Supports: ${PLATE.support === "none" ? "none needed" : PLATE.support}`];
    if (PLATE.filaments.length > 1) short.push(`Colours: ${PLATE.filaments.map(f => f.colour_name || f.type).join(", ")}`);
    parts.push(block(E("🖨️")+"At a glance", list(short.filter(Boolean), md), md));
  } else {
    parts.push(block(E("🖨️")+"Print settings", settings, md));
  }
  if (w.tips.length) parts.push(block(E("💡")+"Print tips", list(w.tips, md), md));
  if (w.lic) parts.push(block(E("📜")+"Licence", [w.lic], md));
  if (w.links.length) parts.push(block(E("🔗")+"Links", list(w.links, md), md));
  if (w.sign) parts.push(w.sign + "\n");
  const description = parts.filter(Boolean).join("\n").trim() + "\n";

  const out = [["Title", w.title]];
  if (site === "printables") out.push(["Summary", w.summary || `${w.title}, ready to print.`]);
  out.push(["Description", description]);
  if (site === "thingiverse") out.push(["Print settings fields", tvSettingsFields(w)]);
  if (w.tags.length) out.push(["Tags", w.tags.join(", ")]);
  return out;
}
function tvSettingsFields(w){
  const f = PLATE.filaments[0] || {};
  return [`Printer brand: ${(PLATE.printer || "").split(" ")[0]}`, `Printer: ${PLATE.printer}`, `Rafts: ${PLATE.raft ? "Yes" : "No"}`,
    `Supports: ${PLATE.support === "none" ? "No" : "Yes"}`, `Resolution: ${PLATE.layer_height} mm`,
    `Infill: ${PLATE.infill}`, `Filament brand: ${f.vendor || ""}`,
    `Filament color: ${PLATE.filaments.map(x=>x.colour_name).filter(Boolean).join(", ")}`,
    `Filament material: ${[...new Set(PLATE.filaments.map(x=>x.type))].join(", ")}`,
    `Notes: ${w.tips.join(" ")}`].join("\n");
}

/* ---------- Write view ---------- */
function render(){
  const tabs = $("tabs"); tabs.innerHTML = "";
  for (const [k, p] of Object.entries(PLATFORMS)) {
    const b = el("button", k === PLATFORM ? "on" : "", p.name);
    b.onclick = () => { PLATFORM = k; savePrefs(); render(); }; tabs.append(b);
  }
  $("hint").innerHTML = T(PLATFORMS[PLATFORM].hint);
  const box = $("fields");
  if (!PLATE) { box.innerHTML = '<div class="empty">No sliced plate found. Slice a plate in OrcaSlicer, then press ⟳ Refresh.</div>'; renderSites(); return; }
  box.innerHTML = "";
  for (const [name, text] of build(PLATFORM)) box.append(fieldBox(name, text));
  renderSites();
}
function fieldBox(name, text){
  const f = el("div", "field"); f.dataset.name = name; const hd = el("div", "hd"), c = el("span", "count", `${text.length} characters`);
  const sp = el("span", "spacer"), btn = el("button", "btn small", "Copy"), ta = el("textarea");
  ta.value = text; ta.rows = Math.min(24, Math.max(1, text.split("\n").length));
  ta.oninput = () => c.textContent = `${ta.value.length} characters`;
  btn.onclick = () => copyText(ta.value);
  hd.append(el("b", "", name), c, sp, btn); f.append(hd, ta); return f;
}
function allText(){
  return [...$("fields").querySelectorAll(".field")].map(f => `### ${f.dataset.name}\n\n${f.querySelector("textarea").value.trim()}\n`).join("\n");
}
function showPlate(){
  const box = $("thumbBox");
  if (!PLATE) { box.innerHTML = ""; render(); return; }
  const facts = [["Objects", PLATE.objects.join(", ") || "?"], ["Time", PLATE.time || "?"], ["Filament", PLATE.total_grams ? PLATE.total_grams+" g" : "?"],
                 ["Printer", PLATE.printer || "?"]];
  box.innerHTML = `<div class="thumb">${PLATE.thumbnail ? '<img alt="">' : '<div class="noimg">No preview picture in this G-code</div>'}<div class="facts">${facts.map(()=>'<div><span></span>: <b></b></div>').join("")}</div></div>`;
  if (PLATE.thumbnail) box.querySelector("img").src = PLATE.thumbnail;
  box.querySelectorAll(".facts div").forEach((d,i) => { d.querySelector("span").textContent = facts[i][0]; d.querySelector("b").textContent = facts[i][1]; });
  autoFiles(false);
  const tg = titleGuess();
  if (!$("title").value || $("title").value === LAST_TITLE_GUESS) { $("title").value = tg; LAST_TITLE_GUESS = tg; }
  const tags = tagsGuess();
  if (!$("tags").value || $("tags").value === LAST_TAGS_GUESS) { $("tags").value = tags; LAST_TAGS_GUESS = tags; }
  render();
}

/* ---------- Upload view ---------- */
let VIEW = "write";
function setView(v){
  $("vWrite").classList.toggle("on", v === "write"); $("vUpload").classList.toggle("on", v === "upload");
  $("vQuote").classList.toggle("on", v === "quote");
  $("writeView").style.display = v === "write" ? "" : "none"; $("uploadView").style.display = v === "upload" ? "" : "none";
  $("quoteView").style.display = v === "quote" ? "" : "none";
  VIEW = v;
  if (v === "quote") qAsk(true);
  renderSites();
}
/* the plate's own files: an STL per object + the saved project 3MF, made by Python */
function autoFiles(force){
  if (!PLATE || (!force && AUTO_FOR === PLATE.path)) return;
  FILES.filter(f => f.auto).forEach(f => send({action:"remove_file", id:f.id}));
  FILES = FILES.filter(f => !f.auto); AUTO_FOR = PLATE.path; AUTO_NOTES = []; AUTO_BUSY = true; renderFiles();
  send({action:"auto_files", path:PLATE.path, tag:"auto" + Date.now().toString(36)});
}
function renderFiles(){
  const box = $("fileList"); box.innerHTML = "";
  if (AUTO_BUSY) box.append(el("div", "facts", "Getting the models from the plate…"));
  AUTO_NOTES.forEach(n => box.append(el("div", "facts", "ℹ️ " + n)));
  if (!FILES.length && !AUTO_BUSY) { box.append(el("div", "facts", "Slice a plate: its models are added here as STLs, plus your saved 3MF. Add photos or other files with ＋ Add files.")); return; }
  for (const f of FILES) {
    const row = el("div", "f"); const mb = (f.size/1048576).toFixed(1);
    const nm = el("span", "", `📦 ${f.name}`); if (f.note) nm.append(el("span", "count", `  · ${f.note}`));
    row.append(nm, el("span", "count", f.ready ? `${mb} MB` : `reading… ${f.pct||0}%`));
    const rm = el("button", "btn small", "✕"); rm.title = "Remove";
    rm.onclick = () => { FILES = FILES.filter(x => x !== f); send({action:"remove_file", id:f.id}); renderFiles(); };
    row.append(rm); box.append(row);
  }
}
function renderSites(){
  const box = $("sites"); if (!box) return; box.innerHTML = "";
  for (const [k, p] of Object.entries(PLATFORMS)) {
    if (p.noUpload) continue;
    const row = el("div", "site");
    const cb = el("input"); cb.type = "checkbox"; cb.checked = !!SELECTED[k]; cb.onchange = () => { SELECTED[k] = cb.checked; };
    const mid = el("div"); mid.append(el("div", "name", p.name));
    const right = el("div", "row");
    if (k === "thingiverse") {
      right.append(el("span", "badge auto", "Posts for you"));
      const hasId = PREFS.tv_client_builtin || (PREFS.tv_client_id || "").trim();
      if (PREFS.tv_signed_in) {
        mid.append(el("div", "how", `Signed in${PREFS.tv_user ? " as " + PREFS.tv_user : ""}. Creates the listing, uploads your files and publishes it.`));
        const out = el("button", "btn small", "Sign out"); out.onclick = () => send({action:"tv_sign_out"}); right.append(out);
      } else {
        mid.append(el("div", "how", hasId ? "Sign in once to let this plugin post to your Thingiverse account." : "Needs a one-time setup (Thingiverse app), then sign in."));
        const inb = el("button", "btn small primary", "Sign in"); inb.disabled = !hasId; inb.onclick = () => send({action:"tv_sign_in"}); right.append(inb);
      }
      const gear = el("button", "btn small", "⚙"); gear.title = "Thingiverse setup and options"; right.append(gear);
      const setup = el("div", "setup" + (hasId && !box._setupOpen ? "" : " on"));
      setup.innerHTML = `<div><b>Options</b></div>
        <label class="chk"><input type="checkbox" id="tvPub"> Publish straight away (untick to keep it as a draft on Thingiverse)</label>
        <div style="margin-top:10px"><b>Your own Thingiverse app</b> (optional: the plugin has one built in)</div>
        <div>Create one at <a id="tvApps">thingiverse.com/apps/create</a> with the Callback URL <code>http://127.0.0.1:12345/</code>, then paste its <b>Client ID</b>:</div>
        <input class="inp" id="tvClient" placeholder="Client ID" style="margin-top:4px">`;
      gear.onclick = () => { setup.classList.toggle("on"); box._setupOpen = setup.classList.contains("on"); };
      row.append(cb, mid, right, setup);
      setTimeout(() => {
        $("tvPub").checked = PREFS.tv_publish !== false;
        $("tvClient").value = PREFS.tv_client_id || "";
        $("tvPub").onchange = () => { PREFS.tv_publish = $("tvPub").checked; savePrefs(); };
        $("tvClient").onchange = () => { PREFS.tv_client_id = $("tvClient").value.trim(); savePrefs(); renderSites(); };
        $("tvApps").onclick = () => send({action:"open_url", url:"https://www.thingiverse.com/apps/create"});
      });
    } else {
      right.append(el("span", "badge", "You post it"));
      mid.append(el("div", "how", "Opens the upload page with your files and each text box ready to copy. No sign-in stored."));
      row.append(cb, mid, right);
    }
    const st = STATUS[k];
    if (st) { const s = el("div", "status " + st.cls, st.text); if (st.url) { const a = el("a", "", " Open it"); a.onclick = () => send({action:"open_url", url:st.url}); s.append(a); } row.append(s); }
    box.append(row);
  }
}

/* files: read in the page, sent to Python in 2 MB pieces */
const CHUNK = 2 * 1024 * 1024;
$("pick").onchange = async e => {
  for (const file of e.target.files) {
    const f = {id: "f" + Date.now().toString(36) + Math.random().toString(36).slice(2,7), name: file.name, size: file.size, ready: false, pct: 0};
    FILES.push(f); renderFiles();
    const total = Math.max(1, Math.ceil(file.size / CHUNK));
    for (let i = 0; i < total; i++) {
      const buf = await file.slice(i*CHUNK, (i+1)*CHUNK).arrayBuffer();
      let bin = ""; const bytes = new Uint8Array(buf);
      for (let j = 0; j < bytes.length; j += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(j, j+0x8000));
      send({action:"file_chunk", id:f.id, name:f.name, index:i, total, data:btoa(bin)});
      f.pct = Math.round((i+1)/total*100); renderFiles();
    }
  }
  e.target.value = "";
};

/* review → confirm */
function chosenSites(){ return Object.keys(SELECTED).filter(k => SELECTED[k] && PLATFORMS[k] && !PLATFORMS[k].noUpload); }
function openReview(){
  if (!PLATE) return toast("Slice a plate first.", true);
  const sites = chosenSites();
  if (!sites.length) return toast("Tick at least one site.", true);
  if (FILES.some(f => !f.ready)) return toast("Still reading your files, one moment.", true);
  const body = $("reviewBody"); body.innerHTML = "";
  let blocked = false;
  const fileNames = FILES.map(f => f.name).concat($("incPreview").checked && PLATE.thumbnail ? ["preview picture"] : []);
  if (!fileNames.length) body.append(Object.assign(el("div", "warnbox"), {textContent: "No files added. The listings will have no model files."}));
  for (const k of sites) {
    const p = PLATFORMS[k], card = el("div", "rv");
    const auto = k === "thingiverse";
    card.append(el("h4", "", `${p.name}: ${auto ? (PREFS.tv_publish !== false ? "posted publicly to your account" : "saved as a draft on your account") : "you post it yourself"}`));
    if (auto) {
      if (!PREFS.tv_signed_in) { card.append(Object.assign(el("div", "warnbox"), {textContent: "Not signed in to Thingiverse. Sign in or untick it."})); blocked = true; }
      const lic = TV_LICENSES[$("license").value];
      if (!lic) { card.append(Object.assign(el("div", "warnbox"), {textContent: `Thingiverse doesn't offer "${$("license").value || "no licence"}". Pick another licence on the left (for example CC BY-NC-SA 4.0).`})); blocked = true; }
      card.append(el("div", "facts", `Category: ${catNow().tv} · Licence code: ${lic || "?"} · Files: ${fileNames.join(", ") || "none"}`));
    } else {
      card.append(el("div", "facts", `Files to drag in: ${fileNames.join(", ") || "none"}`));
    }
    for (const [name, text] of build(k)) { card.append(el("div", "facts", name)); card.append(el("pre", "", text)); }
    body.append(card);
  }
  $("confirm").disabled = blocked;
  $("reviewNote").textContent = blocked ? "Fix the warnings above first." : "";
  $("modal").classList.add("on");
}
function confirmUpload(){
  $("modal").classList.remove("on");
  const sites = chosenSites(), w = words(), jobs = {};
  if (sites.includes("thingiverse")) {
    const f = Object.fromEntries(build("thingiverse"));
    jobs.thingiverse = {publish: PREFS.tv_publish !== false, thing: {
      name: w.title, license: TV_LICENSES[$("license").value], category: catNow().tv,
      description: f["Description"], instructions: f["Print settings fields"], tags: w.tags}};
    STATUS.thingiverse = {cls:"busy", text:"Starting…"};
  }
  send({action:"upload", path:PLATE.path, files:FILES.map(f=>f.id), include_preview:$("incPreview").checked, jobs});
  const assisted = sites.filter(k => k !== "thingiverse");
  if (assisted.length) send({action:"stage_files", path:PLATE.path, title:w.title, files:FILES.map(f=>f.id)});
  renderAssist(assisted);
  renderSites();
}
let STAGED = "", ASSIST_SITES = [];
function helperFields(k){
  const f = Object.fromEntries(build(k)), w = words();
  return {title: f["Title"] || w.title, summary: f["Summary"] || "", description: f["Description"] || "", tags: w.tags,
          category: catNow()[k] || ""};
}
function openAndFill(k){
  if (!PLATE) return toast("Slice a plate first.", true);
  send({action:"helper_job", site:k, path:PLATE.path, title:words().title, files:FILES.map(f=>f.id), include_preview:$("incPreview").checked, fields:helperFields(k)});
  toast(PREFS.helper_seen ? "Opening… the helper fills the form." : "Opening the upload page…");
}
function helperCard(){
  const c = el("div", "card helper");
  const head = el("div", "row"); head.append(el("b", "", "🪄 Browser helper"), el("span", "spacer"));
  if (PREFS.helper_seen) {
    head.append(el("span", "badge auto", "Connected"));
    c.append(head, el("div", "facts", "Open & fill puts your files, title, summary, description and tags into each site's form. You still check it and click Publish."));
    const re = el("button", "btn small", "Reinstall / update helper"); re.onclick = () => send({action:"helper_install"});
    const row = el("div", "row"); row.style.marginTop = "6px"; row.append(re); c.append(row);
  } else {
    head.append(el("span", "badge", "Optional"));
    c.append(head, el("div", "facts", "Let the plugin fill the upload forms for you (files, title, description, tags). Set up once:"));
    const s1 = el("div", "step"); s1.append(el("span", "n", "1"), el("span", "facts", "Add the free Tampermonkey extension to your browser. In Chrome or Edge, also turn on Allow User Scripts on its Details page (Extensions → Tampermonkey → Details)."));
    const tm = el("button", "btn small", "Get Tampermonkey"); tm.onclick = () => send({action:"open_link", which:"tampermonkey"}); s1.append(tm);
    const s2 = el("div", "step"); s2.append(el("span", "n", "2"), el("span", "facts", "Install the helper script and click Install in the tab that opens."));
    const ih = el("button", "btn small primary", "Install helper"); ih.onclick = () => send({action:"helper_install"}); s2.append(ih);
    const s3 = el("div", "step"); s3.append(el("span", "n", "3"), el("span", "facts", "Click Open & fill below. This card shows Connected once the helper has run."));
    c.append(s1, s2, s3);
  }
  return c;
}
function renderAssist(sites){
  ASSIST_SITES = sites;
  const box = $("assist"); box.innerHTML = "";
  if (!sites.length) return;
  box.append(el("h3", "", "Post these yourself"));
  box.append(helperCard());
  for (const k of sites) {
    const p = PLATFORMS[k], [url, step] = ASSIST_STEP[k], card = el("div", "card");
    const head = el("div", "row"); head.append(el("b", "", p.name), el("span", "spacer"));
    const done = el("label", "chk"); const dcb = el("input"); dcb.type = "checkbox"; done.append(dcb, document.createTextNode(" Done")); done.style.margin = "0";
    dcb.onchange = () => { card.style.opacity = dcb.checked ? .55 : 1; STATUS[k] = dcb.checked ? {cls:"ok", text:"Posted (you marked it done)."} : null; renderSites(); };
    head.append(done); card.append(head);
    const s1 = el("div", "step"); s1.append(el("span", "n", "1")); const ob = el("button", "btn small primary", "Open & fill");
    ob.onclick = () => openAndFill(k);
    s1.append(ob, el("span", "facts", (PREFS.helper_seen ? "Opens the upload page and the helper fills it in. " : "Opens the upload page. ") + step.replace("The upload page opens directly.", "")));
    card.append(s1);
    const s2 = el("div", "step"); s2.append(el("span", "n", "2"), el("span", "facts", "Choose the category and licence, check everything, then click the site's own Publish button."));
    card.append(s2);
    const s3 = el("div", "step"); s3.append(el("span", "n", "3"), el("span", "facts", "Anything not filled?"));
    const fb = el("button", "btn small", "Show files to drag in");
    fb.onclick = () => STAGED ? send({action:"reveal", path:STAGED}) : toast("Getting the files ready…"); s3.append(fb);
    for (const [name, text] of build(k)) { const b = el("button", "btn small", `Copy ${name.toLowerCase()}`); b.onclick = () => copyText(text); s3.append(b); }
    card.append(s3); box.append(card);
  }
}

/* ---------- prefs ---------- */
function applyPrefs(p){
  PREFS = p || {}; PLATFORM = PREFS.platform in PLATFORMS ? PREFS.platform : "printables";
  $("license").value = PREFS.license ?? "CC BY 4.0"; $("links").value = PREFS.links || "";
  $("category").value = PREFS.category in CATEGORIES ? PREFS.category
    : (Object.keys(CATEGORIES).find(c => CATEGORIES[c].tv === PREFS.tv_category && PREFS.tv_category !== "3D Printing") || OTHER_CAT);
  $("signoff").value = PREFS.signoff || ""; $("emoji").checked = PREFS.emoji !== false;
  SELECTED.thingiverse = !!PREFS.tv_signed_in;
  qSetLogo(PREFS.quote_logo || "");
}
let saveTimer = null;
function savePrefs(){
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => send({action:"save_prefs", prefs:{license:$("license").value, links:$("links").value,
    signoff:$("signoff").value, emoji:$("emoji").checked, platform:PLATFORM,
    tv_client_id:PREFS.tv_client_id || "", category:$("category").value, tv_publish:PREFS.tv_publish !== false}}), 400);
}

function esc(s){ return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }

/* ---------- Quote view: price quote from the sliced plate ----------
   Python works out the sums (quote_breakdown) every time a box changes; the page shows them, draws the
   quote on a canvas and sends the picture back to be saved as a PDF in the plugin's storage folder. */
const Q_KEYS = ["rate","purchase","life_hours","maintenance","watts","kwh_price","labour_plate","labour_part",
  "failure_pct","waste_pct","packaging","margin_pct","rounding","currency","business","details","customer","notes",
  "valid_days","show_breakdown"];
let QUOTE = null, QNUM = "", QKEPT = "", QSAVED = false, QFILLED = false, QFIL_FOR = "", QLOGO = "", qTimer = null;

function qLocale(){ return LANG === "pt" ? "pt-BR" : undefined; }
function money(x){
  const cur = $("q_currency").value || "";
  return cur + Number(x || 0).toLocaleString(qLocale(), {minimumFractionDigits:2, maximumFractionDigits:2});
}
function num(x, d){ return Number(x || 0).toLocaleString(qLocale(), {maximumFractionDigits: d ?? 1}); }
function hoursText(h){
  const m = Math.round((h || 0) * 60), hh = Math.floor(m / 60), mm = m % 60;
  return hh ? `${hh}h ${mm}m` : `${mm}m`;
}
function partsText(n){ return n === 1 ? T("1 part") : L("{n} parts", {n}); }
function qMode(){ return $("qModeWorked").checked ? "worked" : "typed"; }

function qInputs(){
  const out = {rate_mode: qMode(), filament_prices: {}};
  Q_KEYS.forEach(k => { const e = $("q_" + k); out[k] = e.type === "checkbox" ? e.checked : e.value; });
  document.querySelectorAll("#qFil input[data-slot]").forEach(e => { if (e.value.trim()) out.filament_prices[e.dataset.slot] = e.value.trim(); });
  return out;
}
function qFill(q){
  Q_KEYS.forEach(k => { const e = $("q_" + k); if (!e || q[k] === undefined) return;
    if (e.type === "checkbox") e.checked = !!q[k]; else e.value = q[k]; });
  $("qModeWorked").checked = q.rate_mode === "worked"; $("qModeTyped").checked = q.rate_mode !== "worked";
  QFILLED = true; QFIL_FOR = ""; qShowMode();
}
function qShowMode(){ $("qTyped").style.display = qMode() === "typed" ? "" : "none"; $("qWorked").style.display = qMode() === "worked" ? "" : "none"; }
function qAsk(now){
  clearTimeout(qTimer);
  const go = () => send({action:"quote", path: PLATE ? PLATE.path : "", ...(QFILLED ? {inputs: qInputs()} : {})});
  if (now) go(); else qTimer = setTimeout(go, 250);
}

function qRenderFilaments(r){
  const key = (PLATE ? PLATE.path : "") + "|" + r.filaments.map(f => f.slot).join(",");
  if (key !== QFIL_FOR) {
    const mine = (PREFS.quote && PREFS.quote.filament_prices) || {};
    $("qFil").innerHTML = r.filaments.length ? `<tr><th></th><th>Filament</th><th>Grams</th><th>Price per kg</th><th>Cost</th></tr>` +
      r.filaments.map(f => `<tr><td><span class="sw" style="background:${esc(f.colour || "#888")}"></span></td>
        <td translate="no">${esc(f.type || "?")}</td><td>${num(f.grams)} g</td>
        <td><input class="inp" data-slot="${f.slot}" inputmode="decimal" value="${esc(mine[f.slot] || "")}" placeholder="${f.preset_kg ? num(f.preset_kg, 2) : T("no price")}"></td>
        <td data-cost="${f.slot}"></td></tr>`).join("") : "";
    document.querySelectorAll("#qFil input[data-slot]").forEach(e => e.addEventListener("input", () => qAsk()));
    QFIL_FOR = key;
  }
  r.filaments.forEach(f => { const c = document.querySelector(`#qFil [data-cost="${f.slot}"]`); if (c) c.textContent = money(f.cost); });
}
function qLines(r){
  const rows = [
    [L("Machine time ({time} at {rate} an hour)", {time: hoursText(r.hours), rate: money(r.rate)}), r.machine],
    [L("Filament ({g} g)", {g: num(r.grams)}), r.filament],
    [T("Filament waste"), r.waste],
    [T("Labour"), r.labour],
    [T("Failed prints allowance"), r.failure],
    [T("Packaging"), r.packaging],
  ];
  return rows.filter(x => x[1] > 0.0049);
}
function qRender(){
  const r = QUOTE; if (!r) return;
  $("qPlate").innerHTML = PLATE ? `<b>${esc(hoursText(r.hours))}</b> · <b>${esc(partsText(r.parts))}</b> · <b>${num(r.grams)} g</b>` +
    (r.unpriced ? ` · <span style="color:var(--danger,#f87171)">${esc(T("A filament has no price: type one in."))}</span>` : "")
    : T("Slice a plate in OrcaSlicer, then press ⟳ Refresh.");
  qRenderFilaments(r);
  $("qRate").textContent = L("Machine cost: {rate} an hour", {rate: money(r.rate)});
  $("qPrice").innerHTML = `${esc(money(r.price))}<small>${r.parts > 1 ? esc(L("{price} per part", {price: money(r.per_part)})) : ""}</small>`;
  $("qLines").innerHTML = qLines(r).map(x => `<tr><td>${esc(x[0])}</td><td class="n">${esc(money(x[1]))}</td></tr>`).join("") +
    `<tr class="tot"><td>${esc(T("Cost"))}</td><td class="n">${esc(money(r.cost))}</td></tr>` +
    `<tr><td>${esc(L("Profit ({pct}% of the price)", {pct: num(r.real_margin_pct, 0)}))}</td><td class="n">${esc(money(r.profit))}</td></tr>`;
  $("qNum").textContent = QNUM;
  $("qNumNote").textContent = QSAVED ? "" : T("(new: the number is kept when you save the PDF)");
}

function qTitle(){ return $("title").value.trim() || titleGuess() || (PLATE && PLATE.objects[0]) || T("3D print"); }
function qDates(){
  const now = new Date(), days = parseInt($("q_valid_days").value) || 0, until = new Date(now.getTime() + days * 86400000);
  return {today: now.toLocaleDateString(qLocale()), until: until.toLocaleDateString(qLocale()), days};
}
function qMaterials(r){ return r.filaments.map(f => `${f.type || "?"}${f.colour_name ? " " + f.colour_name : ""} ${num(f.grams)} g`).join(", "); }
function qSummary(){
  const r = QUOTE, d = qDates(), cust = $("q_customer").value.trim(), lines = [];
  lines.push(L("Quote {number}", {number: QNUM}) + " · " + d.today);
  if (cust) lines.push(L("For: {name}", {name: cust}));
  lines.push(L("Item: {title}", {title: qTitle()}));
  lines.push(L("Print time {time} · {parts}", {time: hoursText(r.hours), parts: partsText(r.parts)}));
  if (r.filaments.length) lines.push(L("Material: {list}", {list: qMaterials(r)}));
  lines.push(L("Price: {price}", {price: money(r.price)}) + (r.parts > 1 ? " (" + L("{price} per part", {price: money(r.per_part)}) + ")" : ""));
  if ($("q_notes").value.trim()) lines.push($("q_notes").value.trim());
  if (d.days) lines.push(L("Valid for {days} days, until {date}.", {days: d.days, date: d.until}));
  if ($("q_business").value.trim()) lines.push("— " + $("q_business").value.trim());
  return lines.join("\n");
}

function loadImg(src){ return new Promise(ok => { if (!src) return ok(null); const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; }); }
function wrapText(ctx, text, x, y, maxW, lh){
  for (const para of String(text).split("\n")) {
    let line = "";
    for (const word of para.split(/\s+/)) {
      const t = line ? line + " " + word : word;
      if (ctx.measureText(t).width > maxW && line) { ctx.fillText(line, x, y); y += lh; line = word; } else line = t;
    }
    ctx.fillText(line, x, y); y += lh;
  }
  return y;
}
async function qDraw(){
  const r = QUOTE, c = $("qCanvas"), ctx = c.getContext("2d"), W = c.width, M = 90, d = qDates();
  const font = (px, b) => `${b ? "bold " : ""}${px}px "Segoe UI", Arial, sans-serif`;
  ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, W, c.height); ctx.textBaseline = "alphabetic";
  let y = M;
  const logo = await loadImg(QLOGO), thumb = await loadImg(PLATE && PLATE.thumbnail);
  if (logo) { const s = Math.min(360 / logo.width, 150 / logo.height, 1); ctx.drawImage(logo, M, y, logo.width * s, logo.height * s); y += logo.height * s + 30; }
  ctx.fillStyle = "#111"; ctx.font = font(34, true); y = wrapText(ctx, $("q_business").value.trim(), M, y + 30, 620, 42);
  ctx.fillStyle = "#444"; ctx.font = font(22); y = wrapText(ctx, $("q_details").value.trim(), M, y, 620, 30);
  ctx.textAlign = "right"; ctx.fillStyle = "#f97316"; ctx.font = font(64, true); ctx.fillText(T("Quote"), W - M, M + 60);
  ctx.fillStyle = "#111"; ctx.font = font(30, true); ctx.fillText(QNUM, W - M, M + 105);
  ctx.fillStyle = "#444"; ctx.font = font(22); ctx.fillText(L("Date: {date}", {date: d.today}), W - M, M + 145);
  if (d.days) ctx.fillText(L("Valid until {date}", {date: d.until}), W - M, M + 178);
  ctx.textAlign = "left";
  y = Math.max(y, M + 210) + 20;
  ctx.strokeStyle = "#ddd"; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(M, y); ctx.lineTo(W - M, y); ctx.stroke(); y += 50;
  const cust = $("q_customer").value.trim();
  if (cust) { ctx.fillStyle = "#666"; ctx.font = font(22); ctx.fillText(T("For"), M, y); ctx.fillStyle = "#111"; ctx.font = font(30, true); ctx.fillText(cust, M, y + 38); y += 90; }
  const top = y, tx = thumb ? M + 290 : M;
  if (thumb) { ctx.fillStyle = "#f3f3f3"; ctx.fillRect(M, y, 260, 260); const s = Math.min(240 / thumb.width, 240 / thumb.height); ctx.drawImage(thumb, M + 130 - thumb.width * s / 2, y + 130 - thumb.height * s / 2, thumb.width * s, thumb.height * s); }
  ctx.fillStyle = "#111"; ctx.font = font(36, true); y = wrapText(ctx, qTitle(), tx, y + 36, W - M - tx, 44);
  ctx.fillStyle = "#444"; ctx.font = font(24);
  if (PLATE && PLATE.objects.length > 1) y = wrapText(ctx, PLATE.objects.join(", "), tx, y + 6, W - M - tx, 32);
  y = wrapText(ctx, L("Print time {time} · {parts}", {time: hoursText(r.hours), parts: partsText(r.parts)}), tx, y + 10, W - M - tx, 32);
  if (r.filaments.length) y = wrapText(ctx, L("Material: {list}", {list: qMaterials(r)}), tx, y, W - M - tx, 32);
  y = Math.max(y, top + 260) + 50;
  const row = (label, amount, bold) => { ctx.font = font(26, bold); ctx.fillStyle = bold ? "#111" : "#333"; ctx.fillText(label, M, y);
    ctx.textAlign = "right"; ctx.fillText(amount, W - M, y); ctx.textAlign = "left"; y += 44; };
  if ($("q_show_breakdown").checked) {
    qLines(r).forEach(x => row(x[0], money(x[1])));
    if (Math.abs(r.price - r.cost) > 0.0049) row(T("Margin"), money(r.price - r.cost));
    y += 6;
  }
  ctx.strokeStyle = "#111"; ctx.beginPath(); ctx.moveTo(M, y - 30); ctx.lineTo(W - M, y - 30); ctx.stroke(); y += 20;
  ctx.font = font(34, true); ctx.fillStyle = "#111"; ctx.fillText(T("Total"), M, y);
  ctx.textAlign = "right"; ctx.font = font(56, true); ctx.fillStyle = "#f97316"; ctx.fillText(money(r.price), W - M, y + 8); ctx.textAlign = "left"; y += 50;
  if (r.parts > 1) { ctx.textAlign = "right"; ctx.font = font(24); ctx.fillStyle = "#444"; ctx.fillText(L("{price} per part", {price: money(r.per_part)}), W - M, y); ctx.textAlign = "left"; y += 40; }
  y += 30;
  if ($("q_notes").value.trim()) { ctx.font = font(24); ctx.fillStyle = "#333"; y = wrapText(ctx, $("q_notes").value.trim(), M, y, W - 2 * M, 34) + 10; }
  ctx.font = font(22); ctx.fillStyle = "#666";
  const foot = (d.days ? L("Valid for {days} days, until {date}.", {days: d.days, date: d.until}) + " " : "") + T("Thank you!");
  wrapText(ctx, foot, M, c.height - M, W - 2 * M, 30);
  return c.toDataURL("image/jpeg", 0.9);
}
// What makes it the same quote: the day, customer, item and slice. Prices and notes can change and be saved again.
function qKey(){
  const r = QUOTE, now = new Date();
  return JSON.stringify([[now.getFullYear(), now.getMonth() + 1, now.getDate()].join("-"), $("q_customer").value.trim(),
    qTitle(), r.hours, r.parts, r.filaments.map(f => [f.type, f.colour, f.grams])]);
}
async function qSavePdf(){
  if (!PLATE || !QUOTE) return toast("Slice a plate in OrcaSlicer first.", true);
  $("qPdf").disabled = true;
  try { send({action:"quote_pdf", number: QNUM, key: qKey(), jpeg: await qDraw(), summary: qSummary()}); }
  finally { setTimeout(() => $("qPdf").disabled = false, 800); }
}
function qPickLogo(file){
  if (!file) return;
  const rd = new FileReader();
  rd.onload = async () => {
    const img = await loadImg(rd.result); if (!img) return toast("That picture couldn't be read.", true);
    const s = Math.min(600 / img.width, 300 / img.height, 1), cv = document.createElement("canvas");
    cv.width = Math.max(1, Math.round(img.width * s)); cv.height = Math.max(1, Math.round(img.height * s));
    cv.getContext("2d").drawImage(img, 0, 0, cv.width, cv.height);
    qSetLogo(cv.toDataURL("image/png")); send({action:"quote_logo", logo: QLOGO});
  };
  rd.readAsDataURL(file);
}
function qSetLogo(src){ QLOGO = src || ""; $("qLogo").src = QLOGO; $("qLogo").style.display = QLOGO ? "" : "none"; }

document.querySelectorAll("#quoteView .q").forEach(e => e.addEventListener(e.tagName === "SELECT" || e.type === "checkbox" ? "change" : "input", () => qAsk()));
["qModeTyped","qModeWorked"].forEach(id => $(id).addEventListener("change", () => { qShowMode(); qAsk(); }));
$("q_currency").addEventListener("input", qRender);
$("qPdf").onclick = () => { QKEPT = ""; qSavePdf(); };
$("qCopy").onclick = () => QUOTE && PLATE ? copyText(qSummary()) : toast("Slice a plate in OrcaSlicer first.", true);
$("qRev").onclick = () => send({action:"quote_revision", path: PLATE ? PLATE.path : "", inputs: qInputs()});
$("qNew").onclick = () => send({action:"quote_new", path: PLATE ? PLATE.path : "", inputs: qInputs()});
$("qLogoPick").onchange = e => { qPickLogo(e.target.files[0]); e.target.value = ""; };
$("qLogoClear").onclick = () => { qSetLogo(""); send({action:"quote_logo", logo: ""}); };

/* ---------- wiring ---------- */
["title","summary","about","tips","tags"].forEach(id => $(id).addEventListener("input", render));
$("category").innerHTML = Object.keys(CATEGORIES).map(c => `<option>${c}</option>`).join("");
["license","category","links","signoff","emoji"].forEach(id => $(id).addEventListener("input", () => { savePrefs(); render(); }));
$("emoji").addEventListener("change", () => { savePrefs(); render(); });
$("refresh").onclick = () => send({action:"refresh", path:$("plate").value});
$("plate").onchange = () => send({action:"load", path:$("plate").value});
$("copyAll").onclick = () => PLATE ? copyText(allText()) : toast("Nothing to copy yet.", true);
$("save").onclick = () => {
  if (!PLATE) return toast("Nothing to save yet.", true);
  send({action:"save", path:PLATE.path, title:$("title").value || titleGuess() || "listing",
        platform:PLATFORMS[PLATFORM].name, markdown:`# ${$("title").value}\n\n` + allText()});
};
$("vWrite").onclick = () => setView("write");
$("vUpload").onclick = () => setView("upload");
$("vQuote").onclick = () => setView("quote");
$("autoAgain").onclick = () => autoFiles(true);
$("review").onclick = openReview;
$("cancelReview").onclick = () => $("modal").classList.remove("on");
$("confirm").onclick = confirmUpload;

orca.onMessage(msg => {
  // The language box: the hint is set from code, so it is redone in the new language.
  if (rlI18nMessage(msg)) { $("hint").innerHTML = T(PLATFORMS[PLATFORM].hint); QFIL_FOR = ""; qRender(); return; }
  if (msg.type === "init") {
    $("ver").textContent = "v" + msg.version; PROJECT = msg.project || ""; applyPrefs(msg.prefs);
    const sel = $("plate"); sel.innerHTML = "";
    if (!msg.plates.length) sel.append(el("option", "", "No sliced plates yet"));
    msg.plates.forEach(p => { const o = el("option", "", p.label); o.value = p.path; sel.append(o); });
    PLATE = msg.plate; if (PLATE) sel.value = PLATE.path; showPlate();
  } else if (msg.type === "plate") {
    PLATE = msg.plate; showPlate(); if (VIEW === "quote") qAsk(true);
  } else if (msg.type === "prefs") {
    const wasIn = PREFS.tv_signed_in; PREFS = msg.prefs || {}; if (PREFS.tv_signed_in && !wasIn) SELECTED.thingiverse = true; renderSites();
  } else if (msg.type === "saved") {
    toast("Saved."); const s = $("savedAt"); s.innerHTML = ""; const a = el("a", "", "Show in folder");
    a.onclick = () => send({action:"reveal", path:msg.path}); s.append(a);
  } else if (msg.type === "file_ready") {
    let f = FILES.find(x => x.id === msg.id);
    if (!f && msg.auto) { f = {id: msg.id, name: msg.name, auto: true, note: msg.note}; FILES.push(f); }
    if (f) { f.ready = true; f.size = msg.size; } renderFiles();
  } else if (msg.type === "auto_done") {
    AUTO_BUSY = false; AUTO_NOTES = msg.notes || []; renderFiles();
  } else if (msg.type === "helper_seen") {
    const first = !PREFS.helper_seen; PREFS.helper_seen = msg.version || "yes";
    if (first) toast("Browser helper connected."); renderAssist(ASSIST_SITES);
  } else if (msg.type === "staged") {
    STAGED = msg.path;
  } else if (msg.type === "need_host") {
    send({action:"approve_host", host:msg.host});
  } else if (msg.type === "upload_progress") {
    STATUS[msg.site] = {cls:"busy", text:msg.text}; renderSites();
  } else if (msg.type === "upload_done") {
    STATUS[msg.site] = {cls:"ok", text: msg.published ? "Posted on Thingiverse." : "Saved as a draft on Thingiverse.", url: msg.url}; renderSites();
    toast("Thingiverse: done.");
  } else if (msg.type === "upload_failed") {
    STATUS[msg.site] = {cls:"err", text:"Failed: " + msg.error}; renderSites(); toast("Thingiverse upload failed.", true);
  } else if (msg.type === "toast") {
    toast(msg.text);
  } else if (msg.type === "quote") {
    if (!QFILLED && msg.inputs) qFill(msg.inputs);
    QUOTE = msg.result; QNUM = msg.number; QSAVED = msg.saved; qRender();
  } else if (msg.type === "quote_renumber") {
    QNUM = msg.number; QSAVED = false; QKEPT = msg.old; qRender(); qSavePdf();
  } else if (msg.type === "quote_saved") {
    const said = QKEPT ? L("Saved as {number}. {old} was kept.", {number: msg.number, old: QKEPT}) : L("Saved {number} as a PDF.", {number: msg.number});
    QNUM = msg.number; QSAVED = true; qRender();
    $("qSaved").innerHTML = "";
    $("qSaved").append(el("span", "", said + " "),
      Object.assign(el("a", "", T("Show it")), {href: "#", onclick: e => { e.preventDefault(); send({action:"reveal", path: msg.path}); }}));
    toast(said);
  } else if (msg.type === "error") {
    toast(msg.error, true);
  }
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) send({action:"refresh", path:$("plate").value}); });
render(); renderFiles();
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
        ["547349b5-7598-40ba-80dc-bc7ed65e0aad", "Local Model Library", "Every 3D model on your PC, one click from the plate.", "Todos os modelos 3D do seu PC, a um clique da placa."],
        ["5e8d3425-234e-488e-8a09-c62d048597db", "Dynamic Flow Temp", "Nozzle temperature that follows your flow.", "Temperatura do bico que acompanha o fluxo."],
        ["55759785-848b-4abe-8942-3d4d456f3f01", "MagForge", "Find magnet holes, match magnets and add the pauses.", "Encontre furos para ímãs, escolha os ímãs e adicione as pausas."],
        ["58199527-b821-47ba-abe8-401b34c98155", "Orca Mega Debugger", "Tools for people who write OrcaSlicer plugins.", "Ferramentas para quem cria plugins do OrcaSlicer."],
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


if orca is not None:
    class ListingExporterPage(orca.pages.PagesPluginCapabilityBase):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._ctl = ListingController(self)

        def on_load(self):
            try:
                count = copy_temp_files()
                if count:
                    print(f"[Listing Exporter] Copied {count} saved file(s) out of the temp folder to {storage_dir()}")
            except Exception as exc:   # the old files are untouched, so it tries again next time Orca starts
                print(f"[Listing Exporter] Couldn't copy the files saved in the temp folder: {exc}")

        def get_name(self):
            return "Listing Exporter"

        def get_icon(self):
            try:
                icon = storage_dir() / "listing_exporter_tab.svg"
                if not icon.exists() or icon.read_bytes() != TAB_ICON_SVG.encode("utf-8"):
                    icon.write_bytes(TAB_ICON_SVG.encode("utf-8"))
                return str(icon)
            except OSError:
                return "menu_obj_cube"

        def get_ui(self):
            return i18n_page(PAGE_HTML)

        def on_message(self, data):
            if more_plugins_on_message(data):
                return
            if i18n_on_message(self, data):
                return
            self._ctl.handle(data)

    @orca.plugin
    class ListingExporterPlugin(orca.base):
        def register_capabilities(self):
            # Network: only Thingiverse (sign-in and uploads). The storage server Thingiverse
            # hands out for each file is approved when it is first used. The local socket is
            # the sign-in return address (http://127.0.0.1:12345/).
            # fs_read: the slice folder plus "<folder>\\*" (the folder and everything in it),
            # so the sliced plates are covered by this one approval, not a prompt per plate.
            root = os.path.normpath(orca_temp_root())
            perms = {"fs_read": [root, root + os.sep + "*"], "threading": True,
                     "network_http": [TV_API, TV_WEB], "network_socket": ["127.0.0.1", "localhost"]}
            try:  # the plugin only writes inside its own plugin_data folder
                perms["fs_readwrite"] = [str(storage_dir(create=False))]
                if has_temp_files():   # only asked for until the old files are copied
                    perms["fs_read"] += [str(temp_storage()), str(temp_storage()) + os.sep + "*"]
            except Exception:
                pass
            if os.name == "nt":
                perms["process"] = [_explorer_exe()]
            elif sys.platform == "darwin":
                perms["process"] = ["/usr/bin/open"]
            else:
                perms["process"] = ["xdg-open"]
            orca.request_permissions(**perms)
            orca.register_capability(ListingExporterPage)
