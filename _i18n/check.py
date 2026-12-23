#!/usr/bin/env python3
"""Controlli prima della PR. Uso, dalla radice:  python3 _i18n/check.py
1. HTML ben formato (tag aperti/chiusi in ordine) e JSON-LD valido in ogni pagina;
2. ogni link interno (href/src che iniziano con /) porta a un file esistente, e le ancore #id esistono;
3. pagine con hreflang: 11 lingue + x-default, codici giusti, canonical verso sé stessa, reciprocità;
4. prezzi, numero, link WhatsApp, email e accesso identici in tutte le home (e nelle pagine per struttura);
5. listino e risposte incluse, blocco per blocco (prezzi, FAQ, JSON-LD, pagine per struttura, llms.txt): ogni quota e
   ogni sovrapprezzo nella frase giusta con il valore di build.py, ogni prezzo base accanto al suo piano, stesso
   modello della pagina italiana in ogni lingua, tabella uguale ai valori di build.py;
6. conversazioni d'esempio: stessi interlocutori nello stesso ordine in tutte le lingue;
7. ogni file di stringhe ha esattamente le stesse chiavi dell'inglese.
Esce con codice 1 se qualcosa non va. Che gli errori vengano davvero trovati lo prova _i18n/test_check.py."""
import html.parser
import importlib.util
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_i18n"))
import build  # noqa: E402

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SVG_SELF = {"use", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "stop"}
errors = []


def err(msg):
    errors.append(msg)


class Checker(html.parser.HTMLParser):
    def __init__(self, name):
        super().__init__(convert_charrefs=True)
        self.name, self.stack, self.ids, self.links, self.ld, self._in_ld = name, [], set(), [], [], False
        self.alternates, self.canonical, self.lang = [], None, None
        self._buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            if a["id"] in self.ids:
                err(f"{self.name}: id duplicato {a['id']}")
            self.ids.add(a["id"])
        for k in ("href", "src"):
            if a.get(k):
                self.links.append(a[k])
        if tag == "html":
            self.lang = a.get("lang")
        if tag == "link" and a.get("rel") == "alternate" and a.get("hreflang"):
            self.alternates.append((a["hreflang"], a["href"]))
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        if tag == "script" and a.get("type") == "application/ld+json":
            self._in_ld, self._buf = True, []
        if tag not in VOID:
            self.stack.append((tag, self.getpos()))

    def handle_startendtag(self, tag, attrs):
        a = dict(attrs)
        for k in ("href", "src"):
            if a.get(k):
                self.links.append(a[k])
        if tag not in VOID and tag not in SVG_SELF:
            err(f"{self.name}: <{tag}/> autochiuso non valido in HTML")

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if tag == "script" and self._in_ld:
            self._in_ld = False
            self.ld.append("".join(self._buf))
        if not self.stack:
            err(f"{self.name}: </{tag}> senza apertura alla riga {self.getpos()[0]}")
            return
        open_tag, pos = self.stack.pop()
        if open_tag != tag:
            err(f"{self.name}: </{tag}> alla riga {self.getpos()[0]} chiude <{open_tag}> aperto alla riga {pos[0]}")

    def handle_data(self, data):
        if self._in_ld:
            self._buf.append(data)


def target_file(href_path):
    p = ROOT / href_path.lstrip("/")
    if href_path.endswith("/"):
        p = p / "index.html"
    return p


pages = sorted(p for p in ROOT.rglob("*.html") if ".git" not in p.parts and "_i18n" not in p.parts)
parsed = {}
for p in pages:
    rel = p.relative_to(ROOT).as_posix()
    c = Checker(rel)
    c.feed(p.read_text())
    c.close()
    if c.stack:
        err(f"{rel}: tag non chiusi {[t for t, _ in c.stack]}")
    for block in c.ld:
        try:
            json.loads(block)
        except json.JSONDecodeError as e:
            err(f"{rel}: JSON-LD non valido: {e}")
    parsed[rel] = c

