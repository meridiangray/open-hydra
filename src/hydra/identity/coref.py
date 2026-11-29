"""coref.py — coreference inside one document: which full name a short form stands for, by code.

The rule that never bends stays: a name is never proof that two records are one entity. Inside one source it is
different: a short form ("Mr. Rockefeller", "Tom Scott", "the Central", "Standard") refers to an entity the source itself
names, and the passage is the evidence. A short form stands for a full name when the page — or, failing that, the
chapter — names **exactly one** candidate whose full name contains it. Two or more candidates (two Rockefellers) is
a question for the person, never a merge; none is "not settled here".

    is_short(name, kind)                  -> a surname with or without an honorific, or an organisation's bare short name
    contains(short, full, kind)           -> `full` is a fuller name that `short` can stand for
    pick(form, kind, page, chapter)       -> {verdict: same | question | none, where, candidates}
    chapters(pages)                       -> {page: chapter number} from the headings a text prints ({} when none)
    compatible(a, b)                      -> two kinds a short form may cross (Company and Organization are both bodies)

Shared by the page flow's roster (Pass B) and hydra's Suggestions (Merge), so both settle a short form the same way.
"""
from __future__ import annotations

import re
import unicodedata

HONORIFICS = frozenset("""mr mrs miss ms messrs dr doctor sir lord lady dame madam madame mme mlle monsieur herr frau
general gen colonel col major maj captain capt lieutenant lt commodore admiral adm sergeant sgt judge justice senator
sen governor gov president pres secretary rev reverend father brother sister professor prof hon honorable honourable
deacon bishop cardinal king queen prince princess duke earl count baron""".split())
FEMALE = frozenset("mrs miss ms lady dame madam madame mme mlle frau sister queen princess".split())
SUFFIXES = frozenset("jr junior sr senior ii iii iv 2nd 3rd".split())
# a given name and the forms it is written in (Tom Scott is Thomas A. Scott); either way round
NICKNAMES = {
    "thomas": "tom tommy thos", "william": "will bill billy willie wm", "james": "jim jimmy jas jamie",
    "john": "jack johnny jno", "robert": "rob bob bobby robt", "richard": "dick rick rich richd",
    "edward": "ed ned eddie edw", "henry": "harry hal hank", "charles": "charlie chas chuck", "joseph": "joe jos",
    "samuel": "sam saml", "daniel": "dan danny", "benjamin": "ben benj", "frederick": "fred fredk",
    "andrew": "andy", "nicholas": "nick", "michael": "mike", "peter": "pete", "stephen": "steve", "steven": "steve",
    "anthony": "tony", "alexander": "alex alec sandy", "george": "geo", "francis": "frank", "franklin": "frank",
    "lawrence": "larry", "theodore": "ted teddy theo", "nathaniel": "nat nate", "jonathan": "jon",
    "zachariah": "zach", "isaac": "ike", "abraham": "abe", "elizabeth": "liz beth betty bess eliza",
    "margaret": "peggy maggie meg", "catherine": "kate kitty cathy", "katherine": "kate kitty", "mary": "molly polly",
    "susan": "sue susie", "patrick": "pat", "patricia": "pat", "albert": "al bert", "alfred": "al alf",
    "herbert": "herb bert", "gilbert": "gil", "oliver": "ollie", "hezekiah": "hez", "jeremiah": "jerry",
    "gerald": "jerry", "matthew": "matt", "timothy": "tim", "walter": "walt", "leonard": "len", "ronald": "ron",
    "donald": "don", "raymond": "ray", "eugene": "gene", "augustus": "gus", "cornelius": "neil corny",
}
_NICK = {}
for _full, _forms in NICKNAMES.items():
    for _f in _forms.split():
        _NICK.setdefault(_f, set()).add(_full)
# the word that says what kind of body a name is: a name that ends in one is a full name in its own right
DESIGNATORS = frozenset("""company co corporation corp incorporated inc limited ltd llc plc firm railroad railway road rr
line lines system works bank trust association society club institute university college school hospital office
bureau agency department ministry commission committee council board authority foundation fund party union
brothers bros partners group syndicate exchange""".split())
# a body named by an institution word alone ("the Navy", "the Senate") names a body of its own, not a short form
INSTITUTION = frozenset("""navy army air force marines government congress senate house parliament assembly ministry
department office agency bureau police court courts council committee cabinet treasury state administration
legislature crown church university college party union""".split())
STOP = frozenset("the of and & a an".split())
ORG = frozenset("Company Organization PublicBody LegalEntity".split())
HEADING = re.compile(r"^\s*(?:CHAPTER|Chapter|BOOK|Book|PART|Part)\s+(?:[IVXLC]+|\d+|[A-Z][A-Za-z-]+(?:[ -][A-Z][A-Za-z-]+)?)"
                     r"\s*[.:]?\s*$", re.M)


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c))


def tokens(name: str) -> list[str]:
    """A name's words, lower case, with their dots ("J." stays "j.", so an initial is still an initial)."""
    t = _fold(name).replace("’", "'").replace("'s ", " ")
    return [w for w in (x.strip(",;:()[]\"'").lower() for x in t.split()) if w]


def _bare(w: str) -> str:
    return w.rstrip(".")


def person_parts(name: str) -> tuple[list[str], list[str], str, str]:
    """(honorifics, given names and initials, surname, suffix) of a person's name; ("", ...) parts when absent."""
    ws = tokens(name)
    hon = []
    while ws and _bare(ws[0]) in HONORIFICS and len(ws) > 1:
        hon.append(_bare(ws.pop(0)))
    suffix = ""
    if len(ws) > 1 and _bare(ws[-1]) in SUFFIXES:
        suffix = _bare(ws.pop())
    if not ws:
        return hon, [], "", suffix
    return hon, [_bare(w) for w in ws[:-1]], _bare(ws[-1]), suffix


