"""labgeo.py — the Labels Geography tab's data (LV5-G, docs/plans/labels-v5.md): GET /labelling/geo/<body>.json.

    data(wiki, L, body) -> {
        title, schema,
        fields:  [field]                the place fields the entry has filled, each with its values
        catalog: [field]                every field the "+ Field" menu offers (no values), in its group
        sources: [lead]                 places named in the text of the entry's kept sources and records' notes, found in the
                                        local register by their exact name (no geocoder, no network)
        news:    [{name, quote, src, srcTitle}]   a capitalized phrase in that text that holds a register name and more
        links:   [lead]                 places other entries bring onto this one through geo.yaml `reach:`
    }
    field = {k: "role:born" | "prop:nationality", kind, id, label, code (Wikidata P-code or ""), icon, group, fits: [level],
             one, values: [{name, level, cc?, key?, primary?, token?}]}
    lead  = {name, count, levels: [{level, key, name, cc?, alt, chain}], quote?, src?, srcTitle?, via?}

A level is adm0 adm1 adm2 adm3 settlement site address point. Everything comes from this machine: the archive's build, its
kept sources and the place register.
"""
from __future__ import annotations

import re
import threading
from collections import Counter
from pathlib import Path

from hydra import labels, layout, wdprops
from hydra.wiki import readers

ALL = ("adm0", "adm1", "adm2", "adm3", "settlement", "site", "address", "point")
FINE = ("adm1", "adm2", "adm3", "settlement", "site", "address", "point")
HERE = ("site", "address", "point")                  # a building, a plot, an entrance: not a region
# which levels each geo role takes (the rest of the roles take FINE)
FITS = {"home": ("adm0",), "posting": ("adm0", "adm1"), "jurisdiction": ("adm0", "adm1", "adm2"),
        "location": ALL, "event": ALL, "base": ALL, "route": ALL, "access": HERE, "entrance": HERE, "footprint": HERE,
        "boundary": HERE, "building": HERE, "grounds": HERE}
ONE_ROLES = {"born", "died", "buried", "seat", "event", "home", "posting", "footprint", "boundary"}
MANY_PROPS = {"citizenship"}
ONLY = {"work": ("Person",), "detention": ("Person",)}          # roles that only fit some types
SUGGEST_PROP = (("Person", "nationality"), ("Thing", "country"))
MAX_LEADS = 24


def _title(wiki, b: str) -> str:
    return wiki.title(b)


def _cc(key: str) -> str:
    m = re.fullmatch(r"iso3166:([A-Z]{2})", key or "")
    return m.group(1).lower() if m else ""


def _level_of(key: str | None) -> str:
    from hydra.geo import aspects
    lv = aspects._level(key) if key else ""
    return {"adm0": "adm0", "adm1": "adm1", "adm2": "adm2", "adm3": "adm3", "settlement": "settlement"}.get(lv, "")


# ---- the fields --------------------------------------------------------------------------------------------------

def _defs(wiki, p: dict, conf: dict) -> list[dict]:
    """Every place field the entry's type could take: its geo roles and its country-type properties, each in a group."""
    from hydra import schema
    from hydra.geo import aspects
    root, sc = wiki.root, p["schema"]
    suggested = [r for r in aspects.roles_for(conf, sc) if r in conf["roles"]]
    props = [k for k, v in schema.resolve(sc)["props"].items() if v.get("type") == "country" and k in labels.COUNTRY_PROPS]
    sug_prop = next((pr for t, pr in SUGGEST_PROP if schema.is_a(sc, t) or t == "Thing" and pr in props), "")
    out = []
    for k in props:
        spec = schema.resolve(sc)["props"][k]
        out.append({"k": f"prop:{k}", "kind": "prop", "id": k, "label": spec.get("label") or k, "icon": "globe",
                    "code": wdprops.code(k, sc, root) or "", "fits": ["adm0"], "one": k not in MANY_PROPS,
                    "group": "Suggested" if k == sug_prop else "Schema"})
    for r, d in conf["roles"].items():
        if r == "label" or (r in ONLY and not any(schema.is_a(sc, t) for t in ONLY[r])):
            continue
        group = "Suggested" if r in suggested else "Wikidata" if r in ONLY else "Places"
        out.append({"k": f"role:{r}", "kind": "role", "id": r, "label": d["label"], "icon": aspects.icon(conf, r),
                    "code": wdprops.code(f"GeoLink.{r}", None, root) or "", "fits": list(FITS.get(r, FINE)),
                    "one": r in ONE_ROLES, "group": group})
    order = {"Suggested": 0, "Places": 1, "Schema": 2, "Wikidata": 3}
    pos = {f"role:{r}": i for i, r in enumerate(suggested)}
    out.sort(key=lambda f: (order[f["group"]], pos.get(f["k"], 99) if f["group"] == "Suggested" else 0,
                            f["label"].casefold() if f["group"] != "Suggested" else ""))
    return out


