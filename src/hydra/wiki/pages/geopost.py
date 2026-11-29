"""geopost.py — what the Atlas card writes and reads (the live wiki, this machine only): one aspect of an entry at a
time, through the same paths the agent uses (`hydra.geo.bind.site`, `set_primary`, `edit_geolink`).

    POST /geo/site      {entity, role, register: key | point: [lon, lat] | geometry | with: a vehicle, replace?: geo link record, confirm?: bool,
                         kind?, precision?, radius?, name?, startDate?, endDate?, source?, quote?}: the Tools tab's card (geopick.js)
                        without `confirm`: what it would write (lines, warnings); with it: writes, snapshots
    POST /geo/primary   {entity, locations: [body] | "auto", confirm?: bool}
    POST /geo/repoint   {place, register: key, confirm?: bool}: a place the check flagged, pointed at its namesake
    POST /geo/draw      {entity | new, archetype | kind, geometry, name?, aspect?, confirm?}: a drawn Feature and its GeoLink (D10)
    POST /geo/redraw    {feature, geometry, confirm?}: a Feature's shape redrawn
    GET  /geo/entries?q=   the entries a drawing can be linked to, by name (`s=Vessel,Airplane`: only those types)
    GET  /geo/cites/<body>.json?q=  the kept sources of one entry, and sentences of each that hold the words of `q`
    GET  /geo/at?point=lon,lat      the places of the register that hold a point, widest first: {chain: [{key, name, level, population?}]}
    GET  /geo/inside?near=lon,lat&km=  |  ?within=<GeoJSON polygon>   the entries a ring or an area holds, nearest first
    GET  /geo/aspects/<body>.json   the aspects of one entry and the register's candidates for the empty ones
    GET  /geo/within?key=&q=        the places one level inside a register place (countries without a key)

Local only: names are matched against the register on this machine and never sent anywhere.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from hydra.api import sources as msrc
from hydra.geo import aspects, bind, conf as gconf, draw as gdraw, query, shapes
from hydra.geo.query import GeoError, load
from hydra.wiki.labels import labgeo

WHO = "wiki"


class Refused(ValueError):
    pass


def _entity(data: dict) -> str:
    ent = str(data.get("entity") or "").strip()
    if not ent:
        raise Refused("No such entity.")
    return ent


def _location(data: dict) -> dict:
    prec = str(data.get("precision") or "").strip()
    radius = data.get("radius")
    if data.get("geometry") is not None:
        return {"geometry": data["geometry"], "precision": prec or "drawn"}
    if data.get("with"):
        return {"entity": str(data["with"])}
    if data.get("point") is not None:
        p = data["point"]
        if not (isinstance(p, list) and len(p) == 2 and shapes.point(p[1], p[0])):
            raise Refused("A point is [longitude, latitude].")
        out = {"point": [round(float(p[0]), shapes.DECIMALS), round(float(p[1]), shapes.DECIMALS)],
               "precision": prec or "approximate"}
        if radius not in (None, ""):
            try:
                out["radius"] = float(radius)
            except (TypeError, ValueError):
                raise Refused("The radius is metres.") from None
        return out
    key = str(data.get("register") or "").strip()
    if not key:
        raise Refused("Pick a place or a point.")
    return {"register": key}


def _lines(root, plan_row: dict, replace: dict | None) -> list[str]:
    conf = gconf.load(root)
    label = (conf["roles"].get(plan_row["role"]) or {}).get("label") or plan_row["role"].title()
    if plan_row.get("kind") in conf["kinds"]:
        label = f"{conf['kinds'][plan_row['kind']]['label']} · {label}"
    pt = (plan_row.get("feature") or {}).get("centroid")
    out = [f"{label}: " + (f"a point at {pt[1]:.4f}, {pt[0]:.4f}" if pt else plan_row["location"]["title"])
           + (" = main place" if plan_row.get("note") else "")]
    if plan_row.get("place", {}).get("new"):
        out.append("A new place in the archive")
    if replace:
        out.append(f"Replaces {replace['title']}")
    return out


def _old(root, record: str | None) -> dict | None:
    """The geo link being replaced: its record and the place it names."""
    if not record:
        return None
    m = load(root)
    for row in m.rows.values():
        for s in row.get("geolinks") or ():
            if record in (s.get("records") or ()):
                return {"record": record, "title": s.get("title") or m.title(s["location"])}
    raise Refused("That geo link is gone.")


def site(root, data: dict) -> dict:
    root = Path(root)
    item = {"entity": _entity(data), "location": _location(data), "role": str(data.get("role") or "").strip() or None}
    if not item["role"]:
        raise Refused("Say which aspect.")
    for field in ("kind", "name", "startDate", "endDate"):
        if str(data.get(field) or "").strip():
            item[field] = str(data[field]).strip()
    if str(data.get("source") or "").strip():
        item["sources"] = [str(data["source"]).strip()]
    if str(data.get("quote") or "").strip():
        item["notes"] = [str(data["quote"]).strip()]
    old = _old(root, data.get("replace"))
    try:
        plan = bind.plan_site(root, [item])
    except GeoError as e:
        raise Refused(str(e)) from None
    if plan["errors"]:
        raise Refused(plan["errors"][0]["error"])
    row = plan["geolinks"][0]
    if item.get("notes") and item.get("sources"):                      # the quote stands in the source's text, word for word
        texts = [t for sid in item["sources"] if (t := msrc.text_of(root, sid))]
        if not texts or not msrc.verbatim(item["notes"][0], texts):
            raise Refused("The quote is not in the source's text word for word.")
    if not data.get("confirm"):
        return {"ok": True, "lines": _lines(root, row, old), "warnings": row.get("warnings") or [],
                "primary": row.get("primary_now") or []}
    try:
        done = bind.site(root, [item], confirm=True, who=WHO)
        if old and old["record"] != row["geolink"]:
            bind.edit_geolink(root, old["record"], {"remove": True}, confirm=True, who=WHO)
    except GeoError as e:
        raise Refused(str(e)) from None
    return {"ok": True, "written": done["written"], "snapshot": done.get("snapshot"), "entity": row["entity"]["body"],
            "primary": (done["geolinks"][0].get("primary_after") or [])}


def primary(root, data: dict) -> dict:
    root = Path(root)
    locs = data.get("locations")
    if locs not in (None, "", "auto") and not (isinstance(locs, list) and all(isinstance(x, str) for x in locs)):
        raise Refused("locations: places, or auto.")
    try:
        out = bind.set_primary(root, _entity(data), locs, confirm=bool(data.get("confirm")), who=WHO)
    except GeoError as e:
        raise Refused(str(e)) from None
    return {"ok": True, **{k: out[k] for k in ("now", "to", "primary_after", "warning") if k in out}}


def repoint(root, data: dict) -> dict:
    """A flagged Place pointed at another register place (geo/fit.py): the preview without `confirm`, the write with it."""
    body, key = str(data.get("place") or "").strip(), str(data.get("register") or "").strip()
    if not body or not key:
        raise Refused("Say which place, and which register place.")
    try:
        out = bind.repoint(root, body, key, who=WHO, confirm=bool(data.get("confirm")))
    except GeoError as e:
        raise Refused(str(e)) from None
    return {"ok": True, **out}


def read_aspects(root, body: str, model=None) -> dict:
    try:
        return aspects.aspects(root, body, model)
    except GeoError as e:
        raise Refused(str(e)) from None


def read_within(key: str | None, q: str | None) -> dict:
    try:
        return aspects.within(key or None, (q or "")[:80])
    except (GeoError, aspects.register.RegisterError) as e:
        raise Refused(str(e)) from None


def read_shape(key: str | None) -> dict:
    """A register place's outline (a town: its point), simplified to 500 m, for the picker to draw."""
    try:
        g = aspects.register.store().shape(str(key or ""), 500)
    except aspects.register.RegisterError as e:
        raise Refused(str(e)) from None
    if not g:
        raise Refused("The register holds nothing with that key.")
    return g


