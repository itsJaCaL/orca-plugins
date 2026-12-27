# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Holiday Pop-ups"
# description = "A small pop-up in OrcaSlicer on your country's holidays: Merry Christmas, Eid Mubarak, Happy New Year and the rest."
# author = "JaCaL"
# version = "1.0.0"
# ///
"""Holiday Pop-ups for OrcaSlicer (v1.0.0).

Shows one pop-up a day when it's a holiday in your country. The country comes from the
computer's region setting, or pick it. Works offline and sends nothing anywhere.

No tab: an on/off setting and a country in the Plugins window, and Run shows a test pop-up.
Holiday dates: python `holidays` package, MIT licence, copyright Vacanza Team and contributors,
dr-prodigy and ryanss.

Plugin type: Script. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""

import datetime
import json
import os
import re
import sys

try:
    import orca
except ImportError:
    orca = None

VERSION = "1.0.0"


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
    "Show a pop-up on holidays": "Mostrar um aviso nos feriados",
    "Country": "País",
    "Automatic": "Automático",
    "not found, pick yours": "não encontrado, escolha o seu",
    "More plugins by JaCaL": "Mais plugins de JaCaL",
    "Free on Orca Cloud. Search for them by name:": "Gratuitos na Orca Cloud. Procure pelo nome:",
    "Pop-up sent. It shows on the Prepare and Preview tabs.":
        "Aviso enviado. Ele aparece nas abas Preparar e Pré-visualizar.",
    "This OrcaSlicer version can't show pop-ups.": "Esta versão do OrcaSlicer não consegue mostrar avisos.",
}
# Whole paragraphs with links or code inside, for page elements marked data-i18n="key".
PT_HTML = {
}

# ==== holiday data: start (made by tools/make_data.py from the MIT-licensed python `holidays` package 0.111) ====
# [kind, name]. Kinds: h happy, n neutral, c Christmas, E Easter, e Eid, r Rosh Hashanah, s Jewish festival.
NAMES = [
    ["h", "New Year's Day"],
    ["n", "Epiphany"],
    ["h", "Carnival"],
    ["h", "Constitution Day"],
    ["n", "Good Friday"],
    ["E", "Easter Monday"],
    ["h", "Labor Day"],
    ["n", "Pentecost Monday"],
    ["n", "Assumption Day"],
    ["n", "Our Lady of Meritxell"],
    ["n", "All Saints' Day"],
    ["n", "Immaculate Conception"],
    ["c", "Christmas Day"],
    ["n", "Saint Stephen's Day"],
    ["e", "Eid al-Fitr"],
    ["n", "Day of Arafah"],
    ["e", "Eid al-Adha"],
    ["n", "Islamic New Year"],
    ["n", "Prophet's Birthday"],
    ["h", "National Day"],
    ["n", "Liberation Day"],
    ["n", "First Day of Ramadan"],
    ["n", "Mojahedin's Victory Day"],
    ["n", "Islamic Emirate Victory Day"],
    ["h", "Afghanistan Independence Day"],
    ["n", "American Withdrawal Day"],
    ["h", "Carnival Monday"],
    ["h", "Carnival Tuesday"],
    ["h", "Independence Day"],
    ["n", "Sir Vere Cornwall Bird Sr. Day"],
    ["h", "Boxing Day"],
    ["n", "James Ronald Webster Day"],
    ["E", "Easter Sunday"],
    ["n", "Anguilla Day"],
    ["h", "King's Birthday"],
    ["n", "August Monday"],
    ["n", "August Thursday"],
    ["n", "National Heroes and Heroines Day"],
    ["h", "Summer Day"],
    ["h", "Nowruz Day"],
    ["E", "Catholic Easter Sunday"],
    ["E", "Orthodox Easter Sunday"],
    ["h", "International Workers' Day"],
    ["n", "Mother Teresa Canonization Day"],
    ["h", "Alphabet Day"],
    ["h", "Flag and Independence Day"],
    ["h", "National Youth Day"],
    ["c", "Christmas and Epiphany"],
    ["n", "Day of Remembrance for the Fallen Defenders of the Fatherland"],
    ["n", "Army Day"],
    ["h", "Women's Day"],
    ["n", "Day of Remembrance of the Victims of Armenian Genocide"],
    ["n", "Victory and Peace Day"],
    ["h", "Republic Day"],
    ["h", "New Year's Eve"],
    ["n", "Liberation Movement Day"],
    ["h", "Carnival Day"],
    ["h", "International Women's Day"],
    ["n", "Southern Africa Liberation Day"],
    ["n", "Peace and National Reconciliation Day"],
    ["h", "International Worker's Day"],
    ["n", "National Heroes' Day"],
    ["n", "All Souls' Day"],
    ["h", "National Independence Day"],
    ["c", "Christmas and Family Day"],
    ["n", "Midwinter Day"],
    ["n", "Antarctica Day"],
    ["n", "National Day of Remembrance for Truth and Justice"],
    ["n", "Maundy Thursday"],
    ["n", "Veteran's Day and the Fallen in the Malvinas War"],
    ["n", "May Revolution Day"],
    ["n", "Pass to the Immortality of General Don Martín Miguel de Güemes"],
    ["n", "Pass to the Immortality of General Don Manuel Belgrano"],
    ["n", "Pass to the Immortality of General Don José de San Martín"],
    ["n", "Respect for Cultural Diversity Day"],
    ["n", "National Sovereignty Day"],
    ["n", "Martin Luther King Jr. Day"],
    ["n", "Washington's Birthday"],
    ["h", "American Samoa Flag Day"],
    ["n", "Memorial Day"],
    ["h", "Juneteenth National Independence Day"],
    ["n", "Manu'a Islands Cession Day"],
    ["n", "White Sunday"],
    ["n", "Columbus Day"],
    ["n", "Veterans Day"],
    ["h", "Thanksgiving Day"],
    ["n", "Ascension Day"],
    ["n", "Corpus Christi"],
    ["n", "Australia Day"],
    ["n", "ANZAC Day"],
    ["n", "Betico Day"],
    ["n", "Monday before Ash Wednesday"],
    ["h", "National Anthem and Flag Day"],
    ["h", "King's Day"],
    ["h", "May Day"],
    ["n", "Pentecost"],
    ["n", "Åland's Autonomy Day"],
    ["h", "Midsummer Eve"],
    ["h", "Midsummer Day"],
    ["h", "Christmas Eve"],
    ["n", "Martyrs' Day"],
    ["h", "Spring Festival"],
    ["n", "Victory over Fascism Day"],
    ["n", "National Liberation Day"],
    ["n", "Armed Forces Day"],
    ["n", "Victory Day"],
    ["h", "National Flag Day"],
    ["n", "International Azerbaijanis Solidarity Day"],
    ["c", "Orthodox Christmas Day"],
    ["E", "Catholic Easter Monday"],
    ["n", "Orthodox Good Friday"],
    ["h", "International Labor Day"],
    ["c", "Catholic Christmas Day"],
    ["n", "Errol Barrow Day"],
    ["n", "National Heroes Day"],
    ["n", "Emancipation Day"],
    ["h", "Kadooment Day"],
    ["n", "Mid-Sha'ban"],
    ["n", "Martyrs' Day and International Mother Language Day"],
    ["n", "Laylat al-Qadr"],
    ["n", "Jumu'atul-Wida"],
    ["h", "Bengali New Year's Day"],
    ["n", "Ashura"],
    ["n", "July Mass Uprising Day"],
    ["n", "National Revolution and Solidarity Day"],
    ["n", "Armistice Day"],
    ["n", "Revolution Day"],
    ["h", "Proclamation of Independence Day"],
    ["n", "Holy Saturday"],
    ["E", "Easter"],
    ["h", "Labor Day and International Workers' Solidarity Day"],
    ["n", "Saint George's Day, Day of the Bulgarian Army"],
    ["h", "Day of Slavonic Alphabet, Bulgarian Enlightenment and Culture"],
    ["n", "Unification Day"],
    ["h", "Unity Day"],
    ["n", "Commemoration of the Assassination of President Cyprien Ntaryamira"],
    ["n", "National Day of Patriotism and Commemoration of the Death of President Pierre Nkurunziza"],
    ["n", "Commemoration of the Assassination of National Hero, Prince Louis Rwagasore"],
    ["n", "Commemoration of the Assassination of President Melchior Ndadaye"],
    ["n", "Vodoun Festival"],
    ["n", "Abolition of Slavery"],
    ["n", "Bermuda Day"],
    ["n", "Mary Prince Day"],
    ["n", "Remembrance Day"],
    ["n", "Isra' and Mi'raj"],
    ["h", "Lunar New Year"],
    ["n", "Anniversary of the revelation of the Quran"],
    ["n", "Sultan Hassanal Bolkiah's Birthday"],
    ["n", "Plurinational State Foundation Day"],
    ["h", "Aymara New Year"],
    ["n", "National Dignity Day"],
    ["n", "Tiradentes' Day"],
    ["h", "Worker's Day"],
    ["n", "Our Lady of Aparecida"],
    ["n", "Republic Proclamation Day"],
    ["n", "National Day of Zumbi and Black Awareness"],
    ["n", "Majority Rule Day"],
    ["h", "Randol Fawkes Labor Day"],
    ["n", "Winter Solstice"],
    ["n", "Traditional Day of Offering"],
    ["h", "Losar"],
    ["n", "Birth Anniversary of His Majesty the King"],
    ["n", "Death Anniversary of Zhabdrung"],
    ["n", "Birth Anniversary of the 3rd Druk Gyalpo"],
    ["n", "Lord Buddha's Parinirvana"],
    ["n", "Birth Anniversary of Guru Rinpoche"],
    ["n", "First Sermon of Lord Buddha"],
    ["n", "Blessed Rainy Day"],
    ["h", "Dassain"],
    ["n", "Coronation of His Majesty the King"],
    ["n", "Descending Day of Lord Buddha"],
    ["h", "Birth Anniversary of the 4th Druk Gyalpo - Constitution Day"],
    ["n", "Sir Seretse Khama Day"],
    ["n", "President's Day"],
    ["n", "Botswana Day"],
    ["E", "Catholic Easter"],
    ["E", "Orthodox Easter"],
    ["n", "Radunitsa (Day of Rejoicing)"],
    ["h", "Independence Day of the Republic of Belarus (Day of the Republic)"],
    ["n", "October Revolution Day"],
    ["n", "George Price Day"],
    ["n", "National Heroes and Benefactors Day"],
    ["n", "Saint George's Caye Day"],
    ["n", "Indigenous Peoples' Resistance Day"],
    ["h", "Garifuna Settlement Day"],
    ["h", "Canada Day"],
    ["n", "Act of Self Determination Day"],
    ["n", "National Hero Laurent Désiré Kabila Day"],
    ["n", "National Hero Patrice Emery Lumumba Day"],
    ["n", "Day of the Struggle of Simon Kimbangu and African Consciousness"],
    ["n", "Revolution and Armed Forces Day"],
    ["h", "Parents' Day"],
    ["n", "Congolese Genocide Memorial Day"],
    ["n", "Barthélemy Boganda Day"],
    ["n", "General Prayer Day"],
    ["n", "Reconciliation Day"],
    ["n", "National Peace Day"],
    ["h", "Sovereign's Birthday"],
    ["n", "Day of the House of Ariki"],
    ["n", "Cook Islands Gospel Day"],
    ["n", "Navy Day"],
    ["n", "National Indigenous Peoples Day"],
    ["n", "Saint Peter and Saint Paul's Day"],
    ["n", "Our Lady of Mount Carmel"],
    ["n", "Meeting of Two Worlds' Day"],
    ["n", "Reformation Day"],
    ["h", "Youth Day"],
    ["h", "Chinese New Year's Eve"],
    ["h", "Chinese New Year"],
    ["n", "Tomb-Sweeping Day"],
    ["n", "Dragon Boat Festival"],
    ["h", "Mid-Autumn Festival"],
    ["n", "Battle of Boyacá"],
    ["n", "Saint Joseph's Day"],
    ["n", "Day of Our Lady of the Rosary of Chiquinquirá"],
    ["h", "Independence of Cartagena"],
    ["n", "Juan Santamaría Day"],
    ["n", "Annexation of the Party of Nicoya to Costa Rica"],
    ["h", "Mother's Day"],
    ["n", "Commemoration of the Assault of the Moncada garrison"],
    ["n", "Day of the National Rebellion"],
    ["n", "Democracy and Freedom Day"],
    ["n", "Ash Wednesday"],
    ["h", "International Children's Day"],
    ["n", "Curaçao Day"],
    ["n", "Territory Day"],
    ["n", "Green Monday"],
    ["h", "Greek Independence Day"],
    ["h", "Cyprus National Day"],
    ["n", "Dormition of the Mother of God"],
    ["h", "Cyprus Independence Day"],
    ["n", "Ohi Day"],
    ["n", "Independent Czech State Restoration Day"],
    ["n", "Saints Cyril and Methodius Day"],
    ["n", "Jan Hus Day"],
    ["h", "Statehood Day"],
    ["n", "Independent Czechoslovak State Day"],
    ["n", "Struggle for Freedom and Democracy Day and International Students' Day"],
    ["h", "German Unity Day"],
    ["n", "Prophet Muhammad's Birthday"],
    ["n", "National Day of Community Service"],
    ["n", "Lady of Altagracia"],
    ["n", "Juan Pablo Duarte Day"],
    ["n", "Restoration Day"],
    ["n", "Our Lady of Mercedes Day"],
    ["h", "Amazigh New Year"],
    ["n", "The Battle of Pichincha"],
    ["h", "Declaration of Independence of Quito"],
    ["h", "Independence of Guayaquil"],
    ["h", "Independence of Cuenca"],
    ["h", "Independence Restoration Day"],
    ["c", "Coptic Christmas Day"],
    ["n", "Sinai Liberation Day"],
    ["n", "July 23 Revolution Day"],
    ["n", "June 30 Revolution Day"],
    ["n", "January 25th Revolution and National Police Day"],
    ["n", "Proclamation of the SADR"],
    ["n", "First Martyr"],
    ["n", "Creation of the Polisario Front"],
    ["n", "Commencement of the Armed Struggle"],
    ["n", "Uprising Day"],
    ["h", "National Unity Day"],
    ["c", "Orthodox Christmas"],
    ["h", "Ethiopian New Year"],
    ["n", "Finding of the True Cross"],
    ["n", "Adwa Victory Day"],
    ["n", "Ethiopian Patriots' Victory Day"],
    ["n", "Finding of True Cross"],
    ["n", "Easter Saturday"],
    ["n", "Girmit Day"],
    ["n", "Ratu Sir Lala Sukuna Day"],
    ["n", "Fiji Day"],
    ["h", "Diwali"],
    ["n", "Peat Cutting Day"],
    ["n", "Micronesian Culture and Tradition Day"],
    ["n", "Federated States of Micronesia Day"],
    ["n", "United Nations Day"],
    ["n", "FSM Veterans of Foreign Wars Day"],
    ["n", "Presidents Day"],
    ["n", "Great Prayer Day"],
    ["n", "Saint Olaf's Day"],
    ["h", "Women's Rights Day"],
    ["n", "Day of Victory over Fascism"],
    ["n", "Saint Andrew's Day"],
    ["n", "Day of Family Sanctity and Respect for Parents"],
    ["n", "Holiday of Svetitskhovloba, Robe of Jesus"],
    ["n", "Saint George's Day"],
    ["n", "Shaqq Day"],
    ["n", "Founder's Day"],
    ["n", "Farmers' Day"],
    ["n", "Workers' Memorial Day"],
    ["h", "Gibraltar National Day"],
    ["n", "Africa Liberation Day"],
    ["n", "July 22 Revolution Day"],
    ["h", "Africa Day"],
    ["n", "Mi-Careme"],
    ["n", "Victor Schoelcher Day"],
    ["n", "African Liberation Day"],
    ["n", "Glorifying Mother of God"],
    ["n", "Possession Day"],
    ["n", "Shackleton Day"],
    ["n", "Mid-winter Day"],
    ["n", "Environment Day"],
    ["n", "Guam Discovery Day"],
    ["n", "Liberation Day (Guam)"],
    ["n", "Lady of Camarin Day"],
    ["n", "Day of the Beginning of the Armed Struggle"],
    ["n", "Pidjiguiti Day"],
    ["h", "Holi"],
    ["n", "Arrival Day"],
    ["n", "CARICOM Day"],
    ["h", "The Buddha's Birthday"],
    ["n", "Hong Kong S.A.R. Establishment Day"],
    ["n", "Double Ninth Festival"],
    ["n", "Panamerican Day"],
    ["n", "Morazan Weekend"],
    ["n", "Anti-Fascist Struggle Day"],
    ["n", "Victory and Homeland Thanksgiving Day and Croatian Veterans Day"],
    ["n", "Ancestry Day"],
    ["n", "Shrove Monday"],
    ["n", "Fat Tuesday"],
    ["h", "Agriculture and Labor Day"],
    ["h", "Flag Day and University Day"],
    ["n", "Death of Dessalines"],
    ["n", "Day of the Dead"],
    ["n", "Commemoration of the Battle of Vertieres"],
    ["n", "State Foundation Day"],
    ["n", "Day of Silence"],
    ["h", "Vesak Day"],
    ["n", "Pancasila Day"],
    ["n", "Saint Brigid's Day"],
    ["h", "Saint Patrick's Day"],
    ["s", "Pesach"],
    ["n", "Seventh day of Pesach"],
    ["s", "Shavuot"],
    ["r", "Rosh Hashanah"],
    ["n", "Yom Kippur"],
    ["s", "Sukkot"],
    ["s", "Simchat Torah / Shemini Atzeret"],
    ["n", "Tynwald Day"],
    ["n", "Ram Navami"],
    ["n", "Mahavira's Birthday"],
    ["n", "Dr. B. R. Ambedkar's Birthday"],
    ["h", "Buddha Purnima"],
    ["n", "Janmashtami (Vaishnava)"],
    ["n", "Mahatma Gandhi's Birthday"],
    ["h", "Dussehra"],
    ["n", "Guru Nanak's Birthday"],
    ["c", "Christmas"],
    ["n", "Maha Shivaratri"],
    ["n", "Commemoration of the Saddam Baath crimes against the Iraqi people"],
    ["h", "Nowruz"],
    ["n", "Eid al-Ghadir"],
    ["n", "Birthday of Imam Ali"],
    ["n", "Birthday of Mahdi"],
    ["n", "Islamic Revolution Day"],
    ["n", "Martyrdom of Imam Ali"],
    ["n", "Iranian Oil Industry Nationalization Day"],
    ["n", "Islamic Republic Day"],
    ["n", "Nature's Day"],
    ["n", "Martyrdom of Imam Ja'far al-Sadiq"],
    ["n", "Death of Imam Khomeini"],
    ["n", "15 Khordad Uprising"],
    ["n", "Tasua"],
    ["n", "Arbaeen"],
    ["n", "Death of Prophet Muhammad and Martyrdom of Hasan ibn Ali"],
    ["n", "Martyrdom of Ali al-Rida"],
    ["n", "Martyrdom of Hasan al-Askari"],
    ["n", "Birthday of Muhammad and Imam Ja'far al-Sadiq"],
    ["n", "Martyrdom of Fatima"],
    ["h", "First Day of Summer"],
    ["n", "Commerce Day"],
    ["n", "Assumption Of Mary Day"],
    ["n", "Saint Francis of Assisi, Patron Saint of Italy"],
    ["h", "National Labor Day"],
    ["h", "Coming of Age Day"],
    ["n", "Foundation Day"],
    ["h", "Emperor's Birthday"],
    ["n", "Vernal Equinox Day"],
    ["n", "Showa Day"],
    ["n", "Greenery Day"],
    ["h", "Children's Day"],
    ["n", "Marine Day"],
    ["n", "Mountain Day"],
    ["h", "Respect for the Aged Day"],
    ["n", "Autumnal Equinox Day"],
    ["h", "Sports Day"],
    ["n", "Culture Day"],
    ["h", "Labor Thanksgiving Day"],
    ["n", "Madaraka Day"],
    ["n", "Mazingira Day"],
    ["n", "Mashujaa Day"],
    ["n", "Jamhuri Day"],
    ["h", "New Year"],
    ["h", "Nooruz"],
    ["n", "May"],
    ["h", "International New Year Day"],
    ["n", "Day of Victory over the Genocidal Regime"],
    ["h", "International Women's Rights Day"],
    ["h", "Khmer New Year's Day"],
    ["n", "Visaka Bochea Day"],
    ["n", "Royal Ploughing Ceremony"],
    ["n", "HM King Norodom Sihamoni's Birthday"],
    ["n", "HM Queen Norodom Monineath Sihanouk the Queen-Mother's Birthday"],
    ["n", "Pchum Ben Day"],
    ["n", "HM King Norodom Sihanouk Mourning Day"],
    ["n", "HM King Norodom Sihamoni's Coronation Day"],
    ["h", "Water Festival"],
    ["n", "Peace Day in Cambodia"],
    ["n", "National Health Day"],
    ["n", "Gospel Day"],
    ["h", "National Day - Independence Anniversary"],
    ["h", "National Day (in honor of Unimwane)"],
    ["h", "National Day (in honor of Unaine)"],
    ["n", "Human Rights and Peace Day"],
    ["n", "National Reconciliation Day"],
    ["n", "Day of the Admission of the Comoros to the United Nations"],
    ["h", "Carnival Day - Last Lap"],
    ["h", "Culturama Day - Last Lap"],
    ["n", "Founding Day of the Korean People's Army"],
    ["n", "Day of the Shining Star"],
    ["h", "Korean New Year"],
    ["n", "Daeboreum"],
    ["n", "Cheongmyeong Festival"],
    ["n", "Day of the Sun"],
    ["n", "Founding Day of the Korean People's Revolutionary Army"],
    ["n", "Foundation Day of the Korean Children's Union"],
    ["n", "Day of Victory in the Great Fatherland Liberation War"],
    ["n", "Day of Songun"],
    ["n", "Founding Day of the DPRK"],
    ["h", "Chuseok"],
    ["n", "Foundation Day of the Workers' Party of Korea"],
    ["n", "Socialist Constitution Day"],
    ["n", "Independence Movement Day"],
    ["h", "Buddha's Birthday"],
    ["n", "National Foundation Day"],
    ["n", "Hangul Day"],
    ["n", "Discovery Day"],
    ["n", "Kazakhstan's People Solidarity"],
    ["n", "Defender of the Fatherland Day"],
    ["n", "Capital Day"],
    ["h", "Lao New Year's Day"],
    ["h", "Lao National Day"],
    ["c", "Armenian Orthodox Christmas Day"],
    ["n", "Saint Maron's Day"],
    ["n", "Feast of the Annunciation"],
    ["n", "Catholic Good Friday"],
    ["n", "Resistance and Liberation Day"],
    ["n", "Islamic New Year Day"],
    ["n", "Orthodox Holy Saturday"],
    ["h", "New Year's"],
    ["n", "Candlemas"],
    ["n", "Nativity of Mary"],
    ["n", "Duruthu Full Moon Poya Day"],
    ["h", "Tamil Thai Pongal Day"],
    ["n", "Nawam Full Moon Poya Day"],
    ["n", "Maha Sivarathri Day"],
    ["n", "Medin Full Moon Poya Day"],
    ["n", "Bak Full Moon Poya Day"],
    ["h", "Sinhala and Tamil New Year"],
    ["h", "Vesak Full Moon Poya Day"],
    ["n", "Adhi Poson Full Moon Poya Day"],
    ["n", "Poson Full Moon Poya Day"],
    ["n", "Esala Full Moon Poya Day"],
    ["n", "Nikini Full Moon Poya Day"],
    ["n", "Binara Full Moon Poya Day"],
    ["n", "Vap Full Moon Poya Day"],
    ["n", "Il Full Moon Poya Day"],
    ["n", "Unduvap Full Moon Poya Day"],
    ["n", "Decoration Day"],
    ["n", "J. J. Roberts Memorial Birthday"],
    ["n", "Fasting and Prayer Day"],
    ["n", "National Unification and Integration Day"],
    ["h", "Tubman Administration Goodwill Day"],
    ["n", "Moshoeshoe's Day"],
    ["h", "Workers' Day"],
    ["n", "Africa/Heroes Day"],
    ["n", "Day of Restoration of the State of Lithuania"],
    ["h", "Day of Restoration of Independence of Lithuania"],
    ["h", "Father's Day"],
    ["n", "Day of Dew and Saint John"],
    ["h", "Europe Day"],
    ["n", "Constitutional Assembly Convocation Day"],
    ["h", "Restoration of Independence Day"],
    ["n", "Republic of Latvia Proclamation Day"],
    ["n", "Anniversary of the February 17 Revolution"],
    ["n", "National Environmental Sanitation Day"],
    ["h", "Throne Day"],
    ["n", "Oued Ed-Dahab Day"],
    ["n", "Green March"],
    ["n", "Saint Devote's Day"],
    ["h", "Prince's Day"],
    ["c", "Christmas Day (by old style)"],
    ["n", "Day of Rejoicing"],
    ["n", "International Workers' Solidarity Day"],
    ["n", "Victory Day and Commemoration of the heroes fallen for Independence of Fatherland"],
    ["h", "Republic of Moldova Independence Day"],
    ["n", "National Language Day"],
    ["c", "Christmas Day (by new style)"],
    ["n", "Njegos Day"],
    ["n", "Nuclear Victims Remembrance Day"],
    ["n", "Fisherman's Day"],
    ["n", "Dri-jerbal Day"],
    ["n", "Manit Day"],
    ["n", "National Uprising Day"],
    ["n", "Macedonian Revolutionary Struggle Day"],
    ["n", "Saint Clement of Ohrid Day"],
    ["n", "Prophet's Baptism"],
    ["h", "National Day of the Republic of Mali"],
    ["n", "Union Day"],
    ["n", "Full Moon Day of Tabaung"],
    ["n", "Peasants' Day"],
    ["h", "Myanmar New Year"],
    ["n", "Full Moon Day of Kason"],
    ["n", "Full Moon Day of Waso"],
    ["n", "Thadingyut"],
    ["n", "Full Moon Day of Tazaungmon"],
    ["h", "Karen New Year"],
    ["n", "National Festival and People's Revolution Anniversary"],
    ["n", "Genghis Khan's Birthday"],
    ["h", "National Freedom and Independence Day"],
    ["h", "Chinese New Year's Day"],
    ["h", "National Day of the People's Republic of China"],
    ["n", "Macao S.A.R. Establishment Day"],
    ["n", "Commonwealth Covenant Day"],
    ["n", "Commonwealth Cultural Day"],
    ["n", "Citizenship Day"],
    ["n", "Day of Prayer and Thanksgiving"],
    ["n", "Festival Day"],
    ["n", "Feast of Saint Paul's Shipwreck"],
    ["n", "Feast of Saint Joseph"],
    ["n", "Freedom Day"],
    ["n", "Sette Giugno"],
    ["n", "Feast of Saint Peter and Saint Paul"],
    ["n", "Feast of the Assumption"],
    ["n", "Feast of the Immaculate Conception"],
    ["n", "Thaipusam"],
    ["h", "Chinese Spring Festival"],
    ["h", "Independence and Republic Day"],
    ["h", "Ugadi"],
    ["n", "Ganesh Chaturthi"],
    ["n", "Arrival of Indentured Laborers"],
    ["n", "John Chilembwe Day"],
    ["n", "Kamuzu Day"],
    ["n", "Benito Juárez's birthday"],
    ["n", "Birthday of HM Yang di-Pertuan Agong"],
    ["h", "Malaysia Day"],
    ["n", "International Fraternalism Day"],
    ["n", "Heroes' Day"],
    ["n", "Peace and Reconciliation Day"],
    ["h", "Family Day"],
    ["n", "Cassinga Day"],
    ["n", "Genocide Remembrance Day"],
    ["n", "Day of the Namibian Women and International Human Rights Day"],
    ["n", "National Concord Day"],
    ["n", "Anniversary of the CNSP Coup"],
    ["h", "Anniversary of the Proclamation of Independence"],
    ["n", "Bounty Day"],
    ["n", "Democracy Day"],
    ["n", "Battle of San Jacinto Day"],
    ["n", "Prithvi Jayanti"],
    ["n", "Maghe Sankranti"],
    ["h", "Sonam Lhochhar"],
    ["n", "Martyr's Day"],
    ["h", "Gyalpo Lhosar"],
    ["n", "National Democracy Day"],
    ["n", "Fagu Poornima"],
    ["n", "Fagu Poornima (Terai)"],
    ["h", "Nepali New Year"],
    ["n", "Buddha Jayanti"],
    ["n", "Janai Poornima"],
    ["n", "Shree Krishna Janmashtami"],
    ["n", "Ghatasthapana"],
    ["n", "Fulpati"],
    ["n", "Maha Ashtami"],
    ["n", "Maha Navami"],
    ["n", "Bijaya Dashami"],
    ["n", "Ekadashi (Dashain)"],
    ["n", "Duwadashi (Dashain)"],
    ["n", "Laxmi Pooja"],
    ["n", "Gai Tihar"],
    ["n", "Gobardhan Pooja"],
    ["n", "Mha Pooja"],
    ["n", "Bhai Tika"],
    ["n", "Chhath Parva"],
    ["h", "Tamu Lhochhar"],
    ["n", "RONPHOS Handover"],
    ["n", "Ibumin Earoeni Day"],
    ["n", "Sir Hammer DeRoburt Day"],
    ["n", "Angam Day"],
    ["n", "Peniamina Gospel Day"],
    ["n", "Waitangi Day"],
    ["h", "Matariki"],
    ["n", "Sultan's Accession Day"],
    ["n", "Separation Day"],
    ["n", "Colon Day"],
    ["n", "Los Santos Uprising Day"],
    ["n", "National Mourning Day"],
    ["n", "Battle of Arica and Flag Day"],
    ["n", "Peruvian Air Force Day"],
    ["n", "Great Military Parade Day"],
    ["n", "Battle of Junín Day"],
    ["n", "Rose of Lima Day"],
    ["n", "Battle of Angamos Day"],
    ["n", "Battle of Ayacucho Day"],
    ["n", "Missionary Day"],
    ["n", "Matāri'i"],
    ["n", "Grand Chief Sir Michael Somare Remembrance Day"],
    ["n", "Papua New Guinea Remembrance Day"],
    ["n", "National Repentance Day"],
    ["n", "Black Saturday"],
    ["n", "Day of Valor"],
    ["n", "Ninoy Aquino Day"],
    ["n", "Bonifacio Day"],
    ["n", "Rizal Day"],
    ["n", "Kashmir Solidarity Day"],
    ["n", "Pakistan Day"],
    ["n", "Youm-e-Takbeer"],
    ["n", "Iqbal Day"],
    ["n", "Quaid-e-Azam Day"],
    ["h", "National Day of the Third of May"],
    ["n", "Pitcairn Day"],
    ["n", "George Washington Day, Presidents' Day, and the Day of the Women and Men Heroes of Puerto Rico"],
    ["h", "Puerto Rico Constitution Day"],
    ["n", "Puerto Rican Identity Day"],
    ["n", "Day of Portugal, Camões, and the Portuguese Communities"],
    ["n", "Senior Citizens Day"],
    ["h", "National Day of Democracy"],
    ["n", "Patriots Day"],
    ["n", "Chaco Armistice Day"],
    ["n", "Constitution Oath Day"],
    ["n", "Asuncion Foundation's Day"],
    ["n", "Boqueron Battle Day"],
    ["n", "Caacupe Virgin Day"],
    ["h", "National Sports Day"],
    ["h", "Qatar National Day"],
    ["n", "Saint John the Baptist"],
    ["n", "Unification of the Romanian Principalities Day"],
    ["n", "Holiday of Spring and Labor"],
    ["h", "Russia Day"],
    ["n", "Memorial Day of Genocide perpetrated against the Tutsi in 1994"],
    ["n", "Umuganura Day"],
    ["n", "Founding Day"],
    ["h", "National Day of Thanksgiving"],
    ["h", "Independence (National) Day"],
    ["E", "Coptic Easter"],
    ["n", "Prešeren's Day, the Slovenian Cultural"],
    ["n", "Day of Uprising Against Occupation"],
    ["n", "Day of Remembrance for the Dead"],
    ["h", "Independence and Unity Day"],
    ["n", "Day of the Establishment of the Slovak Republic"],
    ["c", "Epiphany (Three Kings' Day and Orthodox Christmas)"],
    ["n", "Slovak National Uprising Anniversary"],
    ["n", "Day of Our Lady of the Seven Sorrows"],
    ["n", "Anniversary of the Liberation of the Republic and Feast of Saint Agatha"],
    ["n", "Anniversary of the Arengo"],
    ["n", "Investiture of Captains Regent"],
    ["n", "Anniversary of the Fall of Fascism and Freedom Day"],
    ["n", "Saint Marinus' Day, Anniversary of the Founding of the Republic"],
    ["n", "Commemoration of the Dead"],
    ["n", "Grand Magal of Touba"],
    ["n", "Day of Freedoms"],
    ["n", "Indigenous People Day"],
    ["n", "Day of the Maroons"],
    ["n", "Peace Agreement Day"],
    ["n", "SPLA Day"],
    ["n", "Day of King Amador"],
    ["n", "Agricultural Reform Day"],
    ["n", "São Tomé Day"],
    ["n", "Celebrations of San Salvador"],
    ["n", "Sint Maarten Day"],
    ["E", "Gregorian Easter Sunday"],
    ["E", "Julian Easter Sunday"],
    ["n", "Tishreen Liberation War Day"],
    ["n", "Birthday of Late King Sobhuza"],
    ["h", "Commonwealth Day"],
    ["n", "JAGS McCartney Day"],
    ["h", "National Heritage Day"],
    ["n", "Freedom and Democracy Day"],
    ["h", "National Children's Day"],
    ["n", "Makha Bucha"],
    ["n", "Chakri Memorial Day"],
    ["h", "Songkran Festival"],
    ["n", "Coronation Day"],
    ["n", "Visakha Bucha"],
    ["n", "HM Queen Suthida's Birthday"],
    ["n", "HM King Maha Vajiralongkorn's Birthday"],
    ["n", "Asarnha Bucha"],
    ["n", "Buddhist Lent Day"],
    ["n", "HM Queen Sirikit The Queen Mother's Birthday"],
    ["h", "National Mother's Day"],
    ["n", "HM King Bhumibol Adulyadej Memorial Day"],
    ["n", "HM King Chulalongkorn Memorial Day"],
    ["n", "HM King Bhumibol Adulyadej the Great's Birthday"],
    ["h", "National Father's Day"],
    ["n", "HM Queen Sirikit The Queen Mother's Birthday Anniversary"],
    ["h", "International Nowruz Day"],
    ["n", "Tokehega Day"],
    ["n", "Veteran's Day"],
    ["n", "Popular Consultation Day"],
    ["h", "National Women's Day"],
    ["n", "Day of Our Lady of Immaculate Conception and Timor-Leste Patroness"],
    ["h", "Constitution and State Flag Day"],
    ["n", "International Neutrality Day"],
    ["n", "Evacuation Day"],
    ["n", "Birthday of the Reigning Sovereign of Tonga"],
    ["n", "Birthday of the Heir to the Crown of Tonga"],
    ["n", "Anniversary of the Coronation of HM King George Tupou I"],
    ["n", "National Sovereignty and Children's Day"],
    ["n", "Labor and Solidarity Day"],
    ["n", "Commemoration of Atatürk, Youth and Sports Day"],
    ["n", "Democracy and National Unity Day"],
    ["n", "Spiritual Baptist Liberation Day"],
    ["n", "Indian Arrival Day"],
    ["n", "African Emancipation Day"],
    ["n", "Tuvalu Day"],
    ["n", "Founding Day of the Republic of China"],
    ["n", "Peace Memorial Day"],
    ["n", "Confucius' Birthday"],
    ["n", "Taiwan Restoration and Guningtou Victory Memorial Day"],
    ["n", "Zanzibar Revolution Day"],
    ["n", "The Sheikh Abeid Amani Karume Day"],
    ["n", "Union Celebrations"],
    ["n", "The Mwalimu Nyerere Day and Climax of the Uhuru Torch Race"],
    ["n", "NRM Liberation Day"],
    ["n", "Archbishop Janani Luwum Day"],
    ["n", "Uganda Martyrs' Day"],
    ["h", "Independence Declaration Day"],
    ["n", "Day of Memory and Honor"],
    ["h", "Teachers and Instructors Day"],
    ["n", "Solemnity of Mary, Mother of God"],
    ["n", "Anniversary of the Foundation of Vatican City"],
    ["h", "Saint Joseph the Worker's Day"],
    ["n", "Solemnity of Pentecost"],
    ["n", "Solemnity of Holy Trinity"],
    ["n", "Corpus Domini"],
    ["n", "Saints Peter and Paul's Day"],
    ["n", "Assumption of Mary Day"],
    ["n", "Name Day of the Holy Father"],
    ["n", "Saint John the Evangelist's Day"],
    ["h", "National Workers' Day"],
    ["n", "National Spiritual Baptist Day"],
    ["h", "Declaration of Independence"],
    ["n", "Battle of Carabobo"],
    ["n", "Birthday of Simon Bolivar"],
    ["n", "Day of Indigenous Resistance"],
    ["n", "Lavity Stoutt's Birthday"],
    ["n", "Virgin Islands Day"],
    ["n", "Emancipation Monday"],
    ["n", "Emancipation Tuesday"],
    ["n", "Emancipation Wednesday"],
    ["n", "Heroes and Foreparents Day"],
    ["n", "The Great March of 1949 and Restoration Day"],
    ["n", "Three Kings Day"],
    ["n", "Presidents' Day"],
    ["n", "Transfer Day"],
    ["n", "Holy Thursday"],
    ["n", "Columbus Day and Puerto Rico Friendship Day"],
    ["n", "Liberty Day"],
    ["h", "Lunar New Year's Eve"],
    ["n", "Hung Kings' Commemoration Day"],
    ["n", "Liberation Day/Reunification Day"],
    ["n", "Vietnam Cultural Day"],
    ["n", "Father Lini Day"],
    ["n", "Custom Chief's Day"],
    ["n", "Feast of Saint Peter Chanel"],
    ["n", "Saints Peter and Paul Day"],
    ["n", "Human Rights Day"],
    ["n", "Youth Day"],
    ["h", "Heritage Day"],
    ["n", "Day of Reconciliation"],
    ["h", "Day of Goodwill"],
    ["n", "Kenneth Kaunda Day"],
    ["n", "Africa Freedom Day"],
    ["n", "National Day of Prayer and Christian Heritage"],
    ["n", "Robert Gabriel Mugabe National Youth Day"],
    ["n", "Zimbabwe Heroes' Day"],
    ["n", "Defense Forces Day"],
    ["n", "Munhumutapa Day"],
]
# Country -> "index:MMDD" (every year) or "index:YYMMDD,..."; ~ = the date is an estimate (moon sighting).
HOLIDAYS = {
    "AD": "0:0101 1:0106 2:260216,270208,280228,290212,300304,310224,320209 3:0314 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 7:260525,270517,280605,290521,300610,310602,320517 8:0815 9:0908 10:1101 11:1208 12:1225 13:1226",
    "AE": "0:0101 14:260319,270309~,280226~,290214~,300204~,310124~,320114~ 15:260526,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 17:260615,270606~,280525~,290514~,300503~,310423~,320411~ 18:260828,270814~,280803~,290724~,300713~,310702~,320620~ 19:1202",
    "AF": "20:0215 21:260218~,270208~,280128~,290116~,300105~,301226~,311215~,321204~ 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 22:0428 15:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 23:260815,270815,280814,290814,300815,310815,320814 24:0819 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 25:0831",
    "AG": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:260504,270503,280501,290507,300506,310505,320503 7:260525,270517,280605,290521,300610,310602,320517 26:260803,270802,280807,290806,300805,310804,320802 27:260804,270803,280808,290807,300806,310805,320803 28:1101 29:1209 12:1225 30:1226",
    "AI": "0:0101 31:0302 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 6:0501 7:260525,270517,280605,290521,300610,310602,320517 33:0530 34:260615,270621,280619,290618,300617,310616,320621 35:260803,270802,280807,290806,300805,310804,320802 36:260806,270805,280810,290809,300808,310807,320805 3:260807,270806,280811,290810,300809,310808,320806 37:1219 12:1225 30:1226",
    "AL": "0:0101 38:0314 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 39:0322 40:260405,270328,280416,290401,300421,310413,320328 41:260412,270502,290408,300428,320502 42:0501 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 43:0905 44:1122 45:1128 20:1129 46:1208 12:1225",
    "AM": "0:0101 47:0106 48:0127 49:0128 50:0308 51:0424 6:0501 52:0509 53:0528 3:0705 28:0921 54:1231",
    "AO": "0:0101 55:0204 56:260217,270209,280229,290213,300305,310225,320210 57:0308 58:0323 4:260403,270326,280414,290330,300419,310411,320326 59:0404 60:0501 61:0917 62:1102 63:1111 64:1225",
    "AQ": "0:0101 65:260621,270621,280620,290621,300621,310621,320620 66:1201 12:1225",
    "AR": "0:0101 26:260216,270208,280228,290212,300304,310224,320209 27:260217,270209,280229,290213,300305,310225,320210 67:0324 68:260402,270325,280413,290329,300418,310410,320325 69:0402 4:260403,270326,280414,290330,300419,310411,320326 6:0501 70:0525 71:260615,270621,280617,290617,300617,310616,320621 72:0620 28:0709 73:260817,270816,280821,290820,300817,310817,320816 74:261012,271011,281016,291015,301012,311012,321011 75:261123,271120,281120,291119,301118,311124,321120 11:1208 12:1225",
    "AS": "0:0101 76:260119,270118,280117,290115,300121,310120,320119 77:260216,270215,280221,290219,300218,310217,320216 78:0417 79:260525,270531,280529,290528,300527,310526,320531 80:0619 28:0704 81:0716 6:260907,270906,280904,290903,300902,310901,320906 82:261011,271010,281008,291014,301013,311012,321010 83:261012,271011,281009,291008,301014,311013,321011 84:1111 85:261126,271125,281123,291122,301128,311127,321125 12:1225",
    "AT": "0:0101 1:0106 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 87:260604,270527,280615,290531,300620,310612,320527 8:0815 19:1026 10:1101 11:1208 12:1225 13:1226",
    "AU": "0:0101 88:0126 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 89:0425 12:1225 30:1226",
    "AW": "0:0101 90:0125 91:260216,270208,280228,290212,300304,310224,320209 92:0318 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 93:260427,270427,280427,290427,300427,310426,320427 6:0501 86:260514,270506,280525,290510,300530,310522,320506 12:1225",
    "AX": "0:0101 1:0106 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 94:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 96:0609 97:260619,270625,280623,290622,300621,310620,320625 98:260620,270626,280624,290623,300622,310621,320626 10:261031,271106,281104,291103,301102,311101,321106 28:1206 99:1224 12:1225",
    "AZ": "0:0101 100:0120 50:0308 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 101:0320 102:0509 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 28:0528 103:0615 104:0626 105:1108 106:1109 107:1231",
    "BA": "0:0101 108:0107 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 109:260405,270328,280416,290401,300421,310413,320328 110:260410,270430,280414,290406,300426,310411,320430 111:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 112:1225",
    "BB": "0:0101 113:0121 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 114:0428 94:0501 7:260525,270517,280605,290521,300610,310602,320517 115:0801 116:260803,270802,280807,290806,300805,310804,320802 28:1130 12:1225 30:1226",
    "BD": "117:260204,270124,280113~,290101~,291222~,301211~,311201~,321119~ 118:0221 119:260317,270307,280224~,290212~,300201~,310122~,320111~,321231~ 120:260320,270305,280225~,290209~,300201~,310117~,320109~,321231~ 14:260321,270310,280227~,290215~,300205~,310125~,320115~ 28:0326 121:0414 94:0501 16:260528,270517,280506~,290425~,300414~,310403~,320323~ 122:260626,270616,280604~,290524~,300513~,310503~,320421~ 123:0805 18:260826,270815,280804~,290725~,300714~,310703~,320621~ 124:1107 105:1216 12:1225",
    "BE": "0:0101 32:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 19:0721 8:0815 10:1101 125:1111 12:1225",
    "BF": "0:0101 126:0103 57:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 28:0805 8:0815 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 100:1031 10:1101 127:1211 12:1225",
    "BG": "0:0101 20:0303 4:260410,270430,280414,290406,300426,310411,320430 128:260411,270501,280415,290407,300427,310412,320501 129:260412,270502,280416,290408,300428,310413,320502 130:0501 131:0506 132:0524 133:0906 28:0922 99:1224 12:1225",
    "BH": "0:0101 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 6:0501 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616,270606~,280525~,290514~,300503~,310423~,320411~ 122:260625,270614~,280602~,290522~,300511~,310501~,320419~ 18:260825,270814~,280803~,290724~,300713~,310702~,320620~ 19:1216",
    "BI": "0:0101 134:0205 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 135:0406 111:0501 86:260514,270506,280525,290510,300530,310522,320506 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 136:0608 28:0701 8:0815 137:1013 138:1021 10:1101 12:1225",
    "BJ": "0:0101 139:260108,270107,280113,290111,300110,310109,320108 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 19:0801 8:0815 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 10:1101 12:1225",
    "BL": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0714 8:0815 140:1009 10:1101 125:1111 12:1225",
    "BM": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 141:260522,270528,280526,290525,300524,310523,320528 114:260615,270621,280619,290618,300617,310616,320621 115:260730,270729,280803,290802,300801,310731,320729 142:260731,270730,280804,290803,300802,310801,320730 6:260907,270906,280904,290903,300902,310901,320906 143:1111 12:1225 30:1226",
    "BN": "0:0101 144:260117,270106~,271226~,281214~,291204~,301123~,311113~,321101~ 145:260217,270206,280126,290213,300203,310123,320211 21:260219,270208~,280128~,290116~,300106~,301226~,311216~,321204~ 19:0223 146:260307,270224~,280213~,290201~,300122~,310111~,320101~,321220~ 14:260321,270310~,280227~,290215~,300204~,310125~,320114~ 16:260527,270517~,280505~,290425~,300414~,310403~,320322~ 104:0531 17:260617,270606~,280526~,290515~,300504~,310423~,320412~ 147:0715 18:260825,270815~,280804~,290724~,300713~,310702~,320621~ 12:1225",
    "BO": "0:0101 148:0122 2:260216,270208,280228,290212,300304,310224,320209 4:260403,270326,280414,290330,300419,310411,320326 6:0501 87:260604,270527,280615,290531,300620,310612,320527 149:0621 28:0806 150:1017 62:1102 12:1225",
    "BQ": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 93:260427,270427,280427,290427,300427,310426,320427 6:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 12:1225",
    "BR": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 151:0421 152:0501 28:0907 153:1012 62:1102 154:1115 155:1120 12:1225",
    "BS": "0:0101 156:0110 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 7:260525,270517,280605,290521,300610,310602,320517 157:260605,270604,280602,290601,300607,310606,320604 28:0710 115:260803,270802,280807,290806,300805,310804,320802 114:261012,271011,281009,291008,301014,311013,321011 12:1225 30:1226",
    "BT": "158:0102 159:260119,270108,280127,290115,300104,310123,320113 160:260218,270207,280226,290214,300203,310222,320212 161:0221 162:260426,270416,280504,290423,300512,310502,320420 163:0502 164:260531,270520,280607,290527,300615,310605,320525 165:260624,270613,280701,290621,300710,310630,320618 166:260718,270806,280725,290715,300803,310723,320711 167:260923,270924,280923,290923,300923,310924,320923 168:261021,271009~,280927~,291016~,301006~,311025~,321014~ 169:1101 170:261101,271120,281109,291029,301117,311106,321025 171:1111 19:1217",
    "BW": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 172:0701 173:260720,270719,280717,290716,300715,310721,320719 174:0930 12:1225 30:1226",
    "BY": "0:0101 108:0107 50:0308 175:260405,270328,280416,290401,300421,310413,320328 176:260412,270502,290408,300428,320502 177:260421,270511,280425,290417,300507,310422,320511 6:0501 105:0509 178:0703 179:1107 112:1225",
    "BZ": "0:0101 180:0115 181:260309,300309 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 5:260405,270328,280416,290401,300421,310413,320328 6:0501 115:260801 182:260910,270910,290910,300910,310910,320910 28:260921,270921,280921,290921,300921,320921 183:261012,301012 184:261119,271119,291119,301119,311119,321119 12:1225 30:261226,281226,291226,301226,311226",
    "CA": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 185:0701 6:260907,270906,280904,290903,300902,310901,320906 12:1225",
    "CC": "0:0101 88:0126 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 186:0406 5:260405,270328,280416,290401,300421,310413,320328 89:0425 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 34:260608,270614,280612,290611,300610,310609,320614 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 12:1225 30:1226",
    "CD": "0:0101 100:0104 187:0116 188:0117 189:0406 6:0501 190:0517 28:0630 191:0801 192:0802 12:1225",
    "CF": "0:0101 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 193:0329 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 194:0630 28:0813 8:0815 10:1101 19:1201 12:1225",
    "CG": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 195:0610 19:0815 10:1101 53:1128 12:1225",
    "CH": "0:0101 86:260514,270506,280525,290510,300530,310522,320506 19:0801 12:1225",
    "CI": "0:0101 14:260320,270309,280226,290214,300204,310124,320114 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 16:260527,270516,280505,290424,300413,310402,320322 28:0807 8:0815 10:1101 196:1115 12:1225",
    "CK": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 89:0425 197:260601,270607,280605,290604,300603,310602,320607 198:260703,270702,280707,290706,300705,310704,320702 3:0804 199:1026 12:1225 30:1226",
    "CL": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 6:0501 200:0521 201:260621,270621,280620,290620,300621,310621,320620 202:260629,270628,280626,290702,300629,310629,320628 203:0716 8:0815 28:0918 49:0919 204:261012,271011,281009,291015,301012,311012,321011 205:261031,271031,281027,291102,301031,311031,321031 10:1101 11:1208 12:1225",
    "CM": "0:0101 206:0211 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 6:0501 86:260514,270506,280525,290510,300530,310522,320506 19:0520 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 8:0815 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 12:1225",
    "CN": "0:0101 207:260216,270205,280125,290212,300202,310122,320210 208:260217,270206,280126,290213,300203,310123,320211 209:260405,270405,280404,290404,300405,310405,320404 6:0501 210:260619,270609,280528,290616,300605,310624,320612 211:260925,270915,281003,290922,300912,311001,320919 19:1001",
    "CO": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 6:0501 202:260629 28:0720 212:0807 83:261012 11:1208 12:1225 10:271101,321101 213:290319 214:290709 215:301111 1:310106",
    "CR": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 216:0411 111:0501 217:0725 218:0815 28:0915 12:1225",
    "CU": "20:0101 105:0102 4:260403,270326,280414,290330,300419,310411,320326 42:0501 219:0725 220:0726 28:1010 12:1225 54:1231",
    "CV": "0:0101 221:0113 114:0120 222:260218,270210,280301,290214,300306,310226,320211 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 152:0501 223:0601 63:0705 8:0815 10:1101 12:1225",
    "CW": "0:0101 26:260216,270208,280228,290212,300304,310224,320209 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 93:260427,270427,280427,290427,300427,310426,320427 6:0501 86:260514,270506,280525,290510,300530,310522,320506 92:0702 224:1010 12:1225",
    "CX": "0:0101 88:0126 208:260217,270206,280126,290213,300203,310123,320211 6:260316,270315,280320,290319,300318,310317,320315 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 89:0425 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 225:261005,271004,281002,291001,301007,311006,321004 12:1225 30:1226",
    "CY": "0:0101 1:0106 226:260223,270315,280228,290219,300311,310224,320315 227:0325 228:0401 4:260410,270430,280414,290406,300426,310411,320430 32:260412,270502,280416,290408,300428,310413,320502 6:0501 7:260601,270621,280605,290528,300617,310602,320621 229:0815 230:1001 231:1028 12:1225",
    "CZ": "232:0101 0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 233:0705 234:0706 235:0928 236:1028 237:1117 99:1224 12:1225",
    "DE": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 238:1003 12:1225",
    "DJ": "0:0101 144:260116~,270105~,271225~,281214~,291203~,301123~,311112~,321101~ 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 6:0501 15:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 28:0627 239:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 12:1225",
    "DK": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 12:1225",
    "DM": "0:0101 26:260216,270208,280228,290212,300304,310224,320209 27:260217,270209,280229,290213,300305,310225,320210 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:260504,270503,280501,290507,300506,310505,320503 7:260525,270517,280605,290521,300610,310602,320517 115:260803,270802,280807,290806,300805,310804,320802 28:1103 240:1104 12:1225 30:1226",
    "DO": "0:0101 1:260105,270104,280110,290106,300106,310106,320105 241:0121 242:260126,270125,280124,290129,300126,310126,320126 63:0227 4:260403,270326,280414,290330,300419,310411,320326 6:260504,270501,280501,290430,300429,310505,320501 87:260604,270527,280615,290531,300620,310612,320527 243:260816,270816,280816,290820,300819,310816,320816 244:0924 3:261109,271106,281106,291105,301104,311110,321106 12:1225",
    "DZ": "0:0101 245:0112 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 6:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 122:260625~,270615~,280603~,290523~,300512~,310502~,320420~ 28:0705 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 126:1101",
    "EC": "0:0101 2:260216,270208,280228,290212,300304,310224,320209 4:260403,270326,280414,290330,300419,310411,320326 6:0501 246:0524 247:0810 248:1009 62:1102 249:1103 12:1225",
    "EE": "0:0101 28:0224 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 94:0501 95:260524,270516,280604,290520,300609,310601,320516 105:0623 98:0624 250:0820 99:1224 12:1225",
    "EG": "251:0107 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 101:260413,270503,280417,290409,300429,310414,320503 252:260425,300425,310425 6:260501,270501,310501,320501 15:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 253:260723,270723,320723 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 17:280525~,300503~ 254:280630,290630 104:281006,291006 255:290125,300125,310125",
    "EH": "256:0227 257:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 258:0510 259:0520 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 100:0609 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 260:0617 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 261:1012",
    "ER": "0:0101 262:0107 1:260119,270119,280120,290119,300119,310119,320120 50:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260410,270430,280414,290406,300426,310411,320430 176:260412,270502,280416,290408,300428,310413,320502 42:0501 28:0524 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 100:0620 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 126:0901 263:260911,270912,280911,290911,300911,310912,320911 264:260927,270928,280927,290927,300927,310928,320927",
    "ES": "0:0101 1:260106,270106,280106,290106,310106,320106 4:260403,270326,280414,290330,300419,310411,320326 6:0501 8:260815,280815,290815,300815,310815 19:261012,271012,281012,291012,301012,321012 11:261208,271208,281208,291208,311208,321208 12:1225 10:271101,281101,291101,301101,311101,321101 3:271206,281206,291206,301206,311206,321206",
    "ET": "12:0107 1:260119,270119,280120,290119,300119,310119,320120 265:0302 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260410,270430,280414,290406,300426,310411,320430 32:260412,270502,280416,290408,300428,310413,320502 42:0501 266:0505 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 263:260911,270912,280911,290911,300911,310912,320911 267:260927,270928,280927,290927,300927,310928,320927",
    "FI": "0:0101 1:0106 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 94:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 97:260619,270625,280623,290622,300621,310620,320625 98:260620,270626,280624,290623,300622,310621,320626 10:261031,271106,281104,291103,301102,311101,321106 28:1206 99:1224 12:1225",
    "FJ": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 268:260404,270327,280415,290331,300420,310412,320327 5:260405,270328,280416,290401,300421,310413,320328 269:260515,270517,280515,290514,300513,310512,320517 270:260529,270528,280526,290525,300531,310530,320528 18:260824,270814~,280803~,290724~,300713~,310702~,320620~ 271:1010 272:261108,271029~,281017~,291105~,301026~,311114~,321102~ 12:1225 30:1226",
    "FK": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 20:0614 273:261005,271004,281002,291001,301007,311006,321004 34:1114 12:1225 30:1226",
    "FM": "0:0101 274:0331 275:0510 276:1024 28:1103 277:1111 278:1123 12:1225",
    "FO": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 279:260501,270423,280512,290427,300517,310509,320423 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 280:0729 99:1224 12:1225 54:1231",
    "FR": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0714 8:0815 10:1101 125:1111 12:1225",
    "GA": "0:0101 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 32:260405,270328,280416,290401,300421,310413,320328 281:0417 6:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 8:0815 28:0816 20:0830 10:1101 12:1225",
    "GB": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 94:260504,270503,280501,290507,300506,310505,320503 12:1225 30:1226",
    "GD": "0:0101 28:0207 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 7:260525,270517,280605,290521,300610,310602,320517 87:260604,270527,280615,290531,300620,310612,320527 115:0801 26:260810,270809,280814,290813,300812,310811,320809 27:260811,270810,280815,290814,300813,310812,320810 61:1019 85:1025 12:1225 30:1226",
    "GE": "0:0101 12:0107 1:0119 218:0303 57:0308 261:0409 4:260410,270430,280414,290406,300426,310411,320430 128:260411,270501,280415,290407,300427,310412,320501 32:260412,270502,280416,290408,300428,310413,320502 282:0509 283:0512 284:0517 28:0526 229:0828 285:1014 286:1123",
    "GF": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 140:0610 19:0714 8:0815 10:1101 125:1111 12:1225",
    "GG": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 20:0509 12:1225 30:1226",
    "GH": "0:0101 3:0107 28:0306 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 287:260321,270310~,280227~,290215~,300205~,310125~,320115~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 53:0701 288:0921 289:261204,271203,281201,291207,301206,311205,321203 12:1225 30:1226",
    "GI": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 290:0428 94:0501 34:260615,270614,280612,290611,300610,310616,320614 291:0910 12:1225 30:1226",
    "GL": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 279:260501,270423,280512,290427,300517,310509,320423 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 12:1225",
    "GM": "0:0101 28:0218 119:260316~,270306~,280223~,290211~,300131~,310121~,320110~,321230~ 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 292:0525 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 122:260625~,270615~,280603~,290523~,300512~,310502~,320420~ 293:0722 8:0815 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 12:1225 30:1226",
    "GN": "0:0101 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 5:260405,270328,280416,290401,300421,310413,320328 6:0501 294:0525 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 8:0815 28:1002 12:1225",
    "GP": "0:0101 295:260312,270304,280323,290308,300328,310320,320304 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 140:0527 19:0714 296:0721 8:0815 10:1101 125:1111 12:1225",
    "GQ": "0:0101 57:0308 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 111:0501 297:0525 87:260604,270527,280615,290531,300620,310612,320527 173:0605 104:0803 3:0815 63:1012 11:1208 12:1225",
    "GR": "0:0101 1:0106 226:260223,270315,280228,290219,300311,310224,320315 28:0325 4:260410,270430,280414,290406,300426,310411,320430 5:260412,270502,280416,290408,300428,310413,320502 6:0501 7:260601,270621,280605,290528,300617,310602,320621 229:0815 231:1028 12:1225 298:1226",
    "GS": "0:0101 299:0117 4:260403,270326,280414,290330,300419,310411,320326 20:0425 300:0520 301:0621 302:1030 12:1225 30:1226",
    "GT": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 6:0501 49:260629,270628,280703,290702,300701,310630,320628 8:0815 28:0915 126:1020 10:1101 12:1225",
    "GU": "0:0101 76:260119,270118,280117,290115,300121,310120,320119 77:260216,270215,280221,290219,300218,310217,320216 303:260302,270301,280306,290305,300304,310303,320301 4:260403,270326,280414,290330,300419,310411,320326 79:260525,270531,280529,290528,300527,310526,320531 80:0619 28:0704 304:0721 6:260907,270906,280904,290903,300902,310901,320906 62:1102 84:1111 85:261126,271125,281123,291122,301128,311127,321125 305:1208 12:1225",
    "GW": "0:0101 61:0120 306:0123 57:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 32:260405,270328,280416,290401,300421,310413,320328 152:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 307:0803 28:0924 12:1225",
    "GY": "0:0101 53:0223 308:260303,270322,280311,290301,300320,310309,320327 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 309:0505 28:0526 16:260528~,270517~,280506~,290425~,300414~,310403~,320323~ 310:260706,270705,280703,290702,300701,310707,320705 115:0801 18:260826~,270815~,280804~,290725~,300714~,310703~,320621~ 272:261108,271029,281017,291105,301026,311114,321102 12:1225",
    "HK": "0:0101 208:260217,270206,280126,290213,310123,320211 209:260405,270405,280404,290404,300405,310405,320404 5:260405,270328,280416,290401,300421,310413,320328 6:0501 311:260524,270513,280502,290520,300509,310528,320516 210:260619,270609,280528,290616,300605,310624,320612 312:0701 19:1001 313:261018,271008,281026,291016,301005,311024,321012 12:1225 4:280414,290330,300419,310411,320326",
    "HN": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 314:0414 6:0501 28:0915 315:261007,271006,281004,291003,301002,311001,321006 12:1225",
    "HR": "0:0101 1:0106 32:260405,270328,280416,290401,300421,310413,320328 6:0501 235:0530 87:260604,270527,280615,290531,300620,310612,320527 316:0622 317:0805 8:0815 10:1101 143:1118 12:1225 13:1226",
    "HT": "63:0101 0:0101 318:0102 2:260215,270207,280227,290211,300303,310223,320208 319:260216,270208,280228,290212,300304,310224,320209 320:260217,270209,280229,290213,300305,310225,320210 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 321:0501 322:0518 87:260604,270527,280615,290531,300620,310612,320527 8:0815 323:1017 10:1101 324:1102 104:1118 325:1118 12:1225",
    "HU": "0:0101 19:260315,261023,270315,271023,280315,281023,290315,291023,300315,301023,310315,311023,320315,321023 4:260403,270326,280414,290330,300419,310411,320326 129:260405,270328,280416,290401,300421,310413,320328 6:0501 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 326:0820 10:1101 99:1224 12:1225",
    "ID": "0:0101 144:260116,270105,271226,281214~,291204~,301123~,311113~,321101~ 145:260217,270206,280126~,290213~,300203~,310123~,320211~ 327:260319,270308,280326,290315,300305,310324,320312 14:260321,270310,280227~,290215~,300204~,310125~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 111:0501 86:260514,270506,280525,290510,300530,310522,320506 16:260527,270517,280505~,290425~,300414~,310403~,320322~ 328:260531,270520,280509~,290527~,300516~,310604~,320523~ 329:0601 17:260616,270606,280526~,290515~,300504~,310423~,320412~ 28:0817 18:260825,270815,280804~,290724~,300713~,310702~,320621~ 12:1225",
    "IE": "0:0101 330:260202,270201,280207,290205,300201,310203,320202 331:0317 5:260405,270328,280416,290401,300421,310413,320328 12:1225 13:1226",
    "IL": "332:260402,270422,280411,290331,300418,310408,320327 333:260408,270428,280417,290406,300424,310414,320402 28:260422,270512,300508 334:260522,270611,280531,290520,300607,310528,320516 335:260912,271002,280921,290910,300928,310918,320906 336:260921,271011,280930,290919,301007,310927,320915 337:260926,271016,281005,290924,301012,311002,320920 338:261003,271023,281012,291001,301019,311009,320927",
    "IM": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 94:260504,270503,280501,290507,300506,310505,320503 339:260706,270705,280705,290705,300705,310707,320705 12:1225 30:1226",
    "IN": "53:0126 308:260304,270323,280311,290301,300320,310309,320327 14:260321,270310,280227~,290215~,300205~,310125~,320115~ 340:260326,270415,280403,300412,310401,320419 341:260331,270419,280407,290426,300416,310405,320423 4:260403,270326,280414,290330,300419,310411,320326 342:0414 343:260501,270520,280508,290527,300517,310507,320525 16:260527,270517,280506~,290425~,300414~,310403~,320323~ 122:260626,270616,280604~,290524~,300513~,310503~,320421~ 28:0815 18:260826,270815,280804~,290725~,300714~,310703~,320621~ 344:260904,270825,280813,290901,300821,310810,320828 345:1002 346:261020,271009,280927,291016,301006,311025,321014 272:261108,271029,281017,291105,301026,311114,321102 347:261124,271114,281102,291121,301110,311128,321117 348:1225 349:270306,280223,290211,300302,310220,320310",
    "IQ": "0:0101 49:0106 350:0316 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 351:0321 6:0501 15:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 352:260604~,270524~,280513~,290502~,300421~,310410~,320330~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 122:260625~,270615~,280603~,290523~,300512~,310502~,320420~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~",
    "IR": "353:260103,261223,271212~,281201~,291120~,301110~,311030~,321019~ 144:260117,270106~,271226~,281215~,291204~,301124~,311113~,321102~ 354:260204,270124~,280113~,290101~,291222~,301211~,311201~,321119~ 355:260211,270211,280211,290210,300210,310211,320211 356:260311,270301~,280218~,290206~,300126~,310116~,320105~,321225~ 357:260320,270320,280319,290319,300319,310320,320319 14:260321,270310~,280227~,290215~,300205~,310125~,320115~ 351:260321,270321,280320,290320,300321,310321,320320 358:260401,270401,280331,290331,300401,310401,320331 359:260402,270402,280401,290401,300402,310402,320401 360:260414,270403~,280322~,290311~,300301~,310218~,320208~ 16:260527,270517~,280506~,290425~,300414~,310403~,320323~ 361:260604,270604,280603,290603,300604,310604,320603 352:260604,270525~,280514~,290503~,300422~,310411~,320331~ 362:260605,270605,280604,290604,300605,310605,320604 363:260624,270615~,280603~,290523~,300512~,310502~,320420~ 122:260625,270616~,280604~,290524~,300513~,310503~,320421~ 364:260804,270725~,280714~,290703~,300622~,310611~,320530~ 365:260812,270802~,280722~,290711~,300630~,310619~,320607~ 366:260813,270803~,280723~,290713~,300702~,310621~,320609~ 367:260821,270811~,280731~,290721~,300710~,310629~,320617~ 368:260830,270820~,280809~,290730~,300719~,310708~,320626~ 369:261113,271103~,281022~,291012~,301002~,310921~,320909~",
    "IS": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 370:260423,270422,280420,290419,300425,310424,320422 6:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 19:0617 371:260803,270802,280807,290806,300805,310804,320802 12:1225",
    "IT": "0:0101 1:0106 32:260405,270328,280416,290401,300421,310413,320328 20:0425 6:0501 53:0602 372:0815 373:1004 10:1101 261:261101,271107,281105,291104,301103,311102,321107 11:1208 12:1225 13:1226",
    "JE": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 20:260509,280509,290509,300509,310509 12:1225 30:1226",
    "JM": "0:0101 222:260218,270210,280301,290214,300306,310226,320211 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 374:0523 115:0801 28:0806 114:261019,271018,281016,291015,301021,311020,321018 12:1225 30:1226",
    "JO": "0:0101 144:260116~,270105~,271225~,281214~,291203~,301123~,311112~,321101~ 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 6:0501 28:0525 15:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 12:1225",
    "JP": "0:0101 375:260112,270111,280110,290108,300114,310113,320112 376:0211 377:0223 378:260320,270321,280320,290320,300320,310321,320320 379:0429 3:0503 380:0504 381:0505 382:260720,270719,280717,290716,300715,310721,320719 383:0811 384:260921,270920,280918,290917,300916,310915,320920 385:260923,270923,280922,290923,300923,310923,320922 386:261012,271011,281009,291008,301014,311013,321011 387:1103 388:1123",
    "KE": "0:0101 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 389:0601 390:1010 391:1020 392:1212 12:1225 30:1226",
    "KG": "0:0101 393:0102 12:0107 57:0308 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 394:0321 6:0501 395:0502 3:0505 105:0509 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 28:0831",
    "KH": "396:0101 397:0107 398:0308 399:260414,270414,280413,290414,300414,310414,320413 111:0501 400:260501,270520,280508,290427,300516,310505,320523 401:260505,270524,280512,290501,300520,310509,320527 402:0514 403:0618 3:0924 404:261010,270929,280917,291006,300925,311014,321003 405:1015 406:1029 63:1109 407:261123,271112,281031,291119,301108,311127,321116 408:1229",
    "KI": "0:0101 57:0308 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 409:0419 410:0711 411:0712 412:0715 413:0716 206:0805 414:1209 12:1225 30:1226",
    "KM": "0:0101 415:0217 14:260319~,270309~,280226~,290214~,300203~,310124~,320113~ 111:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 28:0706 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 416:1112",
    "KN": "56:0101 417:0102 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:260504,270503,280501,290507,300506,310505,320503 7:260525,270517,280605,290521,300610,310602,320517 115:260803,270802,280807,290806,300805,310804,320802 418:260804,270803,280808,290807,300806,310805,320803 114:0916 28:0919 12:1225 30:1226",
    "KP": "0:0101 419:0208 420:0216 421:260217,270207,280127,290213,300203,310123,320211 422:260303,270221,280210,290227,300217,310206,320225 57:0308 423:260405,270405,280404,290404,300405,310405,320404 424:0415 425:0425 42:0501 426:0606 427:0727 20:0815 428:0825 206:0828 429:0909 430:260925,270915,281003,290922,300912,311001,320919 431:1010 218:1116 432:1227",
    "KR": "0:0101 421:260217,270207,280127,290213,300203,310123,320211 433:0301 6:0501 381:0505 434:260524,270513,280502,290520,300509,310528,320516 79:0606 3:0717 20:0815 430:260925,270915,281003,290922,300912,311001,320919 435:1003 436:1009 12:1225",
    "KW": "0:0101 144:260118,270105~,271225~,281214~,291203~,301123~,311112~,321101~ 19:0225 20:0226 14:260319,270309~,280226~,290214~,300204~,310124~,320114~ 15:260526,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616,270606~,280525~,290514~,300503~,310423~,320411~ 18:260827,270814~,280803~,290724~,300713~,310702~,320620~",
    "KY": "0:0101 114:260126,270125,280124,290122,300128,310127,320126 222:260218,270210,280301,290214,300306,310226,320211 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 115:260504,270503,280501,290507,300506,310505,320503 437:260518,270517,280515,290521,300520,310519,320517 34:260622,270621,280619,290618,300617,310623,320621 3:260706,270705,280703,290702,300701,310707,320705 143:261109,271108,281113,291112,301111,311110,321108 12:1225 30:1226",
    "KZ": "0:0101 262:0107 57:0308 351:0321 438:0501 439:0507 105:0509 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 440:0706 53:1025 28:1216 3:270315,280315,290315,300315,310315,320315",
    "LA": "0:0101 398:0308 441:0414 111:0501 442:1202",
    "LB": "0:0101 443:0106 444:0209 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 445:0325 446:260403,270326,280414,290330,300419,310411,320326 110:260410,270430,280414,290406,300426,310411,320430 6:0501 100:260503,270502,280507,290506,300505,310504,320502 447:260510,270509,280514,290513,300512,310511,320509 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 448:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 122:260625~,270615~,280603~,290523~,300512~,310502~,320420~ 8:0815 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 28:1122 12:1225 449:280415,310412",
    "LC": "0:0101 450:0102 28:0222 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 7:260525,270517,280605,290521,300610,310602,320517 87:260604,270527,280615,290531,300620,310612,320527 115:0801 85:261005,271004,281002,291001,301007,311006,321004 19:1213 12:1225 30:1226",
    "LI": "0:0101 1:0106 451:0202 213:0319 32:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 87:260604,270527,280615,290531,300620,310612,320527 19:0815 452:0908 10:1101 11:1208 12:1225 13:1226",
    "LK": "453:260103,270122 454:260115,270115 455:260201,270220 28:260204,270204 456:260215,270306 457:260302,270322 14:260321,270310 458:260401,270420 4:260403,270326 459:260414,270414 42:260501,270501 460:260501,270519 16:260528,270517 461:260530 462:260629,270618 463:260729,270718 18:260826,270815 464:260827,270816 465:260926,270915 466:261025,271015 272:261108,271028 467:261124,271113 468:261223,271213 12:261225,271225",
    "LR": "0:0101 104:0211 469:260311,270310,280308,290314,300313,310312,320310 470:0315 471:260410,270409,280414,290413,300412,310411,320409 472:0514 28:0726 106:0824 85:261105,271104,281102,291101,301107,311106,321104 473:1129 12:1225",
    "LS": "0:0101 474:0311 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 475:0501 86:260514,270506,280525,290510,300530,310522,320506 476:0525 34:0717 28:1004 12:1225 30:1226",
    "LT": "0:0101 477:0216 478:0311 32:260405,270328,280416,290401,300421,310413,320328 42:0501 218:260503,270502,280507,290506,300505,310504,320502 479:260607,270606,280604,290603,300602,310601,320606 480:0624 235:0706 8:0815 10:1101 62:1102 99:1224 12:1225",
    "LU": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 481:0509 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0623 8:0815 10:1101 12:1225 13:1226",
    "LV": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 482:0501 6:0501 483:0504 218:260510,270509,280514,290513,300512,310511,320509 95:260524,270516,280604,290520,300609,310601,320516 97:0623 98:0624 484:1118 99:1224 12:1225 54:1231",
    "LY": "485:0217 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 6:0501 15:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 448:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 486:0814 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 100:0916 20:1023 28:1224",
    "MA": "127:0111 245:0114 14:260320,270310~,280227~,290215~,300205~,310125~,320115~ 6:0501 16:260527,270517~,280506~,290425~,300414~,310403~,320323~ 17:260617,270607~,280526~,290515~,300504~,310424~,320412~ 487:0730 488:0814 126:0820 206:0821 18:260825,270815~,280804~,290725~,300714~,310703~,320621~ 134:1031 489:1106 28:1118",
    "MC": "0:0101 490:0127 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 87:260604,270527,280615,290531,300620,310612,320527 8:0815 10:1101 491:1119 11:1208 12:1225",
    "MD": "0:0101 492:0107 57:0308 129:260412,270502,280416,290408,300428,310413,320502 493:260420,270510,280424,290416,300506,310421,320510 494:0501 481:0509 495:0509 223:0601 496:0827 497:0831 498:1225",
    "ME": "0:0101 6:0501 28:0521 235:0713 499:1113",
    "MF": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 140:0528 19:0714 296:0721 8:0815 10:1101 125:1111 12:1225",
    "MG": "0:0101 50:0308 100:0329 32:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 218:260531,270530,280528,290527,300526,310525,320530 479:260621,270620,280618,290617,300616,310615,320620 28:0626 8:0815 10:1101 53:1211 12:1225",
    "MH": "0:0101 500:0301 4:260403,270326,280414,290330,300419,310411,320326 3:0501 501:260703,270702,280707,290706,300705,310704,320702 502:260904,270903,280901,290907,300906,310905,320903 503:260925,270924,280929,290928,300927,310926,320924 173:1117 410:261204,271203,281201,291207,301206,311205,321203 12:1225",
    "MK": "0:0101 12:0107 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 5:260412,270502,280416,290408,300428,310413,320502 6:0501 233:0524 53:0802 28:0908 504:1011 505:1023 506:1208",
    "ML": "0:0101 104:0120 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 100:0326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 294:0525 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 507:260901~,270821~,280810~,290731~,300720~,310709~,320627~ 508:0922 12:1225",
    "MM": "0:0101 28:0104 509:0212 208:260217,270206,280126,290213,300203,310123,320211 510:260302,270322,280310,290227,300318,310307,320326 511:0302 104:0327 512:0413 513:260430,270520,280508,290427,300516,310505,320524 94:0501 16:260528~,270517~,280506~,290425~,300414~,310403~,320323~ 100:0719 514:260729,270718,280706,290725,300714,310803,320722 515:261025,271014,281002,291021,301010,311030,321018 272:261110,271030,281018,291106,301026,311115,321103 516:261124,271113,281101,291120,301109,311129,321117 19:261204,271123,281111,291130,301119,311209,321127 12:1225 517:270108,271228,281216,300104,301224,320113",
    "MN": "0:0101 145:260218,270207,280226,290214,300203,310222,320212 57:0308 311:260531,270520,280607,290527,300517,310605,320525 381:0601 518:0710 519:261110,271129,281117,291107,301126,311115,321104 53:1126 520:1229",
    "MO": "0:0101 521:260217,270206,280126,290213,300203,310123,320211 209:260405,270405,280404,290404,300405,310405,320404 6:0501 522:1001 313:261018,271008,281026,291016,301005,311024,321012 523:1220",
    "MP": "0:0101 76:260119,270118,280117,290115,300121,310120,320119 77:260216,270215,280221,290219,300218,310217,320216 524:0324 4:260403,270326,280414,290330,300419,310411,320326 79:260525,270531,280529,290528,300527,310526,320531 80:0619 28:0704 6:260907,270906,280904,290903,300902,310901,320906 525:261012,271011,281009,291008,301014,311013,321011 526:1104 84:1111 85:261126,271125,281123,291122,301128,311127,321125 3:1208 12:1225",
    "MQ": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 140:0522 7:260525,270517,280605,290521,300610,310602,320517 19:0714 296:0721 8:0815 10:1101 125:1111 12:1225",
    "MR": "0:0101 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 6:0501 294:0525 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 28:1128",
    "MS": "0:0101 331:0317 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:260504,270503,280501,290507,300506,310505,320503 7:260525,270517,280605,290521,300610,310602,320517 34:260615,270614,280612,290611,300610,310616,320614 527:260708,270714,280712,290711,300710,310709,320714 115:260803,270802,280807,290806,300805,310804,320802 12:1225 30:1226 528:1231",
    "MT": "0:0101 529:0210 530:0319 531:0331 4:260403,270326,280414,290330,300419,310411,320326 152:0501 532:0607 533:0629 534:0815 105:0908 28:0921 535:1208 53:1213 12:1225",
    "MU": "0:0101 140:0201 536:260202,270122,280209,290129,300118,310206,320127 349:260215,270306,280223,290211,300302,310220,320310 537:260217,270206,280126,290213,300203,310123,320211 538:0312 539:260319,270407,280327,290414,300403,310324,320411 14:260321~,270310~,280227~,290215~,300205~,310125~,320115~ 6:0501 8:260815,280815,300815,320815 540:260914,270904,280823,290911,300901,310920,320908 541:1102 272:261108,271029,281017,291105,301026,311114,321102 12:1225 10:271101,291101,311101",
    "MV": "0:0101 21:260218~,270208~,280128~,290116~,300105~,301226~,311215~,321204~ 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 60:0501 15:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 28:0726 19:260814~,270803~,280723~,290713~,300702~,310621~,320609~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 105:1103 53:1111",
    "MW": "0:0101 542:0115 100:0303 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 543:0514 28:0706 218:1015 12:1225 30:1226",
    "MX": "0:0101 3:260202,270201,280207,290205,300204,310203,320202 544:260316,270315,280320,290319,300318,310317,320315 6:0501 28:0916 126:261116,271115,281120,291119,301118,311117,321115 12:1225",
    "MY": "208:260217,270206,280126~,290213~,300203~,310123~,320211~ 14:260321,270310,280227~,290215~,300204~,310125~,320114~ 6:0501 16:260527,270517,280505~,290425~,300414~,310403~,320322~ 328:260531,270520,280509~,290527~,300516~,310506~,320523~ 545:260601,270607,280605,290604,300603,310602,320607 17:260617,270606,280526~,290515~,300504~,310423~,320412~ 239:260825,270815,280804~,290724~,300713~,310702~,320621~ 19:0831 546:0916 12:1225",
    "MZ": "547:0101 548:0203 50:0407 42:0501 63:0625 105:0907 104:0925 549:1004 550:1225",
    "NA": "0:0101 28:0321 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 475:0501 551:0504 86:260514,270506,280525,290510,300530,310522,320506 294:0525 552:0528 548:0826 553:1210 12:1225 550:1226",
    "NC": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0714 8:0815 526:0924 10:1101 125:1111 12:1225",
    "NE": "0:0101 119:260316~,270306~,280223~,290211~,300131~,310121~,320110~,321230~ 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 5:260405,270328,280416,290401,300421,310413,320328 554:0424 111:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 555:0726 556:0803 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 19:1218 12:1225",
    "NF": "0:0101 88:0126 376:0306 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 89:0425 557:0608 34:260615,270614,280612,290611,300617,310616,320614 85:261125,271124,281129,291128,301127,311126,321124 12:1225 30:1226",
    "NG": "0:0101 14:260319,270310~,280227~,290215~,300205~,310125~,320115~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 475:0501 16:260528~,270517~,280506~,290425~,300414~,310403~,320323~ 558:0612 18:260826~,270815~,280804~,290725~,300714~,310703~,320621~ 19:1001 12:1225 30:1226",
    "NI": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 6:0501 218:0530 126:0719 559:0914 28:0915 11:1208 12:1225",
    "NL": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 93:260427,270427,280427,290427,300427,310426,320427 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 12:1225 20:300505",
    "NO": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 3:0517 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 12:1225",
    "NP": "560:0111 561:260115,270115,280115,290114,300114,310115,320115 562:260119,270207,280226,290115,300203,310124,320212 563:260129,270129,280129,290129,300129,310130,320130 349:260215,270306,280223,290211,300302,310220,320310 564:260218,270207,280226,290214,300305,310222,320212 565:260219,270219,280219,290219,300219,310220,320220 566:260302,270321,280310,290228,300319,310308,320326 567:260303,270322,280311,290301,300320,310309,320327 57:0308 14:260321,270310~,280227~,290215~,300205~,310125~,320115~ 340:260327,270415,280403,290422,300412,310401,320419 568:260414,270414,280413,290414,300414,310414,320413 569:260501,270520,280508,290527,300517,310507,320525 111:0501 16:260528,270517~,280506~,290425~,300414~,310403~,320323~ 53:260529,270529,280528,290528,300529,310529,320528 570:260828,270817,280805,290823,300813,310802,320820 571:260904,270825,280813,290901,300821,310810,320828 3:260919,270919,280918,290919,300919,310919,320919 572:261011,270930,280919,291008,300928,311017,321005 573:261018,271006,280925,291013,301003,311022,321011 574:261019,271007,280926,291014,301004,311023,321012 575:261019,271008,280926,291015,301005,311024,321013 576:261020,271009,280927,291016,301006,311025,321014 577:261021,271010,280928,291017,301007,311026,321015 578:261022,271011,280929,291018,301008,311027,321016 579:261108,271029,281017,291105,301026,311114,321102 580:261109,271029,281017,291105,301026,311114,321102 581:261110,271030,281018,291106,301027,311115,321103 582:261110,271030,281018,291106,301027,311115,321103 583:261111,271031,281019,291107,301028,311116,321104 584:261115,271104,281023,291111,301101,311120,321109 12:1225 585:261230,271230,281230,291230,301231,311231,321230",
    "NR": "0:0101 28:0131 57:0308 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 3:0517 586:0701 587:0819 588:0925 589:1026 12:1225",
    "NU": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 89:0425 34:260601,270607,280605,290604,300603,310602,320607 3:1019 590:261026,271025,281023,291022,301028,311027,321025 12:1225 30:1226",
    "NZ": "0:0101 591:0206 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 89:0425 34:260601,270607,280605,290604,300603,310602,320607 592:260710,270625,280714,290706,300621,310711,320702 6:261026,271025,281023,291022,301028,311027,321025 12:1225 30:1226",
    "OM": "593:260115,270111,280111,290111,300111,310111,320111 144:260118,270105~,271225~,281214~,291203~,301123~,311112~,321101~ 14:260319,270308~,280225~,290213~,300202~,310123~,320112~ 16:260526,270515~,280504~,290423~,300412~,310401~,320321~ 17:260618,270606~,280525~,290514~,300503~,310423~,320411~ 18:260827,270814~,280803~,290724~,300713~,310702~,320620~ 19:261125,271120,281120,291120,301120,311120,321120",
    "PA": "0:0101 100:0109 27:260217,270209,280229,290213,300305,310225,320210 4:260403,270326,280414,290330,300419,310411,320326 6:0501 594:1103 595:1105 596:1110 28:1128 218:1208 597:1220 12:1225",
    "PE": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 6:0501 598:0607 202:0629 599:0723 28:0728 600:0729 601:0806 602:0830 603:1008 10:1101 11:1208 604:1209 12:1225",
    "PF": "0:0101 605:0305 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0714 8:0815 10:1101 125:1111 606:1120 12:1225",
    "PG": "0:0101 607:0226 4:260403,270326,280414,290330,300419,310411,320326 268:260404,270327,280415,290331,300420,310412,320327 32:260405,270328,280416,290401,300421,310413,320328 34:0617 608:0723 609:0826 28:0916 12:1225 30:1226",
    "PH": "0:0101 208:260217,270206,280126,290213,300203,310123,320211 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 610:260404,270327,280415,290331,300420,310412,320327 611:0409 6:0501 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 28:0612 612:0821 114:260831,270830,280828,290827,300826,310825,320830 10:1101 62:261102,271102 613:1130 11:1208 99:261224,271224 12:1225 614:1230 54:1231",
    "PK": "615:0205 14:260320,270310~,280227~,290215~,300205~,310125~,320115~ 616:0323 6:0501 16:260526,270517~,280506~,290425~,300414~,310403~,320323~ 617:0528 122:260625,270615~,280603~,290523~,300512~,310502~,320420~ 28:0814 18:260826,270815~,280804~,290725~,300714~,310703~,320621~ 618:1109 619:1225",
    "PL": "0:0101 1:0106 32:260405,270328,280416,290401,300421,310413,320328 19:0501 620:0503 95:260524,270516,280604,290520,300609,310601,320516 87:260604,270527,280615,290531,300620,310612,320527 8:0815 10:1101 63:1111 99:1224 12:1225",
    "PM": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0714 8:0815 10:1101 125:1111 12:1225",
    "PN": "0:0101 557:0123 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 34:260601,270607,280605,290604,300603,310602,320607 621:0702 12:1225 30:1226",
    "PR": "0:0101 1:0106 76:260119,270118,280117,290115,300121,310120,320119 622:260216,270215,280221,290219,300218,310217,320216 115:0322 4:260403,270326,280414,290330,300419,310411,320326 79:260525,270531,280529,290528,300527,310526,320531 80:0619 28:0704 623:0725 6:260907,270906,280904,290903,300902,310901,320906 83:261012,271011,281009,291008,301014,311013,321011 84:1111 624:1119 85:261126,271125,281123,291122,301128,311127,321125 12:1225",
    "PS": "0:0101 108:0107 144:260116,270105,271225,281214,291203,301123,311112,321101 57:0308 14:260320,270309,280226,290214,300204,310124,320114 129:260405,260412,270328,270502,280416,290401,290408,300421,300428,310413,320328,320502 6:0501 16:260527,270516,280505,290424,300413,310402,320322 17:260616,270606,280525,290514,300503,310423,320411 18:260825,270814,280803,290724,300713,310702,320620 28:1115 112:1225",
    "PT": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 531:0425 6:0501 87:260604,270527,280615,290531,300620,310612,320527 625:0610 8:0815 53:1005 10:1101 483:1201 11:1208 12:1225",
    "PW": "0:0101 206:0315 626:0505 173:0601 3:0709 6:260907,270906,280904,290903,300902,310901,320906 28:1001 276:1024 85:261126,271125,281123,291122,301128,311127,321125 550:261127,271126,281124,291123,301122,311128,321126 12:1225 627:281107,321102",
    "PY": "0:0101 628:0301 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 475:0501 63:0515 629:0612 630:260622,270620,280620,290620,300620,310620,320620 631:0815 632:0929 633:1208 12:1225",
    "QA": "634:260210,270209,280208,290213,300212,310211,320210 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 635:1218",
    "RE": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0714 8:0815 10:1101 125:1111 140:1220 12:1225",
    "RO": "0:0101 1:0106 636:0107 637:0124 4:260410,270430,280414,290406,300426,310411,320430 129:260412,270502,280416,290408,300428,310413,320502 6:0501 95:260531,270620,280604,290527,300616,310601,320620 381:0601 229:0815 283:1130 19:1201 12:1225",
    "RS": "0:0101 108:0107 235:0215 4:260410,270430,280414,290406,300426,310411,320430 128:260411,270501,280415,290407,300427,310412,320501 32:260412,270502,280416,290408,300428,310413,320502 6:0501 125:1111",
    "RU": "393:0101 12:0107 439:0223 57:0308 638:0501 105:0509 639:0612 134:1104",
    "RW": "0:0101 61:0201 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 640:0407 6:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 28:0701 20:0704 641:260807,270806,280804,290803,300802,310801,320806 8:0815 12:1225 30:1226",
    "SA": "642:0222 14:260319,270309,280226,290214,300203,310124,320113 15:260526,270515,280504,290423,300412,310401,320321 16:260527,270516,280505,290424,300413,310402,320322 19:0923",
    "SB": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 5:260405,270328,280416,290401,300421,310413,320328 7:260525,270517,280605,290521,300610,310602,320517 34:260619,270618,280616,290615,300614,310620,320618 28:0707 12:1225 643:1226",
    "SC": "0:0101 393:0102 4:260403,270326,280414,290330,300419,310411,320326 268:260404,270327,280415,290331,300420,310412,320327 5:260405,270328,280416,290401,300421,310413,320328 6:0501 87:260604,270527,280615,290531,300620,310612,320527 3:0618 644:0629 8:0815 10:1101 11:1208 12:1225",
    "SD": "28:0101 251:0107 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 645:260412,270502,280416,290408,300428,310413,320502 16:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 12:1225",
    "SE": "0:0101 1:0106 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 94:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 19:0606 98:260620,270626,280624,290623,300622,310621,320626 10:261031,271106,281104,291103,301102,311101,321106 12:1225",
    "SG": "0:0101 208:260217,270206,280126~,290213~,300203~,310123~,320211~ 14:260321,270310,280227~,290215~,300204~,310125~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 6:0501 16:260527,270517,280505~,290425~,300414~,310403~,320322~ 328:260531,270520,280509~,290527~,300516~,310604~,320523~ 19:0809 272:261108,271028,281115,291105,301026,311114,321102 12:1225",
    "SH": "4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 34:261113,271112,281117,291116,301115,311114,321112 12:1225 30:1226",
    "SI": "0:0101 646:0208 32:260405,270328,280416,290401,300421,310413,320328 647:0427 6:0501 95:260524,270516,280604,290520,300609,310601,320516 235:0625 8:0815 205:1031 648:1101 12:1225 649:1226",
    "SJ": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 3:0517 95:260524,270516,280604,290520,300609,310601,320516 7:260525,270517,280605,290521,300610,310602,320517 12:1225",
    "SK": "650:0101 651:0106 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 233:0705 652:0829 10:1101 99:1224 12:1225 282:270508,280508,290508,300508,310508,320508 653:270915,280915,290915,300915,310915,320915",
    "SL": "0:0101 104:0218 57:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 28:0427 60:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 12:1225 30:1226",
    "SM": "0:0101 1:0106 654:0205 655:0325 656:260401,261001,270401,271001,280401,281001,290401,291001,300401,301001,310401,311001,320401,321001 32:260405,270328,280416,290401,300421,310413,320328 475:0501 87:260604,270527,280615,290531,300620,310612,320527 657:0728 8:0815 658:0903 10:1101 659:1102 11:1208 12:1225 13:1226",
    "SN": "0:0101 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 28:0404 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 122:260625~,270615~,280603~,290523~,300512~,310502~,320420~ 660:260801~,270722~,280711~,290630~,300619~,310608~,320527~ 8:0815 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 10:1101 12:1225",
    "SO": "0:0101 144:260116~,270105~,271225~,281214~,291203~,301123~,311112~,321101~ 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 6:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 122:260625~,270615~,280603~,290523~,300512~,310502~,320420~ 28:0626 53:0701 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~",
    "SR": "0:0101 208:260217,270206,280126,290213,300203,310123,320211 308:260303,270322,280311,290328,300319,310309,320327 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 661:0701 662:0809 663:1010 272:261108,271028,281017,291105,301025,311114,321102 28:1125 12:1225",
    "SS": "0:0101 664:0109 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 32:260405,270328,280416,290401,300421,310413,320328 111:0501 665:0516 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 28:0709 100:0730 99:1224 12:1225",
    "ST": "0:0101 666:0104 100:0203 152:0501 28:0712 104:0906 667:0930 668:1221 12:1225",
    "SV": "0:0101 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 6:0501 218:0510 479:0617 669:0806 28:0915 62:1102 12:1225",
    "SX": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 32:260405,270328,280416,290401,300421,310413,320328 93:260427,270427,280427,290427,300427,310426,320427 56:260430,270430,280502,290430,300430,310430,320430 6:0501 86:260514,270506,280525,290510,300530,310522,320506 95:260524,270516,280604,290520,300609,310601,320516 115:260701,270701,280701,290702,300701,310701,320701 3:261012,271011,281009,291008,301014,311013,321011 670:1111 12:1225",
    "SY": "0:0101 126:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 218:0321 671:260405,270328,280416,290401,300421,310413,320328 672:260412,270502,290408,300428,320502 28:0417 6:0501 100:0506 16:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 673:1006 20:1208 12:1225 30:1226",
    "SZ": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 34:0419 106:0425 475:0501 86:260514,270506,280525,290510,300530,310522,320506 674:0722 28:0906 12:1225 30:1226",
    "TC": "0:0101 675:260309,270308,280313,290312,300311,310310,320308 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 676:260525,270531,280529,290528,300527,310526,320531 34:260608,270614,280612,290611,300610,310609,320614 115:0801 643:260830,270829,280827,290826,300825,310824,320829 3:260831,270830,280828,290827,300826,310825,320830 46:260925,270924,280929,290928,300927,310926,320924 677:261012,271011,281009,291008,301014,311013,321011 12:1225 30:1226",
    "TD": "0:0101 57:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 5:260405,270328,280416,290401,300421,310413,320328 6:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 28:0811 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 10:1101 53:1128 678:1201 12:1225",
    "TF": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0714 8:0815 10:1101 125:1111 12:1225",
    "TG": "0:0101 21:260218~,270208~,280128~,290116~,300105~,301226~,311215~,321204~ 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 5:260405,270328,280416,290401,300421,310413,320328 28:0427 6:0501 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 100:0621 8:0815 10:1101 12:1225",
    "TH": "0:0101 679:260110,270109,280108,290113,300112,310111,320110 680:260303,270221,280210,290227,300217,310307,320225 681:0406 682:0413 374:0501 683:0504 684:260531,270520,280508,290527,300516,310604,320523 685:0603 686:0728 687:260729,270718,280706,290725,300714,310802,320722 688:260730,270719,280707,290726,300715,310803,320723 689:260812 690:0812 691:1013 692:1023 693:1205 19:1205 694:1205 3:1210 54:1231 695:270812,280812,290812,300812,310812,320812",
    "TJ": "0:0101 218:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 696:0321 105:0509 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 261:0627 28:0909 3:1106",
    "TK": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 697:0903 12:1225 30:1226",
    "TL": "0:0101 698:0303 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 60:0501 483:0520 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 87:260604,270527,280615,290531,300620,310612,320527 699:0830 10:1101 62:1102 700:1103 46:1112 127:1128 79:1207 701:1208 12:1225 114:1231",
    "TM": "0:0101 57:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 101:0321 702:0518 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 28:0927 79:1006 703:1212",
    "TN": "0:0101 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 28:0320 100:0409 6:0501 15:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 17:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 53:0725 50:0813 18:260825~,270814~,280803~,290724~,300713~,310702~,320620~ 704:1015 126:1217",
    "TO": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 89:0425 705:0704 706:0917 12:1225 30:1226 707:281204 115:290604 3:301104",
    "TR": "0:0101 14:260320,270309,280226,290214,300204,310124,320114 708:0423 709:0501 710:0519 16:260527,270516,280505,290424,300413,310402,320322 711:0715 105:0830 53:1029",
    "TT": "0:0101 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 712:0330 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 713:0530 87:260604,270527,280615,290531,300620,310612,320527 6:0619 714:0801 28:0831 53:0924 272:261108,271028,281115,291105,301026,311114,321102 12:1225 30:1226",
    "TV": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 410:260511,270510,280515,290514,300513,310512,320510 34:260613,270612,280610,290609,300608,310614,320612 46:260803,270802,280807,290806,300805,310804,320802 715:1001 679:261012,271011,281009,291015,301014,311013,321011 12:1225 30:1226",
    "TW": "716:0101 207:260215,270204,280124,290211,300201,310121,320209 208:260217,270206,280126,290213,300203,310123,320211 717:0228 381:0404 209:260405,270405,280404,290404,300405,310405,320404 6:0501 210:260619,270609,280528,290616,300605,310624,320612 211:260925,270915,281003,290922,300912,311001,320919 718:0928 19:1010 719:1025 3:1225",
    "TZ": "0:0101 720:0112 14:260321~,270310~,280227~,290215~,300205~,310125~,320115~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 721:0407 722:0426 42:0501 16:260528~,270517~,280506~,290425~,300414~,310403~,320323~ 511:0808 18:260826~,270815~,280804~,290725~,300714~,310703~,320621~ 723:1014 538:1209 12:1225 30:1226",
    "UG": "0:0101 724:0126 725:0216 50:0308 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 726:0603 61:0609 28:1009 12:1225 30:1226",
    "UK": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 94:260504,270503,280501,290507,300506,310505,320503 12:1225 30:1226",
    "UM": "0:0101 76:260119,270118,280117,290115,300121,310120,320119 77:260216,270215,280221,290219,300218,310217,320216 79:260525,270531,280529,290528,300527,310526,320531 80:0619 28:0704 6:260907,270906,280904,290903,300902,310901,320906 84:1111 85:261126,271125,281123,291122,301128,311127,321125 12:1225",
    "US": "0:0101 76:260119,270118,280117,290115,300121,310120,320119 77:260216,270215,280221,290219,300218,310217,320216 79:260525,270531,280529,290528,300527,310526,320531 80:0619 28:0704 6:260907,270906,280904,290903,300902,310901,320906 83:261012,271011,281009,291008,301014,311013,321011 84:1111 85:261126,271125,281123,291122,301128,311127,321125 12:1225",
    "UY": "0:0101 475:0501 3:0718 727:0825 550:1225",
    "UZ": "0:0101 50:0308 14:260320,270309~,280226~,290214~,300204~,310124~,320114~ 351:0321 728:0509 16:260527,270516~,280505~,290424~,300413~,310402~,320322~ 28:0901 729:1001 3:1208",
    "VA": "730:0101 1:0106 731:0211 213:0319 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 32:260405,270328,280416,290401,300421,310413,320328 732:0501 86:260514,270506,280525,290510,300530,310522,320506 733:260524,270516,280604,290520,300609,310601,320516 734:260531,270523,280611,290527,300616,310608,320523 735:260604,270527,280615,290531,300620,310612,320527 736:0629 737:0815 738:0917 10:1101 62:1102 11:1208 99:1224 12:1225 13:1226 739:1227",
    "VC": "0:0101 61:0314 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 740:0501 741:0521 7:260525,270517,280605,290521,300610,310602,320517 26:260706,270705,280703,290702,300701,310707,320705 27:260707,270706,280704,290703,300702,310708,320706 115:0801 28:1027 12:1225 30:1226",
    "VE": "0:0101 26:260216,270208,280228,290212,300304,310224,320209 27:260217,270209,280229,290213,300305,310225,320210 68:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 742:0419 60:0501 550:0515 743:0624 28:0705 744:0724 745:1012 99:1224 12:1225 54:1231",
    "VG": "0:0101 746:260302,270301,280306,290305,300304,310303,320301 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 7:260525,270517,280605,290521,300610,310602,320517 197:260612,270611,280609,290608,300614,310613,320611 747:260706,270705,280703,290702,300701,310707,320705 748:260803,270802,280807,290806,300805,310804,320802 749:260804,270803,280808,290807,300806,310805,320803 750:260805,270804,280809,290808,300807,310806,320804 751:261019,271018,281016,291015,301021,311020,321018 752:261123,271122,281127,291126,301125,311124,321122 12:1225 30:1226",
    "VI": "0:0101 753:0106 76:260119,270118,280117,290115,300121,310120,320119 754:260216,270215,280221,290219,300218,310217,320216 755:0331 756:260402,270325,280413,290329,300418,310410,320325 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 79:260525,270531,280529,290528,300527,310526,320531 80:0619 115:0703 28:0704 6:260907,270906,280904,290903,300902,310901,320906 757:261012,271011,281009,291008,301014,311013,321011 758:1101 84:1111 85:261126,271125,281123,291122,301128,311127,321125 12:1225",
    "VN": "0:0101 759:260216,270205,280125,290212,300201,310122,320210 145:260217,270206,280126,290213,300202,310123,320211 760:260426,270416,280404,290423,300412,310401,320419 761:0430 111:0501 19:260901,270902,280901,290902,300902,310901,320902 762:1124",
    "VU": "0:0101 763:0221 764:0305 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 6:0501 86:260514,270506,280525,290510,300530,310522,320506 381:0724 28:0730 8:0815 3:1005 134:1129 12:1225 550:1226",
    "WF": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 765:0428 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 766:0629 19:0714 225:0729 8:0815 10:1101 125:1111 12:1225",
    "WS": "0:0101 4:260403,270326,280414,290330,300419,310411,320326 5:260405,270328,280416,290401,300421,310413,320328 218:260511,270510,280515,290514,300513,310512,320510 28:0601 479:260810,270809,280814,290813,300812,310811,320809 82:261012,271011,281009,291015,301014,311013,321011 12:1225 30:1226",
    "XK": "0:0101 108:0107 28:0217 14:260320~,270309~,280226~,290214~,300204~,310124~,320114~ 175:260405,270328,280416,290401,300421,310413,320328 3:0409 176:260412,270502,290408,300428,320502 111:0501 481:0509 16:260527~,270516~,280505~,290424~,300413~,310402~,320322~ 112:1225",
    "YE": "14:260318~,270308~,280225~,290213~,300202~,310123~,320112~ 6:0501 134:0522 16:260526~,270515~,280504~,290423~,300412~,310401~,320321~ 448:260616~,270606~,280525~,290514~,300503~,310423~,320411~ 126:0926 20:1014 704:1130",
    "YT": "0:0101 5:260405,270328,280416,290401,300421,310413,320328 140:0427 6:0501 105:0508 86:260514,270506,280525,290510,300530,310522,320506 7:260525,270517,280605,290521,300610,310602,320517 19:0714 8:0815 10:1101 125:1111 12:1225",
    "ZA": "0:0101 767:0321 4:260403,270326,280414,290330,300419,310411,320326 550:260406,270329,280417,290402,300422,310414,320329 531:0427 475:0501 768:0616 700:0809 769:0924 770:1216 12:1225 771:1226",
    "ZM": "0:0101 57:0308 206:0312 4:260403,270326,280414,290330,300419,310411,320326 128:260404,270327,280415,290331,300420,310412,320327 32:260405,270328,280416,290401,300421,310413,320328 772:0428 6:0501 773:0525 548:260706,270705,280703,290702,300701,310707,320705 134:260707,270706,280704,290703,300702,310708,320706 289:260803,270802,280807,290806,300805,310804,320802 28:1024 12:1225 774:1229",
    "ZW": "0:0101 775:0221 4:260403,270326,280414,290330,300419,310411,320326 268:260404,270327,280415,290331,300420,310412,320327 32:260405,270328,280416,290401,300421,310413,320328 28:0418 475:0501 294:0525 776:260810,270809,280814,290813,300812,310811,320809 777:260811,270810,280815,290814,300813,310812,320810 778:0915 134:1222 12:1225 30:1226",
}
NAMES_PT = {
    "Agricultural Reform Day": "Dia da Reforma Agrária",
    "All Saints' Day": "Dia de Todos os Santos",
    "All Souls' Day": "Dia dos Finados",
    "Armed Forces Day": "Dia das Forças Armadas de Libertação Nacional",
    "Ash Wednesday": "Quarta-feira de Cinzas",
    "Assumption Day": "Dia da Assunção",
    "Carnival Day": "Dia do Carnaval",
    "Christmas Day": "Natal",
    "Christmas and Family Day": "Dia de Natal e da Família",
    "Corpus Christi": "Corpo de Deus",
    "Day of King Amador": "Dia do Rei Amador",
    "Day of Our Lady of Immaculate Conception and Timor-Leste Patroness": "Dia de Nossa Senhora da Imaculada Conceição, padroeira de Timor-Leste",
    "Day of Portugal, Camões, and the Portuguese Communities": "Dia de Portugal, de Camões e das Comunidades Portuguesas",
    "Day of the Beginning of the Armed Struggle": "Dia do Início da Luta Armada",
    "Democracy and Freedom Day": "Dia da Liberdade e da Democracia",
    "Easter Sunday": "Páscoa",
    "Eid al-Adha": "Tabaski (prevista)",
    "Eid al-Fitr": "Korité (prevista)",
    "Family Day": "Dia da Família",
    "Freedom Day": "Dia da Liberdade",
    "Good Friday": "Sexta-Feira Santa",
    "Heroes' Day": "Dia dos Heróis Moçambicanos",
    "Immaculate Conception": "Imaculada Conceição",
    "Independence Day": "Independência do Brasil",
    "International Children's Day": "Dia Mundial da Criança",
    "International Fraternalism Day": "Dia da Fraternidade universal",
    "International Women's Day": "Dia Internacional da Mulher",
    "International Worker's Day": "Dia Internacional do Trabalhador",
    "International Workers' Day": "Dia Internacional dos Trabalhadores",
    "Labor Day": "Dia do Trabalhador",
    "Liberation Movement Day": "Dia do Início da Luta Armada de Libertação Nacional",
    "Martyrs' Day": "Dia dos Mártires",
    "Memorial Day": "Dia da Memória",
    "National Day of Zumbi and Black Awareness": "Dia Nacional de Zumbi e da Consciência Negra",
    "National Heroes Day": "Dia da Nacionalidade e dos Heróis Nacionais",
    "National Heroes' Day": "Dia do Fundador da Nação e do Herói Nacional",
    "National Independence Day": "Dia da Independência Nacional",
    "National Women's Day": "Dia Nacional da Mulher",
    "National Youth Day": "Dia Nacional da Juventude",
    "New Year's Day": "Dia do Ano Novo",
    "Our Lady of Aparecida": "Nossa Senhora Aparecida",
    "Peace and National Reconciliation Day": "Dia da Paz e Reconciliação Nacional",
    "Peace and Reconciliation Day": "Dia da Paz e Reconciliação",
    "Pidjiguiti Day": "Dia de Pidjiguiti",
    "Popular Consultation Day": "Dia da Consulta Popular",
    "Proclamation of Independence Day": "Dia da Proclamação da Independência",
    "Republic Day": "Implantação da República",
    "Republic Proclamation Day": "Proclamação da República",
    "Restoration of Independence Day": "Restauração da Independência",
    "Southern Africa Liberation Day": "Dia da Libertação da África Austral",
    "São Tomé Day": "Dia de São Tomé",
    "Tiradentes' Day": "Tiradentes",
    "Universal Fraternization Day": "Confraternização Universal",
    "Veteran's Day": "Dia dos Veteranos",
    "Victory Day": "Dia da Vitória",
    "Women's Day": "Dia da Mulher Moçambicana",
    "Worker's Day": "Dia do Trabalhador",
}
LAST_DAY = "2032-12-31"
# ==== holiday data: end ====

def log(text: str) -> None:
    try:
        print(text, file=sys.stderr, flush=True)
    except Exception:
        pass


# ---------------------------------------------------------------- which country
def detect_country() -> str:
    """Two-letter country from the computer's region setting ("" if unknown). Nothing is looked up online."""
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(16)
            if ctypes.windll.kernel32.GetUserDefaultGeoName(buf, len(buf)) and buf.value.upper() in HOLIDAYS:
                return buf.value.upper()
        except Exception:
            pass
    names = [os.environ.get(v, "") for v in ("LC_ALL", "LC_TIME", "LANG")]
    try:
        import locale
        names.append(locale.getlocale()[0] or "")
    except Exception:
        pass
    for name in names:
        m = re.match(r"^[A-Za-z]{2,3}[_-]([A-Za-z]{2})(?:[.@]|$)", name)
        if m and m.group(1).upper() in HOLIDAYS:
            return m.group(1).upper()
    return ""


