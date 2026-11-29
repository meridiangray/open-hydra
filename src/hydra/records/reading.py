"""records/reading.py — an OCR-corrected reading kept beside a quote (`_meta.reading`), and the one test of it.

A quote (`notes`) stays as the source's text layer reads it, so the word-for-word check can prove the source says it.
When that text has OCR damage, `_meta.reading: {"notes": "<the sentence with the damage fixed>"}` keeps a corrected
reading beside it; pages show the reading, with the OCR form on hover (hydra-docs plans/lag-check.md §4, LC5). A
reading may differ from the OCR text only where OCR damages text, so it can never become a paraphrase:

    confusable letters   rn/m, vv/w; l/1/I/|; O/0/o; S/5; B/8; q/g
    a lost letter        a `~` or `}` standing for up to three lost letters ("Ch~" -> "Chief"), or a stray one dropped
    a broken word        a hyphen at a line break dropped ("infor- mation" -> "information")
    spacing              doubled, missing or extra spaces and line breaks
    ligatures            ﬁ ﬂ ﬀ ﬃ ﬄ ﬅ ﬆ as their letters
    typography           curly and straight quotes and apostrophes; hyphens and en and em dashes; … and ...

Anything else (another letter or digit, a word, a punctuation mark, the case of a letter) stays as the OCR has it.
A name's spelling is tested the same way, and may also drop page-header words ("MORI DocID") and ignore case and
punctuation (`kind="name"`); a corrected name goes in `name`, its OCR form in `weakAlias`.

    problem(ocr, reading, kind="notes")   -> None, or why the reading is refused
    reading_ok(old, new, kind="notes")    -> bool
    of(record)                            -> {property: reading} the record keeps
    errors(rid, props, reading)           -> what a record check says about a record's `_meta.reading`
"""
from __future__ import annotations

import difflib
import re

READABLE = ("notes",)                     # the properties a reading is kept for: the quote
LOST = "~}"                               # a character the OCR put where it lost letters
HEADER_WORDS = re.compile(r"\b(?:mori|doc\s?id|noforn|top secret|unclassified|approved for release|page \d+)\b", re.I)
_TYPO = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st",
         "ﬆ": "st", "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'", "`": "'",
         "´": "'", "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"', "‐": "-",
         "‑": "-", "‒": "-", "–": "-", "—": "-", "…": "...", "­": ""}
_CLASS = {"1": "l", "I": "l", "|": "l", "0": "o", "O": "o", "5": "S", "8": "B", "q": "g"}   # each to its class's one form
_PAIRS = {"rn": "m", "vv": "w"}
_BREAK = re.compile(r"(?<=[^\W\d_])-\s+(?=[a-z])")           # a word broken at a line: "infor- mation"
_HYPH = "\x00"                                               # the OCR's broken-word hyphen: the reading may drop it
CONFUSABLES = ("rn/m, vv/w, l/1/I, O/0, S/5, B/8, q/g, a ~ or } for a lost letter, a word broken at a line, spacing, "
               "ligatures and quote marks")


def _canon(s: str, ocr: bool, name: bool) -> list[tuple[str, bool]]:
    """`s` as (canonical character, came from a letter) pairs: OCR-confusable characters in one form, no spacing.
    `ocr`: a hyphen at a line break becomes the optional `_HYPH`."""
    if name:
        s = HEADER_WORDS.sub(" ", s)
    s = "".join(_TYPO.get(c, c) for c in str(s or ""))
    if ocr:
        s = _BREAK.sub(_HYPH + " ", s)
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c.isspace():
            i += 1
            continue
        two = s[i:i + 2]
        if two in _PAIRS:
            out.append((_PAIRS[two], True))
            i += 2
            continue
        out.append((_CLASS.get(c, c), c.isalpha()))
        i += 1
    if name:
        out = [(c.casefold(), a) for c, a in out if c.isalnum() or c in LOST]
    return out


