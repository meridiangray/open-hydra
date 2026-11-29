"""card.py: the shape card every engine flow's judge prompt carries, put together by code from hydra's own definitions
(no prose of its own), and the tie types the checks accept, read from the same definitions so the two never disagree.

For the types in play (the schemas of the chunk's records):
    1. Fields: each type's properties worth filling in (`schema/propgroups.py`'s `common`, the Labels "+ Field" list),
       without the ones a source cannot state (identifiers, contact details, the app's own fields).
    2. Links: the edge schemas that can join two types in play (`propgroups.relations`), each end with its label and
       range, and the edge's own fields with their labels (the schema files).
    3. Archetypes: those whose `schema` is a type in play (`shape/archetypes.definitions`: archive, packages, machine,
       shipped), with their signs.
    4. Words: the archive's vocabularies that apply (`schema/vocab`, `schema/kinship`, the positions it declares,
       `capacity.yaml`).

    card(root, types, cache) -> str            the card's text (each type's part made once per run, kept in `cache`)
    ties(types) -> {edge: {from, to, role}}    the links a flow may write between those types: what the check accepts
"""
from __future__ import annotations

from pathlib import Path

from hydra.archive import layout, resources, yamlcache
from hydra.schema import kinship, loader as schema, propgroups, vocab
from hydra.shape import archetypes as A

LEAVE = {"email", "phone", "website", "sourceUrl", "keywords", "notes", "summary", "description", "alias", "address",
         "weakAlias", "previousName", "name", "sources", "upstream", "proof", "publisher", "recordId"}
UNSTATED = ("Identifiers", "Online")                 # propgroups groups no source sentence states
ROLE = ("role", "relationship")                      # an edge's word for the tie, when it has one
SIGN_CHARS = 70


def _types(types) -> list[str]:
    return sorted({t for t in types if t in schema.SCHEMA})


def names(t: str) -> list[str]:
    """Every property of type `t` a source can state, through its whole `extends` chain and the archive's extensions
    (schema.resolve, as the schema checks read it): the Labels "+ Field" list's own first, then the rest. An edge's two
    ends are left out (they are the tie itself). What the card shows and what the checks accept."""
    if t not in schema.SCHEMA:
        return []
    pdefs = schema.resolve(t)["props"]
    edge = schema.SCHEMA[t].get("edge") or {}
    first = [p for p in [*(propgroups.COMMON.get(t) or ()), *schema.SCHEMA[t]["featured"]] if p in pdefs]
    out = []
    for p in dict.fromkeys([*first, *sorted(pdefs)]):
        d = pdefs[p]
        if p in LEAVE or d.get("hidden") or p in (edge.get("source"), edge.get("target")) \
                or propgroups.group_of(p, d["type"]) in UNSTATED:
            continue
        out.append(p)
    return out


def fields(t: str) -> list[str]:
    """`prop (Label)` for each of `names(t)` (`prop (Label: a Range)` for a link to another record)."""
    if t not in schema.SCHEMA:
        return []
    pdefs = schema.resolve(t)["props"]
    return [f"{p} ({pdefs[p]['label']}" + (f": a {pdefs[p]['range']}" if pdefs[p].get("range") else "") + ")" for p in names(t)]


def edges(types) -> dict[str, dict]:
    """{edge schema: {from, to, from_range, to_range}} for each edge whose two ends a type in play can hold."""
    ts = _types(types)
    out = {}
    for t in ts:
        for _label, edge, other, _code, side in propgroups.relations(t):
            if edge in out or not any(schema.is_a(u, other) for u in ts):
                continue
            e = schema.SCHEMA[edge]["edge"]
            pdefs = schema.resolve(edge)["props"]
            out[edge] = {"from": e["source"], "to": e["target"], "from_range": pdefs[e["source"]].get("range") or "",
                         "to_range": pdefs[e["target"]].get("range") or ""}
    return out


def ties(types) -> dict[str, dict]:
    """The tie types a flow may write between the types in play, as its checks read them: {edge: {from, to, role}}."""
    out = {}
    for edge, e in edges(types).items():
        own = schema.resolve(edge)["props"]
        out[edge] = {"from": e["from"], "to": e["to"], "role": next((r for r in ROLE if r in own), None)}
    return out


