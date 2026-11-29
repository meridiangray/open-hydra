"""api/edits.py — re-keying and re-sourcing a saved record: `pin_upstream` and `swap_source`.

Moved from hydra-mcp (plans/imports.md I2c); `hydra_mcp.agent` re-exports these names. Both preview first and write
only with `confirm`."""
from __future__ import annotations

import re
from pathlib import Path

from hydra.sources import provenance
from hydra.schema import loader as schema, keys as hkeys
from hydra.archive import collections_io, layout
from hydra.api import hooks
from hydra.api import sources as src
from hydra.api.sources import existing_source as _existing_source
from hydra.api.errors import IngestError
from hydra.api.recordcheck import _values
from hydra.api.recordread import _keyed
from hydra.api.records import _publish_pinned, _rebuild, _snap
from hydra.records import entities
from hydra.universe import hid


def pin_upstream(root: Path, collection: str, record: str, h: str, confirm: bool = False) -> dict:
    """Pin a saved record to a canonical id: it is that entity from now on (and that H is
    published: its body holds), or give it a key (`wikidata:Q57340`, `acme:EMP-0042`): every
    record holding that key is one entity. The pin goes in the record's `upstream`."""
    if hkeys.parse(h):
        return _pin_key(root, collection, record, h, confirm)
    try:
        _, body = hid.split_pin(h)
    except ValueError:
        raise IngestError(f"'{h}' is neither an H (H-<state><flags>-<12 characters>, or H-<12 characters>) "
                          "nor a key (namespace:key)") from None
    known = entities.built(root).canon
    if body not in known:
        raise IngestError(f"no H {h} in this archive's universe (build first, or check `find_entities`)")
    f = root / layout.COLLECTIONS_DIR / f"{collection}.json"
    stored, lines = _read_collection(f)
    rec = next((r for r in stored or [] if r.get("id") == record), None)
    if rec is None:
        raise IngestError(f"no record '{record}' in collection '{collection}'")
    out = {"record": record, "h": known[body]["h"], "entity": known[body].get("title")}
    if not confirm:
        return {**out, "next": "confirm with the person that this record is that entity, then call again with confirm=true"}
    pins = list(dict.fromkeys([*_values((rec.get("properties") or {}).get("upstream") or []), "H-" + body]))
    rec.setdefault("properties", {})["upstream"] = pins
    _write_collection(f, stored, lines)
    _publish_pinned(root, [rec])
    rep = _rebuild(root)
    hooks.emit("log", root, f"pin_upstream {record} -> H-{body}")
    return {**out, "pinned": True, "build": rep, "snapshot": _snap(root, f"pin {record} to H-{body}")}


def _read_collection(f: Path) -> tuple[list | None, bool]:
    """A collection file's records, and whether it is one record per line (as `import` writes it)
    rather than a JSON array (as `save` does); (None, False) when there is no such file.
    hydra.archive.collections_io: the one reader hydra-ctl, the wiki and this server share."""
    return collections_io.read(f)


def _write_collection(f: Path, records: list, lines: bool) -> None:
    collections_io.write(f, records, lines)


def _pin_key(root: Path, collection: str, record: str, key: str, confirm: bool) -> dict:
    """Add a key to a saved record's `upstream`: it is one entity with every record holding that key."""
    conf = hkeys.load(root)
    k = hkeys.text(conf, key)
    f = root / layout.COLLECTIONS_DIR / f"{collection}.json"
    stored, lines = _read_collection(f)
    rec = next((r for r in stored or [] if r.get("id") == record), None)
    if rec is None:
        raise IngestError(f"no record '{record}' in collection '{collection}'")
    row = _keyed(root).get(k)
    ns = k.split(":", 1)[0]
    out = {"record": record, "key": k, **({"joins": row.get("title"), "h": row["h"]} if row else {}),
           **({} if ns in conf["namespaces"] else
              {"note": f"namespace '{ns}' is not declared in {layout.KEYS}; it merges all the same"})}
    if not confirm:
        return {**out, "next": ("confirm with the person that this record is " + (f"{row.get('title')}" if row else
                                "the entity that key names") + ", then call again with confirm=true")}
    pins = list(dict.fromkeys([*_values((rec.get("properties") or {}).get("upstream") or []), key.strip()]))
    rec.setdefault("properties", {})["upstream"] = pins
    _write_collection(f, stored, lines)
    rep = _rebuild(root)
    hooks.emit("log", root, f"pin_upstream {record} key={k}")
    return {**out, "pinned": True, "build": rep, "snapshot": _snap(root, f"key {record} as {k}")}


