"""api/records.py — checking records, saving them with their source, and amending a saved collection.

Moved from hydra-mcp's `core` (check_records, ingest, storable) and `agent` (amend_records), plans/imports.md I2b;
`hydra_mcp.core` and `hydra_mcp.agent` keep every name as a re-export.

    check_records(root, records, collection=None, link_by="id", source=None) -> report   (writes nothing)
    ingest(root, records, source, collection=None, replace=False, ...)        -> what was saved (`save`)
    amend_records(root, collection, records=None, remove=None, ...)           -> preview, or what was changed
    registry operations: `check_records` (a read) and `amend_records` (a write, through the pipeline)

**Functional core, imperative shell** (imports.md §2b item 2). The check itself is `check(recs, seen, link_by)`: data
in, data out, no file read. Everything it needs from the archive is read first, by `look(root, recs, collection,
source)`, into one `Seen` (the ids in use, the declared nodes, the universe rows, the kept sources and their texts,
the citation rows...), plus two lookups it asks per record (`route_extras`, the name search for possible duplicates).
`amended(...)` is the pure part of an amend: which records change, which are added, what basis and qualifiers each
keeps. The functions that read and write files sit below them.

What an ingestion writes, and so what undoing it means:
  collections/<collection>.json                   the records
  .hydra/sources/entries/<collection>.json        the source: one document naming the evidence
      (a pasted text keeps it in bodyText; a file keeps fileName/mimeType/contentHash plus
      what extracted the text and the sha1 of that extraction, so re-extraction can be compared)
  .hydra/sources/files/<collection>/<file>        the original file, when the source is one
Every entity cites that document in `sources`, so each value traces back to the
text it came from (`hydra-ctl claims`, `hydra-ctl sources`). An entity already in
the archive that the text names is cited too, by a record with its exact name and
type, which hydra recognizes as the same entity. Relationships have no `sources`
field in FtM: they trace back through their collection, their `sourceUrl` and their citation rows (a relationship's
`notes` are checked against those sources' text). Delete what it wrote and
rebuild to undo it. A later ingestion can cite an earlier source by its id
(`source: {"id": ...}`) and then writes only its collection.

**Basis** (`_meta.basis`, {property: state}): a record gives it as `basis` or `_meta.basis`. On an amend, a value given
again keeps the state it had; `basis: {"birthDate": null}` removes that property's state (a state is never removed
by leaving it out). After a save or an amend, the `source` and `log` hooks are told (hydra.api.hooks)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from hydra.build import run as build
from hydra.records import collectionops, query
from hydra.sources import citations as hcite, provenance
from hydra.schema import dates, loader as schema, standards, vocab
from hydra.archive import collections_io, history, layout, manifest, resources
from hydra.schema import keys as hkeys
from hydra.schema import props as hprops
from hydra.api import files as _files
from hydra.api import hooks, mint
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError, IngestError
from hydra.api.pipeline import Plan
from hydra.api.registry import operation
from hydra.api.sources import (AGENT, SOURCE_FILES, find_entry, load_records, new_source, resolve_file,
                               short_quote, source_entries, text_of, verbatim)
from hydra.api.sources import existing_source as _existing_source
from hydra.identity import types
from hydra.shape import rules
from hydra.universe import hid, layer
from hydra.universe import review as ureview

NAME_PROPS = ("name", "alias", "weakAlias", "previousName")
IMAGE_FIELDS = ("thumb", "portrait", "logo", "badge", "badges", "icon")
SLUG = re.compile(r"[^a-z0-9]+")
VALID_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
FACT_PROPS = ("birthDate", "deathDate", "nationality", "country", "position", "gender", "jurisdiction",
              "incorporationDate", "organization")


# ---- the pure core: data in, data out ----------------------------------------------------------------------------

def _slug(text: str) -> str:
    return SLUG.sub("-", types.norm_text(text)).strip("-")[:40] or "x"


def _values(v) -> list[str]:
    vals = v if isinstance(v, list) else [v]
    return [str(x).strip() for x in vals if x is not None and str(x).strip()]


def normalize(records: list[dict], taken_ids=()) -> list[dict]:
    """Records as hydra writes them: `{id, schema, properties: {prop: [str]}}`, with
    a minted id (`per-` and ten random characters, see mint.py) when none is given,
    never one the archive already uses (`taken_ids`). A schema that cannot be minted
    (unknown, abstract, no code) gets a placeholder; `check_records` reports the schema.
    A basis state given as null is dropped (on an amend it removes the state; see the module docstring)."""
    out, taken = [], set(taken_ids)
    for r in records or []:
        if not isinstance(r, dict):
            raise IngestError("each record must be an object with `schema` and `properties`")
        props = {p: _values(v) for p, v in (r.get("properties") or {}).items()}
        props = {p: v for p, v in props.items() if v}
        rid = str(r.get("id") or "").strip()
        if not rid:
            try:
                rid = mint.mint_id(str(r.get("schema") or "").strip(), taken)
            except mint.MintError:
                rid = f"unmintable_{len(out) + 1}"
        taken.add(rid)
        rec = {"id": rid, "schema": str(r.get("schema") or "").strip(), "properties": props}
        if isinstance(r.get("_meta"), dict) and r["_meta"]:     # a saved record's qualifiers (`approx`) stay
            rec["_meta"] = json.loads(json.dumps(r["_meta"]))
        given = basis_of(r)
        if isinstance(given, dict) and any(v is None for v in given.values()):
            given = {p: st for p, st in given.items() if st is not None} or None
            if given is None:
                rec.get("_meta", {}).pop("basis", None)
                if "_meta" in rec and not rec["_meta"]:
                    rec.pop("_meta")
        if given is not None:                                   # `basis` on the record is `_meta.basis`, as the app writes it
            rec.setdefault("_meta", {})["basis"] = given
        out.append(rec)
    return out


def basis_of(r: dict):
    """The `basis` a record gives: its `_meta.basis` and its top-level `basis` together (the top one wins), or
    None when it gives none. Not checked here: `basis_errors` does that. A state given as null stays null here (an
    amend reads it as "remove this state")."""
    meta = (r.get("_meta") or {}).get("basis") if isinstance(r.get("_meta"), dict) else None
    top = r.get("basis")
    if top is None:
        return json.loads(json.dumps(meta)) if meta is not None else None
    if isinstance(top, dict) and isinstance(meta, dict):
        return json.loads(json.dumps({**meta, **top}))
    return json.loads(json.dumps(top))


def basis_errors(rid: str, props: dict, basis) -> list[str]:
    """What is wrong with a record's `basis` ({property: state}, kept as `_meta.basis`): a state the app does not
    know (hydra.sources.provenance.STATES), or a property the record does not hold."""
    if basis is None:
        return []
    STATES = provenance.STATES
    if not isinstance(basis, dict):
        return [f"{rid}.basis: give a map of property to state, like {{\"birthDate\": \"recalled\"}}; "
                f"states: {', '.join(STATES)}"]
    out = []
    for p, st in basis.items():
        if p not in props:
            out.append(f"{rid}.basis: the record has no property '{p}' (it holds {', '.join(sorted(props)) or 'none'}); "
                       "basis names a property the record gives")
        elif str(st) not in STATES:
            out.append(f"{rid}.basis.{p}: '{st}' is not a state; use one of {', '.join(STATES)}")
    return out


def storable(records: list[dict]) -> list[dict]:
    """Records as a collection file keeps them: `_meta.cites` only served the quote check."""
    for r in records:
        meta = r.get("_meta") or {}
        meta.pop("cites", None)
        if "_meta" in r and not meta:
            r.pop("_meta")
    return records


def existing_names(nodes: dict) -> dict[str, list[dict]]:
    """normalized name -> the existing nodes carrying it (caption, names, aliases)."""
    out: dict[str, list[dict]] = {}
    for rid, n in nodes.items():
        names = {n.get("caption") or ""} | {v for p in NAME_PROPS for v in (n.get("props") or {}).get(p) or []}
        for v in names:
            k = types.norm_text(v)
            if k:
                out.setdefault(k, []).append({"id": rid, "caption": n.get("caption"), "schema": n.get("schema")})
    return out


def canon_row_of(nodes: dict, by_member: dict, node_id: str) -> dict | None:
    """A node's row in the last universe build (`by_member`: record id -> (position, row)): its H, its keys..."""
    node = nodes.get(node_id) or {}
    hits = [by_member[i] for i in {node_id, *(node.get("referents") or ())} if i in by_member]
    return min(hits, key=lambda h: h[0])[1] if hits else None      # the first in the file, as a scan found it


