"""layer.py — the clusters layer, `.hydra/clusters.yaml`.

A cluster is a judged grouping of records that belong together (the people, bodies, places and ties of one event or stay).
It is its own layer beside the records, never an entity: no H id, no wiki page, not in the entity counts, never a row of
`universe/canon.jsonl`. The file is one mapping, keyed by the cluster's `clu-<body>` id:

    clu-7k2m9q4xbz:
      label: Paris meetings, Nov 1984
      members: [per-d7bxzhejf6, evt-9vrgeagz0r, asc-15j0636xas]   record ids: entities and ties, one may sit in many clusters
      anchor: evt-9vrgeagz0r        optional: the Event record when the cluster is one event (pointed at, never copied)
      basis: free                   free (natural groups); a narrative layer joins here when the standard set stores them
      by: agent                     agent | person
      run: 2026-12-05-clusters-pollard     the run that made it (an agent's), else empty
      stale: [per-gone000000]       members the archive no longer holds after a rebuild, listed and never dropped

    read(root)                          -> {id: entry}; a missing file is {}
    get(root, cid)                      -> the entry or None
    new_id(taken)                       -> a fresh `clu-<10 base32>` id
    put(root, cid, label, members, by, ...)      -> "set" | "kept" (a person's entry is never replaced by an agent's)
    set_many(root, items, by, run)      -> {"set": n, "kept": n}, one write
    drop(root, ids)                     -> how many entries went, one write
    repoint(root, known, merged)        -> {"repointed": n, "stale": n}: members renamed through the build's merge map, a member
                                           the archive lacks marks its cluster stale (never silently dropped), one write
    spine(member_lists)                 -> the records in more than half of the clusters: they hold none together
    pages_of(root, members, leave=spine) -> the page labels the members' citations stand on (derived, never stored)

Pages are not stored: records hold none, citations do (`.hydra/sources/citations.jsonl`, the printed label such as "5" or "I-16",
else the file's own page), so a cluster's pages are always what its members cite now.

The caller holds the archive's write lock (the engine's apply does); the write is atomic and the file is authored, so git
records it with the rest."""
from __future__ import annotations

import random
import re
from pathlib import Path

import yaml

from hydra.api import mint
from hydra.archive import layout, rulekeys as rk
from hydra.sources import citations

PREFIX = "clu"
BASIS = ("free",)                 # "by Phase / Thread" waits for the standard set to store the narrative layers; its names join here
BY = ("agent", "person")
FILE = layout.CLUSTERS
DESC = {"*": [rk.key("label", "text", "Label", "Entry", always=True), rk.key("members", "words", "Members", "Entry"),
              rk.key("anchor", "text", "Anchor", "Entry"),
              rk.key("basis", "enum", "Basis", "Entry", opts=[(b, b.capitalize()) for b in BASIS]),
              rk.key("by", "enum", "By", "Entry", opts=[(b, b.capitalize()) for b in BY]),
              rk.key("run", "text", "Run", "Entry"), rk.key("stale", "words", "Stale", "Entry")]}
READS = rk.reads(DESC)
ID = re.compile(rf"^{PREFIX}-[{mint.ALPHABET}]{{{mint.SIZE}}}$")


def tail(x) -> str:
    """A record id as the layer keeps it: without its collection tag."""
    return str(x).rpartition(":")[2].strip()


def new_id(taken=(), rng=None) -> str:
    rng, used = rng or random.SystemRandom(), set(taken)
    while True:
        cid = f"{PREFIX}-{mint._random_part(rng)}"
        if cid not in used:
            return cid


def _ids(xs) -> list[str]:
    return list(dict.fromkeys(t for t in (tail(x) for x in xs or ()) if t))


def _entry(cid, label, members, by, run="", anchor="", basis="free", stale=()) -> dict:
    if not ID.match(str(cid)):
        raise ValueError(f"a cluster id is {PREFIX}-<{mint.SIZE} base32 characters>, not {cid!r}")
    if by not in BY:
        raise ValueError(f"cluster `by` is {', '.join(BY)}, not {by!r}")
    if basis not in BASIS:
        raise ValueError(f"cluster basis is {', '.join(BASIS)}, not {basis!r}")
    label = " ".join(str(label or "").split())
    if not label:
        raise ValueError(f"cluster {cid}: a cluster needs a label")
    mem = _ids(members)
    if not mem:
        raise ValueError(f"cluster {cid}: a cluster needs members")
    anchor = tail(anchor) if anchor else ""
    if anchor and anchor not in mem:
        raise ValueError(f"cluster {cid}: the anchor {anchor} is not one of its members")
    out = {"label": label, "members": mem}
    if anchor:
        out["anchor"] = anchor
    out.update({"basis": basis, "by": by, "run": str(run or "")})
    gone = [s for s in _ids(stale) if s in mem]
    if gone:
        out["stale"] = gone
    return out


def read(root) -> dict[str, dict]:
    f = Path(root) / FILE
    if not f.is_file():
        return {}
    doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"{FILE} must be a mapping of cluster id to entry")
    return {str(k): v for k, v in doc.items() if isinstance(v, dict)}


def get(root, cid: str) -> dict | None:
    return read(root).get(str(cid))


