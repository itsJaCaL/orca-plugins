# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Model Browser for Creality Cloud"
# description = "Browse and search Creality Cloud models in a full OrcaSlicer tab and put them on the build plate in one click. Unofficial, not affiliated with Creality."
# author = "JaCaL"
# version = "1.6.0"
# ///
"""Model Browser for Creality Cloud for OrcaSlicer (v1.6.0).

Full-tab Creality Cloud model browser: keyword search, categories, model details
and print-profile inspection, Creality Cloud sign-in, and one-click Download &
Open straight onto the active build plate.

Plugin type: Pages tab. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import gzip
import http.cookiejar
import http.server
import json
import time
import os
from pathlib import Path
import platform
import re
import socketserver
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser

try:
    import orca
except ImportError:
    orca = None


VERSION = "1.6.0"


# ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
RL_MORE_URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"
RL_MORE_IDS = (
    "56485060-8704-482c-bc19-b7a6ab3368df",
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
    "Unofficial": "Não oficial",
    "Search 3D models on Creality Cloud...": "Pesquisar modelos 3D no Creality Cloud...",
    "Search": "Pesquisar",
    "All": "Todos",
    "Free": "Grátis",
    "Paid": "Pago",
    "Trending": "Em alta",
    "Newest": "Mais novos",
    "Models per page": "Modelos por página",
    "{n} / page": "{n} / página",
    "Reprint G-code you have uploaded to Creality Cloud": "Imprimir de novo um G-code que você enviou ao Creality Cloud",
    "🖨 My G-code": "🖨 Meus G-codes",
    "Sign In": "Entrar",
    "My Account": "Minha conta",
    "Model Tags": "Tags de modelos",
    "Category": "Categoria",
    "All Categories": "Todas as categorias",
    "Loading models...": "Carregando modelos...",
    "Previous": "Anterior",
    "Page 1": "Página 1",
    "Page {n}": "Página {n}",
    "Page {n} of {m}": "Página {n} de {m}",
    "Next": "Próxima",
    "Model": "Modelo",
    "Print Settings & Files": "Configurações de impressão e arquivos",
    "Description": "Descrição",
    "Select a file or print profile to import into OrcaSlicer.": "Escolha um arquivo ou perfil de impressão para importar no OrcaSlicer.",
    "Open on Web": "Abrir na web",
    "Download and Open": "Baixar e abrir",
    "My G-code library": "Minha biblioteca de G-code",
    "Loading…": "Carregando…",
    "Pick a G-code on the left.": "Escolha um G-code à esquerda.",
    "Printer": "Impressora",
    "🎨 Use CFS (colour mapping)": "🎨 Usar o CFS (mapear cores)",
    "Matched by material type and closest colour. Change any slot you like.": "Combinado pelo tipo de material e pela cor mais próxima. Troque qualquer slot que quiser.",
    "🖨 Print": "🖨 Imprimir",
    "Creality Cloud Sign In": "Entrar no Creality Cloud",
    "🌐 Sign in with Google, Apple, Facebook, X or email": "🌐 Entrar com Google, Apple, Facebook, X ou e-mail",
    "Opens Creality's login page in your web browser. Sign in there and come back.": "Abre a página de login da Creality no seu navegador. Entre lá e depois volte aqui.",
    "Waiting for you to sign in in your browser…": "Esperando você entrar no navegador…",
    "Cancel": "Cancelar",
    "Browser didn't open? Copy this link into it:": "O navegador não abriu? Copie este link nele:",
    "or sign in here": "ou entre aqui",
    "Email": "E-mail",
    "Password": "Senha",
    "Your Creality Cloud password": "Sua senha do Creality Cloud",
    "I have read and agree to": "Li e concordo com os",
    "Creality Cloud's Terms of Service & Privacy Policy": "Termos de Serviço e Política de Privacidade do Creality Cloud",
    "Sign Out": "Sair",
    "Advanced: Sign in with UID & Token instead": "Avançado: entrar com UID e token",
    "Creality UID (": "UID da Creality (",
    "Creality Token (": "Token da Creality (",
    "Paste model_token": "Cole o model_token",
    "Verify & Save Token": "Verificar e salvar token",
    "Multicolor on One Plate": "Multicolorido em uma placa",
    "Commercial": "Comercial",
    "Easy to Print": "Fácil de imprimir",
    "Christmas": "Natal",
    "Spotlight Model": "Modelo em destaque",
    "3D Printers": "Impressoras 3D",
    "Tech & Digital": "Tecnologia e digital",
    "Art & Design": "Arte e design",
    "Toys & Games": "Brinquedos e jogos",
    "Hobbies & DIY": "Hobbies e faça você mesmo",
    "Household": "Casa",
    "Fashion": "Moda",
    "Education": "Educação",
    "Miniatures": "Miniaturas",
    "Medical & Health": "Medicina e saúde",
    "♥ Likes": "♥ Curtidas",
    "🕘 Browsing History": "🕘 Histórico de navegação",
    "⭐ All favourites": "⭐ Todos os favoritos",
    "Public folder": "Pasta pública",
    "Private folder": "Pasta privada",
    "Folders didn't load (click to retry)": "As pastas não carregaram (clique para tentar de novo)",
    "No models found. Try another keyword.": "Nenhum modelo encontrado. Tente outra palavra.",
    "No description provided.": "Sem descrição.",
    "Loading available print profiles and files...": "Carregando perfis de impressão e arquivos disponíveis...",
    "No downloadable 3MF/STL files returned for this model.": "Nenhum arquivo 3MF/STL para baixar veio para este modelo.",
    "No downloadable files found.": "Nenhum arquivo para baixar encontrado.",
    "Ready to download and import into OrcaSlicer.": "Pronto para baixar e importar no OrcaSlicer.",
    "Search Results": "Resultados da pesquisa",
    "Search: \"{q}\"": "Pesquisa: \"{q}\"",
    "Please tick the Creality Cloud Terms & Privacy agreement first.": "Marque primeiro a concordância com os Termos e a Privacidade do Creality Cloud.",
    "Opening Creality's login page in your browser...": "Abrindo a página de login da Creality no seu navegador...",
    "Enter both your email and password.": "Digite seu e-mail e sua senha.",
    "Signing in to Creality Cloud...": "Entrando no Creality Cloud...",
    "Verifying with Creality Cloud...": "Verificando com o Creality Cloud...",
    "Sign in to Creality Cloud to download models.": "Entre no Creality Cloud para baixar modelos.",
    "Select a file or print profile first.": "Escolha um arquivo ou perfil de impressão primeiro.",
    "Downloading and importing into OrcaSlicer...": "Baixando e importando no OrcaSlicer...",
    "Signed In": "Conectado",
    "Page": "Página",
    "No G-code in your Creality Cloud library yet.": "Ainda não há G-code na sua biblioteca do Creality Cloud.",
    "Checking the printer's CFS…": "Verificando o CFS da impressora…",
    "Filament {n}": "Filamento {n}",
    "External spool · {type}": "Carretel externo · {type}",
    "Pick a printer first.": "Escolha uma impressora primeiro.",
    "Sending to the printer…": "Enviando para a impressora…",
    "Showing {n} models": "Mostrando {n} modelos",
    "Your browser opened Creality's login page. Sign in there, then come back here.": "Seu navegador abriu a página de login da Creality. Entre lá e depois volte aqui.",
    "Couldn't open your browser automatically. Copy the link below into it.": "Não foi possível abrir o navegador sozinho. Copie o link abaixo nele.",
    "Signed in!": "Conectado!",
    "Signed out.": "Desconectado.",
    "Signed in to Creality Cloud!": "Conectado ao Creality Cloud!",
    "Done.": "Pronto.",
    "{n} Coins": "{n} moedas",
    "Could not verify Creality Cloud session after OAuth.": "Não foi possível verificar a sessão do Creality Cloud depois do login.",
    "Creality API error ({code}): {msg}": "Erro da API da Creality ({code}): {msg}",
    "Login succeeded but no UID/token was returned.": "O login deu certo, mas nenhum UID/token veio de volta.",
    "Creality didn't return a login token.": "A Creality não devolveu um token de login.",
    "HTTP {code} on {path}: {msg}": "HTTP {code} em {path}: {msg}",
    "Login HTTP {code}: {msg}": "Erro HTTP {code} no login: {msg}",
    "Couldn't open a local sign-in port ({err}).": "Não foi possível abrir uma porta local para o login ({err}).",
    "Browser sign-in cancelled.": "Login pelo navegador cancelado.",
    "Network permission declined: {what}": "Permissão de rede recusada: {what}",
    "Signed in as {who}!": "Conectado como {who}!",
    "Enter both email and password.": "Digite o e-mail e a senha.",
    "Sign in failed: {err}": "Falha ao entrar: {err}",
    "Enter both Creality UID and Token.": "Digite o UID e o token da Creality.",
    "Signed in & verified!": "Conectado e verificado!",
    "Auth check failed: {err}": "Falha na verificação do login: {err}",
    "Sign in to see your Creality Cloud lists.": "Entre para ver suas listas do Creality Cloud.",
    "Permission declined: {what}": "Permissão recusada: {what}",
    "Unknown list.": "Lista desconhecida.",
    "Imported {name} onto your OrcaSlicer build plate!": "{name} importado na placa do OrcaSlicer!",
    "Downloaded to {path}, but plate import failed: {err}": "Baixado em {path}, mas a importação na placa falhou: {err}",
    "Sign in to Creality Cloud to see your G-code.": "Entre no Creality Cloud para ver seus G-codes.",
    "Print sent to the printer.": "Impressão enviada para a impressora.",
    "The printer didn't report any CFS filaments.": "A impressora não informou nenhum filamento no CFS.",
    # The page the browser shows after signing in (shared sign-in, 1.6.0)
    "Signed in to Creality Cloud": "Conectado à Creality Cloud",
    "You can close this tab and go back to OrcaSlicer.": "Você pode fechar esta aba e voltar para o OrcaSlicer.",
    "Sign-in didn't finish": "O login não terminou",
    "Go back to OrcaSlicer and try again.": "Volte para o OrcaSlicer e tente de novo.",
}
# Whole paragraphs with links or code inside, for page elements marked data-i18n="key".
PT_HTML = {
}
BASE_URL = "https://www.crealitycloud.com"


def log(text: str) -> None:
    """One line in Orca's log/python_*.log (Orca only keeps stderr there)."""
    try:
        print(text, file=sys.stderr, flush=True)
    except Exception:
        pass

DEFAULT_ALLOWED_HOSTS = [
    "https://www.crealitycloud.com",
    "https://id.creality.com",
    "https://pic2-cdn.creality.com",
    "https://file2-cdn.creality.com",
    "https://file2-creality.oss-accelerate.aliyuncs.com",
    "https://internal-creality-usa.oss-accelerate.aliyuncs.com",
    "https://internal-creality.oss-accelerate.aliyuncs.com",
    "https://creality-usa.oss-accelerate.aliyuncs.com",
    "https://file-cdn.creality.com",
]

TAB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 1024 1024"><rect width="1024" height="1024" rx="224" fill="#1a1d21"/><path d="M320 640h384c96 0 168-68 168-154 0-76-56-138-130-150-24-112-122-194-242-194-112 0-206 72-238 174-82 14-144 84-144 170 0 86 68 154 202 154z" fill="none" stroke="#22c55e" stroke-width="62" stroke-linejoin="round"/><path d="M512 340.08000000000004 L624 405.04 L512 470 L400 405.04 Z" fill="#86efac"/><path d="M400 405.04 L512 470 L512 598.8 L400 533.8399999999999 Z" fill="#22c55e"/><path d="M512 470 L624 405.04 L624 533.8399999999999 L512 598.8 Z" fill="#15803d"/><path d="M512 700v150M448 790l64 64 64-64" fill="none" stroke="#86efac" stroke-width="62" stroke-linecap="round" stroke-linejoin="round"/></svg>"""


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


def build_cxy_headers(uid: str = "", token: str = "", duid: str = "", folders: bool = False) -> dict:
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
    if folders:
        # Favourite-folder requests answer "Invalid Parameter" unless all three of these are sent.
        offset = -(time.altzone if time.localtime().tm_isdst else time.timezone)
        raw.update({"__CXY_TIMEZONE_": str(offset), "__CXY_BRAND_": "creality",
                    "__CXY_APP_CH_": "Chrome 158.0.0.0"})
    return {_ExactHeaderKey(k): v for k, v in raw.items()}


def cxy_post_json(path: str, payload: dict, uid: str = "", token: str = "", duid: str = "") -> dict:
    url = f"{BASE_URL}{path}"
    body = json.dumps(payload).encode("utf-8")
    headers = build_cxy_headers(uid, token, duid, folders="/collection/" in path)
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
# My G-code library: reprint past uploads, with CFS colour mapping
# (same requests Creality Print and the Creality Cloud Uploader use)
# ------------------------------------------------------------------

def list_my_gcodes(uid: str, token: str, duid: str, page: int = 1, page_size: int = 20) -> dict:
    res = cxy_post_json("/api/cxy/v2/gcode/ownerList", {"page": page, "pageSize": page_size}, uid, token, duid)
    r = res.get("result") or {}
    items = []
    for it in r.get("list") or []:
        mat = it.get("material")
        if isinstance(mat, dict):  # {"name": "PLA;PLA", "materialDiameter": 1.75, ...}
            mat = mat.get("name") or ""
        mat = " + ".join(dict.fromkeys(m.strip() for m in str(mat or "").split(";") if m.strip()))
        it = dict(it, material=mat)
        items.append({
            "id": str(it.get("id") or ""), "name": str(it.get("name") or "G-code"),
            "thumb": _clean_img_url(it.get("thumbnail")) if it.get("thumbnail") else "",
            "printTime": int(it.get("printTime") or 0), "weight": float(it.get("filamentWeight") or 0),
            "multiColor": bool(it.get("isMultiColor")), "material": str(it.get("material") or ""),
            "size": int(it.get("size") or 0), "added": int(it.get("addTime") or 0),
            "link": str(it.get("downloadLink") or ""),
        })
    return {"items": items, "count": int(r.get("count") or len(items))}


