"""collmeta.py — what hydra.yaml says about a collection beyond its records: a display title, view handles, groups.

    collections.<key>.title                   what readers see in place of the key
    collections.<key>.views.<view>            true | false | a spec | a list of specs (SPEC_KEYS only)
    collection_groups.<key>                   {title, description, collections: [...]}

`collection_title(root, key)` is the one helper every surface uses; it falls back to the source entry's own title (a source
collection with one entry), then the key.
`view_url(view, c, spec)` builds the address every view reads (designs D1):
    /<route>?c=<collection or group>&focus=&depth=&edges=a,b&from=&to=&within="""
from __future__ import annotations

import urllib.parse
from pathlib import Path

from hydra.build import gencache
from hydra.sources import sourcetitle
from hydra.archive import layout, yamlcache, resources

SPEC_KEYS = ("focus", "depth", "edges", "from", "to", "within", "title")
KNOWN_VIEWS = ("org", "links", "radial", "map", "timeline", "graph")
VIEWS = (*KNOWN_VIEWS, "panel")        # every view check_view knows: the collection views and the panel
WITHIN = ("collection", "universe")
ROUTES = {"org": "/org", "radial": "/radial", "map": "/atlas", "timeline": "/years", "graph": "/graph"}   # links has no page of its own
VIEW_LABEL = {"org": "Org chart", "links": "Links", "radial": "Radial", "map": "Atlas", "timeline": "Timeline", "graph": "Graph"}


def meta(root_or_conf) -> dict:
    """hydra.yaml as a dict (a dict passed in is returned as it is)."""
    if isinstance(root_or_conf, dict):
        return root_or_conf
    doc = yamlcache.load(Path(root_or_conf) / layout.MANIFEST) or {}
    return doc if isinstance(doc, dict) else {}


_RO: dict = {}


def _meta_ro(root_or_conf) -> dict:
    """meta(), shared and not copied, for lookups that only read it (a page asks a title per collection: each meta() is a
    stat and a deep copy of hydra.yaml). Read again when the file changes."""
    if isinstance(root_or_conf, dict):
        return root_or_conf
    f = Path(root_or_conf) / layout.MANIFEST
    return gencache.kept(root_or_conf, "collmeta.meta", lambda: meta(root_or_conf) if f.is_file() else {},
                         authored=lambda: gencache.files_stamp([f]))       # compared once per request under a live wiki


def _entry(conf: dict, key: str) -> dict:
    colls = conf.get("collections")
    e = colls.get(key) if isinstance(colls, dict) else None
    return e if isinstance(e, dict) else {}


def collection_title(root_or_conf, key: str) -> str:
    """The collection's `title` in hydra.yaml, else the key (a `sources/` prefix is looked through)."""
    conf = _meta_ro(root_or_conf)
    for k in (key, str(key).partition("/")[2] or key, str(key).removeprefix("sources/")):
        t = _entry(conf, k).get("title")
        if isinstance(t, str) and t.strip():
            return t.strip()
    return sourcetitle.scrub(source_title(root_or_conf, key)) or key          # a scraped title's UI words ("ChevronChevron…") left out


DEFAULT_ICON = "tabler:folder"


def collection_icon(root_or_conf, key: str) -> str:
    """The collection's `icon` in hydra.yaml (an icon-library name), else the folder."""
    ic = _entry(_meta_ro(root_or_conf), key).get("icon")
    return ic if isinstance(ic, str) and ic.strip() else DEFAULT_ICON


def source_title(root, key: str) -> str:
    """The title of a source collection's single entry (`src-en-wikipedia-org` -> that article's own title), else ''.
    Only a folder is read; a conf dict has no sources."""
    if isinstance(root, dict):
        return ""
    name = str(key).removeprefix("sources/").rpartition("/")[2]
    f = Path(root) / layout.SOURCE_ENTRIES / f"{name}.json"
    if not name:
        return ""
    import json

    def make():
        try:
            return _one_title(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return ""
    return gencache.kept(root, f"collmeta.title:{name}", make,
                         authored=lambda: gencache.files_stamp([f]))       # compared once per request under a live wiki


_TITLES: dict = {}


def _one_title(recs) -> str:
    if not isinstance(recs, list) or len(recs) != 1 or not isinstance(recs[0], dict):
        return ""
    t = (recs[0].get("properties") or {}).get("title")
    t = t[0] if isinstance(t, list) and t else t
    return t.strip() if isinstance(t, str) else ""


def groups(root_or_conf) -> dict:
    """{key: {title, collections, description}} of the well-formed `collection_groups` (`description` only when the group has one)."""
    raw = meta(root_or_conf).get("collection_groups")
    out = {}
    for k, g in (raw.items() if isinstance(raw, dict) else ()):
        if isinstance(g, dict):
            cols = g.get("collections")
            out[str(k)] = {"title": str(g.get("title") or k),
                           "collections": [str(c) for c in cols] if isinstance(cols, list) else [],
                           **({"description": str(g["description"]).strip()} if str(g.get("description") or "").strip() else {})}
    return out


def specs(raw) -> list[dict]:
    """The specs a view entry stands for: [] when off, [{}] for `true`, else the mappings."""
    if raw is True:
        return [{}]
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, list):
        return [s for s in raw if isinstance(s, dict)]
    return []