# 2. link interni e ancore
n_links = 0
for rel, c in parsed.items():
    for href in c.links:
        if href.startswith("//") or not (href.startswith("/") or href.startswith("#")):
            continue
        n_links += 1
        path_part, _, frag = href.partition("#")
        path_part = path_part.split("?")[0]
        if path_part:
            f = target_file(path_part)
            if not f.exists():
                err(f"{rel}: link interno rotto {href}")
                continue
            target_rel = f.relative_to(ROOT).as_posix()
        else:
            target_rel = rel
        if frag and target_rel in parsed and frag not in parsed[target_rel].ids:
            err(f"{rel}: ancora #{frag} assente in {target_rel}")

# 3. hreflang
expected_codes = [l[1] for l in build.LANGS] + ["x-default"]
url_to_rel = {}
for rel in parsed:
    if rel.endswith("index.html"):
        url_to_rel[build.BASE + "/" + rel[: -len("index.html")]] = rel
n_hreflang = 0
for rel, c in parsed.items():
    if not c.alternates:
        continue
    n_hreflang += 1
    codes = [h for h, _ in c.alternates]
    if codes != expected_codes:
        err(f"{rel}: hreflang {codes} invece di {expected_codes}")
    self_url = build.BASE + "/" + rel[: -len("index.html")]
    if c.canonical != self_url:
        err(f"{rel}: canonical {c.canonical} invece di {self_url}")
    alt = dict(c.alternates)
    lang_code = c.lang
    if alt.get(lang_code) != self_url:
        err(f"{rel}: l'hreflang della propria lingua ({lang_code}) non punta a sé stessa")
    for code, u in c.alternates:
        other = url_to_rel.get(u)
        if not other:
            err(f"{rel}: alternate {code} {u} senza file")
            continue
        if dict(parsed[other].alternates) != alt:
            err(f"{rel}: hreflang non reciproco con {other}")
        if code != "x-default" and parsed[other].lang != code:
            err(f"{other}: lang={parsed[other].lang} ma è indicato come hreflang {code}")