# Lists behind the Favourite folders on a Creality Cloud profile (seen 2026-12-08).
ACCOUNT_LIST_PATHS = {
    "likes": "/api/cxy/v3/model/likeListPage",
    "downloads": "/api/cxy/v3/model/downLoadList",
    "history": "/api/cxy/v3/model/browseRecordList",
    "favourites": "/api/cxy/v3/model/listCollectPageV2",  # the "Collections" favourites folder
}


def fetch_model_categories() -> list[dict]:
    """Model categories as crealitycloud.com shows them (type 7), with sub-categories."""
    res = cxy_post_json("/api/cxy/v2/common/categoryList", {"type": 7})
    out = []
    for c in (res.get("result") or {}).get("list") or []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        kids = [{"id": k["id"], "name": str(k.get("en_name") or k.get("name") or "")}
                for k in c.get("children") or [] if isinstance(k, dict) and k.get("id")]
        out.append({"id": c["id"], "name": str(c.get("en_name") or c.get("name") or ""), "children": kids})
    return out


def fetch_hot_tags() -> list[dict]:
    res = cxy_post_json("/api/cxy/v2/tagv2/hotList", {})
    return [{"name": str(t.get("name") or ""), "count": int(t.get("totalCount") or 0)}
            for t in (res.get("result") or {}).get("list") or [] if isinstance(t, dict) and t.get("name")]


def list_my_folders(uid: str, token: str, duid: str) -> list[dict]:
    """The user's own favourite folders (type 3); Likes/Downloads/History have their own lists."""
    res = cxy_post_json("/api/cxy/v3/collection/listCollFolder",
                        {"userId": int(uid), "page": 1, "pageSize": 30, "sort": "1"}, uid, token, duid)
    out = []
    for f in (res.get("result") or {}).get("list") or []:
        if isinstance(f, dict) and f.get("id") and int(f.get("type") or 0) == 3:
            out.append({"id": str(f["id"]), "name": str(f.get("name") or "Folder"),
                        "count": int(f.get("modelQuantity") or 0), "public": bool(f.get("isPublic"))})
    return out


def list_my_printers(uid: str, token: str, duid: str) -> list[dict]:
    res = cxy_post_json("/api/rest/print/cluster/ctl/getAvailableDevices",
                        {"page": 1, "pageSize": 50, "includeMatched": True}, uid, token, duid)
    out = []
    for it in (res.get("result") or {}).get("list") or []:
        dtype = it.get("deviceType") if isinstance(it.get("deviceType"), dict) else {}
        out.append({"deviceName": str(it.get("deviceName") or ""), "name": str(it.get("aliasName") or it.get("deviceName") or ""),
                    "model": str(it.get("model") or dtype.get("name") or ""), "tbId": str(it.get("tbId") or ""),
                    "multicolor": bool(dtype.get("multicolor")), "online": bool(it.get("connect"))})
    return [p for p in out if p["deviceName"]]


def _argb_to_hex(c) -> str:
    c = str(c or "").strip().lstrip("#")
    return ("#" + c[-6:].upper()) if len(c) >= 6 else ""


def fetch_cfs_slots(uid: str, token: str, duid: str, tb_id: str) -> list[dict]:
    """What's loaded in the printer's CFS, asked through the cloud like Creality Print does."""
    res = cxy_post_json(f"/api/rest/iotrouter/rpc/twoway/{tb_id}", {"method": "get", "params": {"cfsList": 1}},
                        uid, token, duid)
    r = res.get("result") or {}
    if isinstance(r.get("result"), dict) and "cfsList" not in r:
        r = r["result"]
    slots = []
    for box_no, box in enumerate(r.get("cfsList") or [], start=1):
        for port_no, port in enumerate((box or {}).get("portList") or []):
            m = re.match(r"^T(\d+)([A-Z])$", str(port.get("cId") or ""), re.I)
            slot = f"T{m.group(1)}{m.group(2).upper()}" if m else f"T{box_no}{chr(65 + port_no)}"
            slots.append({"slot": slot, "cId": str(port.get("cId") or slot), "type": str(port.get("filamentType") or ""),
                          "color": _argb_to_hex(port.get("filamentsColor")), "name": str(port.get("filamentName") or "")})
    rack = r.get("rackFilament")
    if isinstance(rack, dict) and rack.get("filamentType"):
        rid = str(rack.get("cId") or "")
        rslot = rid.upper() if re.match(r"^T\d+[A-Z]$", rid, re.I) else "T0A"
        slots.append({"slot": rslot, "cId": rid or rslot, "type": str(rack.get("filamentType")),
                      "color": _argb_to_hex(rack.get("filamentsColor")), "name": "External spool"})
    return [s for s in slots if s["type"]]


