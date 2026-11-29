"""labels.py — labelling: attach what entries lack, as short `kind:value` tokens (design D9; the Labelling page, and
hydra-mcp's `label` tool, both run this).

    place:US-NY               a place in the local register, for the entry's fitting aspect (or `place:seat@US-NY`)
    place:seat@40.75,-73.97   a point (latitude, longitude); `place:jurisdiction@auto` takes the register's own
                              candidate for each entry's title
    place:country@iso3166:SA  a country as a Place, for the aspect `country` (`nationality@` forces that field): the
                              entry's country field, a fact
    place:"on=<position H>;role=posting"@<place>   where a post is held: a GeoLink on the Position, from the position, its
                              organization or a person (a judgement, no source)
    org:H-c0-q9rrpqq9rsqk     a parent organization (LegalEntity.parent); `org:Member@<ref>` a Membership with that role;
                              `org:employer@<ref>` an Employment
    post:Governor             the entry's title joins that rung of the rank ladder; `post:above@Governor` and
                              `post:below@Governor` put its rung above or below that one
    post:hold@<H>             the person holds that Position (an Occupancy, a fact); `post:2017..2020@<H>` with dates
    tag:diplomatic-mission    the entry carries that tag (`tag:no@id` it does not, `tag:clear@id` forget the decision);
                              `arch:` is the old word for `tag:` and reads the same
    own:"share=85;from=2021-10-07;via=<event H>"@<asset H>   the entry owns that asset or company (an Ownership);
                              `dir=by` makes the entry the asset, owned by the one named
    evt:"role=involved"@<event H>   the entry takes part in that Event (`involved` or `organizer`); `evt:"name=..;date=..;
                              place=.."@new` makes a new Event with the entry in it
    kin:mother@<H>            that person is the entry's mother (a Family record, the word from the entry's side:
                              father, mother, son, wife... any word of the archive's kinship rules)
    drop:rec@<record id>      remove a relationship record the entry is one end of; `drop:nationality@sa` one value;
                              `drop:evt@<event record id>` take the entry out of an Event
    country:SA                the entry's country (`country:nationality@SA`, `country:jurisdiction@SA`)

`modifier@value`: the modifier is optional and always precedes the value; a value with spaces is quoted.
A label that states a fact (`org`, `country`, a held post, `own`, `evt`, `kin`) needs a kept source: any source the
archive keeps, those the entry's own records cite listed first; a judgement (a place pick, a post's rank, a tag, a removal) is a decision and needs none.
Every claim written carries its Wikidata property code in `_meta.wd` (hydra/wdprops.py); a row whose field has none
says so in the preview (`nocode`).

    parse(text)                        -> [{kind, mod, value, raw}]
    plan(root, refs, tokens, source)   -> {ok, needs_source, sources, entries: [{body, title, rows: [{token, line, ok, error?}]}], errors}
    apply(root, refs, tokens, source)  -> {written: [str], ...}; refuses unless the whole plan is ok
"""
from __future__ import annotations

from hydra.text import a as article
import re
from pathlib import Path

import yaml

from hydra.shape import archetypes as A
from hydra.build import run as build, gencache
from hydra.schema import kinship, loader as schema, wdprops
from hydra.archive import layout, manifest, resources
from hydra.archive.history import store as history
from hydra.records import entities, ingest as hingest, scope as sc
from hydra.api import mint, recordcheck, records as rec_api
from hydra.api.records import amend_records
from hydra.sources.provenance import BASES, STATES  # noqa: F401  (moved to provenance; kept here)
from hydra.geo import aspects, bind, conf as gconf, draw as gdraw, fit, register
from hydra.geo.query import GeoError, load
from hydra.shape import rules
from hydra.sources.sourcetitle import clean, scrub  # a scraped title's icon and menu words are not shown
from hydra.universe import build as ubuild, layer, review

KINDS = {
    "place": {"label": "Place", "icon": "map-pin", "fact": False},
    "org": {"label": "Organization", "icon": "building-2", "fact": True},
    "own": {"label": "Holdings", "icon": "landmark", "fact": True},
    "evt": {"label": "Events", "icon": "calendar", "fact": True},
    "kin": {"label": "Family", "icon": "users", "fact": True},
    "post": {"label": "Post", "icon": "network", "fact": False},
    "country": {"label": "Country", "icon": "globe", "fact": True},
    "tag": {"label": "Tag", "icon": "layout-grid", "fact": False},
    "drop": {"label": "Remove", "icon": "x", "fact": False},
    "draw": {"label": "Drawn place", "icon": "map-pin", "fact": False},
}
COUNTRY_PROPS = ("country", "nationality", "jurisdiction", "citizenship", "birthCountry", "mainCountry")
PLACE_COUNTRY = ("country", "nationality")                  # the place aspects that are an entry's country field
TOKEN = re.compile(r'([a-z]+):((?:"[^"]*"|[^\s"])+)')
COLLECTION = "labelling"                       # the stem of the collections the Membership records a label writes go to
WHO = "labelling"


class LabelError(ValueError):
    pass


# ---- the grammar ---------------------------------------------------------------------------------------------

def _split_mod(value: str) -> tuple[str, str]:
    """`modifier@value`: the modifier is the part before the first `@`, when it has no space or quote."""
    if value.startswith('"'):
        end = value.find('"', 1)
        if end > 0 and value[end + 1:end + 2] == "@" and value[end + 2:]:          # "a modifier with spaces"@value
            return value[1:end], value[end + 2:]
        return "", value
    mod, at, rest = value.partition("@")
    return (mod, rest) if at and mod and rest else ("", value)


def parse(text: str) -> list[dict]:
    """Tokens from a command line: `place:US-NY arch:diplomatic-mission`. A value with spaces is quoted."""
    text = (text or "").strip()
    out, at = [], 0
    for m in TOKEN.finditer(text):
        gap = text[at:m.start()].strip()
        if gap:
            raise LabelError(f"not a token: {gap.split()[0]!r}; a token is kind:value")
        at = m.end()
        kind = "tag" if m.group(1) == "arch" else m.group(1)          # `arch:` is the old word for `tag:`
        if kind not in KINDS:
            raise LabelError(f"unknown kind {kind!r}; the kinds are {', '.join(KINDS)}")
        if m.group(2).startswith("@") or m.group(2).endswith("@"):
            raise LabelError(f"{kind}: a modifier goes before the @ and a value after it")
        mod, value = _split_mod(m.group(2))
        value = value.strip('"')
        if not value:
            raise LabelError(f"{kind}: needs a value")
        out.append({"kind": kind, "mod": mod.strip('"'), "value": value, "raw": m.group(0)})
    if text[at:].strip():
        raise LabelError(f"not a token: {text[at:].split()[0]!r}; a token is kind:value")
    return _dedupe(out)


ONE_VALUE = ("born", "died", "buried", "seat", "event", "country", "nationality")       # a place aspect that holds one place


def _dedupe(toks: list[dict]) -> list[dict]:
    """The same token twice stays once (the later), and a new place for a one-value aspect replaces the earlier one."""
    out: list[dict] = []
    for t in toks:
        out = [x for x in out if not (x["kind"] == t["kind"] and x["mod"] == t["mod"]
                                      and (x["value"] == t["value"] or (t["kind"] == "place" and (t["mod"] in ONE_VALUE or is_place_on(t["mod"])))))]
        out.append(t)
    return out


DATES = re.compile(r"(\d{4}(?:-\d\d){0,2})?(?:\.\.(\d{4}(?:-\d\d){0,2})?)?")


def hold_dates(mod: str) -> tuple[bool, str, str]:
    """(is it a hold, start, end) for a post token's modifier: `hold`, `2017..2020`, `2017..`, `..2020`, `2017`."""
    if mod == "hold":
        return True, "", ""
    m = DATES.fullmatch(mod) if mod else None
    return (True, m.group(1) or "", m.group(2) or "") if m else (False, "", "")


def is_holder(mod: str) -> bool:
    """Is a post token's modifier the body-side form `holder=<person H>;from=..;to=..`?"""
    return (mod or "").startswith("holder=")


def holder_spec(mod: str) -> dict:
    """`holder=<person>;from=2017;to=2020` -> {holder, start, end}: the person who holds the position the token names."""
    got = {}
    for part in mod.split(";"):
        k, _, v = part.partition("=")
        got[k.strip()] = v.strip()
    if set(got) - {"holder", "from", "to"} or not got.get("holder"):
        raise LabelError("a holder says holder=<person> and may add from, to")
    for k in ("from", "to"):
        if got.get(k) and not re.fullmatch(r"\d{4}(-\d\d){0,2}", got[k]):
            raise LabelError(f"{k}: a year or a date (2016, 2016-05)")
    return {"holder": got["holder"], "start": got.get("from", ""), "end": got.get("to", "")}


def is_fact(t: dict) -> bool:
    """Does this token state a fact (a kept source it cites is needed), or is it a judgement?"""
    k = t["kind"]
    if k in ("org", "country", "own", "evt", "kin"):
        return True
    return (k == "place" and t["mod"] in PLACE_COUNTRY) or (k == "post" and (hold_dates(t["mod"])[0] or is_holder(t["mod"])))


def quote(v: str) -> str:
    return f'"{v}"' if re.search(r"\s", v) else v


def render(tok: dict) -> str:
    """A token as one command-line piece, quoted when it needs it."""
    return f"{tok['kind']}:" + (f"{quote(tok['mod'])}@" if tok.get("mod") else "") + quote(tok["value"])


# ---- the entries ---------------------------------------------------------------------------------------------

def _pages(root) -> dict[str, dict]:
    """The pages in scope, current (`entities.catalog`), each a copy with its long title scrubbed."""
    return {b: {**p, "title": scrub(p["title"]) if isinstance(p.get("title"), str) and len(p["title"]) > 30 else p.get("title")}
            for b, p in entities.catalog(root).listed.items()}


def _resolve(root, refs, pages: dict) -> list[dict]:
    """Entries by H, body, key, record id or title; each must name exactly one."""
    names, _ = sc._resolver(list(pages.values()))
    out, seen = [], set()
    for ref in refs or ():
        hit = sorted(names(str(ref)))
        if not hit:
            raise LabelError(f"no entry is {ref!r} (an H, a key, a record id or a title)")
        if len(hit) > 1:
            raise LabelError(f"{ref!r} names {len(hit)} entries: give the H of one")
        if hit[0] not in seen:
            seen.add(hit[0])
            out.append(pages[hit[0]])
    if not out:
        raise LabelError("pick at least one entry")
    return out


def _records(root) -> dict[str, tuple[Path, dict]]:
    """{record id: (collection file, record)} for the archive's own collections."""
    out = {}
    for f in resources.record_files(root)[0]:
        try:
            recs = hingest.raw_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for r in recs:
            if isinstance(r, dict) and r.get("id"):
                out[str(r["id"])] = (f, r)
    return out


_RECS: dict = {}                                     # root -> (the record files' stamps, _records): for readers only


def _records_kept(root) -> dict[str, tuple[Path, dict]]:
    """_records(root), shared while no collection file changes (size and time): the caller must not change it. The
    files are collections a person may edit, so even under a live wiki they are compared again on each request
    (gencache), never per call."""

    def stamp():
        files = resources.record_files(root)[0]
        return tuple(zip(map(str, files), gencache.files_stamp(files)))
    return gencache.kept(root, "labels.records", lambda: _records(root), authored=stamp)


