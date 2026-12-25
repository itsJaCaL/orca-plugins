"""Rebuilds the HOLIDAYS table in the plugin from the MIT-licensed `holidays` package.

    pip install --target <folder> holidays
    python tools/make_data.py <folder>

Only names on the cheerful list get "Happy ...". Everything else (memorials, days of mourning, fasts, and any name
nobody has sorted yet) is shown as "Today is ...", so a solemn day never gets a cheerful pop-up by accident.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import holidays  # noqa: E402

PLUGIN = Path(__file__).resolve().parent.parent / "Holiday_Popups_any_any.py"
YEARS = range(2026, 2033)
PT_COUNTRIES = {"BR": "pt_BR", "PT": "pt_PT", "AO": "pt_AO", "MZ": "pt_MZ", "TL": "pt_TL", "CV": "pt_CV", "GW": "pt_GW",
                "ST": "pt_ST"}

DROP = re.compile(r"observed|in lieu|substitut|day off|alternative|bridge|public holiday|non-working|election|additional"
                  r"|bank holiday|national holiday|visit of|presidential decree|^(the )?day (after|following|before|preceding)"
                  r"|^the (first|second|third|fourth|day)|second day|third day|fourth day|fifth day|^29 of|last day of"
                  r"|commission holiday|trade fair|show day|change of federal|inauguration|queen mother's royal cremation"
                  r"|christmas second|holiday \(|^weekend", re.I)
SOLEMN = re.compile(r"memorial|martyr|mourning|remembrance|commemorat|genocide|victims|assassinat|fallen|\bwar\b|dead\b"
                    r"|souls|death|good friday|holy|ashura|fast|repentance|movement|\bHM\b|late king|uprising|victor|armed"
                    r"|army|battle|prayer|coup|liberat|revolution|occupation|atat|sovereignty"
                    r"|islamic new year|islamic republic|democracy and national unity|zumbi|mugabe|socialist"
                    r"|korean children|community service", re.I)
HAPPY = re.compile(r"new year|independence|national day|republic day|constitution day|canada day|children|mother's day"
                   r"|father's day|parents' day|women's|labou?r day|workers?'s? day|worker's day|workers' day|may day|carnival"
                   r"|thanksgiving|diwali|\bholi\b|nowruz|nooruz|navruz|vesak|songkran|chuseok|mid-autumn|spring festival"
                   r"|midsummer|(king|sovereign|emperor|prince)'s (birthday|day)|statehood|family day|unity day|europe day"
                   r"|africa day|matariki|patrick|juneteenth|boxing day|summer day|first day of summer|losar|lhosar|lhochhar"
                   r"|pongal|ugadi|dussehra|buddha's birthday|buddha purnima|sports day|respect for the aged|coming of age"
                   r"|youth day|flag day|russia day|malaysia day|heritage day|teachers|goodwill|carnaval|christmas eve"
                   r"|water festival|dassain|garifuna|kadooment|culturama|throne day|commonwealth day|alphabet", re.I)


def kind(country: str, name: str) -> str:
    if country == "ZA" and name == "Youth Day":     # the 1976 Soweto uprising
        return "n"
    if re.search(r"\bEid al-(Fitr|Adha)\b", name):
        return "e"
    if re.search(r"christmas", name, re.I) and "eve" not in name.lower().split():
        return "c"
    if re.search(r"\beaster\b", name, re.I) and "saturday" not in name.lower():
        return "E"
    if name == "Rosh Hashanah":
        return "r"
    if re.match(r"(Sukkot|Pesach|Shavuot|Simchat)", name):
        return "s"
    if SOLEMN.search(name):
        return "n"
    return "h" if HAPPY.search(name) else "n"


def tidy(name: str) -> str:
    name = re.sub(r"\s*\(estimated\)", "", name).strip()
    name = re.sub(r"^(\S.*) \(Spring Festival\)$", r"\1", name)
    return re.sub(r" Holidays?$", "", name)


def english(code):
    days = dict(holidays.country_holidays(code, years=YEARS, language="en_US"))
    if code == "IN":        # Diwali is only listed as an optional holiday there
        for cat in holidays.India.supported_categories:
            for d, n in holidays.India(years=YEARS, categories=(cat,), language="en_US").items():
                if "Diwali" in n and "Diwali" not in days.get(d, ""):
                    days[d] = f"{days[d]}; Diwali" if d in days else "Diwali"
    return days


names, table, pt = [], {}, {}
for code in sorted(c for c in holidays.list_supported_countries() if len(c) == 2):
    days, last = {}, {}
    for day, text in sorted(english(code).items()):
        for raw in text.split(";"):
            raw = raw.strip()
            if DROP.search(raw):
                continue
            name = tidy(raw)
            if (day.month, day.day) == (1, 1) and name == "Universal Fraternization Day":   # Brazil
                name = "New Year's Day"
            k = kind(code, name)
            on = day - dt.timedelta(days=1) if re.search(r"easter monday", name, re.I) else day   # greet on the Sunday
            group = {"e": re.sub(r".*(Eid al-\w+).*", r"\1", name), "c": "c", "E": "E", "s": name}.get(k, name)
            if group in last and (day - last[group]).days <= 4:     # a holiday of several days pops up once
                last[group] = day
                continue
            last[group] = day
            if k == "e":
                name = group
            key = [k, name]
            if key not in names:
                names.append(key)
            days.setdefault(names.index(key), []).append((on, "estimated" in raw))
    if not days:        # uninhabited, no holidays
        continue
    out = []
    for i, ds in days.items():
        md = {d.strftime("%m%d") for d, _ in ds}
        if len(md) == 1 and len(ds) == len(YEARS):
            out.append(f"{i}:{md.pop()}")
        else:
            out.append(f"{i}:" + ",".join(d.strftime("%y%m%d") + ("~" if est else "") for d, est in ds))
    table[code] = " ".join(out)
    if code in PT_COUNTRIES:
        try:
            native = holidays.country_holidays(code, years=YEARS, language=PT_COUNTRIES[code])
        except Exception:
            native = holidays.country_holidays(code, years=YEARS)
        for day, text in english(code).items():
            a, b = text.split(";"), native.get(day, "").split(";")
            if len(a) == len(b) == 1 and not DROP.search(a[0]):
                pt.setdefault(tidy(a[0]), b[0].strip())

data = ("# ==== holiday data: start (made by tools/make_data.py from the MIT-licensed python `holidays` package "
        f"{holidays.__version__}) ====\n"
        "# [kind, name]. Kinds: h happy, n neutral, c Christmas, E Easter, e Eid, r Rosh Hashanah, s Jewish festival.\n"
        "NAMES = [\n" + "".join(f"    {json.dumps(n, ensure_ascii=False)},\n" for n in names) + "]\n"
        "# Country -> \"index:MMDD\" (every year) or \"index:YYMMDD,...\"; ~ = the date is an estimate (moon sighting).\n"
        "HOLIDAYS = {\n" + "".join(f"    {json.dumps(c)}: {json.dumps(v)},\n" for c, v in table.items()) + "}\n"
        "NAMES_PT = {\n" + "".join(f"    {json.dumps(a, ensure_ascii=False)}: {json.dumps(b, ensure_ascii=False)},\n"
                                   for a, b in sorted(pt.items()) if a != b) + "}\n"
        f"LAST_DAY = {json.dumps(str(dt.date(YEARS[-1], 12, 31)))}\n"
        "# ==== holiday data: end ====\n")
src = PLUGIN.read_text(encoding="utf-8")
src = re.sub(r"# ==== holiday data: start.*?# ==== holiday data: end ====\n", lambda m: data, src, count=1, flags=re.S)
PLUGIN.write_text(src, encoding="utf-8", newline="\n")
print(len(table), "countries,", len(names), "names,", len(data) // 1024, "KB,", len(pt), "Portuguese names")
print("HAPPY:", "; ".join(n for k, n in names if k == "h"))
