"""wikibox.py — a Wikipedia article's infobox, from its wikitext, as one field per line.

`infobox(raw)` -> (lines, rest): `lines` are `Label: value` strings, one per field with a value, and `rest` is the
wikitext without the infobox. A field with several items (`{{plainlist|* a * b}}`, `{{unbulleted list|a|b}}`,
`{{hlist|a|b}}`, `<br>`, a `*` list) keeps them apart on its one line, separated by "; ". Markup is removed
(`webtext._wiki_clean`); the words are the article's own, so quotes still match the kept text. The label is the
field's name with its underscores as spaces; where a template names a field's label in a `<name>_type` field (the
royalty box's `reign_type1` = "Alma mater" for `reign1`), that label is used. The picture fields (image, caption, alt, size, map, logo, signature) are left out: they are no facts.
"""
from __future__ import annotations

import re

_LISTS = {"plainlist", "plain list", "flatlist", "flat list", "hlist", "unbulleted list", "ubl", "bulleted list",
          "ublist", "unbulleted"}
_MEDIA = re.compile(r"(?:image|img|logo|signature|flag|coat_of_arms|map|alt|caption|size|upright|width|px|embed|child|module)\d*"
                    r"|\w*_(?:image|img|alt|caption|size|upright|width|px|map|logo|signature)\d*|(?:image|img|logo|signature|map)_\w+")
_ITEM = "\x1f"                     # between the items of one field, while it is being cleaned
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"]
_DATES = {"birth date", "birth date and age", "death date", "death date and age", "start date", "end date",
          "start date and age", "bda", "dda"}


def _match_end(s: str, start: int) -> int:
    """The index just past the `}}` that closes the `{{` at `start`; len(s) when it never closes."""
    depth, i = 0, start
    while i < len(s) - 1:
        pair = s[i:i + 2]
        if pair == "{{":
            depth += 1
            i += 2
        elif pair == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                return i
        else:
            i += 1
    return len(s)


def _split_args(s: str, sep: str = "|") -> list[str]:
    """`s` cut at `sep` outside `[[ ]]` and `{{ }}`."""
    out, depth, cur, i = [], 0, [], 0
    while i < len(s):
        two = s[i:i + 2]
        if two in ("[[", "{{"):
            depth += 1
            cur.append(two)
            i += 2
        elif two in ("]]", "}}"):
            depth -= 1
            cur.append(two)
            i += 2
        elif s[i] == sep and depth <= 0:
            out.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(s[i])
            i += 1
    out.append("".join(cur))
    return out


def _date(args: list[str]) -> str:
    nums = [a.strip() for a in args if re.fullmatch(r"\s*\d+\s*", a)]
    if not nums:
        return ""
    y = nums[0]
    if len(nums) >= 3 and 1 <= int(nums[1]) <= 12:
        return f"{int(nums[2])} {_MONTHS[int(nums[1]) - 1]} {y}"
    if len(nums) == 2 and 1 <= int(nums[1]) <= 12:
        return f"{_MONTHS[int(nums[1]) - 1]} {y}"
    return y


def _template(inner: str) -> str:
    """One innermost `{{...}}`'s text: a list becomes its items, a few wrappers their words, the rest nothing."""
    args = _split_args(inner)
    name = re.sub(r"\s+", " ", args[0]).strip().lower()
    rest = args[1:]
    if name in _LISTS:
        return _ITEM.join([_ITEM] + [a for a in rest if not re.match(r"\s*(class|style|item\d*_style)\s*=", a)])
    if name in ("nowrap", "small", "big", "nobold", "lang", "transl", "native name", "nnbsp"):
        words = [a for a in rest if "=" not in a.split("[[")[0]]
        return words[-1] if words else ""
    if name in ("convert", "cvt") and len(rest) >= 2:
        return f"{rest[0].strip()} {rest[1].strip()}"
    if name in _DATES:
        return _date(rest)
    if name in ("snd", "spnd", "sndash", "spaced ndash", "ndash"):
        return " – "
    return ""


def _expand(v: str) -> str:
    """Every template of `v`, innermost first (so a list holding a `{{nowrap}}` works)."""
    for _ in range(12):
        new = re.sub(r"\{\{([^{}]*)\}\}", lambda m: _template(m.group(1)), v)
        if new == v:
            break
        v = new
    return v


def _items(value: str, clean) -> list[str]:
    value = re.sub(r"<!--.*?-->", "", value, flags=re.S)
    value = re.sub(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>", "", value, flags=re.S)
    value = re.sub(r"<br\s*/?>", _ITEM, value, flags=re.I)
    value = _expand(value)
    value = re.sub(r"(?m)^\s*[*#]+\s*", _ITEM, value)
    out = []
    for piece in value.split(_ITEM):
        piece = re.sub(r"\s+", " ", clean(piece)).strip(" ;,")
        if piece:
            out.append(piece)
    return out


def _fields(inner: str) -> list[tuple[str, str]]:
    """[(name, raw value)] of an infobox's inside: fields start at a `|` that begins a line (or the template's)."""
    chunks = _split_args(inner)
    out = []
    for c in chunks[1:]:
        name, eq, value = c.partition("=")
        if eq and re.fullmatch(r"[\w ./-]+", name.strip()):
            out.append((name.strip(), value))
    return out


def infobox(raw: str, clean) -> tuple[list[str], str]:
    """(`Label: value` lines, the wikitext without the infobox); ([], raw) when it has none. `clean`: the markup remover."""
    m = re.search(r"\{\{\s*infobox", raw, re.I)
    if not m:
        return [], raw
    end = _match_end(raw, m.start())
    fields = _fields(raw[m.start() + 2:end - 2])
    labels = {}
    for name, value in fields:                      # `reign_type1` labels `reign1`; `x_type` labels `x`
        t = re.fullmatch(r"(\w+?)_type(\d*)", name)
        if t and any(n == t.group(1) + t.group(2) for n, _ in fields):
            labels[t.group(1) + t.group(2)] = " ".join(_items(value, clean))
    lines = []
    for name, value in fields:
        if re.fullmatch(r"\w+?_type\d*", name) and any(n == re.sub(r"_type", "", name, count=1) for n, _ in fields):
            continue
        if _MEDIA.fullmatch(name.strip().lower().replace(" ", "_")):     # a picture's file, size or caption is no fact
            continue
        items = _items(value, clean)
        if items:
            label = labels.get(name) or name.replace("_", " ").strip()
            lines.append(f"{label[:1].upper()}{label[1:]}: {'; '.join(items)}")
    return lines, raw[:m.start()] + raw[end:]