def _write(root, doc: dict) -> None:
    f = Path(root) / FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(yaml.safe_dump(dict(sorted(doc.items())), sort_keys=False, allow_unicode=True), encoding="utf-8")
    tmp.replace(f)


def _put(doc: dict, cid: str, entry: dict) -> str:
    old = doc.get(cid)
    if old and old.get("by") == "person" and entry["by"] != "person":
        return "kept"
    doc[cid] = entry
    return "set"


def put(root, cid: str, label: str, members, by: str, run: str = "", anchor: str = "", basis: str = "free") -> str:
    """Set one cluster; an agent never replaces a person's (-> "kept"), a person always replaces."""
    got = set_many(root, {cid: {"label": label, "members": members, "anchor": anchor, "basis": basis}}, by, run)
    return "set" if got["set"] else "kept"


def set_many(root, items: dict[str, dict], by: str, run: str = "") -> dict:
    """items: {id: {label, members, anchor?, basis?}}. One write; nothing is written when one is refused. -> {"set": n, "kept": n}."""
    doc = read(root)
    n = {"set": 0, "kept": 0}
    for cid, v in items.items():
        n[_put(doc, str(cid), _entry(cid, v.get("label"), v.get("members"), by, run, v.get("anchor") or "",
                                     v.get("basis") or "free"))] += 1
    if n["set"]:
        _write(root, doc)
    return n


def drop(root, ids) -> int:
    """Remove the clusters named (the caller names exactly what goes, a person's too). One write. -> how many went."""
    doc = read(root)
    gone = [k for k in dict.fromkeys(str(k) for k in ids) if k in doc]
    for k in gone:
        del doc[k]
    if gone:
        _write(root, doc)
    return len(gone)


def repoint(root, known, merged: dict | None = None) -> dict:
    """After a rebuild: each member is renamed through `merged` ({old record id: the one it became}), and a member the archive
    does not hold (`known`: the record ids it has now) marks its cluster stale: listed under `stale`, never dropped. A member that
    is back (or merged into a present one) leaves `stale`. One write, only when something changed. -> {"repointed": n, "stale": n}
    (clusters that changed; clusters stale now)."""
    doc, merged = read(root), {tail(k): tail(v) for k, v in (merged or {}).items()}
    have = {tail(k) for k in known}
    changed = 0
    for cid, e in doc.items():
        mem = _ids(merged.get(tail(m), tail(m)) for m in e.get("members") or ())
        anchor = merged.get(tail(e.get("anchor")), tail(e.get("anchor"))) if e.get("anchor") else ""
        new = {**e, "members": mem}
        if anchor and anchor in mem:
            new["anchor"] = anchor
        stale = [m for m in mem if m not in have]
        new.pop("stale", None)
        if stale:
            new["stale"] = stale
        if new != e:
            doc[cid], changed = new, changed + 1
    if changed:
        _write(root, doc)
    return {"repointed": changed, "stale": sum(1 for e in doc.values() if e.get("stale"))}


# ---- pages: derived from the members' citations ----
RANGE = re.compile(r"^(\d+)\s*[-–]\s*(\d+)$")
LABEL = re.compile(r"^(.*?)(\d+)$")


def _tokens(text: str) -> list[str]:
    out = []
    for t in re.split(r"\s*,\s*", str(text or "").strip()):
        m = RANGE.match(t)
        if m and int(m.group(2)) - int(m.group(1)) <= 60 and int(m.group(1)) <= int(m.group(2)):
            out += [str(n) for n in range(int(m.group(1)), int(m.group(2)) + 1)]
        elif t:
            out.append(t)
    return out


def label_key(label: str) -> tuple:
    """Page labels in reading order: the plain numbers first ("5", "34"), then each series ("I-1", "I-16")."""
    m = LABEL.match(label)
    return (m.group(1), int(m.group(2))) if m else (label, 0)


def page_labels(detail: dict) -> list[str]:
    """One citation's page labels: the printed ones ("5", "I-16"), else the file's own pages."""
    return _tokens(detail.get("pages") or "") or _tokens(detail.get("pdfPages") or "")


def spine(member_lists) -> set[str]:
    """The records in more than half of the clusters (when there are 3 or more): the archive's spine, such as the one person a
    case is about. It does not hold a cluster together, and its own citations are not a cluster's pages."""
    lists = [{tail(m) for m in ms or ()} for ms in member_lists]
    count: dict = {}
    for ms in lists:
        for m in ms:
            count[m] = count.get(m, 0) + 1
    return {m for m, n in count.items() if len(lists) >= 3 and n * 2 > len(lists)}


def pages_of(root, members, cites: dict | None = None, leave=()) -> list[str]:
    """The page labels a set of records stands on, from their citations (`cites`: citations.load(root), read when not given);
    `leave`: records whose own citations do not count (the spine)."""
    if cites is None:
        cites = citations.load(root)
    mine = {tail(m) for m in members} - {tail(m) for m in leave}
    got = {p for (rec, _src), d in cites.items() if tail(rec) in mine for p in page_labels(d)}
    return sorted(got, key=lambda p: (label_key(p)[0] != "", label_key(p)))
