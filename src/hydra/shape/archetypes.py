"""archetypes.py — kinds of entry, each a set of signs an entry is measured against, 0-100%.

An archetype is not a schema. A schema says what fields a record may hold; an archetype says what an entry of
some kind tends to show: a diplomatic mission is a PublicBody whose name says embassy or consulate, whose
Wikidata item is an instance of one, and which has a geo link. An entry of a listed schema scores the weight
of the signs it shows over the weight of them all; at the archetype's `fit` or above it fits. An archetype may name a `rarity` (1-6, hydra/rarity/layer.py) and its `rarity_reason` (one line, required with it) its entries take when no level is
set on them or on a position they hold, and one `show` field their portrait line shows (shape/rarityof.py). It may also say how its entries are
drawn on the Atlas (hydra/geo/draw.py): `geometry` (point, line or polygon), `multi` (several of them), `osm` (the OSM
tag its Features carry) and `aspect` (the GeoLink role it fills, `seat` when left out). A person confirms
or rejects a fit on the Review page; that decision is kept by H body in the universe
(`arc-H-<body>` lines of universe/review/verdicts.yaml), so it holds through merges, and outranks the score.

Definitions, first holding an id wins (see universe/backdrop.py):

    .hydra/rules/archetypes.yaml                 the archive's own
    universe/backdrop/archetypes.yaml            its universe's
    <config folder>/archetypes.yaml              this machine's (userdirs.config_dir())
    hydra's .hydra/rules/defaults/archetypes.yaml   what hydra ships (the format is described there)

    definitions(root)            -> {id: {label, icon, colour, schema, fit, signs, geometry, multi, osm, aspect, rarity, rarity_reason, show}}
    measure(root, pages, defs)   -> {body: {id: {"score": 0-100, "met": [i], "said": "yes"|"no"|""}}}
    fits(measured, defs)         -> {body: [id, ...]}: what each entry fits (a yes always, a no never)
    decide(root, body, id, choice)   choice yes | no | clear
    explain(d, i, defs)          -> a sign as a person reads it
"""
from __future__ import annotations

import json
from hydra.text import a as article
import re
from pathlib import Path


from hydra.machine import userdirs, packages
from hydra.schema import loader as hschema
from hydra.archive import layout, resources, rulekeys as rk, yamlcache
from hydra.records import keeping
from hydra.rarity import layer as rlayer
from hydra.universe import backdrop, layer, redirects

OWN = f"{layout.RULES_DIR}/archetypes.yaml"
SHIPPED = resources.TEMPLATE / layout.RULES_DIR / "defaults" / "archetypes.yaml"
DECISIONS = layout.UNIVERSE_VERDICTS          # `arc-H-<body>: {<archetype id>: yes|no}` lines, with the other universe pins
KEY = "arc-H-"
FIT = 60
ID = re.compile(r"[a-z0-9][a-z0-9-]*")
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
GEOMETRIES = ("point", "line", "polygon")
ASPECT = re.compile(r"[a-z][a-z0-9_]*")
SHOW = re.compile(r"[A-Za-z][A-Za-z0-9]*|P[0-9]+")        # a hydra field, or a Wikidata property code
SIGNS = ("name", "prop", "link", "key", "wikidata")
# the keys _check and _met read, described once (archive/rulekeys.py): an archetype, then each of its signs. `opts` named
# "schemas" or "roles" are filled by the page from the archive's types and geo.yaml roles.
DESC = {"*": [rk.key("label", "name"), rk.key("icon", "icon"), rk.key("colour", "colour", "Colour", "Look"),
              rk.key("schema", "multi", "Schema", "Match", opts="schemas", always=True),
              rk.key("signs", "signs", "Signs", "Match", always=True),
              rk.key("fit", "number", "Fit", "Match", step=5, unit="%", default=FIT, always=True),
              rk.key("geometry", "enum", "Geometry", "Atlas", opts=[(g, g.capitalize()) for g in GEOMETRIES]),
              rk.key("multi", "toggle", "Multi", "Atlas", text="Several of them"),
              rk.key("osm", "pair", "OSM", "Atlas"), rk.key("aspect", "select", "Aspect", "Atlas", opts="roles", default="seat"),
              rk.key("rarity", "level", "Rarity", "Rarity"), rk.key("rarity_reason", "text", "Reason", "Rarity"),
              rk.key("show", "text", "Show", "Rarity")],
        "*.signs.*": [rk.key(s, "hidden") for s in (*SIGNS, "value", "to", "min", "weight")]}
READS = rk.reads(DESC)


class ArchetypeError(ValueError):
    pass


