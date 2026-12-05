"""fit.py — which place a name means, judged by what the document says around it; and the check that notices when a
place was set against that (hydra-docs plans/geo-context.md).

One ranker, called by every path that turns a name into a place (the page flow, `geo_resolve`, `site`'s preview, the
places workflow, Labels):

    Signals(country, guessed, text, near, doc, own, home, publisher, language)      what the caller already holds
    score(cand, sig)            -> (points, [why])
    merge_near(cands)           candidates within 25 km are one (a city and its boundary, a place and its county)
    rank(cands, sig)            -> {pick, ask, ranked, why}: a pick only with fit >= 2.0 and a lead >= 1.0 over the
                                   next place; otherwise `ask`, and no link is made

A candidate is a dict: name, cc (lower-case ISO code), region (its first-level region's name), parts (its name, then
the places that hold it, finest first), lat, lon, and importance or population (prominence). `chain_parts` and
`candidate` build the register's side of that.

The build check (`located.compute` calls it):

    profiles(placed, country_only)      -> {doc: {n, cc, adm1}, "_archive": ...}: where each source's places are
    outliers(placed, country_only, ctx) -> findings `geo.outlier` (strong) and `geo.lone` (soft)
    alternatives(...)                   the namesakes a flagged place may be
    repoint(root, body, key)            point a Place at another register place; every GeoLink follows
    questions(root, flags)              the Review questions for the strong flags, with one-click actions
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from pathlib import Path

from hydra.archive import collections_io, layout
from hydra.geo import conf as gconf, countries, register, shapes
from hydra.review import verdicts as vd

NEAR_KM = 25                  # candidates this close are one place
MIN_FIT = 2.0                 # a pick needs this much from the context...
MIN_LEAD = 1.0                # ...and this much over the next place
PROMINENCE = 0.4              # at most, and only between places of one country
REGION_WORD, COUNTRY_WORD, GUESSED = 3.0, 2.0, 3.0
SHARE_COUNTRY, SHARE_REGION = 2.0, 2.0
MIN_PROFILE = 3               # places a document must name before its profile counts
FEW_COUNTRIES = {"he": "il", "el": "gr", "ja": "jp", "ko": "kr", "vi": "vn", "th": "th", "fa": "ir", "tr": "tr",
                 "pl": "pl", "cs": "cz", "hu": "hu", "ro": "ro", "bg": "bg", "uk": "ua"}   # never en, es, fr, ar, pt, de
STRONG, SOFT = "geo.outlier", "geo.lone"
KEEP_KEY = "geo-fit-"         # verdict `geo-fit-<body>: keep`
THIN, ARCHIVE_MIN, LONE_SHARE = 3, 5, 0.6
ARCHIVE = "_archive"


class Signals:
    """What the caller holds about the place's surroundings. Every field is optional; an empty one adds nothing."""

    def __init__(self, country=None, guessed=None, text="", near=(), doc=None, own=None, home=None, publisher=None,
                 language=None):
        self.country = (country or "").lower() or None        # stated: other countries drop out
        self.guessed = (guessed or "").lower() or None        # a model's guess for the mention: +3, not a filter
        self.text = _fold(text)                               # the quote and the page
        self.near = [x for x in near or () if isinstance(x, dict)]    # [{cc, region?}] other places of the page
        self.doc = doc if isinstance(doc, dict) else None     # {n, cc: {cc: n}, adm1: {region: n}}
        self.own = own if isinstance(own, dict) else None     # {cc: [..], region: [..]} the entity's own places
        self.home = (home or "").lower() or None
        self.publisher = (publisher or "").lower() or None
        self.language = (language or "").lower() or None


def _fold(s) -> str:
    return " ".join(str(s or "").casefold().split())


def _in(text: str, phrase) -> bool:
    p = _fold(phrase)
    return len(p) >= 3 and re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", text) is not None


def rk(cc, region) -> str:
    """The key a region is counted by in a profile: its country too, since regions share names (Georgetown)."""
    return f"{cc or ''}/{_fold(region)}" if region else ""


def _halves(part: str) -> list[str]:
    """A region's name, and (for a hyphenated one: Demerara-Mahaica) each half long enough to be a name of its own."""
    return [part, *[w for w in re.split(r"[-–]", part) if len(w.strip()) >= 6]] if re.search(r"[-–]", part) else [part]