# sitemap
sm = ET.parse(ROOT / "sitemap.xml")
locs = [e.text for e in sm.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
for u in locs:
    if u not in url_to_rel:
        err(f"sitemap: {u} senza file")
for u, rel in url_to_rel.items():
    if parsed[rel].alternates and u not in locs:
        err(f"sitemap: manca {u}")

# 4. dati che devono essere identici
MUST = ["€99", "€149", "€19,90", "+39 327 748 5039", "https://wa.me/393277485039?text=ATTIVA%20OSPITALK",
        "info@ospitalk.it", "https://app.ospitalk.it/accounts/login/", "RGM S.r.l.", "IT05047840870",
        "Via Giuseppe Garibaldi 23, 95010 Santa Venerina (CT)", "05047840870", "ATTIVA OSPITALK"]
facts = {}
for code in [l[0] for l in build.LANGS]:
    for page in build.PAGES:
        rel = build.path(code, page).lstrip("/") + "index.html"
        if rel not in parsed:
            err(f"manca la pagina {rel}")
            continue
        text = (ROOT / rel).read_text()
        must = MUST if page == "" else [m for m in MUST if m not in ("+39 327 748 5039",)]
        missing = [m for m in must if m not in text]
        if missing:
            err(f"{rel}: mancano {missing}")
        if page == "":
            # cifre del lancio: 100 strutture, 14 giorni, 30 giorni
            nums = [n for n in ("100", "14", "30", "2027") if n not in re.sub(r"<[^>]+>", " ", text)]
            if nums:
                err(f"{rel}: numeri mancanti {nums}")
            facts[code] = {m: text.count(m) for m in MUST}

# 5. listino: ogni prezzo e ogni quota al suo posto, sezione per sezione
# Le frasi del listino in ogni lingua: i valori vengono da build.py, quindi uno scambio (stagione/anno, 150/60) o una
# cifra sbagliata non corrisponde più. Se una traduzione cambia la frase, si aggiorna qui.
MONTH, SEASON, YEAR = (build.euro(extra) for _, extra, _ in build.PLANS.values())
VALUES = {"m": MONTH, "s": SEASON, "y": YEAR, "base": build.MONTHLY_REPLIES, "more": build.EXTRA_UNIT_REPLIES,
          "units": build.INCLUDED_UNITS, "sm": build.PLANS["season"][2], "ym": build.PLANS["year"][2],
          "pack": 300, "price": "€19", "new": 10}
PHRASES = {
    "it": {"unità": "{m} al mese, {s} a stagione o {y} all'anno",
           "risposte": "{more} risposte automatiche al mese alle {base} di base",
           "mesi": "Con la Stagione ({sm} mesi) e l'Annuale ({ym} mesi)",
           "quota": "{base} risposte automatiche al mese fino a {units} unità, più {more} al mese per ogni unità",
           "avviso": "all'80% e al 100%", "pacchetto": "{pack} risposte a {price}", "prova": "{new} ospiti nuovi al giorno"},
    "en": {"unità": "{m} a month, {s} a season or {y} a year",
           "risposte": "{more} automatic replies a month on top of the basic {base}",
           "mesi": "With Season ({sm} months) and Annual ({ym} months)",
           "quota": "{base} automatic replies a month for up to {units} units, plus {more} a month for each unit",
           "avviso": "at 80% and at 100%", "pacchetto": "{pack} replies for {price}", "prova": "{new} new guests a day"},
    "de": {"unità": "{m} im Monat, {s} pro Saison oder {y} im Jahr",
           "risposte": "{more} automatische Antworten im Monat zu den {base} der Grundmenge",
           "mesi": "Bei Saison ({sm} Monate) und Jahrespaket ({ym} Monate)",
           "quota": "{base} automatische Antworten im Monat bis {units} Einheiten, dazu {more} im Monat für jede Einheit",
           "avviso": "bei 80% und bei 100%", "pacchetto": "{pack} Antworten für {price}", "prova": "{new} neuen Gästen pro Tag"},
    "fr": {"unità": "{m} par mois, {s} par saison ou {y} par an",
           "risposte": "{more} réponses automatiques par mois aux {base} de base",
           "mesi": "Avec la Saison ({sm} mois) et l’Annuel ({ym} mois)",
           "quota": "{base} réponses automatiques par mois jusqu’à {units} unités, plus {more} par mois pour chaque unité",
           "avviso": "à 80% et à 100%", "pacchetto": "{pack} réponses à {price}",
           "prova": "{new} nouveaux voyageurs maximum par jour"},
    "es": {"unità": "{m} al mes, {s} por temporada o {y} al año",
           "risposte": "{more} respuestas automáticas al mes a las {base} de base",
           "mesi": "Con la Temporada ({sm} meses) y el Anual ({ym} meses)",
           "quota": "{base} respuestas automáticas al mes hasta {units} unidades, más {more} al mes por cada unidad",
           "avviso": "al 80% y al 100%", "pacchetto": "{pack} respuestas por {price}", "prova": "{new} huéspedes nuevos al día"},
    "pt": {"unità": "{m} por mês, {s} por época ou {y} por ano",
           "risposte": "{more} respostas automáticas por mês às {base} de base",
           "mesi": "Com a Época ({sm} meses) e o Anual ({ym} meses)",
           "quota": "{base} respostas automáticas por mês até {units} unidades, mais {more} por mês por cada unidade",
           "avviso": "aos 80% e aos 100%", "pacchetto": "{pack} respostas por {price}", "prova": "{new} hóspedes novos por dia"},
    "nl": {"unità": "{m} per maand, {s} per seizoen of {y} per jaar",
           "risposte": "{more} automatische antwoorden per maand bovenop de {base} van de basis",
           "mesi": "Bij Seizoen ({sm} maanden) en Jaar ({ym} maanden)",
           "quota": "{base} automatische antwoorden per maand tot {units} eenheden, plus {more} per maand voor elke eenheid",
           "avviso": "bij 80% en bij 100%", "pacchetto": "{pack} antwoorden toevoegen voor {price}",
           "prova": "{new} nieuwe gasten per dag"},
    "pl": {"unità": "{m} miesięcznie, {s} za sezon lub {y} rocznie",
           "risposte": "{more} automatycznych odpowiedzi miesięcznie ponad podstawowe {base}",
           "mesi": "W planach Sezon ({sm} miesięcy) i Roczny ({ym} miesięcy)",
           "quota": "{base} automatycznych odpowiedzi miesięcznie do {units} jednostek oraz {more} miesięcznie za każdą jednostkę",
           "avviso": "przy 80% i przy 100%", "pacchetto": "{pack} odpowiedzi za {price}", "prova": "{new} nowym gościom dziennie"},
    "zh": {"unità": "每月(?:加)? {m}、每季(?:加)? {s} 或每年(?:加)? {y}",
           "risposte": "基本的 {base} 条之外每月再加 {more} 条自动回复",
           "mesi": "旺季方案（{sm} 个月）和年付方案（{ym} 个月）",
           "quota": "最多 {units} 个单元每月 {base} 条自动回复，从第三个单元起每个单元每月再加 {more} 条",
           "avviso": "用到 80% 和 100% 时", "pacchetto": "花 {price} 增加 {pack} 条回复", "prova": "每天最多回复 {new} 位新客人"},
    "ja": {"unità": "(?:3ユニット目からは1ユニットにつき|1ユニット追加ごとに)月額{m}、シーズン{s}、年間{y}",
           "risposte": "基本の{base}件に加えて月{more}件の自動返信",
           "mesi": "シーズンプラン（{sm}か月）と年間プラン（{ym}か月）",
           "quota": "{units}ユニットまでで月{base}件、3ユニット目からは1ユニットにつき月{more}件の自動返信",
           "avviso": "80%と100%", "pacchetto": "{price}で{pack}件を追加", "prova": "1日あたり新しいゲスト{new}名まで"},
    "ru": {"unità": "{m} в месяц, {s} за сезон или {y} в год",
           "risposte": "{more} автоматических ответов в месяц к базовым {base}",
           "mesi": "На тарифах «Сезон» ({sm} месяцев) и «Годовой» ({ym} месяцев)",
           "quota": "{base} автоматических ответов в месяц до {units} единиц и ещё {more} в месяц за каждую единицу",
           "avviso": "при 80% и при 100%", "pacchetto": "{pack} ответов за {price}", "prova": "{new} новым гостям в день"},
}
# Il nome di ogni piano come compare nel testo accanto al prezzo base (mese, stagione, anno).
PLAN_NAMES = {
    "it": ("Mensile", "Stagione", "Annuale"), "en": ("Monthly", "Season", "Annual"),
    "de": ("Monatlich", "Saison", "Jahrespaket"), "fr": ("Mensuel", "Saison", "Annuel"),
    "es": ("Mensual", "Temporada", "Anual"), "pt": ("Mensal", "Época", "Anual"),
    "nl": ("Maand", "Seizoen", "Jaar"), "pl": ("Miesięczny", "Sezon", "Roczny"),
    "zh": ("月付", "旺季", "年付"), "ja": ("月額プラン", "シーズン", "年間プラン"),
    "ru": ("Помесячный", "Сезон", "Годовой"),
}
BASE_PRICES = [build.euro(base) for base, _, _ in build.PLANS.values()]
# Le frasi che ogni sezione italiana deve contenere: il modello non può perderne una senza che si veda.
FAQ_LIMIT = ["avviso", "pacchetto", "prova", "quota"]
REQUIRED = {
    "": {"prezzi": sorted(["avviso", "mesi", "pacchetto", "prova", "risposte", "unità", "unità"]),
         "faq": sorted([*FAQ_LIMIT, "unità"]), "json-ld": sorted([*FAQ_LIMIT, *["unità"] * 4])},
    **{page: {"testo": ["unità"]} for page in build.PAGES if page},
    "welcome-book-digitale/": {"faq": ["unità"], "json-ld": ["unità"]},
}
AMOUNT = re.compile(r"€\d+(?:[.,]\d+)*")
NUMBER = re.compile(r"\d+(?:,\d\d(?!\d))?%?")
# Mesi scritti in cifre (30/10/2027, 10 月 30 日) e «uno», «tre» giapponesi (1施設, 3つの): in italiano sono parole.
NOT_A_QUOTA = re.compile(r"(?<=\d)[/.]\d\d[/.](?=2027)|\d+ ?月(?! ?\d+件)|1(?=名につき|施設|人の)|3(?=つの)")
INLINE = {"a", "abbr", "b", "br", "code", "em", "i", "small", "span", "strong", "sup", "svg", "use", "path", "circle", "img"}
TABLE = [build.plan_values(plan, units) for _, units in build.UNIT_ROWS for plan in build.PLANS]


def phrase_patterns(code):
    """Nome della frase -> espressione; una cifra attaccata prima o dopo non deve far passare la frase."""
    values = {k: re.escape(str(v)) for k, v in VALUES.items()}
    out = {}
    for name, template in PHRASES[code].items():
        # Solo alcune frasi cinesi e giapponesi usano gruppi; nelle altre le parentesi sono testo.
        template = template if "(?:" in template else template.replace("(", r"\(").replace(")", r"\)")
        out[name] = re.compile(r"(?<![\d.,])" + template.format(**values) + r"(?!\d|[.,]\d)")
    return out


class Blocks(html.parser.HTMLParser):
    """Il testo della pagina a blocchi (paragrafo, voce, cella…), ognuno con la sua sezione; anche il JSON-LD."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.section, self.buf, self.script = [], "testo", [], None

    def add(self, section, text):
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            self.blocks.append((section, text))

    def flush(self):
        self.add(self.section, "".join(self.buf))
        self.buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self.flush()
            self.script = a.get("type", "")
        elif tag in INLINE:
            self.buf.append(" " if tag in ("br", "span") else "")
        else:
            self.flush()
        if tag == "section":
            self.section = a.get("id") if a.get("id") in ("prezzi", "faq") else "testo"
        if tag == "meta" and a.get("content"):
            self.add("meta", a["content"])

    def handle_endtag(self, tag):
        if tag == "script":
            if self.script == "application/ld+json":
                try:
                    self.walk(json.loads("".join(self.buf)))
                except json.JSONDecodeError:
                    pass  # già segnalato al punto 1
            self.script, self.buf = None, []
        elif tag not in INLINE:
            self.flush()
        if tag == "section":
            self.section = "testo"

    def handle_data(self, data):
        self.buf.append(data)

    def walk(self, node):
        if isinstance(node, dict):
            if node.get("@type") == "Offer":
                # Nome e prezzo dell'offerta insieme, come nella scheda visibile.
                price = str(node.get("price", ""))
                self.add("json-ld", f'{node.get("name", "")} €{price.replace(".", ",")}')
                inner = str((node.get("priceSpecification") or {}).get("price", price))
                if inner != price:
                    err(f'JSON-LD: offerta {node.get("name")} con due prezzi ({price}, {inner})')
            for value in node.values():
                self.walk(value)
        elif isinstance(node, list):
            for value in node:
                self.walk(value)
        elif isinstance(node, str) and not node.startswith("http"):
            self.add("json-ld", node)


def commercial_model(rel, code, blocks):
    """I blocchi con prezzi o quote: (sezione, frasi del listino, prezzi base in ordine, altri numeri).

    Tolte le frasi riconosciute, un importo rimasto dev'essere un prezzo base accanto al nome del suo piano."""
    patterns, names, model = phrase_patterns(code), PLAN_NAMES[code], []
    plan = None  # l'ultimo piano nominato, anche nel blocco prima (la scheda: titolo, poi prezzo)
    for section, text in blocks:
        found, rest = [], text
        for name, pattern in patterns.items():
            rest, n = pattern.subn(" ", rest)
            found += [name] * n
        prices = []
        for token in re.finditer("|".join(map(re.escape, names)) + "|" + AMOUNT.pattern, rest):
            if token.group() in names:
                plan = names.index(token.group())
                continue
            amount = token.group()
            prices.append(amount)
            if amount not in ("€0", *BASE_PRICES):
                err(f"{rel} [{section}]: importo {amount} fuori posto o fuori listino: {text[:90]}")
            elif amount != "€0" and BASE_PRICES[plan if plan is not None else 0] != amount:
                err(f"{rel} [{section}]: {amount} accanto al piano «{names[plan or 0]}»: {text[:90]}")
        if found or prices or "%" in rest:
            numbers = sorted(NUMBER.findall(NOT_A_QUOTA.sub(" ", AMOUNT.sub(" ", rest))))
            model.append((section, sorted(found), prices, numbers))
    return model


def page_blocks(rel):
    """I blocchi della pagina senza la tabella per unità, controllata a parte cella per cella."""
    source = (ROOT / rel).read_text()
    parser = Blocks()
    parser.feed(re.sub(r'<table class="units-table">.*?</table>', "", source, flags=re.S))
    parser.close()
    return parser.blocks


def check_table(rel, code):
    """Righe, colonne e celle della tabella uguali a build.py; le intestazioni nell'ordine mese, stagione, anno."""
    body = re.search(r'<table class="units-table">.*?</table>', (ROOT / rel).read_text(), re.S)
    body = body.group() if body else ""
    rows = re.findall(r'<tr><th scope="row">([^<]*)</th>(.*?)</tr>', body, re.S)
    if [label for label, _ in rows] != [label for label, _ in build.UNIT_ROWS]:
        err(f"{rel}: righe della tabella dei prezzi per unità {[label for label, _ in rows]}")
    cells = re.findall(r"<td><strong>(€[\d,]+)</strong><span>\D*(\d+)\D*</span></td>", body)
    if [(p, int(r)) for p, r in cells] != TABLE:
        err(f"{rel}: tabella dei prezzi per unità diversa dal listino")
    heads = re.findall(r'<th scope="col">([^<]*)</th>', body)[1:]
    expected = TABLE_HEADS[code]
    if heads != expected:
        err(f"{rel}: colonne della tabella {heads} invece di {expected}")


# Colonne della tabella: mese, stagione, anno. Scritte qui perché uno scambio nelle stringhe si veda.
TABLE_HEADS = {
    "it": ["Mensile", "Stagione", "Annuale"], "en": ["Monthly", "Season", "Annual"],
    "de": ["Monatlich", "Saison", "Jährlich"], "fr": ["Mensuel", "Saison", "Annuel"],
    "es": ["Mensual", "Temporada", "Anual"], "pt": ["Mensal", "Época", "Anual"],
    "nl": ["Maand", "Seizoen", "Jaar"], "pl": ["Miesięczny", "Sezon", "Roczny"],
    "zh": ["月付", "旺季", "年付"], "ja": ["月額", "シーズン", "年間"], "ru": ["Помесячный", "Сезон", "Годовой"],
}


n_prices = 0
for page, required in REQUIRED.items():
    codes = build.CODES if page in build.PAGES else ["it"]
    reference = None
    for code in codes:
        rel = build.path(code, page).lstrip("/") + "index.html"
        if rel not in parsed:
            continue
        model = commercial_model(rel, code, page_blocks(rel))
        n_prices += sum(len(found) + len(prices) for _, found, prices, _ in model)
        if page == "":
            check_table(rel, code)
        if reference is None:
            reference = model
            for section, phrases in required.items():
                got = sorted(name for where, found, _, _ in model for name in found if where == section)
                if got != phrases:
                    err(f"{rel} [{section}]: frasi del listino {got} invece di {phrases}")
        elif model != reference:
            for i in range(max(len(model), len(reference))):
                here, there = (m[i] if i < len(m) else None for m in (model, reference))
                if here != there:
                    err(f"{rel}: prezzi o quote diversi dall'italiano: {here} invece di {there}")
                    break

# La Stagione si vende a questo prezzo solo alle prime 100 strutture: chi legge il prezzo deve leggere anche il limite.
LAUNCH_LIMIT = {
    "it": "prime 100 strutture", "en": "first 100 properties", "de": "ersten? 100 Unterkünfte",
    "fr": "100 premiers hébergements", "es": "primeros 100 alojamientos", "pt": "primeiros 100 alojamentos",
    "nl": "eerste 100 accommodaties", "pl": "pierwsz(?:e|ych) 100 obiektów", "ru": "первы[ех] 100 объектов",
    "zh": "前 100 家房源", "ja": "先着100施設",
}
SEASON_PRICE = re.compile(re.escape(BASE_PRICES[1]) + r"(?!\d|[.,]\d)")
OTHER_PRICE = re.compile("|".join(re.escape(p) for p in (BASE_PRICES[0], BASE_PRICES[2])))


def check_season_limit(rel, code, blocks):
    """Il limite va dopo il prezzo e prima di quello del piano seguente: quello della prova gratuita non basta.

    Un prezzo da solo nel suo blocco lo prende dall'etichetta della scheda o dalla descrizione dell'offerta JSON-LD."""
    n = 0
    for i, (section, text) in enumerate(blocks):
        for price in SEASON_PRICE.finditer(text):
            n += 1
            after = OTHER_PRICE.split(text[price.end():])[0]
            if not after.strip():
                near = blocks[i + 1:i + 6] if section == "json-ld" else blocks[max(i - 2, 0):i]
                after = " ".join(t for s, t in near if s == section)
            if not re.search(LAUNCH_LIMIT[code], after):
                err(f"{rel} [{section}]: Stagione a {BASE_PRICES[1]} senza il limite delle prime 100 strutture: "
                    f"{text[max(price.start() - 40, 0):price.end() + 50]}")
    return n


n_season = 0
for rel in sorted(parsed):
    first = rel.split("/")[0]
    n_season += check_season_limit(rel, first if first in build.CODES else "it", page_blocks(rel))

# llms.txt: le righe della tabella esatte, poi le stesse frasi e gli stessi prezzi base delle pagine
llms = (ROOT / "llms.txt").read_text()
lines = [re.sub(r"\s+", " ", line) for line in llms.splitlines()]
for label, units in build.UNIT_ROWS:
    (m, mr), (s, sr), (y, yr) = (build.plan_values(plan, units) for plan in build.PLANS)
    row = f"- {label} unità: {m} al mese ({mr} risposte), {s} a stagione ({sr} risposte), {y} all'anno ({yr} risposte)."
    if row not in lines:
        err(f"llms.txt: manca la riga «{row}»")
    lines = [line for line in lines if line != row]
model = commercial_model("llms.txt", "it", [("llms", line) for line in lines])
n_season += check_season_limit("llms.txt", "it", [("llms", line) for line in lines])
got = sorted(name for _, found, _, _ in model for name in found)
if got != sorted(["avviso", "pacchetto", "prova", "risposte", "unità"]):
    err(f"llms.txt: frasi del listino {got}")
if [p for _, _, prices, _ in model for p in prices] != [BASE_PRICES[1], BASE_PRICES[2], BASE_PRICES[0]]:
    err("llms.txt: prezzi base diversi dal listino o in un altro ordine")

# 6. conversazioni d'esempio
chats = json.loads((ROOT / "_i18n" / "chats.json").read_text())
shape = {c: {p: {side: [who for who, _ in talk] for side, talk in sides.items()} for p, sides in v.items()} for c, v in chats.items()}
for code in build.CODES:
    if shape.get(code) != shape["it"]:
        err(f"chats.json: conversazioni {code} diverse dall'italiano")
for page, sides in chats["it"].items():
    it_text = html.unescape(re.sub(r"<[^>]+>", "\n", (ROOT / page / "index.html").read_text()))
    for talk in sides.values():
        for _, message in talk:
            for line in filter(None, message.split("\n")):
                if line not in it_text:
                    err(f"{page}index.html: frase d'esempio diversa da chats.json: {line[:60]}")

# 7. chiavi delle stringhe
def keys(obj, prefix=""):
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out |= {prefix + k} | keys(v, prefix + k + ".")
    elif isinstance(obj, (list, tuple)):
        out.add(prefix + f"len={len(obj)}")
        for i, v in enumerate(obj):
            out |= keys(v, prefix + f"{i}.")
    return out

en_keys = keys(build.load_strings("en"))
for f in sorted((ROOT / "_i18n" / "strings").glob("*.py")):
    k = keys(build.load_strings(f.stem))
    if k != en_keys:
        err(f"stringhe {f.stem}: mancano {sorted(en_keys - k)[:8]} in più {sorted(k - en_keys)[:8]}")

print(f"Pagine HTML controllate: {len(pages)} · link interni: {n_links} · pagine con hreflang: {n_hreflang} · URL in sitemap: {len(locs)}")
print(f"Prezzi e frasi del listino verificati: {n_prices}")
print(f"Prezzi della Stagione con il limite delle 100 strutture: {n_season}")
print("Occorrenze dei dati fissi per home:")
for code, d in facts.items():
    print(f"  {code}: " + ", ".join(f"{k.split('?')[0][-22:]}×{v}" for k, v in d.items()))
if errors:
    print(f"\n{len(errors)} PROBLEMI:")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("\nTutto a posto.")