def files(root) -> list[Path]:
    """The definition files read, first wins."""
    out = []
    if root:
        out += [Path(root) / OWN, Path(root) / backdrop.BACKDROP / "archetypes.yaml"]
    if root:
        out += packages.files(root, "archetypes")           # installed packages, lock order
    out += [userdirs.config_dir() / "archetypes.yaml", SHIPPED]
    return [f for f in out if f.is_file()]


def _check(aid: str, d, where: Path) -> dict:
    say = lambda msg: ArchetypeError(f"{where}: {aid}: {msg}")
    if not ID.fullmatch(str(aid)):
        raise ArchetypeError(f"{where}: an archetype id is lowercase letters, digits and -: {aid!r}")
    if not isinstance(d, dict):
        raise say("a mapping of label, icon, colour, schema, fit, signs")
    schema = d.get("schema") or []
    schema = [schema] if isinstance(schema, str) else schema
    if not schema or not all(isinstance(s, str) for s in schema):
        raise say("schema: one schema or a list of them")
    signs = d.get("signs") or []
    if not isinstance(signs, list) or not signs:
        raise say("signs: a list of at least one sign")
    out = []
    for s in signs:
        kinds = [k for k in SIGNS if k in (s if isinstance(s, dict) else {})]
        if len(kinds) != 1:
            raise say(f"each sign is one of {', '.join(SIGNS)}: {s!r}")
        k = kinds[0]
        if k == "name":
            try:
                re.compile(str(s["name"]))
            except re.error as exc:
                raise say(f"name: not a pattern: {exc}") from None
        if k == "wikidata" and not (isinstance(s["wikidata"], dict) and all(re.fullmatch(r"P\d+", str(p)) for p in s["wikidata"])):
            raise say("wikidata: a mapping of property (P31) to a list of items (Q5) or `any`")
        w = s.get("weight", 1)
        if not isinstance(w, (int, float)) or w <= 0:
            raise say("weight: a number above 0")
        out.append({**s, "kind": k, "weight": w})
    colour = str(d.get("colour") or "")
    if colour and not COLOUR.fullmatch(colour):
        raise say("colour: #rrggbb")
    fit = d.get("fit", FIT)
    if not isinstance(fit, (int, float)) or not 0 < fit <= 100:
        raise say("fit: a score from 1 to 100")
    geometry = d.get("geometry")
    if geometry is not None and geometry not in GEOMETRIES:
        raise say(f"geometry: one of {', '.join(GEOMETRIES)}")
    multi = d.get("multi", False)
    if not isinstance(multi, bool) or multi and not geometry:
        raise say("multi: true or false, and only with a geometry")
    osm = d.get("osm") or {}
    if not isinstance(osm, dict) or not all(isinstance(k, str) and k and isinstance(v, (str, int)) and str(v) for k, v in osm.items()):
        raise say("osm: a mapping of an OSM key to its value, such as {aeroway: aerodrome}")
    if osm and not geometry:
        raise say("osm: only with a geometry")
    aspect = d.get("aspect")
    if aspect is not None and not (isinstance(aspect, str) and ASPECT.fullmatch(aspect)):
        raise say("aspect: a role name such as seat")
    rarity = d.get("rarity")
    if rarity is not None and (isinstance(rarity, bool) or rarity not in rlayer.LEVELS):
        raise say(f"rarity: a level from {rlayer.LEVELS[0]} to {rlayer.LEVELS[-1]}")
    reason = d.get("rarity_reason")
    if rarity is not None and not (isinstance(reason, str) and reason.strip()):
        raise say("rarity_reason: a rarity needs its reason, one line (why this level)")
    if rarity is None and reason is not None:
        raise say("rarity_reason: only with a rarity")
    show = d.get("show")
    if show is not None and not (isinstance(show, str) and SHOW.fullmatch(show)):
        raise say("show: one field, a hydra property name or a Wikidata property code (P39)")
    return {"label": str(d.get("label") or aid), "icon": str(d.get("icon") or ""), "colour": colour,
            "schema": list(schema), "fit": fit, "signs": out, "geometry": geometry or "", "multi": multi,
            "osm": {k: str(v) for k, v in osm.items()}, "aspect": aspect or "", "rarity": rarity, "rarity_reason": str(reason or "").strip(), "show": show or ""}


