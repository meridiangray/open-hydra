"""entities.py — the one entity layer: what a reference names, strictly.

Every tool that must act on ONE entity turns its reference into a body here, and nowhere else.
It reads only what the last universe build wrote: the pages, the parsed canon (with the
redirects the build computed) and the H-table.

    cat = catalog(root)                 pages + parsed canon + H-table under one build stamp
    cat.resolve(ref, kind=None, names="refuse")
        -> Hit(body, h, how)            how: "h" | "redirect" | "key" | "record" | "title"
        raises Ambiguous (.candidates: [{h, body, title, schema}]) or NotFound
    cat.search(text, kind=None)         candidates for a person or an agent to choose from
    cat.follow(body)                    the live body, through H-table and computed redirects
    cat.page(body) / cat.records_of(body)
    cat.changes(body)                   the H change log's rows about the entry (universe/changes.jsonl, oldest first)
    cat.pages / cat.listed              {body: page}: every page / the pages in scope (scope.yaml); shared, never changed
    cat.canon / cat.report / cat.search_rows / cat.build_id
                                        the parsed canon, report.json, search.json of the same build
    cat.body_of_record(rid)             the one page holding a record of this archive as its own, else None
    built(root)                         -> Built(rows, canon, report): the parsed canon alone (no pages, never rebuilt)
    refresh(root)                       the pages (and `geo/`, written with them) rebuilt when older than their inputs

Every reader of the build's output asks here (tests/test_build_readers.py), never the files: the
catalog guarantees current data. `stamp(root)` is a few stats of the files every build and every
decision rewrites (report.json, the archive build's build.yaml, the H-table); while it stands the
kept catalog is served as it is. When it moves (a build by this process or another: the command
line, the MCP, a run) `catalog` compares the pages with everything they are built from
(`pages_current`) and rebuilds them when stale, then reads them once for the new stamp. Under a
live wiki the stamp is looked at once per request (`gencache.epoch`), and the wiki reads itself
afresh when the build it shows is no longer the catalog's (wiki/site.py). A hand edit of a rule
file is seen at the next build.

The order `resolve` tries: an H or a bare body (following redirects), then a key, then a record
ref (`self/saud:x`, `saud:x`, or the bare tail `x` when one page holds it), then, only with
`names="unique"`, an exact title that exactly one page has. It is never fuzzy: a near miss, a
part of a title or a shared title is refused with the candidates, never answered with the first
hit. Fuzzy matching lives only in `search`, whose answers are proposals.

A name is never proof that two records are one entity, so `names="refuse"` takes no title at
all (a writer that links records), and `"unique"` takes one only when no other page has it.

One build stamp: `catalog` serves canon and pages only from one universe build. An archive build
of a universe of one writes the parsed canon alone (`report.json` `pages_built: false`, the pages
left from an earlier build); `catalog` then rebuilds the pages first, or with `build=False`
raises `Stale` rather than mix the two.

What is kept under a body (format-upgrade §2.4 rule 2, hid-coherence-audit §7 step 4):

    STORES                              every place that keeps data under an entity body: name, what it holds, its uses
    uses(root)                          -> [Use(store, body, file, key, part)] every body every store keeps something under
    keep(root, ref, by)                 -> the body to store under: published first when the last build only computed it
    computed(root, body)                is it computed (no table row, not redirected) in the last build?
    unsafe(root)                        -> [(Use, "computed" | "dead")] the archive stores on a body that may move or is gone
    rekey(root, old, new, confirm)      -> [Move] every store's file, key or value naming `old` moved to `new`
    redirected(root) / rekey_redirected(root, confirm)
                                        the bodies kept under that are merged into another H now, and `rekey` for each

`keep` and `computed` live in `records/keeping.py` (named here too), so the writers this registry
reads its names from can import them while this module imports those writers. The names a store
is read by are looked up when it is read (`_sug()`, ...): a writer may still be loading when
this module is.

A writer gets the body it stores under from `keep`, never from a page alone, so nothing is stored
under a computed body (which moves when the entry gains a key or an earlier record). A merge or a
split moves the stores in `STORES` only through `rekey` (format-upgrade §2.4 rule 2); until it has,
every reader of a store reads a merged entry's data through `universe/redirects` (follow on read).
"""
from __future__ import annotations

import difflib
import json
import os
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Callable

import yaml

from hydra.records import articles, keeping, scope
from hydra.records.keeping import computed, keep  # noqa: F401  (named here with the stores: entities.keep, entities.computed)
from hydra.schema import loader as schema
from hydra.archive import layout, writelock, yamlcache
from hydra.archive.io import write_atomic
from hydra.build import gencache
from hydra.enrich import suggeststate
from hydra.geo import located
from hydra.machine import chatstore
from hydra.review import verdicts as vd
from hydra.shape import archetypes
from hydra.universe import bridge, build as ubuild, hid, layer, redirects, table