def gcode_filaments_from_url(url: str) -> list[dict]:
    """Download a library G-code and list the filaments it uses: [{index, type, color}] in slicer order."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    tail = raw[-400_000:].decode("utf-8", "ignore")

    def cfg(key):
        m = re.search(rf"^; {re.escape(key)} = (.*)$", tail, re.M)
        return [x.strip().strip('"') for x in re.split(r"[;,]", m.group(1)) if x.strip()] if m else []

    colors = cfg("filament_colour") or cfg("extruder_colour")
    types = cfg("filament_type")
    m = re.search(r"^; filament used \[g\] = (.+)$", tail, re.M) or re.search(r"^; filament used \[mm\] = (.+)$", tail, re.M)
    used = [float(x) for x in re.findall(r"[0-9.]+", m.group(1))] if m else None
    out = []
    for i in range(max(len(colors), len(types))):
        if used is not None and (i >= len(used) or used[i] <= 0):
            continue
        out.append({"index": i, "type": types[i] if i < len(types) else "",
                    "color": _argb_to_hex(colors[i] if i < len(colors) else "")})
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
    """Same material type first, then the closest colour (the shared rule, the same as Workbench and the
    Uploader). Returns {filament index: slot}."""
    return {f["index"]: s["slot"] for f, s in cfs_pick(filaments, slots)}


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


def reprint_gcode(uid: str, token: str, duid: str, device: str, gcode_id: str, name: str, cfs_map: list) -> tuple[bool, str]:
    payload = {"taskName": name, "deviceName": device, "printCount": 1, "gcodeId": gcode_id,
               "modelName": name, "gcodeFilePath": ""}
    flist = build_filaments_list(cfs_map or [])
    log(f"[Model Browser] filamentsList: {json.dumps(flist)}")
    if flist:
        payload["filamentsList"] = flist
        payload["enableCfs"] = 1
    try:
        cxy_post_json("/api/rest/print/cluster/addSingleTask", payload, uid, token, duid)
        return True, ""
    except RuntimeError as exc:
        if "2100804" in str(exc):
            return False, "The printer is offline or busy. Start it from the Creality Cloud app when it's ready."
        raise


def _clean_img_url(raw_val) -> str:
    if isinstance(raw_val, dict):
        for k in ("url", "coverUrl", "thumbUrl", "imgUrl", "picUrl", "src", "originUrl"):
            v = raw_val.get(k)
            if isinstance(v, str) and v.strip():
                raw_val = v
                break
        else:
            return ""
    if not isinstance(raw_val, str):
        return ""
    u = raw_val.strip()
    if not u:
        return ""
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("http://") or u.startswith("https://"):
        return u
    if u.startswith("/"):
        return f"https://pic2-cdn.creality.com{u}"
    if "." in u and "/" in u:
        return f"https://pic2-cdn.creality.com/{u.lstrip('/')}"
    return ""


def _extract_model_title(item: dict, slug: str = "") -> str:
    title_keys = (
        "groupName", "modelGroupName", "modelName", "title", "name",
        "enName", "modelTitle", "groupTitle", "showName", "subject",
    )
    for k in title_keys:
        val = item.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for nested_key in ("modelGroup", "groupInfo", "baseInfo", "info"):
        sub = item.get(nested_key)
        if isinstance(sub, dict):
            for k in title_keys:
                val = sub.get(k)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    skip_keys = {"username", "nickname", "authorname", "filename", "covername", "categoryname"}
    for k, val in item.items():
        lk = str(k).lower()
        if lk not in skip_keys and (lk.endswith("name") or lk.endswith("title")):
            if isinstance(val, str) and val.strip():
                return val.strip()
    if slug:
        return slug.replace("-", " ").strip().title()
    return "Untitled Model"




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


def normalize_model_item(item: dict) -> dict:
    for wrap_key in ("model", "modelInfo", "modelGroup", "groupInfo", "data", "content"):
        wrapped = item.get(wrap_key)
        if isinstance(wrapped, dict) and (
            wrapped.get("id") or wrapped.get("modelId") or wrapped.get("groupId") or wrapped.get("coverUrl")
        ):
            item = wrapped
            break
    model_id = str(item.get("id") or item.get("modelId") or item.get("groupId") or "")
    slug = str(item.get("modelSlug") or item.get("slug") or model_id)
    title = _extract_model_title(item, slug)
    cover = ""
    for ck in ("coverUrl", "cover", "thumbUrl", "thumb", "image", "imgUrl", "picUrl", "headImg"):
        cover = _clean_img_url(item.get(ck))
        if cover:
            break
    covers_out = []
    for lk in ("covers", "images", "pics", "coverList", "picList"):
        arr = item.get(lk)
        if isinstance(arr, list):
            for entry_c in arr:
                cu = _clean_img_url(entry_c)
                if cu and cu not in covers_out:
                    covers_out.append(cu)
    if not cover and covers_out:
        cover = covers_out[0]
    if cover and cover not in covers_out:
        covers_out.insert(0, cover)

    author_obj = item.get("userInfo") or item.get("author") or {}
    if isinstance(author_obj, dict):
        author = author_obj.get("nickName") or author_obj.get("nickname") or author_obj.get("name") or "Creator"
    else:
        author = str(author_obj or "Creator")

    # Determine real price / VIP / Cuvacoin badge across top-level and nested objects
    is_vip = bool(
        item.get("isVip") == 1
        or item.get("vip") == 1
        or item.get("vipType") == 1
        or item.get("memberOnly")
        or item.get("vipFree") == 1
    )
    is_pay_val = item.get("isPay")

    def _scan_numeric(d: dict, exact_keys: tuple[str, ...], substr_keys: tuple[str, ...]) -> float:
        for k in exact_keys:
            v = d.get(k)
            if v not in (None, "", 0, "0", False):
                try:
                    num = float(str(v).replace("$", "").replace(",", "").strip())
                    if num > 0:
                        return num
                except (TypeError, ValueError):
                    pass
        for k, v in d.items():
            lk = str(k).lower()
            if lk in ("ispay", "paytype", "pricetype", "viptype", "coinid"):
                continue
            if any(sk in lk for sk in substr_keys) and v not in (None, "", 0, "0", False):
                if isinstance(v, (int, float, str)):
                    try:
                        num = float(str(v).replace("$", "").replace(",", "").strip())
                        if num > 0:
                            return num
                    except (TypeError, ValueError):
                        pass
        for sub_k in ("priceInfo", "payInfo", "tradeInfo", "modelGroup", "groupInfo", "baseInfo"):
            sub = d.get(sub_k)
            if isinstance(sub, dict):
                res = _scan_numeric(sub, exact_keys, substr_keys)
                if res > 0:
                    return res
        return 0.0

    c_num = _scan_numeric(
        item,
        ("coin", "coins", "coinPrice", "needCoin", "payCoin", "point", "points", "score", "integral", "credit", "cuvaCoin"),
        ("coin", "point", "integral", "credit"),
    )
    p_num = _scan_numeric(
        item,
        ("discountPrice", "vipPrice", "realPrice", "salePrice", "sellPrice", "price", "payPrice", "originPrice", "usdPrice", "amount"),
        ("price", "money", "cost", "fee"),
    )

    price_label = "Free"
    price_kind = "free"
    if c_num > 0:
        price_label = f"{int(c_num) if c_num.is_integer() else c_num} Coins"
        price_kind = "paid"
    elif p_num > 0:
        # In Creality Cloud API, integer prices >= 10 without decimals (or when payType/currency indicates coins) are Cuvacoins, while cents/dollars are formatted nicely
        if p_num >= 10 and float(p_num).is_integer():
            price_label = f"{int(p_num)} Coins"
        else:
            price_label = f"${p_num:.2f}"
        price_kind = "paid"
    elif is_vip:
        price_label = "★ Premium"
        price_kind = "vip"
    elif is_pay_val == 1:
        price_label = "Paid"
        price_kind = "paid"

    return {
        "id": model_id,
        "slug": slug,
        "title": title,
        "cover": cover,
        "covers": covers_out,
        "author": author,
        "views": item.get("viewCount") or item.get("views") or 0,
        "downloads": item.get("downloadCount") or item.get("downloads") or 0,
        "likes": item.get("likeCount") or item.get("likes") or 0,
        "description": item.get("description") or item.get("desc") or "",
        "isPay": is_pay_val if is_pay_val is not None else 2,
        "isVip": 1 if is_vip else 0,
        "priceLabel": price_label,
        "priceKind": price_kind,
        "webUrl": f"{BASE_URL}/model-detail/{slug}" if slug else BASE_URL,
    }


def _extract_entry_url(entry: dict) -> str:
    for k in (
        "fileUrl", "downloadUrl", "url", "modelUrl", "ossUrl",
        "sliceFileUrl", "threeMfUrl", "stlUrl", "sourceUrl", "path", "fileKey",
    ):
        val = entry.get(k)
        if isinstance(val, str) and val.strip():
            v = val.strip()
            if v.startswith("http://") or v.startswith("https://"):
                return v
            if v.startswith("//"):
                return "https:" + v
    for k, val in entry.items():
        lk = str(k).lower()
        if ("tumb" in lk or "thumb" in lk or "cover" in lk or "img" in lk or "icon" in lk or "avatar" in lk):
            continue
        if isinstance(val, str) and val.startswith("http") and any(
            ext in val.lower() for ext in (".3mf", ".stl", ".obj", ".step", ".stp", ".zip", "file2-", "oss-")
        ):
            return val.strip()
    return ""


def _extract_entry_thumb(entry: dict) -> str:
    for k in (
        "coverUrl", "thumbUrl", "thumb", "cover", "image", "imgUrl",
        "picUrl", "previewUrl", "snapshotUrl", "iconUrl", "sliceCover",
        "plateImg", "plateCover", "gcodePic", "modelCover",
    ):
        u = _clean_img_url(entry.get(k))
        if u:
            return u
    for list_k in ("covers", "images", "pics", "previews", "plateList"):
        arr = entry.get(list_k)
        if isinstance(arr, list) and arr:
            u = _clean_img_url(arr[0])
            if u:
                return u
    return ""


def normalize_file_entry(entry: dict, kind: str = "profile") -> dict:
    file_id = str(
        entry.get("id")
        or entry.get("fileId")
        or entry.get("profileId")
        or entry.get("modelFileId")
        or ""
    )
    name = (
        entry.get("fileName")
        or entry.get("name")
        or entry.get("title")
        or entry.get("sliceInfoName")
        or entry.get("configName")
        or ("Print Profile" if kind == "profile" else "Model File")
    )
    url = _extract_entry_url(entry)
    thumb = _extract_entry_thumb(entry)

    ext = Path(urllib.parse.urlsplit(url).path).suffix.lower() if url else ""
    if not ext or ext not in (".3mf", ".stl", ".zip", ".obj", ".step", ".stp"):
        low_name = str(name).lower()
        for cand_ext in (".3mf", ".stl", ".zip", ".obj", ".step", ".stp"):
            if cand_ext in low_name:
                ext = cand_ext
                break
        if not ext:
            ext = ".3mf" if kind == "profile" else ".stl"

    meta_parts = ["3MF Profile" if kind == "profile" else ext.upper().lstrip(".")]
    if entry.get("layerHeight"):
        meta_parts.append(f"{entry['layerHeight']}mm layer")
    if entry.get("wallCount") or entry.get("walls"):
        meta_parts.append(f"{entry.get('wallCount') or entry.get('walls')} walls")
    if entry.get("infill"):
        meta_parts.append(f"{entry['infill']}% infill")
    if entry.get("printTime") or entry.get("estimatedTime"):
        meta_parts.append(str(entry.get("printTime") or entry.get("estimatedTime")))
    if entry.get("weight") or entry.get("filamentWeight"):
        meta_parts.append(f"{entry.get('weight') or entry.get('filamentWeight')}g")
    if entry.get("fileSize") or entry.get("size"):
        try:
            mb = float(entry.get("fileSize") or entry.get("size")) / (1024 * 1024)
            meta_parts.append(f"{mb:.2f} MB" if mb < 0.1 else f"{mb:.1f} MB")
        except (TypeError, ValueError):
            pass

    return {
        "id": file_id,
        "kind": kind,
        "name": str(name),
        "ext": ext,
        "url": url,
        "meta": " · ".join(meta_parts),
        "thumb": thumb,
    }


def _deep_find_download_url(obj) -> str:
    if isinstance(obj, str):
        s = obj.strip()
        if s.startswith("http") and any(
            k in s.lower() for k in (".3mf", ".stl", ".obj", ".step", ".stp", ".zip", "oss-", "file2-", "file-cdn")
        ):
            return s
        return ""
    if isinstance(obj, dict):
        u = _extract_entry_url(obj)
        if u:
            return u
        for v in obj.values():
            found = _deep_find_download_url(v)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _deep_find_download_url(item)
            if found:
                return found
    return ""


def resolve_creality_download_url(model_id: str, file_obj: dict, uid: str, token: str, duid: str) -> tuple[str, str]:
    """Resolve direct download URL and return (url, error_reason_if_empty)."""
    direct = str(file_obj.get("url") or "").strip()
    if direct.startswith("http://") or direct.startswith("https://"):
        return direct, ""

    file_id = str(file_obj.get("id") or "").strip()
    kind = str(file_obj.get("kind") or "profile")
    candidate_calls = []
    if kind == "profile":
        candidate_calls.append(("/api/cxy/v3/model/3mfDownload", {"id": file_id}))
    candidate_calls.extend([
        ("/api/cxy/v3/model/fileDownload", {"id": file_id, "trailType": 0}),
        ("/api/cxy/v3/model/fileDownload", {"id": file_id, "modelId": model_id, "trailType": 0}),
        ("/api/cxy/v3/model/memberDownload", {"modelId": model_id, "trailType": 2, "fileIds": [file_id]}),
        ("/api/cxy/v3/model/memberDownload", {"modelId": model_id, "trailType": 0, "fileIds": [file_id]}),
        ("/api/cxy/v3/model/memberDownload", {"modelId": model_id, "trailType": 1, "fileIds": [file_id]}),
        ("/api/cxy/v3/model/3mfDownload", {"id": file_id}),
    ])
    last_err = ""
    for path, payload in candidate_calls:
        try:
            res = cxy_post_json(path, payload, uid, token, duid)
            found = _deep_find_download_url(res.get("result"))
            if found:
                return found, ""
        except Exception as exc:
            msg = str(exc)
            if "HTTP" not in msg:
                last_err = msg
            elif not last_err:
                last_err = msg
            continue
    return "", last_err


# ------------------------------------------------------------------
# OrcaSlicer Plate Import Handoff (Windows / macOS / Linux)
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
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x00000800)
        kernel32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
        kernel32.GetModuleFileNameW.restype = wintypes.DWORD
        buf = ctypes.create_unicode_buffer(4096)
        if kernel32.GetModuleFileNameW(None, buf, len(buf)):
            return buf.value
    else:
        try:
            return os.path.realpath("/proc/self/exe")
        except OSError:
            pass
    return sys.executable or "orca-slicer"


def _encode_cstyle_args(paths: list[str]) -> str:
    argv = [_orca_executable()] + list(paths)
    return ";".join('"' + str(a).replace("\\", "\\\\").replace('"', '\\"') + '"' for a in argv)


def _handoff_windows(model_path: str) -> tuple[bool, str]:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True, winmode=0x00000800)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x00000800)

    # Prefer 8.3 ASCII short path if user profile contains non-ASCII characters
    ipc_path = model_path
    if not ipc_path.isascii():
        kernel32.GetShortPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        kernel32.GetShortPathNameW.restype = wintypes.DWORD
        short_buf = ctypes.create_unicode_buffer(32768)
        n = kernel32.GetShortPathNameW(ipc_path, short_buf, len(short_buf))
        if n and n < len(short_buf) and short_buf.value.isascii():
            ipc_path = short_buf.value

    class COPYDATASTRUCT(ctypes.Structure):
        _fields_ = [
            ("dwData", ctypes.c_size_t),
            ("cbData", wintypes.DWORD),
            ("lpData", ctypes.c_void_p),
        ]

    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetPropW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    user32.GetPropW.restype = wintypes.HANDLE
    user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.POINTER(COPYDATASTRUCT),
        wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
    ]
    user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

    our_pid = os.getpid()
    found = []

    @callback_type
    def _collect(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == our_pid:
            cname = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cname, len(cname))
            if (
                cname.value == "wxWindowNR"
                and user32.GetPropW(hwnd, "Instance_Hash_Minor")
                and user32.GetPropW(hwnd, "Instance_Hash_Major")
            ):
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(_collect, 0)
    if not found:
        return False, "Could not locate OrcaSlicer main window for IPC import."

    payload = ctypes.create_unicode_buffer(_encode_cstyle_args([ipc_path]))
    packet = COPYDATASTRUCT(1, ctypes.sizeof(payload), ctypes.cast(payload, ctypes.c_void_p))
    resp = ctypes.c_size_t()
    ok = user32.SendMessageTimeoutW(found[0], 0x004A, 0, ctypes.byref(packet), 0x0003, 5000, ctypes.byref(resp))
    if not ok:
        return False, f"Windows IPC timeout/error ({ctypes.get_last_error()})."
    return True, ""


def _handoff_macos(model_path: str) -> tuple[bool, str]:
    exe = _orca_executable()
    bundle = exe
    for _ in range(3):
        bundle = os.path.dirname(bundle)
    if not bundle.endswith(".app"):
        return False, "Could not resolve OrcaSlicer .app bundle."
    subprocess.Popen(
        ["/usr/bin/open", "-a", bundle, model_path],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return True, ""


def _handoff_linux(model_path: str) -> tuple[bool, str]:
    iface = f"com.orcaslicer.OrcaSlicer.InstanceCheck.Object{os.getpid()}"
    obj_path = "/" + iface.replace(".", "/")
    proc = subprocess.run(
        [
            "dbus-send", "--session", "--type=method_call",
            f"--dest={iface}", obj_path, f"{iface}.AnotherInstance",
            f"string:{_encode_cstyle_args([model_path])}",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if proc.returncode != 0:
        return False, (proc.stderr or "D-Bus import failed").strip()[:200]
    return True, ""


def load_in_orca(model_path: str) -> tuple[bool, str]:
    if os.name == "nt":
        return _handoff_windows(model_path)
    if sys.platform == "darwin":
        return _handoff_macos(model_path)
    return _handoff_linux(model_path)


# ------------------------------------------------------------------
# Full-Tab HTML UI
# ------------------------------------------------------------------

PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Creality Cloud Browser</title>
<style>
/* Colours come from the shared theme block (_shared/theme.css) at the end of this style.
   Brand green (fills) stays the same in both themes; green used as text gets a darker shade in light. */
html:root{
  --rl-accent:#00c853; --rl-accent-2:#4fc3f7; --rl-accent-text:#00e676;
  --rl-grad:linear-gradient(135deg,#00e676,#4fc3f7); --rl-on-accent:#04110a;
  --rl-grad-text:linear-gradient(90deg,#00e676,#4fc3f7);
  --rl-accent-soft:rgba(0,200,83,.14); --rl-accent-glow:rgba(0,230,118,.22); --rl-halo:rgba(0,230,118,.13);
  --cb-ok:#22c55e; --cb-warn:#f39c12; --cb-err:#ff6b5e; --cb-purple-text:#d8c8ff;
}
html:root[data-orca-theme="light"]{
  --rl-accent:#1e8e3e; --rl-accent-2:#0277bd; --rl-accent-text:#137333;
  --rl-grad:linear-gradient(135deg,#00e676,#4fc3f7); --rl-on-accent:#04110a;
  --rl-grad-text:linear-gradient(90deg,#0b7a35,#0277bd);
  --rl-accent-soft:rgba(30,142,62,.10); --rl-accent-glow:rgba(30,142,62,.18); --rl-halo:rgba(30,142,62,.07);
  --cb-ok:#15803d; --cb-warn:#a15c00; --cb-err:#b42318; --cb-purple-text:#5b21b6;
}
:root{
  --bg: var(--rl-field);
  --panel: var(--rl-panel);
  --card: var(--rl-card);
  --border: var(--rl-border);
  --fg: var(--rl-fg);
  --muted: var(--rl-muted);
  --accent: #00c853;
  --accent-hover: #00e676;
  --accent-fg: #09140d;
  --danger: var(--cb-err);
}
*{box-sizing:border-box;}
html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);font:13.5px/1.45 var(--rl-font);}
.app{display:flex;flex-direction:column;height:100vh;overflow:hidden;}

/* Top Bar */
.topbar{display:flex;align-items:center;gap:14px;padding:12px 18px;background:var(--panel);border-bottom:1px solid var(--border);flex-shrink:0;}
.brand{display:flex;align-items:center;gap:9px;font-weight:700;font-size:15px;white-space:nowrap;}
.brand-dot{width:10px;height:10px;border-radius:50%;background:var(--accent);box-shadow:0 0 8px var(--accent);}
.search-wrap{display:flex;flex:1;max-width:540px;background:var(--bg);border:1px solid var(--border);border-radius:999px;padding:3px 6px 3px 14px;align-items:center;gap:8px;}
.search-wrap:focus-within{border-color:var(--accent);}
.search-wrap input{flex:1;background:transparent;border:0;color:var(--fg);font:inherit;outline:none;}
.search-wrap button{background:var(--accent);color:var(--accent-fg);border:0;border-radius:999px;padding:6px 14px;font-weight:700;cursor:pointer;font-size:12.5px;}
.search-wrap button:hover{background:var(--accent-hover);}
.sort-pills{display:flex;gap:6px;margin-left:auto;}
.pill{background:var(--card);border:1px solid var(--border);color:var(--muted);border-radius:999px;padding:6px 13px;cursor:pointer;font:inherit;font-size:12.5px;font-weight:600;}
.pill.active{background:color-mix(in srgb,var(--rl-accent) 16%,transparent);border-color:var(--accent);color:var(--rl-accent-text);}
.auth-btn{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:999px;padding:6px 14px;cursor:pointer;font:inherit;font-size:12.5px;font-weight:600;display:flex;align-items:center;gap:6px;white-space:nowrap;}
.auth-btn.signed-in{border-color:var(--accent);color:var(--rl-accent-text);padding:4px 12px 4px 6px;}
.auth-avatar{width:22px;height:22px;border-radius:50%;object-fit:cover;background:var(--accent);color:var(--accent-fg);display:inline-flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;}
.auth-btn:hover{filter:brightness(1.12);}

/* Main Split */
.workspace{display:flex;flex:1;min-height:0;}
.sidebar{width:225px;background:var(--panel);border-right:1px solid var(--border);padding:12px 10px;overflow-y:auto;flex-shrink:0;}
.side-title{font-size:11px;text-transform:uppercase;letter-spacing:0.6px;color:var(--muted);padding:6px 10px;font-weight:700;}
.tag-cloud{display:flex;flex-wrap:wrap;gap:6px;padding:4px 8px 12px;}
.tag-chip{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:6px;padding:5px 9px;font-size:11.5px;cursor:pointer;font-weight:500;}
.tag-chip:hover{border-color:var(--accent);}
.tag-chip.active{background:color-mix(in srgb,var(--rl-accent) 16%,transparent);border-color:var(--accent);color:var(--rl-accent-text);font-weight:600;}
.page-size-select{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:999px;padding:5px 10px;font:inherit;font-size:12px;font-weight:600;cursor:pointer;}
.badge.vip{background:linear-gradient(135deg,#f59e0b,#d97706);color:var(--rl-well);}
.badge.paid{background:linear-gradient(135deg,#10b981,#059669);color:#06130b;}
.cat-btn{display:flex;align-items:center;width:100%;text-align:left;background:transparent;border:0;color:var(--fg);padding:8px 12px;border-radius:8px;cursor:pointer;font:inherit;font-size:13px;margin-bottom:2px;}
.cat-btn:hover{background:var(--card);}
.cat-btn.active{background:color-mix(in srgb,var(--rl-accent) 15%,transparent);color:var(--rl-accent-text);font-weight:600;}

.content{flex:1;overflow-y:auto;padding:18px 20px;display:flex;flex-direction:column;}
.content-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;}
.content-head h2{margin:0;font-size:17px;}
.status-line{font-size:12.5px;color:var(--muted);}

.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(215px,1fr));gap:14px;}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;cursor:pointer;transition:transform .12s,border-color .12s;display:flex;flex-direction:column;}
.card:hover{transform:translateY(-2px);border-color:var(--accent);}
.thumb-box{aspect-ratio:4/3;background:var(--rl-well);position:relative;overflow:hidden;}
.thumb-box img{width:100%;height:100%;object-fit:cover;display:block;}
.badge{position:absolute;top:8px;right:8px;background:rgba(0,0,0,0.72);color:#fff;font-size:10.5px;padding:2px 7px;border-radius:999px;font-weight:600;}
.card-body{padding:10px 12px;display:flex;flex-direction:column;gap:4px;flex:1;}
.card-title{font-weight:600;font-size:13.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.card-meta{font-size:11.5px;color:var(--muted);display:flex;justify-content:space-between;gap:6px;}

.pager{display:flex;justify-content:center;align-items:center;gap:12px;margin-top:20px;padding-bottom:12px;}
.pager button{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:8px;padding:7px 14px;cursor:pointer;font-weight:600;}
.pager button:disabled{opacity:0.4;cursor:not-allowed;}

/* Modals */
.backdrop{position:fixed;inset:0;background:var(--rl-overlay);display:none;align-items:center;justify-content:center;z-index:50;padding:20px;}
.backdrop.open{display:flex;}
.modal{background:var(--panel);border:1px solid var(--border);border-radius:14px;width:100%;max-width:920px;max-height:88vh;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 20px 50px var(--rl-shadow);}
.modal.narrow{max-width:480px;}
.lib-body{display:grid;grid-template-columns:1.3fr 1fr;gap:12px;padding:12px;overflow:hidden;min-height:0;flex:1;}
.lib-list{overflow:auto;display:flex;flex-direction:column;gap:6px;min-height:0;max-height:62vh;}
.lib-row{display:flex;gap:10px;align-items:center;padding:7px;border:1px solid var(--border);border-radius:9px;cursor:pointer;}
.lib-row:hover,.lib-row.sel{border-color:var(--cb-ok);background:color-mix(in srgb,var(--rl-accent) 7%,transparent);}
.lib-row img,.lib-row .noimg{width:52px;height:52px;border-radius:7px;object-fit:cover;background:var(--rl-well);flex:0 0 52px;}
.lib-row .t{font-size:12.5px;font-weight:600;word-break:break-word;}
.lib-meta{font-size:11.5px;color:var(--muted);}
.lib-side{overflow:auto;max-height:62vh;}
.lib-title{font-weight:700;font-size:13.5px;margin-bottom:4px;word-break:break-word;}
.lib-label{display:block;font-size:12px;font-weight:600;margin:10px 0 4px;}
.lib-side select{width:100%;}
.lib-empty{color:var(--muted);font-size:12.5px;padding:10px;}
.lib-tag{font-size:10.5px;padding:1px 6px;border-radius:6px;background:color-mix(in srgb,#8b5cf6 22%,transparent);color:var(--cb-purple-text);margin-left:4px;}
.sw{display:inline-block;width:14px;height:14px;border-radius:3px;border:1px solid var(--rl-border-strong);flex:0 0 14px;}
.modal-head{display:flex;justify-content:space-between;align-items:center;padding:14px 18px;border-bottom:1px solid var(--border);}
.modal-head h3{margin:0;font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.close-btn{background:transparent;border:0;color:var(--muted);font-size:20px;cursor:pointer;padding:2px 8px;}
.close-btn:hover{color:var(--fg);}

.detail-body{display:grid;grid-template-columns:1.1fr 1fr;gap:18px;padding:18px;overflow-y:auto;}
.gallery-main{width:100%;aspect-ratio:4/3;background:var(--rl-well);border-radius:10px;object-fit:contain;display:block;}
.gallery-strip{display:flex;gap:8px;margin-top:8px;overflow-x:auto;}
.gallery-strip img{width:64px;height:48px;object-fit:cover;border-radius:6px;border:2px solid transparent;cursor:pointer;background:var(--rl-well);}
.gallery-strip img.active{border-color:var(--accent);}
.detail-col{display:flex;flex-direction:column;gap:12px;min-width:0;}
.creator-tag{font-size:12.5px;color:var(--muted);}
.files-list{display:flex;flex-direction:column;gap:8px;max-height:220px;overflow-y:auto;}
.file-opt{border:1px solid var(--border);background:var(--card);border-radius:8px;padding:8px 10px;cursor:pointer;display:flex;align-items:center;gap:10px;}
.file-thumb{width:46px;height:46px;border-radius:6px;object-fit:cover;background:var(--rl-well);border:1px solid var(--border);flex-shrink:0;}
.file-opt.active{border-color:var(--accent);background:color-mix(in srgb,var(--rl-accent) 10%,transparent);}
.file-opt-title{font-weight:600;font-size:13px;}
.file-opt-meta{font-size:11.5px;color:var(--muted);}
.desc-box{font-size:12.5px;color:var(--muted);line-height:1.5;max-height:140px;overflow-y:auto;white-space:pre-wrap;background:var(--bg);padding:10px;border-radius:8px;border:1px solid var(--border);}
.modal-foot{padding:14px 18px;border-top:1px solid var(--border);display:flex;align-items:center;justify-content:space-between;gap:12px;}
.import-status{font-size:12.5px;color:var(--muted);}
.primary-btn{background:var(--accent);color:var(--accent-fg);border:0;border-radius:999px;padding:10px 24px;font-weight:700;font-size:13.5px;cursor:pointer;}
.primary-btn:hover{background:var(--accent-hover);}
.primary-btn:disabled{opacity:0.5;cursor:not-allowed;}

/* Login Modal */
.login-body{padding:18px;display:flex;flex-direction:column;gap:12px;overflow-y:auto;}
.field label{display:block;font-size:12px;font-weight:600;margin-bottom:5px;color:var(--muted);}
.field input{width:100%;padding:9px 11px;border:1px solid var(--border);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit;}
.browser-login-btn{width:100%;padding:11px;font-size:13.5px;font-weight:600;}
.browser-login-note{font-size:11.5px;color:var(--muted);margin-top:-6px;text-align:center;}
.browser-login-wait{border:1px solid var(--cb-warn);border-radius:8px;padding:9px 11px;font-size:12px;color:var(--cb-warn);display:flex;flex-wrap:wrap;align-items:center;gap:8px;justify-content:space-between;}
.browser-login-link{flex-basis:100%;color:var(--muted);font-size:11px;}
.browser-login-link input{width:100%;margin-top:4px;font-size:11px;box-sizing:border-box;}
.or-row{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:11px;}
.or-row::before,.or-row::after{content:"";flex:1;border-top:1px solid var(--rl-border);}
.agree-row{display:flex;align-items:flex-start;gap:8px;font-size:12px;color:var(--muted);}
.agree-row a{color:var(--rl-accent-text);}
.guide{background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:10px 12px;font-size:11.5px;color:var(--muted);line-height:1.5;}
.btn-row{display:flex;gap:8px;}
.secondary-btn{background:var(--card);border:1px solid var(--border);color:var(--fg);border-radius:8px;padding:9px 14px;font-weight:600;cursor:pointer;}
@media(max-width:760px){.sidebar{display:none;}.detail-body{grid-template-columns:1fr;}}
/* Small screens (1366x768 laptops): wrap the top bar instead of clipping it */
.topbar{flex-wrap:wrap;row-gap:8px;}
.sort-pills{flex-wrap:wrap;}
@media(max-width:1600px){
  .topbar{gap:10px;padding:9px 14px;}
  .brand{font-size:14px;}
  .search-wrap{flex:1 1 260px;min-width:220px;}
  .sort-pills{margin-left:0;gap:5px;}
  .pill{padding:5px 10px;font-size:12px;}
  .auth-btn{padding:5px 11px;font-size:12px;}
}
@media(max-width:1400px){
  .brand .bt{white-space:normal;max-width:170px;line-height:1.15;}
  .sidebar{width:190px;}
}
@media(max-height:800px){
  .topbar{padding-top:7px;padding-bottom:7px;}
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
</head>
<body>
<div class="app">
  <header class="topbar">
    <div class="brand"><span class="brand-dot"></span><span class="bt">Model Browser for Creality Cloud</span> <span class="unoff">v__VERSION__</span> <span class="unoff">Unofficial</span></div>
    <div class="search-wrap">
      <input id="searchInput" type="text" placeholder="Search 3D models on Creality Cloud...">
      <button id="searchBtn" type="button">Search</button>
    </div>
    <div class="sort-pills">
      <button class="pill filter-pill active" data-filter="all" type="button">All</button>
      <button class="pill filter-pill" data-filter="free" type="button">Free</button>
      <button class="pill filter-pill" data-filter="vip" type="button">Premium / VIP</button>
      <button class="pill filter-pill" data-filter="paid" type="button">Paid</button>
      <span style="width:1px;background:var(--border);margin:2px 4px;"></span>
      <button class="pill trend-pill active" data-trend="1" type="button">Trending</button>
      <button class="pill trend-pill" data-trend="2" type="button">Newest</button>
      <select id="pageSizeSelect" class="page-size-select" title="Models per page">
        <option value="24">24 / page</option>
        <option value="36">36 / page</option>
        <option value="48" selected>48 / page</option>
        <option value="60">60 / page</option>
        <option value="96">96 / page</option>
      </select>
    </div>
    <button id="libraryBtn" class="auth-btn" type="button" title="Reprint G-code you have uploaded to Creality Cloud">🖨 My G-code</button>
    <span id="rlMoreBox" class="rl-more-short"></span>
    <span id="rlLangBox"></span>
    <button id="authBtn" class="auth-btn" type="button">Sign In</button>
  </header>

  <div class="workspace">
    <aside class="sidebar">
      <div class="side-title">My Account</div>
      <div id="acctList"></div>
      <div class="side-title">Model Tags</div>
      <div class="tag-cloud" id="tagCloud"></div>
      <div class="side-title">Category</div>
      <div id="catList"></div>
    </aside>
    <main class="content">
      <div class="content-head">
        <h2 id="viewHeading">All Categories</h2>
        <span class="status-line" id="statusLine">Loading models...</span>
      </div>
      <div class="grid" id="modelGrid"></div>
      <div class="pager">
        <button id="prevBtn" type="button">Previous</button>
        <span id="pageLabel">Page 1</span>
        <button id="nextBtn" type="button">Next</button>
      </div>
    </main>
  </div>
</div>

<!-- Model Detail Modal -->
<div class="backdrop" id="detailBackdrop">
  <div class="modal">
    <div class="modal-head">
      <h3 id="detailTitle">Model</h3>
      <button class="close-btn" id="detailClose" type="button">&times;</button>
    </div>
    <div class="detail-body">
      <div>
        <img id="detailMainImg" class="gallery-main" src="" alt="">
        <div class="gallery-strip" id="detailStrip"></div>
      </div>
      <div class="detail-col">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
          <div class="creator-tag" id="detailAuthor"></div>
          <span id="detailPriceBadge" class="badge" style="position:static;">Free</span>
        </div>
        <div style="font-weight:700;font-size:12.5px;">Print Settings &amp; Files</div>
        <div class="files-list" id="detailFiles"></div>
        <div style="font-weight:700;font-size:12.5px;">Description</div>
        <div class="desc-box" id="detailDesc"></div>
      </div>
    </div>
    <div class="modal-foot">
      <span class="import-status" id="importStatus">Select a file or print profile to import into OrcaSlicer.</span>
      <div style="display:flex;gap:8px;align-items:center;">
        <button class="secondary-btn" id="openWebBtn" type="button">Open on Web</button>
        <button class="primary-btn" id="downloadOpenBtn" type="button">Download and Open</button>
      </div>
    </div>
  </div>
</div>

<!-- My G-code library -->
<div class="backdrop" id="libraryBackdrop">
  <div class="modal">
    <div class="modal-head">
      <h3>My G-code library</h3>
      <button class="close-btn" id="libraryClose" type="button">&times;</button>
    </div>
    <div class="lib-body">
      <div class="lib-list" id="libList"><div class="lib-empty">Loading…</div></div>
      <div class="lib-side">
        <div id="libPick" class="lib-empty">Pick a G-code on the left.</div>
        <div id="libForm" style="display:none;">
          <div class="lib-title" id="libName"></div>
          <div class="lib-meta" id="libMeta"></div>
          <label class="lib-label">Printer</label>
          <select id="libPrinter"></select>
          <div id="libCfs" style="display:none;">
            <label class="lib-label" style="display:flex;gap:6px;align-items:center;"><input type="checkbox" id="libUseCfs" checked style="width:auto;margin:0;"> 🎨 Use CFS (colour mapping)</label>
            <div id="libCfsRows"></div>
            <div class="lib-meta">Matched by material type and closest colour. Change any slot you like.</div>
          </div>
          <div class="lib-meta" id="libCfsMsg"></div>
          <button class="primary-btn" id="libPrintBtn" type="button" style="width:100%;margin-top:10px;">🖨 Print</button>
        </div>
      </div>
    </div>
    <div class="modal-foot">
      <span class="import-status" id="libStatus"></span>
      <div style="display:flex;gap:8px;align-items:center;">
        <button class="secondary-btn" id="libPrev" type="button">Previous</button>
        <span id="libPage" class="lib-meta">Page 1</span>
        <button class="secondary-btn" id="libNext" type="button">Next</button>
      </div>
    </div>
  </div>
</div>

<!-- Login Modal -->
<div class="backdrop" id="loginBackdrop">
  <div class="modal narrow">
    <div class="modal-head">
      <h3>Creality Cloud Sign In</h3>
      <button class="close-btn" id="loginClose" type="button">&times;</button>
    </div>
    <div class="login-body">
      <button class="primary-btn browser-login-btn" id="browserLoginBtn" type="button">🌐 Sign in with Google, Apple, Facebook, X or email</button>
      <div class="browser-login-note">Opens Creality's login page in your web browser. Sign in there and come back.</div>
      <div id="browserLoginWait" class="browser-login-wait" style="display:none;">
        <span>Waiting for you to sign in in your browser…</span>
        <button class="secondary-btn" id="browserLoginCancel" type="button">Cancel</button>
        <div class="browser-login-link">Browser didn't open? Copy this link into it:<input id="browserLoginUrl" type="text" readonly></div>
      </div>
      <div class="or-row"><span>or sign in here</span></div>
      <div class="field">
        <label>Email</label>
        <input id="emailInput" type="email" placeholder="you@example.com">
      </div>
      <div class="field">
        <label>Password</label>
        <input id="passwordInput" type="password" placeholder="Your Creality Cloud password">
      </div>
      <label class="agree-row">
        <input id="agreeChk" type="checkbox">
        <span>I have read and agree to <a href="https://www.crealitycloud.com/terms-of-service" target="_blank">Creality Cloud's Terms of Service &amp; Privacy Policy</a>.</span>
      </label>
      <div id="loginStatus" class="status-line"></div>
      <div class="btn-row">
        <button class="primary-btn" id="emailLoginBtn" type="button" style="flex:1;">Sign In</button>
        <button class="secondary-btn" id="logoutBtn" type="button">Sign Out</button>
      </div>
      <details style="margin-top:4px;font-size:12px;color:var(--muted);">
        <summary style="cursor:pointer;">Advanced: Sign in with UID &amp; Token instead</summary>
        <div style="display:flex;flex-direction:column;gap:8px;margin-top:8px;">
          <div class="field">
            <label>Creality UID (<code>model_user_id</code>)</label>
            <input id="uidInput" type="text" placeholder="e.g., 9876543210">
          </div>
          <div class="field">
            <label>Creality Token (<code>model_token</code>)</label>
            <input id="tokenInput" type="password" placeholder="Paste model_token">
          </div>
          <button class="secondary-btn" id="saveAuthBtn" type="button">Verify &amp; Save Token</button>
        </div>
      </details>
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

const FALLBACK_CUBE_SVG = "data:image/svg+xml;utf8," + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 90" fill="none">' +
  '<rect width="120" height="90" fill="none"/>' +
  '<path d="M60 22l24 14v28L60 78 36 64V36l24-14z" stroke="#00c853" stroke-width="2.5" stroke-linejoin="round"/>' +
  '<path d="M36 36l24 14 24-14M60 50v28" stroke="#2f3640" stroke-width="2"/>' +
  '</svg>'
);

let MODEL_TAGS = [
  {label: "Premium", keyword: "", filter: "vip"},
  {label: "Multicolor on One Plate", keyword: "multicolor"},
  {label: "Commercial", keyword: "commercial"},
  {label: "SPARK i8", keyword: "SPARK i8"},
  {label: "Easy to Print", keyword: "easy to print"},
  {label: "Christmas", keyword: "christmas"},
  {label: "Moki", keyword: "Moki"},
  {label: "Spotlight Model", keyword: "spotlight"},
  {label: "Fidget", keyword: "fidget"},
  {label: "Tech & Digital", keyword: "tech digital"}
];

let CATEGORIES = [
  {label: "All Categories", keyword: ""},
  {label: "3D Printers", keyword: "printer upgrade"},
  {label: "Art & Design", keyword: "art sculpture"},
  {label: "Toys & Games", keyword: "fidget toy"},
  {label: "Hobbies & DIY", keyword: "diy organizer"},
  {label: "Household", keyword: "household holder"},
  {label: "Fashion", keyword: "keychain wearable"},
  {label: "Education", keyword: "educational"},
  {label: "Miniatures", keyword: "miniature"},
  {label: "Medical & Health", keyword: "organizer box"},
  {label: "MakeNow", keyword: "MakeNow"}
];

let state = {
  keyword: "",
  activeCat: "All Categories",
  activeTag: "",
  trendType: 1,
  filterMode: "all",
  pageSize: 48,
  page: 1,
  models: [],
  currentModel: null,
  files: [],
  selectedFile: null,
  signedIn: false
};

function renderTags() {
  const host = document.getElementById("tagCloud");
  if (!host) return;
  host.innerHTML = "";
  MODEL_TAGS.forEach(t => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "tag-chip" + (state.activeTag === t.label ? " active" : "");
    chip.textContent = t.label;
    chip.onclick = () => {
      state.activeTag = (state.activeTag === t.label) ? "" : t.label;
      state.catId = "";
      state.page = 1;
      if (state.activeTag) {
        state.keyword = t.keyword;
        if (t.filter) {
          state.filterMode = t.filter;
        }
        document.getElementById("searchInput").value = t.keyword;
        document.getElementById("viewHeading").textContent = t.label;
      } else {
        state.keyword = "";
        state.filterMode = "all";
        document.getElementById("searchInput").value = "";
        document.getElementById("viewHeading").textContent = state.activeCat;
      }
      document.querySelectorAll(".filter-pill").forEach(x => x.classList.toggle("active", x.dataset.filter === state.filterMode));
      renderTags();
      renderCategories();
      fetchModels();
    };
    host.appendChild(chip);
  });
}

function renderCategories() {
  const host = document.getElementById("catList");
  host.innerHTML = "";
  const shown = [];
  CATEGORIES.forEach(c => {
    shown.push(c);
    const open = state.activeCat === c.label || (c.children || []).some(k => k.label === state.activeCat);
    if (open) (c.children || []).forEach(k => shown.push(Object.assign({sub: true}, k)));
  });
  shown.forEach(c => {
    const btn = document.createElement("button");
    btn.className = "cat-btn" + (state.activeCat === c.label ? " active" : "");
    if (c.sub) { btn.style.paddingLeft = "26px"; btn.style.fontSize = "12.5px"; }
    btn.textContent = c.label;
    btn.onclick = () => {
      state.activeCat = c.label;
      state.catId = c.id || "";
      state.activeTag = "";
      state.keyword = c.keyword;
      renderTags();
      state.page = 1;
      if (c.filter) {
        state.filterMode = c.filter;
        document.querySelectorAll(".filter-pill").forEach(x => x.classList.toggle("active", x.dataset.filter === state.filterMode));
      } else if (state.filterMode === "vip" && c.label !== "★ Premium / VIP") {
        state.filterMode = "all";
        document.querySelectorAll(".filter-pill").forEach(x => x.classList.toggle("active", x.dataset.filter === "all"));
      }
      document.getElementById("searchInput").value = c.keyword;
      document.getElementById("viewHeading").textContent = c.label;
      renderCategories();
      fetchModels();
    };
    host.appendChild(btn);
  });
}

function fetchModels() {
  document.getElementById("statusLine").textContent = "Loading models...";
  orca.postMessage({
    action: "search",
    keyword: state.keyword,
    page: state.page,
    pageSize: state.pageSize,
    trendType: state.trendType,
    filterMode: state.filterMode,
    account: state.account || "",
    categoryId: state.catId || ""
  });
}

// ---- My Account lists (Likes / Downloads / History from Creality Cloud) ----
const ACCOUNT_LISTS = [
  {key: "likes", label: "♥ Likes"},
  {key: "downloads", label: "⬇ Downloads"},
  {key: "history", label: "🕘 Browsing History"},
  {key: "favourites", label: "⭐ All favourites"},
];
function renderAccountLists() {
  const host = document.getElementById("acctList");
  host.innerHTML = "";
  ACCOUNT_LISTS.forEach(a => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cat-btn acct-btn" + (state.account === a.key ? " active" : "");
    btn.textContent = a.label;
    btn.onclick = () => {
      if (!state.signedIn) { document.getElementById("authBtn").click(); return; }
      state.account = a.key;
      state.activeCat = "";
      state.activeTag = "";
      state.page = 1;
      document.getElementById("viewHeading").textContent = "My " + a.label.replace(/^\S+\s/, "");
      renderAccountLists(); renderCategories(); renderTags();
      fetchModels();
    };
    host.appendChild(btn);
  });
  (state.folders || []).forEach(f => {
    const key = "folder:" + f.id;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cat-btn acct-btn" + (state.account === key ? " active" : "");
    btn.style.paddingLeft = "26px";
    btn.textContent = (f.public ? "📂 " : "🔒 ") + f.name + " (" + f.count + ")";
    btn.title = f.public ? "Public folder" : "Private folder";
    btn.onclick = () => {
      state.account = key;
      state.activeCat = ""; state.activeTag = ""; state.page = 1;
      document.getElementById("viewHeading").textContent = f.name;
      renderAccountLists(); renderCategories(); renderTags();
      fetchModels();
    };
    host.appendChild(btn);
  });
  if (state.folderError) {
    const note = document.createElement("button");
    note.type = "button"; note.className = "cat-btn acct-btn";
    note.style.cssText = "font-size:11.5px;color:var(--muted);white-space:normal;padding-left:26px;";
    note.textContent = "Folders didn't load (click to retry)";
    note.title = state.folderError;
    note.onclick = loadFolders;
    host.appendChild(note);
  }
}
function loadFolders() {
  if (state.signedIn) orca.postMessage({action: "acct_folders"});
  else { state.folders = []; state.folderError = ""; renderAccountLists(); }
}
// Any normal browsing action leaves the account list view.
document.addEventListener("click", e => {
  if (e.target.closest(".cat-btn:not(.acct-btn), .tag-chip, .pill, #searchBtn") && state.account) {
    state.account = ""; renderAccountLists();
  }
}, true);
document.getElementById("searchInput").addEventListener("keydown", e => {
  if (e.key === "Enter" && state.account) { state.account = ""; renderAccountLists(); }
}, true);

function renderModels(list) {
  const grid = document.getElementById("modelGrid");
  grid.innerHTML = "";
  if (!list || !list.length) {
    grid.innerHTML = '<div style="color:var(--muted);padding:20px;">No models found. Try another keyword.</div>';
    return;
  }
  list.forEach(m => {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `
      <div class="thumb-box">
        <img src="${escapeHtml(m.cover || FALLBACK_CUBE_SVG)}" alt="" loading="lazy" onerror="this.onerror=null;this.src=FALLBACK_CUBE_SVG;">
        <span class="badge ${escapeHtml(m.priceKind || 'free')}" data-badge-id="${escapeHtml(m.id)}">${escapeHtml(m.priceLabel || 'Free')}</span>
      </div>
      <div class="card-body">
        <div class="card-title" title="${escapeHtml(m.title)}">${escapeHtml(m.title)}</div>
        <div class="card-meta">
          <span>${escapeHtml(m.author)}</span>
          <span>&#11015; ${m.downloads} &nbsp;&#9829; ${m.likes}</span>
        </div>
      </div>`;
    card.onclick = () => openModelDetail(m);
    grid.appendChild(card);
  });
}

function openModelDetail(m) {
  state.currentModel = m;
  state.files = [];
  state.selectedFile = null;
  document.getElementById("detailTitle").textContent = m.title;
  document.getElementById("detailAuthor").textContent = "By " + m.author;
  const dpb = document.getElementById("detailPriceBadge");
  if (dpb) {
    dpb.textContent = m.priceLabel || "Free";
    dpb.className = "badge " + (m.priceKind || "free");
  }
  document.getElementById("detailDesc").textContent = m.description || "No description provided.";
  document.getElementById("importStatus").textContent = "Loading available print profiles and files...";
  document.getElementById("detailFiles").innerHTML = "";

  const mainImg = document.getElementById("detailMainImg");
  mainImg.onerror = () => { mainImg.onerror = null; mainImg.src = FALLBACK_CUBE_SVG; };
  mainImg.src = m.cover || FALLBACK_CUBE_SVG;
  document.getElementById("importStatus").style.color = "var(--muted)";
  const strip = document.getElementById("detailStrip");
  strip.innerHTML = "";
  (m.covers || []).forEach((u, idx) => {
    const url = typeof u === "string" ? u : (u.url || "");
    if (!url) return;
    const im = document.createElement("img");
    im.src = url;
    if (idx === 0) im.classList.add("active");
    im.onclick = () => {
      mainImg.src = url;
      strip.querySelectorAll("img").forEach(x => x.classList.remove("active"));
      im.classList.add("active");
    };
    strip.appendChild(im);
  });

  document.getElementById("detailBackdrop").classList.add("open");
  orca.postMessage({action: "detail", modelId: m.id});
}

function renderFiles(files) {
  const host = document.getElementById("detailFiles");
  host.innerHTML = "";
  state.files = files || [];
  if (!state.files.length) {
    host.innerHTML = '<div style="color:var(--muted);font-size:12px;">No downloadable 3MF/STL files returned for this model.</div>';
    document.getElementById("importStatus").textContent = "No downloadable files found.";
    return;
  }
  state.selectedFile = state.files[0];
  const fallbackCover = (state.currentModel && state.currentModel.cover) ? state.currentModel.cover : "";
  state.files.forEach((f, idx) => {
    const row = document.createElement("div");
    row.className = "file-opt" + (idx === 0 ? " active" : "");
    const thumbSrc = f.thumb || fallbackCover || FALLBACK_CUBE_SVG;
    row.innerHTML = `
      <img class="file-thumb" src="${escapeHtml(thumbSrc)}" alt="" onerror="this.onerror=null;this.src=FALLBACK_CUBE_SVG;">
      <div style="min-width:0;flex:1;">
        <div class="file-opt-title" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(f.name)}</div>
        <div class="file-opt-meta">${escapeHtml(f.meta)}</div>
      </div>`;
    row.onclick = () => {
      state.selectedFile = f;
      host.querySelectorAll(".file-opt").forEach(x => x.classList.remove("active"));
      row.classList.add("active");
      if (f.thumb) {
        document.getElementById("detailMainImg").src = f.thumb;
      }
    };
    host.appendChild(row);
  });
  const mainImg = document.getElementById("detailMainImg");
  if ((!mainImg.getAttribute("src") || mainImg.getAttribute("src") === FALLBACK_CUBE_SVG) && state.files[0].thumb) {
    mainImg.src = state.files[0].thumb;
  }
  document.getElementById("importStatus").textContent = "Ready to download and import into OrcaSlicer.";
  document.getElementById("importStatus").style.color = "var(--muted)";
}

function escapeHtml(s) {
  return String(s || "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

// Event Wiring
document.getElementById("searchBtn").onclick = () => {
  state.keyword = document.getElementById("searchInput").value.trim();
  state.activeCat = state.keyword ? "Search Results" : "All Categories";
  state.page = 1;
  document.getElementById("viewHeading").textContent = state.keyword ? `Search: "${state.keyword}"` : "All Categories";
  renderCategories();
  fetchModels();
};
document.getElementById("searchInput").onkeydown = e => { if (e.key === "Enter") document.getElementById("searchBtn").click(); };

document.querySelectorAll(".trend-pill").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll(".trend-pill").forEach(x => x.classList.remove("active"));
    btn.classList.add("active");
    state.trendType = Number(btn.dataset.trend);
    state.page = 1;
    fetchModels();
  };
});
document.querySelectorAll(".filter-pill").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll(".filter-pill").forEach(x => x.classList.remove("active"));
    btn.classList.add("active");
    state.filterMode = btn.dataset.filter;
    state.page = 1;
    fetchModels();
  };
});

document.getElementById("prevBtn").onclick = () => { if (state.page > 1) { state.page--; fetchModels(); } };
document.getElementById("nextBtn").onclick = () => { state.page++; fetchModels(); };

document.getElementById("detailClose").onclick = () => document.getElementById("detailBackdrop").classList.remove("open");
document.getElementById("openWebBtn").onclick = () => {
  if (state.currentModel && state.currentModel.webUrl) {
    orca.postMessage({action: "open_url", url: state.currentModel.webUrl});
  }
};
document.getElementById("authBtn").onclick = () => document.getElementById("loginBackdrop").classList.add("open");
document.getElementById("loginClose").onclick = () => document.getElementById("loginBackdrop").classList.remove("open");
document.getElementById("browserLoginBtn").onclick = () => {
  if (!document.getElementById("agreeChk").checked) {
    document.getElementById("loginStatus").textContent = "Please tick the Creality Cloud Terms & Privacy agreement first.";
    document.getElementById("loginStatus").style.color = "var(--danger)";
    return;
  }
  document.getElementById("browserLoginBtn").disabled = true;
  document.getElementById("loginStatus").textContent = "Opening Creality's login page in your browser...";
  document.getElementById("loginStatus").style.color = "var(--muted)";
  orca.postMessage({action: "browser_login"});
};
document.getElementById("browserLoginCancel").onclick = () => orca.postMessage({action: "cancel_browser_login"});
document.getElementById("browserLoginUrl").onclick = e => e.target.select();

document.getElementById("emailLoginBtn").onclick = () => {
  if (!document.getElementById("agreeChk").checked) {
    document.getElementById("loginStatus").textContent = "Please tick the Creality Cloud Terms & Privacy agreement first.";
    document.getElementById("loginStatus").style.color = "var(--danger)";
    return;
  }
  const email = document.getElementById("emailInput").value.trim();
  const password = document.getElementById("passwordInput").value;
  if (!email || !password) {
    document.getElementById("loginStatus").textContent = "Enter both your email and password.";
    document.getElementById("loginStatus").style.color = "var(--danger)";
    return;
  }
  document.getElementById("emailLoginBtn").disabled = true;
  document.getElementById("loginStatus").textContent = "Signing in to Creality Cloud...";
  document.getElementById("loginStatus").style.color = "var(--muted)";
  orca.postMessage({action: "email_login", email, password});
};

document.getElementById("saveAuthBtn").onclick = () => {
  if (!document.getElementById("agreeChk").checked) {
    document.getElementById("loginStatus").textContent = "Please tick the Creality Cloud Terms & Privacy agreement first.";
    document.getElementById("loginStatus").style.color = "var(--danger)";
    return;
  }
  const uid = document.getElementById("uidInput").value.trim();
  const token = document.getElementById("tokenInput").value.trim();
  document.getElementById("loginStatus").textContent = "Verifying with Creality Cloud...";
  document.getElementById("loginStatus").style.color = "var(--muted)";
  orca.postMessage({action: "save_auth", uid, token});
};

document.getElementById("logoutBtn").onclick = () => {
  document.getElementById("uidInput").value = "";
  document.getElementById("tokenInput").value = "";
  orca.postMessage({action: "logout"});
};

document.getElementById("downloadOpenBtn").onclick = () => {
  if (!state.signedIn) {
    document.getElementById("loginBackdrop").classList.add("open");
    document.getElementById("loginStatus").textContent = "Sign in to Creality Cloud to download models.";
    return;
  }
  if (!state.selectedFile) {
    document.getElementById("importStatus").textContent = "Select a file or print profile first.";
    return;
  }
  document.getElementById("downloadOpenBtn").disabled = true;
  document.getElementById("importStatus").textContent = "Downloading and importing into OrcaSlicer...";
  orca.postMessage({
    action: "download_import",
    modelId: state.currentModel.id,
    isPaid: state.currentModel.priceKind === "paid",
    file: state.selectedFile
  });
};

function renderAuthButton(signedIn, nickname, avatar) {
  const authBtn = document.getElementById("authBtn");
  authBtn.classList.toggle("signed-in", !!signedIn);
  if (!signedIn) {
    authBtn.textContent = "Sign In";
    return;
  }
  const label = escapeHtml(nickname || "Signed In");
  if (avatar) {
    authBtn.innerHTML = `<img class="auth-avatar" src="${escapeHtml(avatar)}" alt=""><span>${label}</span>`;
  } else {
    const initial = escapeHtml((nickname || "C").charAt(0).toUpperCase());
    authBtn.innerHTML = `<span class="auth-avatar">${initial}</span><span>${label}</span>`;
  }
}

// ---- My G-code library ----
let lib = {page: 1, count: 0, items: [], printers: [], sel: null, cfs: {available: false, slots: [], filaments: []}};
const $l = id => document.getElementById(id);
function fmtTime(s){ s=Number(s)||0; const h=Math.floor(s/3600), m=Math.round((s%3600)/60); return s ? (h? h+"h ":"")+m+"m" : ""; }
function openLibrary(){ $l("libraryBackdrop").classList.add("open"); loadLibrary(1); }
function loadLibrary(page){ lib.page=page; $l("libList").innerHTML='<div class="lib-empty">Loading…</div>'; $l("libStatus").textContent=""; orca.postMessage({action:"library", page}); }
function libMetaText(it){ return [fmtTime(it.printTime), it.weight? it.weight.toFixed(1)+" g":"", it.material].filter(Boolean).join(" · "); }
function renderLibrary(msg){
  lib.items=msg.items||[]; lib.count=msg.count||0; lib.page=msg.page||1;
  if (msg.printers) lib.printers=msg.printers;
  $l("libPage").textContent="Page "+lib.page+" of "+Math.max(1,Math.ceil(lib.count/20));
  $l("libPrev").disabled=lib.page<=1; $l("libNext").disabled=lib.page*20>=lib.count;
  const box=$l("libList"); box.innerHTML="";
  if(!lib.items.length){ box.innerHTML='<div class="lib-empty">No G-code in your Creality Cloud library yet.</div>'; return; }
  lib.items.forEach(it=>{
    const row=document.createElement("div"); row.className="lib-row";
    row.innerHTML=(it.thumb?`<img src="${escapeHtml(it.thumb)}" alt="">`:'<div class="noimg"></div>')
      +`<div><div class="t">${escapeHtml(it.name)}${it.multiColor?'<span class="lib-tag">multi-colour</span>':''}</div><div class="lib-meta">${escapeHtml(libMetaText(it))}</div></div>`;
    row.onclick=()=>{ document.querySelectorAll(".lib-row.sel").forEach(r=>r.classList.remove("sel")); row.classList.add("sel"); pickGcode(it); };
    box.appendChild(row);
  });
}
function pickGcode(it){
  lib.sel=it; $l("libPick").style.display="none"; $l("libForm").style.display="";
  $l("libName").textContent=it.name; $l("libMeta").textContent=libMetaText(it);
  const sel=$l("libPrinter"); const keep=sel.value; sel.innerHTML="";
  lib.printers.forEach(p=>{ const o=document.createElement("option"); o.value=p.deviceName; o.textContent=p.name+(p.model?" ("+p.model+")":"")+(p.online?"":" · offline"); sel.appendChild(o); });
  if(keep && lib.printers.some(p=>p.deviceName===keep)) sel.value=keep;
  requestLibCfs();
}
function requestLibCfs(){
  lib.cfs={available:false,slots:[],filaments:[]}; $l("libCfs").style.display="none"; $l("libCfsMsg").textContent="";
  const p=lib.printers.find(x=>x.deviceName===$l("libPrinter").value);
  if(!lib.sel||!p||!p.multicolor) return;
  $l("libCfsMsg").textContent="Checking the printer's CFS…";
  orca.postMessage({action:"library_cfs", device:p.deviceName, gcodeId:lib.sel.id, link:lib.sel.link});
}
function renderLibCfs(msg){
  if(!lib.sel||msg.gcodeId!==lib.sel.id||msg.device!==$l("libPrinter").value) return;
  lib.cfs={available:!!msg.available, slots:msg.slots||[], filaments:msg.filaments||[]};
  $l("libCfsMsg").textContent=msg.available?"":(msg.reason||"");
  $l("libCfs").style.display=msg.available?"":"none";
  const rows=$l("libCfsRows"); rows.innerHTML="";
  lib.cfs.filaments.forEach(f=>{
    const row=document.createElement("div"); row.style.cssText="display:flex;align-items:center;gap:6px;margin:3px 0;";
    row.innerHTML=`<span class="sw" style="background:${escapeHtml(f.color||'#888')}"></span><span style="flex:0 0 92px;font-size:12px;">Filament ${f.index+1} <span class="lib-meta">${escapeHtml(f.type)}</span></span><span class="lib-meta">→</span><span class="sw" data-slotsw></span>`;
    const sel=document.createElement("select"); sel.dataset.index=f.index; sel.style.flex="1";
    lib.cfs.slots.forEach(s=>{ const o=document.createElement("option"); o.value=s.slot; o.textContent=s.name==="External spool"?`External spool · ${s.type}`:`${s.slot} · ${s.type} · ${s.name||s.color}`; if(s.slot===(msg.picks||{})[String(f.index)]) o.selected=true; sel.appendChild(o); });
    const paint=()=>{ const s=lib.cfs.slots.find(x=>x.slot===sel.value); row.querySelector("[data-slotsw]").style.background=s?s.color:"#888"; };
    sel.onchange=paint; row.appendChild(sel); rows.appendChild(row); paint();
  });
}
function libCfsMap(){
  if(!lib.cfs.available) return [];
  return Array.from(document.querySelectorAll("#libCfsRows select")).map(sel=>{
    const s=lib.cfs.slots.find(x=>x.slot===sel.value)||{}; const f=lib.cfs.filaments.find(x=>String(x.index)===sel.dataset.index)||{};
    return {index:Number(sel.dataset.index), slot:s.slot||"", cId:s.cId||"", type:f.type||s.type||"", color:f.color||s.color||""};
  });
}
$l("libraryBtn").onclick=openLibrary;
$l("libraryClose").onclick=()=>$l("libraryBackdrop").classList.remove("open");
$l("libPrev").onclick=()=>loadLibrary(Math.max(1,lib.page-1));
$l("libNext").onclick=()=>loadLibrary(lib.page+1);
$l("libPrinter").onchange=requestLibCfs;
$l("libPrintBtn").onclick=()=>{
  if(!lib.sel) return;
  const dev=$l("libPrinter").value; if(!dev){ $l("libStatus").textContent="Pick a printer first."; return; }
  $l("libPrintBtn").disabled=true; $l("libStatus").style.color=""; $l("libStatus").textContent="Sending to the printer…";
  orca.postMessage({action:"library_print", device:dev, gcodeId:lib.sel.id, name:lib.sel.name,
                    use_cfs: lib.cfs.available && $l("libUseCfs").checked, cfs_map: libCfsMap()});
};

orca.onMessage(msg => {
  if (rlI18nMessage(msg)) return;
  if (msg.type === "taxonomy") { applyTaxonomy(msg); return; }
  if (msg.type === "acct_folders") { state.folders = msg.folders || []; state.folderError = msg.error || ""; renderAccountLists(); return; }
  if (msg.type === "library") { renderLibrary(msg); return; }
  if (msg.type === "library_cfs") { renderLibCfs(msg); return; }
  if (msg.type === "library_printed") { $l("libPrintBtn").disabled=false; $l("libStatus").textContent=msg.message; $l("libStatus").style.color=msg.ok?"var(--cb-ok)":"var(--cb-warn)"; return; }
  if (msg.type === "library_error") { $l("libPrintBtn").disabled=false; $l("libStatus").textContent=msg.error; $l("libStatus").style.color="var(--cb-err)";
    if (!lib.items.length) $l("libList").innerHTML='<div class="lib-empty">'+escapeHtml(msg.error)+'</div>'; return; }
  if (msg.type === "init") {
    state.signedIn = !!msg.signedIn;
    renderAuthButton(state.signedIn, msg.nickname, msg.avatar);
    if (msg.uid) document.getElementById("uidInput").value = msg.uid;
    fetchModels();
    loadFolders();
  } else if (msg.type === "search_result") {
    if (msg.error) {
      document.getElementById("statusLine").textContent = msg.error;
    } else {
      state.models = msg.models || [];
      renderModels(state.models);
      document.getElementById("pageLabel").textContent = "Page " + state.page;
      document.getElementById("prevBtn").disabled = state.page <= 1;
      document.getElementById("statusLine").textContent = `Showing ${state.models.length} models`;
    }
  } else if (msg.type === "detail_result") {
    if (msg.priceLabel && msg.priceLabel !== "Paid" && msg.priceLabel !== "Free") {
      const dpb = document.getElementById("detailPriceBadge");
      if (dpb) {
        dpb.textContent = msg.priceLabel;
        dpb.className = "badge " + (msg.priceKind || "paid");
      }
      if (state.currentModel && state.currentModel.id === msg.modelId) {
        state.currentModel.priceLabel = msg.priceLabel;
      }
      const cardBadge = document.querySelector(`[data-badge-id="${CSS.escape(msg.modelId || '')}"]`);
      if (cardBadge) {
        cardBadge.textContent = msg.priceLabel;
      }
    }
    if (msg.description) {
      document.getElementById("detailDesc").textContent = msg.description;
    }
    if (msg.covers && msg.covers.length) {
      const mainImg = document.getElementById("detailMainImg");
      if (!state.currentModel.cover) {
        mainImg.src = msg.covers[0];
      }
      const strip = document.getElementById("detailStrip");
      if (!strip.children.length) {
        msg.covers.forEach((url, idx) => {
          const im = document.createElement("img");
          im.src = url;
          im.onerror = () => { im.style.display = "none"; };
          if (idx === 0) im.classList.add("active");
          im.onclick = () => {
            mainImg.src = url;
            strip.querySelectorAll("img").forEach(x => x.classList.remove("active"));
            im.classList.add("active");
          };
          strip.appendChild(im);
        });
      }
    }
    if (msg.error) {
      document.getElementById("importStatus").textContent = msg.error;
    } else {
      renderFiles(msg.files || []);
    }
  } else if (msg.type === "browser_login_started") {
    document.getElementById("browserLoginUrl").value = msg.url || "";
    document.getElementById("browserLoginWait").style.display = "flex";
    const st = document.getElementById("loginStatus");
    st.textContent = msg.opened
      ? "Your browser opened Creality's login page. Sign in there, then come back here."
      : "Couldn't open your browser automatically. Copy the link below into it.";
    st.style.color = "var(--muted)";
  } else if (msg.type === "auth_result") {
    const eb = document.getElementById("emailLoginBtn"); if (eb) eb.disabled = false;
    if (!msg.silent) {
      document.getElementById("browserLoginBtn").disabled = false;
      document.getElementById("browserLoginWait").style.display = "none";
    }
    state.signedIn = !!msg.signedIn;
    renderAuthButton(state.signedIn, msg.nickname, msg.avatar);
    loadFolders();
    if (msg.silent) return;
    const st = document.getElementById("loginStatus");
    st.textContent = msg.message || (state.signedIn ? "Signed in!" : "Signed out.");
    st.style.color = msg.error ? "var(--danger)" : "var(--accent)";
    if (state.signedIn && !msg.error) {
      const sl = document.getElementById("statusLine");
      if (sl) { sl.textContent = "Signed in to Creality Cloud!"; sl.style.color = "var(--accent)"; }
      setTimeout(() => document.getElementById("loginBackdrop").classList.remove("open"), 1100);
    }
  } else if (msg.type === "import_result") {
    document.getElementById("downloadOpenBtn").disabled = false;
    document.getElementById("importStatus").textContent = msg.error || msg.message || "Done.";
    document.getElementById("importStatus").style.color = msg.error ? "var(--danger)" : "var(--accent)";
  }
});

document.getElementById("pageSizeSelect").onchange = e => {
  state.pageSize = Number(e.target.value) || 48;
  state.page = 1;
  fetchModels();
};

// Live tag and category lists from Creality Cloud (the built-in lists above stay as the fallback).
// Holiday tags linger in Creality's hot list long after the day; only show them in their months.
const SEASONS = {halloween: [9, 10], christmas: [11, 12], xmas: [11, 12], easter: [3, 4],
                 valentine: [1, 2], "mother's day": [4, 5], "father's day": [8, 9], thanksgiving: [10, 11]};
function outOfSeason(tag) {
  const m = new Date().getMonth() + 1;
  return Object.entries(SEASONS).some(([k, months]) => tag.includes(k) && !months.includes(m));
}
function applyTaxonomy(msg) {
  if (msg.categories && msg.categories.length) {
    CATEGORIES = [{label: "All Categories", keyword: ""}].concat(msg.categories.map(c => ({
      label: c.name, keyword: "", id: String(c.id),
      children: (c.children || []).map(k => ({label: k.name, keyword: "", id: String(k.id)}))
    })));
    renderCategories();
  }
  if (msg.tags && msg.tags.length) {
    // Creality's hot list has noise (internal "selected newest models 2507" lists, "help", "free",
    // last season's tags), so keep the hand-picked tags and add only clean live ones after them.
    const base = MODEL_TAGS.filter(t => !t.live);
    const seen = new Set(base.flatMap(t => [t.label.toLowerCase(), String(t.keyword).toLowerCase()]));
    const live = [];
    msg.tags.forEach(t => {
      const k = String(t.name || "").trim();
      const low = k.toLowerCase();
      if (!k || k.length > 22 || /\d/.test(k) || ["help", "free", "3d printing", "3d print"].includes(low) || seen.has(low) || outOfSeason(low)) return;
      seen.add(low);
      live.push({label: k.replace(/\b\w/g, ch => ch.toUpperCase()), keyword: k, live: true});
    });
    MODEL_TAGS = base.concat(live.slice(0, 6));
    renderTags();
  }
}

renderTags();
renderCategories();
renderAccountLists();
orca.postMessage({action: "taxonomy"});
orca.postMessage({action: "ready"});
</script>
<script>
// ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
// The button in <span id="rlMoreBox">. The page sends only a plugin id; the plugin's Python opens its page.
(function () {
    const LIST = [
        ["56485060-8704-482c-bc19-b7a6ab3368df", "Cloud Uploader for Creality", "Send sliced G-code to Creality Cloud and start the print.", "Envie o G-code fatiado para a Creality Cloud e inicie a impressão."],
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
</body>
</html>
"""