def _filled(wiki, p: dict, model, defs: list[dict]) -> dict[str, list[dict]]:
    """{field key: [value]} the entry already holds: its geo links by role, its country properties."""
    from hydra.geo import aspects, conf as gconf
    root, body = wiki.root, p["body"]
    got: dict[str, list[dict]] = {}
    if model is not None:
        try:
            for a in aspects.aspects(root, body, model, candidates=False)["aspects"]:
                for f in a["fills"]:
                    if f.get("derived"):
                        continue
                    pg = model.pages.get(f.get("location") or "") or {}
                    key = f.get("key")
                    lv = _level_of(key) or ("point" if f.get("self") else "address" if pg.get("schema") == "Address" else "site")
                    got.setdefault(f"role:{a['role']}", []).append({
                        "name": "This point" if f.get("self") else f["title"], "level": lv, **({"cc": f["cc"]} if f.get("cc") else {}),
                        **({"key": key} if key else {}), "primary": bool(f.get("primary")),
                        **({"token": f"drop:rec@{str(f['record']).split(':', 1)[-1]}"} if f.get("record") and f.get("via") == "geolink" else {})})
        except Exception:
            pass
    try:
        raw = labels.own_props(root, body)
    except labels.LabelError:
        raw = {}
    from hydra.wiki import views
    for d in defs:
        if d["kind"] != "prop":
            continue
        for v in raw.get(d["id"], ()):
            v = str(v)
            if not v:
                continue
            code = v.lower() if re.fullmatch(r"[A-Za-z]{2}", v) else ""
            got.setdefault(d["k"], []).append({"name": views.country(v), "level": "adm0", **({"cc": code, "key": f"iso3166:{code.upper()}"} if code else {}),
                                               "token": f"drop:{d['id']}@{labels.quote(v)}"})
    return got


# ---- the register's names ----------------------------------------------------------------------------------------

_LOCK = threading.Lock()
_ADM0: dict = {}
_FINE: dict = {}                    # cc -> {normalized name: [entry]}
_BUCKET: dict = {}


def _entry(key, name, level, cc, pop=0):
    return {"key": key, "name": name, "level": level, "cc": cc, "pop": pop}


def _adm0(reg) -> dict:
    from hydra.geo import register
    with _LOCK:
        if _ADM0.get("home") != str(reg.home):
            idx: dict = {}
            world = []
            lay = reg.layer("adm0")
            for e in lay.entries if lay else ():
                p = e["p"]
                if p.get("disputed"):
                    continue
                cc = _cc(p["key"]) or ""
                world.append({"key": p["key"], "name": p["name"], "level": "adm0"})
                for n in e["names"]:
                    idx.setdefault(n, []).append(_entry(p["key"], p["name"], "adm0", cc))
            _ADM0.clear()
            _ADM0.update(home=str(reg.home), idx=idx, world=sorted(world, key=lambda x: register.norm_name(x["name"])))
        return _ADM0["idx"]


def world() -> list[dict]:
    """Every country of the register, by name: Browse's first level (the picker's own list stops at sixty)."""
    from hydra.geo import register
    try:
        _adm0(register.store())
    except register.RegisterError:
        return []
    return _ADM0.get("world") or []


def _fine(reg, cc: str) -> dict:
    """The names of one country's regions, districts and towns, from the installed layers (empty when they are not)."""
    from hydra.geo import register
    k = (str(reg.home), cc)
    with _LOCK:
        if k in _FINE:
            return _FINE[k]
    idx: dict = {}
    bi = reg._bindex()
    iso3 = (bi or {}).get("iso3", {}).get(cc.upper())
    for u in (bi["units"] if bi and iso3 else ()):
        if u[2] == iso3 and u[3] in ("adm1", "adm2", "adm3"):
            for n in register._names(u[4], u[5]):
                idx.setdefault(n, []).append(_entry(u[0], u[4], u[3], cc))
    towns = reg._towns(cc.upper())
    for r in towns["rows"] if towns else ():
        for n in register._names(r[1], r[2]):
            idx.setdefault(n, []).append(_entry(f"geonames:{r[0]}", r[1], "settlement", cc, r[6]))
    with _LOCK:
        _FINE[k] = idx
    return idx