class NotFound(LookupError):
    """No entity is the reference. `.candidates` are search hints, never an answer."""

    def __init__(self, ref: str, why: str, candidates: list[dict] | None = None):
        self.ref, self.candidates = ref, candidates or []
        hint = ("; near: " + "; ".join(_line(c) for c in self.candidates)) if self.candidates else ""
        super().__init__(f"{why}{hint}")


class Ambiguous(LookupError):
    """The reference names several entities (or is a name where a name is no proof)."""

    def __init__(self, ref: str, candidates: list[dict], why: str = ""):
        self.ref, self.candidates = ref, candidates
        self.hs = [c["h"] for c in candidates]
        why = why or f"'{ref}' names {len(candidates)} entries"
        super().__init__(f"{why}: " + "; ".join(_line(c) for c in candidates[:12])
                         + (f"; and {len(candidates) - 12} more" if len(candidates) > 12 else "")
                         + ". Pass one of those Hs.")


def _line(c: dict) -> str:
    return f"{c['h']} ({c['title']}, {c['schema']})"


@dataclass(frozen=True)
class Hit:
    body: str
    h: str
    how: str


NAMES = ("refuse", "unique")


class Catalog:
    """One build's entities. Build it with `catalog(root)`, or from pages already in hand."""

    def __init__(self, pages: list[dict], canon: list[dict] | None = None, table: dict | None = None,
                 stamp: tuple = (), report: dict | None = None, search_rows: list | None = None,
                 log: list | None = None):
        self.stamp = stamp
        self.log = log if isinstance(log, list) else []
        self.pages, self.by_key, self.by_record, self.by_title, _ = scope._indexes(pages)
        self.canon = {r["body"]: r for r in canon or ()}
        self.table = table or {}
        self.report = report if isinstance(report, dict) else {}
        self.search_rows = search_rows if isinstance(search_rows, list) else []
        self.by_tail: dict[str, set] = {}
        for p in pages:
            for m in p.get("members") or ():
                rid = m.split("/", 1)[-1]
                if ":" in rid:
                    self.by_tail.setdefault(rid.split(":", 1)[1], set()).add(p["body"])

    # ---- reading ------------------------------------------------------------------

    @property
    def build_id(self) -> str:
        """The universe build these pages are from (report.json `build_id`); '' with none."""
        return str(self.report.get("build_id") or "")

    @cached_property
    def listed(self) -> dict:
        """{body: page} of the pages in scope (scope.yaml); context pages are left out."""
        return {b: p for b, p in self.pages.items() if (p.get("scope") or {}).get("in", True)}

    def page(self, body: str) -> dict:
        return self.pages[body]

    def records_of(self, body: str) -> list[str]:
        """The record refs an entity is made of (`self/saud:x`)."""
        return list(self.pages[body].get("members") or ())

    def body_of_record(self, rid: str, member: str = layer.SELF) -> str | None:
        """The page that holds record `rid` (`saud:x`, or its bare tail `x`) of `member` as its own, in scope or
        not; None when no page does, or several do (a tail two prefixes share)."""
        rid = str(rid or "").strip()
        tail = rid.split(":", 1)[-1]
        got = {b for b in self.by_tail.get(tail, ()) | self.by_record.get(f"{member}/{rid}", set())
               if any(m.startswith(member + "/") and m.split("/", 1)[1].split(":", 1)[-1] == tail
                      for m in self.pages[b].get("members") or ())}
        return next(iter(got)) if len(got) == 1 else None

    def follow(self, body: str) -> str:
        """A body through the build's computed redirects and the H-table's written ones, to the
        H that holds its records now."""
        return redirects.chain(body, self.canon, self.table)

    def changes(self, body: str) -> list[dict]:
        """The H change log's rows about this entry, oldest first: its own H's and those of every H merged into it."""
        live = self.follow(body)
        return [e for e in self.log if self.follow(hid.parse(e["h"])[2]) == live]

    def candidate(self, body: str) -> dict:
        p = self.pages[body]
        return {"h": p["h"], "body": body, "title": p["title"], "schema": p.get("schema")}

    def _cands(self, bodies) -> list[dict]:
        return [self.candidate(b) for b in sorted(bodies, key=lambda b: (self.pages[b]["title"], b))]

    # ---- resolving ----------------------------------------------------------------

    def _kind(self, bodies, kind: str | None) -> set:
        if not kind:
            return set(bodies)
        schema.ensure()
        return {b for b in bodies if b in self.pages and schema.is_a(self.pages[b].get("schema") or "Thing", kind)}

    def _one(self, ref: str, bodies, how: str, kind: str | None) -> Hit:
        got = self._kind(bodies, kind)
        if not got:
            raise NotFound(ref, f"'{ref}' names {', '.join(_line(c) for c in self._cands(bodies))}, which is no {kind}")
        if len(got) > 1:
            raise Ambiguous(ref, self._cands(got))
        (b,) = got
        return Hit(b, self.pages[b]["h"], how)

    def resolve(self, ref, kind: str | None = None, names: str = "refuse") -> Hit:
        """A reference -> Hit(body, h, how), or raises Ambiguous / NotFound. See the module docstring."""
        if names not in NAMES:
            raise ValueError(f"names is one of {NAMES}")
        ref = str(ref or "").strip()
        if not ref:
            raise NotFound(ref, "no entity named: the reference is empty")
        if hid.is_h(ref):
            b = hid.body(ref)
            if b in self.pages or b in self.canon or b in self.table:
                live = self.follow(b)
                if live in self.pages:
                    return self._one(ref, {live}, "h" if live == b else "redirect", kind)
                raise NotFound(ref, f"{ref} has no page in the last universe build")
        k = self.by_key.get(ref.casefold())
        if k:
            return self._one(ref, k, "key", kind)
        r = self.by_record.get(ref) or ((self.by_tail.get(ref) if "/" not in ref and ":" not in ref else None))
        if r:
            return self._one(ref, r, "record", kind)
        t = self.by_title.get(ref.casefold())
        if t:
            if names == "refuse":
                raise Ambiguous(ref, self._cands(self._kind(t, kind) or t),
                                f"'{ref}' is a name, and a name is no proof of identity here")
            return self._one(ref, t, "title", kind)
        raise NotFound(ref, f"nothing in the last build is '{ref}' (an H, a key, a record id"
                       + (" or an exact title)" if names == "unique" else ")"), self.search(ref, kind, limit=5))

    # ---- searching (proposals only) -----------------------------------------------

    def search(self, text: str, kind: str | None = None, limit: int = 10) -> list[dict]:
        """Pages a person or an agent might mean by `text`, best first, each with a `score`:
        an exact title or alias, then a title it begins, a part of a title, then a close spelling.
        Never an identity: a caller picks one and passes its H."""
        q = str(text or "").strip().casefold()
        if not q:
            return []
        pool = self._kind(self.pages, kind)
        scored = []
        for b in pool:
            p = self.pages[b]
            names_ = [p["title"], *(p.get("aliases") or ())]
            best = 0.0
            for n in names_:
                n = str(n).casefold()
                if n == q:
                    s = 1.0
                elif n.startswith(q):
                    s = 0.9
                elif q in n:
                    s = 0.8
                else:
                    r = difflib.SequenceMatcher(None, q, n).ratio()
                    s = round(r * 0.75, 3) if r >= 0.75 else 0.0
                best = max(best, s)
            if best:
                scored.append((-best, p["title"], b, best))
        scored.sort()
        return [{**self.candidate(b), "score": s} for _n, _t, b, s in scored[:limit]]