# ---------------------------------------------------------------- which holiday
_CACHE: dict = {}


def country_days(country: str) -> dict:
    """{date: [(kind, name)]} for one country."""
    if country not in _CACHE:
        out: dict = {}
        first, last = 2026, int(LAST_DAY[:4])
        for part in HOLIDAYS.get(country, "").split():
            idx, dates = part.split(":")
            kind, name = NAMES[int(idx)]
            for d in dates.split(","):
                d = d.rstrip("~")
                years = range(first, last + 1) if len(d) == 4 else [2000 + int(d[:2])]
                for y in years:
                    out.setdefault(datetime.date(y, int(d[-4:-2]), int(d[-2:])), []).append((kind, name))
        _CACHE[country] = out
    return _CACHE[country]


def greeting(kind: str, name: str, lang: str = "en") -> str:
    pt = lang == "pt"
    label = NAMES_PT.get(name, name) if pt else name
    if kind == "c":
        return "🎄 Feliz Natal!" if pt else "🎄 Merry Christmas!"
    if kind == "E":
        return "🐣 Feliz Páscoa!" if pt else "🐣 Happy Easter!"
    if kind == "e":
        return f"🌙 Eid Mubarak! ({name})"
    if kind == "r":
        return "🍎 Shana Tova!"
    if kind == "s":
        return f"✨ Chag Sameach! ({name})"
    if kind == "h":
        if re.fullmatch(r"(International )?New Year('s)?( Day)?", name):
            return "🎆 Feliz Ano Novo!" if pt else "🎆 Happy New Year!"
        return f"🎉 Feliz {label}!" if pt else f"🎉 Happy {name}!"
    return f"📅 Hoje é {label}." if pt else f"📅 Today is {name}."


