"""query.py — the words `claims` and `node find` take: types and search terms,
in any order.

    hydra-ctl claims person tikrit
    hydra-ctl node find tikrit Person
    hydra-ctl claims "wallace wright" --type person

A word that names an FtM schema, in any capitalisation (`person`, `Person`,
`PERSON`), keeps that type and its subtypes; several such words keep any of
them. `--type` does the same and is just as forgiving. Every other word is
part of the search, joined in order: `claims wallace wright` and
`claims "wallace wright"` look for the same thing. To search for a word that is
also a type name (`event`), quote it together with another word.

The search matches a node's names first (see each command for its ranking),
then the values of its other fields: `tikrit` finds a person whose
`birthPlace` is "Tikrit". How far it looks is the search mode: `all` (the
default), `no-text` (not free-text fields: notes, description, summary...) or
`names` (names and ids only). `--no-text` and `--names` set it for one command,
`search:` in hydra.yaml for the archive."""
from __future__ import annotations

import difflib
import json
from pathlib import Path

from hydra.schema import loader as schema
from hydra.archive import layout, yamlcache
from hydra.identity import types

SEARCH = ("all", "no-text", "names")


def add_search_flags(ap) -> None:
    """`--names` / `--no-text` on a command that searches."""
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--names", action="store_true", help="search names and ids only")
    g.add_argument("--no-text", action="store_true", help="search every field but free text (notes, description...)")


def search_mode(root, a=None) -> str:
    """The search mode: the command's flag, else `search:` in hydra.yaml, else `all`."""
    if a is not None and getattr(a, "names", False):
        return "names"
    if a is not None and getattr(a, "no_text", False):
        return "no-text"
    p = Path(root) / layout.MANIFEST
    doc = (yamlcache.load(p) or {}) if p.is_file() else {}
    got = doc.get("search") if isinstance(doc, dict) else None
    return got if got in SEARCH else "all"


def schema_named(word: str) -> str | None:
    """The schema `word` names, ignoring capitalisation, or None (schema loaded)."""
    if word in schema.SCHEMA:
        return word
    low = word.lower()
    return next((s for s in schema.SCHEMA if s.lower() == low), None)


def split(words, given_type: str = "") -> tuple[list[str], str]:
    """-> (the types asked for, the search text). `given_type` is `--type`'s value."""
    kinds, terms = [], []
    if given_type:
        kind = schema_named(given_type)
        if not kind:
            raise SystemExit(f"hydra: no schema '{given_type}'")
        kinds.append(kind)
    for w in words:
        kind = schema_named(w) if " " not in w else None
        if kind:
            kinds.append(kind)
        else:
            terms.append(w)
    return list(dict.fromkeys(kinds)), " ".join(terms).strip()


def of_type(node_schema: str, kinds: list[str]) -> bool:
    return not kinds or any(schema.is_a(node_schema or "", k) for k in kinds)


def text_fields(props: dict, schema_name: str, skip=(), free_text: bool = True) -> list[str]:
    """The properties a search reads: all but `skip` and links (an entity-typed
    value points at another record; it says nothing about this one), and with
    `free_text=False` not the free-text ones (FtM type `text`)."""
    pdefs = schema.resolve(schema_name)["props"] if schema_name in schema.SCHEMA else {}
    kind = lambda p: (pdefs.get(p) or {}).get("type")
    return [p for p in sorted(props) if p not in skip and kind(p) != "entity" and (free_text or kind(p) != "text")]


def field_hit(props: dict, text: str, skip=(), schema_name: str = "", free_text: bool = True) -> tuple[str, str] | None:
    """(property, value) of the first field value holding every word of `text`
    (case, accents and punctuation ignored); names in `skip`, and links, left out."""
    _, qw = types.name_key(text)
    if not qw:
        return None
    for p in text_fields(props, schema_name, skip, free_text):
        for v in props.get(p) or []:
            if isinstance(v, str) and qw <= types.name_key(v)[1]:
                return p, v
    return None


# ---- node find: one value in, the closest nodes out (moved from cli/node.py, plans/imports.md I2b: check_records
# looks for an entity already in the archive by name, and the engine may not import the CLI)

NAMES = ("name", "alias", "weakAlias", "previousName")


