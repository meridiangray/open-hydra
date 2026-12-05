"""layer.py — the rarity scale and its authored layer, `.hydra/rarity.yaml`.

The scale (the one definition; others read it from here):

    1 Common (grey)   2 Uncommon (green)   3 Rare (blue)   4 Epic (purple)   5 Legendary (gold)   6 Mythic (orange)

The file is one mapping, keyed by an entity's H id (`H-d4-7k2m9q4xbz3t`) or a record id:

    H-d4-7k2m9q4xbz3t:
      level: 5                      1..6
      by: agent                     agent | person
      run: 2026-11-27-rarity-oil    the run that set it (an agent's), else empty
      reason: Buys 5% of the company.   required, one line: why this level, in the record's own terms
      pages: [12, 14]               the pages the judgement rests on
      wiki: ...                     optional: how the record compares with its Wikipedia / Wikidata entry (a note only)
      icon: tabler:crown            optional, on a Position: the mark its holders carry (drawn solid in the level's colour)
      show: position                optional, on a Position: the one field its holders' portrait line shows
                                    (a hydra field, or a Wikidata P-code the Wikidata layer maps to one)

    read(root)                      -> {key: entry}; a missing file is {}
    get(root, key)                  -> the entry or None
    put(root, key, level, by, ...)  -> "set" | "kept" (a person's value is never replaced by an agent's)
    set_many(root, items, by, run)  -> {"set": n, "kept": n}, one write
    drop(root, keys)                -> how many entries went (keys of records no longer in the archive), one write
    name(level) / colour(level)     the scale's word and colour for a level

What an entry has in the end (its own level, else its positions', else its archetype's) is shape/rarityof.py: it needs
pages and archetypes, which sit above this base layer.

The caller holds the archive's write lock (the engine's apply does); the write is atomic and the file is authored, so
git records it with the rest."""
from __future__ import annotations

from pathlib import Path

import yaml

from hydra.archive import layout, rulekeys as rk

SCALE = (("Common", "grey"), ("Uncommon", "green"), ("Rare", "blue"), ("Epic", "purple"), ("Legendary", "gold"),
         ("Mythic", "orange"))
LEVELS = tuple(range(1, len(SCALE) + 1))
HIGH = 5                          # Legendary and above: a reason in scale words is required (rarity review)
BY = ("agent", "person")
FILE = layout.RARITY
# the keys of an entry of the file, described once (archive/rulekeys.py); the scale itself is fixed above, not a file
DESC = {"*": [rk.key("level", "level", "Level", "Entry", always=True), rk.key("by", "enum", "By", "Entry", opts=[(b, b.capitalize()) for b in BY]),
              rk.key("run", "text", "Run", "Entry"), rk.key("reason", "text", "Reason", "Entry", always=True),
              rk.key("pages", "nums", "Pages", "Entry"), rk.key("wiki", "text", "Wiki", "Entry"),
              rk.key("icon", "icon"), rk.key("show", "text", "Show", "Entry")]}
READS = rk.reads(DESC)


def name(level: int) -> str:
    return SCALE[int(level) - 1][0]


def colour(level: int) -> str:
    return SCALE[int(level) - 1][1]


def _entry(key, level, by, run="", reason="", pages=(), wiki="", icon="", show="") -> dict:
    if level not in LEVELS or isinstance(level, bool):
        raise ValueError(f"rarity level {level!r} is not one of {LEVELS[0]}..{LEVELS[-1]}")
    if by not in BY:
        raise ValueError(f"rarity `by` is {', '.join(BY)}, not {by!r}")
    if not str(reason or "").strip():
        raise ValueError(f"rarity of {key}: a level needs a reason (why this level, in the record's own terms)")
    out = {"level": level, "by": by, "run": str(run or ""), "reason": str(reason or "").strip(),
           "pages": sorted({int(p) for p in pages or ()})}
    for k, v in (("wiki", wiki), ("icon", icon), ("show", show)):
        if str(v or "").strip():
            out[k] = str(v).strip()
    return out


def read(root) -> dict[str, dict]:
    f = Path(root) / FILE
    if not f.is_file():
        return {}
    doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"{FILE} must be a mapping of key to entry")
    return {str(k): v for k, v in doc.items() if isinstance(v, dict)}


def get(root, key: str) -> dict | None:
    return read(root).get(str(key))


def _write(root, doc: dict) -> None:
    f = Path(root) / FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(yaml.safe_dump(dict(sorted(doc.items())), sort_keys=False, allow_unicode=True), encoding="utf-8")
    tmp.replace(f)


def _put(doc: dict, key: str, entry: dict) -> str:
    old = doc.get(key)
    if old and old.get("by") == "person" and entry["by"] != "person":
        return "kept"
    doc[key] = entry
    return "set"


def put(root, key: str, level: int, by: str, run: str = "", reason: str = "", pages=()) -> str:
    """Set one value; an agent never replaces a person's (-> "kept"), a person always replaces."""
    got = set_many(root, {key: {"level": level, "reason": reason, "pages": pages}}, by, run)
    return "set" if got["set"] else "kept"


def set_many(root, items: dict[str, dict], by: str, run: str = "") -> dict:
    """items: {key: {level, reason, pages}}. One write. -> {"set": n, "kept": n}."""
    doc = read(root)
    n = {"set": 0, "kept": 0}
    for key, v in items.items():
        n[_put(doc, str(key), _entry(key, v.get("level"), by, run, v.get("reason"), v.get("pages"), v.get("wiki"),
                                     v.get("icon"), v.get("show")))] += 1
    if n["set"]:
        _write(root, doc)
    return n


def drop(root, keys) -> int:
    """Remove the entries of `keys` (a record a rebuild replaced leaves its key behind: nothing reads it again). A person's
    entry is removed too: the caller names exactly what goes. One write. -> how many went."""
    doc = read(root)
    gone = [k for k in dict.fromkeys(str(k) for k in keys) if k in doc]
    for k in gone:
        del doc[k]
    if gone:
        _write(root, doc)
    return len(gone)