def draw(root, data: dict) -> dict:
    """A drawn shape as a Feature and a GeoLink: the preview without `confirm`, the write with it (D10)."""
    try:
        out = gdraw.write(Path(root), data, WHO)
    except GeoError as e:
        raise Refused(str(e)) from None
    return {"ok": True, **out}


def redraw(root, data: dict) -> dict:
    try:
        out = gdraw.edit(Path(root), data.get("feature"), data.get("geometry"), bool(data.get("confirm")), WHO)
    except GeoError as e:
        raise Refused(str(e)) from None
    return {"ok": True, **out}


SKIP = ("Feature", "Place", "GeoLink")


def read_entries(wiki, q: str, types: str = "") -> list[dict]:
    """The entries whose name (or alias) holds every word of `q`, for the picker: at most 12, the better matches first.
    `types` (comma separated) keeps only entries of those types."""
    words = [w for w in (q or "").lower().split() if w][:6]
    only = {t.strip() for t in (types or "").split(",") if t.strip()}
    if not words:
        return []
    hits = []
    for r in wiki.search_rows:
        if r["s"] in SKIP or (only and r["s"] not in only):
            continue
        t = r["t"].lower()
        hay = t + " " + " ".join(str(a).lower() for a in r.get("a") or ())
        if all(w in hay for w in words):
            hits.append((0 if t.startswith(words[0]) else 1, len(t), r))
    return [{"b": r["b"], "t": r["t"], "k": wiki.type_label(r["s"]), "s": r["s"]} for *_, r in sorted(hits, key=lambda x: x[:2])[:12]]