def definitions(root=None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for f in files(root):
        doc = yamlcache.load(f) or {}                      # kept while the file is unchanged: a page asks for these once per collection
        if not isinstance(doc, dict):
            raise ArchetypeError(f"{f}: a mapping of archetype id to its definition")
        for aid, d in doc.items():
            if aid not in out:
                out[aid] = {**_check(aid, d, f), "from": str(f)}
    return out


# ---- decisions: by H body, in the universe ----

def decisions(root) -> dict[str, dict[str, str]]:
    """{H body: {archetype id: yes|no}} from the `arc-H-<body>` lines of universe/review/verdicts.yaml; a merged
    entry's answers joined under the body that holds it now (its own answer wins)."""
    f = Path(root) / DECISIONS
    doc = (yamlcache.parse_kept(f.read_text(encoding="utf-8")) or {}) if f.is_file() else {}      # once per distinct text: a page asks per collection
    return redirects.folded(root, {str(k)[len(KEY):]: {str(a): str(v) for a, v in x.items() if v in ("yes", "no")}
            for k, x in (doc.items() if isinstance(doc, dict) else ())
            if str(k).startswith(KEY) and isinstance(x, dict)})


def decide(root, body: str, aid: str, choice: str) -> str:
    """Record that an entry is (yes) or is not (no) of an archetype, or forget it (clear)."""
    if choice not in ("yes", "no", "clear"):
        raise ArchetypeError("an archetype decision is yes, no or clear")
    if aid not in definitions(root):
        raise ArchetypeError(f"no archetype {aid!r}")
    body = keeping.keep(root, body, by="archetype")
    mine = dict(decisions(root).get(body) or {})
    if choice == "clear":
        mine.pop(aid, None)
    else:
        mine[aid] = choice
    layer.set_pin(root, KEY + body, dict(sorted(mine.items())) or None)
    for b in redirects.gathered(root, body)[1:]:         # a merged entry's answers were read into `mine`: kept here now
        if b in _raw(root):
            layer.set_pin(root, KEY + b, None)
    return f"{body}: {aid} {choice}"


def _raw(root) -> set[str]:
    """The bodies an `arc-H-` line is written under (not folded)."""
    f = Path(root) / DECISIONS
    doc = (yamlcache.parse_kept(f.read_text(encoding="utf-8")) or {}) if f.is_file() else {}
    return {str(k)[len(KEY):] for k in (doc if isinstance(doc, dict) else ()) if str(k).startswith(KEY)}


# ---- measuring ----

def _wikidata_item(root, qid: str, cache: dict) -> dict | None:
    if qid not in cache:
        f = Path(root) / layout.CACHE_DIR / "wikidata" / "items" / f"{qid}.json"
        try:
            cache[qid] = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
        except (OSError, ValueError):
            cache[qid] = None
    return cache[qid]


def _claim_ids(item: dict, pid: str) -> set[str]:
    out = set()
    for c in (item.get("claims") or {}).get(pid) or ():
        v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        out.add(v.get("id") if isinstance(v, dict) else str(v))
    return out


def facts(p: dict) -> dict:
    """What measuring reads from a built page: names, field values, links, keys, Wikidata id."""
    props: dict[str, list[str]] = {}
    for row in p.get("infobox") or ():
        props.setdefault(row["prop"], []).extend(str(v.get("value") or v.get("h") or "") for v in row.get("values") or ())
    keys = {}
    for k in p.get("keys") or ():
        keys.setdefault(str(k.get("ns")), []).append(str(k.get("key")))
    qids = [*keys.get("wikidata", []), *props.get("wikidataId", [])]
    return {"names": [p.get("title") or "", *(p.get("aliases") or ())], "schema": p.get("schema") or "",
            "props": props, "links": [(r.get("edge"), r.get("other")) for r in p.get("relations") or ()],
            "keys": keys, "qid": next((q for q in qids if re.fullmatch(r"Q\d+", q)), None)}


def _of(schema: str, wanted: list[str]) -> bool:
    try:
        chain = hschema.ancestors(schema) or (schema,)
    except Exception:                                        # a schema the model does not know (Place, GeoLink)
        chain = (schema,)
    return any(w in chain for w in wanted)


def _met(root, s: dict, f: dict, fitting: dict, cache: dict) -> bool:
    k = s["kind"]
    if k == "name":
        rx = re.compile(str(s["name"]), re.I)
        return any(rx.search(n) for n in f["names"] if n)
    if k == "prop":
        vals = [v for v in f["props"].get(str(s["prop"])) or () if v]
        if "value" in s:
            rx = re.compile(str(s["value"]), re.I)
            return any(rx.search(v) for v in vals)
        return bool(vals)
    if k == "key":
        return bool(f["keys"].get(str(s["key"])))
    if k == "link":
        edges = {s["link"]} if isinstance(s["link"], str) else set(s["link"])
        hits = [o for e, o in f["links"] if e in edges]
        if s.get("to"):
            hits = [o for o in hits if s["to"] in fitting.get(o, ())]
        return len(hits) >= int(s.get("min", 1))
    if k == "wikidata":
        item = _wikidata_item(root, f["qid"], cache) if f["qid"] else None
        if not item:
            return False
        for pid, want in s["wikidata"].items():
            got = _claim_ids(item, str(pid))
            if want == "any" and got or isinstance(want, list) and got & {str(q) for q in want}:
                return True
        return False
    return False


def measure(root, pages: dict, defs: dict | None = None) -> dict[str, dict[str, dict]]:
    """Every page of a measured schema against every archetype that lists its schema. A sign naming another
    archetype (`to:`) reads the first pass's fits, so an officer is measured against the services that fit."""
    defs = definitions(root) if defs is None else defs
    said = decisions(root)
    cache: dict = {}
    F = {b: facts(p) for b, p in pages.items()}
    out: dict[str, dict[str, dict]] = {}
    fitting: dict[str, set] = {}
    of: dict = {}                                            # (schema, archetype) -> does it apply: asked per page otherwise
    for rnd in (0, 1):
        out = {}
        for b, f in F.items():
            for aid, d in defs.items():
                k = (f["schema"], aid)
                if k not in of:
                    of[k] = _of(f["schema"], d["schema"])
                if not of[k]:
                    continue
                met = [i for i, s in enumerate(d["signs"]) if (rnd or not s.get("to")) and _met(root, s, f, fitting, cache)]
                # a Wikidata sign on an entry with no Wikidata item read is unknown, not missing: left out
                wd = bool(f["qid"] and _wikidata_item(root, f["qid"], cache))
                unknown = [i for i, s in enumerate(d["signs"]) if s["kind"] == "wikidata" and not wd]
                total = sum(s["weight"] for i, s in enumerate(d["signs"]) if i not in unknown)
                score = round(100 * sum(d["signs"][i]["weight"] for i in met) / total) if total else 0
                v = (said.get(b) or {}).get(aid, "")
                if score or v:
                    out.setdefault(b, {})[aid] = {"score": score, "met": met, "unknown": unknown, "said": v}
        fitting = fits(out, defs)
        if not any(s.get("to") for d in defs.values() for s in d["signs"]):
            break
    return out


def fits(measured: dict, defs: dict) -> dict[str, list[str]]:
    out = {}
    for b, by in measured.items():
        got = [a for a, x in by.items() if x["said"] == "yes" or x["said"] != "no" and x["score"] >= defs[a]["fit"]]
        if got:
            out[b] = sorted(got, key=lambda a: -by[a]["score"])
    return out


def explain(d: dict, i: int, defs: dict | None = None) -> str:
    s = d["signs"][i]
    k = s["kind"]
    if k == "name":
        words = [re.sub(r"\\b|[\\^$?()]", "", w) for w in str(s["name"]).split("|")]
        return "name says " + ", ".join(words[:4]) + ("…" if len(words) > 4 else "")
    if k == "prop":
        return f"{s['prop']} " + (f"matches {s['value']}" if "value" in s else "is stated")
    if k == "key":
        return f"has {article(s['key'] + ' key')}"
    if k == "link":
        e = s["link"] if isinstance(s["link"], str) else " or ".join(s["link"])
        return (f"at least {s['min']} " if s.get("min", 1) > 1 else "") + f"{e} link" + (f" to: {((defs or {}).get(s['to']) or {}).get('label', s['to'])}" if s.get("to") else "")
    if k == "wikidata":
        return "Wikidata " + "; ".join(f"{p} = {' or '.join(v) if isinstance(v, list) else v}" for p, v in s["wikidata"].items())
    return k


def report(root, pages: dict, aid: str | None = None) -> list[dict]:
    """Rows for the CLI and the Review page: entry, archetype, score, what it showed and what it lacked."""
    defs = definitions(root)
    rows = []
    for b, by in measure(root, pages, defs).items():
        for a, x in by.items():
            if aid and a != aid:
                continue
            d = defs[a]
            rows.append({"body": b, "title": pages[b].get("title") or b, "archetype": a, "label": d["label"],
                         "score": x["score"], "fit": d["fit"], "said": x["said"],
                         "met": [explain(d, i, defs) for i in x["met"]],
                         "lacks": [explain(d, i, defs) for i in range(len(d["signs"]))
                                   if i not in x["met"] and i not in x["unknown"]]})
    return sorted(rows, key=lambda r: (r["archetype"], -r["score"], r["title"]))
