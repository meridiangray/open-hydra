"""viewurl.py — the one address every graph view reads (designs D1):

    /<route>?c=<collection or group key>&focus=<record id or H id>&depth=<n>&edges=A,B&from=<year>&to=<year>&within=<collection|universe>

`resolve(wiki, query)` turns the query (parse_qs lists, or plain strings) into what a view can use: `focus` as a page
body, `c` as the pages it names (`bodies`) and the display names those pages' collections go by (`names`, what the
filter chips are called), `depth`, `edges`, `from`, `to`, `within`. A value that names nothing is dropped and its
parameter listed in `ignored`; a view never shows an error for it. `tag()` is the <script> the views read.
"""
from __future__ import annotations

import json

from hydra.archive import collmeta
from hydra.wiki.look import assets
from hydra.universe import layer


def _first(query, k) -> str:
    v = (query or {}).get(k)
    v = v[-1] if isinstance(v, (list, tuple)) else v
    return str(v).strip() if v not in (None, "") else ""


def _bare(key: str) -> str:
    """`self/sources/src-x` or `sources/src-x` -> `src-x`; `self/pollard` -> `pollard`."""
    key = str(key)
    key = key.partition("/")[2] if key.startswith("self/") else key
    return key.removeprefix("sources/")


def body_of(wiki, ref: str) -> str | None:
    """A page body for an H id, a record id (with or without its archive prefix) or a key."""
    if not ref:
        return None
    if ref in wiki.pages:
        return ref
    page = layer.h_of_records(wiki.root)
    hit = page.get(ref) or next((h for r, h in page.items() if r.partition(":")[2] == ref), None)
    if hit in wiki.pages:
        return hit
    try:
        return wiki.page_of_key(ref)
    except Exception:
        return None


def collection_keys(wiki, ref: str) -> tuple[set, set]:
    """-> (collection keys, extra names) a `c` value stands for: a collection key, a `collection_groups` key (its
    member collections), or, for old links, a collection's or group's title."""
    conf = collmeta.meta(wiki.root)
    grp = collmeta.groups(conf)
    low = ref.lower()
    if ref in grp:
        keys, names = set(grp[ref]["collections"]), {grp[ref]["title"]}
    else:
        colls = conf.get("collections") if isinstance(conf.get("collections"), dict) else {}
        keys = {k for k in colls if k == ref or _bare(k) == _bare(ref)} or \
               {k for k in colls if collmeta.collection_title(conf, k).lower() == low}
        names = set()
        for k, g in grp.items():
            if g["title"].lower() == low:
                keys |= set(g["collections"])
                names.add(g["title"])
    keys = {_bare(k) for k in keys}
    if not keys:
        keys = {_bare(ref)}
    return keys, names


def resolve(wiki, query) -> dict:
    out: dict = {"ignored": []}
    ignored = out["ignored"]
    ref = _first(query, "focus")
    if ref:
        b = body_of(wiki, ref)
        if b:
            out["focus"] = b
        else:
            ignored.append("focus")
    depth = _first(query, "depth")
    if depth:
        try:
            out["depth"] = max(1, min(int(depth), 12))
        except ValueError:
            ignored.append("depth")
    edges = [e.strip() for e in _first(query, "edges").split(",") if e.strip()]
    if edges:
        out["edges"] = edges
    for k in ("from", "to"):
        v = _first(query, k)
        if v:
            try:
                out[k] = int(v[:4]) if v[:4].lstrip("-").isdigit() else int(v)
            except ValueError:
                ignored.append(k)
    within = _first(query, "within")
    if within:
        if within in collmeta.WITHIN:
            out["within"] = within
        else:
            ignored.append("within")
    c = _first(query, "c")
    if c and out.get("within") != "universe":
        keys, extra = collection_keys(wiki, c)
        low = {k.lower() for k in keys} | {c.lower()}
        bodies, names = [], set(extra)
        for b in sorted(wiki.listed):
            p = wiki.pages[b]
            mine = {_bare(d).lower() for d in p.get("datasets") or ()} | {str(u).lower() for u in p.get("collections") or ()}
            cats = {str(key).lower() for kind, key in wiki.page_cats.get(b, ()) if kind in ("group", "universe")}
            if low & (mine | cats):
                bodies.append(b)
        if bodies:
            out["bodies"] = bodies
            for k in keys:
                names |= {k, "sources/" + k, collmeta.collection_title(wiki.root, k), collmeta.collection_title(wiki.root, "sources/" + k)}
            names.add(c)
            out["names"] = sorted(n for n in names if n)
        else:
            ignored.append("c")
    out["ignored"] = ignored
    return out


def tag(wiki, query) -> str:
    """The <script> pair a view inlines before its own script: the resolved address, and `HydraView` (assets/viewurl.js)."""
    data = json.dumps(resolve(wiki, query), ensure_ascii=False, separators=(",", ":")).replace("</", r"<\/")
    return (f"<script type=application/json id=view-url>{data}</script>"
            f"{assets.tag('viewurl.js')}")
