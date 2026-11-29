"""ranges.py — what a party-only property could hold instead of a Place or a Position (the "schema range" error).

`Event.involved` / `organizer`, `Representation.client` / `agent` and every other property whose range is LegalEntity
take a person or a body. A record that names a Place or a Position there gets, beside the error, the ends it most
likely means, from the archive's own records (read only):

    a Place standing for a state      the PublicBody that governs it: a GeoLink `jurisdiction` from the body to the
                                      place or its country (or a body named "Government ..." with that jurisdiction);
                                      none: create "Government of <country>" (previewed, never written here)
    a Position with a dated holder    the holder at the record's date (an Occupancy whose dates hold it), the post
                                      kept as the record's role
    any other Position                the Position's `organization`, the post kept as the record's role
    else                              nothing: the person is asked, with the page image

    suggestions(view, rec, prop, target_id) -> [{kind, label, to, role_prop, role, why, create?}]
    keep_note(rec, prop, target) -> the words "Keep as written" stores

A state is its government; an office acts through its holder or its body.
"""
from __future__ import annotations

import re

from hydra.schema import loader as schema

COUNTRY_WORDS = ("country", "state", "nation", "sovereign state")
ROLE_PROPS = ("role", "namesMentioned")              # where the post is kept: a Representation's role, else the names


def _is(rec: dict | None, parent: str) -> bool:
    s = (rec or {}).get("schema") or ""
    return s in schema.SCHEMA and parent in schema.SCHEMA and schema.is_a(s, parent)


def _local(v) -> str:
    r = str(v or "").strip().rsplit("/", 1)[-1]
    return r.split(":", 1)[1] if ":" in r else r


def _name(rec: dict | None) -> str:
    v = ((rec or {}).get("properties") or {}).get("name") or []
    return str(v[0]) if v else ""


def _date_key(v: str, end: bool = False) -> tuple:
    """An ISO date (or its year, or year and month) as a comparable tuple; a partial end date is its last day."""
    m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", str(v or ""))
    if not m:
        return ()
    y, mo, d = m.group(1), m.group(2), m.group(3)
    return (int(y), int(mo or (12 if end else 1)), int(d or (31 if end else 1)))


def _when(view, rec: dict) -> str:
    for p in ("date", "startDate", "endDate"):
        v = view.prop(rec, p)
        if v:
            return v[0]
    return ""


def _role_prop(rec: dict) -> str | None:
    props = schema.resolve(rec.get("schema") or "Thing")["props"]
    return next((p for p in ROLE_PROPS if p in props), None)


def _countries(view, place_id: str) -> list[str]:
    """The place itself when it is a country, and the country places above it (`parent`) or of its country code."""
    out, seen, cur = [], set(), place_id
    while cur and cur not in seen and cur in view.recs:
        seen.add(cur)
        rec = view.recs[cur]
        kind = " ".join(view.prop(rec, "placeType")).lower()
        if kind in COUNTRY_WORDS or "2" in view.prop(rec, "adminLevel") or not view.prop(rec, "parent"):
            out.append(cur)
        cur = _local((view.prop(rec, "parent") or [""])[0])
    codes = {c.lower() for c in view.prop(view.recs.get(place_id), "country")}
    if codes:
        for rid, rec in view.recs.items():
            if rec.get("schema") == "Place" and rid not in out and {c.lower() for c in view.prop(rec, "country")} & codes \
                    and " ".join(view.prop(rec, "placeType")).lower() in COUNTRY_WORDS:
                out.append(rid)
    return out


def _governing(view, place_id: str) -> list[str]:
    """PublicBody ids that govern the place: a GeoLink `jurisdiction` from the body to the place or its country, or a
    body named "Government ..." whose `jurisdiction` is the place's country code."""
    places = set(_countries(view, place_id)) | {place_id}
    keys = {view.key(p) for p in places}
    out = []
    for rid, rec in view.recs.items():
        if rec.get("schema") != "GeoLink" or "jurisdiction" not in [r.lower() for r in view.prop(rec, "role")]:
            continue
        ent = _local((view.prop(rec, "entity") or [""])[0])
        loc = _local((view.prop(rec, "location") or [""])[0])
        if (loc in places or view.key(loc) in keys) and _is(view.recs.get(ent), "PublicBody") and ent not in out:
            out.append(ent)
    codes = {c.lower() for p in places for c in view.prop(view.recs.get(p), "country")}
    for rid, rec in view.recs.items():
        if rid in out or not _is(rec, "PublicBody") or not _name(rec).lower().startswith("government"):
            continue
        if codes & {c.lower() for c in view.prop(rec, "jurisdiction") + view.prop(rec, "country")}:
            out.append(rid)
    seen, uniq = set(), []
    for rid in out:                                       # one per entity: merged records are one body
        if view.key(rid) not in seen:
            seen.add(view.key(rid))
            uniq.append(rid)
    return uniq


