"""redirects.py — the body a merged or redirected entry's data is read under (format-upgrade S4, audit §7 step 5).

    chain(body, built, rows)   the live body: through the H-table's written redirects, then the last build's computed ones
    live(root, body)           chain() against this archive's H-table and last universe build
    gathered(root, body)       [live, *every body that redirects to it]: the bodies one entry's stores are read under
    folded(root, by_body, join) {body: value} with each redirected body's value joined into its live body's (the live
                               body's own value wins: mappings key by key, lists in order; `join=first` keeps it whole)

Readers of the body-keyed stores (`records/entities.STORES`: articles, enrich, `arc-H`, `geo-H`, `hdn-`, `sug-`,
chats, favorites ...) read through these, so a merged entry keeps its data on read before `entities.rekey` has moved
it. Read once per change of the H-table or the parsed canon (cached on their stat).
"""
from __future__ import annotations

from pathlib import Path

from hydra.archive import layout
from hydra.universe import hid, layer, table

_CACHE: dict[str, tuple[tuple, dict, dict]] = {}


def chain(body: str, built: dict, rows: dict) -> str:
    """`body` through the H-table's written redirects and the last build's computed ones, to the H holding it now."""
    seen = set()
    while body not in seen:
        seen.add(body)
        nxt = (rows.get(body) or {}).get("redirect") or (built.get(body) or {}).get("redirect")
        if not nxt:
            break
        body = nxt
    return body


def _stat(p: Path) -> tuple:
    try:
        s = p.stat()
        return s.st_mtime_ns, s.st_size
    except OSError:
        return 0, 0


def _maps(root) -> tuple[dict, dict]:
    """({redirected body: live body}, {live body: [bodies redirected to it]})."""
    root = Path(root)
    if not layer.is_universe(root):
        return {}, {}
    canon = root / layout.UNIVERSE_PARSED / "canon.jsonl"
    stamp = (_stat(canon), _stat(root / layout.CANON))
    hit = _CACHE.get(str(root))
    if hit and hit[0] == stamp:
        return hit[1], hit[2]
    built = {r["body"]: r for r in layer.read_parsed(root, "canon.jsonl", missing=[]) if isinstance(r, dict) and r.get("body")}
    rows = table.load(root)
    fwd = {}
    for b in sorted({*(b for b, r in built.items() if r.get("redirect")), *(b for b, r in rows.items() if r.get("redirect"))}):
        to = chain(b, built, rows)
        if to != b:
            fwd[b] = to
    back: dict[str, list] = {}
    for b, to in sorted(fwd.items()):
        back.setdefault(to, []).append(b)
    _CACHE[str(root)] = (stamp, fwd, back)
    return fwd, back


def _bare(body) -> str:
    body = str(body or "").strip()
    return hid.body(body) if hid.is_h(body) else body


def live(root, body: str) -> str:
    """The body that holds `body`'s entry now (itself when nothing redirects it)."""
    body = _bare(body)
    return _maps(root)[0].get(body, body)


def gathered(root, body: str) -> list[str]:
    """[the live body, *the bodies redirected to it]: every body one entry's stores are kept under."""
    fwd, back = _maps(root)
    body = _bare(body)
    to = fwd.get(body, body)
    return [to, *back.get(to, ())]


def _join(mine, other):
    if isinstance(mine, dict) and isinstance(other, dict):
        return {**other, **mine}
    if isinstance(mine, list) and isinstance(other, list):
        return [*mine, *(x for x in other if x not in mine)]
    if isinstance(mine, set) and isinstance(other, set):
        return mine | other
    return mine


def first(mine, other):
    """A join where the live body's own value stands whole (a choice, not a collection)."""
    return mine


def folded(root, by_body: dict, join=_join) -> dict:
    """`by_body` with each redirected body's value joined into its live body's: by default the live body's own value
    wins key by key (mappings) or comes first (lists); `join=first` keeps it whole. A body nothing redirects is kept
    as it is."""
    fwd = _maps(root)[0]
    if not fwd or not any(b in fwd for b in by_body):
        return by_body
    out: dict = {}
    for b, v in sorted(by_body.items(), key=lambda kv: kv[0] in fwd):      # the live bodies' own values first
        to = fwd.get(b, b)
        out[to] = join(out[to], v) if to in out else v
    return out