def _titles(root) -> dict[str, str]:
    """{source id: its title}, from the archive's source entries."""
    out = {}
    for f in resources.record_files(root)[1]:
        try:
            recs = hingest.raw_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for r in recs:
            t = (r.get("properties") or {}).get("title") if isinstance(r, dict) else None
            if t and r.get("id"):
                out[str(r["id"])] = str(t[0])
    return out


def _source_facts(root) -> dict[str, dict]:
    """{source id: {publisher, date}} from the source entries, for the source picker's rows."""
    out = {}
    for f in resources.record_files(root)[1]:
        try:
            recs = hingest.raw_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for r in recs:
            if isinstance(r, dict) and r.get("id"):
                pr = r.get("properties") or {}
                one = lambda k: str((pr.get(k) or [""])[0] or "")
                out[str(r["id"])] = {"publisher": one("publisher") or one("author"), "date": one("publishedAt") or one("date")}
    return out


def _own(page: dict, recs: dict) -> list[tuple[str, Path, dict]]:
    """The entry's own records in this archive: [(id, file, record)], first member first."""
    got = []
    for m in page.get("members") or ():
        if not m.startswith("self/"):
            continue
        rid = m.split("/", 1)[1].split(":", 1)[-1]
        if rid in recs:
            got.append((rid, *recs[rid]))
    return got


def sources_of(root, pages: list[dict]) -> list[dict]:
    """Every kept source of the archive: [{id, title, cited_by: [bodies]}], those the entries' own records cite first
    (the most cited first), then the rest by title."""
    recs = _records(root)
    titles = _titles(root)
    by: dict[str, list[str]] = {s: [] for s in titles}
    for p in pages:
        for _rid, _f, r in _own(p, recs):
            for s in (r.get("properties") or {}).get("sources") or ():
                if str(s) in titles and p["body"] not in by[str(s)]:        # a cited id with no source entry cannot be cited again
                    by[str(s)].append(p["body"])
    facts = _source_facts(root)
    return sorted(({"id": s, "title": clean(titles[s]) or facts.get(s, {}).get("publisher") or titles[s], "cited_by": b, **facts.get(s, {})} for s, b in by.items()),
                  key=lambda x: (not x["cited_by"], -len(x["cited_by"]), x["title"].casefold(), x["id"]))


# ---- planning ------------------------------------------------------------------------------------------------

def plan(root, refs, tokens, source: str | None = None, shapes: dict | None = None) -> dict:
    """What each token would do to each entry, and whether all of it could be written. Writes nothing."""
    root = Path(root)
    toks = tokens if isinstance(tokens, list) else parse(str(tokens))
    if not toks:
        raise LabelError("say what to label: kind:value")
    pages = _pages(root)
    rows = _resolve(root, refs, pages)
    ctx = _Ctx(root, pages, rows, source, shapes)
    if source and source not in BASES and source not in _titles(root):
        raise LabelError(f"no source {source!r} in the archive (the list shows the kept sources)")
    entries = {p["body"]: {"body": p["body"], "h": p.get("h") or p["body"], "title": p["title"], "schema": p["schema"],
                           "rows": []} for p in rows}
    errors, needs = [], False
    for t in toks:
        fact = is_fact(t)
        needs = needs or fact
        try:
            got = HANDLERS[t["kind"]](ctx, t)
        except LabelError as e:
            errors.append(f"{render(t)}: {e}")
            got = {p["body"]: {"ok": False, "error": str(e)} for p in rows}
        for p in rows:
            r = got.get(p["body"]) or {"ok": False, "error": "nothing to do"}
            if fact and r.get("ok") and not source:
                r = {"ok": False, "error": "needs a kept source"}
            entries[p["body"]]["rows"].append({"token": render(t), "kind": t["kind"], **r})
    ok = all(r["ok"] for e in entries.values() for r in e["rows"]) and not errors
    return {"ok": ok, "needs_source": needs, "source": source, "sources": sources_of(root, rows) if needs else [],
            "entries": list(entries.values()), "errors": errors, "tokens": [render(t) for t in toks]}


def _cited(props: dict, ctx) -> list:
    """A record's `sources` after a write: the kept source added, or unchanged when the fact rests on a basis (V3)."""
    have = list(props.get("sources") or [])
    return list(dict.fromkeys([*have, ctx.source])) if ctx.source else have


