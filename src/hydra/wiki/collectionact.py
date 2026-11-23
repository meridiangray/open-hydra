"""collectionact.py — what the Collections page's side panel changes (POST /collections/act).

    {op: "title",  collection, value}                  the title readers see (hydra.yaml collections.<n>.title); "" puts the key back
    {op: "views",  collection, view, on}               a view prepared or not (collections.<n>.views.<view>)
    {op: "group",  collection, value}                  move it into a group (its key, or "new:Title"), "" takes it out of any
    {op: "rename", collection, value}                  a new key (collectionops.rename: records, prefix and tasks follow)
    {op: "merge",  collection, value}                  join it into the collection `value` (collectionops.merge)
    {op: "icon",   collection, value}                  the icon on the Collections page (hydra.yaml collections.<n>.icon, an icon-library name); "" puts the folder back
    {op: "create", value, title?}                      a new, empty collection
    {op: "scope",  collection, on}                     a seed of the archive's scope (scope.yaml seeds.collections), or background

Every op but title, icon and views previews first: without `confirm` it returns {preview: [lines]} and writes nothing;
with it, it writes (one history step) and returns {said}. Title, icon and views are one small hydra.yaml change each and
write at once (one history step each)."""
from __future__ import annotations

import re
from pathlib import Path

from hydra import collectionops as ops, collmeta, history, manifest

VIEWS = ("org", "graph", "radial", "map", "timeline")


class Refused(ValueError):
    """What the person reads when the change cannot be made."""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def _say(out: dict) -> list[str]:
    """A preview of a collectionops result, as short lines."""
    op, lines = out.get("op"), []
    if op == "collection_rename":
        lines.append(f"“{out['from']}” becomes “{out['to']}”: {out['records']} records, their prefix and tasks follow.")
    elif op == "collection_merge":
        lines.append(f"“{out['from']}” joins “{out['into']}”: {out['moves']} records move"
                     + (f", {len(out['identical_duplicates'])} identical ones are kept once" if out.get("identical_duplicates") else "")
                     + f"; “{out['from']}” is removed.")
        if out.get("views_dropped"):
            lines.append(f"Its view settings go: {', '.join(out['views_dropped'])}.")
    elif op == "collection_create":
        lines.append(f"A new, empty collection “{out['collection']}{'' if out.get('title') else '.'}”" + (f" titled “{out['title']}.”" if out.get("title") else ""))
    elif op == "set_collection_group":
        lines.append(f"Group “{out.get('title') or out['group']}”: {', '.join(out['collections']) or 'no collections (the group goes)'}.")
    return lines


def act(root, data: dict) -> dict:
    root = Path(root)
    op, name = str(data.get("op") or ""), str(data.get("collection") or "")
    value, confirm = data.get("value"), bool(data.get("confirm"))
    try:
        if op == "title":
            title = str(value or "").strip()
            manifest.set_collection(root, name, title=title or None)
            history.auto(root, f"Collection title: {name} → {title or '(the key)'}")
            return {"said": f"Title: {title or name}"}
        if op == "icon":
            icon = str(value or "").strip()
            if icon:
                from hydra import iconlib
                if not iconlib.split(icon) or (iconlib.available() and not iconlib.path(icon)):
                    raise Refused(f"“{icon}” is not an icon in the library.")
            manifest.set_collection(root, name, icon=icon or None)
            history.auto(root, f"Collection icon: {name} → {icon or '(the folder)'}")
            return {"said": f"Icon: {icon or 'folder'}"}
        if op == "views":
            view = str(data.get("view") or "")
            if view not in VIEWS:
                raise Refused(f"A view is one of {', '.join(VIEWS)}.")
            from hydra.wiki import viewcheck
            viewcheck.set_collection_views(root, name, {view: bool(data.get("on"))}, confirm=True)
            return {"said": f"{view}: {'on' if data.get('on') else 'off'}"}
        if op == "group":
            return _group(root, name, str(value or ""), confirm)
        if op == "scope":
            return _scope(root, name, bool(data.get("on")), confirm)
        if op in ("rename", "merge"):
            target = str(value or "").strip()
            if not target:
                raise Refused("Say which collection." if op == "merge" else "Give the new name.")
            out = ops.rename(root, name, target, confirm) if op == "rename" else ops.merge(root, target, name, confirm)
            return {"said": _say(out)[0]} if confirm else {"preview": _say(out)}
        if op == "create":
            key = _slug(value or "")
            if not key:
                raise Refused("Give the new collection a name.")
            out = ops.create(root, key, str(data.get("title") or value or "").strip() or None, confirm)
            return {"said": _say(out)[0], "collection": key} if confirm else {"preview": _say(out), "collection": key}
    except ops.OpError as e:
        raise Refused(f"{e.why}; {e.do}.") from None
    raise Refused("Unknown change.")