def read_cites(wiki, body: str, q: str = "") -> dict:
    """The kept sources of one entry, each with up to five of its sentences that hold a word of `q` (a place's name):
    {sources: [{id, t, q: [sentence]}]}. A quote the card sends is checked against the source's text word for word (bind.site)."""
    p = wiki.pages.get(body)
    if not p:
        raise Refused("No such entry.")
    words = re.findall(r"\w{3,}", (q or "")[:80].lower())[:4]
    out = []
    for sid, title, text in labgeo.texts_of(wiki.root, p):
        if not sid:
            continue                                        # the entry's own notes are no kept source
        got = []
        for sent in re.split(r"(?<=[.!?])\s+|\n+", text):
            sent = " ".join(sent.split())
            if 30 <= len(sent) <= 400 and not sent.isupper() and words and any(re.search(rf"\b{re.escape(w)}", sent.lower()) for w in words):
                got.append(sent)
                if len(got) == 5:
                    break
        out.append({"id": sid, "t": title, "q": got})
    return {"sources": out[:12]}


def read_inside(wiki, qs: dict) -> dict:
    """What a ring or an area holds, nearest first (hydra.geo.query.query over the last build; nothing leaves the machine):
    {rows: [{b, t, k, role, at, km?}]}. `near` is "lon,lat" with `km`; `within` a GeoJSON polygon."""
    first = lambda k: (qs.get(k) or [""])[0]
    near_q = bool(first("near"))
    try:
        if first("near"):
            lon, lat = (float(x) for x in first("near").split(",")[:2])
            res = query.query(wiki.root, near={"point": [lon, lat], "km": float(first("km") or 0)}, primary_only=False,
                              include_context=True, limit=60)
        elif first("within"):
            res = query.query(wiki.root, within={"geometry": json.loads(first("within"))}, primary_only=False,
                              include_context=True, limit=60)
        else:
            raise Refused("Say near or within.")
    except (GeoError, ValueError, TypeError) as e:
        raise Refused(str(e)) from None
    return {"rows": [{"b": h["body"], "t": h["title"], "k": wiki.type_label(h["schema"]), "role": h.get("role"),
                      "at": h.get("location_title"), **({"km": h["km"]} if "km" in h else {})}
                     for h in res["results"] if h["schema"] not in ("Feature", "GeoLink") and h["body"] in wiki.pages
                     and not (near_q and h["schema"] == "Place" and not h.get("km"))]}        # the area that holds the centre is not inside the ring


def read_at(root, point: str) -> dict:
    """The register's places holding a point (country, region, district, town), from this machine: the card's Place."""
    try:
        lon, lat = (float(x) for x in (point or "").split(",")[:2])
        got = bind.resolve(root, point=[lon, lat])
    except (GeoError, ValueError, TypeError) as e:
        raise Refused(str(e)) from None
    return {"chain": [{k: c[k] for k in ("key", "name", "level", "population") if k in c} for c in got.get("chain") or ()]}