def _holders(view, post_id: str, when: str) -> list[str]:
    """The holders of the post at `when`: Occupancy records of that post whose dates hold it (both ends may be open,
    not both)."""
    if not when:
        return []
    at = _date_key(when)
    out = []
    for rid, rec in view.recs.items():
        if not _is(rec, "Occupancy"):
            continue
        if not any(view.key(_local(p)) == view.key(post_id) for p in view.prop(rec, "post")):
            continue
        s = (view.prop(rec, "startDate") or view.prop(rec, "start") or [""])[0]
        e = (view.prop(rec, "endDate") or view.prop(rec, "end") or [""])[0]
        if not s and not e:
            continue
        if (not s or _date_key(s) <= at) and (not e or at <= _date_key(e, end=True)):
            for h in view.prop(rec, "holder"):
                hid = _local(h)
                if hid in view.recs and view.key(hid) not in {view.key(x) for x in out}:
                    out.append(hid)
    return out


def suggestions(view, rec: dict, prop: str, target_id: str) -> list[dict]:
    """The ends a party-only property could hold instead of the Place or Position `target_id`, best first. [] when
    the archive's records suggest none (the person is asked)."""
    tgt = view.recs.get(target_id)
    if tgt is None:
        return []
    role_prop = _role_prop(rec)
    title = _name(tgt) or target_id
    out: list[dict] = []
    if tgt.get("schema") == "Place":
        for b in _governing(view, target_id):
            out.append({"kind": "government", "label": _name(view.recs[b]) or b, "to": b, "role_prop": None, "role": None,
                        "why": f"'{title}' stands for its state, and a state acts through its government"})
        if not out:
            ctry = next(iter(_countries(view, target_id)), target_id)
            cname = _name(view.recs.get(ctry)) or title
            cname = re.sub(r"^(?:the\s+)?state of\s+", "", cname, flags=re.I)
            new = "publicbody-government-of-" + re.sub(r"[^a-z0-9]+", "-", cname.lower()).strip("-")
            out.append({"kind": "create", "label": f"Government of {cname}", "to": new, "role_prop": None, "role": None,
                        "why": f"no body in the archive governs '{title}'; a new one would be created",
                        "create": [{"id": new, "schema": "PublicBody", "properties": {"name": [f"Government of {cname}"]}},
                                   {"id": f"{new}-jurisdiction", "schema": "GeoLink",
                                    "properties": {"entity": [new], "location": [ctry], "role": ["jurisdiction"]}}]})
        return out
    if tgt.get("schema") == "Position" or _is(tgt, "Position"):
        when = _when(view, rec)
        for h in _holders(view, target_id, when):
            out.append({"kind": "holder", "label": _name(view.recs[h]) or h, "to": h, "role_prop": role_prop,
                        "role": title, "why": f"{_name(view.recs[h]) or h} held '{title}' on {when}; an office acts "
                                                f"through its holder"})
        if out:
            return out
        for o in view.prop(tgt, "organization"):
            oid = _local(o)
            if oid in view.recs and _is(view.recs[oid], "LegalEntity"):
                out.append({"kind": "organization", "label": _name(view.recs[oid]) or oid, "to": oid,
                            "role_prop": role_prop, "role": title,
                            "why": f"'{title}' is a post of {_name(view.recs[oid]) or oid}; an office acts through its body"})
        return out
    return []


def keep_note(rec: dict, prop: str, target: dict | None, target_id: str) -> str:
    """What "Keep as written" stores: the end exactly as the record holds it."""
    return (f"Kept as written: the {prop} of {rec.get('id')} is '{_name(target) or target_id}' "
            f"({(target or {}).get('schema') or 'record'} {target_id}).")