def _share(doc: dict | None, field: str, key) -> float:
    if not doc or (doc.get("n") or 0) < MIN_PROFILE or not key:
        return 0.0
    return (doc.get(field) or {}).get(key, 0) / doc["n"]


def supported(cand: dict, sig: Signals) -> bool:
    """Does anything beyond the name stand behind this candidate's country?"""
    cc = cand.get("cc")
    return bool(cc) and (sig.country == cc or sig.guessed == cc or _share(sig.doc, "cc", cc) > 0
                         or cc in ((sig.own or {}).get("cc") or ()))


def score(cand: dict, sig: Signals) -> tuple[float, list[str]]:
    """The context's points for one candidate (prominence is added by `rank`, between places of one country)."""
    pts, why = 0.0, []
    cc, region = cand.get("cc"), _fold(cand.get("region"))
    parts = [p for p in cand.get("parts") or () if p]
    name = _fold(cand.get("name"))
    if sig.guessed and cc == sig.guessed:
        pts += GUESSED
        why.append(f"the page's country guess is {cc.upper()}")
    inner = [p for p in parts[1:-1] if _fold(p) != name]
    if cand.get("region") and cand["region"] not in inner:
        inner.append(cand["region"])
    hit = next((p for p in inner if any(_in(sig.text, n) for n in _halves(p))), None)
    if hit:
        pts += REGION_WORD
        why.append(f"the text names {hit}")
    cname = parts[-1] if len(parts) > 1 else cand.get("country")
    if cname and _in(sig.text, cname):
        pts += COUNTRY_WORD
        why.append(f"the text names {cname}")
    for n in sig.near:
        if region and _fold(n.get("region")) == region:
            pts += 2
            why.append(f"another place of the page is in {cand['region']}")
            break
    else:
        if cc and any(n.get("cc") == cc for n in sig.near):
            pts += 1
            why.append("another place of the page is in the same country")
    s = _share(sig.doc, "cc", cc)
    if s:
        pts += SHARE_COUNTRY * s
        why.append(f"{round(s * 100)}% of the document's places are in {cc.upper()}")
    r = _share(sig.doc, "adm1", rk(cc, region))
    if r:
        pts += SHARE_REGION * r
        why.append(f"{round(r * 100)}% are in {cand['region']}")
    if sig.own:
        if cc and cc in (sig.own.get("cc") or ()):
            pts += 1
            why.append("the entity's own places are in this country")
        if region and region in {_fold(x) for x in sig.own.get("region") or ()}:
            pts += 1
            why.append("and in this region")
    if sig.home and cc == sig.home:
        pts += 0.5
        why.append("the archive's home country")
    if sig.publisher and cc == sig.publisher:
        pts += 0.5
        why.append("the source's publisher is there")
    if sig.language and FEW_COUNTRIES.get(sig.language) == cc:
        pts += 0.25
        why.append("the source's language")
    return pts, why


def _km(a: dict, b: dict) -> float | None:
    try:
        return shapes.distance_km([a["lon"], a["lat"]], [b["lon"], b["lat"]])
    except (KeyError, TypeError):
        return None


def _best_of(group: list[dict]) -> dict:
    return max(group, key=lambda c: (c.get("fit", 0), c.get("hint", 0), c.get("importance") or 0,
                                     c.get("population") or 0, -group.index(c)))


def merge_near(cands: list[dict], km: float = NEAR_KM) -> list[dict]:
    """Candidates within `km` of each other are one place: the higher-scoring one is kept (then the one with a `hint`,
    then the more prominent). A candidate with no point stands alone."""
    groups: list[list[dict]] = []
    for c in cands:
        for g in groups:
            d = _km(c, g[0])
            if d is not None and d <= km:
                g.append(c)
                break
        else:
            groups.append([c])
    return [_best_of(g) for g in groups]