def facts_of(nodes: dict, row: dict | None, node_id: str) -> dict:
    """What tells an existing entity apart from its namesakes: its H, dates, nationality,
    the posts it holds and its parents, as the last build has them (`row`: its universe row)."""
    n = nodes.get(node_id) or {}
    props = n.get("props") or {}
    facts = {p: props[p] for p in FACT_PROPS if props.get(p)}
    rels = [f"{r.get('relationship') or r.get('label') or ''}: {r.get('cap') or r.get('at')}".strip(": ")
            for r in n.get("rels") or []][:6]
    out = {"facts": facts, **({"links": rels} if rels else {})}
    row = row or {}
    return {**out, **({"h": row["h"]} if row.get("h") else {}), **({"keys": row["keys"]} if row.get("keys") else {})}


def _facts_of_batch(recs: list[dict], rid: str) -> dict:
    r = next((x for x in recs if x["id"] == rid), {"properties": {}, "schema": ""})
    return {"caption": (r["properties"].get("name") or [rid])[0], "schema": r["schema"],
            "facts": {p: r["properties"][p] for p in FACT_PROPS if r["properties"].get(p)}}


@dataclass
class Seen:
    """What a check reads from the archive, read once (`look`). Plain data, but for two lookups."""
    used: dict[str, str] = field(default_factory=dict)            # id -> the file of another collection holding it
    nodes: dict = field(default_factory=dict)                     # the last build's declared nodes
    universe: bool = False
    by_member: dict = field(default_factory=dict)                 # record id -> (position, canon row)
    keyed: dict = field(default_factory=dict)                     # `ns:key` -> canon row
    positions: Any = None                                         # the compiled hierarchy in effect
    vocabs: Any = None
    keyconf: dict = field(default_factory=lambda: {"namespaces": {}})
    std: Any = None
    batch_text: str | None = None                                 # the text of the batch's `source`
    entries: list[dict] = field(default_factory=list)             # the kept source documents
    texts: dict[str, str | None] = field(default_factory=dict)    # source id -> its text (None: none kept)
    cited: dict[str, list[str]] = field(default_factory=dict)     # record id (unprefixed) -> sources its citation rows name
    saved_with: list[str] = field(default_factory=list)           # the sources the checked collection was saved with
    route_extras: Callable | None = None                          # (schema, props, rec, skip) -> findings; moves extras
    find_name: Callable | None = None                             # (name, schema) -> a close existing node, or None


def _source_ids(recs: list[dict]) -> set[str]:
    """Every source id a batch's records name (`sources`, `_meta.cites`)."""
    return {str(s) for r in recs for s in [*(r["properties"].get("sources") or []),
                                           *((r.get("_meta") or {}).get("cites") or [])]}


def _is_relationship(sname: str) -> bool:
    return sname in schema.SCHEMA and "sources" not in schema.resolve(sname)["props"]


def _relationship_sources(seen: Seen, rid: str, props: dict) -> list[str]:
    """The kept sources a relationship record (no `sources` in FtM) is cited or saved with, besides the batch's own
    and its `_meta.cites`: its citation rows, the kept sources whose URL it gives in `sourceUrl`, and the sources its
    collection was saved with."""
    urls = {str(u) for u in props.get("sourceUrl") or ()}
    by_url = [str(e["id"]) for e in seen.entries
              if urls & {str(u) for u in (e.get("properties") or {}).get("sourceUrl") or ()}]
    return list(dict.fromkeys([*seen.cited.get(rid.split(":", 1)[-1], []), *by_url, *seen.saved_with]))


