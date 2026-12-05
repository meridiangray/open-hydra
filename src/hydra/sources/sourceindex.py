"""sourceindex.py: the source index, the one place a kept source's text and its pages are read from.

The extraction of a kept source (`hydra.api.files.read`, a PDF takes seconds) is done once, by the write that keeps
the source, and stored beside the kept file:

    <file>.text.txt      the extracted text, as quotes are checked against it
    <file>.index.json    {version, text_sha1, extractor, kind, chars, pages, ranges, parts, labels, sections, words,
                          redacted}: `kind` "pages" (a PDF: `ranges` [[page, start, end]], empty pages left out) or
                          "parts" (any other text: `parts` [[start, end]], consecutive parts the page flow reads as
                          pages); `labels` the printed number of each confirmed page; `sections` [{title, a, b}], the
                          runs of pages under one heading; `words` per page; `redacted` the share of a page that is
                          [REDACTED]

    read(root, entry)      the SourceIndex of a kept source (the entry with its `collection`), or None when none is stored
    write(root, entry, ...) store it; build_sections(...) the sections from a structure sidecar's headings
    fold(s)                the form quotes are compared in

A SourceIndex answers `.text .pages .page(n) .label(n) .labels .sections .ranges .locate(quote)`. The fold map of a text
(folded text and the way back to offsets) is built once per process per text. Readers never build an index: a missing
one is made by the write that keeps a source, or for an old archive by `hydra index sources`."""
from __future__ import annotations

import bisect
import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

from hydra.archive import layout
from hydra.sources import pagelabels
from hydra.sources.pagesplit import PART_CHARS, parts_of

VERSION = 1
TEXT_SUFFIX = ".text.txt"
INDEX_SUFFIX = ".index.json"
_REDACTED = re.compile(r"\[REDACTED\]", re.I)
MIN_SHARE = 0.15                                       # a text source's share of redacted lines below this is noise, not redaction


def redaction(share, status: str = "", pdf: bool = True) -> str | None:
    """The level of a page's redaction from the page flow's share of redacted lines: partial, mostly or entire (None: none). The one
    rule the run strips of Apollo and the wiki draw from. Real only for a PDF, or when the share is at least MIN_SHARE: the triage
    counts lines that look redacted, and a published book has a few that do not."""
    try:
        s = float(share or 0)
    except (TypeError, ValueError):
        return None
    if not (pdf or s >= MIN_SHARE):
        return None
    if status == "redacted":
        return "entire"
    return None if s <= 0 else "partial" if s < 0.2 else "mostly" if s < 0.75 else "entire"


# ---- the form quotes are compared in ----------------------------------------------------------------------------

_FOLD = str.maketrans({"’": "'", "‘": "'", "‛": "'", "ʼ": "'", "“": '"', "”": '"',
                       "„": '"', "«": '"', "»": '"', "‐": "-", "‑": "-", "‒": "-",
                       "–": "-", "—": "-", "―": "-", "−": "-", "­": None,
                       " ": " ", " ": " ", " ": " ", "​": None})


def fold(s: str) -> str:
    """Comparison form: NFC, typographic quotes/apostrophes and dashes plain, every kind of space one space."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s)).translate(_FOLD)).strip()


class Folded:
    """A text in the form quotes are compared in, with the way back to offsets in the text as kept."""

    def __init__(self, text: str):
        parts, self.start, self.raw, self.at = [], [], [], []
        pos = 0
        for m in re.finditer(r"\S+", text):
            tok = m.group()
            n = tok if tok.isascii() else fold(tok)
            if not n:
                continue
            parts.append(n)
            self.start.append(m.start())
            self.raw.append(len(tok))
            self.at.append(pos)
            pos += len(n) + 1
        self.norm = " ".join(parts)

    def locate(self, quote: str, whole: bool = False, after: int = 0) -> list[int] | None:
        """[start, end, next] of `quote` in the text; None when it is not there word for word. `whole`: not inside a word.
        `after`: look from this folded position (the `next` of an earlier hit), for the following occurrence."""
        q = fold(quote)
        if not q:
            return None
        i = self.norm.find(q, after)
        while whole and i >= 0 and (self._word(i - 1) or self._word(i + len(q))):
            i = self.norm.find(q, i + 1)
        if i < 0:
            return None
        a = bisect.bisect_right(self.at, i) - 1
        j = i + len(q) - 1
        b = bisect.bisect_right(self.at, j) - 1
        return [self.start[a] + min(i - self.at[a], self.raw[a] - 1), self.start[b] + min(j - self.at[b] + 1, self.raw[b]), i + 1]

    def _word(self, k: int) -> bool:
        return 0 <= k < len(self.norm) and self.norm[k].isalnum()


_FOLDS: dict[str, Folded] = {}                      # text_sha1 -> its fold map, for the life of the process


def folded(text: str, sha: str | None = None) -> Folded:
    """The fold map of `text`, built once per process (`sha`: its sha1 when the caller has it)."""
    key = sha or hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()
    got = _FOLDS.get(key)
    if got is None:
        if len(_FOLDS) >= 256:
            _FOLDS.clear()
        got = _FOLDS[key] = Folded(text)
    return got


# ---- where it is stored -----------------------------------------------------------------------------------------

def base(root: Path, entry: dict) -> Path:
    """The path a kept source's side files are named from: its file, or for a source with no file its id, in its
    collection's folder. `entry` is a source entry with its `collection`."""
    props = entry.get("properties") or {}
    name = (props.get("fileName") or [entry["id"].replace(":", "_")])[0]
    return Path(root) / layout.SOURCE_FILES_DIR / entry["collection"] / name