def _scope(wiki) -> list[str]:
    """The countries this archive deals in, most used first (lower-case ISO codes)."""
    n = Counter()
    for pg in wiki.pages.values():
        for box in pg.get("infobox") or ():
            if box.get("type") == "country":
                for v in box["values"]:
                    c = str(v.get("value") or "")
                    if re.fullmatch(r"[A-Za-z]{2}", c):
                        n[c.lower()] += 1
    return [c for c, _ in n.most_common(30)]


# ---- the text ----------------------------------------------------------------------------------------------------

STOP = {w for w in """In The At On From His Her He She It They We You After Before During By For With Following However But And As This That
These Those A An Of To Is Was Were Are Be Has Had Have Not No Yes If When While Since Until Also Both Each Some Many Most
Other Another Such Their Its Our My Your One Two Three Four Five Six Seven Eight Nine Ten Who Whom Which What Where Why How
January February March April May June July August September October November December Monday Tuesday Wednesday Thursday
Friday Saturday Sunday Eastern Western Northern Southern Central Middle Upper Lower See Retrieved Archived Wikipedia Reuters Source Notes Dates Roles Recorded Recorded Founder Chairman""".split()}
TITLES = {w for w in """Prince Princess King Queen Sheikh Sheik Emir Sultan Mr Mrs Ms Dr Prof Professor Minister President Governor Ambassador
General Colonel Captain Sir Lord Lady Crown Saint""".split()}
LINK = {"bin", "ibn", "bint", "abu", "of", "de", "del", "la", "le", "van", "von", "du", "da", "and"}
PERSON = {"bin", "ibn", "bint", "abu"}
AT = re.compile(r"\b(?:at|in|near|inside|outside|to|from|visited|reached|held|detained)(?:\s+the)?\s+$", re.I)
WORD = re.compile(r"[^\W\d_][\w'’\-]*")


def _runs(text: str) -> list[list[tuple[str, int, int]]]:
    """Runs of capitalized words (a lower-case link word may sit inside one): [[(word, start, end)]], breaking at a stop word
    or anything between two words but one space."""
    runs, cur = [], []
    ws = list(WORD.finditer(text))
    prev_end = -1
    for i, m in enumerate(ws):
        w, end, poss = m.group(), m.end(), False
        if w.endswith(("'s", "’s")):                          # New York's Plaza Hotel: the place is New York
            w, end, poss = w[:-2], end - 2, True
        elif w.endswith(("'", "’")) and len(w) > 2:           # Paris' Four Seasons
            w, end, poss = w[:-1], end - 1, True
        cap = w[0].isupper()
        link = w.islower() and w in LINK
        joined = cur and m.start() - prev_end == 1 and text[prev_end] == " "
        if (cap and w not in STOP) or (link and joined):
            if cur and not joined:
                runs.append(cur)
                cur = []
            cur.append((w, m.start(), end))
            if poss:
                runs.append(cur)
                cur = []
        else:
            if cur:
                runs.append(cur)
            cur = []
        prev_end = m.end()
    if cur:
        runs.append(cur)
    out = []
    for r in runs:                                           # a run begins and ends on a capitalized word
        while r and r[0][0].islower():
            r = r[1:]
        while r and r[-1][0].islower():
            r = r[:-1]
        if r:
            out.append(r)
    return out


def _window(text: str, a: int, b: int, pad: int = 70) -> str:
    s, e = max(0, a - pad), min(len(text), b + pad)
    if s > 0:
        s = text.find(" ", s) + 1 or a
    if e < len(text):
        e = text.rfind(" ", a, e) if text.rfind(" ", b, e) < b else text.rfind(" ", b, e)
        e = e if e >= b else b
    return re.sub(r"\s+", " ", text[s:e]).strip()


def _prose(text: str) -> str:
    """The text without the lines of a table (a page's honours list, its infobox)."""
    return "\n".join(x for x in text.split("\n") if x.count("|") < 2)


