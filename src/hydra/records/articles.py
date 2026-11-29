"""articles.py — D11: an entry's prose, kept apart from its records.

    .hydra/articles/<H body>.md

Front matter lists the sections; each section's Markdown follows under a marker line:

    ---
    sections:
    - {id: s1, heading: Early life}
    - {id: s2, heading: Lead, from: "enwiki:Title@1234", licence: CC BY-SA 4.0}   # imported: read-only
    - {id: s3, heading: Notes, from: "enwiki:Title@1234", licence: CC BY-SA 4.0, forked: true}
    ---
    <!-- section s1 -->
    Text...

A section with `from` and no `forked` arrived from outside and cannot be edited; editing forks it (it becomes the
archive's own text, keeping `from` and the licence). Keyed by the H body, so it survives merges. Each write takes
one history step. Rendering is in hydra/wiki/articleview.py.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

import yaml

from hydra.archive import layout
from hydra.archive.history import store as history
from hydra.records import keeping
from hydra.universe import hid, redirects

LICENCE = "CC BY-SA 4.0"
MAX_TEXT = 200_000
MARK = re.compile(r"^<!-- section (\S+) -->[ \t]*$", re.M)
FROM = re.compile(r"^(enwiki):(.+)@(\d+)$")


class Refused(ValueError):
    """The change cannot be made; the message is for the person."""


def path(root, body: str) -> Path:
    if not hid.BODY.match(str(body)):
        raise Refused("No such entry.")
    return Path(root) / layout.ARTICLES_DIR / f"{body}.md"


def load(root, body: str) -> list[dict]:
    """The entry's sections in order: id, heading, text, and from/licence/forked when set. A merged entry's: its live
    body's sections, then those kept under the bodies redirected to it (`joined`), until `entities.rekey` moves them."""
    out: list[dict] = []
    for b in redirects.gathered(root, path(root, body).stem):
        out = joined(out, read(path(root, b)))
    return out


def joined(mine: list[dict], other: list[dict]) -> list[dict]:
    """`mine`, then each section of `other` it does not hold already (the same id with the same text); a section
    whose id `mine` uses for other text comes under a new id."""
    out = list(mine)
    for s in other:
        same = next((m for m in out if m["id"] == s["id"]), None)
        if same is not None and (same["heading"], same["text"]) == (s["heading"], s["text"]):
            continue
        out.append({**s, "id": _next_id(out)} if same is not None else s)
    return out


def read(f: Path) -> list[dict]:
    """The sections one article file holds."""
    if not f.is_file():
        return []
    raw = f.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"---\n(.*?)\n---\n?(.*)\Z", raw, re.S)
    if not m:
        return []
    meta = (yaml.safe_load(m.group(1)) or {}).get("sections") or []
    parts = MARK.split(m.group(2))                      # ['', id, text, id, text ...]
    texts = {parts[i]: parts[i + 1].strip("\n") for i in range(1, len(parts) - 1, 2)}
    out = []
    for s in meta:
        if isinstance(s, dict) and s.get("id"):
            out.append({"id": str(s["id"]), "heading": str(s.get("heading") or ""), "text": texts.get(str(s["id"]), ""),
                        **{k: s[k] for k in ("from", "licence", "forked") if s.get(k)}})
    return out


def save(root, body: str, sections: list[dict], message: str) -> None:
    """The entry's whole article, as `load` read it, under its live body (kept by `entities.keep`); the files of the
    bodies redirected to it go, since `load` joined their sections into these. One history step."""
    path(root, body)
    olds = redirects.gathered(root, body)
    body = keeping.keep(root, body, by="article") if sections else olds[0]   # kept: it outlives a new key or record
    gone = [path(root, b) for b in olds if b != body and path(root, b).is_file()]
    if not sections and not path(root, body).is_file() and not gone:
        return
    write(root, body, sections)
    for f in gone:
        f.unlink()
    history.auto(root, message)


def write(root, body: str, sections: list[dict]) -> None:
    """One article file, written whole (deleted when there are no sections); no history step (the caller takes it)."""
    f = path(root, body)
    if not sections:
        if f.is_file():
            f.unlink()
        return
    meta = [{k: s[k] for k in ("id", "heading", "from", "licence", "forked") if s.get(k)} for s in sections]
    head = yaml.safe_dump({"sections": meta}, sort_keys=False, allow_unicode=True, default_flow_style=False)
    text = "".join("<!-- section %s -->\n%s\n" % (s["id"], s["text"].strip("\n")) for s in sections)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"---\n{head}---\n{text}", encoding="utf-8", newline="\n")


