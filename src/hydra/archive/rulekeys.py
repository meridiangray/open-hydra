"""rulekeys.py — the keys of a rule file its loader does not read, for `check` to report.

A rule file (`.hydra/rules/*.yaml`) has no schema: its loader is its definition. Each loader names the keys it reads
as `READS`, `{path: keys}`: a path is dotted from the file's top (`""` is the top), and `*` stands for every value
of a mapping or every item of a list (the names an author chooses: a vocabulary, a namespace, a recipe id). A level
the loader takes as open (P-codes, field names) has no path. A key outside its level's keys is never read; the
loader skips it without a word, so `check` says it.

    unread(doc, reads)    [(where, key, known)]: each key at a named level that its keys do not name
"""
from __future__ import annotations


def _at(node, parts: list[str], where: str):
    if not parts:
        yield where, node
        return
    head, rest = parts[0], parts[1:]
    if head == "*":
        items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
        for k, v in items:
            yield from _at(v, rest, f"{where}[{k}]" if isinstance(k, int) else f"{where}.{k}" if where else str(k))
    elif isinstance(node, dict) and head in node:
        yield from _at(node[head], rest, f"{where}.{head}" if where else head)


def unread(doc, reads: dict) -> list[tuple[str, str, tuple]]:
    out = []
    for path, known in reads.items():
        for where, node in _at(doc, [p for p in path.split(".") if p], ""):
            if isinstance(node, dict):
                out += [(f"{where}.{k}" if where else str(k), str(k), tuple(known)) for k in node if str(k) not in known]
    return out


# ---- a rule file's keys, described once -------------------------------------------------------------------------------
# A loader that the Symbology page edits declares its keys here, beside its `READS`: {path: [key(...), ...]} with the same
# dotted paths READS uses. `reads(desc)` makes the READS from it, and the page draws a control for each key by its kind, so
# a key is named in one place only.
#
#   kind    what the control is
#   text / name   a line of text / the rule's own name         enum   one of `opts` [(value, label)]
#   select  one of `opts`, a longer list                       multi  any of `opts`, or names a person adds
#   words   a list of plain words      terms  a rule's When / Except (alternatives of words in places)
#   toggle  yes / no       number  a value with `step` and `unit`      level  a rarity level 1..6
#   colour  one #rrggbb (`slots`: the archive's other colours)  colour2  light and dark, `at` the two places it is kept
#   nums    a list of numbers (a dash)      zoom  [[zoom, px], ...]        pair  {key: value}
#   icon    an icon name (the header's icon box)                           signs  an archetype's signs
#   fixed   shown, never edited      rows / reasons  listed, set elsewhere     hidden  read, never drawn (legacy, sections)
# `sec` is the section of the pane the key sits under; `at` the file keys it covers when that is not just `k` (a dotted
# path goes one level in: `light.fill`); `always` draws it even when empty.
KINDS = ("text", "name", "enum", "select", "multi", "words", "terms", "toggle", "number", "level", "colour", "colour2", "nums", "zoom",
         "pair", "icon", "signs", "fixed", "rows", "reasons", "token", "hidden")


def key(k: str, kind: str, h: str = "", sec: str = "", **more) -> dict:
    """One declared key: {k, kind, h (its heading), sec, ...more}."""
    if kind not in KINDS:
        raise ValueError(f"unknown key kind {kind!r}")
    return {"k": k, "kind": kind, "h": h or k.replace("_", " ").capitalize(), "sec": sec, **more}


def reads(desc: dict) -> dict:
    """The READS a description gives: {path: the keys at that level}, each key's `at` going one level in when dotted."""
    out: dict[str, list] = {}
    for path, keys in desc.items():
        for d in keys:
            for at in d.get("at") or [d["k"]]:
                where, parts = path, at.split(".")
                for i, name in enumerate(parts):
                    if name not in out.setdefault(where, []):
                        out[where].append(name)
                    where = f"{where}.{name}" if where else name
    return {p: tuple(v) for p, v in out.items()}


def names(desc: dict, path: str) -> tuple:
    """The keys a description names at one path."""
    return reads(desc).get(path, ())