def _paths(root: Path, entry: dict) -> tuple[Path, Path]:
    b = base(root, entry)
    return b.with_name(b.name + TEXT_SUFFIX), b.with_name(b.name + INDEX_SUFFIX)


def _pages_of(text: str, ranges: list[dict]) -> dict[str, list]:
    words, redacted = {}, {}
    for r in ranges:
        page = text[r["start"]:r["end"]]
        words[str(r["page"])] = len(page.split())
        n = len(_REDACTED.findall(page))
        if n and page:
            redacted[str(r["page"])] = round(n * len("[REDACTED]") / len(page), 3)
    return {"words": words, "redacted": redacted}


def _parts_ranges(text: str) -> list[list[int]]:
    out, pos = [], 0
    for part in parts_of({"text": text}, PART_CHARS).values():
        a = text.find(part, pos)
        out.append([a, a + len(part)])
        pos = a + len(part)
    return out


def document(text: str, ranges: list[dict], extractor: str, pages: int | None = None) -> dict:
    """The index document of a text and its page ranges."""
    doc = {"version": VERSION, "text_sha1": hashlib.sha1(text.encode("utf-8")).hexdigest(), "extractor": extractor,
           "kind": "pages" if ranges else "parts", "chars": len(text),
           "ranges": [[r["page"], r["start"], r["end"]] for r in ranges], "parts": [] if ranges else _parts_ranges(text),
           "labels": {str(p): v for p, v in pagelabels.labels(text, ranges).items()} if ranges else {},
           "sections": [], **(_pages_of(text, ranges) if ranges else {"words": {}, "redacted": {}})}
    doc["pages"] = pages or len(ranges) or len(doc["parts"])
    return doc


_BODY: dict = {}                                      # (id, text) -> the index of a source that is only its body text


def of_body_text(entry: dict, text: str) -> SourceIndex:
    """The index of a source with no file: its text is its entry's `bodyText`, and nothing is extracted, so none is
    stored unless the source was kept with one (then `read` has it)."""
    got = _BODY.get((entry["id"], text))
    if got is None:
        if len(_BODY) >= 64:
            _BODY.clear()
        got = _BODY[(entry["id"], text)] = SourceIndex(entry["id"], text, document(text, [], "body text"))
    return got


def write(root: Path, entry: dict, text: str, ranges: list[dict], extractor: str, pages: int | None = None) -> dict:
    """Store the index of a kept source: its text and what is known of its pages. -> the index document."""
    tpath, ipath = _paths(root, entry)
    doc = document(text, ranges, extractor, pages)
    tpath.parent.mkdir(parents=True, exist_ok=True)
    for path, data in ((tpath, text.encode("utf-8")), (ipath, json.dumps(doc, ensure_ascii=False).encode("utf-8"))):
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
    return doc


