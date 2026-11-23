"""geopost.py — what the Atlas card writes and reads (the live wiki, this machine only): one aspect of an entry at a
time, through the same paths the agent uses (`hydra.geo.bind.site`, `set_primary`, `edit_geolink`).

    POST /geo/site      {entity, role, register: key | point: [lon, lat], replace?: geo link record, confirm?: bool}
                        without `confirm`: what it would write (lines, warnings); with it: writes, snapshots
    POST /geo/primary   {entity, locations: [body] | "auto", confirm?: bool}
    POST /geo/draw      {entity | new, archetype | kind, geometry, name?, aspect?, confirm?}: a drawn Feature and its GeoLink (D10)
    POST /geo/redraw    {feature, geometry, confirm?}: a Feature's shape redrawn
    GET  /geo/entries?q=   the entries a drawing can be linked to, by name
    GET  /geo/aspects/<body>.json   the aspects of one entry and the register's candidates for the empty ones
    GET  /geo/within?key=&q=        the places one level inside a register place (countries without a key)

Local only: names are matched against the register on this machine and never sent anywhere.
"""
from __future__ import annotations

from pathlib import Path

from hydra.geo import aspects, bind, conf as gconf, draw as gdraw, shapes
from hydra.geo.query import GeoError, load

WHO = "wiki"


class Refused(ValueError):
    pass


def _entity(data: dict) -> str:
    ent = str(data.get("entity") or "").strip()
    if not ent:
        raise Refused("No such entity.")
    return ent


def _location(data: dict) -> dict:
    if data.get("point") is not None:
        p = data["point"]
        if not (isinstance(p, list) and len(p) == 2 and shapes.point(p[1], p[0])):
            raise Refused("A point is [longitude, latitude].")
        return {"point": [round(float(p[0]), shapes.DECIMALS), round(float(p[1]), shapes.DECIMALS)],
                "precision": "approximate"}
    key = str(data.get("register") or "").strip()
    if not key:
        raise Refused("Pick a place or a point.")
    return {"register": key}


def _lines(root, plan_row: dict, replace: dict | None) -> list[str]:
    label = (gconf.load(root)["roles"].get(plan_row["role"]) or {}).get("label") or plan_row["role"].title()
    pt = (plan_row.get("feature") or {}).get("centroid")
    out = [f"{label}: " + (f"a point at {pt[1]:.4f}, {pt[0]:.4f}" if pt else plan_row["location"]["title"])]
    if plan_row.get("place", {}).get("new"):
        out.append("A new place in the archive")
    if replace:
        out.append(f"Replaces {replace['title']}")
    if plan_row.get("note"):
        out.append("It becomes the main place")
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
    old = _old(root, data.get("replace"))
    try:
        plan = bind.plan_site(root, [item])
    except GeoError as e:
        raise Refused(str(e)) from None
    if plan["errors"]:
        raise Refused(plan["errors"][0]["error"])
    row = plan["geolinks"][0]
    if not data.get("confirm"):
        return {"ok": True, "lines": _lines(root, row, old), "warnings": row.get("warnings") or [],
                "primary": row.get("primary_now") or []}
    try:
        done = bind.site(root, [item], confirm=True, who=WHO)
        if old and old["record"] != row["geolink"]:
            bind.edit_geolink(root, old["record"], {"remove": True}, confirm=True, who=WHO)
    except GeoError as e:
        raise Refused(str(e)) from None
    return {"ok": True, "written": done["written"], "snapshot": done.get("snapshot"),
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


def read_entries(wiki, q: str) -> list[dict]:
    """The entries whose name (or alias) holds every word of `q`, for the picker: at most 12, the better matches first."""
    words = [w for w in (q or "").lower().split() if w][:6]
    if not words:
        return []
    hits = []
    for r in wiki.search_rows:
        if r["s"] in SKIP:
            continue
        t = r["t"].lower()
        hay = t + " " + " ".join(str(a).lower() for a in r.get("a") or ())
        if all(w in hay for w in words):
            hits.append((0 if t.startswith(words[0]) else 1, len(t), r))
    return [{"b": r["b"], "t": r["t"], "k": wiki.type_label(r["s"]), "s": r["s"]} for *_, r in sorted(hits, key=lambda x: x[:2])[:12]]
