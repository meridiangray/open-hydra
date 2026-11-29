"""runcheck.py — the count steps of the Timeline and Finance run definitions (hydra-docs plans/assemble.md §5).

    check(root, collections, name)       -> {left, listed, counted, said}   read only, never builds
    keep(root, task, name, collections)  the run's collections, kept for the task's count
    left(root, task, name)               -> {open, unhandled, swept}         the count step (`verify: run_left:<name>`)

`name` is `dates` (Timeline) or `amounts` (Finance). What is counted is code's: `hydra.checks.values` on the run's
records, the rules of that name (a date or an amount its own quote does not state, dates out of order or against a
birth or death, a currency that is no ISO code or not the quote's). A finding is handled when it is gone (the record
now says what its quote says) or a question for the person names its record. What is only listed, never counted:
dated things with no date (dates), amounts with no currency or no date (amounts). Nothing is guessed, so those stay
as the source has them.
"""
from __future__ import annotations

from pathlib import Path

from hydra.archive import collections_io
from hydra.checks import values as cvalues
from hydra.enrich import links
from hydra.review import questions as Q
from hydra.schema import loader as schema

PASSES = {"dates": ("date-in-quote", "date-order", "birth-conflict", "before-birth", "after-death"),
          "amounts": ("amount-in-quote", "currency-code", "currency-in-quote")}
DATES = ("date", "startDate", "endDate")
LIST_CAP = 40


class RunCheckError(ValueError):
    pass


def _name(name: str) -> str:
    if name not in PASSES:
        raise RunCheckError(f"`kind` is one of {', '.join(PASSES)}")
    return name


def _records(root: Path, collections) -> list[dict]:
    out = []
    for c in collections or ():
        f = collections_io.path(root, c)
        if not f.is_file():
            raise RunCheckError(f"no collection {c} in this archive (`collections` lists them)")
        out += [r for r in collections_io.read(f)[0] or [] if isinstance(r, dict) and r.get("id")]
    return out


def _has(r: dict, *props) -> bool:
    p = r.get("properties") or {}
    return any(v not in (None, "") for k in props for v in (p.get(k) or ()))


def _is(r: dict, kind: str) -> bool:
    s = r.get("schema") or "Thing"
    return s in schema.SCHEMA and schema.is_a(s, kind)


def _listed(recs: list[dict], name: str) -> list[dict]:
    """What is only listed: dated things with no date; amounts with no currency or no date."""
    out = []
    for r in recs:
        label = ((r.get("properties") or {}).get("name") or [r.get("schema") or "Record"])[0]
        if name == "dates" and _is(r, "Interval") and not _has(r, *DATES):
            out.append({"record": r["id"], "schema": r.get("schema"), "name": label, "why": "no date"})
        if name == "amounts":
            gaps = ([] if not _has(r, "amount") or _has(r, "currency") else ["amount with no currency"]) + \
                   ([] if not _has(r, "sharesValue") or _has(r, "sharesCurrency") else ["share value with no currency"]) + \
                   (["amount with no date"] if _has(r, "amount") and _is(r, "Interval") and not _has(r, *DATES) else [])
            if gaps:
                out.append({"record": r["id"], "schema": r.get("schema"), "name": label, "why": ", ".join(gaps)})
    return out


def _asked(root: Path) -> set[str]:
    """The record ids a question for the person names (open, answered or dismissed)."""
    return {str(x).split(":", 1)[-1] for q in Q.load(root) for x in q.get("records") or ()}


def check(root, collections, name: str) -> dict:
    root = Path(root)
    name = _name(name)
    recs = _records(root, collections)
    ids = sorted({str(r["id"]).split(":", 1)[-1] for r in recs})
    got = cvalues.value_check(root, records=ids)
    asked = _asked(root)
    found = [f for f in got.get("findings") or () if f.get("rule") in PASSES[name]]
    left = [{k: f.get(k) for k in ("rule", "severity", "what", "records")} for f in found
            if not any(r in asked for r in f.get("records") or ())]
    listed = _listed(recs, name)
    word = {"dates": "date", "amounts": "amount"}[name]
    said = [f"{name.capitalize()}: {len(left)} {word} finding{'s' if len(left) != 1 else ''} still to fix or ask about"
            + (f" (of {len(found)})" if len(found) != len(left) else "") + "."]
    said += [f"{name.capitalize()}: {f['what']} ({', '.join(f['records'][:3])})" for f in left[:LIST_CAP]]
    if listed:
        said.append(f"Listed as written: {len(listed)} record{'s' if len(listed) != 1 else ''} with "
                    + ("no date" if name == "dates" else "an amount lacking its currency or date") + ": "
                    + ", ".join(f"{x['name']} ({x['record']})" for x in listed[:LIST_CAP])
                    + (f" and {len(listed) - LIST_CAP} more" if len(listed) > LIST_CAP else "") + ".")
    return {"kind": name, "collections": list(collections or ()), "left": left, "listed": listed[:LIST_CAP],
            "counted": {"records": len(recs), "findings": len(found), "left": len(left), "listed": len(listed)},
            "said": said}


def keep(root, task: str | None, name: str, collections) -> None:
    _records(Path(root), collections)                        # a collection that is not there is refused here
    links.keep_pass_scope(root, task, _name(name), collections)


def left(root, task: str | None, name: str) -> dict:
    """The task's count: the findings of that name on the run's records that are neither fixed nor asked."""
    colls = links.pass_scope(root, task, _name(name))
    if colls is None:
        return {"open": None, "unhandled": [], "swept": False}
    got = check(root, colls, name)
    return {"open": len(got["left"]), "unhandled": [f["what"] for f in got["left"][:20]], "swept": True}