_WIKI_LINE = re.compile(r"^\s*Source:\s*https?://\S*wikipedia\.org\S*\s*$", re.I | re.M)


def swap_source(root: Path, collection: str, record: str, source: str, quote: str, confirm: bool = False) -> dict:
    """Re-source a saved record: its Wikipedia citation out, a kept source in. `quote` must be in the kept
    source's text word for word. The record's Wikipedia URLs go, and so do the notes that quote the
    Wikipedia article; every other note stays (structured lines such as `House: ...` included). The new
    source's URL goes in `sourceUrl` (and its id in `sources` where the schema has that), the quote in
    `notes`. Without `confirm`: what would change."""
    text = src.text_of(root, source)
    if text is None:
        raise IngestError(f"no kept source '{source}' with text: fetch_source keeps one")
    if not src.verbatim(quote, [text]):
        raise IngestError("the quote is not in the new source's text word for word: copy the sentence exactly "
                          "(read_source with `find` locates it)")
    new_url = (_existing_source(root, source).get("properties") or {}).get("sourceUrl") or []
    f = root / layout.COLLECTIONS_DIR / f"{collection}.json"
    stored, lines = _read_collection(f)
    rec = next((r for r in stored or [] if r.get("id") == record), None)
    if rec is None:
        raise IngestError(f"no record '{record}' in collection '{collection}'")
    props = rec.setdefault("properties", {})
    before = {k: list(_values(props.get(k) or [])) for k in ("sourceUrl", "sources", "notes")}
    wiki_urls = [u for u in before["sourceUrl"] if "wikipedia.org" in u]
    wiki_urls += [m for n in before["notes"] for m in re.findall(r"https?://\S*wikipedia\.org\S*", n)]
    wiki_text = []
    for u in dict.fromkeys(wiki_urls):
        try:
            wiki_text.append(src.page(u)["text"])
        except IngestError:
            pass
    notes = []
    for n in before["notes"]:
        n2 = _WIKI_LINE.sub("", n).strip()
        if n2 and not (wiki_text and src.verbatim(n2, wiki_text)):     # a quote of the Wikipedia article goes
            notes.append(n2)
    after = {"sourceUrl": list(dict.fromkeys([u for u in before["sourceUrl"] if "wikipedia.org" not in u] + new_url)),
             "notes": notes + [quote.strip()]}
    if "sources" in schema.resolve(rec.get("schema", ""))["props"]:
        after["sources"] = list(dict.fromkeys(before["sources"] + [source]))
    out = {"record": record, "collection": collection, "wikipedia_removed": list(dict.fromkeys(wiki_urls)),
           "before": before, "after": after}
    # a figure the old quotes gave that the new one does not: the record's own fields may now say more than the source
    num = lambda s: set(re.findall(r"\d[\d,.]*", s.replace("£", " ").replace("$", " ")))
    lost = sorted(num(" ".join(n for n in before["notes"] if n not in notes)) - num(quote))
    if lost:
        out["check"] = (f"the old quotes gave {', '.join(lost)}, the new one does not: check that the record's "
                        "fields (amount, dates, share) and status still say only what the new source states "
                        "(\"more than\", \"reportedly\", \"about\" mean a blank field and a caveat status)")
    if not wiki_urls:
        out["note"] = "this record cites no Wikipedia page; the source is added all the same"
    if not confirm:
        return {**out, "next": "confirm with the person, then call again with confirm=true"}
    for k, v in after.items():
        if v:
            props[k] = v
        else:
            props.pop(k, None)
    _write_collection(f, stored, lines)
    rep = _rebuild(root)
    hooks.emit("source", root, source)
    hooks.emit("log", root, f"swap_source {record} -> {source}")
    origin = provenance.origin(new_url[0]) if new_url else "a kept source"
    return {**out, "swapped": True, "build": rep, "snapshot": _snap(root, f"re-sourced {record}: {origin} instead of Wikipedia")}