def with_sections(root: Path, entry: dict, sections: list[dict]) -> None:
    """Store the sections of a source whose index is stored."""
    _, ipath = _paths(root, entry)
    try:
        doc = json.loads(ipath.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return
    doc["sections"] = sections
    tmp = ipath.with_name(f"{ipath.name}.{os.getpid()}.tmp")
    tmp.write_bytes(json.dumps(doc, ensure_ascii=False).encode("utf-8"))
    os.replace(tmp, ipath)


# ---- reading it -------------------------------------------------------------------------------------------------

class SourceIndex:
    """What is known of one kept source's text and pages. Read it, never change it."""

    def __init__(self, sid: str, text: str, doc: dict):
        self.sid, self.text, self.doc = sid, text, doc
        self.text_sha1, self.extractor, self.kind = doc["text_sha1"], doc["extractor"], doc["kind"]
        self.pages = int(doc["pages"])
        self.ranges = [{"page": p, "start": a, "end": b} for p, a, b in doc["ranges"]]
        self.labels = {int(p): v for p, v in doc["labels"].items()}
        self.sections = doc["sections"]
        self.words = {int(p): n for p, n in doc["words"].items()}
        self.redacted = {int(p): n for p, n in doc["redacted"].items()}
        self._cuts = [(r["page"], r["start"], r["end"]) for r in self.ranges] if self.ranges else \
            [(i, a, b) for i, (a, b) in enumerate(doc["parts"], 1)]
        self._starts = [c[1] for c in self._cuts]
        self._cut = {p: (a, b) for p, a, b in self._cuts}

    def page(self, n: int) -> str | None:
        """The text of page (or part) `n`; None when it has none."""
        cut = self._cut.get(int(n))
        return None if cut is None else self.text[cut[0]:cut[1]]

    def label(self, n: int) -> str | None:
        """The page number printed on PDF page `n`, when confirmed."""
        return self.labels.get(int(n))

    def page_of(self, offset: int) -> int | None:
        """The page (or part) the character at `offset` is on."""
        i = bisect.bisect_right(self._starts, offset) - 1
        return self._cuts[i][0] if i >= 0 else None

    def locate(self, quote: str, whole: bool = False, pages=None) -> dict | None:
        """Where `quote` stands, word for word (spacing, curly quotes and dashes not counted): {page, span, start, end}
        (the page it starts on, "14" or "14-15" when it runs over a page break, and its offsets in `.text`); None when
        it is not there. `pages`: the first occurrence that starts on one of them (a sentence can repeat elsewhere)."""
        fm, after = folded(self.text, self.text_sha1), 0
        want = None if pages is None else {int(p) for p in pages}
        while (got := fm.locate(quote, whole, after)) is not None:
            a, b = self.page_of(got[0]), self.page_of(max(got[0], got[1] - 1))
            if want is None or a in want:
                return {"page": a, "span": None if a is None else str(a) if a == b else f"{a}-{b}", "start": got[0], "end": got[1]}
            after = got[2]
        return None


_READ: dict = {}                                      # index path -> (stat of its two files, the SourceIndex)


def read(root: Path, entry: dict) -> SourceIndex | None:
    """The stored index of a kept source; None when it has none (or what is stored does not fit its text)."""
    tpath, ipath = _paths(root, entry)
    try:
        a, b = ipath.stat(), tpath.stat()
        key = (a.st_size, a.st_mtime_ns, b.st_size, b.st_mtime_ns)
    except OSError:
        return None
    hit = _READ.get(str(ipath))
    if hit and hit[0] == key:
        return hit[1]
    try:
        doc = json.loads(ipath.read_bytes().decode("utf-8"))
        text = tpath.read_bytes().decode("utf-8")
    except (OSError, ValueError):
        return None
    if doc.get("version") != VERSION or doc.get("chars") != len(text):
        return None
    got = _READ[str(ipath)] = (key, SourceIndex(entry["id"], text, doc))
    return got[1]


# ---- sections ---------------------------------------------------------------------------------------------------

def _heading(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().rstrip("~|_.,;:-").strip()[:90]


def _plausible(title: str) -> bool:
    letters = sum(c.isalpha() or c == " " for c in title)
    return 4 <= len(title) <= 80 and 1 <= len(title.split()) <= 8 and letters >= 0.9 * len(title)


def build_sections(text: str, ranges: list[dict], spans: list[dict]) -> list[dict]:
    """[{title, a, b}]: the runs of consecutive PDF pages under one heading, from a structure sidecar's spans. A heading
    is plausible as a title (short, words), not a running header (three of the same), and of the top level or the next."""
    heads = sorted((s for s in spans if s["kind"] == "heading"), key=lambda s: s["start"])
    titles: dict[str, int] = {}
    for s in heads:
        t = _heading(text[s["start"]:s["end"]])
        titles[t] = titles.get(t, 0) + 1
    heads = [s for s in heads if _plausible(_heading(text[s["start"]:s["end"]])) and titles[_heading(text[s["start"]:s["end"]])] < 3]
    levels = sorted({(s.get("attrs") or {}).get("level") or 1 for s in heads})
    top = levels[min(1, len(levels) - 1)] if levels else 1
    heads = [s for s in heads if ((s.get("attrs") or {}).get("level") or 1) <= top]
    out, i, cur = [], 0, None
    for r in sorted(ranges, key=lambda r: r["page"]):
        while i < len(heads) and heads[i]["start"] < r["end"]:
            cur = _heading(text[heads[i]["start"]:heads[i]["end"]]) or cur
            i += 1
        if not cur:
            continue
        if out and out[-1]["title"] == cur and out[-1]["b"] == int(r["page"]) - 1:
            out[-1]["b"] = int(r["page"])
        else:
            out.append({"title": cur, "a": int(r["page"]), "b": int(r["page"])})
    return out