# ---- the last build, kept current ----------------------------------------------------------------------------------

class Stale(LookupError):
    """The pages on disk are not from the universe build that wrote the parsed canon (an archive build of a
    universe of one writes the canon alone): build the universe, or read with `catalog(root)`, which does."""


_STAMPED = (f"{layout.UNIVERSE_PARSED}/report.json", layout.BUILD_YAML, layout.CANON)


def _stat(p: Path):
    try:
        s = os.stat(p)
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


def stamp(root) -> tuple:
    """Stats of the files every build and every decision rewrites: report.json (each universe build), the archive
    build's build.yaml, the H-table. While they stand, what was read from the last build stands."""
    root = Path(root)
    return tuple(_stat(root / rel) for rel in _STAMPED)


@dataclass
class _Kept:
    quick: tuple                    # stamp() when it was read
    epoch: int | None               # the live wiki's request it was last looked at in (gencache.epoch), None when none serves it
    checked: bool                   # the pages were compared with their inputs at this stamp (`refresh`)
    value: object


_CACHE: dict[tuple[str, str], _Kept] = {}


def _canon_stamp(root) -> tuple:
    """The parsed canon's stat: every build writes it anew, report.json beside it (one folder swap)."""
    return (_stat(Path(root) / layout.UNIVERSE_PARSED / "canon.jsonl"),)