def rank(cands: list[dict], sig: Signals | None = None, lone_ok=None) -> dict:
    """{pick, ask, ranked, why}. `ranked` is every candidate left, best first, each with its `fit` and `why`.
    `lone_ok(cand)` may stand in for context support when only one candidate is left (the page flow's OSM importance)."""
    sig = sig or Signals()
    pool = list(cands)
    if sig.country:
        kept = [c for c in pool if c.get("cc") == sig.country]
        pool = kept or pool
    scored = []
    for c in pool:
        pts, why = score(c, sig)
        scored.append({**c, "fit": pts, "why": why})
    scored = merge_near(scored)
    by_cc: dict = {}
    for c in scored:
        by_cc.setdefault(c.get("cc"), []).append(c)
    for cc, grp in by_cc.items():                       # prominence breaks ties inside one country, never across
        if cc is None:                                  # no country known: nothing to say they are of one country
            continue
        top = max((c.get("importance") or c.get("population") or 0) for c in grp)
        if len(grp) > 1 and top > 0:
            for c in grp:
                c["fit"] += PROMINENCE * (c.get("importance") or c.get("population") or 0) / top
    for c in scored:
        c["fit"] = round(c["fit"], 3)
    scored.sort(key=lambda c: (-c["fit"], -(c.get("hint") or 0), -(c.get("importance") or 0), -(c.get("population") or 0),
                               c.get("key") or c.get("name") or ""))
    out = {"pick": None, "ask": bool(scored), "ranked": scored, "why": ""}
    if not scored:
        out["why"] = "no candidates"
    elif len(scored) == 1:
        c = scored[0]
        if supported(c, sig) or (lone_ok is not None and lone_ok(c)):
            out.update(pick=c, ask=False, why="the only place left, and its country has support")
        else:
            out["why"] = "the only place left, but nothing in the context supports its country"
    else:
        a, b = scored[0], scored[1]
        if a["fit"] >= MIN_FIT and a["fit"] - b["fit"] >= MIN_LEAD:
            out.update(pick=a, ask=False, why="; ".join(a["why"]) or "the context fits it")
        else:
            out["why"] = (f"fit {a['fit']} against {b['fit']}: needs {MIN_FIT} and a lead of {MIN_LEAD}"
                          if a["fit"] >= MIN_FIT or a["fit"] - b["fit"] >= MIN_LEAD or not a["fit"]
                          else f"fit {a['fit']} is under {MIN_FIT}")
    return out


# ---- a register place as a candidate -------------------------------------------------------------------------------

def chain_parts(reg, c: dict) -> dict:
    """{parts, region, cc, lat, lon} for a register candidate: its name, the region and country that hold it (as far as
    the installed layers know). A place the archive holds (archive/upstream.py) carries its `chain`: no register is asked."""
    parts = [c["name"]]
    at = c.get("at")
    chain = list(c.get("chain") or ())
    if at and "chain" not in c:
        try:
            chain = reg.contains(at)
        except Exception:                                  # a missing layer only leaves the label shorter
            chain = []
    by = {x.get("level"): x.get("name") for x in chain}
    region = by.get("adm1") or (c["name"] if c.get("level") == "adm1" else None)
    for lv in ("adm1", "adm0"):
        n = by.get(lv)
        if n and n not in parts:
            parts.append(n)
    cc = next((k.split(":", 1)[1][:2].lower() for k in [*c.get("keys", [c.get("key", "")]), *(c.get("within") or [])]
               if str(k).startswith("iso3166:")), None)
    if cc is None:
        cc = next((x["key"].split(":", 1)[1][:2].lower() for x in chain
                   if x.get("level") == "adm0" and str(x.get("key", "")).startswith("iso3166:")), None)
    out = {"parts": parts, "region": region, "cc": cc}
    if at:
        out.update(lat=at[1], lon=at[0])
    return out


# ---- the build check ------------------------------------------------------------------------------------------------