def check(recs: list[dict], seen: Seen, link_by: str = "id") -> dict:
    """The check of normalized records `recs` against what the archive holds (`seen`). Changes `recs` in place (links
    written as ids, dates and their qualifiers, extra fields moved to `_meta.extra`) and reports; see check_records."""
    used = seen.used
    errors, warnings, extras = [], [], []
    for r in recs:
        if r["id"] in used:
            errors.append(f"{r['id']}: this id is already used in {used[r['id']]}; leave `id` out and one is made")
    ids = [r["id"] for r in recs]
    for rid in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"{rid}: two records have this id")
    batch_ids = set(ids)
    in_batch: dict[str, str] = {}                                  # normalized name or id -> record id
    batch_names: dict[str, set] = {}                               # normalized name -> every record carrying it
    for r in recs:
        in_batch[types.norm_text(r["id"])] = r["id"]
        for p in NAME_PROPS:
            for v in r["properties"].get(p) or []:
                in_batch.setdefault(types.norm_text(v), r["id"])
                batch_names.setdefault(types.norm_text(v), set()).add(r["id"])
    ambiguous = []
    nodes = seen.nodes
    existing = existing_names(nodes)
    existing_ids = set(nodes) | set(used)
    positions = seen.positions
    keyconf, keyed, keyed_out = seen.keyconf, seen.keyed, []
    std = seen.std
    batch_text = seen.batch_text
    schema_of_id = {i: n.get("schema") for i, n in nodes.items()}
    schema_of_id.update({ref: n.get("schema") for n in nodes.values() for ref in n.get("referents") or ()})
    for rid, (_n, row) in (seen.by_member if seen.universe else {}).items():
        existing_ids.add(rid)                          # a record id as the build prefixes it (`saud:pos-x`):
        schema_of_id.setdefault(rid, row.get("schema"))  # what a Suggestions cast writes, exact
    batch_schema = {r["id"]: r["schema"] for r in recs}
    h_of = lambda node_id: (canon_row_of(nodes, seen.by_member, node_id) or {}).get("h") if seen.universe else None
    facts = lambda node_id: facts_of(nodes, canon_row_of(nodes, seen.by_member, node_id) if seen.universe else None,
                                     node_id)

    def fits(target: str | None, rng: str | None) -> bool:
        return not (rng and target and target in schema.SCHEMA and rng in schema.SCHEMA) or schema.is_a(target, rng)
    links, roles, duplicates, cited, cite = [], [], [], [], {}

    for r in recs:
        rid, sname, props = r["id"], r["schema"], r["properties"]
        if sname in schema.SCHEMA and props.get("sources") and "sources" not in schema.resolve(sname)["props"]:
            # a relationship (Ownership, Family...) has no `sources` in FtM: it cites a kept source by its URL,
            # and the source still checks its notes
            cite_ids, urls = list(props.pop("sources")), []
            for sid in cite_ids:
                entry = find_entry(seen.entries, sid)
                if entry is None:
                    errors.append(f"{rid}.sources: '{sid}' is no source in the archive")
                    continue
                u = (entry.get("properties") or {}).get("sourceUrl") or []
                if not u:
                    errors.append(f"{rid}.sources: '{sid}' has no URL, and a {sname} cites by URL; give the batch "
                                  "`source` instead")
                urls += u
            props["sourceUrl"] = list(dict.fromkeys((props.get("sourceUrl") or []) + urls))
            r.setdefault("_meta", {})["cites"] = cite_ids
        if not VALID_NAME.match(rid):
            errors.append(f"{rid}: an id may hold letters, digits, - and _ only")
        errors += basis_errors(rid, props, (r.get("_meta") or {}).get("basis"))
        if sname not in schema.SCHEMA:
            errors.append(f"{rid}: no schema '{sname}' (FtM types: Person, Company, Membership...)")
            continue
        if schema.SCHEMA[sname].get("abstract"):
            errors.append(f"{rid}: {sname} is abstract; use a concrete kind (Person, Company, Membership...)")
        pdefs = schema.resolve(sname)["props"]
        edge = schema.SCHEMA[sname].get("edge") or {}
        for f in (seen.route_extras(sname, props, r, skip=IMAGE_FIELDS) if seen.route_extras else []):
            extras.append({"record": rid, **f})                  # a field outside FtM is kept, marked, never refused
            if f.get("moved_to"):
                warnings.append(f"{rid}.{f['field']}: the archive maps this code to `{f['moved_to']}`; the value is there")
                continue
            hint = (f"nearest FtM field: `{f['nearest']}`" if f["nearest"] else "") +                    ("; " if f["nearest"] and f["wikidata"] else "") +                    ("Wikidata: " + ", ".join(f"{w['code']} {w['label']}" for w in f["wikidata"]) if f["wikidata"] else "")
            if f.get("catalogue") == "missing" and not f["wikidata"]:
                hint += ("; " if hint else "") + "no Wikidata catalogue on this machine (the person runs hydra-ctl wikidata properties --fetch)"
            warnings.append(f"{rid}: extra field '{f['field']}': {sname} has no such property; kept in the record as an extra "
                            f"field, unassigned" + (f" ({hint})" if hint else "") +
                            ". Assign it later with field_assign, or use a field `properties` lists")
        for p, vals in props.items():
            if p in IMAGE_FIELDS:
                errors.append(f"{rid}.{p}: records never carry images; they are linked in .hydra/rules/hints.yaml")
            elif (pdefs.get(p) or {}).get("type") == "date":
                fixed = []
                for v in vals:                # "c. 1748", "before 1800", "1950s": the date, its qualifier kept
                    d, kind = dates.exact(v)
                    if d is None:
                        errors.append(f"{rid}.{p}: '{v}' is not a date (YYYY, YYYY-MM or YYYY-MM-DD; "
                                      "or c. YYYY, before YYYY, after YYYY, YYYYs, YYYY?)")
                        fixed.append(v)
                        continue
                    fixed.append(d)
                    if kind:
                        r.setdefault("_meta", {}).setdefault("approx", {})[p] = kind
                props[p] = fixed
        if edge:
            for end in (edge["source"], edge["target"]):
                if not props.get(end):
                    errors.append(f"{rid}: a {sname} needs `{end}`")
        elif "name" in pdefs and not props.get("name"):
            errors.append(f"{rid}: a {sname} needs a `name`")
        # links: to this batch, to the archive, or a new name hydra will ask about
        for p, vals in props.items():
            d = pdefs.get(p) or {}
            if d.get("type") != "entity" or p in ("sources", "proof"):
                continue
            out_vals = []
            rng = d.get("range")

            def wrong_kind(v, target_schema):
                """A link to the wrong kind of entity: an estate in a deal's `involved`, a person as an asset."""
                if not fits(target_schema, rng):
                    hint = (" (an asset reaches its deal through its Ownership's `transaction`)"
                            if p in ("involved", "organizer") and schema.is_a(target_schema, "Asset") else "")
                    an = lambda w: ("an " if w[:1] in "AEIOU" else "a ") + w
                    errors.append(f"{rid}.{p}: '{v}' is {an(target_schema)}; `{p}` takes {an(rng)}{hint}")
            for v in vals:
                k = types.norm_text(v)
                if v in batch_ids or v in existing_ids:
                    links.append({"record": rid, "field": p, "value": v, "links_to": f"id: {v}"})
                    wrong_kind(v, batch_schema.get(v) or schema_of_id.get(v))
                    out_vals.append(v)
                    continue
                namesakes = batch_names.get(k, set())
                hits = existing.get(k, [])
                if len(namesakes) > 1 or (namesakes and hits) or (not namesakes and len(hits) > 1):
                    cands = [{"id": i, "in": "this batch", **_facts_of_batch(recs, i)} for i in sorted(namesakes)] + \
                            [{"id": h["id"], "in": "archive", "caption": h["caption"], "schema": h["schema"],
                              **facts(h["id"])} for h in hits]
                    ambiguous.append({"record": rid, "field": p, "value": v, "candidates": cands})
                    links.append({"record": rid, "field": p, "value": v, "links_to": f"{len(cands)} records: ambiguous"})
                    warnings.append(f"{rid}.{p}: '{v}' names {len(cands)} records; give the one you mean by its id "
                                    "(see ambiguous_links), or review will ask")
                    out_vals.append(v)
                elif namesakes:
                    target = next(iter(namesakes))
                    links.append({"record": rid, "field": p, "value": v, "links_to": f"this batch: {target}"})
                    wrong_kind(v, batch_schema.get(target))
                    out_vals.append(target if link_by == "id" else v)
                elif hits:
                    h = hits[0]
                    links.append({"record": rid, "field": p, "value": v, "links_to": f"{h['caption']} ({h['id']})"})
                    wrong_kind(v, h.get("schema"))
                    if h["schema"] in schema.SCHEMA and "sources" in schema.resolve(h["schema"])["props"]:
                        cite.setdefault(h["id"], h)                # an existing entity this text names: cite it
                    out_vals.append(h["id"] if link_by == "id" else v)
                else:
                    links.append({"record": rid, "field": p, "value": v, "links_to": None})
                    warnings.append(f"{rid}.{p}: '{v}' is no record in this batch or the archive; it stays "
                                    "a name until a record for it exists (`hydra-ctl stubs` lists these)")
                    out_vals.append(v)
            props[p] = out_vals
        # roles: what each one ranks as under the hierarchy in effect
        for p in ("role", "position"):
            if p not in pdefs:
                continue
            for v in props.get(p) or []:
                pos = rules.canonical(v, positions)
                roles.append({"record": rid, "field": p, "value": v, "position": pos})
                if pos is None:
                    warnings.append(f"{rid}.{p}: '{v}' takes no position, so it ranks no one; to rank it, add "
                                    f"'{types.norm_text(v)}' to a position's titles in .hydra/rules/positions.yaml")
        # words a vocabulary covers (a status, a capacity): one it does not list is kept, but nothing acts on it
        for p, vals in props.items():
            for v in vals:
                if vocab.outside(seen.vocabs, sname, p, v):
                    name, voc = vocab.lookup(seen.vocabs, sname, p)
                    warnings.append(f"{rid}.{p}: '{v}' is not a {name} word hydra knows ({', '.join(voc['values'])}); "
                                    f"it is shown as typed and nothing acts on it. Use one of those when the source "
                                    f"supports it, or leave `{p}` out; the owner may add the word to {layout.VOCABULARIES}")
        # coded values (ISO country, currency, language): a code the standard lacks is never named
        for p, vals in props.items():
            kind = std.kind_of(sname, p, (pdefs.get(p) or {}).get("type"))
            for v in vals if kind else ():
                if std.valid(kind, v) is False:
                    warnings.append(f"{rid}.{p}: '{v}' is no ISO {kind} code; write the code (country 'sa', currency "
                                    f"'SAR', language 'ara'), not a name or a symbol")
        # upstream: H pins and keys. A key the archive already holds makes this record that entity
        for v in props.get("upstream") or []:
            if not hkeys.parse(v) and hid.pin_key(v) is None:
                errors.append(f"{rid}.upstream: '{v}' is neither an H (H-p0-...) nor a key (namespace:key, "
                              "e.g. wikidata:Q57340 or acme:EMP-0042)")
        for k in sorted(hkeys.of_record(keyconf, props)):
            row = keyed.get(k)
            if row:
                keyed_out.append({"record": rid, "key": k, "entity": row.get("title"), "h": row["h"]})
                warnings.append(f"{rid}: key {k} already belongs to {row.get('title')} ({row['h']}); this record "
                                "will be that entity. If it is not, the key is wrong: correct it or leave it out")
            elif k.split(":", 1)[0] not in keyconf["namespaces"]:
                warnings.append(f"{rid}: key namespace '{k.split(':', 1)[0]}' is not declared in {layout.KEYS}; it "
                                "merges all the same. Check the spelling (a misspelt namespace merges nothing)")
        # sources: every kept source a record cites exists; every note is in its sources, word for word
        texts = [batch_text] if batch_text else []
        for sid in list(props.get("sources") or []) + list((r.get("_meta") or {}).get("cites") or []):
            if sid in batch_ids:
                continue
            if seen.texts.get(sid) is None:
                if find_entry(seen.entries, sid) is None:
                    errors.append(f"{rid}.sources: '{sid}' is no source in the archive (fetch_source keeps a web "
                                  "page as one; save with source.file keeps a file)")
            else:
                texts.append(seen.texts[sid])
        if "sources" not in pdefs and props.get("notes"):          # a relationship: the sources it is cited or saved with
            texts += [seen.texts[s] for s in _relationship_sources(seen, rid, props) if seen.texts.get(s)]
        for n in props.get("notes") or []:
            if not texts:
                warnings.append(f"{rid}.notes: no source text to check this note against; give the batch a source "
                                "or cite a kept source in `sources`")
                break
            if not verbatim(n, texts):
                errors.append(f"{rid}.notes: '{n[:90]}' is not in the record's sources word for word. Notes are "
                              "printed as the source's quote: copy the sentence exactly (read_source with `find` "
                              "locates it), or leave `notes` out")
            elif short_quote(n):
                warnings.append(f"{rid}.notes: '{n[:90]}' {short_quote(n)}")
        # an entity that may already be in the archive: review will propose the merge
        same = [h for h in existing.get(types.norm_text(props["name"][0]), []) if h["schema"] == sname] \
            if not edge and props.get("name") else []
        if same:                          # its exact name and type: perhaps the same entity, citing this text
            h = h_of(same[0]["id"])
            cited.append({"record": rid, "name": props["name"][0], "existing": same[0]["caption"],
                          "existing_id": same[0]["id"], **({"h": h} if h else {})})
            if h and not props.get("upstream"):
                warnings.append(f"{rid}: '{props['name'][0]}' has the name and type of an entity already here "
                                f"({same[0]['id']}, {h}). A name is no proof: if it is that entity, add "
                                f"\"upstream\": [\"{h}\"]; if not, leave it and review will ask")
        elif not edge and props.get("name") and seen.find_name is not None:
            hit = seen.find_name(props["name"][0], sname)
            if hit:
                duplicates.append({"record": rid, "name": props["name"][0], "existing": hit["caption"],
                                   "existing_id": hit["id"], "score": hit["score"]})

    named = {types.norm_text(c["existing"]) for c in cited}
    auto = [{"schema": h["schema"], "name": h["caption"], "existing_id": i} for i, h in cite.items()
            if types.norm_text(h["caption"] or "") not in named and types.norm_text(h["caption"] or "") not in in_batch]
    return {"ok": not errors, "errors": errors, "warnings": warnings, "records": recs,
            "extra_fields": extras, "links": links, "ambiguous_links": ambiguous, "roles": roles, "possible_duplicates": duplicates,
            "existing_entities_cited": cited, "will_also_cite": auto, "keyed": keyed_out,
            "note": ("possible_duplicates are not errors: if they are the same entity, the build proposes "
                     "the merge and the archive's owner confirms it in review.") if duplicates else None}