def _look(root: Path, name: str, quick=stamp) -> _Kept | None:
    """What was kept under `name` while nothing it was read from has moved (`quick(root)`): looked at once per request
    under a live wiki, on every call otherwise. A kept value whose stamp moved stays in `_CACHE` (the last one read)
    until a new one replaces it."""
    hit = _CACHE.get((gencache.key(root), name))
    if hit is None:
        return None
    ep = gencache.epoch(root)
    if ep is not None and hit.epoch == ep:
        return hit
    if hit.quick != quick(root):
        return None
    hit.epoch = ep
    return hit


def _keep(root: Path, name: str, quick: tuple, checked: bool, value):
    _CACHE[(gencache.key(root), name)] = _Kept(quick, gencache.epoch(root), checked, value)
    return value


def refresh(root, wait: float | None = None) -> bool:
    """The pages (and `geo/`, which the same build writes) rebuilt when they are older than what they are built from
    (`pages_current`): an archive build of a universe of one writes the parsed canon alone, and any input the pages
    read may have moved. Looked at again once the write lock is held: another process may have built them meanwhile.
    -> whether it rebuilt. `writelock.Busy` when another writer holds the archive longer than `wait` seconds."""
    root = Path(root)
    if not layer.is_universe(root) or ubuild.pages_current(root):
        return False
    with writelock.hold(root, wait=wait):
        if ubuild.pages_current(root):
            return False
        ubuild.build(root)
    return True


def _read(root: Path, quick: tuple) -> Catalog:
    """The pages, canon, report and search rows of one build: read again when a build swapped the folder meanwhile."""
    for _ in range(3):
        report = layer.read_parsed(root, "report.json", missing={})
        report = report if isinstance(report, dict) else {}
        if (root / layout.UNIVERSE_PARSED / "pages.jsonl").is_file() and not report.get("pages_built"):
            raise Stale(f"the pages in {layout.UNIVERSE_PARSED} are from an earlier build than its canon; "
                        f"build the universe first: hydra-ctl universe build {root}")
        pages = layer.read_parsed(root, "pages.jsonl", missing=[])
        canon = layer.read_parsed(root, "canon.jsonl", missing=[])
        search_rows = layer.read_parsed(root, "search.json", missing=[])
        again = layer.read_parsed(root, "report.json", missing={})
        if isinstance(again, dict) and again.get("build_id") == report.get("build_id"):
            break
    return Catalog(pages, canon, table.load(root), (report.get("build_id"), *quick), report, search_rows, table.log(root))


def catalog(root, build: bool = True) -> Catalog:
    """The entities of the last universe build, canon and pages from that one build, kept current (module docstring).
    `build`: when `stamp` moved, first rebuild the pages if they are older than what they are built from; with
    `build=False`, pages left from an earlier build than the canon raise `Stale`. While another writer holds the archive
    (a build of its own under way) the last catalog read is served, and the stamp is looked at again on the next call.
    Shared: never change what it holds."""
    root = Path(root)
    hit = _look(root, "catalog")
    if hit is not None and (hit.checked or not build):
        return hit.value
    if build:
        last = _CACHE.get((gencache.key(root), "catalog"))
        try:
            if refresh(root, wait=0 if last is not None else None):
                hit = None
        except writelock.Busy:
            if last is None:
                raise
            last.epoch = gencache.epoch(root)               # served for the rest of this request; looked at again after
            return last.value
    quick = stamp(root)
    if hit is not None and hit.quick == quick:
        hit.checked = True
        return hit.value
    return _keep(root, "catalog", quick, build, _read(root, quick))


@dataclass(frozen=True)
class Built:
    """The parsed canon and report.json of the last build. Every build writes both (the archive build of a universe
    of one too), so a reader of Hs alone reads them as they are and never waits for the pages."""
    rows: list                      # the parsed canon, in build order
    canon: dict                     # body -> its row
    report: dict
    stamp: tuple


def built(root) -> Built:
    """The last build's parsed canon and report (`Built`), kept while the parsed canon stands (one stat: a batch check
    asks once per record). Never builds."""
    root = Path(root)
    hit = _look(root, "built", _canon_stamp)
    if hit is not None:
        return hit.value
    quick = _canon_stamp(root)
    rows = [r for r in layer.read_parsed(root, "canon.jsonl", missing=[]) if isinstance(r, dict) and r.get("body")]
    report = layer.read_parsed(root, "report.json", missing={})
    return _keep(root, "built", quick, True,
                 Built(rows, {r["body"]: r for r in rows}, report if isinstance(report, dict) else {}, quick))