def is_imported(s: dict) -> bool:
    """Read-only: it came from outside and has not been forked."""
    return bool(s.get("from")) and not s.get("forked")


def source_of(ref: str) -> dict | None:
    """`enwiki:Title@revid` -> {title, rev, url}; None for any other source."""
    m = FROM.match(str(ref or ""))
    if not m:
        return None
    title = m.group(2)
    return {"title": title.replace("_", " "), "rev": m.group(3),
            "url": f"https://en.wikipedia.org/w/index.php?title={quote(title.replace(' ', '_'))}&oldid={m.group(3)}"}


def _clean(heading, text, imported: bool = False) -> tuple[str, str]:
    heading = " ".join(str(heading or "").split())
    text = str(text or "").replace("\r\n", "\n").strip("\n")
    if not heading and not imported:
        raise Refused("A section needs a heading.")
    if len(heading) > 200:
        raise Refused("The heading is too long.")
    if not text.strip():
        raise Refused("A section needs some text.")
    if len(text) > MAX_TEXT:
        raise Refused("The text is too long.")
    text = MARK.sub(lambda m: m.group(0).replace("<!--", "&lt;!--"), text)     # the marker is ours, not the writer's
    return heading, text


def _find(sections, sid):
    for s in sections:
        if s["id"] == sid:
            return s
    raise Refused("No such section.")


def _next_id(sections) -> str:
    n = 1 + max([int(s["id"][1:]) for s in sections if re.fullmatch(r"s\d+", s["id"])] or [0])
    return f"s{n}"


def add(root, body: str, heading: str, text: str, from_: str | None = None, licence: str | None = None) -> dict:
    """A new section at the end. With `from_` it is imported (read-only) and carries its licence."""
    if from_ and not FROM.match(from_):
        raise Refused("A source reads enwiki:Title@revision.")
    heading, text = _clean(heading, text, bool(from_))
    sections = load(root, body)
    s = {"id": _next_id(sections), "heading": heading, "text": text}
    if from_:
        s.update({"from": from_, "licence": licence or LICENCE})
    sections.append(s)
    save(root, body, sections, f"Article section added: {heading or from_}")
    return s


def edit(root, body: str, sid: str, heading: str, text: str) -> dict:
    """Change a section's heading and text. An imported one is forked: its own text now, `from` and licence kept."""
    sections = load(root, body)
    s = _find(sections, sid)
    forking = is_imported(s)
    heading, text = _clean(heading, text, bool(s.get("from")))
    if (heading, text) == (s["heading"], s["text"]) and not forking:
        return s
    s.update({"heading": heading, "text": text})
    if s.get("from"):
        s["forked"] = True
        s.setdefault("licence", LICENCE)
    save(root, body, sections, f"Article section {'forked' if forking else 'edited'}: {heading}")
    return s


def fork(root, body: str, sid: str) -> dict:
    sections = load(root, body)
    s = _find(sections, sid)
    if is_imported(s):
        s["forked"] = True
        save(root, body, sections, f"Article section forked: {s['heading']}")
    return s


def replace_import(root, body: str, sid: str, text: str, from_: str, licence: str | None = None) -> dict:
    """A newer import over an imported section (never over text a person has written)."""
    sections = load(root, body)
    s = _find(sections, sid)
    if not is_imported(s):
        raise Refused("This section is the archive's own text now; an import does not replace it.")
    if not FROM.match(from_ or ""):
        raise Refused("A source reads enwiki:Title@revision.")
    _, text = _clean(s["heading"], text, True)
    s.update({"text": text, "from": from_, "licence": licence or s.get("licence") or LICENCE})
    save(root, body, sections, f"Article section re-imported: {s['heading']}")
    return s


def move(root, body: str, sid: str, delta: int) -> None:
    sections = load(root, body)
    i = sections.index(_find(sections, sid))
    j = i + (1 if delta > 0 else -1)
    if not 0 <= j < len(sections):
        return
    sections[i], sections[j] = sections[j], sections[i]
    save(root, body, sections, f"Article section moved: {sections[j]['heading']}")


def delete(root, body: str, sid: str) -> None:
    sections = load(root, body)
    s = _find(sections, sid)
    save(root, body, [x for x in sections if x is not s], f"Article section deleted: {s['heading']}")


def heading_id(sections, heading: str) -> str | None:
    key = " ".join(str(heading).split()).casefold()
    return next((s["id"] for s in sections if s["heading"].casefold() == key), None)