_RID = re.compile(r"^([A-Za-z0-9_-]+)(?=[.:])")


def _about(msg: str) -> str | None:
    """The record id a check message starts with (`rec-1.birthDate: ...`, `rec-1: ...`)."""
    m = _RID.match(msg)
    return m.group(1) if m else None


def _diff(old: dict, new: dict) -> dict:
    """What a replaced record changes: per property, its values now and the ones it will have."""
    o, n = old.get("properties") or {}, new.get("properties") or {}
    return {p: {"now": o.get(p), "new": n.get(p)} for p in dict.fromkeys([*o, *n]) if o.get(p) != n.get(p)}


@dataclass
class Amended:
    """The pure part of an amend: the collection's records after the change, and what changed."""
    merged: list[dict]                       # the stored records, the replaced ones replaced, the removed ones gone
    changed: list[str]                       # ids replaced
    added: list[dict]                        # records given with a new or no id
    removed: set[str]
    new_of: dict[str, dict]                  # id -> its replacement


def amended(stored: list[dict], records: list[dict], remove, prefix: str, collection: str) -> Amended:
    """Which of `records` replace a stored record and which are added, and what each replacement keeps: its
    `sources` when it gives none, the "c." of a date given again, the standard codes (`wd`) of fields still held,
    and the basis of a value given again unless the record gives a state for it (`null` removes the state)."""
    by_id = {r["id"]: r for r in stored}

    def local(rid):                                  # `saud:yasir` is the collection's own `yasir`; another prefix is no record here
        rid = str(rid or "")
        if ":" not in rid or rid in by_id:
            return rid
        head, _, rest = rid.partition(":")
        if head == prefix and rest in by_id:
            return rest
        raise IngestError(f"no record '{rid}' in {collection}" + (f" (its ids are prefixed '{prefix}:')" if prefix else "")
                          + ": give an id the collection holds (`get_records` shows them); a new record takes no id of another archive's prefix")
    remove = {local(x) for x in remove or []}
    records = [({**r, "id": local(r.get("id"))} if isinstance(r, dict) and r.get("id") else r) for r in records or []]
    missing = sorted(remove - set(by_id))
    if missing:
        raise IngestError(f"no record {', '.join(missing)} in {collection}")
    for i, r in enumerate(records or []):
        if not isinstance(r, dict):
            raise IngestError(f"records[{i}] must be an object with `schema` and `properties`")
        extra = sorted(set(r) - {"id", "schema", "properties", "_meta", "basis"})
        if extra:
            raise IngestError(f"records[{i}] has no field {', '.join(extra)}: a record is {{id, schema, properties}}")
    changed, added = [], []
    new_of: dict[str, dict] = {}
    merged = [r for r in stored if r["id"] not in remove]
    for r in records or []:
        rid = str(r.get("id") or "")
        if rid in by_id and rid not in remove:
            keep_sources = (by_id[rid].get("properties") or {}).get("sources") or []
            props = {p: _values(v) for p, v in (r.get("properties") or {}).items()}
            if keep_sources and "sources" not in props:
                props["sources"] = keep_sources                # the evidence it was saved with stays cited
            old = by_id[rid]
            approx = {p: q for p, q in ((old.get("_meta") or {}).get("approx") or {}).items()
                      if props.get(p) == (old.get("properties") or {}).get(p)}   # a date given again keeps its "c."
            new = {"id": rid, "schema": r.get("schema") or old["schema"], "properties": props}
            wd = {f: c for f, c in {**((old.get("_meta") or {}).get("wd") or {}), **((r.get("_meta") or {}).get("wd") or {})}.items()
                  if props.get(f)}                              # the standard codes (hydra/wdprops.py) of the fields still held
            given = basis_of(r)
            kept = {p: st for p, st in ((old.get("_meta") or {}).get("basis") or {}).items()
                    if props.get(p) and props.get(p) == (old.get("properties") or {}).get(p)}   # a value given again keeps its state
            basis = {**kept, **given} if isinstance(given, dict) else (given if given is not None else kept)
            if isinstance(basis, dict):                         # `{"field": null}` removes that field's state
                basis = {p: st for p, st in basis.items() if st is not None}
            if approx or wd or basis:
                new["_meta"] = {**({"approx": approx} if approx else {}), **({"wd": wd} if wd else {}),
                                **({"basis": basis} if basis else {})}
            merged = [new if x["id"] == rid else x for x in merged]
            new_of[rid] = new
            changed.append(rid)
        else:
            added.append(r)
    return Amended(merged=merged, changed=changed, added=added, removed=remove, new_of=new_of)