def record_hs(root) -> dict[str, str]:
    """{record id as the build prefixes it: its H} from the last universe build (the first canon row holding the record)."""
    if not layer.is_universe(root):
        return {}
    out: dict[str, str] = {}
    for row in built(root).rows:
        if row.get("redirect") or not row.get("h"):
            continue
        for m in row.get("members") or ():
            if m.startswith(layer.SELF + "/"):
                out.setdefault(m.split("/", 1)[1], row["h"])
    return out


def resolve(root, ref, kind: str | None = None, names: str = "refuse") -> Hit:
    """`catalog(root).resolve(...)`."""
    return catalog(root).resolve(ref, kind, names)


def search(root, text: str, kind: str | None = None, limit: int = 10) -> list[dict]:
    return catalog(root).search(text, kind, limit)


def follow(root, body: str) -> str:
    return catalog(root).follow(body)


# ---- what is kept under a body: the stores, and `keep` -------------------------------------------------------------

ARCHIVE, CACHE, MACHINE = "archive", "cache", "machine"


@dataclass(frozen=True)
class Use:
    """One body one store keeps something under: what a rekey rewrites and what `check` looks at.
    `file` is archive-relative (a machine store's: its full path); `key` is the verdict key, list or file name that
    holds the body; `part` is where the body sits in it: "file" (the file's name), "key" (a mapping key), "value"
    (an item of a value or a list)."""
    store: str
    body: str
    file: str
    key: str
    part: str


@dataclass(frozen=True)
class Store:
    name: str
    holds: str                      # where, and in what grammar
    uses: Callable                  # uses(root) -> [Use]
    kind: str = ARCHIVE             # archive | cache (rebuilt when missing) | machine (this machine's, outside the archive)
    join: str = "first"             # when `rekey` finds the survivor keeps one too: first (the survivor's stands), union
                                    # (mappings joined, the survivor's wins), lines (ledger rows by id), sections (an
                                    # article's, articles.joined), drop (a cache: the old one goes)


def _rel(root: Path, p: Path) -> str:
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return str(p)