def profiles(placed: list[dict], country_only: dict | None = None) -> dict:
    """{doc: {n, cc: {cc: n}, adm1: {region: n}}, "_archive": {...}}. `placed`: [{body, cc, region, docs: [h]}], one per
    located place finer than a country; `country_only`: {doc: [cc]} countries a citing entity states (counted once)."""
    out: dict = {}

    def add(key, cc, region):
        d = out.setdefault(key, {"n": 0, "cc": Counter(), "adm1": Counter()})
        d["n"] += 1
        if cc:
            d["cc"][cc] += 1
        if region:
            d["adm1"][rk(cc, region)] += 1
    for p in placed:
        for doc in p["docs"]:
            add(doc, p.get("cc"), p.get("region"))
        add(ARCHIVE, p.get("cc"), p.get("region"))
    seen_arch = set()
    for doc, ccs in (country_only or {}).items():
        for cc in ccs:
            add(doc, cc, None)
            seen_arch.add(cc)
    for cc in sorted(seen_arch):
        add(ARCHIVE, cc, None)
    return {k: {"n": v["n"], "cc": dict(sorted(v["cc"].items())), "adm1": dict(sorted(v["adm1"].items()))}
            for k, v in sorted(out.items())}


def _without(p: dict, x: dict) -> dict:
    cc, ad = Counter(p.get("cc")), Counter(p.get("adm1"))
    n = p["n"] - 1
    if x.get("cc"):
        cc[x["cc"]] -= 1
    if x.get("region"):
        ad[rk(x.get("cc"), x["region"])] -= 1
    return {"n": n, "cc": {k: v for k, v in cc.items() if v > 0}, "adm1": {k: v for k, v in ad.items() if v > 0}}


def _top(cc: dict, n: int = 3) -> dict:
    return dict(sorted(cc.items(), key=lambda kv: (-kv[1], kv[0]))[:n])


def outliers(placed: list[dict], prof: dict, ctx) -> list[dict]:
    """The findings for places set against their documents. `ctx` supplies what the check cannot know itself:
        ctx.stated(body, cc, region) -> True when the place's own text names its country or region
        ctx.kept(body)               -> True when a person answered "Keep"
        ctx.namesakes(name, cc)      -> [{key, where, region}] a place of that name in that country
        ctx.region_text(body, region) -> True when the region's name is in the text of the place's sources
        ctx.country_name(cc)         -> the country's name
    Strong `geo.outlier` (warning): the place's country appears nowhere else in the source, a namesake stands in a
    country the source does name, and that namesake's region has support of its own. Soft `geo.lone` (info): the same
    with no namesake, when one country holds 60% or more of the places."""
    found = []
    for x in placed:
        cc = x.get("cc")
        own_region = x.get("region") if _fold(x.get("region")) != _fold(x.get("name")) else None   # its own name states nothing
        if not cc or ctx.kept(x["body"]) or ctx.stated(x["body"], cc, own_region):
            continue
        docs = [d for d in x["docs"] if d in prof]
        judged = []
        sub = (lambda q: q) if x.get("new") else (lambda q: _without(q, x))      # a place not yet built is in no profile
        for d in docs:
            p = sub(prof[d])
            if p["n"] < THIN:                                   # a thin document: the archive judges it
                p = sub(prof[ARCHIVE]) if ARCHIVE in prof else None
                if not p or p["n"] < ARCHIVE_MIN:
                    continue
                d = ARCHIVE
            judged.append((d, p))
        if not judged or any(p["cc"].get(cc, 0) for _, p in judged):
            continue                                            # some document also names this country: it fits
        d, p = max(judged, key=lambda t: t[1]["n"])
        n = p["n"]
        ccn = ctx.country_name
        near = []
        for k in sorted(p["cc"], key=lambda k: (-p["cc"][k], k)):
            for ns in ctx.namesakes(x["name"], k):
                ok = rk(k, ns.get("region")) in p["adm1"] or (ns.get("region") and ctx.region_text(x["body"], ns["region"]))
                if ok:
                    near.append({**ns, "cc": k})
        top = _top(p["cc"])
        base = {"body": x["body"], "doc": d, "cc": cc, "n": n, "profile": top}
        if near:
            k = near[0]["cc"]
            msg = (f"{x['name']} → {ccn(cc)} is the only {ccn(cc)} place in this source; {near[0]['where']} "
                   f"fits its {p['cc'][k]} {ccn(k)} places.")
            found.append({"code": STRONG, "level": "warning", "message": msg, "alternatives": [
                {"key": a["key"], "where": a["where"]} for a in near[:4]], **base})
        else:
            lead_cc = max(p["cc"], key=lambda k: (p["cc"][k], k), default=None)
            if n >= ARCHIVE_MIN and lead_cc and p["cc"][lead_cc] / n >= LONE_SHARE:
                found.append({"code": SOFT, "level": "info", "message":
                              f"{x['name']} is the only {ccn(cc)} place in this source; its places are "
                              f"{round(p['cc'][lead_cc] / n * 100)}% {ccn(lead_cc)}.", **base})
    return found