def _texts(root, p: dict) -> list[tuple[str, str, str]]:
    """What the entry's own text holds: [(source id or "", title, text)]: its records' notes first, then each kept source it cites."""
    root = Path(root)
    out: list[tuple[str, str, str]] = []
    own_ids, urls, cited = set(), set(), set()
    try:
        recs = labels._records_kept(root)                      # read only: shared while no collection file changes
        for rid, _f, r in labels._own(p, recs):
            own_ids.add(rid)
            pr = r.get("properties") or {}
            for k in ("notes", "description", "summary"):
                for v in pr.get(k) or ():
                    if str(v).strip():
                        out.append(("", "Notes", _prose(str(v))))
            cited |= {str(s).split(":", 1)[-1] for s in pr.get("sources") or ()}
            urls |= {str(u) for u in pr.get("sourceUrl") or ()}
    except Exception:
        pass
    if not out:
        out = [("", "Notes", _prose(str(n))) for n in p.get("notes") or () if str(n).strip()]
    for c in p.get("citations") or ():
        urls |= {str(u) for u in c.get("urls") or ()}
    try:
        from hydra import citations as hcite
        cited |= {str(s).split(":", 1)[-1] for rid, s in hcite.load(root) if str(rid).split(":", 1)[-1] in own_ids}
    except Exception:
        pass
    try:
        from hydra_mcp import core, sources as msrc
        for r in core._source_entries(root):
            pr = r.get("properties") or {}
            sid = str(r["id"])
            if sid.split(":", 1)[-1] in cited or urls & {str(u) for u in pr.get("sourceUrl") or ()}:
                text = msrc.text_of(root, sid)
                if text:
                    text = _prose(text)
                    out.append((sid, str((pr.get("title") or pr.get("fileName") or [sid])[0]), text))
    except Exception:
        pass
    return out


def _stamp(wiki) -> tuple:
    root = Path(wiki.root)
    from hydra import gencache
    gen = gencache.generation(root)
    if gen is not None:                        # a live wiki: its generation, and the kept sources once per request (P2)
        src = lambda: gencache.files_stamp([root / layout.SOURCE_ENTRIES])
        return ("gen", gen, gencache.kept(root, "labgeo.sources", src, authored=src))
    s = []
    for f in (root / layout.UNIVERSE_PARSED / "pages.jsonl", root / layout.SOURCE_ENTRIES):
        try:
            s.append(f.stat().st_mtime_ns)
        except OSError:
            s.append(0)
    return tuple(s)


_CACHE: dict = {}


def _best(entries: list[dict], rank: dict) -> list[dict]:
    """One place per level: the one in the country this archive deals in most, then the largest town."""
    out = {}
    for lv in ("adm0", "adm1", "adm2", "adm3", "settlement", "site"):
        pool = [x for x in entries if x["level"] == lv]
        if pool:
            pool.sort(key=lambda x: (-x["pop"], rank.get(x["cc"], 99), x["key"]) if lv == "settlement" else (rank.get(x["cc"], 99), x["key"]))
            out[lv] = (pool[0], pool[1:])
    anchor = max((x for x, _ in out.values() if x["level"] == "settlement" and x["pop"] >= 50000), key=lambda x: x["pop"], default=None)         or next((x for lv in ("adm0", "adm1") for x, _ in [out.get(lv, (None, 0))] if x), None)
    keep = [{**x, "alt": len(n), "others": n[:6]} for x, n in out.values() if not anchor or x["level"] in ("site",) or x["cc"] == anchor["cc"]]
    return keep


PAGE_PART = ("body", "title", "members", "notes", "citations")       # what the leads read of the entry itself


def _context(wiki) -> dict:
    """What the leads read of the whole wiki: the countries it deals in, its own places with no register key, and the
    titles of its other entries. Small and JSON-shaped, so the place worker gets it with each job."""
    from hydra.geo import register
    arch: dict = {}
    for pg in wiki.pages.values():
        if pg["schema"] == "Place" and not any(k.get("ns") in ("iso3166", "geonames", "geoboundaries") for k in pg.get("keys") or ()):
            arch.setdefault(register.norm_name(pg["title"]), []).append(_entry(pg.get("h") or pg["body"], pg["title"], "site", "", 0))
    return {"scope": _scope(wiki), "arch": arch,
            "titled": sorted({register.norm_name(pg["title"]) for pg in wiki.pages.values() if pg["schema"] != "Place"})}