def _yaml(p: Path) -> dict:
    try:
        doc = yamlcache.parse_kept(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, yaml.YAMLError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _body_of(x) -> str | None:
    """The body an H or a bare body names; None for anything else (a key, a record id, a title)."""
    x = str(x).strip()
    return hid.body(x) if hid.is_h(x) else None


def _named(name: str, folder, pattern: str = "*"):
    """A folder of files named `<body>.<ext>`. `folder`: archive-relative, or a function of the root."""
    def uses(root) -> list[Use]:
        root = Path(root)
        d = folder(root) if callable(folder) else root / folder
        out = []
        for f in sorted(d.glob(pattern)) if d.is_dir() else ():
            b = f.name.split(".", 1)[0]
            if hid.BODY.match(b) and f.is_file():
                out.append(Use(name, b, _rel(root, f), f.name, "file"))
        return out
    return uses


def _verdict_files(root: Path, universe: bool) -> list[Path]:
    if universe:
        return [root / layout.UNIVERSE_VERDICTS]
    return vd.files(root)


def _keyed(name: str, prefix, universe: bool = False):
    """Verdict keys `<prefix><body>` or `<prefix><body>.<id>`. `prefix`: a string, or a function giving it."""
    def uses(root) -> list[Use]:
        root, pre = Path(root), prefix() if callable(prefix) else prefix
        out = []
        for f in _verdict_files(root, universe):
            for k in _yaml(f):
                k = str(k)
                b = k[len(pre):].split(".", 1)[0] if k.startswith(pre) else ""
                if hid.BODY.match(b):
                    out.append(Use(name, b, _rel(root, f), k, "key"))
        return out
    return uses


def _sug() -> str:
    return suggeststate.KEY


def _arch() -> str:
    return archetypes.KEY


def _geo_values(root) -> list[Use]:
    """The location bodies a primary-place choice names in its value (`geo-H-<entity>: <body>,<body>`)."""
    root, pre = Path(root), located.GEO_KEY
    out = []
    for f in _verdict_files(root, False):
        for k, v in _yaml(f).items():
            if str(k).startswith(pre) and isinstance(v, str):
                out += [Use("geo-H value", b, _rel(root, f), str(k), "value")
                        for b in (_body_of(x) for x in v.split(",")) if b]
    return out


def _placements(root) -> list[Use]:
    """`plu-H-<child>-<parent>`: a placement decided between two Hs."""
    root = Path(root)
    out = []
    for f in _verdict_files(root, False):
        for k in _yaml(f):
            k = str(k)
            if k.startswith(bridge.PLACE_H):
                child, _, parent = k[len(bridge.PLACE_H):].partition("-")
                out += [Use("plu-H", b, _rel(root, f), k, "key") for b in (child, parent) if hid.BODY.match(b)]
    return out


def _made(root) -> list[Use]:
    """What Dismiss decided in Review's name, by body (`suggest-dismissed.yaml`)."""
    root = Path(root)
    f = root / suggeststate.MADE
    return [Use("sug-made", str(b), _rel(root, f), str(b), "key") for b in _yaml(f) if hid.BODY.match(str(b))]


def _listed(name: str, where: str, lists):
    """YAML files (`where`: a path or a glob) whose lists name Hs; `lists` are dotted paths (`seeds.entities`)."""
    def uses(root) -> list[Use]:
        root = Path(root)
        files = sorted(root.glob(where)) if "*" in where else [root / where]
        out = []
        for f in files:
            doc = _yaml(f)
            for path in lists:
                got = doc
                for part in path.split("."):
                    got = got.get(part) if isinstance(got, dict) else None
                for x in got if isinstance(got, list) else ():
                    b = _body_of(x)
                    if b:
                        out.append(Use(name, b, _rel(root, f), path, "value"))
        return out
    return uses


def _favorites(root) -> list[Use]:
    f = Path(root) / layout.FAVORITES
    try:
        ids = json.loads(f.read_text(encoding="utf-8")).get("ids") if f.is_file() else None
    except (OSError, ValueError, AttributeError):
        ids = None
    return [Use("favorites", x, layout.FAVORITES, "ids", "value")
            for x in ids if isinstance(x, str) and hid.BODY.match(x)] if isinstance(ids, list) else []


def _chats(name: str, folder):
    """Chat sessions named `<UTC start>-<entity body | archive>.jsonl` (machine/chatstore.py)."""
    def uses(root) -> list[Use]:
        root = Path(root)
        d = folder(root)
        out = []
        for f in sorted(d.glob("*.jsonl")) if d.is_dir() else ():
            b = f.stem.partition("-")[2]
            if hid.BODY.match(b):
                out.append(Use(name, b, _rel(root, f), f.name, "file"))
        return out
    return uses


def _chat_dir(root) -> Path:
    return Path(root) / layout.INTERNAL / chatstore.SUB


def _machine_chats(root) -> Path:
    return chatstore.folder(root)


def _probes(root) -> Path:
    return Path(root) / suggeststate.PROBES


_VERDICTS = f"{layout.REVIEW_DIR}/**/verdicts.yaml"

STORES: tuple[Store, ...] = (
    Store("articles", f"{layout.ARTICLES_DIR}/<body>.md: an entry's prose", _named("articles", layout.ARTICLES_DIR, "*.md"),
          join="sections"),
    Store("enrich", f"{layout.ENRICH_DIR}/<body>.jsonl: what Enrich wrote into an entry",
          _named("enrich", layout.ENRICH_DIR, "*.jsonl"), join="lines"),
    Store("arc-H", f"{layout.UNIVERSE_VERDICTS} arc-H-<body>: archetype decisions", _keyed("arc-H", _arch, universe=True),
          join="union"),
    Store("geo-H", f"{_VERDICTS} geo-H-<body>: an entry's chosen primary places", _keyed("geo-H", located.GEO_KEY)),
    Store("geo-H value", f"{_VERDICTS} geo-H-<entity>: <body>,<body>: the places chosen", _geo_values),
    Store("hdn", f"{_VERDICTS} hdn-<body>.<id>: an enrichment kept off the page", _keyed("hdn", vd.HIDE)),
    Store("sug", f"{_VERDICTS} sug-<body>.<id>: a dismissed suggestion", _keyed("sug", _sug)),
    Store("sug-made", f"{layout.REVIEW_DIR}/suggest-dismissed.yaml <body>: what Dismiss decided in Review's name", _made,
          join="union"),
    Store("cap-H", f"{_VERDICTS} cap-H-<body>: an archive's caption pin by H", _keyed("cap-H", bridge.CAP_H)),
    Store("cap", f"{layout.UNIVERSE_VERDICTS} cap-<body>: the universe's caption pin", _keyed("cap", "cap-", universe=True)),
    Store("plu-H", f"{_VERDICTS} plu-H-<child>-<parent>: a placement decided between two Hs", _placements),
    Store("universe collections", f"{layout.UNIVERSE_COLLECTIONS}/*.yaml members: the Hs among them",
          _listed("universe collections", f"{layout.UNIVERSE_COLLECTIONS}/*.yaml", ("members",))),
    Store("scope", f"{layout.SCOPE} seeds.entities, include, exclude: the Hs among them",
          _listed("scope", layout.SCOPE, ("seeds.entities", "include", "exclude"))),
    Store("favorites", f"{layout.FAVORITES} ids: a reader's favourite entries", _favorites),
    Store("chats", f"{layout.INTERNAL}/chats/<start>-<body>.jsonl: chat sessions attached to the archive",
          _chats("chats", _chat_dir)),
    Store("machine chats", "<config>/chats/<archive key>/<start>-<body>.jsonl: this machine's chat sessions",
          _chats("machine chats", _machine_chats), MACHINE),
    Store("probes", f"{layout.CACHE_DIR}/probes/<enricher>/<body>.<ext>: enrichers' kept answers",
          _named("probes", _probes, "*/*"), CACHE, join="drop"),
)


def uses(root, kinds=(ARCHIVE, CACHE, MACHINE)) -> list[Use]:
    """Every body a store of `kinds` keeps something under, store by store."""
    return [u for s in STORES if s.kind in kinds for u in s.uses(root)]


def unsafe(root) -> list[tuple[Use, str]]:
    """The archive's stores (not caches, not this machine's) on a body that may move or is gone: (use, "computed") for
    an H the last build only computed, (use, "dead") for one neither the last build nor the H-table holds, or whose H
    holds no record now. A redirected H is followed on read (S4), so it is neither. [] with no universe build to judge
    by."""
    got = keeping.states(root)
    if not got:
        return []
    built, rows = got
    out = []
    for u in uses(root, (ARCHIVE,)):
        r = built.get(u.body)
        if keeping.is_computed(u.body, built, rows):
            out.append((u, "computed"))
        elif (r is None and u.body not in rows) or (r is not None and "orphaned" in (r.get("flags") or ())):
            out.append((u, "dead"))
    return out


# ---- moving what is kept under a body: `rekey` (format-upgrade S4, audit §7 step 6) -----------------------------------

@dataclass(frozen=True)
class Move:
    """One thing `rekey` does to one `use` of the old body. `to`: the file name or key it takes (for a value: the key or
    list it is rewritten in). `how`: "move"; "join" (the survivor keeps one too, joined by the store's `join`); "drop"
    (the survivor's stands, or a cache); "rewrite" (a value naming the old body names the new); "left" (the survivor
    keeps one too and the store has no way to join the two: it stays, and is read through `follow`)."""
    use: Use
    to: str
    how: str

    def line(self) -> str:
        u = self.use
        if self.how == "rewrite":
            return f"{u.store}: {u.file} {u.key}: H-{u.body} named as the survivor"
        verb = {"move": "->", "join": "joined into", "drop": "dropped (the survivor's stands)",
                "left": "left (the survivor keeps one too)"}[self.how]
        return f"{u.store}: {u.file} {u.key} {verb}" + (f" {self.to}" if self.how in ("move", "join") else "")

    def as_dict(self) -> dict:
        return {"store": self.use.store, "file": self.use.file, "key": self.use.key, "to": self.to, "how": self.how}


def _bare(ref) -> str:
    b = _body_of(ref) if ref else None
    if not b:
        raise ValueError(f"{ref!r} is no H")
    return b


def _path(root: Path, file: str) -> Path:
    p = Path(file)
    return p if p.is_absolute() else root / file


def _keys(f: Path) -> dict:
    return {str(k): v for k, v in _yaml(f).items()}


def _plan_one(root: Path, store: Store, u: Use, old: str, new: str) -> Move:
    to = u.key.replace(old, new)
    if u.part == "value":
        return Move(u, u.key, "rewrite")
    if u.part == "file":
        if not _path(root, u.file).with_name(to).is_file():
            return Move(u, to, "move")
        return Move(u, to, "join" if store.join in ("sections", "lines") else "drop" if store.join == "drop" else "left")
    if store.name == "plu-H" and len(set(to[len(bridge.PLACE_H):].split("-"))) == 1:
        return Move(u, to, "drop")                        # a placement of the entry under itself: nothing to keep
    if to not in _keys(_path(root, u.file)):
        return Move(u, to, "move")
    return Move(u, to, "join" if store.join == "union" else "drop")


def _plan(root: Path, old: str, new: str, stores=None) -> list[Move]:
    out, seen = [], set()
    for s in STORES:
        if stores and s.name not in stores:
            continue
        for u in s.uses(root):
            if u.body == old and (u.store, u.file, u.key) not in seen:
                seen.add((u.store, u.file, u.key))
                out.append(_plan_one(root, s, u, old, new))
    return out


def _join_lines(dst: Path, src: Path) -> None:
    """A ledger's lines after the survivor's, each id once."""
    have = dst.read_text(encoding="utf-8")
    ids = set()
    for line in have.splitlines():
        try:
            ids.add(json.loads(line).get("id"))
        except (ValueError, AttributeError):
            pass
    more = []
    for line in src.read_text(encoding="utf-8").splitlines():
        try:
            i = json.loads(line).get("id")
        except (ValueError, AttributeError):
            continue
        if i not in ids:
            ids.add(i)
            more.append(line)
    if more:
        write_atomic(dst, have.rstrip("\n") + "\n" + "".join(x + "\n" for x in more))


def _apply(root: Path, m: Move, old: str, new: str) -> None:
    u, store = m.use, next(s for s in STORES if s.name == m.use.store)
    f = _path(root, u.file)
    if m.how == "left" or not f.is_file():
        return
    if u.part == "file":
        dst = f.with_name(m.to)
        if m.how == "move":
            f.rename(dst)
            return
        if m.how == "join" and store.join == "sections":
            articles.write(root, new, articles.joined(articles.read(dst), articles.read(f)))
        elif m.how == "join":
            _join_lines(dst, f)
        f.unlink()
        return
    if u.part == "key":
        doc = _keys(f)
        if u.key not in doc:
            return
        v = doc[u.key]
        if m.how == "move":
            vd.set_verdict(f, m.to, v)
        elif m.how == "join" and isinstance(v, dict) and isinstance(doc[m.to], dict):
            vd.set_verdict(f, m.to, {**v, **doc[m.to]})
        vd.set_verdict(f, u.key, None)
        return
    if u.store == "favorites":
        doc = json.loads(f.read_text(encoding="utf-8"))
        doc["ids"] = list(dict.fromkeys(new if x == old else x for x in doc.get("ids") or ()))
        write_atomic(f, json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    elif u.store == "geo-H value":
        v = _keys(f).get(u.key)
        if isinstance(v, str):
            items = [x.strip().replace(old, new) if _body_of(x) == old else x.strip() for x in v.split(",")]
            vd.set_verdict(f, u.key, ",".join(dict.fromkeys(x for x in items if x)))
    else:                                                 # a list of Hs in a YAML file: each names the survivor
        text = f.read_text(encoding="utf-8")
        if old in text:
            write_atomic(f, text.replace(old, new))


def rekey(root, old, new, *, confirm: bool = False, stores=None, by: str = "rekey", message: str | None = None) -> list[Move]:
    """Move everything `STORES` keeps under the H `old` to the H `new` (a merge's survivor, a split's new H): a file
    named by the old body is renamed, a key that holds it is rewritten, a value that names it names the new one. Where
    the survivor keeps one too, the store's `join` decides (`Move`). Both caption grammars stay in their own files.
    `stores`: only these (by name). Without `confirm` nothing is written (the preview); with it, under the write lock,
    the new H published first (`keep`).
    -> the moves. ValueError: `old` or `new` is no H, they are one, or `new` is itself merged into another H."""
    root = Path(root)
    old, new = _bare(old), _bare(new)
    if old == new:
        raise ValueError(f"H-{old} is the H to move to")
    if redirects.live(root, new) != new:
        raise ValueError(f"H-{new} is merged into H-{redirects.live(root, new)}: rekey into that one")
    plan = _plan(root, old, new, stores)
    if confirm and plan:
        with writelock.hold(root, "rekey"):
            keeping.keep(root, new, by=by)
            for m in plan:
                _apply(root, m, old, new)
    return plan


def redirected(root, into: str | None = None) -> list[tuple[str, str]]:
    """[(body, live body)] for every body a store keeps something under that is merged into another H now (the
    H-table's redirects and the last build's); `into`: only those merged into that H."""
    into = _bare(into) if into else None
    got = set()
    for u in uses(root):
        to = redirects.live(root, u.body)
        if to != u.body and (into is None or to == into):
            got.add((u.body, to))
    return sorted(got)


def rekey_redirected(root, *, confirm: bool = False, into: str | None = None, by: str = "rekey",
                     message: str | None = None) -> list[Move]:
    """`rekey` for every pair `redirected` gives: after a merge (`universe merge`, the archive's Same answer) what was
    kept under the merged H moves to the survivor. Preview without `confirm`."""
    root = Path(root)
    pairs = redirected(root, into)
    plan = [m for o, n in pairs for m in _plan(root, o, n)]
    if confirm and plan:
        with writelock.hold(root, "rekey"):
            for o, n in pairs:
                rekey(root, o, n, confirm=True, by=by)
    return plan