def _initial(w: str) -> bool:
    return len(w) == 1


def _given_ok(s: str, g: str) -> bool:
    """One given name of the short form against one of the full name: the same, an initial of it, or a form of it."""
    if s == g:
        return True
    if _initial(s) or _initial(g):
        return s[0] == g[0]
    return g in _NICK.get(s, ()) or s in _NICK.get(g, ()) or bool(_NICK.get(s, set()) & _NICK.get(g, set()))


def _more(s: list[str], g: list[str]) -> bool:
    """The full name's given names say more than the short form's (more of them, or a whole name for an initial or a
    nickname)."""
    if len(g) > len(s):
        return True
    return any(a != b and (_initial(a) and not _initial(b) or not _initial(a) and b in _NICK.get(a, ()))
               for a, b in zip(s, g))


def org_words(name: str) -> list[str]:
    return [_bare(w) for w in tokens(name) if _bare(w) not in STOP]


def _plural_designator(w: str) -> bool:
    return w.endswith("s") and w[:-1] in DESIGNATORS and w not in DESIGNATORS


def is_group(name: str) -> bool:
    """Two bodies or more under one name ("Lake Shore and New York Central Railroads", "the railroads")."""
    ws = org_words(name)
    return bool(ws) and _plural_designator(ws[-1])


def is_short(name: str, kind: str) -> bool:
    """A surname with or without an honorific ("Mr. Rockefeller", "Rockefeller"), an acronym, or an organisation's bare
    short name ("Standard", "the Central": no word that says what kind of body it is)."""
    n = str(name or "").strip()
    if re.fullmatch(r"[A-Z][A-Z0-9&.\-]{1,9}", n):
        return True
    if kind == "Person":
        _hon, given, sur, _suf = person_parts(n)
        return bool(sur) and not given
    if kind in ORG:
        ws = org_words(n)
        return 0 < len(ws) <= 2 and not any(w in DESIGNATORS or _plural_designator(w) for w in ws) \
            and not all(w in INSTITUTION for w in ws)
    return False


def compatible(a: str, b: str) -> bool:
    return a == b or (a in ORG and b in ORG)


def contains(short: str, full: str, kind: str) -> bool:
    """`full` is a fuller name `short` can stand for: for a person the same surname, every given name or initial of
    the short form matching the full one's in order (an initial, a nickname: Tom is Thomas), and the full name saying
    more; for a body, the short form's words a run of the full name's own words, the short form naming no kind of body
    and no institution alone, and the full name no group of bodies. A place or a post is never a short form here."""
    if kind == "Person":
        hs, gs, ss, xs = person_parts(short)
        hf, gf, sf, xf = person_parts(full)
        if not ss or ss != sf or not gf:
            return False
        if set(hs) & FEMALE and not set(hf) & FEMALE:
            return False
        if xf and xf != xs and gs:                       # John D. Rockefeller is not John D. Rockefeller Jr.
            return False
        if xs and xs != xf:
            return False
        if not gs:
            return True
        if not _given_ok(gs[0], gf[0]):
            return False
        rest, i = gs[1:], 1
        for s in rest:                                   # the other given names, in order, as a subsequence
            while i < len(gf) and not _given_ok(s, gf[i]):
                i += 1
            if i >= len(gf):
                return False
            i += 1
        return _more(gs, gf)
    if kind in ORG:
        if not is_short(short, kind) or is_group(full):
            return False
        s, f = org_words(short), [w for w in org_words(full)]
        core = [w for w in f if w not in DESIGNATORS]
        if not s or len(f) <= len(s):
            return False
        n = len(s)
        return any(core[i:i + n] == s for i in range(len(core) - n + 1))
    return False


def _fits(form: str, kind: str, cand: dict) -> bool:
    if not compatible(kind, cand.get("kind") or ""):
        return False
    return any(contains(form, n, kind) for n in [cand.get("name"), *(cand.get("names") or ())] if n)


def pick(form: str, kind: str, page: list[dict], chapter: list[dict] | None = None, exclude=()) -> dict:
    """Which candidate a short form stands for. `page` and `chapter` are the candidates ({id, name, kind, names})
    the page and the chapter name. The page decides when it names any candidate: one is `same`, two or more a
    `question`; only a page that names none falls back to the chapter, the same way. `none` when neither names one."""
    skip = set(exclude)
    for where, cands in (("page", page), ("chapter", chapter or [])):
        hits, seen = [], set()
        for c in cands:
            if c.get("id") in skip or c.get("id") in seen or not _fits(form, kind, c):
                continue
            seen.add(c.get("id"))
            hits.append(c)
        if len(hits) == 1:
            return {"verdict": "same", "where": where, "candidates": hits}
        if len(hits) > 1:
            return {"verdict": "question", "where": where, "candidates": hits}
    return {"verdict": "none", "where": None, "candidates": []}


def chapters(pages: dict) -> dict[int, int]:
    """{page: chapter number}: a page that prints a chapter heading ("CHAPTER TWO", "Chapter 3", "PART II") starts a
    chapter. {} when the text prints no heading: then no page falls back to a chapter."""
    out, n, seen = {}, 0, False
    for p in sorted(pages):
        if HEADING.search(str(pages[p] or "")):
            n += 1
            seen = True
        out[p] = n
    return out if seen else {}


def chapter_pages(chaps: dict[int, int], page) -> set:
    """The pages of the chapter `page` is in (an empty set when the text prints no chapters)."""
    if not chaps or page not in chaps:
        return set()
    c = chaps[page]
    return {p for p, x in chaps.items() if x == c}