# ---- reading the archive -----------------------------------------------------------------------------------------

def _yaml(path: Path) -> dict:
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}


def _built(root: Path) -> bool:
    return (root / layout.BUILD_YAML).is_file()


_FILE_CACHE: dict[str, tuple] = {}


def _cached(path: Path, load, tag: str = ""):
    """`load()` of a derived file, kept until the file changes (a build rewrites it): a batch check asks for
    the same nodes and canon rows once per record, and reading them each time took half a minute on 1,000 records."""
    try:
        st = path.stat()
    except OSError:
        return load()
    key, name = (st.st_mtime_ns, st.st_size), str(path) + tag
    hit = _FILE_CACHE.get(name)
    if hit and hit[0] == key:
        return hit[1]
    val = load()
    _FILE_CACHE[name] = (key, val)
    return val


def _declared(root: Path) -> dict:
    """resources.declared_nodes, read once per build. Callers must not change what they get."""
    return _cached(Path(root) / layout.READS["declared"], lambda: resources.declared_nodes(root))


def _canon_rows(root: Path) -> list[dict]:
    return _cached(Path(root) / layout.UNIVERSE_PARSED / "canon.jsonl",
                   lambda: layer.read_parsed(root, "canon.jsonl", missing=[]))


def _canon_by_member(root: Path) -> dict[str, tuple[int, dict]]:
    """record id (a member of `self`) -> (position, the first non-redirect canon row holding it)."""
    def make():
        out: dict[str, tuple[int, dict]] = {}
        for n, row in enumerate(_canon_rows(root)):
            if row.get("redirect"):
                continue
            for m in row.get("members") or []:
                if m.startswith(layer.SELF + "/"):
                    out.setdefault(m.split("/", 1)[1], (n, row))
        return out
    return _cached(Path(root) / layout.UNIVERSE_PARSED / "canon.jsonl", make, "#members")


def _universe_layer(root: Path) -> bool:
    return layer.is_universe(root)


def _canon_row(root: Path, node_id: str) -> dict | None:
    """A node's row in the last universe build: its H (with state and flags), its keys..."""
    if not layer.is_universe(root):
        return None
    return canon_row_of(_declared(root), _canon_by_member(root), node_id)


def _h_of(root: Path, node_id: str) -> str | None:
    """The canonical id (H) of a node, with its state and flags, from the last universe build."""
    return (_canon_row(root, node_id) or {}).get("h")


def _keyed(root: Path) -> dict[str, dict]:
    """`ns:key` (as compared) -> the canon row of the entity holding it, from the last universe build."""
    if not layer.is_universe(root):
        return {}
    return {k: row for row in _canon_rows(root)
            if not row.get("redirect") for k in row.get("keys") or ()}


