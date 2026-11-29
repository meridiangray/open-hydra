"""sourcenote.py: what an agent wrote about a source for the next agent to use.

    .hydra/notes/<source id>.md

One Markdown file per kept source, written by a run that read it (the Assemble workflow) and extended by the next:

    <!-- source doc-x; task tsk-y; saved 2026-11-26T10:00:00Z -->
    ## Who is who
    - **Name** (record id): one line on who they are. Short forms the text uses: "Mr. Rockefeller" (p. 12). Doubts: ...
    ## Story so far
    ## Open threads
    ## Pages covered

Notes are the agent's own words, never evidence: a quote still comes from `read_source`. A save keeps what the earlier
note said: every "who is who" line (`- **Name**`) of the old note must still be in the new text. One history step."""
from __future__ import annotations

import re
import time
from pathlib import Path

from hydra.archive import io, layout
from hydra.archive.history import store as history

MAX_TEXT = 200_000
ENTITY = re.compile(r"^- \*\*(.+?)\*\*", re.M)
MARK = re.compile(r"\A<!-- source [^>]*-->\n?")
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class Refused(ValueError):
    """The note cannot be saved; the message says why."""


def path(root, source_id: str) -> Path:
    if not ID.match(str(source_id)):
        raise Refused(f"'{source_id}' is not a source id")
    return Path(root) / layout.NOTES_DIR / f"{source_id}.md"


def read(root, source_id: str) -> str:
    f = path(root, source_id)
    return f.read_text(encoding="utf-8") if f.is_file() else ""


def dropped(old: str, new: str) -> list[str]:
    """The who-is-who names the old note had that the new text no longer has."""
    have = set(ENTITY.findall(new))
    return [n for n in ENTITY.findall(old) if n not in have]


def plan(root, source_id: str, text: str) -> dict:
    text = MARK.sub("", str(text or "").replace("\r\n", "\n")).strip()
    if not text:
        raise Refused("the note is empty")
    if len(text) > MAX_TEXT:
        raise Refused(f"the note is {len(text)} characters; keep it under {MAX_TEXT}")
    old = MARK.sub("", read(root, source_id)).strip()
    lost = dropped(old, text)
    if lost:
        raise Refused("the new note leaves out " + ", ".join(lost[:8]) + ": read the earlier note and keep its lines")
    return {"source": source_id, "text": text, "had": len(old), "now": len(text), "entities": len(ENTITY.findall(text)),
            "extends": bool(old)}


def write(root, source_id: str, text: str, task: str | None = None, message: str = "") -> dict:
    """The note saved whole under its marker line, one history step."""
    p = plan(root, source_id, text)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    io.write_atomic(path(root, source_id), f"<!-- source {source_id}; task {task or '-'}; saved {stamp} -->\n{p['text']}\n")
    history.auto(root, message or f"note on source {source_id}")
    return p
