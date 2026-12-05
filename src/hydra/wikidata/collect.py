"""collect.py — one Wikidata item, some of its properties, into the archive's single `wikidata` collection.

The phase-0 importer (`hydra-ctl wikidata import`) writes every field it reads. This writes the same records, by the
same map, but keeps only the properties a person ticked, and merges them into the collection that already exists
(records are keyed by their Q number and carry `upstream: wikidata:Q…`, so identity joins them to the entry by that
key). Used by the Compare suggestion; nothing here asks the network except `api.fetch` (cached per archive).
"""
from __future__ import annotations

import json
from pathlib import Path

from hydra.build import run as build
from hydra.schema import loader as schema
from hydra.archive import collections_io, layout, manifest, upstream
from hydra.wikidata import api, mapping, read

NAME = "wikidata"
BASE = ("name", "alias", "notes", "sources", "proof", "upstream", "sourceUrl")      # what identifies the record


def _merge(old: dict, new: dict) -> dict:
    props = {k: list(v) for k, v in (old.get("properties") or {}).items()}
    for k, vals in (new.get("properties") or {}).items():
        have = props.setdefault(k, [])
        have += [v for v in vals if v not in have]
    return {**old, "properties": props}


def records_for(root, qid: str, properties, items: dict | None = None) -> list[dict]:
    """The item's record with only `properties` (and what names it), and the records those values point at."""
    schema.load(root=root)
    items = items if items is not None else api.fetch([qid], upstream.folder(root, "wikidata"))
    records, _ = read.convert(items, [qid], mapping.load(root))
    by_id = {r["id"]: r for r in records}
    main = by_id.get(qid)
    if main is None:
        raise SystemExit(f"hydra: {qid} could not be read by this archive's Wikidata map")
    keep = set(properties) | set(BASE)
    main = {**main, "properties": {k: v for k, v in main["properties"].items() if k in keep}}
    out = [main]
    for p, vals in main["properties"].items():
        if p in BASE:
            continue
        out += [by_id[v] for v in vals if v in by_id and v != qid and by_id[v] not in out]
    return _cited(out, qid)


def _cited(records: list[dict], qid: str) -> list[dict]:
    """Each record cites the item as a source document ("Wikidata: <label> (Q…)", the item's address) instead of
    carrying the bare address as its `sourceUrl`, which a page would show as a link to www.wikidata.org."""
    main = records[0]
    doc_id = f"{qid}-wikidata"
    label = (main["properties"].get("name") or [qid])[0]
    doc = {"id": doc_id, "schema": "Article", "properties": {
        "title": [f"Wikidata: {label} ({qid})"], "sourceUrl": [read.URL.format(qid)], "publisher": ["Wikidata"]}}
    out = []
    for r in records:
        props = {k: v for k, v in r["properties"].items() if k != "sourceUrl"}
        out.append({**r, "properties": {**props, "sources": [doc_id]}})
    return [*out, doc]


def import_properties(root, qid: str, properties, items: dict | None = None) -> dict:
    """Write them into collections/wikidata.json (merged with what is there), pin its prefix, rebuild."""
    root = Path(root)
    recs = records_for(root, qid, properties, items)
    cdir = root / layout.COLLECTIONS_DIR
    if (cdir / f"{NAME}.jsonld").is_file():
        raise SystemExit(f"hydra: collection '{NAME}' is a .jsonld file; this adds to {NAME}.json only")
    out = cdir / f"{NAME}.json"
    have = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else []
    by_id = {r["id"]: i for i, r in enumerate(have)}
    for r in recs:
        if r["id"] in by_id:
            have[by_id[r["id"]]] = _merge(have[by_id[r["id"]]], r)
        else:
            by_id[r["id"]] = len(have)
            have.append(r)
    new = NAME not in manifest.prefix_conf(root)["collections"]
    collections_io.write(out, have, False)                      # pins the new collection's prefix
    if new:                                                     # the collection is new here: it is called Wikidata, not wikidata
        manifest.set_collection(root, NAME, title="Wikidata")
    build.build_archive(root)
    return {"imported": qid, "collection": NAME, "properties": sorted(set(properties) - set(BASE)),
            "records": [r["id"] for r in recs]}