def enabled(raw) -> bool:
    return bool(specs(raw))


def enabled_views(views) -> list[str]:
    """The views a `views:` mapping switches on (a spec counts as on)."""
    return [v for v, raw in (views.items() if isinstance(views, dict) else ()) if enabled(raw)]


def problems(views, focus_ok=None) -> list[str]:
    """What is wrong with a `views:` mapping: unknown views, bad spec shapes, unknown keys, a focus that names nothing.
    `focus_ok(focus) -> bool` says whether a focus resolves (None: not checked)."""
    out = []
    if not isinstance(views, dict):
        return ["views must be a mapping of view to true, false, a spec or a list of specs"]
    for v, raw in views.items():
        if v not in KNOWN_VIEWS:
            out.append(f"unknown view {v}; known: {', '.join(KNOWN_VIEWS)}")
            continue
        if isinstance(raw, bool):
            continue
        items = raw if isinstance(raw, list) else [raw]
        for s in items:
            if not isinstance(s, dict):
                out.append(f"{v}: a spec is a mapping of {', '.join(SPEC_KEYS)} (or true/false), got {s!r}")
                continue
            out += [f"{v}: unknown spec key {k}; allowed: {', '.join(SPEC_KEYS)}" for k in s if k not in SPEC_KEYS]
            if "depth" in s and (not isinstance(s["depth"], int) or isinstance(s["depth"], bool) or s["depth"] < 1):
                out.append(f"{v}: depth must be a whole number from 1")
            if "edges" in s and not (isinstance(s["edges"], list) and all(isinstance(x, str) for x in s["edges"])):
                out.append(f"{v}: edges must be a list of relationship schemas")
            for k in ("from", "to"):
                if k in s and (not isinstance(s[k], (int, str)) or isinstance(s[k], bool)):
                    out.append(f"{v}: {k} must be a year")
            if "within" in s and s["within"] not in WITHIN:
                out.append(f"{v}: within must be {' or '.join(WITHIN)}")
            if "title" in s and not isinstance(s["title"], str):
                out.append(f"{v}: title must be text")
            f = s.get("focus")
            if f is not None and (not isinstance(f, str) or (focus_ok and not focus_ok(f))):
                out.append(f"{v}: focus {f!r} names no entity")
    return out


def view_url(view: str, collection_or_group: str | None = None, spec: dict | None = None) -> str:
    """`/<route>?c=..&focus=..&depth=..&edges=a,b&from=..&to=..&within=..` (parameters a spec lacks are left out)."""
    spec = spec if isinstance(spec, dict) else {}
    q = []
    if collection_or_group:
        q.append(("c", collection_or_group))
    for k in ("focus", "depth"):
        if spec.get(k) not in (None, ""):
            q.append((k, str(spec[k])))
    if spec.get("edges"):
        e = spec["edges"]
        q.append(("edges", ",".join(map(str, e)) if isinstance(e, (list, tuple)) else str(e)))
    for k in ("from", "to", "within"):
        if spec.get(k) not in (None, ""):
            q.append((k, str(spec[k])))
    if view not in ROUTES:
        raise ValueError(f"view '{view}' has no page; one of {', '.join(ROUTES)}")
    route = ROUTES[view]
    return route + ("?" + "&".join(f"{k}={urllib.parse.quote(v, safe=',')}" for k, v in q) if q else "")


def record_ids(root) -> set[str]:
    """Every record id in the archive's collection files (what a `focus` may name)."""
    import json
    out: set[str] = set()
    files, _ = resources.record_files(root)
    for f in files:
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        for r in doc if isinstance(doc, list) else []:
            if isinstance(r, dict) and r.get("id"):
                out.add(str(r["id"]))
    return out


def focus_checker(root):
    """`focus_ok(focus)`: a record id of the archive, or an H id (shape only: they are minted at build)."""
    ids = record_ids(root)
    return lambda f: f in ids or f.startswith("H-")
