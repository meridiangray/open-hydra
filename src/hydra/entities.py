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

The order `resolve` tries: an H or a bare body (following redirects), then a key, then a record
ref (`self/saud:x`, `saud:x`, or the bare tail `x` when one page holds it), then, only with
`names="unique"`, an exact title that exactly one page has. It is never fuzzy: a near miss, a
part of a title or a shared title is refused with the candidates, never answered with the first
hit. Fuzzy matching lives only in `search`, whose answers are proposals.

A name is never proof that two records are one entity, so `names="refuse"` takes no title at
all (a writer that links records), and `"unique"` takes one only when no other page has it.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path

from hydra import layout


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
                 stamp: tuple = ()):
        from hydra import scope
        self.stamp = stamp
        self.pages, self.by_key, self.by_record, self.by_title, _ = scope._indexes(pages)
        self.canon = {r["body"]: r for r in canon or ()}
        self.table = table or {}
        self.by_tail: dict[str, set] = {}
        for p in pages:
            for m in p.get("members") or ():
                rid = m.split("/", 1)[-1]
                if ":" in rid:
                    self.by_tail.setdefault(rid.split(":", 1)[1], set()).add(p["body"])

    # ---- reading ------------------------------------------------------------------

    def page(self, body: str) -> dict:
        return self.pages[body]

    def records_of(self, body: str) -> list[str]:
        """The record refs an entity is made of (`self/saud:x`)."""
        return list(self.pages[body].get("members") or ())

    def follow(self, body: str) -> str:
        """A body through the build's computed redirects and the H-table's written ones, to the
        H that holds its records now."""
        seen = set()
        while body not in seen:
            seen.add(body)
            nxt = (self.canon.get(body) or {}).get("redirect") or (self.table.get(body) or {}).get("redirect")
            if not nxt:
                break
            body = nxt
        return body

    def candidate(self, body: str) -> dict:
        p = self.pages[body]
        return {"h": p["h"], "body": body, "title": p["title"], "schema": p.get("schema")}

    def _cands(self, bodies) -> list[dict]:
        return [self.candidate(b) for b in sorted(bodies, key=lambda b: (self.pages[b]["title"], b))]

    # ---- resolving ----------------------------------------------------------------

    def _kind(self, bodies, kind: str | None) -> set:
        if not kind:
            return set(bodies)
        from hydra import schema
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
        from hydra.universe import hid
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


_CACHE: dict[str, tuple[tuple, Catalog]] = {}


def _mtime(p: Path) -> int:
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


def catalog(root, build: bool = True) -> Catalog:
    """The entities of the last universe build. `build`: first rebuild the pages when they are
    older than what they are built from (as every reader of them does). Cached per build stamp."""
    from hydra.universe import build as ubuild, layer, table
    root = Path(root)
    if build and layer.is_universe(root) and not ubuild.pages_current(root):
        ubuild.build(root)
    parsed = root / layout.UNIVERSE_PARSED
    stamp = (_mtime(parsed / "pages.jsonl"), _mtime(parsed / "canon.jsonl"), _mtime(root / layout.CANON))
    hit = _CACHE.get(str(root))
    if hit and hit[0] == stamp:
        return hit[1]
    cat = Catalog(layer.read_parsed(root, "pages.jsonl", missing=[]), layer.read_parsed(root, "canon.jsonl", missing=[]),
                  table.load(root), stamp)
    _CACHE[str(root)] = (stamp, cat)
    return cat


def resolve(root, ref, kind: str | None = None, names: str = "refuse") -> Hit:
    """`catalog(root).resolve(...)`."""
    return catalog(root).resolve(ref, kind, names)


def search(root, text: str, kind: str | None = None, limit: int = 10) -> list[dict]:
    return catalog(root).search(text, kind, limit)


def follow(root, body: str) -> str:
    return catalog(root).follow(body)