# ---- what a caller holds, read for it -------------------------------------------------------------------------------

def read_profiles(root) -> dict:
    """universe/.parsed/geo/profiles.json (written by the build), {} when there is none."""
    from hydra.geo import located  # lazy: cycle
    return located.profiles(root)


def profile_of(root, source=None, entity_row=None) -> dict | None:
    """The profile of a source document ({n, cc, adm1}), else the archive's; None when the build wrote none. `source`
    is the document's H or body. An entity's own places (`entity_row`, a located row) are read by `signals_for`."""
    prof = read_profiles(root)
    if source:
        s = str(source)
        for k, v in prof.items():
            if k != ARCHIVE and (k == s or k.endswith(s) or s.endswith(k)):
                return v
    return prof.get(ARCHIVE)


def signals_for(root, context=None, scope=None, entity_row=None, name="") -> Signals:
    """Signals from a caller's `context` {quote, text, source, near, country, guessed, publisher, language}, a scope key
    (`iso3166:US…` states the country), the located row of the entity being placed, and the archive's own files."""
    c = dict(context or {})
    cc = c.get("country")
    if not cc and scope and str(scope).lower().startswith("iso3166:"):
        cc = str(scope).split(":", 1)[1][:2]
    text = " ".join(str(x) for x in (c.get("quote"), c.get("text"), *[n for n in c.get("near") or () if isinstance(n, str)]) if x)
    own = None
    if entity_row and entity_row.get("countries"):
        own = {"cc": [x.lower() for x in entity_row["countries"]]}
    try:
        home = gconf.load(root).get("home") or None
    except Exception:
        home = None
    return Signals(country=cc, guessed=c.get("guessed"), text=text, near=c.get("near_places") or (),
                   doc=c.get("doc") or profile_of(root, c.get("source")), own=own, home=home, publisher=c.get("publisher"),
                   language=c.get("language"))


class RegisterCtx:
    """`outliers`' questions answered from this machine's register, for a place not yet in a build (`site`'s preview)."""

    def __init__(self, reg, names=None):
        self.reg, self.names = reg, names or {}

    def kept(self, body):
        return False

    def stated(self, body, cc, region):
        return False

    def region_text(self, body, region):
        return False

    def country_name(self, cc):
        return _cc_name(cc)

    def namesakes(self, name, cc):
        out = []
        try:
            hits = self.reg.match(name, f"iso3166:{cc.upper()}")
        except register.RegisterError:
            return out
        for c in hits:
            info = chain_parts(self.reg, c)
            out.append({"key": c["key"], "where": " · ".join(info["parts"]), "region": info["region"]})
        return out


def would_flag(root, name: str, cc: str, region: str | None, docs: list[str], reg=None) -> dict | None:
    """The `geo.outlier` finding a place about to be written would earn against the documents it cites, or None.
    Read from the last build's profiles; the place is not in them yet."""
    prof = read_profiles(root)
    if not prof or not cc:
        return None
    x = {"body": "(new)", "name": name, "cc": cc.lower(), "region": region, "docs": [d for d in docs if d in prof] or [ARCHIVE],
         "new": True}
    got = outliers([x], prof, RegisterCtx(reg or register.store()))
    return next((f for f in got if f["code"] == STRONG), None)


# ---- acting on a flag ---------------------------------------------------------------------------------------------

def keep_key(body: str) -> str:
    return KEEP_KEY + body


def kept(root) -> set[str]:
    """The bodies a person answered "Keep" for (verdict `geo-fit-<body>: keep`)."""
    given, _ = vd.load(root)
    return {k[len(KEEP_KEY):] for k, v in given.items() if isinstance(k, str) and k.startswith(KEEP_KEY) and v == "keep"}


def _cc_name(cc: str) -> str:
    try:
        return (countries.countries().get(cc.lower()) or [cc.upper()])[0]
    except Exception:
        return cc.upper()