def link_line(edge: str) -> str:
    """`Ownership: owner (Owner: a LegalEntity) -> asset (Asset: an Asset); sharesCount (Number of shares), ...`."""
    s = schema.SCHEMA[edge]
    pdefs = schema.resolve(edge)["props"]
    e = s["edge"]
    end = lambda p: f"{p} ({pdefs[p]['label']}: a {pdefs[p].get('range') or 'Thing'})"
    keys = names(edge)                                   # inherited too: Membership's role, status, dates
    return f"{edge}: {end(e['source'])} -> {end(e['target'])}" + (f"; {', '.join(keys)}" if keys else "")


def archetypes(root, t: str) -> list[str]:
    """`Railroad: name ~ rail(road|way)s?..., link Employment` for each archetype of type `t`."""
    try:
        defs = A.definitions(root)
    except A.ArchetypeError:
        return []
    out = []
    for aid, d in defs.items():
        if t not in d["schema"]:
            continue
        signs = []
        for s in d["signs"]:
            if s["kind"] in ("wikidata", "key"):             # item and key codes tell a reader of the text nothing
                continue
            v = s[s["kind"]]
            v = ", ".join(map(str, v)) if isinstance(v, list) else ", ".join(f"{k}={x}" for k, x in v.items()) if isinstance(v, dict) else str(v)
            signs.append(f"{s['kind']} {v}"[:SIGN_CHARS])
        out.append(f"{d['label']}: " + "; ".join(signs))
    return out


def words(root, edges_in_play) -> list[str]:
    """The archive's vocabularies for the links and types in play: kinship words, status and capacity words, the
    positions it declares, when an office makes an interest someone's own (capacity.yaml)."""
    out = []
    names = set(edges_in_play)
    if "Family" in names:
        k = kinship.load(root)
        if k.words:
            out.append("Family relationship: " + ", ".join(f"{w} ({v.get('is')})" for w, v in k.words.items() if v.get("is")))
    for name, v in vocab.load(root).items():
        hits = [a for a in v["applies_to"] if any(schema.is_a(n, a.split(".")[0]) for n in names)]
        if hits and v["values"]:
            out.append(f"{name} ({', '.join(hits)}): " + ", ".join(v["values"]))
    pos = Path(root) / layout.POSITIONS
    doc = (yamlcache.load(pos) or {}) if yamlcache.is_file(pos) else {}
    if isinstance(doc, dict) and doc:
        out.append("Positions: " + "; ".join(f"{p}" + (f" (also {', '.join(map(str, (d or {}).get('titles') or []))})"
                                                        if (d or {}).get("titles") else "") for p, d in doc.items()))
    cap = Path(root) / layout.CAPACITY
    cap = cap if cap.is_file() else resources.TEMPLATE / layout.CAPACITY
    doc = (yamlcache.load(cap) or {}) if yamlcache.is_file(cap) else {}
    for k, v in (doc.items() if isinstance(doc, dict) else ()):
        if isinstance(v, dict) and set(v.get("via") or ()) & names:
            out.append(f"Capacity {k}: via {', '.join(v['via'])}" + (f" ({v['mark']})" if v.get("mark") else ""))
    return out


def card(root, types, cache: dict | None = None) -> str:
    """The shape card for the types in play: Fields and Archetypes per type (each made once, kept in `cache`), then the
    Links among them and the Words that apply."""
    cache = cache if cache is not None else {}
    ts = _types(types)
    ents = [t for t in ts if not schema.SCHEMA[t].get("edge") and (fields(t) or archetypes(root, t))]
    lines, shown = ["Fields:"], set()
    for t in ents:
        if ("type", t) not in cache:
            cache[("type", t)] = (f"- {t}: {', '.join(shown_names(t))}" if names(t) else f"- {t}", archetypes(root, t))
        head, arch = cache[("type", t)]
        lines += [head] + [f"  archetype {x}" for x in arch if x not in shown]     # an archetype of two types: once
        shown |= set(arch)
    es = edges(ts)
    lines.append("Links:")
    for e in sorted(es):
        if ("edge", e) not in cache:
            cache[("edge", e)] = f"- {link_line(e)}"
        lines.append(cache[("edge", e)])
    key = ("words", tuple(sorted(es)))
    if key not in cache:
        cache[key] = words(root, es)
    if cache[key]:
        lines += ["Words:"] + [f"- {w}" for w in cache[key]]
    return "\n".join(lines)


def shown_names(t: str) -> list[str]:
    """`names(t)` as the card lists them: a link to another record with the kind it takes (`parent: a Place`)."""
    pdefs = schema.resolve(t)["props"]
    return [f"{p}: a {pdefs[p]['range']}" if pdefs[p].get("range") else p for p in names(t)]