def _leads(wiki, p: dict, held: set[str]) -> tuple[list[dict], list[dict]]:
    """(sources, news): the register's places named in the entry's text, and phrases that hold one but are not one."""
    return _leads_in(Path(wiki.root), {k: p[k] for k in PAGE_PART if k in p}, held, _context(wiki))


def _leads_in(root: Path, p: dict, held: set[str], ctx: dict) -> tuple[list[dict], list[dict]]:
    """_leads from what it reads of the wiki (`_context`): in the page server, or in the place worker (geo/worker.py)."""
    from hydra.geo import register
    try:
        reg = register.store()
        adm0 = _adm0(reg)
    except register.RegisterError:
        return [], []
    scope = ctx["scope"]
    rank = {c: i for i, c in enumerate(scope)}
    idx = [adm0]
    ccs = [c for c in scope if c]
    for c in ccs:
        readers.pause()                                          # a reader's page first: each country's names cost up to a second
        try:
            idx.append(_fine(reg, c))
        except register.RegisterError:
            pass
    idx.append(ctx["arch"])                                     # the archive's own places with no register key

    def look(words: list[str]) -> list[dict]:
        n = register.norm_name(" ".join(words))
        return [e for d in idx for e in d.get(n, ())] if n else []

    found: dict[str, dict] = {}
    news: dict[str, dict] = {}
    own = {register.norm_name(w) for w in re.findall(r"\w+", p["title"])}
    titled = set(ctx["titled"])
    texts = _texts(root, p)
    plain = {w for _s, _t, text in texts for w in re.findall(r"\b[a-z][a-z'’\-]+\b", text)}     # words the text also uses in lower case
    for sid, stitle, text in texts:
        readers.pause()
        for run in _runs(text):
            ws = [w for w, _a, _b in run]
            if len(run) > 1 and (any(w in PERSON for w in ws) or any(w in TITLES for w in ws)):
                continue
            i, hits = 0, []
            while i < len(run):
                for n in range(min(4, len(run) - i), 0, -1):
                    seg = ws[i:i + n]
                    if seg[0].islower() or seg[-1].islower() or (n == 1 and (len(seg[0]) < 3 or seg[0].lower() in plain)):
                        continue
                    got = look(seg)
                    if got:
                        hits.append((i, n, got))
                        i += n
                        break
                else:
                    i += 1
                    continue
            whole = sum(n for _i, n, _g in hits) == len(run)
            for i, n, got in hits:
                nm = register.norm_name(" ".join(ws[i:i + n]))
                if n == 1 and nm in own:
                    continue
                if not whole and not (len(run) > 1 and i + n == len(run) and i >= 1 and len(hits) == 1):
                    continue                                       # a place inside some longer phrase is not a mention of it
                f = found.setdefault(nm, {"entries": got, "count": 0})
                f["count"] += 1
                if "quote" not in f or (sid and not f["src"]):          # a kept source's words beat a note's: a fact cites a source
                    a, b = run[i][1], run[i + n - 1][2]
                    f.update(quote=_window(text, a, b), src=sid, srcTitle=stitle)
            if len(hits) == 1 and not whole and hits[0][0] + hits[0][1] == len(run) and 2 <= len(run) <= 4 and hits[0][0] >= 1                     and not any(w.islower() for w in ws) and any(_big(x) for x in hits[0][2]):
                name = text[run[0][1]:run[-1][2]]
                before = text[max(0, run[0][1] - 14):run[0][1]]
                if not look(ws) and register.norm_name(name) not in titled and AT.search(before):
                    r = news.setdefault(name, {"name": name, "count": 0, "quote": _window(text, run[0][1], run[-1][2]),
                                               "src": sid, "srcTitle": stitle})
                    r["count"] += 1
    leads = []
    for nm, f in found.items():
        if f["count"] < 2 and f["src"]:
            continue
        levels = _best(f["entries"], rank)
        if not levels or all(x["key"] in held for x in levels) or not any(_big(x) for x in levels):
            continue
        leads.append({"name": levels[0]["name"], "count": f["count"], "quote": f["quote"], "src": f["src"], "srcTitle": f["srcTitle"],
                      "levels": [{"level": x["level"], "key": x["key"], "name": x["name"], "alt": x["alt"], "others": x["others"],
                                  **({"cc": x["cc"]} if x["cc"] else {})} for x in levels]})
    leads.sort(key=lambda x: (-x["count"], x["name"].casefold()))
    leads = leads[:MAX_LEADS]
    from hydra.wiki import labelling
    chain = lambda key, level: labelling._chain(reg, key)[0] if level != "site" else ""
    for n, lead in enumerate(leads):
        readers.pause()                                          # a chain may load a country's boundaries
        for lv in lead["levels"]:
            try:
                lv["chain"] = chain(lv["key"], lv["level"])
            except Exception:
                lv["chain"] = ""
            lv["others"] = [{"key": o["key"], "name": o["name"], "level": o["level"], "cc": o["cc"], "pop": o["pop"],
                             "chain": _try(chain, o["key"], o["level"]) if n < 12 else ""} for o in lv["others"]]
    return leads, sorted(news.values(), key=lambda x: (-x["count"], x["name"].casefold()))[:6]