def score_node(n: dict, q: str, prop_types: dict, field: str = "any", search: str = "all") -> tuple[float, str, str]:
    """(score, field, value) of the node's best match for query `q`; `search`
    (SEARCH) narrows `any`: `names` to names and ids, `no-text` to every
    field but free text."""
    if search == "names" and field == "any":
        return max(score_node(n, q, prop_types, "name"), score_node(n, q, prop_types, "id"), key=lambda x: x[0])
    best = (0.0, "", "")
    qn, qw = types.name_key(q)
    props = n.get("props") or {}
    if field in ("any", "name") and qn:
        for p in NAMES:
            for v in props.get(p) or []:
                vn, vw = types.name_key(v)
                if not vn:
                    continue
                if vn == qn:
                    s = 1.0
                elif qw and qw <= vw:
                    s = 0.9 + 0.1 * len(qw) / len(vw)
                else:
                    s = _words_score(qw, vw)
                if s > best[0]:
                    best = (s, p, v)
    if field in ("any", "identifier"):
        for p, vals in props.items():
            t = prop_types.get(p)
            if t in types.EXACT_TYPES:
                norm = types.NORMALIZERS[t]
                if norm(q) and any(norm(v) == norm(q) for v in vals):
                    return 1.0, p, next(v for v in vals if norm(v) == norm(q))
    if field in ("any", "value") and qn and best[0] < 0.8:
        for p in sorted(props):
            if p in NAMES or prop_types.get(p) in types.EXACT_TYPES or prop_types.get(p) == "entity":
                continue
            if search == "no-text" and prop_types.get(p) == "text":
                continue
            for v in props.get(p) or []:
                if not isinstance(v, str):
                    continue
                vn, vw = types.name_key(v)
                s = 0.8 if vn == qn else 0.75 if qw and qw <= vw else 0.0
                if s > best[0]:
                    best = (s, p, v)
    if field in ("any", "id") and len(q) >= 3:
        ql = q.lower()
        for rid in [n.get("id", "")] + list(n.get("referents") or []):
            target = rid.lower() if ":" in ql else rid.lower().split(":", 1)[-1]   # the prefix is not the id
            if ql == target:
                return 1.0, "id", rid
            if ql in target and best[0] < 0.85:
                best = (0.85, "id", rid)
    return best


def _words_score(qw: frozenset, vw: frozenset) -> float:
    """Word-by-word closeness: each query word against its closest word in the
    value (difflib), averaged; extra words in the value cost a little."""
    if not qw or not vw:
        return 0.0
    each = [max(difflib.SequenceMatcher(None, q, v).ratio() for v in vw) for q in qw]
    return sum(each) / len(each) * (0.85 + 0.15 * min(1.0, len(qw) / len(vw)))


def find(root, q: str, kind="", field: str = "any", limit: int = 10,
         min_score: float = 0.6, read: str = "declared", search: str = "all") -> list[dict]:
    """`kind`: one schema name or a list of them (any capitalisation)."""
    root = Path(root)
    p = root / layout.READS[read]
    if not p.is_file():
        raise SystemExit(f"hydra: {p} not found; build the archive first")
    ir = json.loads(p.read_text(encoding="utf-8"))
    nodes, ptypes = ir.get("nodes") or {}, ir.get("prop_types") or {}
    kinds = [kind] if isinstance(kind, str) and kind else list(kind or [])
    if kinds:
        schema.ensure_for(root)
        kinds, _ = split(kinds)
    hits = []
    for rid, n in nodes.items():
        if not of_type(n.get("schema", ""), kinds):
            continue
        s, f, v = score_node(n, q, ptypes, field, search)
        if s >= min_score:
            parent = nodes.get(n.get("pid") or "") or {}
            hits.append({"score": round(s, 3), "id": rid, "caption": n.get("caption"),
                         "schema": n.get("schema"), "position": n.get("position"),
                         "parent": parent.get("caption"), "matched": {"field": f, "value": v}})
    hits.sort(key=lambda h: (-h["score"], str(h["caption"]).lower(), h["id"]))
    return hits[:limit] if limit else hits


def match(nodes: dict, text: str, kinds=(), exact: bool = False, fields: bool = True,
          free_text: bool = True) -> list[str]:
    """Node ids for the search `text`, best first: an id or a merged-in id, then an
    equal name, then names holding all its words (fewest extra words first), then
    names with a word starting each of its words (3 letters or more), then
    any other field holding them (with `exact`: equal to it; `fields=False`: not
    searched). Link fields are never searched: they name other records."""
    kinds = [kinds] if isinstance(kinds, str) and kinds else list(kinds or [])
    qn, qw = types.name_key(text)
    hits = []
    for rid, n in nodes.items():
        if not of_type(n.get("schema", ""), kinds):
            continue
        if text == rid or text in (n.get("referents") or []):
            hits.append((0, 0, rid))
            continue
        best = None
        for p in NAMES:
            for v in (n.get("props") or {}).get(p) or []:
                vn, vw = types.name_key(v)
                if vn and vn == qn:
                    best = (1, 0)
                elif not exact and qw and qw <= vw and (best is None or best > (2, len(vw - qw))):
                    best = best if best and best[0] == 1 else (2, len(vw - qw))
                elif (not exact and qw and all(len(q) >= 3 and any(w.startswith(q) for w in vw) for q in qw)
                      and (best is None or best > (2.5, len(vw)))):
                    best = (2.5, len(vw))                 # "gid" starts "gideon": a name, after whole words
        if not best and fields:
            props, sname = n.get("props") or {}, n.get("schema", "")
            hit = (next(((p, v) for p in text_fields(props, sname, NAMES, free_text) for v in props[p]
                         if isinstance(v, str) and types.name_key(v)[0] == qn), None) if exact
                   else field_hit(props, text, skip=NAMES, schema_name=sname, free_text=free_text))
            if hit:
                best = (3, 0)
        if best:
            hits.append((*best, rid))
    return [rid for *_, rid in sorted(hits, key=lambda h: (h[0], h[1], h[2]))]
