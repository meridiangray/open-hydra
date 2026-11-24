"""common.py: what the three checks share: reading an archive without writing, the entity of a record, one finding's shape.

A node is an entity by its H id (the universe pages `graphquery._Graph` reads, merged records one node, suppressed
entries left out); an edge is a relationship record. `View` holds the records as collections keep them and, when the
pages are current, the graph; when they are not it is `stale` and entity keys fall back to record ids.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from hydra.structure import graphquery
from hydra.schema import loader as schema
from hydra.archive import collections_io, yamlcache


def local_id(ref) -> str:
    """A record ref as the collection keeps it: `self/pollard-da:p23-t1` -> `p23-t1`."""
    r = str(ref or "").strip().rsplit("/", 1)[-1]
    return r.split(":", 1)[1] if ":" in r else r


def finding(check: str, severity: str, entity: str, records, what: str, fix: str, **kind) -> dict:
    """`kind` is `rule=` (rules, values) or `measure=` (graph)."""
    return {"check": check, "severity": severity, "entity": entity, "records": list(dict.fromkeys(records)),
            **kind, "what": what, "fix": fix}


@contextmanager
def readonly(root):
    """Reading rule files goes through hydra's yaml cache, which saves itself at exit; keep this call from
    leaving it dirty, so nothing under the archive changes."""
    store = yamlcache._store(Path(root))
    was = store["dirty"]
    try:
        yield
    finally:
        store["dirty"] = was


class View:
    def __init__(self, root):
        self.root = Path(root)
        schema.load(self.root)
        self.recs: dict[str, dict] = {}              # local id -> record
        self.coll: dict[str, str] = {}               # local id -> collection name
        for name in collections_io.names(self.root):
            for r in collections_io.read(collections_io.path(self.root, name))[0] or []:
                if isinstance(r, dict) and r.get("id") and r["id"] not in self.recs:
                    self.recs[r["id"]] = r
                    self.coll[r["id"]] = name
        self.graph = None
        self.why = ""
        try:
            self.graph = graphquery._Graph(self.root, build=False)
        except graphquery.GraphError as e:
            self.why = e.why
        self.body: dict[str, str] = {}               # local id of an entity record -> its page's body
        self.members: dict[str, list[str]] = {}      # a page's body -> the local ids of its records
        if self.graph:
            for b, p in self.graph.pages.items():
                for m in p.get("members") or ():
                    self.body.setdefault(local_id(m), b)
                    self.members.setdefault(b, []).append(local_id(m))

    @property
    def stale(self) -> bool:
        return self.graph is None

    def selected(self, records) -> list[str]:
        """The local ids to check: those named (unknown ones left out), else every record."""
        if records is None:
            return list(self.recs)
        want = [local_id(r) for r in records]
        return [r for r in dict.fromkeys(want) if r in self.recs]

    def key(self, rid: str) -> str:
        """The entity a record is: its page's body, else the record id (no pages, or not an entity record)."""
        return self.body.get(rid, rid)

    def h(self, key: str) -> str:
        """The H id of an entity key, else the key itself (a record id)."""
        p = self.graph.pages.get(key) if self.graph else None
        return p["h"] if p else key

    def label(self, key: str) -> str:
        p = self.graph.pages.get(key) if self.graph else None
        return p["title"] if p else (name_of(self.recs.get(key)) or key)

    def prop(self, rec: dict | None, name: str) -> list[str]:
        return [str(v) for v in ((rec or {}).get("properties") or {}).get(name) or [] if v not in (None, "")]

    def values(self, rid: str, name: str) -> list[str]:
        """A property's values over every record of the entity `rid` belongs to (merged records are one entity)."""
        ids = self.members.get(self.body.get(rid, ""), None) or [rid]
        return list(dict.fromkeys(v for i in ids for v in self.prop(self.recs.get(i), name)))

    def quote(self, rec: dict) -> str:
        return " ".join(" ".join(self.prop(rec, "notes")).split())

    def ends(self, rec: dict) -> list[tuple[str, str, dict]]:
        """(property, record id, record) for each entity-typed value of `rec` that is a record of this archive."""
        out = []
        for pname, d in schema.resolve(rec.get("schema") or "Thing")["props"].items():
            if d.get("type") != "entity":
                continue
            for v in self.prop(rec, pname):
                tgt = self.recs.get(local_id(v))
                if tgt is not None:
                    out.append((pname, tgt["id"], tgt))
        return out

    def entity_of(self, rec: dict) -> str:
        """The H id (or record id) a finding about `rec` is filed under: the record's own entity, or for a
        relationship the first end."""
        rid = rec["id"]
        if rid in self.body:
            return self.h(self.body[rid])
        for _p, eid, _t in self.ends(rec):
            return self.h(self.key(eid))
        return rid


def name_of(rec) -> str:
    n = ((rec or {}).get("properties") or {}).get("name") or []
    return str(n[0]) if n else ""


def result(view: View, findings: list[dict], counted: dict) -> dict:
    out = {"findings": findings, "stale": view.stale, "counted": counted}
    if view.stale:
        out["why"] = view.why
    return out