def _big(x: dict) -> bool:
    """A place worth a lead from a name alone: a country, a region, a city, or one of the archive's own."""
    return x["level"] in ("adm0", "adm1", "site") or (x["level"] == "settlement" and x["pop"] >= 50000)


def _try(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return ""


# ---- links ---------------------------------------------------------------------------------------------------------

def _links(wiki, p: dict, model, conf: dict, held: set[str]) -> list[dict]:
    """Places other entries bring onto this one through geo.yaml `reach:` (an owned asset's place, a holding's country)."""
    from hydra import schema
    from hydra.geo import register
    if model is None:
        return []
    schema.ensure()
    edges = {s: d["edge"] for s, d in schema.SCHEMA.items() if d.get("edge")}
    seen: dict[str, dict] = {}
    try:
        reg = register.store()
    except register.RegisterError:
        reg = None
    for r in p.get("relations") or ():
        rule, o, e = conf["reach"].get(r.get("edge")), r.get("other"), edges.get(r.get("edge"))
        if not rule or not o or not e or o not in model.pages:
            continue
        if (e["source"] if r.get("side") == "source" else e["target"]) != rule["to"]:
            continue
        row = model.rows.get(o) or {}
        spots = []
        for x in row.get("primary") or ():
            spots.append(x["location"])
        if not spots:
            spots = [s["location"] for s in row.get("geolinks") or () if s.get("via") != "country" and s.get("location") in model.pages]
        via = model.title(o)
        for loc in spots[:2]:
            pg = model.pages.get(loc) or {}
            key = next((f"{k['ns']}:{k['key']}" for k in pg.get("keys") or () if k.get("ns") in ("iso3166", "geonames", "geoboundaries")), None)
            lv = _level_of(key) if key else ""
            if pg.get("schema") == "Place":
                key = key or pg.get("h") or loc
                lv = lv or "site"
            else:                                            # a building, an address: a point, as the register would not hold it
                c = (model.rows.get(loc) or {}).get("centroid")
                if not c:
                    continue
                key, lv = f"{round(c[1], 6)},{round(c[0], 6)}", "point"
            name = pg.get("title") or via
            _add(seen, key, name, lv, via, held)
        if not spots:
            for cc in row.get("countries") or ():
                hit = reg.entry(f"iso3166:{cc.upper()}") if reg else None
                if hit:
                    _add(seen, hit["key"], hit["name"], "adm0", via, held, cc)
    return sorted(seen.values(), key=lambda x: (-len(x["_via"]), x["name"].casefold()))[:30]


def _add(seen: dict, key: str, name: str, lv: str, via: str, held: set[str], cc: str = ""):
    if key in held:
        return
    d = seen.setdefault(key, {"name": name, "count": 0, "levels": [{"level": lv, "key": key, "name": name, "alt": 0,
                                                                 **({"cc": cc or _cc(key)} if cc or _cc(key) else {})}], "_via": []})
    if via not in d["_via"]:
        d["_via"].append(via)


_WORK: dict = {}


def leads(wiki, p: dict, held: set[str], wait: bool = False) -> tuple[list, list, bool]:
    """(sources, news, pending): the text is read once per entry and build (the first read loads the register's names, which
    takes seconds), on a thread; until it is done the answer is pending and the page asks again."""
    k = (str(wiki.root), p["body"])
    stamp = (_stamp(wiki), frozenset(held))
    hit = _CACHE.get(k)
    if hit and hit[0] == stamp:
        return *hit[1], False
    def work():
        try:
            _CACHE[k] = (stamp, _leads(wiki, p, held))
        finally:
            _WORK.pop(k, None)
    from hydra.geo import worker as gworker
    w = gworker.active()
    if w is not None:                          # the live wiki's place worker reads it, in its own process (P5)
        args = {"root": str(wiki.root), "page": {x: p[x] for x in PAGE_PART if x in p}, "held": sorted(held),
                "context": _context(wiki)}
        if wait:
            try:
                got = w.call("leads", args, timeout=600)
                _CACHE[k] = (stamp, (got[0], got[1]))
                return *_CACHE[k][1], False
            except Exception:                  # the worker could not: read here, as without one
                work()
                return *_CACHE[k][1], False

        def done(got, error):
            if error is None:
                _CACHE[k] = (stamp, (got[0], got[1]))
                _WORK.pop(k, None)
            else:                              # read here instead, as without a worker
                threading.Thread(target=lambda: (readers.background(), work()), daemon=True).start()
        with _LOCK:
            if k not in _WORK:
                _WORK[k] = "worker"
                w.submit("leads", args, done)
        return (hit[1][0], hit[1][1], True) if hit else ([], [], True)
    if wait:
        work()
        return *_CACHE[k][1], False
    with _LOCK:
        t = _WORK.get(k)
        if t is None:
            t = _WORK[k] = threading.Thread(target=lambda: (readers.background(), work()), daemon=True)     # steps aside for readers
            t.start()
    return (hit[1][0], hit[1][1], True) if hit else ([], [], True)


# ---- the one entry point -------------------------------------------------------------------------------------------

def _read(wiki, body: str, wait: bool = False) -> tuple:
    """(page, conf, model, defs, filled, sources, news, pending, held): the fields an entry takes, what it holds, and the leads."""
    from hydra.geo import conf as gconf, query
    p = wiki.pages.get(body)
    if not p:
        raise labels.LabelError("no such entry")
    conf = gconf.load(wiki.root)
    try:
        model = query.load_kept(wiki.root)          # read only here: shared while the build stands
    except query.GeoError:
        model = None
    defs = _defs(wiki, p, conf)
    filled = _filled(wiki, p, model, defs)
    held = {v["key"] for vs in filled.values() for v in vs if v.get("key")}
    sources, news, pending = leads(wiki, p, held, wait)
    return p, conf, model, defs, filled, sources, news, pending, held


def detected(wiki, body: str, wait: bool = False) -> dict:
    """Read-only, for Suggestions: {sources, catalog, pending}: the same places the Sources tab lists (each with its quote and
    the source it was found in) and the fields this entry's type takes. `wiki` needs `root`, `pages` and `title(body)`."""
    _p, _c, _m, defs, _f, sources, _n, pending, _h = _read(wiki, body, wait)
    return {"sources": sources, "catalog": defs, "pending": pending,
            "filled": {k: len(vs) for k, vs in _f.items()}}


def data(wiki, L, body: str, wait: bool = False) -> dict:
    p, conf, model, defs, filled, sources, news, pending, held = _read(wiki, body, wait)
    fields = [{**d, "values": filled[d["k"]]} for d in defs if filled.get(d["k"])]
    links = _links(wiki, p, model, conf, held)
    for x in links:
        x["via"] = ", ".join(x.pop("_via")[:3])
    return {"title": p["title"], "schema": p["schema"], "fields": fields, "catalog": defs,
            "sources": sources, "news": news, "links": links, "world": world(), **({"pending": True} if pending else {})}


def find(key: str | None, q: str | None, skip=0, level: str | None = None, limit: int = 40) -> dict:
    """GET /geo/find?key=&q=&skip=&level=: the register's places inside `key` (the countries without one) whose name or
    alternate name matches `q`, best first, `limit` at a time; {places: [{key, name, level, at?, population?, via?, in?, jump?}], more}.
    Local only: the names never leave this machine."""
    from hydra.geo import register
    try:
        got = register.store().search((q or "")[:80], key or None, limit, int(skip or 0), level or None)
    except (register.RegisterError, ValueError) as e:
        raise ValueError(str(e)) from None
    keep = ("key", "name", "level", "at", "population", "via", "in", "jump")
    return {"places": [{k: p[k] for k in keep if k in p} for p in got["places"]], "more": got["more"]}