def _facts(root: Path, node_id: str) -> dict:
    """What tells an existing entity apart from its namesakes (facts_of), read from the last build."""
    return facts_of(_declared(root), _canon_row(root, node_id), node_id)


def _existing_names(root: Path) -> dict[str, list[dict]]:
    """normalized name -> the existing nodes carrying it (caption, names, aliases)."""
    return existing_names(_declared(root))


def _ids_in(root: Path, skip: str | None = None) -> dict[str, str]:
    """id -> the collection (or source entry) file holding it, as the files write them."""
    files, entries = resources.record_files(root)
    out = {}
    for f in files + entries:
        if f.stem == skip:
            continue
        for r in load_records(f):
            out.setdefault(str(r["id"]), f.relative_to(root).as_posix())
    return out


def _batch_source_text(root: Path, source: dict | None) -> str | None:
    """The text of the source a batch is saved with (a file, a text, a kept source's id)."""
    if not source:
        return None
    if source.get("id"):
        return text_of(root, source["id"])
    if source.get("file"):
        return _files.read(resolve_file(root, source["file"]))["text"]
    return str(source.get("text") or "") or None


def _saved_with(root: Path, collection: str | None) -> list[str]:
    """The sources a saved collection was saved with: its own source entries, and those its records cite."""
    if not collection:
        return []
    own = [str(r["id"]) for r in load_records(root / layout.SOURCE_ENTRIES / f"{collection}.json")]
    recs = load_records(root / layout.COLLECTIONS_DIR / f"{collection}.json")
    return list(dict.fromkeys([*own, *(str(s) for r in recs for s in (r.get("properties") or {}).get("sources") or ())]))


def _citation_sources(root: Path) -> dict[str, list[str]]:
    """record id (unprefixed) -> the sources its citation rows name."""
    out: dict[str, list[str]] = {}
    try:
        rows = hcite.load(root)
    except Exception:
        return out
    for rec, sid in rows:
        out.setdefault(rec.split(":", 1)[-1], []).append(sid)
    return out


def look(root: Path, recs: list[dict], collection: str | None = None, source: dict | None = None,
         used: dict[str, str] | None = None) -> Seen:
    """Everything `check` reads from the archive at `root` for the records `recs`, read once."""
    off = resources.defaults_off(root)
    compiled = rules.compile_rules(None if "generic" in off else _yaml(root / layout.DEFAULT_POSITIONS) or None,
                                   None if "hierarchy" in off else _yaml(root / layout.POSITIONS) or None)
    universe = _universe_layer(root)
    seen = Seen(used=_ids_in(root, skip=collection) if used is None else used, nodes=_declared(root),
                universe=universe, by_member=_canon_by_member(root) if universe else {}, keyed=_keyed(root),
                positions=compiled["positions"], vocabs=vocab.load(root), keyconf=hkeys.load(root),
                std=standards.load(root), batch_text=_batch_source_text(root, source), entries=source_entries(root),
                route_extras=lambda sname, props, rec, skip=(): hprops.route_extras(root, sname, props, rec, skip=skip))
    batch_ids = {r["id"] for r in recs}
    wanted = _source_ids(recs)
    if any(_is_relationship(r["schema"]) and r["properties"].get("notes") for r in recs):
        seen.cited, seen.saved_with = _citation_sources(root), _saved_with(root, collection)
        for r in recs:
            if _is_relationship(r["schema"]) and r["properties"].get("notes"):
                wanted.update(_relationship_sources(seen, r["id"], r["properties"]))
    seen.texts = {sid: text_of(root, sid) for sid in sorted(wanted - batch_ids)}
    if _built(root):
        def find_name(name: str, sname: str):
            return next((h for h in query.find(root, name, sname, field="name", limit=1) if h["score"] >= 0.9), None)
        seen.find_name = find_name
    return seen


def check_records(root: Path, records: list[dict], collection: str | None = None, link_by: str = "id",
                  source: dict | None = None) -> dict:
    """Everything wrong or worth knowing about a proposed batch, without writing.
    `errors` block an ingestion; `warnings` and the rest are for the reader.
    `collection`: the one being replaced, whose ids are free to reuse.
    `link_by="id"` (the default): a link written as a name that names exactly one
    record (in this batch or the archive) is written as that record's id, so it
    can never land on a namesake later; a name that names several is kept and
    listed in `ambiguous_links` with each candidate's distinguishing facts, for the
    model to answer with an id. `link_by="name"` keeps every link as written.
    A link must name the kind of entity its field takes (an Event's `involved` a
    legal entity, an Ownership's `asset` an asset). A record's `notes` must be in
    the text of its sources, word for word: the batch's `source` and the kept
    sources the record cites in `sources` (`fetch_source` keeps one); a relationship's
    also those it is cited with (citation rows, `sourceUrl`) or its collection was saved with."""
    used = _ids_in(root, skip=collection)
    recs = normalize(records, used)
    return check(recs, look(root, recs, collection, source, used=used), link_by)


# ---- writing -----------------------------------------------------------------------------------------------------

def _publish_pinned(root: Path, recs: list[dict]) -> int:
    """An `upstream` pin is a promise that the H holds: a computed H pinned becomes published."""
    return ureview.publish_pinned(root, recs, by=AGENT)


def _rebuild(root: Path) -> str:
    return build.report(root, build.build_archive(root), verb="Rebuilt")


def _snap(root: Path, message: str) -> str | None:
    return history.auto(root, f"hydra-mcp {message}", who=AGENT)


