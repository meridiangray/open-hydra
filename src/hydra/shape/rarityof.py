"""rarityof.py — the rarity an entry has, and where it comes from (the resolver; the scale and the store are
hydra/rarity/layer.py, kept at the base layer, so what needs positions and archetypes sits here beside archetypes).

First hit wins:
  1. set       a level on the entry itself: `.hydra/rarity.yaml`, a person's value over an agent's
  2. position  the highest level of the Position records the entry holds or held (a link from the entry to a Position
               page, Occupancy in the default roles); "King" set Legendary makes each King's holder Legendary in context
  3. archetype the highest `rarity:` of the archetypes the entry fits (shape/archetypes.py)

    Resolver(root, pages)   pages: {body: built page}; asked once per build (the wiki keeps one)
      .of(body)             -> {level, name, source, by, why, via, icon, show} or None
                               why the reason (the entry's, its position's, its archetype's `rarity_reason`)
                               source set | position | archetype; via the position's or archetype's name ("" for set);
                               icon an icon name (the position row's `icon`, the archetype's `icon`) or "";
                               show the one field its holders' portrait line shows, or ""
      .all()                -> {body: that}, every entry that has a level
      .title(r)             -> "Legendary · Heads a state · from King": the hover: level, the reason, where it comes from

    field(root, schema, show) -> the hydra field `show` names: itself, or the field the Wikidata layer maps a P-code to
"""
from __future__ import annotations

from hydra.rarity import layer
from hydra.schema import loader as hschema
from hydra.shape import archetypes
from hydra.wikidata import mapping


def keys(p: dict) -> list[str]:
    """The ids a layer row may be written under for a page: its H id, its body, and each record it is made of
    (`pos-8j776v085v`, `saud:pos-8j776v085v`, `self/saud:pos-8j776v085v`)."""
    out = [p.get("h") or "", p.get("body") or ""]
    for m in p.get("members") or ():
        tail = str(m).split("/", 1)[-1]
        out += [str(m), tail, tail.split(":", 1)[-1]]
    return [k for k in dict.fromkeys(out) if k]


def _is(schema: str, kind: str) -> bool:
    try:
        return hschema.is_a(schema, kind)
    except Exception:
        return False


def field(root, schema: str, show: str) -> str:
    """The hydra field a `show` names: a property name as it is, a Wikidata code through wikidata.yaml (the schema's
    own map, then a parent's, then the common one); "" when the code maps to no field."""
    if not show or not (show[0] == "P" and show[1:].isdigit()):
        return show or ""
    m = mapping.load(root)
    try:
        chain = hschema.ancestors(schema) or (schema,)
    except Exception:
        chain = (schema,)
    for scope in [m["properties"].get(s) or {} for s in chain] + [m["common"]]:
        got = scope.get(show) if isinstance(scope, dict) else None
        got = got.get("to") if isinstance(got, dict) else got
        if isinstance(got, str) and got:
            return got
    return ""


class Resolver:
    def __init__(self, root, pages: dict):
        self.root, self.pages = root, pages
        self.rows = layer.read(root)
        try:
            self.defs = {a: d for a, d in archetypes.definitions(root).items() if d.get("rarity")}
        except archetypes.ArchetypeError:
            self.defs = {}
        self._fit: dict | None = None
        self._got: dict = {}

    # ---- the three sources
    def _row(self, p: dict) -> dict | None:
        for k in keys(p):
            r = self.rows.get(k)
            if r and r.get("level") in layer.LEVELS:
                return r
        return None

    def _arch(self, body: str) -> list[str]:
        if self._fit is None:
            self._fit = {}
            if self.defs:                                         # measuring is the costly part: only when a rule is rated
                ps = {b: p for b, p in self.pages.items() if any(_is(p.get("schema") or "", s) for d in self.defs.values() for s in d["schema"])}
                defs = archetypes.definitions(self.root)
                self._fit = archetypes.fits(archetypes.measure(self.root, ps, defs), defs)
        return [a for a in self._fit.get(body, ()) if a in self.defs]

    def _out(self, level, source, by, why, via, icon, show) -> dict:
        return {"level": level, "name": layer.name(level), "source": source, "by": by, "why": why, "via": via,
                "icon": icon or "", "show": show or ""}

    def of(self, body: str) -> dict | None:
        if body in self._got:
            return self._got[body]
        p = self.pages.get(body)
        got = None
        if p:
            r = self._row(p)
            if r:
                got = self._out(r["level"], "set", r.get("by") or "", r.get("reason") or "", "", r.get("icon"), r.get("show"))
            if not got:
                held = []
                for rel in p.get("relations") or ():
                    o = self.pages.get(rel.get("other"))
                    if rel.get("side") == "source" and o and _is(o.get("schema") or "", "Position") and self._row(o):
                        held.append(o)
                if held:
                    o = max(held, key=lambda o: (self._row(o)["level"], bool(self._row(o).get("icon")), o.get("title") or ""))
                    r = self._row(o)
                    got = self._out(r["level"], "position", r.get("by") or "", r.get("reason") or "", o.get("title") or "",
                                    r.get("icon"), r.get("show"))
            if not got:
                fits = self._arch(body)
                if fits:
                    a = max(fits, key=lambda a: (self.defs[a]["rarity"], a))
                    d = self.defs[a]
                    got = self._out(d["rarity"], "archetype", "archetype", d["rarity_reason"], d["label"], d["icon"], d["show"])
        self._got[body] = got
        return got

    def all(self) -> dict[str, dict]:
        return {b: r for b in self.pages if (r := self.of(b))}

    @staticmethod
    def title(r: dict) -> str:
        """The hover: the level, why it is that level, and (a position's or archetype's) where it comes from."""
        parts = [r["name"], r.get("why") or ""]
        if r["source"] != "set" and not (r.get("why") or "").startswith(r["via"]):         # said already when the reason opens with its name
            parts.append(f"from {r['via']}")
        return " · ".join(p for p in parts if p)