def _group(root: Path, name: str, value: str, confirm: bool) -> dict:
    """Move `name` into the group `value` (an existing key, or "new:Title"); "" takes it out of every group."""
    meta = manifest.read(root)
    groups = collmeta.groups(meta)
    if value.startswith("new:"):
        title = value[4:].strip()
        key = _slug(title)
        if not key:
            raise Refused("Give the new group a name.")
    else:
        key, title = value, (groups.get(value) or {}).get("title")
        if key and key not in groups:
            raise Refused(f"No group “{key}.”")
    changes = []                                       # (group, members, title)
    for g, d in groups.items():
        if name in d["collections"] and g != key:
            changes.append((g, [c for c in d["collections"] if c != name], d["title"]))
    if key:
        members = (groups.get(key) or {}).get("collections") or []
        if name not in members:
            changes.append((key, [*members, name], title or key))
    if not changes:
        return {"said": "No change."}
    if not confirm:
        return {"preview": [line for g, m, t in changes for line in _say(ops.set_group(root, g, m, t, False))]}
    for g, m, t in changes:
        ops.set_group(root, g, m, t, True)
    return {"said": f"Moved to {title or key}" if key else "Out of its group"}


def _scope(root: Path, name: str, on: bool, confirm: bool) -> dict:
    """Make `name` one of the scope's seed collections (on), or background. With no seeds every collection is in scope,
    so the first one sent to the background makes all the others seeds. Previews the entries that come in or leave."""
    import yaml
    from hydra import collections_io, layout, schema, scope as sc
    from hydra.universe import layer
    conf = sc.load(root)
    every = collections_io.names(root)
    if name not in every:
        raise Refused(f"No collection “{name}.”")
    seeds = list(conf["seeds"]["collections"]) if sc.active(conf) else list(every)
    if (name in seeds) == on:
        return {"said": "No change."}
    seeds = [*seeds, name] if on else [c for c in seeds if c != name]
    if not seeds:
        raise Refused("It is the last collection in scope: with none left, the whole archive would count as in scope again.")
    new = {**conf, "seeds": {**conf["seeds"], "collections": seeds}}
    schema.ensure()
    ends = {t: (d["edge"]["source"], d["edge"]["target"]) for t, d in schema.SCHEMA.items() if d.get("edge")}
    pages = layer.read_parsed(root, "pages.jsonl", missing=[])
    allb = {p["body"] for p in pages}
    before, after = sc.compute(pages, conf, ends), sc.compute(pages, new, ends)
    was = allb if before is None else set(before)
    now = allb if after is None else set(after)
    lines = [f"“{name}” {'comes into scope' if on else 'goes to the background'}: "
             + (f"{len(now - was)} entries come into scope" if on else f"{len(was - now)} entries leave it")
             + f"; {len(now)} in scope after."]
    if not confirm:
        return {"preview": lines}
    f = root / layout.SCOPE
    doc = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.is_file() else {}
    doc["seeds"] = {**(doc.get("seeds") or {}), "collections": seeds}

    def work():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("# .hydra/rules/scope.yaml — what this archive is about (see hydra's template for every key)\n"
                     + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    try:
        ops._apply(root, f"Scope: {name} {'in scope' if on else 'background'}", [f], work, None, keep_geo=True)
    except ops.OpError as e:
        raise Refused(f"{e.why}; {e.do}.") from None
    return {"said": lines[0]}