# ------------------------------------------------------------------
# OrcaSlicer Plugin Capability
# ------------------------------------------------------------------

if orca is not None:
    class CrealityCloudBrowserPage(orca.pages.PagesPluginCapabilityBase):
        def get_name(self):
            return "Model Browser for Creality Cloud"

        def get_icon(self):
            try:
                icon = Path(orca.host.plugin.storage()) / "creality_cloud_browser_v1.svg"
                if not icon.exists() or icon.read_bytes() != TAB_ICON_SVG.encode("utf-8"):
                    icon.write_bytes(TAB_ICON_SVG.encode("utf-8"))
                return str(icon)
            except OSError:
                return "menu_obj_cube"

        def has_config_ui(self):
            return False

        def get_ui(self):
            return i18n_page(PAGE_HTML.replace("__VERSION__", VERSION))

        def _read_cfg(self) -> dict:
            try:
                cfg = json.loads(self.get_config() or "{}")
                return cfg if isinstance(cfg, dict) else {}
            except Exception:
                return {}

        def _write_cfg(self, cfg: dict) -> None:
            self.save_config(json.dumps(cfg))

        def on_message(self, data):
            if not isinstance(data, dict):
                return
            if more_plugins_on_message(data):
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
                nick = str(cfg.get("CXY_NICKNAME") or "")
                avatar = str(cfg.get("CXY_AVATAR") or "")
                self.post_message({
                    "type": "init",
                    "signedIn": bool(uid and token),
                    "uid": uid,
                    "nickname": nick,
                    "avatar": avatar,
                })
                if uid and token and (not nick or not avatar):
                    def _bg_profile():
                        n, a = fetch_cxy_user_profile(uid, token, duid)
                        if n or a:
                            c2 = self._read_cfg()
                            if n:
                                c2["CXY_NICKNAME"] = n
                            if a:
                                c2["CXY_AVATAR"] = a
                            self._write_cfg(c2)
                            self.post_message({
                                "type": "auth_result",
                                "signedIn": True,
                                "nickname": n,
                                "avatar": a,
                                "silent": True,
                            })
                    threading.Thread(target=_bg_profile, daemon=True).start()

            elif action == "browser_login":
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self.post_message({"type": "auth_result", "signedIn": False, "error": True,
                                       "message": f"Network permission declined: {exc}"})
                    return
                old = getattr(self, "_browser_login", None)
                if old is not None:
                    old.cancel()

                def _fail(message):
                    self.post_message({"type": "auth_result", "signedIn": False, "error": True, "message": message})

                def _got_code(code, redirect_uri):
                    try:
                        new_uid, new_token = exchange_browser_code(code, redirect_uri)
                        nick, avatar = fetch_cxy_user_profile(new_uid, new_token, duid)
                        c2 = self._read_cfg()
                        c2["CXY_UID"] = new_uid
                        c2["CXY_TOKEN"] = new_token
                        if nick:
                            c2["CXY_NICKNAME"] = nick
                        if avatar:
                            c2["CXY_AVATAR"] = avatar
                        self._write_cfg(c2)
                        self.post_message({
                            "type": "auth_result",
                            "signedIn": True,
                            "nickname": nick,
                            "avatar": avatar,
                            "message": f"Signed in as {nick}!" if nick else "Signed in to Creality Cloud!",
                        })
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
                self.post_message({"type": "auth_result", "signedIn": bool(uid and token),
                                   "nickname": cfg.get("CXY_NICKNAME"), "avatar": cfg.get("CXY_AVATAR"),
                                   "message": "Browser sign-in cancelled."})

            elif action == "open_url":
                target_url = str(data.get("url") or "").strip()
                if target_url.startswith("https://www.crealitycloud.com"):
                    webbrowser.open_new_tab(target_url)

            elif action == "email_login":
                email = str(data.get("email") or "").strip()
                password = str(data.get("password") or "")
                if not email or not password:
                    self.post_message({
                        "type": "auth_result",
                        "signedIn": False,
                        "error": True,
                        "message": "Enter both email and password.",
                    })
                    return
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self.post_message({
                        "type": "auth_result",
                        "signedIn": False,
                        "error": True,
                        "message": f"Network permission declined: {exc}",
                    })
                    return

                def _do_login():
                    try:
                        new_uid, new_token = creality_email_login(email, password, duid)
                        nick, avatar = fetch_cxy_user_profile(new_uid, new_token, duid)
                        cfg["CXY_UID"] = new_uid
                        cfg["CXY_TOKEN"] = new_token
                        if nick:
                            cfg["CXY_NICKNAME"] = nick
                        if avatar:
                            cfg["CXY_AVATAR"] = avatar
                        self._write_cfg(cfg)
                        self.post_message({
                            "type": "auth_result",
                            "signedIn": True,
                            "nickname": nick,
                            "avatar": avatar,
                            "message": f"Signed in as {nick}!" if nick else "Signed in to Creality Cloud!",
                        })
                    except Exception as exc:
                        self.post_message({
                            "type": "auth_result",
                            "signedIn": False,
                            "error": True,
                            "message": f"Sign in failed: {exc}",
                        })

                threading.Thread(target=_do_login, daemon=True).start()

            elif action == "logout":
                cfg.pop("CXY_UID", None)
                cfg.pop("CXY_TOKEN", None)
                cfg.pop("CXY_NICKNAME", None)
                cfg.pop("CXY_AVATAR", None)
                self._write_cfg(cfg)
                self.post_message({"type": "auth_result", "signedIn": False, "message": "Signed out."})

            elif action == "save_auth":
                new_uid = str(data.get("uid") or "").strip()
                new_token = str(data.get("token") or "").strip()
                if not new_uid or not new_token:
                    self.post_message({
                        "type": "auth_result",
                        "signedIn": False,
                        "error": True,
                        "message": "Enter both Creality UID and Token.",
                    })
                    return
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self.post_message({
                        "type": "auth_result",
                        "signedIn": False,
                        "error": True,
                        "message": f"Network permission declined: {exc}",
                    })
                    return

                def _verify():
                    try:
                        cxy_post_json("/api/cxy/v2/common/getOssInfo", {}, new_uid, new_token, duid)
                        cfg["CXY_UID"] = new_uid
                        cfg["CXY_TOKEN"] = new_token
                        self._write_cfg(cfg)
                        self.post_message({
                            "type": "auth_result",
                            "signedIn": True,
                            "message": "Signed in & verified!",
                        })
                    except Exception as exc:
                        self.post_message({
                            "type": "auth_result",
                            "signedIn": False,
                            "error": True,
                            "message": f"Auth check failed: {exc}",
                        })

                threading.Thread(target=_verify, daemon=True).start()

            elif action == "search":
                keyword = str(data.get("keyword") or "")
                page = int(data.get("page") or 1)
                page_size = max(12, min(96, int(data.get("pageSize") or 48)))
                trend_type = int(data.get("trendType") or 1)
                filter_mode = str(data.get("filterMode") or "all")
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self.post_message({"type": "search_result", "error": f"Network permission declined: {exc}"})
                    return

                account = str(data.get("account") or "")
                category_id = str(data.get("categoryId") or "")

                def _search():
                    try:
                        raw_list = []
                        if account:
                            if not (uid and token):
                                self.post_message({"type": "search_result", "error": "Sign in to see your Creality Cloud lists."})
                                return
                            if account.startswith("folder:"):
                                res = cxy_post_json("/api/cxy/v3/collection/listCollFolderModel",
                                                    {"folderId": account[7:], "page": page, "pageSize": page_size,
                                                     "keyword": ""}, uid, token, duid)
                            else:
                                path = ACCOUNT_LIST_PATHS.get(account)
                                if not path:
                                    self.post_message({"type": "search_result", "error": "Unknown list."})
                                    return
                                res = cxy_post_json(path, {"page": page, "pageSize": page_size}, uid, token, duid)
                            r = res.get("result") or {}
                            raw_list = r.get("list") or []
                            models = [normalize_model_item(it) for it in raw_list if isinstance(it, dict)]
                            self.post_message({"type": "search_result", "models": models})
                            return
                        if category_id and not keyword.strip():
                            # Browse a real category, the way crealitycloud.com's category pages do.
                            cat_payload = {
                                "page": page, "pageSize": page_size, "categoryIds": [category_id],
                                "filterType": 10, "printers": [], "promoType": 0,
                                "isVip": 1 if filter_mode == "vip" else 0,
                                "trendType": 2 if trend_type == 1 else 1, "multiMark": 0,
                                "isPay": {"free": 2, "paid": 1}.get(filter_mode, 0), "hasCfgFile": 0,
                            }
                            res = cxy_post_json("/api/cxy/v3/model/listTrend", cat_payload, uid, token, duid)
                            raw_list = (res.get("result") or {}).get("list") or []
                            models = [normalize_model_item(it) for it in raw_list if isinstance(it, dict)]
                            self.post_message({"type": "search_result", "models": models})
                            return
                        # Use Creality Cloud's dedicated listTrend endpoint for Premium/VIP browsing or All Categories
                        if not keyword.strip() and filter_mode in ("vip", "all"):
                            try:
                                trend_payload = {
                                    "page": page,
                                    "pageSize": page_size,
                                    "trendType": 2 if trend_type == 1 else 1,
                                    "filterType": 10,
                                    "hasCfgFile": 0,
                                    "printers": [],
                                    "isPrintAlwaysSuccess": 0,
                                    "isPickModel": 0,
                                    "isVip": 1 if filter_mode == "vip" else 0,
                                    "isCommercial": 0,
                                }
                                res = cxy_post_json("/api/cxy/v3/model/listTrend", trend_payload, uid, token, duid)
                                result_obj = res.get("result") or {}
                                raw_list = (
                                    result_obj.get("list")
                                    or result_obj.get("records")
                                    or result_obj.get("items")
                                    or []
                                )
                            except Exception:
                                raw_list = []

                        if not raw_list:
                            if filter_mode == "free":
                                is_pay, is_vip = 2, 0
                            elif filter_mode == "vip":
                                is_pay, is_vip = 0, 1
                            elif filter_mode == "paid":
                                is_pay, is_vip = 1, 0
                            else:
                                is_pay, is_vip = 0, 0

                            payload = {
                                "keyword": keyword.strip() or "3d print",
                                "page": page,
                                "pageSize": page_size,
                                "isPay": is_pay,
                                "isVip": is_vip,
                                "multiMark": 0,
                                "promoType": 0,
                                "trendType": trend_type,
                            }
                            res = cxy_post_json("/api/cxy/smart_search/v1/model", payload, uid, token, duid)
                            result_obj = res.get("result") or {}
                            raw_list = (
                                result_obj.get("list")
                                or result_obj.get("records")
                                or result_obj.get("items")
                                or []
                            )

                        models = [normalize_model_item(it) for it in raw_list if isinstance(it, dict)]
                        self.post_message({"type": "search_result", "models": models})
                    except Exception as exc:
                        self.post_message({"type": "search_result", "error": str(exc)})

                threading.Thread(target=_search, daemon=True).start()

            elif action == "detail":
                model_id = str(data.get("modelId") or "")
                if not model_id:
                    return
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self.post_message({"type": "detail_result", "error": f"Network permission declined: {exc}"})
                    return

                def _detail():
                    try:
                        files = []
                        seen_ids = set()
                        desc_text = ""
                        detail_covers = []
                        detail_price_label = ""
                        detail_price_kind = ""

                        try:
                            gd = cxy_post_json(
                                "/api/cxy/v3/model/modelGroupDetail",
                                {"id": model_id},
                                uid, token, duid,
                            )
                            g_res = gd.get("result") or {}
                            g_info = g_res.get("modelGroup") or g_res.get("info") or g_res
                            if isinstance(g_info, dict):
                                desc_text = str(g_info.get("description") or g_info.get("desc") or "").strip()
                                norm_detail = normalize_model_item(g_info)
                                detail_price_label = norm_detail.get("priceLabel") or ""
                                detail_price_kind = norm_detail.get("priceKind") or ""
                                for lk in ("covers", "images", "pics", "coverList"):
                                    arr = g_info.get(lk)
                                    if isinstance(arr, list):
                                        for c_it in arr:
                                            cu = _clean_img_url(c_it)
                                            if cu and cu not in detail_covers:
                                                detail_covers.append(cu)
                        except Exception:
                            pass

                        # 1. Fetch 3MF print profiles via 3mfList
                        try:
                            r_3mf = cxy_post_json(
                                "/api/cxy/v3/model/3mfList",
                                {"page": 1, "pageSize": 50, "modelGroupId": model_id, "filterType": 11},
                                uid, token, duid,
                            )
                            for entry in (r_3mf.get("result") or {}).get("list") or []:
                                if isinstance(entry, dict):
                                    nf = normalize_file_entry(entry, kind="profile")
                                    if nf["id"] not in seen_ids:
                                        seen_ids.add(nf["id"])
                                        files.append(nf)
                        except Exception:
                            pass

                        # 2. Fetch model files via fileListPage
                        try:
                            r1 = cxy_post_json(
                                "/api/cxy/v3/model/fileListPage",
                                {"modelId": model_id, "page": 1, "pageSize": 100},
                                uid, token, duid,
                            )
                            for entry in (r1.get("result") or {}).get("list") or []:
                                if isinstance(entry, dict):
                                    low_n = str(entry.get("fileName") or entry.get("name") or "").lower()
                                    k = "profile" if ".3mf" in low_n else "file"
                                    nf = normalize_file_entry(entry, kind=k)
                                    if nf["id"] not in seen_ids:
                                        seen_ids.add(nf["id"])
                                        files.append(nf)
                        except Exception:
                            pass

                        # 3. Fetch additional files via fileOtherListPage
                        try:
                            r2 = cxy_post_json(
                                "/api/cxy/v3/model/fileOtherListPage",
                                {"modelId": model_id, "page": 1, "pageSize": 50},
                                uid, token, duid,
                            )
                            for entry in (r2.get("result") or {}).get("list") or []:
                                if isinstance(entry, dict):
                                    nf = normalize_file_entry(entry, kind="file")
                                    if nf["id"] not in seen_ids:
                                        seen_ids.add(nf["id"])
                                        files.append(nf)
                        except Exception:
                            pass

                        # Filter out non-importable README / text / image files
                        bad_exts = (".txt", ".md", ".pdf", ".doc", ".docx", ".jpg", ".jpeg", ".png", ".gif", ".webp")
                        clean_files = [
                            f for f in files
                            if not f["name"].lower().startswith("readme")
                            and not any(f["name"].lower().endswith(be) for be in bad_exts)
                        ] or files
                        self.post_message({
                            "type": "detail_result",
                            "modelId": model_id,
                            "files": clean_files,
                            "description": desc_text,
                            "covers": detail_covers,
                            "priceLabel": detail_price_label,
                            "priceKind": detail_price_kind,
                        })
                    except Exception as exc:
                        self.post_message({"type": "detail_result", "error": str(exc)})

                threading.Thread(target=_detail, daemon=True).start()

            elif action == "download_import":
                model_id = str(data.get("modelId") or "")
                file_obj = data.get("file") or {}
                file_name = str(file_obj.get("name") or "model")
                ext = str(file_obj.get("ext") or ".3mf")
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self.post_message({"type": "import_result", "error": f"Permission declined: {exc}"})
                    return

                try:
                    file_url, dl_err = resolve_creality_download_url(model_id, file_obj, uid, token, duid)
                    if file_url:
                        parsed_dl = urllib.parse.urlsplit(file_url)
                        dl_origin = f"{parsed_dl.scheme}://{parsed_dl.netloc}"
                        ensure_hosts_approved_on_ui_thread([dl_origin, file_url])
                except PermissionError as exc:
                    self.post_message({"type": "import_result", "error": f"Permission declined: {exc}"})
                    return
                except Exception as exc:
                    self.post_message({"type": "import_result", "error": str(exc)})
                    return

                if not file_url:
                    is_paid = bool(data.get("isPaid"))
                    if is_paid:
                        reason = "Paid model requires purchase on Creality Cloud before downloading."
                    elif dl_err:
                        reason = f"Creality Cloud blocked download: {dl_err}"
                    else:
                        reason = "Creality Cloud did not return a direct download URL for this file."
                    self.post_message({"type": "import_result", "error": reason})
                    return

                def _download_and_open():
                    try:
                        dl_dir = Path(orca.host.plugin.storage()) / "downloads"
                        dl_dir.mkdir(parents=True, exist_ok=True)
                        safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(file_name).stem).strip("._")[:64] or "creality_model"
                        if not ext.startswith("."):
                            target_ext = f".{ext}"
                        else:
                            target_ext = ext
                        out_path = dl_dir / f"{safe_stem}{target_ext}"

                        dl_headers = {
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                            "Referer": BASE_URL + "/",
                        }
                        req = urllib.request.Request(file_url, headers=dl_headers, method="GET")
                        with urllib.request.urlopen(req, timeout=60) as resp:
                            out_path.write_bytes(resp.read())

                        try:
                            cxy_post_json(
                                "/api/cxy/v3/model/downloadSuccess",
                                {"modelId": model_id, "status": 2},
                                uid, token, duid,
                            )
                        except Exception:
                            pass

                        ok, err = load_in_orca(str(out_path))
                        if ok:
                            self.post_message({
                                "type": "import_result",
                                "message": f"Imported {out_path.name} onto your OrcaSlicer build plate!",
                            })
                        else:
                            self.post_message({
                                "type": "import_result",
                                "error": f"Downloaded to {out_path.name}, but plate import failed: {err}",
                            })
                    except Exception as exc:
                        self.post_message({"type": "import_result", "error": str(exc)})

                threading.Thread(target=_download_and_open, daemon=True).start()

            elif action == "taxonomy":
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError:
                    return

                def _taxonomy():
                    msg = {"type": "taxonomy", "categories": [], "tags": []}
                    try:
                        msg["categories"] = fetch_model_categories()
                    except Exception:
                        pass
                    try:
                        msg["tags"] = fetch_hot_tags()
                    except Exception:
                        pass
                    self.post_message(msg)

                threading.Thread(target=_taxonomy, daemon=True).start()

            elif action == "acct_folders":
                if not (uid and token):
                    self.post_message({"type": "acct_folders", "folders": []})
                    return
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self.post_message({"type": "acct_folders", "folders": [], "error": str(exc)})
                    return

                def _folders():
                    try:
                        self.post_message({"type": "acct_folders", "folders": list_my_folders(uid, token, duid)})
                    except Exception as exc:
                        self.post_message({"type": "acct_folders", "folders": [], "error": str(exc)})

                threading.Thread(target=_folders, daemon=True).start()

            elif action in ("library", "library_cfs", "library_print"):
                if not (uid and token):
                    self.post_message({"type": "library_error", "error": "Sign in to Creality Cloud to see your G-code."})
                    return
                try:
                    ensure_hosts_approved_on_ui_thread(DEFAULT_ALLOWED_HOSTS)
                except PermissionError as exc:
                    self.post_message({"type": "library_error", "error": f"Network permission declined: {exc}"})
                    return

                def _library():
                    try:
                        if action == "library":
                            page = max(1, int(data.get("page") or 1))
                            lib = list_my_gcodes(uid, token, duid, page)
                            printers = list_my_printers(uid, token, duid) if page == 1 or data.get("printers") else None
                            self.post_message({"type": "library", "page": page, **lib, "printers": printers})
                        elif action == "library_cfs":
                            # Filaments of this G-code vs. what the chosen printer's CFS holds.
                            msg = {"type": "library_cfs", "gcodeId": data.get("gcodeId"), "device": data.get("device"),
                                   "available": False}
                            printer = next((p for p in list_my_printers(uid, token, duid)
                                            if p["deviceName"] == data.get("device")), None)
                            if printer and printer["multicolor"] and printer["tbId"]:
                                slots = fetch_cfs_slots(uid, token, duid, printer["tbId"])
                                fil = gcode_filaments_from_url(str(data.get("link") or "")) if data.get("link") else []
                                if slots and fil:
                                    msg.update(available=True, slots=slots, filaments=fil,
                                               picks={str(k): v for k, v in auto_match_cfs(fil, slots).items()})
                                elif not slots:
                                    msg["reason"] = "The printer didn't report any CFS filaments."
                            self.post_message(msg)
                        else:
                            ok, warn = reprint_gcode(uid, token, duid, str(data.get("device") or ""),
                                                     str(data.get("gcodeId") or ""), str(data.get("name") or "print.gcode"),
                                                     data.get("cfs_map") if data.get("use_cfs") else [])
                            self.post_message({"type": "library_printed", "ok": ok,
                                               "message": "Print sent to the printer." if ok else warn})
                    except Exception as exc:
                        self.post_message({"type": "library_error", "error": str(exc)})

                threading.Thread(target=_library, daemon=True).start()


    @orca.plugin
    class CrealityCloudBrowserPlugin(orca.base):
        def register_capabilities(self):
            # Files are only written inside the plugin's own storage folder (downloads,
            # tab icon). macOS / Linux hand the downloaded model to OrcaSlicer with the
            # system's own "open" / D-Bus tool; Windows uses a window message instead.
            perms = {
                "network_http": DEFAULT_ALLOWED_HOSTS,
                "network_socket": ["127.0.0.1", "localhost"],
                "threading": True,
            }
            try:
                perms["fs_readwrite"] = [str(orca.host.plugin.storage())]
            except Exception:
                pass
            if sys.platform == "darwin":
                perms["process"] = ["/usr/bin/open"]
            elif os.name != "nt":
                perms["process"] = ["dbus-send"]
            orca.request_permissions(**perms)
            orca.register_capability(CrealityCloudBrowserPage)