"""missing.py — a date that another date makes expected, and the typed date an answer may carry.

Three rules, the whole list (RULES, LINK): a Person with a death date and no birth date, an Organization with a
dissolution date and no incorporation date, and an Occupancy, Employment or Membership with an end and no start.
Each is one question, `date-<record id>.<property>`. The answer is a date and the state it rests on, or "unknown":
"unknown" is kept as the verdict `date-<id>.<prop>: unknown` so the card is not asked again.

    cards(root)                the open questions, as the Review page's "Dates" cards
    set_date(root, rec, prop, date, state)
                               write one date onto a record of this archive, as one history step; with no source it
                               needs a state (hydra.sources.provenance.STATES, or "approximate" = `_meta.approx: circa`), kept in
                               `_meta.basis` like every other unsourced value (the New entity and quick-change path)
"""
from __future__ import annotations

import re
from pathlib import Path

from hydra.records import collectionops as ops
from hydra.sources import provenance
from hydra.schema import dates, loader as schema, wdprops
from hydra.archive import collections_io, layout, resources
from hydra.review import verdicts as vd

KEY = "date-"
RULES = (("Person", "deathDate", "birthDate", "When was {who} born?"),
         ("Organization", "dissolutionDate", "incorporationDate", "When was {who} founded?"))
LINK = {"Occupancy": "When did {who} start in {post}?", "Employment": "When did {who} start at {post}?",
        "Membership": "When did {who} join {post}?"}
STATES = tuple(provenance.STATES) + ("approximate",)
_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


class Refused(ValueError):
    """What the person reads when the date cannot be written."""


def _pages(root: Path) -> dict:
    return {p["body"]: p for p in resources.read_jsonl_kept(root / layout.UNIVERSE_PARSED / "pages.jsonl")
            if (p.get("scope") or {}).get("in", True)}


def _has(page: dict, prop: str) -> bool:
    return any(b["prop"] == prop and (b.get("values") or ()) for b in page.get("infobox") or ())


def _ids(root) -> set:
    """Every record id the archive's own collections hold (collections_io.find, read once for a whole pass)."""
    out = set()
    for name in collections_io.names(root):
        for r in collections_io.read(collections_io.path(root, name))[0] or []:
            if isinstance(r, dict) and r.get("id") is not None:
                out.add(r.get("id"))
    return out


def _own_rec(root, members, ids: set | None = None) -> str | None:
    """The first record of this archive that makes up the entity (`self/<prefix>:<id>`). `ids`: _ids(root), when the
    caller asks for many entities (else each one reads every collection)."""
    for m in members or ():
        where, _, rid = str(m).partition("/")
        if where != "self" or not rid:
            continue
        if ids is None:
            if collections_io.find(root, rid):
                return rid
        elif rid in ids or (rid.split(":", 1)[1] if ":" in rid else rid) in ids:
            return rid
    return None


def asks(root) -> list[dict]:
    """Every missing date a rule expects: {key, rec, prop, who, h, q, state}; `state` is "unknown" once said so."""
    root = Path(root)
    schema.ensure_for(root)
    pages = _pages(root)
    said, _ = vd.load(root)
    ids = _ids(root)
    out = []

    def add(rec, prop, who, h, q):
        key = f"{KEY}{rec}.{prop}"
        out.append({"key": key, "rec": rec, "prop": prop, "who": who, "h": h, "q": q,
                    "state": "unknown" if said.get(key) == "unknown" else ""})
    for b, p in pages.items():
        kind = p.get("schema") or ""
        if kind not in schema.SCHEMA:
            continue
        for want, have, ask, q in RULES:
            if schema.is_a(kind, want) and _has(p, have) and not _has(p, ask):
                rec = _own_rec(root, p.get("members"), ids)
                if rec:
                    add(rec, ask, p["title"], b, q.format(who=f"“{p['title']}”"))
        for r in p.get("relations") or ():
            if (r.get("side") == "source" and r.get("edge") in LINK and r.get("rec") and r.get("endDate")
                    and not r.get("startDate") and not r.get("inferred")):
                o = pages.get(r.get("other")) or {}
                add(r["rec"], "startDate", p["title"], b,
                    LINK[r["edge"]].format(who=f"“{p['title']}”", post=f"“{o.get('title') or r.get('name') or 'it'}”"))
    return out


def cards(root) -> list[dict]:
    return [{"g": "date", "type": "date", "key": x["key"], "q": x["q"], "why": "", "who": {"name": x["who"], "h": x["h"]},
             "prop": x["prop"]} for x in asks(root) if not x["state"]]


def decided(root) -> list[dict]:
    return [{"key": x["key"], "g": "date", "q": x["q"], "said": "Unknown", "gone": False, "stale": False}
            for x in asks(root) if x["state"]]


def parse(choice: str) -> tuple[str, str]:
    """`set:<date>|<state>` -> (date, state)."""
    date, _, state = str(choice)[len("set:"):].partition("|")
    return date.strip(), state.strip().lower()


def set_date(root, rec_id: str, prop: str, date: str, state: str) -> str:
    """Write `prop` = `date` on the record `rec_id` (this archive's own), one history step."""
    root = Path(root)
    if not _DATE.match(date) or dates.bounds(date) is None:
        raise Refused("Give the date as YYYY, YYYY-MM or YYYY-MM-DD.")
    if not state:
        raise Refused("Needs a source, or a state.")
    if state not in STATES:
        raise Refused("That is not a state.")
    hit = collections_io.find(root, rec_id)
    if not hit:
        raise Refused("That record is not this archive's own to change.")
    f = collections_io.path(root, hit[0][0])
    recs, lines = collections_io.read(f)
    local = rec_id.split(":", 1)[1] if ":" in rec_id else rec_id
    rec = next(r for r in recs if isinstance(r, dict) and r.get("id") in (rec_id, local))
    props = rec.setdefault("properties", {})
    if props.get(prop):
        raise Refused("It already has that date.")
    props[prop] = [date]
    if state == "approximate":
        rec.setdefault("_meta", {}).setdefault("approx", {})[prop] = "circa"
    else:
        rec.setdefault("_meta", {}).setdefault("basis", {})[prop] = state
    wdprops.stamp(rec, prop, rec.get("schema"), root)
    kind = rec.get("schema") or ""
    label = schema.resolve(kind)["props"][prop]["label"] if kind in schema.SCHEMA and prop in schema.resolve(kind)["props"] else prop
    names = props.get("name")
    name = names[0] if isinstance(names, list) and names else rec_id
    try:
        ops._apply(root, f"Add {label} to {name} [{state}]", [f], lambda: collections_io.write(f, recs, lines), None,
                   keep_geo=True)
    except ops.OpError as e:
        raise Refused(f"{e.why}; {e.do}.") from None
    return f"{label}: {date}"