def _save(ctx, recs: list[dict], name: str) -> dict:
    """`hydra.api.records.ingest` citing the kept source; with a basis instead ("sourceless", "assumed"), the records are checked the
    same way and written citing nothing, into a collection named for the basis."""
    if not ctx.basis:
        return rec_api.ingest(ctx.root, recs, {"id": ctx.source}, name)
    import json as _json
    report = rec_api.check_records(ctx.root, recs)
    if not report["ok"]:
        return {"saved": False, "errors": report["errors"]}
    name = name.replace(COLLECTION, f"{COLLECTION}-{ctx.basis}", 1)
    cfile = Path(ctx.root) / layout.COLLECTIONS_DIR / f"{name}.json"
    n = 1
    while cfile.exists():
        n += 1
        cfile = cfile.with_name(f"{name}-{n}.json")
    cfile.parent.mkdir(parents=True, exist_ok=True)
    rec_api._publish_pinned(ctx.root, report["records"])
    cfile.write_text(_json.dumps(recordcheck.storable(report["records"]), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    manifest.pin_prefix(ctx.root, cfile.stem)
    build.build_archive(ctx.root)
    if layer.is_universe(ctx.root):
        ubuild.build(ctx.root)
    return {"saved": True, "collection": cfile.stem}


class _Ctx:
    def __init__(self, root, pages, rows, source, shapes=None):
        self.basis = BASES.get(source) and source.lstrip("~")      # V3: "sourceless" / "assumed", or None
        self.root, self.pages, self.rows, self.source = root, pages, rows, None if self.basis else source
        self.shapes = shapes or {}
        self.recs = _records(root)
        self._geo = None

    def geo(self):
        if self._geo is None:
            self._geo = load(self.root)
        return self._geo


def _title(ctx, body: str) -> str:
    return (ctx.pages.get(body) or {}).get("title", body)


def _entry(ctx: _Ctx, ref: str) -> dict:
    names, _ = sc._resolver(list(ctx.pages.values()))
    hit = sorted(names(ref))
    if not hit:
        raise LabelError(f"no entry is {ref!r}")
    if len(hit) > 1:
        raise LabelError(f"{ref!r} names {len(hit)} entries: give the H of one")
    return ctx.pages[hit[0]]


# ---- place ---------------------------------------------------------------------------------------------------

def _place_item(ctx: _Ctx, page: dict, t: dict) -> dict:
    """One `site` item for one entry: its aspect (the modifier, else the first empty one that fits the place)."""
    value, role = t["value"], t["mod"]
    known = gconf.load(ctx.root)["roles"]
    if role and role not in known:
        raise LabelError(f"no aspect {role!r}; they are {', '.join(r for r in known if r != 'label')}")
    reg_key, point, level, place_ref = None, None, "", None
    if value == "auto":
        if not role:
            raise LabelError("auto needs an aspect: place:jurisdiction@auto")
        asp = next((a for a in aspects.aspects(ctx.root, page["body"], ctx.geo())["aspects"] if a["role"] == role), None)
        if not asp:
            raise LabelError(f"{page['title']} has no {role} aspect")
        cands = asp.get("candidates") or []
        if asp["fills"] and not cands:
            raise LabelError(f"its {role} is already set")
        if not cands:
            raise LabelError("the register offers nothing for the title")
        if len(cands) > 1:                                  # several fit the title: the context decides, or nobody does
            reg = register.store()
            ranked = fit.rank([{**c, **fit.chain_parts(reg, c)} for c in cands],
                              fit.signals_for(ctx.root, {"text": page["title"]}, entity_row=ctx.geo().rows.get(page["body"])))
            if ranked["pick"] is None:
                raise LabelError(f"{len(cands)} places fit {page['title']!r} and nothing around it says which: give a key such as iso3166:US-NY")
            cands = [ranked["pick"]]
        reg_key, level = cands[0]["key"], cands[0].get("level", "")
    elif re.fullmatch(r"-?\d+(\.\d+)?,\s*-?\d+(\.\d+)?", value):
        lat, lon = (float(x) for x in value.split(","))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise LabelError("a point is latitude,longitude")
        point = [round(lon, 6), round(lat, 6)]
    elif re.fullmatch(r"[A-Za-z]{2}(-[A-Za-z0-9]{1,3})?", value):
        reg_key = "iso3166:" + value.upper()
    elif ":" in value:
        reg_key = value
    elif value.startswith("H-"):                           # a place the archive already holds
        pool = list(entities.catalog(ctx.root).pages.values())
        names, _ = sc._resolver(pool)
        hit = sorted(names(value))
        if len(hit) != 1:
            raise LabelError(f"no place is {value!r}" if not hit else f"{value!r} names {len(hit)} places: give the H of one")
        own = next(p for p in pool if p["body"] == hit[0])
        if own["schema"] != "Place":
            raise LabelError(f"{own['title']} is not a place")
        place_ref = own["body"]
    else:
        try:
            hits = register.store().match(value, None, None)
        except register.RegisterError as e:
            raise LabelError(str(e)) from None
        top = [h for h in hits if h.get("score", 0) >= 1.0] or hits[:1]
        if len(top) != 1:
            raise LabelError(f"{value!r} fits {len(hits)} places: give a key such as iso3166:US-NY")
        reg_key = top[0]["key"]
    if reg_key and not point:
        try:
            hit = register.store().entry(reg_key)
        except register.RegisterError as e:
            raise LabelError(str(e)) from None
        if not hit:
            raise LabelError(f"the register holds no {reg_key}")
        level = hit.get("level", "")
    if not role:
        conf = gconf.load(ctx.root)
        roles = aspects.roles_for(conf, page["schema"])
        prefer = "jurisdiction" if level in ("adm0", "adm1", "adm2") else "seat"
        row = ctx.geo().rows.get(page["body"]) or {}
        have = {s["role"] for s in row.get("geolinks") or ()}
        role = next((r for r in (prefer, *roles) if r in roles and r not in have), None) \
            or (prefer if prefer in roles else (roles[0] if roles else ""))
        if not role:
            raise LabelError("this type has no place aspect")
    loc = {"place": place_ref} if place_ref else {"register": reg_key} if reg_key else {"point": point, "precision": "approximate"}
    code = wdprops.code(role, "GeoLink", ctx.root)
    return {"entity": page["body"], "location": loc, "role": role, **({"wd": code} if code else {})}


POST_ROLES = ("posting", "office")                          # the geo.yaml aspects that say where a post is held


def is_place_on(mod: str) -> bool:
    """Is a place token's modifier the position form `on=<position H>;role=posting`?"""
    return (mod or "").startswith("on=")


def _place_on(ctx: _Ctx, t: dict) -> dict:
    """`place:"on=<position H>;role=posting"@<place>`: where a post is held, a GeoLink on the Position. It may be staged from
    the position, its organization or a person who holds it (the Post tab's own entry)."""
    got = _kv(t["mod"], {"on", "role"}, "place")
    role = got.get("role") or "posting"
    if role not in POST_ROLES or role not in gconf.load(ctx.root)["roles"]:
        raise LabelError(f"a post's place is one of {', '.join(r for r in POST_ROLES if r in gconf.load(ctx.root)['roles'])}")
    target = _entry(ctx, got.get("on", ""))
    if not schema.is_a(target["schema"], "Position"):
        raise LabelError(f"{target['title']} is not a position")
    org = _org_of_position(ctx, target)
    out, rows = {}, []
    for p in ctx.rows:
        if p["body"] in {target["body"], org} or schema.is_a(p["schema"], "Person"):
            rows.append(p)
        else:
            out[p["body"]] = {"ok": False, "error": f"{p['title']} is not {target['title']}, its organization or a person"}
    if not rows:
        return out
    item = _place_item(ctx, target, {"value": t["value"], "mod": role})
    try:
        planned = bind.plan_site(ctx.root, [item])
    except GeoError as e:
        raise LabelError(str(e)) from None
    if planned["errors"]:
        return {**out, **{p["body"]: {"ok": False, "error": planned["errors"][0]["error"]} for p in rows}}
    row = planned["geolinks"][0]
    where = row["location"].get("title") if isinstance(row.get("location"), dict) else None
    text = f"{target['title']}: {_role_label(ctx.root, role)}: " + _chain_text(row, where or item["location"].get("register", ""))
    return {**out, **{p["body"]: {"ok": True, "line": text, "item": item, **({"wd": item["wd"]} if item.get("wd") else {"nocode": True})} for p in rows}}


def _do_place_on(ctx: _Ctx, t: dict, got: dict) -> str:
    item = next(v["item"] for v in got.values() if v.get("ok"))
    entities.keep(ctx.root, item["entity"], by=WHO)
    bind.site(ctx.root, [item], confirm=True, who=WHO)
    return f"{render(t)}: 1 place"


def _place(ctx: _Ctx, t: dict) -> dict:
    if is_place_on(t["mod"]):
        return _place_on(ctx, t)
    if t["mod"] in PLACE_COUNTRY:                           # a country as a Place picked with the aspect `country`
        return _country(ctx, t)
    out, items, owner = {}, [], []
    for p in ctx.rows:
        try:
            items.append(_place_item(ctx, p, t))
            owner.append(p)
        except (LabelError, GeoError) as e:
            out[p["body"]] = {"ok": False, "error": str(e)}
    if not items:
        return out
    try:
        planned = bind.plan_site(ctx.root, items)
    except GeoError as e:
        raise LabelError(str(e)) from None
    bad = {x["item"]: x["error"] for x in planned["errors"]}
    for i, (p, it) in enumerate(zip(owner, items)):
        if i in bad:
            out[p["body"]] = {"ok": False, "error": bad[i]}
            continue
        row = planned["geolinks"][i]
        label = (_role_label(ctx.root, it["role"]))
        where = row["location"].get("title") if isinstance(row.get("location"), dict) else None
        pt = (row.get("feature") or {}).get("centroid")
        text = f"{label}: " + (f"a point at {pt[1]:.4f}, {pt[0]:.4f}" if pt and "point" in it["location"]
                               else _chain_text(row, where or it["location"].get("register", "")))
        out[p["body"]] = {"ok": True, "line": text, "item": it, **({"wd": it["wd"]} if it.get("wd") else {"nocode": True})}
    return out


def _chain_text(row: dict, name: str) -> str:
    """`Jeddah · Makkah Province · Saudi Arabia`: the place and what holds it, from the register."""
    key = (row.get("register") or {}).get("key")
    if not key:
        return name
    try:
        hit = register.store().entry(key)
        return " · ".join(c["name"] for c in reversed(aspects._chain(register.store(), hit))) if hit else name
    except Exception:
        return name


def _role_label(root, role: str) -> str:
    return (gconf.load(root)["roles"].get(role) or {}).get("label") or role.title()


def _do_place(ctx: _Ctx, t: dict, got: dict) -> str:
    if is_place_on(t["mod"]):
        return _do_place_on(ctx, t, got)
    if t["mod"] in PLACE_COUNTRY:
        return _do_country(ctx, t, got)
    items = [got[p["body"]]["item"] for p in ctx.rows]
    for p in ctx.rows:
        entities.keep(ctx.root, p["body"], by=WHO)               # a chosen place is kept under the entry's body (geo-H)
    bind.site(ctx.root, items, confirm=True, who=WHO)
    return f"{render(t)}: {len(items)} place(s)"


# ---- tag (the archetype decisions) --------------------------------------------------------------------------------------------

def _tag(ctx: _Ctx, t: dict) -> dict:
    choice = {"": "yes", "yes": "yes", "no": "no", "clear": "clear"}.get(t["mod"])
    if choice is None:
        raise LabelError("a tag takes yes, no or clear: tag:no@id")
    try:
        defs = A.definitions(ctx.root)
    except A.ArchetypeError as e:
        raise LabelError(str(e)) from None
    if t["value"] not in defs:
        raise LabelError(f"no tag {t['value']!r}; they are {', '.join(sorted(defs))}")
    d = defs[t["value"]]
    said = A.decisions(ctx.root)
    out = {}
    for p in ctx.rows:
        now = (said.get(p["body"]) or {}).get(t["value"])
        verb = {"yes": "is one", "no": "is not one", "clear": "decision forgotten"}[choice]
        out[p["body"]] = {"ok": True, "line": f"{d['label']}: {verb}"
                          + (f", was {now}" if now and now != choice else ", already decided" if now else "")}
    return out


def _do_tag(ctx: _Ctx, t: dict, got: dict) -> str:
    choice = {"": "yes", "yes": "yes", "no": "no", "clear": "clear"}[t["mod"]]
    for p in ctx.rows:
        A.decide(ctx.root, p["body"], t["value"], choice)
    return f"{render(t)}: {len(ctx.rows)} decision(s)"


# ---- post ----------------------------------------------------------------------------------------------------

def _ladder(root) -> tuple[dict, str]:
    """(the positions mapping of positions.yaml, its leading comment lines)."""
    f = Path(root) / layout.POSITIONS
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    head = "".join(line for line in text.splitlines(keepends=True) if line.startswith("#") or not line.strip())
    head = head.rstrip("\n") + "\n" if head.strip() else ""
    doc = yaml.safe_load(text) or {} if text.strip() else {}
    if not isinstance(doc, dict):
        raise LabelError(f"{layout.POSITIONS} is not a mapping")
    pos = doc.get("positions") if isinstance(doc.get("positions"), dict) else None
    if pos is None:
        pos = {k: v for k, v in doc.items() if isinstance(v, dict) or v is None}
    return {k: dict(v or {}) for k, v in pos.items()}, head


def _canon(root, title: str, pos: dict) -> str | None:
    generic = {}
    f = Path(root) / layout.DEFAULT_POSITIONS
    if f.is_file():
        generic = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    try:
        compiled = rules.compile_rules(generic or None, {"positions": pos} if pos else None)
    except Exception:
        return None
    return rules.canonical(title, compiled["positions"])


def _post_edit(ctx: _Ctx, t: dict) -> tuple[dict, list[str]]:
    """The ladder after this token, and a line for each entry."""
    pos, _head = _ladder(ctx.root)
    mod, anchor_ref = t["mod"], t["value"]
    lines = {}
    if mod not in ("", "above", "below"):
        raise LabelError("a post takes above@ or below@ before its rung, or hold@ / dates before a position")

    if not mod:
        name = anchor_ref
        slot = pos.setdefault(name, {})
        for p in ctx.rows:
            titles = list(slot.get("titles") or [])
            if _canon(ctx.root, p["title"], pos) != name and p["title"] not in titles:
                titles.append(p["title"])
            slot["titles"] = titles
            lines[p["body"]] = f"Joins the {name} rung"
        return pos, lines
    anchor = anchor_ref if anchor_ref in pos else None
    if not anchor:
        try:
            anchor = _canon(ctx.root, _entry(ctx, anchor_ref)["title"], pos)
        except LabelError:
            anchor = _canon(ctx.root, anchor_ref, pos)
    if not anchor:
        raise LabelError(f"{anchor_ref!r} is not a rung of the ladder, nor an entry that sits on one")
    for p in ctx.rows:
        own = _canon(ctx.root, p["title"], pos)
        if own == anchor:
            lines[p["body"]] = {"error": f"already the {anchor} rung"}
            continue
        name = own or p["title"]
        slot = pos.setdefault(name, {})
        if not own:
            slot["titles"] = list(dict.fromkeys([*(slot.get("titles") or []), p["title"]]))
        slot.setdefault({"above": "above", "below": "below"}[mod], [])
        slot[mod] = list(dict.fromkeys([*(slot.get(mod) or []), anchor]))
        lines[p["body"]] = f"Sits {mod} {anchor}" + ("" if own else f" as a new rung, {name}")
    return pos, lines


def _hold_record(ctx: _Ctx, page: dict, target: dict, mod: str) -> dict:
    mine, theirs = _own(page, ctx.recs), _own(target, ctx.recs)
    if not mine:
        raise LabelError("this entry has no record of its own in this archive")
    if not theirs:
        raise LabelError(f"{target['title']} has no record of its own in this archive")
    _is, start, end = hold_dates(mod)
    props = {"holder": [mine[0][0]], "post": [theirs[0][0]], **({"startDate": [start]} if start else {}),
             **({"endDate": [end]} if end else {})}
    rec = {"schema": "Occupancy", "properties": props}
    wdprops.stamp(rec, "post", "Occupancy", ctx.root)
    return rec


def _hold(ctx: _Ctx, t: dict) -> dict:
    target = _entry(ctx, t["value"])
    if not schema.is_a(target["schema"], "Position"):
        raise LabelError(f"{target['title']} is not a position")
    held = set()
    for _rid, (_f, r) in ctx.recs.items():
        if r.get("schema") == "Occupancy":
            pr = r.get("properties") or {}
            held |= {(h, po) for h in pr.get("holder") or () for po in pr.get("post") or ()}
    out, recs, who = {}, [], []
    for p in ctx.rows:
        if not schema.is_a(p["schema"], "Person"):
            out[p["body"]] = {"ok": False, "error": "only a person holds a post"}
            continue
        try:
            rec = _hold_record(ctx, p, target, t["mod"])
        except LabelError as e:
            out[p["body"]] = {"ok": False, "error": str(e)}
            continue
        if (rec["properties"]["holder"][0], rec["properties"]["post"][0]) in held and "startDate" not in rec["properties"]:
            out[p["body"]] = {"ok": False, "error": f"already holds {target['title']}: give dates for another term"}
            continue
        recs.append(rec)
        who.append(p)
    if recs:
        report = rec_api.check_records(ctx.root, recs, source={"id": ctx.source} if ctx.source else None)
        for p, rec in zip(who, recs):
            pr = rec["properties"]
            span = " ".join(x for x in (pr.get("startDate", [""])[0], "to" if pr.get("endDate") else "", pr.get("endDate", [""])[0]) if x)
            out[p["body"]] = {"ok": True, "line": f"Holds {target['title']}" + (f", {span}" if span else ""),
                              **_wd(ctx, "post", "Occupancy")} if report["ok"] \
                else {"ok": False, "error": "; ".join(report["errors"])[:200]}
    return out


def _org_of_position(ctx: _Ctx, pos: dict) -> str | None:
    """The body of the organization a position belongs to (its own records' `organization`)."""
    to = _resolver(ctx)
    for _rid, _f, r in _own(pos, ctx.recs):
        for v in (r.get("properties") or {}).get("organization") or ():
            if to(v):
                return to(v)
    return None


def _holder_mod(spec: dict) -> str:
    return f"{spec['start']}..{spec['end']}" if spec["start"] or spec["end"] else "hold"


def _hold_by(ctx: _Ctx, t: dict) -> dict:
    """`post:"holder=<person>;from=..;to=.."@<position>` on an organization (or on the position): that person holds it."""
    spec = holder_spec(t["mod"])
    target = _entry(ctx, t["value"])
    if not schema.is_a(target["schema"], "Position"):
        raise LabelError(f"{target['title']} is not a position")
    who = _entry(ctx, spec["holder"])
    if not schema.is_a(who["schema"], "Person"):
        raise LabelError(f"{who['title']} is not a person: only a person holds a post")
    org = _org_of_position(ctx, target)
    held = {(h, po) for _rid, (_f, r) in ctx.recs.items() if r.get("schema") == "Occupancy"
            for h in (r.get("properties") or {}).get("holder") or () for po in (r.get("properties") or {}).get("post") or ()}
    out, rows = {}, []
    for p in ctx.rows:
        if p["body"] != target["body"] and p["body"] != org:
            out[p["body"]] = {"ok": False, "error": f"{p['title']} is neither {target['title']} nor its organization"}
        else:
            rows.append(p)
    if not rows:
        return out
    try:
        rec = _hold_record(ctx, who, target, _holder_mod(spec))
    except LabelError as e:
        return {**out, **{p["body"]: {"ok": False, "error": str(e)} for p in rows}}
    if (rec["properties"]["holder"][0], rec["properties"]["post"][0]) in held and "startDate" not in rec["properties"]:
        err = f"{who['title']} already holds {target['title']}: give dates for another term"
        return {**out, **{p["body"]: {"ok": False, "error": err} for p in rows}}
    report = rec_api.check_records(ctx.root, [rec], source={"id": ctx.source} if ctx.source else None)
    span = " ".join(x for x in (spec["start"], "to" if spec["end"] else "", spec["end"]) if x)
    for p in rows:
        out[p["body"]] = {"ok": True, "line": f"{who['title']} holds {target['title']}" + (f", {span}" if span else ""), **_wd(ctx, "post", "Occupancy")}             if report["ok"] else {"ok": False, "error": "; ".join(report["errors"])[:200]}
    return out


def _do_hold_by(ctx: _Ctx, t: dict) -> str:
    spec = holder_spec(t["mod"])
    target, who = _entry(ctx, t["value"]), _entry(ctx, spec["holder"])
    for p in [who, target]:
        review.publish_one(ctx.root, p["body"], by=WHO)
    rec = _hold_record(ctx, who, target, _holder_mod(spec))
    from datetime import datetime, timezone
    name = f"{COLLECTION}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    out = _save(ctx, [rec], name)
    if not out.get("saved"):
        raise LabelError("; ".join(out.get("errors") or ["not saved"]))
    return f"{render(t)}: {who['title']} holds {target['title']}"


def _do_hold(ctx: _Ctx, t: dict, got: dict) -> str:
    target = _entry(ctx, t["value"])
    for p in [*ctx.rows, target]:
        review.publish_one(ctx.root, p["body"], by=WHO)
    recs = [_hold_record(ctx, p, target, t["mod"]) for p in ctx.rows]
    from datetime import datetime, timezone
    name = f"{COLLECTION}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    out = _save(ctx, recs, name)
    if not out.get("saved"):
        raise LabelError("; ".join(out.get("errors") or ["not saved"]))
    return f"{render(t)}: {len(recs)} post(s) held"


def _post(ctx: _Ctx, t: dict) -> dict:
    if is_holder(t["mod"]):
        return _hold_by(ctx, t)
    if hold_dates(t["mod"])[0]:
        return _hold(ctx, t)
    out = {p["body"]: {"ok": False, "error": "only a position takes a post"} for p in ctx.rows
           if not schema.is_a(p["schema"], "Position")}
    if out:                                                 # a company or a person is never written into the rank ladder
        keep = ctx.rows
        ctx.rows = [p for p in keep if p["body"] not in out]
        try:
            if ctx.rows:
                out.update({b: v for b, v in _post(ctx, t).items()})
        finally:
            ctx.rows = keep
        return out
    pos, lines = _post_edit(ctx, t)
    try:
        compiled = rules.compile_rules(None, {"positions": pos})
    except Exception as e:
        raise LabelError(str(e)) from None
    cyc = [i for i in compiled["issues"] if "cycle" in i]
    for p in ctx.rows:
        v = lines[p["body"]]
        if isinstance(v, dict):
            out[p["body"]] = {"ok": False, **v}
        elif cyc:
            out[p["body"]] = {"ok": False, "error": cyc[0]}
        else:
            out[p["body"]] = {"ok": True, "line": v}
    return out


def _do_post(ctx: _Ctx, t: dict, got: dict) -> str:
    if is_holder(t["mod"]):
        return _do_hold_by(ctx, t)
    if hold_dates(t["mod"])[0]:
        return _do_hold(ctx, t, got)
    pos, _ = _post_edit(ctx, t)
    _old, head = _ladder(ctx.root)
    f = Path(ctx.root) / layout.POSITIONS
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text((head or "# this archive's rank ladder (written by labelling)\n")
                 + yaml.safe_dump({"positions": pos}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    build.build_archive(ctx.root)
    ubuild.build(ctx.root)
    history.auto(ctx.root, f"labelling: {render(t)} on {len(ctx.rows)}", who=WHO)
    return f"{render(t)}: {len(ctx.rows)} post(s) in {layout.POSITIONS}"


# ---- country and organization (records: a fact, so a kept source) ----------------------------------------------

def _first_with(ctx: _Ctx, page: dict, prop: str):
    for rid, f, r in _own(page, ctx.recs):
        if prop in schema.resolve(r["schema"])["props"]:
            return rid, f, r
    return None


def _cc_of(t: dict) -> str:
    """The two-letter code a country token or a `place:country@...` token names."""
    v = t["value"]
    if t["kind"] == "country":
        if t["mod"] and t["mod"] not in COUNTRY_PROPS:
            raise LabelError(f"a country is one of {', '.join(COUNTRY_PROPS)}: country:nationality@SA")
        if not re.fullmatch(r"[A-Za-z]{2}", v):
            raise LabelError("a country is its two-letter code: country:SA")
        return v.lower()
    m = re.fullmatch(r"(?:iso3166:)?([A-Za-z]{2})", v)
    if m:
        return m.group(1).lower()
    try:
        hits = [h for h in register.store().match(v) if h["key"].startswith("iso3166:")]
    except register.RegisterError as e:
        raise LabelError(str(e)) from None
    top = [h for h in hits if h.get("score", 0) >= 1.0] or hits[:1]
    if len(top) != 1:
        raise LabelError(f"{v!r} is not a country: a part of a country takes the aspect seat, location, residence...")
    return top[0]["key"].split(":", 1)[1].lower()


def _cprop(p: dict, t: dict) -> str:
    """The field a country goes to: the token's own, else the person's nationality or the entity's country."""
    if t["kind"] == "country":
        return t["mod"] or "country"
    return "nationality" if t["mod"] == "nationality" or schema.is_a(p["schema"], "Person") else "country"


def _wd(ctx, field: str, schema: str | None = None) -> dict:
    """The preview's code fields for a write: {wd: "P27"} or {nocode: True} (a field the table has no code for)."""
    c = wdprops.code(field, schema, ctx.root)
    return {"wd": c} if c else {"nocode": True}


def _country(ctx: _Ctx, t: dict) -> dict:
    code = _cc_of(t)
    name = _country_name(code)
    out = {}
    for p in ctx.rows:
        prop = _cprop(p, t)
        hit = _first_with(ctx, p, prop)
        if not hit:
            out[p["body"]] = {"ok": False, "error": f"no record of this entry has {article(prop)}"}
            continue
        have = (hit[2].get("properties") or {}).get(prop) or []
        if code in [str(x).lower() for x in have]:
            out[p["body"]] = {"ok": False, "error": f"{prop} is already {name}"}
        else:
            out[p["body"]] = {"ok": True, "line": f"{prop.title()}: {name}" + (f" (was {', '.join(have)})" if have else ""),
                              **_wd(ctx, prop, hit[2]["schema"])}
    return out


def _country_name(code: str) -> str:
    try:
        hit = register.store().entry(f"iso3166:{code.upper()}")
        return (hit or {}).get("name") or code.upper()
    except Exception:
        return code.upper()


def _do_country(ctx: _Ctx, t: dict, got: dict) -> str:
    code = _cc_of(t)
    by_file: dict = {}
    for p in ctx.rows:
        prop = _cprop(p, t)
        rid, f, r = _first_with(ctx, p, prop)
        props = {k: list(v) for k, v in (r.get("properties") or {}).items()}
        props[prop] = [*(props.get(prop) or []), code]
        props["sources"] = _cited(props, ctx)
        rec = {"id": rid, "schema": r["schema"], "properties": props}
        wdprops.stamp(rec, prop, r["schema"], ctx.root)
        by_file.setdefault(f.stem, []).append(rec)
    return _amend(ctx, by_file, t)


def _amend(ctx: _Ctx, by_file: dict, t: dict) -> str:
    n = 0
    for coll, recs in by_file.items():
        out = amend_records(ctx.root, coll, records=recs)
        if not out.get("saved"):
            raise LabelError("; ".join(out.get("errors") or ["not saved"]))
        n += len(recs)
    ubuild.build(ctx.root)                                  # the entries' pages read the records afresh
    return f"{render(t)}: {n} record(s) amended"


# how the Organization tab's link types write: (record schema, the property the entry fills, the property the organization fills)
LINKS = {"member": ("Membership", "member", "organization"), "works": ("Employment", "employee", "employer"),
         "director": ("Directorship", "director", "organization"), "owns": ("Ownership", "owner", "asset"),
         "represents": ("Representation", "agent", "client")}
DIR_ROLES = {"chairperson": "P488", "chief executive officer": "P169", "director / manager": "P1037", "board member": "P3320"}
LINK_VERB = {"member": "Member of", "works": "Employed by", "director": "Director of", "owns": "Owns", "represents": "Represents"}


def link_spec(mod: str) -> dict | None:
    """What an `org:` modifier asks for: None (the organization is the entry's parent), or {link, role, start, end}.
    The old forms stay: `employer` is a Works-for, any other word a Member with that role. The page writes
    `link=works;role=Board member;from=2016;to=2020`."""
    if not mod:
        return None
    if "=" not in mod:
        return {"link": "works", "role": "", "start": "", "end": "", "old": True} if mod == "employer" \
            else {"link": "member", "role": mod, "start": "", "end": "", "old": True}
    got = {}
    for part in mod.split(";"):
        k, _, v = part.partition("=")
        got[k.strip()] = v.strip()
    extra = set(got) - {"link", "role", "from", "to", "who"}
    if extra or got.get("link") not in LINKS:
        raise LabelError(f"an org link says link={'|'.join(LINKS)} and may add role, from, to")
    for k in ("from", "to"):
        if got.get(k) and not re.fullmatch(r"\d{4}(-\d\d){0,2}", got[k]):
            raise LabelError(f"{k}: a year or a date (2016, 2016-05)")
    return {"link": got["link"], "role": got.get("role", ""), "start": got.get("from", ""), "end": got.get("to", ""),
            **({"who": got["who"]} if got.get("who") else {})}


def _org_record(ctx: _Ctx, page: dict, target: dict, spec: dict) -> dict:
    mine = _own(page, ctx.recs)
    theirs = _own(target, ctx.recs)
    if not mine:
        raise LabelError("this entry has no record of its own in this archive")
    if not theirs:
        raise LabelError(f"{target['title']} has no record of its own in this archive")
    kind, me, them = LINKS[spec["link"]]
    props = {me: [mine[0][0]], them: [theirs[0][0]]}
    if spec["role"] and spec["link"] != "owns":
        props["role"] = [spec["role"]]
    if spec["start"]:
        props["startDate"] = [spec["start"]]
    if spec["end"]:
        props["endDate"] = [spec["end"]]
    rng = schema.resolve(kind)["props"]
    if not schema.is_a(page["schema"], rng[me]["range"]):
        raise LabelError(f"{LINK_VERB[spec['link']]} does not take {article(page['schema'])} as the one that {me}s")
    if not schema.is_a(target["schema"], rng[them]["range"]):
        raise LabelError(f"{target['title']} is {article(target['schema'])}, which {LINK_VERB[spec['link']]} does not take")
    rec = {"schema": kind, "properties": props}
    wdprops.stamp(rec, them, kind, ctx.root)
    if spec["link"] == "director" and spec["role"].lower() in DIR_ROLES:          # the role's own code, beside the other end's
        rec.setdefault("_meta", {}).setdefault("wd", {})["role"] = DIR_ROLES[spec["role"].lower()]
    return rec


def _org_line(spec: dict, target: dict) -> str:
    if spec.get("old") and spec["link"] == "member" and spec["role"]:           # `org:Chair@...`: "Chair of X"
        text = f"{spec['role']} of {target['title']}"
    else:
        text = f"{LINK_VERB[spec['link']]} {target['title']}" + (f" ({spec['role']})" if spec["role"] and spec["link"] != "owns" else "")
    span = " ".join(x for x in (spec["start"], "to" if spec["end"] else "", spec["end"]) if x)
    return text + (f", {span}" if span else "")


def _org_by(ctx: _Ctx, t: dict, spec: dict) -> dict:
    """`org:"link=..;who=<entry H>;role=.."@<organization>` on the organization itself: that entry is linked to it
    (the body's side of the Organization tab); each other entry of the selection is refused."""
    target = _entry(ctx, t["value"])
    who = _entry(ctx, spec["who"])
    out, rows = {}, []
    for p in ctx.rows:
        if p["body"] == target["body"]:
            rows.append(p)
        else:
            out[p["body"]] = {"ok": False, "error": f"{p['title']} is not {target['title']}: name the person on the organization's own entry"}
    if rows:
        try:
            rec = _org_record(ctx, who, target, spec)
        except LabelError as e:
            return {**out, **{p["body"]: {"ok": False, "error": str(e)} for p in rows}}
        report = rec_api.check_records(ctx.root, [rec], source={"id": ctx.source} if ctx.source else None)
        code = (rec.get("_meta") or {}).get("wd", {}).get("role")
        for p in rows:
            out[p["body"]] = {"ok": True, "line": f"{who['title']}: {_org_line(spec, target)}",
                              **({"wd": code} if code else _wd(ctx, LINKS[spec["link"]][2], rec["schema"]))} if report["ok"]                 else {"ok": False, "error": "; ".join(report["errors"])[:200]}
    return out


def _org(ctx: _Ctx, t: dict) -> dict:
    target = _entry(ctx, t["value"])
    spec = link_spec(t["mod"])
    out = {}
    if spec and spec.get("who"):
        return _org_by(ctx, t, spec)
    if spec:
        recs = []
        who = []
        for p in ctx.rows:
            if p["body"] == target["body"]:
                out[p["body"]] = {"ok": False, "error": "an entry cannot belong to itself"}
                continue
            try:
                recs.append(_org_record(ctx, p, target, spec))
                who.append(p)
            except LabelError as e:
                out[p["body"]] = {"ok": False, "error": str(e)}
        if recs:
            report = rec_api.check_records(ctx.root, recs, source={"id": ctx.source} if ctx.source else None)
            for p, rec in zip(who, recs):
                if report["ok"]:
                    code = (rec.get("_meta") or {}).get("wd", {}).get("role")
                    out[p["body"]] = {"ok": True, "line": _org_line(spec, target),
                                      **({"wd": code} if code else _wd(ctx, LINKS[spec["link"]][2], rec["schema"]))}
                else:
                    out[p["body"]] = {"ok": False, "error": "; ".join(report["errors"])[:200]}
        return out
    for p in ctx.rows:
        hit = _first_with(ctx, p, "parent")
        if p["body"] == target["body"]:
            out[p["body"]] = {"ok": False, "error": "an entry cannot be its own parent"}
        elif not hit:
            out[p["body"]] = {"ok": False, "error": "this type has no parent: give a role for a membership (org:Member@...)"}
        else:
            have = (hit[2].get("properties") or {}).get("parent") or []
            out[p["body"]] = {"ok": True, "line": f"Parent: {target['title']}" + (f" (was {', '.join(have)})" if have else ""),
                              **_wd(ctx, "parent", hit[2]["schema"])}
    return out


def _do_org(ctx: _Ctx, t: dict, got: dict) -> str:
    target = _entry(ctx, t["value"])
    spec = link_spec(t["mod"])
    for p in [*ctx.rows, target, *([_entry(ctx, spec["who"])] if spec and spec.get("who") else [])]:
        review.publish_one(ctx.root, p["body"], by=WHO)
    if spec and spec.get("who"):
        recs = [_org_record(ctx, _entry(ctx, spec["who"]), target, spec)]
    elif not spec:
        by_file = {}
        for p in ctx.rows:
            rid, f, r = _first_with(ctx, p, "parent")
            props = {k: list(v) for k, v in (r.get("properties") or {}).items()}
            props["parent"] = [_own(target, ctx.recs)[0][0]]
            props["sources"] = _cited(props, ctx)
            rec = {"id": rid, "schema": r["schema"], "properties": props}
            wdprops.stamp(rec, "parent", r["schema"], ctx.root)
            by_file.setdefault(f.stem, []).append(rec)
        return _amend(ctx, by_file, t)
    else:
        recs = [_org_record(ctx, p, target, spec) for p in ctx.rows]
    from datetime import datetime, timezone       # a relationship cites its source by the batch, so each apply is a collection
    name = f"{COLLECTION}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    out = _save(ctx, recs, name)
    if not out.get("saved"):
        raise LabelError("; ".join(out.get("errors") or ["not saved"]))
    return f"{render(t)}: {len(recs)} " + ("membership(s)" if spec["link"] == "member" else f"{spec['link']} record(s)")


# ---- own, evt, kin (the Holdings, Events and Family tabs: records that state a fact, so a kept source) -----------

def _kv(mod: str, allowed: set, what: str) -> dict:
    """`a=b;c=d` -> {a: b, c: d}; a first part without `=` is kept under `""` (a word)."""
    got = {}
    for i, part in enumerate(x for x in (mod or "").split(";") if x.strip()):
        k, eq, v = part.partition("=")
        if not eq:
            if i:
                raise LabelError(f"{what}: {part.strip()!r} is not key=value")
            got[""] = k.strip()
        else:
            got[k.strip()] = v.strip()
    extra = set(got) - allowed - {""}
    if extra:
        raise LabelError(f"{what} takes {', '.join(sorted(allowed))}, not {sorted(extra)[0]}")
    for k in ("from", "to"):
        if got.get(k) and not re.fullmatch(r"\d{4}(-\d\d){0,2}", got[k]):
            raise LabelError(f"{k}: a year or a date (2016, 2016-05-04)")
    return got


def _ingest(ctx: _Ctx, recs: list[dict]) -> None:
    """Save new records as a collection of their own that cites the source."""
    from datetime import datetime, timezone
    name = f"{COLLECTION}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    out = _save(ctx, recs, name)
    if not out.get("saved"):
        raise LabelError("; ".join(out.get("errors") or ["not saved"]))


def _span(a: str, b: str) -> str:
    return f"{a} to {b}" if a and b else f"from {a}" if a else f"until {b}" if b else ""


def _publish(ctx: _Ctx, pages: list[dict]) -> None:
    """The Hs of the entries a token links, published before their records change (the links name record ids, so
    nothing is stored under these bodies: `publish_one`, not `entities.keep`), as `_do_hold`, `_do_org`, `_do_drop` do."""
    for p in pages:
        review.publish_one(ctx.root, p["body"], by=WHO)


def _check(ctx: _Ctx, recs: list[dict], who: list[dict], line, code: dict, out: dict) -> None:
    """Run the archive's record checks over a batch and fill `out` with one row per entry."""
    report = rec_api.check_records(ctx.root, recs, source={"id": ctx.source} if ctx.source else None)
    for p, rec in zip(who, recs):
        out[p["body"]] = {"ok": True, "line": line(p, rec), **code} if report["ok"] \
            else {"ok": False, "error": "; ".join(report["errors"])[:200]}


# own: an Ownership. `own:"share=85;from=2021-10-07;via=<event H>"@<asset H>` the entry owns it; `dir=by` the entry is owned by it.

OWN_TYPES = ("beneficial", "direct", "indirect", "ultimate")


def own_spec(mod: str) -> dict:
    got = _kv(mod, {"share", "from", "to", "via", "dir", "count", "currency", "type"}, "own")
    if got.get("dir", "owns") not in ("owns", "by"):
        raise LabelError("own: dir is owns or by")
    sh = got.get("share", "")
    if sh and not (re.fullmatch(r"\d{1,3}(\.\d+)?", sh) and float(sh) <= 100):
        raise LabelError("own: a share is a percentage from 0 to 100")
    if got.get("count") and not re.fullmatch(r"\d+(\.\d+)?", got["count"]):
        raise LabelError("own: count is a number of shares")
    if got.get("currency") and not re.fullmatch(r"[A-Za-z]{3}", got["currency"]):
        raise LabelError("own: currency is a three-letter code (USD)")
    if got.get("type") and got["type"] not in OWN_TYPES:
        raise LabelError(f"own: type is {', '.join(OWN_TYPES)}")
    return {"count": got.get("count", ""), "currency": got.get("currency", "").upper(), "type": got.get("type", ""),
            "by": got.get("dir") == "by", "share": sh, "start": got.get("from", ""), "end": got.get("to", ""), "via": got.get("via", "")}


def _own_record(ctx: _Ctx, page: dict, target: dict, spec: dict, via: dict | None) -> dict:
    mine, theirs = _own(page, ctx.recs), _own(target, ctx.recs)
    if not mine:
        raise LabelError("this entry has no record of its own in this archive")
    if not theirs:
        raise LabelError(f"{target['title']} has no record of its own in this archive")
    owner, asset = (theirs, mine) if spec["by"] else (mine, theirs)
    o_page, a_page = (target, page) if spec["by"] else (page, target)
    rng = schema.resolve("Ownership")["props"]
    if not schema.is_a(o_page["schema"], rng["owner"]["range"]):
        raise LabelError(f"{o_page['title']} is {article(o_page['schema'])}, which cannot own")
    if not schema.is_a(a_page["schema"], rng["asset"]["range"]):
        raise LabelError(f"{a_page['title']} is {article(a_page['schema'])}, which is not an asset or a company")
    props = {"owner": [owner[0][0]], "asset": [asset[0][0]]}
    if spec["share"]:
        props["percentage"] = [spec["share"]]
    for k, f in (("count", "sharesCount"), ("currency", "sharesCurrency"), ("type", "ownershipType")):
        if spec.get(k):
            props[f] = [spec[k]]
    if spec["start"]:
        props["startDate"] = [spec["start"]]
    if spec["end"]:
        props["endDate"] = [spec["end"]]
    if via:
        v = _own(via, ctx.recs)
        if not v:
            raise LabelError(f"{via['title']} has no record of its own in this archive")
        props["transaction"] = [v[0][0]]
    rec = {"schema": "Ownership", "properties": props}
    wdprops.stamp(rec, "owner", "Ownership", ctx.root)
    return rec


def _own_via(ctx: _Ctx, spec: dict) -> dict | None:
    if not spec["via"]:
        return None
    ev = _entry(ctx, spec["via"])
    if not schema.is_a(ev["schema"], "Event"):
        raise LabelError(f"{ev['title']} is not a deal or event")
    return ev


def _holdings(ctx: _Ctx, t: dict) -> dict:
    target, spec = _entry(ctx, t["value"]), own_spec(t["mod"])
    via = _own_via(ctx, spec)
    to = _resolver(ctx)
    first = lambda r, k: ((r.get("properties") or {}).get(k) or [""])[0]
    held = {(to(first(r, "owner")), to(first(r, "asset")), first(r, "startDate")) for _i, (_f, r) in ctx.recs.items() if r.get("schema") == "Ownership"}
    out, recs, who = {}, [], []
    for p in ctx.rows:
        if p["body"] == target["body"]:
            out[p["body"]] = {"ok": False, "error": "an entry cannot own itself"}
            continue
        try:
            rec = _own_record(ctx, p, target, spec, via)
        except LabelError as e:
            out[p["body"]] = {"ok": False, "error": str(e)}
            continue
        pr = rec["properties"]
        if (to(pr["owner"][0]), to(pr["asset"][0]), (pr.get("startDate") or [""])[0]) in held:
            out[p["body"]] = {"ok": False, "error": "this holding is already recorded: give other dates for another stake"}
            continue
        recs.append(rec)
        who.append(p)

    def total(p, rec):
        """The shares already held in the asset (stakes with no end), plus this one."""
        pr = rec["properties"]
        a = to(pr["asset"][0])
        t = sum(float(((x.get("properties") or {}).get("percentage") or ["0"])[0] or 0) for _i, (_f, x) in ctx.recs.items()
                if x.get("schema") == "Ownership" and to(((x.get("properties") or {}).get("asset") or [""])[0]) == a
                and not (x.get("properties") or {}).get("endDate") and re.fullmatch(r"\d+(\.\d+)?", ((x.get("properties") or {}).get("percentage") or [""])[0]))
        return t + float(spec["share"] or 0) if not spec["end"] else 0

    def line(p, rec):
        return (f"{'Owned by' if spec['by'] else 'Owns'} {target['title']}" + (f", {spec['share']}%" if spec["share"] else "")
                + (f", {_span(spec['start'], spec['end'])}" if spec["start"] or spec["end"] else "") + (f", through {via['title']}" if via else ""))
    if recs:
        _check(ctx, recs, who, line, _wd(ctx, "owner", "Ownership"), out)
        for p, rec in zip(who, recs):
            n = total(p, rec)
            if out[p["body"]].get("ok") and n > 100:
                out[p["body"]]["warn"] = f"{n:g}% of {_title(ctx, to(rec['properties']['asset'][0]))} would be held in all"
    return out


def _do_holdings(ctx: _Ctx, t: dict, got: dict) -> str:
    target, spec = _entry(ctx, t["value"]), own_spec(t["mod"])
    via = _own_via(ctx, spec)
    _publish(ctx, [*ctx.rows, target, *([via] if via else [])])
    recs = [_own_record(ctx, p, target, spec, via) for p in ctx.rows]
    _ingest(ctx, recs)
    return f"{render(t)}: {len(recs)} holding(s)"


# evt: the entry takes part in an Event (Event.involved, P710; or Event.organizer, P664).

EVT_ROLES = {"involved": "Involved", "organizer": "Organizer"}
DEAL_ROLES = {"buyer": "Buyer", "seller": "Seller"}     # kept as an Ownership the deal is `through`: the buyer owns from the date, the seller owned until it


def evt_spec(mod: str, new: bool) -> dict:
    got = _kv(mod, {"role", "name", "date", "place", "amount", "currency"}, "evt")
    role = got.get("role", "involved")
    role = "involved" if role == "party" else role
    if role not in EVT_ROLES and role not in DEAL_ROLES:
        raise LabelError(f"an event keeps {', '.join([*EVT_ROLES, *DEAL_ROLES])}, not {role!r}")
    if got.get("amount") and not re.fullmatch(r"\d+(\.\d+)?", got["amount"]):
        raise LabelError("amount: a number")
    if got.get("currency") and not re.fullmatch(r"[A-Za-z]{3}", got["currency"]):
        raise LabelError("currency: a three-letter code (USD)")
    if new and role in DEAL_ROLES:
        raise LabelError("a new event takes involved or organizer; buyer and seller go on an existing deal")
    if new and not got.get("name"):
        raise LabelError('a new event needs a name: evt:"name=...;date=..."@new')
    if got.get("date") and not re.fullmatch(r"\d{4}(-\d\d){0,2}", got["date"]):
        raise LabelError("date: a year or a date (2021, 2021-10-07)")
    if not new and (got.get("name") or got.get("date") or got.get("place")):
        raise LabelError('name, date and place are for a new event: evt:"name=..."@new')
    return {"role": role, "prop": role if role in EVT_ROLES else "", "amount": got.get("amount", ""), "currency": got.get("currency", "").upper(),
            "name": got.get("name", ""), "date": got.get("date", ""), "place": got.get("place", "")}


def _evt_place(ctx: _Ctx, place: str) -> None:
    """A new event's place must be one the register or the archive holds."""
    if not place:
        return
    if place.startswith("H-"):
        if _entry(ctx, place)["schema"] != "Place":
            raise LabelError(f"{place} is not a place")
        return
    try:
        if not register.store().entry(place):
            raise LabelError(f"the register holds no {place}")
    except register.RegisterError as e:
        raise LabelError(str(e)) from None


def _place_name(ctx: _Ctx, place: str) -> str:
    if place.startswith("H-"):
        return _entry(ctx, place)["title"]
    try:
        return (register.store().entry(place) or {}).get("name") or place
    except Exception:
        return place


def _events(ctx: _Ctx, t: dict) -> dict:
    new = t["value"] == "new"
    spec = evt_spec(t["mod"], new)
    target = None if new else _entry(ctx, t["value"])
    if target and not schema.is_a(target["schema"], "Event"):
        raise LabelError(f"{target['title']} is not an event or a deal")
    if new:
        _evt_place(ctx, spec["place"])
    out, to = {}, _resolver(ctx)
    if spec["role"] in DEAL_ROLES:
        return _deal_rows(ctx, target, spec)
    for p in ctx.rows:
        if not schema.is_a(p["schema"], schema.resolve("Event")["props"]["involved"]["range"]):
            out[p["body"]] = {"ok": False, "error": f"{article(p['schema'])} cannot be {spec['role']} in an event"}
        elif not _own(p, ctx.recs):
            out[p["body"]] = {"ok": False, "error": "this entry has no record of its own in this archive"}
        elif target:
            hit = _own(target, ctx.recs)
            if not hit:
                out[p["body"]] = {"ok": False, "error": f"{target['title']} has no record of its own in this archive"}
                continue
            have = (hit[0][2].get("properties") or {}).get(spec["prop"]) or []
            if any(to(v) == p["body"] for v in have):
                out[p["body"]] = {"ok": False, "error": f"already {spec['role']} in {target['title']}"}
            else:
                out[p["body"]] = {"ok": True, "line": f"{EVT_ROLES[spec['role']]} in {target['title']}", **_wd(ctx, spec["prop"], "Event")}
        else:
            where = f" ({_place_name(ctx, spec['place'])})" if spec["place"] else ""
            out[p["body"]] = {"ok": True, "line": f"New event {spec['name']}" + (f", {spec['date']}" if spec["date"] else "") + where
                              + (f", {spec['amount']} {spec['currency']}".rstrip() if spec["amount"] else "") + f", {spec['role']}", **_wd(ctx, spec["prop"], "Event")}
    return out


def _deal_assets(ctx: _Ctx, deal: dict) -> list[dict]:
    """The assets the Ownership records `through` this deal are about."""
    to = _resolver(ctx)
    rid = _own(deal, ctx.recs)[0][0] if _own(deal, ctx.recs) else None
    found = {to(((r.get("properties") or {}).get("asset") or [""])[0]) for _i, (_f, r) in ctx.recs.items()
             if r.get("schema") == "Ownership" and rid and rid in ((r.get("properties") or {}).get("transaction") or ())}
    return [ctx.pages[b] for b in sorted(x for x in found if x in ctx.pages)]


def _deal_spec(ctx: _Ctx, deal: dict, spec: dict) -> tuple[dict, dict]:
    """(the asset, the Ownership spec) a buyer or a seller of this deal comes to: a buyer owns it from the deal's date, a seller
    owned it until then. The asset is the one the deal's own Ownership records are about."""
    assets = _deal_assets(ctx, deal)
    if len(assets) != 1:
        raise LabelError(f"{deal['title']} has " + ("no Ownership record through it" if not assets else "more than one asset") +
                         ": say the asset on the Holdings tab (an Ownership `through` the deal)")
    date = str(next(iter((_own(deal, ctx.recs)[0][2].get("properties") or {}).get("date") or (_own(deal, ctx.recs)[0][2].get("properties") or {}).get("startDate") or [""]), ""))
    base = {"count": "", "currency": "", "type": "", "by": False, "share": "", "start": "", "end": "", "via": ""}
    return assets[0], {**base, **({"start": date} if spec["role"] == "buyer" else {"end": date})}


def _deal_rows(ctx: _Ctx, deal: dict, spec: dict) -> dict:
    asset, own = _deal_spec(ctx, deal, spec)
    out, recs, who = {}, [], []
    for p in ctx.rows:
        try:
            recs.append(_own_record(ctx, p, asset, own, deal))
            who.append(p)
        except LabelError as e:
            out[p["body"]] = {"ok": False, "error": str(e)}
    if recs:
        _check(ctx, recs, who, lambda p, rec: f"{DEAL_ROLES[spec['role']]} in {deal['title']}: " + (f"owns {asset['title']} from {own['start']}" if own["start"] else f"owned {asset['title']}" + (f" until {own['end']}" if own["end"] else "")),
               _wd(ctx, "owner", "Ownership"), out)
    return out


def _event_id(ctx: _Ctx) -> str:
    """A minted id for a new Event (api/mint.py): `evt-` and ten random characters, none the archive holds."""
    return mint.mint_id("Event", {i.rpartition(":")[2] for i in ctx.recs})


def _do_events(ctx: _Ctx, t: dict, got: dict) -> str:
    new = t["value"] == "new"
    spec = evt_spec(t["mod"], new)
    if spec["role"] in DEAL_ROLES:
        deal = _entry(ctx, t["value"])
        asset, own = _deal_spec(ctx, deal, spec)
        _publish(ctx, [*ctx.rows, deal, asset])
        _ingest(ctx, [_own_record(ctx, p, asset, own, deal) for p in ctx.rows])
        return f"{render(t)}: {len(ctx.rows)} {spec['role']} record(s)"
    mine = [_own(p, ctx.recs)[0][0] for p in ctx.rows]
    if new:
        _publish(ctx, ctx.rows)
        rid = _event_id(ctx)
        rec = {"id": rid, "schema": "Event", "properties": {"name": [spec["name"]], **({"date": [spec["date"]]} if spec["date"] else {}),
                                                              **({"amount": [spec["amount"]]} if spec["amount"] else {}), **({"currency": [spec["currency"]]} if spec["currency"] else {}),
                                                              spec["prop"]: mine}}
        wdprops.stamp(rec, spec["prop"], "Event", ctx.root)
        _ingest(ctx, [rec])
        ubuild.build(ctx.root)                              # the new event's page, so the next label can find it
        if spec["place"]:
            pages, recs = _pages(ctx.root), _records(ctx.root)
            page = next((p for p in pages.values() if any(r[0] == rid for r in _own(p, recs))), None)
            if not page:
                raise LabelError("the new event was saved, but its page is not built yet: place it from the Geography tab")
            c2 = _Ctx(ctx.root, pages, [page], ctx.source)
            pt = {"kind": "place", "mod": "event", "value": spec["place"], "raw": ""}
            res = _place(c2, pt)
            if not all(r.get("ok") for r in res.values()):
                raise LabelError("the event was saved, but its place was not: " + next(r["error"] for r in res.values() if not r.get("ok")))
            _do_place(c2, pt, res)
        return f"{render(t)}: new event {spec['name']}"
    target = _entry(ctx, t["value"])
    _publish(ctx, [*ctx.rows, target])
    rid, f, r = _own(target, ctx.recs)[0]
    props = {k: list(v) for k, v in (r.get("properties") or {}).items()}
    props[spec["prop"]] = [*(props.get(spec["prop"]) or []), *mine]
    props["sources"] = _cited(props, ctx)
    rec = {"id": rid, "schema": r["schema"], "properties": props}
    wdprops.stamp(rec, spec["prop"], "Event", ctx.root)
    return _amend(ctx, {f.stem: [rec]}, t)


# kin: a Family record, the word from the entry's side: `kin:mother@<H>` that person is the entry's mother.

FAMILY_CODES = {"father": "P22", "mother": "P25", "husband": "P26", "wife": "P26", "spouse": "P26", "son": "P40", "daughter": "P40",
                "child": "P40", "brother": "P3373", "sister": "P3373", "sibling": "P3373"}


def kin_spec(root, mod: str) -> dict:
    got = _kv(mod, {"from", "to"}, "kin")
    word = got.get("", "").lower()
    k = kinship.load(root)
    if not word or word not in k.words:
        raise LabelError(f"kin: {word or 'a word'!r} is not a word of the kinship rules ({', '.join(sorted(k.words))})")
    return {"word": word, "start": got.get("from", ""), "end": got.get("to", "")}


def _kin_record(ctx: _Ctx, page: dict, target: dict, spec: dict) -> dict:
    mine, theirs = _own(page, ctx.recs), _own(target, ctx.recs)
    if not mine:
        raise LabelError("this entry has no record of its own in this archive")
    if not theirs:
        raise LabelError(f"{target['title']} has no record of its own in this archive")
    for p in (page, target):
        if not schema.is_a(p["schema"], "Person"):
            raise LabelError(f"{p['title']} is {article(p['schema'])}: family ties are between people")
    props = {"person": [mine[0][0]], "relative": [theirs[0][0]], "relationship": [spec["word"]]}
    if spec["start"]:
        props["startDate"] = [spec["start"]]
    if spec["end"]:
        props["endDate"] = [spec["end"]]
    rec = {"schema": "Family", "properties": props}
    c = FAMILY_CODES.get(spec["word"])
    if c:
        rec["_meta"] = {"wd": {"relative": c}}
    return rec


def _kinship(ctx: _Ctx, t: dict) -> dict:
    target, spec = _entry(ctx, t["value"]), kin_spec(ctx.root, t["mod"])
    out, recs, who = {}, [], []
    to = _resolver(ctx)
    first = lambda r, k: ((r.get("properties") or {}).get(k) or [""])[0]
    have = {(to(first(r, "person")), to(first(r, "relative")), first(r, "relationship").lower(), first(r, "startDate"))
            for _i, (_f, r) in ctx.recs.items() if r.get("schema") == "Family"}
    for p in ctx.rows:
        if p["body"] == target["body"]:
            out[p["body"]] = {"ok": False, "error": "an entry cannot be its own relative"}
            continue
        try:
            rec = _kin_record(ctx, p, target, spec)
        except LabelError as e:
            out[p["body"]] = {"ok": False, "error": str(e)}
            continue
        pr = rec["properties"]
        if (p["body"], target["body"], spec["word"], spec["start"]) in have:      # the same tie again needs other dates (a remarriage)
            out[p["body"]] = {"ok": False, "error": f"{target['title']} is already recorded as {p['title']}'s {spec['word']}: give other dates for a second tie"}
            continue
        recs.append(rec)
        who.append(p)
    if recs:
        _check(ctx, recs, who, lambda p, rec: f"{spec['word'].capitalize()}: {target['title']}" + (f", {_span(spec['start'], spec['end'])}" if spec["start"] or spec["end"] else ""),
               {"wd": FAMILY_CODES[spec["word"]]} if spec["word"] in FAMILY_CODES else {"nocode": True}, out)
    return out


def _do_kin(ctx: _Ctx, t: dict, got: dict) -> str:
    target, spec = _entry(ctx, t["value"]), kin_spec(ctx.root, t["mod"])
    _publish(ctx, [*ctx.rows, target])
    recs = [_kin_record(ctx, p, target, spec) for p in ctx.rows]
    _ingest(ctx, recs)
    return f"{render(t)}: {len(recs)} family record(s)"


INVERSE = {"parent": "child", "child": "parent", "sibling": "sibling", "spouse": "spouse"}


def family_map(root) -> dict[str, dict[str, list[dict]]]:
    """{body: {kind: [{b, word, id}]}} for the archive's Family records, every tie read from both ends: the word is the
    relative's from the body's side (the record's own word one way, the kinship rules' name for the other)."""
    root = Path(root)
    ctx = _Ctx(root, _pages(root), [], None)
    kr = kinship.load(root)
    to = _resolver(ctx)
    sex = {}
    for rid, (_f, r) in ctx.recs.items():
        g = ((r.get("properties") or {}).get("gender") or [""])[0].lower()
        sex[rid] = "male" if g in ("male", "m") else "female" if g in ("female", "f") else None
    out: dict[str, dict[str, list]] = {}
    for rid, (_f, r) in ctx.recs.items():
        if r.get("schema") != "Family":
            continue
        pr = r.get("properties") or {}
        a, b = (pr.get("person") or [""])[0], (pr.get("relative") or [""])[0]
        word = (pr.get("relationship") or [""])[0].lower()
        kind = next((k for k in kinship.KINDS if kr.is_(word, k)), None)
        if not to(a) or not to(b):
            continue
        if not kind:                                    # grandfather, stepmother...: a sideways tie, listed with the entry only
            if word in kr.words:
                out.setdefault(to(a), {}).setdefault("other", []).append({"b": to(b), "word": word, "id": rid})
            continue
        out.setdefault(to(a), {}).setdefault(kind, []).append({"b": to(b), "word": word, "id": rid})
        back = kr.name(INVERSE[kind], sex.get(a))
        out.setdefault(to(b), {}).setdefault(INVERSE[kind], []).append({"b": to(a), "word": back, "id": rid})
    return out


# ---- drop (a removal; a decision, so no source) ------------------------------------------------------------------

def _resolver(ctx: _Ctx):
    """value -> the body of the entry it names: a record id, or (as sources often wrote them) a name only one entry has."""
    owners = _owners(ctx)
    names: dict[str, str | None] = {}
    for b, p in ctx.pages.items():
        for _rid, _f, r in _own(p, ctx.recs):
            for n in (r.get("properties") or {}).get("name") or ():
                k = str(n).casefold()
                names[k] = b if names.get(k, b) == b else None
    return lambda v: owners.get(str(v)) or names.get(str(v).casefold())


def _owners(ctx: _Ctx) -> dict[str, str]:
    """{record id: the body of the entry it belongs to}, for every entry's own records."""
    out = {}
    for b, p in ctx.pages.items():
        for m in p.get("members") or ():
            if m.startswith("self/"):
                out[m.split("/", 1)[1].split(":", 1)[-1]] = b
    return out


def links_to(ctx: _Ctx, page: dict) -> list[tuple[str, Path, dict, list[str]]]:
    """The relationship records that point at this entry's own records: [(id, file, record, [bodies at the other ends])]."""
    mine = {rid for rid, _f, _r in _own(page, ctx.recs)}
    to = _resolver(ctx)
    out = []
    for rid, (f, r) in ctx.recs.items():
        if rid in mine:
            continue
        defs = schema.resolve(r["schema"])["props"] if r.get("schema") else {}
        ends = [(p, to(v)) for p, vals in (r.get("properties") or {}).items() if (defs.get(p) or {}).get("type") == "entity"
                for v in vals if to(v)]
        if any(b == page["body"] for _p, b in ends):
            out.append((rid, f, r, [b for _p, b in ends if b != page["body"]]))
    return out


def posts_of(ctx: _Ctx, page: dict) -> list[dict]:
    """The positions that belong to this organization (their own records name it as `organization`)."""
    return [p for p in ctx.pages.values() if schema.is_a(p["schema"], "Position") and _org_of_position(ctx, p) == page["body"]]


def _rec_links(ctx: _Ctx, page: dict) -> list[tuple[str, Path, dict, list[str]]]:
    """links_to, and for an organization the Occupancy records of its positions (a holder removed from the body's side)."""
    out = links_to(ctx, page)
    have = {x[0] for x in out}
    posts = {p["body"] for p in posts_of(ctx, page)}
    if posts:
        to = _resolver(ctx)
        for rid, (f, r) in ctx.recs.items():
            if r.get("schema") == "Occupancy" and rid not in have:
                pr = r.get("properties") or {}
                if any(to(v) in posts for v in pr.get("post") or ()):
                    out.append((rid, f, r, [b for b in (to(v) for v in pr.get("holder") or ()) if b]))
    return out


def _drop(ctx: _Ctx, t: dict) -> dict:
    out = {}
    for p in ctx.rows:
        if t["mod"] == "evt":
            hit = next((x for x in links_to(ctx, p) if x[0] == t["value"] and x[2].get("schema") == "Event"), None)
            if not hit:
                out[p["body"]] = {"ok": False, "error": f"no event record {t['value']} has this entry in it"}
            else:
                out[p["body"]] = {"ok": True, "line": f"Takes the entry out of {(hit[2].get('properties') or {}).get('name', [t['value']])[0]}"}
            continue
        if t["mod"] == "rec":
            hit = next((x for x in _rec_links(ctx, p) if x[0] == t["value"]), None)
            if hit and hit[2].get("schema") == "Event":
                out[p["body"]] = {"ok": False, "error": "an event is not removed here: drop:evt@<id> takes the entry out of it"}
                continue
            if not hit:
                out[p["body"]] = {"ok": False, "error": f"no relationship record {t['value']} on this entry"}
            else:
                ends = ", ".join(_title(ctx, b) for b in hit[3]) or "its other end"
                out[p["body"]] = {"ok": True, "line": f"Removes the {hit[2]['schema']} with {ends}"}
            continue
        hit = next(((rid, f, r) for rid, f, r in _own(p, ctx.recs) if any(
            str(v).lower() == t["value"].lower() for v in (r.get("properties") or {}).get(t["mod"]) or ())), None)
        if not t["mod"] or not hit:
            out[p["body"]] = {"ok": False, "error": f"it has no {t['mod'] or 'property'} {t['value']!r}"}
        elif t["mod"] in ("name", "sources"):
            out[p["body"]] = {"ok": False, "error": f"the {t['mod']} cannot be removed here"}
        else:
            out[p["body"]] = {"ok": True, "line": f"Removes {t['mod']}: {t['value']}"}
    return out


def _do_drop(ctx: _Ctx, t: dict, got: dict) -> str:
    for p in ctx.rows:
        review.publish_one(ctx.root, p["body"], by=WHO)
    n = 0
    for p in ctx.rows:
        if t["mod"] == "evt":
            to = _resolver(ctx)
            _id, f, r, _e = next(x for x in links_to(ctx, p) if x[0] == t["value"])
            props = {k: list(v) for k, v in (r.get("properties") or {}).items()}
            for k in ("involved", "organizer"):
                if k in props:
                    props[k] = [v for v in props[k] if to(v) != p["body"]]
                    if not props[k]:
                        props.pop(k)
            out = amend_records(ctx.root, f.stem, records=[{"id": t["value"], "schema": r["schema"], "properties": props}])
        elif t["mod"] == "rec":
            f = next(x[1] for x in _rec_links(ctx, p) if x[0] == t["value"])
            if [rid for rid, (ff, _r) in ctx.recs.items() if ff == f] == [t["value"]]:
                f.unlink()                                  # its last record: an empty collection does not build, so the file goes
                build.build_archive(ctx.root)
                out = {"saved": True}
            else:
                out = amend_records(ctx.root, f.stem, remove=[t["value"]])
        else:
            rid, f, r = next((rid, f, r) for rid, f, r in _own(p, ctx.recs) if any(
                str(v).lower() == t["value"].lower() for v in (r.get("properties") or {}).get(t["mod"]) or ()))
            props = {k: list(v) for k, v in (r.get("properties") or {}).items()}
            props[t["mod"]] = [v for v in props[t["mod"]] if str(v).lower() != t["value"].lower()]
            if not props[t["mod"]]:
                props.pop(t["mod"])
            out = amend_records(ctx.root, f.stem, records=[{"id": rid, "schema": r["schema"], "properties": props}])
        if not out.get("saved"):
            raise LabelError("; ".join(out.get("errors") or ["not saved"]))
        n += 1
    ubuild.build(ctx.root)
    return f"{render(t)}: {n} removed"


# ---- draw (a shape drawn in the Labelling pop-up: the Atlas's own write path, geo/draw.py) ----------------------------

SHAPE_KEYS = ("geometry", "archetype", "kind", "name", "aspect")


def _shape(ctx: _Ctx, t: dict) -> dict:
    spec = ctx.shapes.get(t["value"])
    if not isinstance(spec, dict) or not spec.get("geometry"):
        raise LabelError(f"no drawn shape {t['value']!r}: draw it again")
    return {k: spec[k] for k in SHAPE_KEYS if spec.get(k) not in (None, "")}


def _draw(ctx: _Ctx, t: dict) -> dict:
    shape, out = _shape(ctx, t), {}
    for p in ctx.rows:
        try:
            got = gdraw.plan(ctx.root, {**shape, "entity": p["body"]})
        except GeoError as e:
            out[p["body"]] = {"ok": False, "error": str(e)}
            continue
        code = wdprops.code(got["role"], "GeoLink", ctx.root)
        out[p["body"]] = {"ok": True, "line": "; ".join(got["lines"][:1] + got["warnings"]) + (f" ({got['name']})" if got["name"] != p["title"] else ""),
                          **({"wd": code} if code else {"nocode": True})}
    return out


def _do_draw(ctx: _Ctx, t: dict, got: dict) -> str:
    shape = _shape(ctx, t)
    for p in ctx.rows:
        try:
            gdraw.write(ctx.root, {**shape, "entity": p["body"], "confirm": True}, WHO)
        except GeoError as e:
            raise LabelError(str(e)) from None
    return f"{render(t)}: {len(ctx.rows)} drawn place(s)"


HANDLERS = {"place": _place, "org": _org, "post": _post, "country": _country, "tag": _tag, "drop": _drop, "draw": _draw,
            "own": _holdings, "evt": _events, "kin": _kinship}
DOERS = {"place": _do_place, "org": _do_org, "post": _do_post, "country": _do_country, "tag": _do_tag, "drop": _do_drop, "draw": _do_draw,
         "own": _do_holdings, "evt": _do_events, "kin": _do_kin}


# ---- applying ------------------------------------------------------------------------------------------------

def apply(root, refs, tokens, source: str | None = None, who: str = WHO, shapes: dict | None = None) -> dict:
    """Write what `plan` shows, token by token. Refuses unless every row of the plan is ok. `who` signs the history snapshot."""
    root = Path(root)
    toks = tokens if isinstance(tokens, list) else parse(str(tokens))
    got = plan(root, refs, toks, source, shapes)
    if not got["ok"]:
        raise LabelError("nothing written: " + (got["errors"] or [f"{e['title']}: {r['error']}" for e in got["entries"]
                                                                  for r in e["rows"] if not r["ok"]])[0])
    pages = _pages(root)
    rows = _resolve(root, refs, pages)
    basis = BASES.get(source)
    message = (f"labelling: {' '.join(render(t) for t in toks)} on {len(rows)} entry(ies)"
               + (f" [{basis.lower()}]" if basis else ""))
    written = []
    with history.hold(root, message, who) as step:          # one step for the whole apply, not one per token
        for p in rows:                                      # whatever is stored under an H body keeps the H
            entities.keep(root, p["body"], by=WHO)
        for t in toks:
            pages = _pages(root)                            # an earlier token may have rebuilt the pages
            rows = _resolve(root, [p["body"] for p in rows], pages)
            ctx = _Ctx(root, pages, rows, source, shapes)
            per = HANDLERS[t["kind"]](ctx, t)
            bad = [r["error"] for r in per.values() if not r.get("ok")]
            if bad:
                raise LabelError(f"{render(t)}: {bad[0]} (after the tokens before it were written: {'; '.join(written) or 'none'})")
            written.append(DOERS[t["kind"]](ctx, t, per))
    snap = step.snapshot
    return {"written": written, "entries": [p["title"] for p in rows], **({"snapshot": snap} if snap else {})}


def vocabulary(root) -> dict:
    """What the tokens' values can be, for the page's cards and autocomplete: tags, ladder rungs, aspects, the roles a
    membership already uses, and the aspect `country` (a country as a Place)."""
    root = Path(root)
    out = {"kinds": {k: {"label": v["label"], "icon": v["icon"], "fact": v["fact"]} for k, v in KINDS.items()
                     if k in ("place", "org", "post", "tag", "drop", "own", "evt", "kin")}}
    try:
        out["tags"] = [{"id": a, "label": d["label"], "icon": d["icon"], "colour": d["colour"]} for a, d in A.definitions(root).items()]
    except A.ArchetypeError:
        out["tags"] = []
    out["decisions"] = A.decisions(root)
    try:
        pos, _ = _ladder(root)
    except LabelError:
        pos = {}
    out["positions"] = sorted(pos)
    try:
        out["roles"] = [{"id": r, "label": d.get("label") or r.title()} for r, d in gconf.load(root)["roles"].items() if r != "label"]
    except Exception:
        out["roles"] = []
    out["roles"].insert(0, {"id": "country", "label": "Country"})
    recs = _records(root)
    out["membership_roles"] = roles_in_use(root, "Membership", recs)
    out["link_roles"] = {k: roles_in_use(root, LINKS[k][0], recs) for k in ("member", "works", "director", "represents")}
    kr = kinship.load(root)
    out["kin"] = {kind: sorted(kr.of_kind(kind), key=lambda w: (kr.gender(w) is None, w)) for kind in kinship.KINDS}
    out["kin"]["other"] = sorted(w for w in kr.words if not any(kr.is_(w, k) for k in kinship.KINDS))
    out["evt_roles"] = [{"id": k, "label": v} for k, v in {**EVT_ROLES, **DEAL_ROLES}.items()]
    return out


def membership_roles(root) -> list[str]:
    """The roles the archive's Membership records already use, the most used first."""
    return roles_in_use(root, "Membership")


def roles_in_use(root, kind: str, recs: dict | None = None) -> list[str]:
    """The roles the archive's records of one relationship schema (Membership, Employment...) use, the most used first."""
    from collections import Counter
    n = Counter(str(v).strip() for _id, (_f, r) in (recs if recs is not None else _records(root)).items() if r.get("schema") == kind
                for v in (r.get("properties") or {}).get("role") or () if str(v).strip())
    return [r for r, _ in n.most_common(40)]


def own_props(root, body: str) -> dict:
    """card_data(root, body)["props"] alone: the raw values the entry's own records hold, by property, without the
    relationship records (the Places tab and Suggestions ask for these on every visit; the links cost most)."""
    root = Path(root)
    page = entities.catalog(root).listed.get(body)
    if not page:
        raise LabelError("no such entry")
    props: dict[str, list] = {}
    for _rid, _f, r in _own(page, _records_kept(root)):
        for k, vals in (r.get("properties") or {}).items():
            if k not in ("name", "sources", "upstream"):
                props.setdefault(k, []).extend(v for v in vals if v not in props.get(k, []))
    return props


def card_data(root, body: str) -> dict:
    """What the entry card needs beyond the infobox: `links` the relationship records at this entry (id, schema, the
    entries at the other ends, role and dates) and `props` the raw values its own records hold, by property."""
    root = Path(root)
    pages = _pages(root)
    page = pages.get(body)
    if not page:
        raise LabelError("no such entry")
    ctx = _Ctx(root, pages, [page], None)
    mine = {rid for rid, _f, _r in _own(page, ctx.recs)}
    links = []
    to, who_owns = _resolver(ctx), _owners(ctx)
    for rid, _f, r, ends in links_to(ctx, page):
        pr = r.get("properties") or {}
        by = {p: [to(v) for v in vals if to(v) and to(v) != body] for p, vals in pr.items() if p in ("transaction",)}
        links.append({"id": rid, "body": who_owns.get(rid, ""), "schema": r["schema"], "ends": [b for b in ends if b not in by.get("transaction", ())], "via": by.get("transaction", []),
                      "as": next((p for p, vals in pr.items() if any(to(v) == body for v in vals) and p not in ("sources", "upstream")), ""),
                      "word": (pr.get("relationship") or [""])[0], "share": (pr.get("percentage") or [""])[0], "date": (pr.get("date") or pr.get("startDate") or [""])[0],
                      "note": next((str(pr[k][0]) for k in ("role", "relationship", "percentage") if pr.get(k)), ""),
                      "start": (pr.get("startDate") or [""])[0], "end": (pr.get("endDate") or [""])[0]})
    props: dict[str, list] = {}
    for _rid, _f, r in _own(page, ctx.recs):
        for k, vals in (r.get("properties") or {}).items():
            if k not in ("name", "sources", "upstream"):
                props.setdefault(k, []).extend(v for v in vals if v not in props.get(k, []))
    return {"links": links, "props": props}
