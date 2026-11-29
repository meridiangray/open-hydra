"""entityact.py — quick changes to one entity from the wiki (POST /entity/act; the action button's ring, assets/act.js).

    {op: "rename", body, name}    the entity takes a new name (owner, 2026-11-19: "Shamir" graduated to "Yitzhak Shamir"):
                                  on each of its own records that names it, the new name goes first and the names it had
                                  are kept as aliases, so a search by the old name still finds it. One history step; a
                                  failed write puts the files back (collectionops._apply)

Only the archive's own records change (a record another archive holds is that archive's)."""
from __future__ import annotations

from hydra.enrich import labels
from hydra.records import collectionops as ops
from hydra.schema import loader as schema, wdprops
from hydra.archive import collections_io, layout
from hydra.api import records as rec_api
from hydra.universe import layer


class Refused(ValueError):
    """What the person reads when the change cannot be made."""


def _own(root, members) -> list[tuple[str, str]]:
    """(collection, record id) for each member record this archive holds: `self/<prefix>:<id>`."""
    out = []
    for m in members or ():
        where, _, rid = str(m).partition("/")
        if where != "self" or not rid:
            continue
        prefix, _, local = rid.rpartition(":")
        for name, rec in collections_io.find(root, rid):
            try:
                same = not prefix or ops.prefix_of(root, name) == prefix
            except Exception:
                same = True
            if same and rec.get("id") in (rid, local):
                out.append((name, rec["id"]))
    return list(dict.fromkeys(out))


# a property that can move a place: the entity's geo links are rebuilt when it changes
_GEO_TYPES = {"country", "address"}
_GEO_PROPS = {"country", "jurisdiction", "citizenship", "nationality", "location", "address", "latitude", "longitude",
              "birthPlace", "deathPlace", "mainCountry", "addressEntity", "region", "city", "postalCode", "street"}


def _prop(root, page, body, data) -> dict:
    """{op: "prop", body, prop, value, source}: one value added to a property of the entity's own record."""
    prop = str(data.get("prop") or "")
    value = " ".join(str(data.get("value") or "").split())
    source = str(data.get("source") or "")
    kind = page.get("schema") or ""
    pdefs = schema.resolve(kind)["props"] if kind in schema.SCHEMA else {}
    d = pdefs.get(prop)
    if not d or d.get("hidden") or prop in ("sources", "upstream"):
        raise Refused(f"{page['title']} has no property {prop or '(none)'}.")
    if not value:
        raise Refused("Give the value.")
    basis = labels.BASES.get(source)                     # V3: "Sourceless" / "Assumed": no citation, kept with the step
    if not source:
        raise Refused("A value needs a source.")
    if not basis and source not in labels._titles(root):
        raise Refused("That is not a local source.")
    own = _own(root, page.get("members"))
    if not own:
        raise Refused("None of its records is this archive's own to add to.")
    coll, rid = own[0]
    f = collections_io.path(root, coll)
    recs, lines = collections_io.read(f)
    rec = next(r for r in recs if r.get("id") == rid)
    props = rec.setdefault("properties", {})
    have = [str(x) for x in (props.get(prop) or [])] if isinstance(props.get(prop), list) else         ([str(props[prop])] if props.get(prop) else [])
    if value in have:
        return {"said": "Already there.", "body": body}
    props[prop] = [*have, value]
    if not basis:
        props["sources"] = list(dict.fromkeys([*(props.get("sources") or []), source]))
    elif basis != "Sourceless":                         # W1: the value's state of knowledge, kept with it, never shown
        rec.setdefault("_meta", {}).setdefault("basis", {})[prop] = basis.lower()
    wdprops.stamp(rec, prop, rec.get("schema") or kind, root)
    # only the new value is checked: the rest of the record may carry older faults that are not this change's
    probe = {"schema": rec.get("schema") or kind, "properties": {"name": [page["title"]], prop: [value], **({} if basis else {"sources": [source]})}}
    report = rec_api.check_records(root, [probe], source=None if basis else {"id": source})
    if not report["ok"]:
        raise Refused("; ".join(report["errors"])[:200])
    geo = d.get("type") in _GEO_TYPES or prop in _GEO_PROPS

    def work():
        collections_io.write(f, recs, lines)
    try:
        ops._apply(root, f"Add {d['label']} to {page['title']}" + (f" [{basis.lower()}]" if basis else ""), [f], work, None, keep_geo=not geo)
    except ops.OpError as e:
        raise Refused(f"{e.why}; {e.do}.") from None
    return {"said": f"{d['label']}: {value}", "body": body}


def act(root, wiki, data: dict) -> dict:
    op, body = str(data.get("op") or ""), str(data.get("body") or "")
    page = wiki.pages.get(body)
    if not page:
        raise Refused("No such entity.")
    if op == "prop":
        return _prop(root, page, body, data)
    if op != "rename":
        raise Refused("Unknown change.")
    name = " ".join(str(data.get("name") or "").split())
    if not name:
        raise Refused("Give the new name.")
    if name == page["title"]:
        return {"said": "No change.", "body": body}
    own = _own(root, page.get("members"))
    if not own:
        raise Refused("None of its records is this archive's own to rename.")
    files, plan = {}, []
    for coll, rid in own:
        f = collections_io.path(root, coll)
        if f not in files:
            files[f] = collections_io.read(f)
        recs, _ = files[f]
        rec = next(r for r in recs if r.get("id") == rid)
        props = rec.setdefault("properties", {})
        names = [str(x) for x in (props.get("name") or [])] if isinstance(props.get("name"), list) else \
            ([str(props["name"])] if props.get("name") else [])
        if not names and rec is not None and "name" not in props:
            continue                                     # a record that does not name it (a link, a document)
        alias = [str(x) for x in (props.get("alias") or [])] if isinstance(props.get("alias"), list) else \
            ([str(props["alias"])] if props.get("alias") else [])
        props["name"] = [name]
        props["alias"] = list(dict.fromkeys([*alias, *(n for n in names if n != name)]))
        if not props["alias"]:
            del props["alias"]
        plan.append(rid)
    if not plan:
        raise Refused("None of its records names it.")

    # a title pinned in review (universe verdicts `cap-<body>`) beats every record's name: a rename moves the pin to
    # the new name, or the page would keep the old title (owner, 2026-11-19: "Shamir" stayed after the rename)
    from pathlib import Path
    import yaml
    vfile = Path(root) / layout.UNIVERSE_VERDICTS
    pinned = vfile.is_file() and f"cap-{body}" in ((yaml.safe_load(vfile.read_text(encoding="utf-8")) or {}))

    def work():
        for f, (recs, lines) in files.items():
            collections_io.write(f, recs, lines)
        if pinned:
            layer.set_pin(root, f"cap-{body}", name)
    try:
        ops._apply(root, f"Rename {page['title']} → {name}", [*files, *([vfile] if pinned else [])], work, None,
                   keep_geo=True)                     # a name cannot move a place
    except ops.OpError as e:
        raise Refused(f"{e.why}; {e.do}.") from None
    return {"said": f"{page['title']} → {name}", "body": body}