def greetings_for(country: str, day: datetime.date, lang: str = "en") -> str:
    """The pop-up's text for that day, "" when there's nothing to show."""
    found = list(dict.fromkeys(greeting(k, n, lang) for k, n in country_days(country).get(day, [])))
    if not found and country and (day.month, day.day) == (12, 25):
        return "🎁 Boas festas!" if lang == "pt" else "🎁 Happy holidays!"   # where Christmas isn't a holiday
    return " ".join(found[:3])


def next_greeting(country: str, day: datetime.date, lang: str = "en") -> str:
    """Today's text, else the next holiday's: what the Run button shows."""
    text = greetings_for(country, day, lang)
    if not text:
        coming = [d for d in country_days(country) if d > day]
        text = greetings_for(country, min(coming), lang) if coming else ""
    return text or greeting("h", "New Year's Day", lang)


def popup_text(text: str) -> str:
    """Orca's pop-up font has no emoji (seen 2026-12-25), so the pop-up is plain text."""
    return re.sub(r"[\u2190-\u2bff\ufe0f\U0001f000-\U0001faff]\s*", "", text).strip()


def push_popup(text: str) -> bool:
    """True when Orca took the pop-up. False (never an error) when it can't show one yet, or is too old to."""
    try:
        ui = orca.host.ui
        level = getattr(getattr(ui, "NotificationLevel", None), "RegularNotificationLevel", None)
        if level is None:
            level = ui.RegularNotificationLevel
        ui.push_notification(level, popup_text(text))
        return True
    except Exception as exc:
        log(f"[Holiday Pop-ups] No pop-up: {exc}")
        return False


