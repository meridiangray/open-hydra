"""table.py — the H-table (`universe/canon.jsonl`): the universe's promises.

One row per H that something depends on; an H nobody has published or decided
has no row (state c, derived again by every build). A row:

    {"h": "H-d0-7k2m9q4xbz3t",          state only: the flags digit is always 0 here
     "anchor": "self/case:a1",           the record ref the body was derived from
     "members": ["reg/r9", "self/case:a1"],   record refs when it was written (its basis)
     "not": ["q3v8..."],                 bodies it must never merge with
     "redirect": "7k2m...",              merged into another H (written by review)
     "title": "Cy Vale",                 its title when written (a tombstone keeps it)
     "seq": 4, "published": "2026-11-03", "decided": "2026-11-03",
     "by": "...", "source": "..."}       who wrote it, and on what evidence (pins)

Only review and publishing write it, and a state only moves forward (c -> p -> d).
A build reads it and computes flags into `universe/.parsed/`.

The H change log (`universe/changes.jsonl`, format-upgrade S5): `save` appends one row per H-table row it
changes, so every writer logs without code of its own. Append-only, never rewritten:

    {"at": "2026-11-26T14:03:11Z", "verb": "merge", "h": "H-d0-…", "other": "<body>",
     "by": "...", "source": "...", "row": {the canon row as written, or null when it went}}

    verb      publish | decide | merge | reject | split | redirect | rekey | remove | seeded: the writer's word
              (`save(why=...)`), else read from the change (a new row, a redirect, a raised state, moved records)
    log(root)              -> [row] in the order written
    seed(root)             one `seeded` row per H-table row the log does not hold yet (`hydra-ctl upgrade`) -> how many
    unexplained(root)      -> [body]: H-table rows whose last log row is not the row (an edit by hand, or a writer that
                           does not log); `check` reports them
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

from hydra.archive import io, layout, writelock
from hydra.build import gencache
from hydra.universe import hid

RANK = {"c": 0, "p": 1, "d": 2}


def load(root) -> dict:
    """-> {body: row}, each with its `state` read from `h`."""
    p = Path(root) / layout.CANON
    rows = {}
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                state, _, body = hid.parse(row["h"])
                row["state"] = state or "p"
                rows[body] = row
    return rows


def _written(body: str, row: dict) -> dict:
    """A row as the file holds it: no `state`, no empty values, `h` with flags 0, `h` first."""
    row = {k: v for k, v in row.items() if k != "state" and v not in (None, [], "")}
    row["h"] = hid.fmt(body, hid.parse(row["h"])[0] or "p", 0)
    return dict(sorted(row.items(), key=lambda kv: kv[0] != "h"))


def save(root, rows: dict, why: dict | None = None) -> None:
    """Write the H-table, and append a log row for each row this changes. `why`: {body: (verb, other body or None)}
    for the rows whose change the writer names (a merge's survivor, both sides of a reject or a split)."""
    p = Path(root) / layout.CANON
    with writelock.hold(root):            # a writer holds it across load and save (review does); this one covers the rest
        before = {b: _written(b, r) for b, r in load(root).items()}
        after = {b: _written(b, r) for b, r in rows.items()}
        out = [json.dumps(after[b], ensure_ascii=False)
               for b, _ in sorted(rows.items(), key=lambda kv: (kv[1].get("seq", 0), kv[0]))]
        io.write_atomic(p, "".join(l + "\n" for l in out))
        _append(root, [_entry(b, before.get(b), after.get(b), (why or {}).get(b))
                       for b in sorted(set(before) | set(after)) if before.get(b) != after.get(b)])
    gencache.touch(root)                # a live wiki's next look at the H-table, in this request too, sees the write


# ---- the H change log ------------------------------------------------------------------------------------------------

def _verb(old: dict | None, new: dict | None) -> str:
    if new is None:
        return "remove"
    state = hid.parse(new["h"])[0]
    if old is None:
        return "decide" if state == "d" else "publish"
    if new.get("redirect") and new.get("redirect") != old.get("redirect"):
        return "redirect"
    if RANK.get(state, 0) > RANK.get(hid.parse(old["h"])[0], 0):
        return "decide" if state == "d" else "publish"
    if (new.get("anchor"), new.get("members")) != (old.get("anchor"), old.get("members")):
        return "rekey"
    return "decide" if state == "d" else "publish"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _entry(body: str, old: dict | None, new: dict | None, why: tuple | None) -> dict:
    verb, other = why if why else (_verb(old, new), None)
    row = new if new is not None else old
    if verb == "redirect" and not other:
        other = new.get("redirect")
    e ={"at": _now(), "verb": verb, "h": row["h"], "other": other, "by": row.get("by"), "source": row.get("source"),
         "row": new}
    return {k: v for k, v in e.items() if v is not None or k == "row"}


def _append(root, entries: list[dict]) -> None:
    if not entries:
        return
    p = Path(root) / layout.CHANGES
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))


def log(root) -> list[dict]:
    """The change log's rows, in the order written; a line that is not JSON is skipped."""
    p = Path(root) / layout.CHANGES
    out = []
    for line in p.read_text(encoding="utf-8").splitlines() if p.is_file() else ():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("h"), str):
            out.append(e)
    return out


def _last(root) -> dict:
    """{body: the last log row about it}."""
    return {hid.parse(e["h"])[2]: e for e in log(root)}


def seed(root) -> int:
    """One `seeded` row per H-table row the log holds nothing about (an archive written before the log). -> how many."""
    have = _last(root)
    rows = {b: _written(b, r) for b, r in load(root).items()}
    new = [{"at": _now(), "verb": "seeded", "h": r["h"], **{k: r[k] for k in ("by", "source") if r.get(k)}, "row": r}
           for b, r in sorted(rows.items(), key=lambda kv: (kv[1].get("seq", 0), kv[0])) if b not in have]
    _append(root, new)
    return len(new)


def unexplained(root) -> list[str]:
    """The H-table rows whose last log row is not the row as the file holds it (edited by hand, or written by a hydra
    that does not log), and bodies the log says are in the table that are not."""
    last = _last(root)
    rows = {b: _written(b, r) for b, r in load(root).items()}
    return sorted(b for b in set(rows) | set(last) if (last.get(b) or {}).get("row") != rows.get(b))


def promote(rows: dict, body: str, state: str, *, anchor: str, members, title: str = "",
            today: str | None = None, **extra) -> dict:
    """Write or raise a row to `state` (never lowers one). A new row, or a decision,
    takes `members` as its basis; publishing an existing row leaves its basis alone."""
    today = today or date.today().isoformat()
    row = rows.get(body)
    if row is None:
        row = rows[body] = {"h": hid.fmt(body, state), "state": state, "anchor": anchor,
                            "members": sorted(members),
                            "seq": 1 + max((r.get("seq", 0) for r in rows.values()), default=0)}
    if RANK[state] > RANK[row["state"]]:
        row["state"] = state
        row["h"] = hid.fmt(body, state)
    if state == "d":
        row["members"] = sorted(members)
        row.pop("redirect", None)
    if title:
        row["title"] = title
    row.setdefault("published", today)
    if state == "d":
        row["decided"] = today
    row.update({k: v for k, v in extra.items() if v})
    return row


def follow(rows: dict, body: str) -> str:
    """A body, through any written redirects, to the H it ends at."""
    seen = set()
    while body in rows and rows[body].get("redirect") and body not in seen:
        seen.add(body)
        body = rows[body]["redirect"]
    return body