def _fits(ocr: list[tuple[str, bool]], new: list[tuple[str, bool]]) -> bool:
    """Whether `new` is `ocr` read through its damage: every reading position the OCR text can reach, token by token."""
    at, m = {0}, len(new)
    for c, _ in ocr:
        nxt = set()
        for j in at:
            if c == _HYPH:
                nxt.add(j)
                if j < m and new[j][0] == "-":
                    nxt.add(j + 1)
            elif c in LOST:
                if j < m and new[j][0] in LOST:
                    nxt.add(j + 1)
                k = j
                nxt.add(k)
                while k < m and k - j < 3 and new[k][1] and new[k][0] not in LOST:
                    k += 1
                    nxt.add(k)
            elif j < m and new[j][0] == c:
                nxt.add(j + 1)
        at = nxt
        if not at:
            return False
    return m in at


def _first_change(old: str, new: str, kind: str) -> str:
    """The first words the reading changes beyond OCR damage, as `'old' to 'new'`, for the refusal."""
    norm = lambda s: "".join(_TYPO.get(c, c) for c in s).split()
    a, b = norm(old), norm(new)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        o, n = " ".join(a[i1:i2]), " ".join(b[j1:j2])
        if not _fits(_canon(o, True, kind == "name"), _canon(n, False, kind == "name")):
            if not o:
                return f"adds '{n}'"
            return f"drops '{o}'" if not n else f"changes '{o}' to '{n}'"
    return "changes more than the OCR damage"


def problem(ocr: str, reading, kind: str = "notes") -> str | None:
    """None when `reading` is `ocr` with only its OCR damage fixed; else why it is refused, in words."""
    if not isinstance(reading, str) or not reading.strip():
        return "is empty: give the corrected text"
    if " ".join(reading.split()) == " ".join(str(ocr or "").split()):
        return "is the same as the text; a reading is kept only where it fixes OCR damage"
    if _fits(_canon(ocr, True, kind == "name"), _canon(reading, False, kind == "name")):
        return None
    return (f"{_first_change(str(ocr or ''), reading, kind)}; a reading may differ from the text only where OCR "
            f"damages it ({CONFUSABLES}), so it never rewords the quote")


def reading_ok(old: str, new, kind: str = "notes") -> bool:
    """Whether `new` is a reading of `old` (see `problem`)."""
    new = new.strip() if isinstance(new, str) else new
    if kind == "name" and isinstance(new, str) and any(c in new for c in LOST):
        return False                                      # a name's reading spells the lost letters out
    return problem(old, new, kind) is None


def of(record: dict | None) -> dict:
    """The readings a record keeps, `{property: reading}`."""
    meta = (record or {}).get("_meta")
    got = meta.get("reading") if isinstance(meta, dict) else None
    return {p: v for p, v in got.items() if isinstance(v, str) and v.strip()} if isinstance(got, dict) else {}


def errors(rid: str, props: dict, reading) -> list[str]:
    """What is wrong with a record's `_meta.reading` ({property: reading}): a property no reading is kept for, one the
    record does not hold or holds more than once, or a reading that changes more than OCR damage."""
    if reading is None:
        return []
    if not isinstance(reading, dict):
        return [f"{rid}._meta.reading: give a map of property to its reading, like {{\"notes\": \"<the sentence with "
                "the OCR errors fixed>\"}}"]
    out = []
    for p, v in reading.items():
        if p not in READABLE:
            out.append(f"{rid}._meta.reading.{p}: a reading is kept for {', '.join(READABLE)} only (the quote); a "
                       "name's corrected spelling goes in `name`, with the OCR form as a `weakAlias`")
        elif not props.get(p):
            out.append(f"{rid}._meta.reading: the record has no property '{p}' (it holds "
                       f"{', '.join(sorted(props)) or 'none'}); a reading reads a value the record gives")
        elif len(props[p]) > 1:
            out.append(f"{rid}._meta.reading.{p}: the record holds {len(props[p])} {p}; a reading reads one, so give "
                       "it only on a record with one")
        else:
            why = problem(props[p][0], v)
            if why:
                out.append(f"{rid}._meta.reading.{p}: the reading {why}")
    return out