CONFIG_HTML = """<!doctype html><html lang="__LANG__"><head><meta charset="utf-8"><style>
body{margin:0;padding:18px;background:var(--orca-bg,transparent);color:var(--orca-fg,inherit);font:15px var(--orca-font,system-ui,sans-serif)}
label{cursor:pointer}input{width:18px;height:18px;vertical-align:middle;margin:0 8px 0 0}
p{margin:0 0 14px}select{font:inherit;max-width:100%;padding:5px;margin-left:8px}
:root[data-orca-theme="dark"]{color-scheme:dark}
</style></head><body>
<p><label><input type="checkbox" id="on">__LABEL__</label></p>
<label>__COUNTRY__<select id="country"></select></label>
<!-- ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ==== -->
<details style="margin-top:18px"><summary style="cursor:pointer">🧩 __MORE__</summary>
<p style="margin:8px 0">__MORE_WHERE__</p><ul style="margin:0">
<li>Cloud Uploader for Creality</li>
<li>Model Browser for Creality Cloud</li>
<li>Profile Bridge for Creality Print</li>
<li>Local Model Library</li>
<li>Dynamic Flow Temp</li>
<li>MagForge</li>
<li>Orca Mega Debugger</li>
<li>Listing Exporter</li>
<li>Creality Cloud Workbench</li>
</ul></details>
<!-- ==== 3D RoyaL Lab more plugins: end ==== -->
<script>
const on = document.getElementById("on");
const country = document.getElementById("country"), auto = "__AUTO__";
const nameOf = code => {
  try { return new Intl.DisplayNames([document.documentElement.lang], {type: "region"}).of(code); } catch (e) { return code; }
};
country.add(new Option("__AUTOMATIC__ (" + (auto ? nameOf(auto) : "__MISSING__") + ")", ""));
"__CODES__".split(" ").map(c => [nameOf(c), c]).sort((a, b) => a[0].localeCompare(b[0]))
  .forEach(([name, code]) => country.add(new Option(name, code)));
orca.onConfig(cfg => {
  on.checked = !cfg || cfg.ON !== false;
  country.value = (cfg && cfg.COUNTRY) || "";
});
on.onchange = country.onchange = () =>
  orca.saveConfig(Object.assign({}, orca.getConfig(), {ON: on.checked, COUNTRY: country.value}));
</script></body></html>"""


