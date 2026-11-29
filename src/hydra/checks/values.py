"""values.py: the dates, amounts, names and basis words of records, against their own quote and against the archive
(lag-check plan §3.3), read-only.

    value_check(root, records=None) -> {findings, stale, counted}

Quotes stay as the OCR text layer reads them; this only reads them. Checks, by `rule`:

    date-in-quote, date-order, birth-conflict, before-birth, after-death
    amount-in-quote, currency-code, currency-in-quote, amount-outlier
    name-in-quote, ocr-variant, near-spelling, same-name, contained-name, name-junk
    basis-word, quote-header (a footnote number between two sentences)
    tie-hint ("State Department" is the front of "State Department's Bureau of ...": a part, not a duplicate)
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from statistics import median

from hydra.schema import dates, loader as schema, standards
from hydra.checks.common import View, finding, name_of, readonly, result

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")
JUNK = re.compile(r"[~·•|_\\^@#<>{}\[\]*]|\bdoc\s?id\b|\bmori\b|\bnoforn\b|\bapproved for release\b"
                  r"|\btop secret\b|\bpage \d+\b|\bunclassified\b", re.I)
HEDGES = re.compile(r"(?:(?<!dis)(?<=[a-z])appears?\b)|\b(according to|reportedly|reported(?:ly)?|reports?|claim(?:s|ed|ing)?|alleg(?:ed|edly|es|ing)|"
                    r"said to|is said|was said|believed|is thought|thought to|rumou?r(?:ed|s)?|purported(?:ly)?|"
                    r"apparently|presumably|probably|possibly|perhaps|likely|may have|might|suggest(?:s|ed)?|"
                    r"assum(?:e|ed|es|ing)|appears?|unconfirmed|supposed(?:ly)?|speculat\w*|we believe|"
                    r"acquaintances|sources? (?:say|said|told)|said|says|told|tells?|stated?|states|"
                    r"recall(?:s|ed)?)\b", re.I)
BODY_KINDS = ("Organization", "PublicBody", "Company")    # contained-name compares these only, never Places
ROLE_WORDS = frozenset("command commander director directorate chief officer head staff headquarters "
                       "support center centre office division branch section".split())     # a role or a unit of the body
BASIS = ("reported", "claimed", "inferred")
CURRENCY_WORDS = {"USD": ("$", "dollar", "usd"), "EUR": ("€", "euro"), "GBP": ("£", "pound", "sterling"),
                  "ILS": ("shekel", "nis"), "JPY": ("¥", "yen"), "CHF": ("franc",), "RUB": ("ruble", "rouble")}
SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9}
MIN_NAME = 5              # shortest name compared for near spellings and contained names
OUTLIER = 100             # an amount this many times off the archive's median, with at least 5 amounts


@lru_cache(maxsize=1 << 16)
def _flat(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[^\w~]+", " ", s).split())


# ---- dates ----------------------------------------------------------------------------------------------------

def date_in_quote(q: str, iso: str, loose: bool) -> str | None:
    """Why `iso` (a year, month or day) is more precise than `q`, or None when the quote carries it."""
    m = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", iso)
    if not m:
        return None
    y, mo, d = m.groups()
    ql = q.lower()
    if not re.search(rf"(?<!\d){y[:3] if loose else y}", ql):
        return f"the year {y} is not in the quote"
    if mo:
        name = MONTHS[int(mo) - 1] if 1 <= int(mo) <= 12 else ""
        numeric = rf"(?<!\d)0?{int(mo)}[/.-]\d{{1,2}}[/.-]{y}|{y}-{mo}|(?<!\d)0?{int(mo)}/{y}"
        if not (name and re.search(rf"\b{name[:3]}", ql)) and not re.search(numeric, ql):
            return f"the month ({name.title() or mo}) is not in the quote; it names {y} only"
    if d:
        n = int(d)
        pat = rf"(?<![\d-])0?{n}(?!\d)"
        if not re.search(pat, re.sub(rf"\b{y}\b", " ", ql)):
            return f"the day {n} is not in the quote"
    return None


def _dates_in_quote(view, rec, F, out):
    q = view.quote(rec)
    if not q:
        return
    approx = (rec.get("_meta") or {}).get("approx") or {}
    for pname, d in schema.resolve(rec.get("schema") or "Thing")["props"].items():
        if d.get("type") != "date":
            continue
        for v in view.prop(rec, pname):
            iso, kind = dates.exact(v)
            iso = iso or v
            why = date_in_quote(q, iso, loose=(kind == "decade" or approx.get(pname) == "decade"))
            if why:
                out.append(F("error", rec, "date-in-quote", f"{pname} {v}: {why}.",
                             "Write the date at the precision the quote gives, or cite the sentence that states it."))


def _span_of(view, rec):
    p = rec.get("properties") or {}
    return dates.span(p.get("startDate") or p.get("date"), p.get("endDate") or p.get("date"))


def _lifespan(view, rid):
    lo = dates.earliest(view.values(rid, "birthDate"))
    hi = dates.latest(view.values(rid, "deathDate"))
    return (dates.bounds(lo)[0] if lo and dates.bounds(lo) else None,
            dates.bounds(hi)[1] if hi and dates.bounds(hi) else None)


def _consistency(view, rec, F, out):
    p = rec.get("properties") or {}
    # start before end
    s, e = dates.span(p.get("startDate"), p.get("endDate"))
    if s and e and s > e:
        out.append(F("error", rec, "date-order", f"startDate {p['startDate'][0]} is after endDate {p['endDate'][0]}.",
                     "Swap or correct the two dates against the quote."))
    lo_rec, hi_rec = _span_of(view, rec)
    # inside the lifespan of the people it names
    for pname, eid, tgt in view.ends(rec):
        if tgt.get("schema") not in schema.SCHEMA or not schema.is_a(tgt["schema"], "Person"):
            continue
        b, dd = _lifespan(view, eid)
        who = name_of(tgt) or eid
        if b and lo_rec and lo_rec < b:
            out.append(F("error", rec, "before-birth", f"dated {lo_rec[:7]}, before {who} was born ({b[:4]}).",
                         "Check the dates in the quote; a birth date or a date here is wrong."))
        elif dd and (lo_rec or hi_rec) and max(lo_rec or "", hi_rec or "") > dd:
            out.append(F("error", rec, "after-death", f"dated {max(lo_rec or '', hi_rec or '')[:7]}, after {who} died ({dd[:4]}).",
                         "Check the dates in the quote; a death date or a date here is wrong."))


def _birth_conflicts(view, ids, F, out):
    seen = set()
    for rid in ids:
        rec = view.recs[rid]
        if not schema.is_a(rec.get("schema") or "Thing", "Person"):
            continue
        key = view.key(rid)
        if key in seen:
            continue
        seen.add(key)
        vals = view.values(rid, "birthDate")
        bs = [(v, dates.bounds(v)) for v in vals if dates.bounds(v)]
        for i in range(len(bs)):
            for j in range(i + 1, len(bs)):
                (a, ba), (b, bb) = bs[i], bs[j]
                if ba[1] < bb[0] or bb[1] < ba[0]:
                    out.append(F("error", rec, "birth-conflict", f"two birth dates: {a} and {b}.",
                                 "Keep the one the quote states; ask whether two people are merged."))
                    break
            else:
                continue
            break


# ---- amounts --------------------------------------------------------------------------------------------------

def _quote_numbers(q: str) -> list[float]:
    out = []
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(thousand|million|billion|mn|bn|[kmb])?\b", q, re.I):
        try:
            n = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        out.append(n * SCALE.get((m.group(2) or "").lower(), 1))
    return out


def _amounts(view, rec, F, out, seen: list):
    p = rec.get("properties") or {}
    q = view.quote(rec)
    sch = rec.get("schema") or "Thing"
    for pname, d in schema.resolve(sch)["props"].items():
        if not (pname == "amount" or pname.startswith("amount")) or not view.prop(rec, pname):
            continue
        for v in view.prop(rec, pname):
            try:
                n = float(re.sub(r"[^\d.]", "", v))
            except ValueError:
                out.append(F("warn", rec, "amount-in-quote", f"{pname} '{v}' is not a number.", "Write the amount as digits."))
                continue
            if pname == "amount":
                seen.append((n, rec["id"]))
            if q and not any(abs(x - n) <= max(1e-6, 1e-9 * n) for x in _quote_numbers(q)):
                out.append(F("warn", rec, "amount-in-quote", f"{pname} {v} is not a number in the quote.",
                             "Check the amount against the sentence ('$1.5 million' is 1500000)."))
    for c in view.prop(rec, "currency"):
        code = standards.currency_code(c)
        if not code:
            out.append(F("error", rec, "currency-code", f"currency '{c}' is not an ISO 4217 code.",
                         "Use the 3-letter code (USD, EUR, ILS ...)."))
        elif q:
            ql = q.lower()
            mine = CURRENCY_WORDS.get(code, ())
            others = {k for k, ws in CURRENCY_WORDS.items() if k != code and any(w in ql for w in ws)}
            if others and not any(w in ql for w in mine):
                out.append(F("warn", rec, "currency-in-quote", f"currency {code}, but the quote speaks of {', '.join(sorted(others))}.",
                             "Check the currency against the sentence."))


# ---- names ----------------------------------------------------------------------------------------------------

def _name_in_quote(view, rec, F, out):
    q = view.quote(rec)
    sch = rec.get("schema") or "Thing"
    if not q or not view.prop(rec, "name") or sch in ("Event", "GeoLink") or not schema.is_a(sch, "Thing"):
        return
    fq = _flat(q)
    names = view.prop(rec, "name") + view.prop(rec, "alias") + view.prop(rec, "weakAlias")
    if not any(_flat(n) and _flat(n) in fq for n in names):
        out.append(F("warn", rec, "name-in-quote", f"neither the name '{name_of(rec)}' nor an alias is in the quote.",
                     "Quote the sentence that names it, or add the spelling the text uses as an alias."))


def _ocr_key(n: str) -> str:
    n = n.replace("I", "l").replace("1", "l").replace("|", "l")
    return _flat(n).replace("rn", "m")


def _wild(a: str, b: str) -> bool:
    """`a` holds `~` for a lost letter: does it match `b`?"""
    if "~" not in a or "~" in b:
        return False
    pat = "".join(".?" if c == "~" else re.escape(c) for c in a.casefold())
    return re.fullmatch(pat, b.casefold()) is not None


def _lev1(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:] and not (a[i].isdigit() and b[i].isdigit())     # NISC-30 / NISC-33 are a series
    return a[i:] == b[i + 1:]


def _names_across(view, ids_in, F, out):
    """Names over every entity of the archive; findings only for entities that have a record in `ids_in`."""
    want = set(ids_in)
    ent = {}                                      # entity key -> {"names": [...], "rids": [...], "schema"}
    for rid, rec in view.recs.items():
        if not rec.get("properties", {}).get("name") or (rec.get("schema") or "") in ("Event", "GeoLink"):
            continue
        if not schema.is_a(rec.get("schema") or "Thing", "Thing") or schema.is_a(rec.get("schema") or "Thing", "Interval"):
            continue
        k = view.key(rid)
        e = ent.setdefault(k, {"names": [], "rids": [], "schema": rec["schema"], "rec": rec})
        for n in view.prop(rec, "name") + view.prop(rec, "alias"):
            if n not in e["names"]:
                e["names"].append(n)
        e["rids"].append(rid)
    flagged = set()

    def emit(rule, e, other, what, fix, quote=False):
        pair = (rule, *sorted((e['rids'][0], other['rids'][0])))
        if (want & (set(e['rids']) | set(other['rids']))) and pair not in flagged:
            flagged.add(pair)
            f = F('warn', e['rec'], rule, what, fix)
            f['records'] = [*e['rids'][:3], *other['rids'][:3]]
            if quote:                                                 # a hint needs the sentence that names the longer end
                f['quote'] = view.quote(other['rec'])
            out.append(f)
    for e in ent.values():                                       # junk in a name
        for n in e["names"]:
            if JUNK.search(n):
                if want & set(e["rids"]):
                    out.append(F("warn", e["rec"], "name-junk", f"the name '{n}' holds a junk character or a page-header word.",
                                 "Put the clean spelling in `name`; keep the OCR form as a weakAlias."))
                break
    items = sorted(ent.items())
    by_ocr = defaultdict(list)
    for k, e in items:
        for n in e["names"]:
            by_ocr[_ocr_key(n)].append((k, n))
    for key, group in by_ocr.items():                            # one entity's two spellings are its aliases, not a pair
        ents = {k for k, _n in group}
        spellings = {n for _k, n in group}
        if len(ents) > 1:
            plain = {_flat(n) for n in spellings}
            for k, n in group:
                other = next(x for x in group if x[0] != k)
                e, o = ent[k], ent[other[0]]
                if len(plain) > 1:
                    emit("ocr-variant", e, o, f"'{n}' and '{other[1]}' differ only by characters OCR confuses (rn/m, l/1/I).",
                         "If one entity, merge them and keep the other spelling as a weakAlias; if two, leave them.")
                else:
                    emit("same-name", e, o, f"'{n}' is the name of {len(ents)} separate entities ({o['schema']}, {e['schema']}).",
                         "Ask whether they are one entity (merge) or keep them apart with something that tells them apart.")
    names = [(k, n) for k, e in items for n in e["names"]]
    for i, (k, n) in enumerate(names):                           # `~` for a lost letter, one letter off, a name inside another
        fn = _flat(n)
        for k2, n2 in names:
            if k2 == k:
                continue
            f2 = _flat(n2)
            e, o = ent[k], ent[k2]
            if _wild(n, n2):
                emit("ocr-variant", e, o, f"'{n}' has a lost letter (`~`); '{n2}' is the same name whole.",
                     "Keep the whole spelling as the name and the OCR form as a weakAlias.")
            elif len(fn) >= MIN_NAME and len(f2) >= MIN_NAME and k < k2 and _lev1(fn, f2) and fn != f2 and "~" not in n + n2 \
                    and _ocr_key(n) != _ocr_key(n2):
                emit("near-spelling", e, o, f"'{n}' and '{n2}' are one letter apart.", "Check whether they are one entity and one spelling is an error.")
            elif (e["schema"] in BODY_KINDS and e["schema"] == o["schema"] and len(fn) >= MIN_NAME
                  and fn != f2 and f2.startswith(fn + " ")):
                rest = f2[len(fn) + 1:].split()
                paren = {w for g in re.findall(r"\(([^)]*)\)", n2) for w in _flat(g).split()}
                core = [w for w in rest if w not in paren]            # "(NIS)" adds an abbreviation, not another body
                if "s" in rest[:-1]:                                  # "State Department's Bureau of ...": a part of it
                    emit("tie-hint", e, o, f"'{n}' is the front of '{n2}' ({e['schema']}): the longer name reads as a part of the "
                         f"shorter, a tie and not a duplicate.", "Read the sentence; record the part-of tie if it states one.", quote=True)
                elif (any(any(c.isdigit() for c in w) and w not in fn.split() for w in rest)
                      or (core and all(w in ROLE_WORDS for w in core))):
                    continue                                          # only a unit number or a role is added: another body
                else:
                    emit("contained-name", e, o, f"'{n}' is the beginning of '{n2}' ({e['schema']}).",
                         "Ask whether they are one entity; if so merge them and keep the short form as an alias.")


# ---- basis words ----------------------------------------------------------------------------------------------

def _basis(view, rec, F, out):
    basis = (rec.get("_meta") or {}).get("basis") or {}
    q = view.quote(rec)
    if not q or HEDGES.search(q):
        return
    for pname, word in sorted(basis.items()):
        if str(word).lower() in BASIS:
            out.append(F("warn", rec, "basis-word", f"{pname} is marked '{word}', but the quote states it plainly (no reporting or hedging phrase).",
                         "Drop the basis word, or cite the sentence that reports or hedges it."))


# a footnote number between two sentences: ". 4 Jonathan ..." or "naval 8 After ..." (the full stop lost); a number before
# a month ("on 7 August") is a date, never a footnote
SPLICE = re.compile(r"(?:\.|(?<=[a-z]))\s+(\d{1,2})\s+(?!(?:%s)\b)([A-Z][a-z]+)" % "|".join(m.title() for m in MONTHS))


def _quote_header(view, rec, F, out):
    s = view.quote(rec)
    m = SPLICE.search(s)
    if m:
        a, b = max(0, m.start() - 30), min(len(s), m.end() + 30)
        out.append(F("warn", rec, "quote-header", f"the note is two sentences spliced at a footnote number ('...{s[a:b]}...').",
                     "Quote only the one sentence; cut the other."))


def value_check(root, records=None, view=None) -> dict:
    """`view`: a `common.View` of this archive the caller already built (callers that run several checks share one)."""
    with readonly(root):
        view = view or View(root)
        ids = view.selected(records)
        findings: list[dict] = []

        def F(sev, rec, rule, what, fix):
            return finding("values", sev, view.entity_of(rec), [rec["id"]], what, fix, rule=rule)

        amounts: list = []
        for rid in ids:
            rec = view.recs[rid]
            if (rec.get("schema") or "Thing") not in schema.SCHEMA:
                continue
            _dates_in_quote(view, rec, F, findings)
            _consistency(view, rec, F, findings)
            _amounts(view, rec, F, findings, amounts)
            _name_in_quote(view, rec, F, findings)
            _basis(view, rec, F, findings)
            _quote_header(view, rec, F, findings)
        _birth_conflicts(view, ids, F, findings)
        _names_across(view, ids, F, findings)
        every = [n for r in view.recs.values() for n in [_first_amount(view, r)] if n is not None]
        if len(every) >= 5:
            med = median(every)
            for n, rid in amounts:
                if med and (n > med * OUTLIER or n < med / OUTLIER):
                    findings.append(F("warn", view.recs[rid], "amount-outlier", f"amount {n:g} is far from the archive's others (median {med:g}).",
                                      "Check the amount against the sentence; it is flagged, never changed."))
        by = Counter(f["rule"] for f in findings)
        counted = {"records": len(ids), "findings_by_rule": dict(by),
                   "findings_by_severity": dict(Counter(f["severity"] for f in findings))}
        return result(view, findings, counted)


def _first_amount(view, rec):
    for v in view.prop(rec, "amount"):
        try:
            return float(re.sub(r"[^\d.]", "", v))
        except ValueError:
            return None
    return None