def ingest(root: Path, records: list[dict], source: dict, collection: str | None = None,
           replace: bool = False, rebuild: bool = True, link_by: str = "id", mode: str = "new") -> dict:
    """Check the batch; if it has no errors, write it as a new collection citing its
    source (a file, a text, or an earlier source by id), then rebuild and report
    what changed. Refuses an existing collection unless `replace`. `mode="add"` appends the
    records to the existing `collection` instead, and refuses an id it already holds."""
    source = source or {}
    if mode not in ("new", "add"):
        raise IngestError("mode is `new` (a new collection) or `add` (more records for an existing one)")
    adding = mode == "add"
    if adding and replace:
        raise IngestError("`mode=\"add\"` keeps the records already there; `replace` would drop them: use one")
    if adding and not collection:
        raise IngestError("say which `collection` to add to")
    per_record = not (source.get("id") or source.get("file") or source.get("text"))   # each record cites its own
    old_src = _existing_source(root, source["id"]) if source.get("id") else None
    stem = (Path(str(source["file"])).stem if source.get("file") else
            old_src["collection"] if old_src else str(source.get("title") or ("batch" if per_record else "text")))
    collection = collection or f"{_slug(str(source.get('title') or stem))}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    if not VALID_NAME.match(collection):
        raise IngestError(f"'{collection}' cannot name a collection (letters, digits, - and _)")
    cfile = root / layout.COLLECTIONS_DIR / f"{collection}.json"
    if adding and not cfile.is_file():
        raise IngestError(f"no collection '{collection}' to add to; leave `mode` out to make it")
    if not adding and not replace and cfile.is_file() and not load_records(cfile):
        adding = True                     # an empty collection (collection_create made it): fill it
    report = check_records(root, records, collection if replace else None, link_by=link_by,
                           source=None if per_record else source)
    if per_record and report["ok"]:
        bare = [r["id"] for r in report["records"] if "sources" in schema.resolve(r["schema"])["props"]
                and not r["properties"].get("sources")]
        if bare:
            report["ok"] = False
            report["errors"].append(f"no `source` for the batch, and {len(bare)} records cite none of their own "
                                    f"({', '.join(bare[:5])}): give `source`, or `sources` on each record")
    if not report["ok"]:
        return {"saved": False, "errors": report["errors"], "warnings": report["warnings"],
                **({"ambiguous_links": report["ambiguous_links"]} if report["ambiguous_links"] else {})}
    sfile = root / layout.SOURCE_ENTRIES / f"{collection}.json"
    if not adding and (cfile.exists() or (sfile.exists() and not old_src)) and not replace:
        raise IngestError(f"collection '{collection}' exists; pass replace=true or another name")
    storable(report["records"])
    if per_record:
        doc, fpath, notes, sid = None, None, [], None
    elif old_src:
        doc, fpath, notes, sid = None, None, [], old_src["id"]
    else:
        doc, fpath, notes = new_source(root, collection, source)
        sid = doc["id"]
    # an existing entity the text names gets a record citing it, pinned to that entity's H (so it
    # is that entity, not a namesake): hydra-mcp made it from the entity, so the identity is certain
    pins = {a["existing_id"]: _h_of(root, a["existing_id"]) for a in report["will_also_cite"]}
    extra = normalize([{"schema": a["schema"], "properties": {"name": [a["name"]],
                                                              **({"upstream": [pins[a["existing_id"]]]}
                                                                 if pins[a["existing_id"]] else {})}}
                       for a in report["will_also_cite"]],
                      set(_ids_in(root, skip=collection if replace else None)) | {r["id"] for r in report["records"]})
    _publish_pinned(root, [*report["records"], *extra])
    cites = lambda r: "sources" in schema.resolve(r["schema"])["props"]
    recs = [{**r, "properties": {**r["properties"],
                                 "sources": list(dict.fromkeys((r["properties"].get("sources") or []) + [sid]))}}
            if cites(r) and sid else r for r in report["records"] + extra]
    ffile = root / SOURCE_FILES / collection / fpath.name if fpath else None
    written = [cfile] + ([sfile] if doc else []) + ([ffile] if ffile else [])
    old = {f: f.read_bytes() for f in written if f.exists()}
    for f in written:
        f.parent.mkdir(parents=True, exist_ok=True)
    if adding:
        have, lines = collections_io.read(cfile)
        collections_io.write(cfile, [*have, *recs], lines)
    else:
        cfile.write_text(json.dumps(recs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    manifest.pin_prefix(root, collection)               # ids fixed with the first write, in this save's history step
    if doc:
        kept = [x for x in load_records(sfile) if x.get("id") != doc["id"]] if adding and sfile.exists() else []
        sfile.write_text(json.dumps([*kept, doc], indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if ffile:
        ffile.write_bytes(fpath.read_bytes())
    rel = [f.relative_to(root).as_posix() for f in written]
    out = {"saved": True, "collection": collection, "files": rel, "records": len(recs), "source_id": sid,
           **({"mode": "add", "added": len(recs)} if adding else {}),
           "evidence": ffile.relative_to(root).as_posix() if ffile else None,
           "existing_entities_cited": [c["name"] for c in report["existing_entities_cited"]]
                                      + [e["properties"]["name"][0] for e in extra],
           "warnings": report["warnings"] + notes,
           **({"extra_fields": report["extra_fields"]} if report["extra_fields"] else {}),
           "undo": f"delete {', '.join(rel)}, then `hydra-ctl build`"}
    if not rebuild:
        return out
    try:
        summary = build.build_archive(root)
    except Exception as e:                            # put the archive back as it was
        for f in written:
            f.write_bytes(old[f]) if f in old else f.unlink(missing_ok=True)
        raise IngestError(f"the build failed, so nothing was kept: {e}") from None
    out.update({"build": build.report(root, summary, verb="Rebuilt"),
                "issues": [i for i in summary.get("issues") or [] if i.get("file") in set(rel)
                           or i.get("code", "").startswith("facts.")],
                "ambiguous_links": report["ambiguous_links"]})
    snap = history.auto(root, f"hydra-mcp save: {collection} ({'added ' if adding else ''}{len(recs)} records)", who=AGENT)
    if snap:
        out["snapshot"] = snap
        out["undo"] = f"history restore {snap[:12]}~1 (or: {out['undo']})"
    if sid:
        hooks.emit("source", root, sid)
    hooks.emit("log", root, f"save {collection}: {'added ' if adding else ''}{len(recs)} records")
    return out


def _plan_amend(root: Path, collection: str, records, remove, link_by: str, details: bool) -> dict:
    """Read the collection, amend it (pure), check the result: everything amend_records needs to answer or write."""
    f = root / layout.COLLECTIONS_DIR / f"{collection}.json"
    stored, lines = collections_io.read(f)
    if stored is None:
        raise IngestError(f"no collection '{collection}'")
    by_id = {r["id"]: r for r in stored}
    try:
        pre = collectionops.prefix_of(root, collection)
    except Exception:
        pre = ""
    a = amended(stored, records, remove, pre, collection)
    report = check_records(root, [*[{k: v for k, v in x.items() if k in ("id", "schema", "properties", "_meta")}
                                    for x in a.merged], *a.added], collection, link_by=link_by)
    added_ids = [x["id"] for x in report["records"] if x["id"] not in by_id]
    touched = set(a.changed) | set(added_ids)
    mine = lambda m: (_about(m) in touched) or _about(m) is None
    errors = [m for m in report["errors"] if mine(m)]
    warns = [m for m in report["warnings"] if mine(m)]
    elsewhere = {"errors": len(report["errors"]) - len(errors), "warnings": len(report["warnings"]) - len(warns)}
    out = {"collection": collection, "changed": a.changed, "added": len(a.added), "removed": sorted(a.removed)}
    if elsewhere["errors"] or elsewhere["warnings"]:
        out["elsewhere"] = (f"{elsewhere['errors']} error(s) and {elsewhere['warnings']} warning(s) concern other records "
                            f"of {collection}; this change leaves them alone")
        if details:
            out["elsewhere_errors"] = [m for m in report["errors"] if not mine(m)]
    cap = 10
    out["warnings"] = warns if details else warns[:cap]
    if len(warns) > len(out["warnings"]):
        out["warnings_more"] = len(warns) - len(out["warnings"])
    amb = [x for x in report["ambiguous_links"] if x.get("record") in touched]
    out["ambiguous_links"] = amb if details else len(amb)
    preview = {"saved": False, "preview": True, **out,
               "diff": {rid: _diff(by_id[rid], a.new_of[rid]) for rid in a.changed},
               "added_records": [{"id": x["id"], "schema": x["schema"]} for x in report["records"] if x["id"] in added_ids],
               "next": "confirm with the person, then call again with confirm=true"}
    message = f"amend {collection}: {len(a.changed)} changed, {len(a.added)} added, {len(a.removed)} removed"
    return {"file": f, "stored": stored, "lines": lines, "amended": a, "report": report, "added_ids": added_ids,
            "touched": touched, "errors": errors, "out": out, "preview": preview, "message": message}


def _write_amend(root: Path, p: dict) -> list[dict]:
    """Write the amended collection `p` (from _plan_amend); -> the records written."""
    a, stored = p["amended"], p["stored"]
    fixed = {x["id"]: x for x in storable(p["report"]["records"])}
    old_sources = {r["id"]: (r.get("properties") or {}).get("sources") for r in stored}
    for rid in p["added_ids"]:                                  # new records cite what the collection cites
        r = fixed[rid]
        if not r["properties"].get("sources") and old_sources:
            first = next((s for s in old_sources.values() if s), None)
            if first and "sources" in schema.resolve(r["schema"])["props"]:
                r["properties"]["sources"] = list(first)
    out_recs = [fixed[x["id"]] if x["id"] in p["touched"] else x for x in a.merged] + [fixed[i] for i in p["added_ids"]]
    collections_io.write(p["file"], out_recs, p["lines"])
    return out_recs


def amend_records(root: Path, collection: str, records: list[dict] | None = None,
                  remove: list[str] | None = None, link_by: str = "id", confirm: bool = True,
                  details: bool = False) -> dict:
    """Change an existing collection record by record: each of `records` with an `id`
    already in it replaces that record (the whole record: give every property it keeps);
    one with a new or no id is added; `remove` drops records by id. Checked as `save`
    checks, but only the records being changed count: what is wrong with the others is
    one summary line. Previews unless `confirm`; nothing is written if the changed
    records have errors. `details`: the full warnings and ambiguous links.
    A basis state is kept for a value given again; `basis: {"<property>": null}` removes it."""
    p = _plan_amend(root, collection, records, remove, link_by, details)
    if p["errors"]:
        return {"saved": False, "errors": p["errors"], **p["out"]}
    if not confirm:
        return p["preview"]
    f = p["file"]
    before = f.read_bytes()
    _write_amend(root, p)
    try:
        rep = _rebuild(root)
    except Exception as e:
        f.write_bytes(before)
        raise IngestError(f"the build failed, so nothing was kept: {e}") from None
    snap = _snap(root, p["message"])
    hooks.emit("log", root, p["message"])
    return {"saved": True, **p["out"], "build": rep, "snapshot": snap,
            "undo": f"history_restore {snap[:12]}~1" if snap else None}


# ---- the operations (hydra.api registry: one definition for every front end) --------------------------------------

LinkBy = Literal["id", "name"]


class CheckArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    records: list[dict] = Field(description="the proposed records: [{schema, properties, id?, basis?}]")
    collection: str | None = Field(None, description="the collection being replaced or amended (its ids are free to reuse)")
    source: dict | None = Field(None, description='the batch\'s source as `save` takes it: {"id"}, {"file"} or {"text"}')
    link_by: LinkBy = Field("id", description="id: a link naming one record is written as its id; name: links as written")


class CheckResult(BaseModel):
    ok: bool
    errors: list[str]
    warnings: list[str]
    records: list[dict]
    extra_fields: list[dict]
    links: list[dict]
    ambiguous_links: list[dict]
    roles: list[dict]
    possible_duplicates: list[dict]
    existing_entities_cited: list[dict]
    will_also_cite: list[dict]
    keyed: list[dict]
    note: str | None = None


def _archive(ctx: Ctx) -> Path:
    if not (ctx.root / layout.MANIFEST).is_file():
        raise ApiError("not_found", f"no archive at {ctx.root}", "pass the archive folder")
    schema.load(root=ctx.root)
    return ctx.root


@operation(name="check_records", toolset="core", cli="records check", route="POST /records/check")
def check_op(ctx: Ctx, args: CheckArgs) -> CheckResult:
    """Dry run of a save: check proposed records and write nothing.

    Returns `errors` (they would block a save), `warnings`, how each link resolves (this batch, the archive, or a bare
    name), the position each role ranks as, and possible duplicates. A link to the wrong kind of entity is refused, and
    so is a note that is not, word for word, in the record's sources (the batch `source`, the kept sources it cites;
    for a relationship also its citation rows and the sources its collection was saved with)."""
    root = _archive(ctx)
    return CheckResult.model_validate(check_records(root, args.records, args.collection, link_by=args.link_by,
                                                    source=args.source))


class AmendArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    collection: str = Field(description="the saved collection to change")
    records: list[dict] = Field([], description="records to replace (an id the collection holds: the whole record) "
                                                "or add (a new or no id); `basis: {property: null}` removes a state")
    remove: list[str] = Field([], description="ids of records to drop")
    link_by: LinkBy = "id"
    details: bool = Field(False, description="the full warnings and ambiguous links, and the other records' errors")


class AmendResult(BaseModel):
    collection: str
    changed: list[str]
    added: list[str]
    removed: list[str]
    warnings: list[str]


@operation(name="amend_records", writes=True, toolset="core", cli="records amend", route="POST /records/amend",
           result=AmendResult)
def amend_op(ctx: Ctx, args: AmendArgs) -> Plan:
    """Change a saved collection record by record: replace a record by its id, add one, or remove some.

    Checked as a save is, but only the records being changed count. Previews unless `confirm`; with errors in the
    changed records nothing is written and the errors come back (`invalid`). A value given again keeps its basis
    state; `basis: {"birthDate": null}` removes one."""
    root = _archive(ctx)
    try:
        p = _plan_amend(root, args.collection, args.records, args.remove, args.link_by, args.details)
    except IngestError as e:
        raise ApiError("not_found" if str(e).startswith("no ") else "invalid", str(e)) from None
    if p["errors"]:
        raise ApiError("invalid", f"{len(p['errors'])} error(s) in the changed records of {args.collection}: "
                                  f"{p['errors'][0]}", payload={"errors": p["errors"], **p["out"]})

    def apply():
        _write_amend(root, p)
        hooks.emit("log", root, p["message"])
        return AmendResult(collection=args.collection, changed=p["out"]["changed"], added=list(p["added_ids"]),
                           removed=p["out"]["removed"], warnings=p["out"]["warnings"])
    lines = tuple([f"change {rid}" for rid in p["out"]["changed"]] + [f"add {i}" for i in p["added_ids"]]
                  + [f"remove {rid}" for rid in p["out"]["removed"]])
    return Plan(would=p["preview"], message=p["message"], apply=apply, lines=lines)