def config_page(lang: str) -> str:
    page = CONFIG_HTML
    for key, text in {"LANG": "pt-BR" if lang == "pt" else "en", "LABEL": tr("Show a pop-up on holidays", lang),
                      "COUNTRY": tr("Country", lang), "AUTOMATIC": tr("Automatic", lang), "AUTO": detect_country(),
                      "MISSING": tr("not found, pick yours", lang),
                      "MORE_WHERE": tr("Free on Orca Cloud. Search for them by name:", lang),
                      "MORE": tr("More plugins by JaCaL", lang), "CODES": " ".join(HOLIDAYS)}.items():
        page = page.replace(f"__{key}__", text)
    return page


if orca is not None:
    class HolidayPopups(orca.script.ScriptPluginCapabilityBase):
        _done = None    # the day already dealt with

        def get_name(self):
            return "Holiday Pop-ups"

        def has_config_ui(self):
            return True

        def get_config_ui(self):
            return config_page(detect_language())

        def _cfg(self) -> dict:
            try:
                cfg = json.loads(self.get_config() or "{}")
                return cfg if isinstance(cfg, dict) else {}
            except Exception:
                return {}

        def _country(self, cfg: dict) -> str:
            saved = cfg.get("COUNTRY")
            return saved if isinstance(saved, str) and saved in HOLIDAYS else detect_country()

        def _check(self) -> None:
            """One pop-up a day. Called at start-up and on Orca's events, so it also works when Orca stays open
            past midnight. Not remembered as shown until Orca has taken it."""
            today = datetime.date.today()
            if self._done == today:
                return
            try:
                cfg = self._cfg()
                if cfg.get("ON", True) is False:
                    return
                self._done = today      # first, as events can come from two threads at once
                if cfg.get("SHOWN") == today.isoformat():
                    return
                text = greetings_for(self._country(cfg), today, detect_language())
                if text:
                    if push_popup(text):
                        cfg["SHOWN"] = today.isoformat()
                        self.save_config(json.dumps(cfg))
                    else:
                        self._done = None   # try again at the next event
            except Exception as exc:
                log(f"[Holiday Pop-ups] {type(exc).__name__}: {exc}")

        def on_load(self):
            self._check()

        def on_lifecycle_event(self, event, ctx):
            self._check()

        def execute(self):
            """The Run button: show today's greeting, or the next one, whatever the setting."""
            lang = detect_language()
            if push_popup(next_greeting(self._country(self._cfg()), datetime.date.today(), lang)):
                return orca.ExecutionResult.success(tr("Pop-up sent. It shows on the Prepare and Preview tabs.", lang))
            return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError,
                                                tr("This OrcaSlicer version can't show pop-ups.", lang))

    @orca.plugin
    class HolidayPopupsPlugin(orca.base):
        def register_capabilities(self):
            orca.register_capability(HolidayPopups)
