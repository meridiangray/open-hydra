"""questions.py — the questions an agent asks the person, kept in `.hydra/review/questions.yaml` (authored).

A check that cannot settle something itself (the page flow's lag-check, an agent on a task) asks the person instead of
guessing. Each question waits on the Review page as a card beside the build's own; the person answers it (one of its
options, or words of their own) or dismisses it. An answered or dismissed question leaves the queue and stays in the
file, so what was asked and what was said can be read later.

    questions:
      - id: ask-3f9c0a1b2d4e              # from the question, its records and its quote: asking again is one question
        question: Representation.client takes a LegalEntity, but 'State of Israel' is a Place.
        suggestion: Use a LegalEntity for `client`, or change the record's schema.      # optional: what the asker would do
        kind: schema range                # optional: the asker's word for what kind of question it is
        records: [p20-t5]                 # the record ids it concerns, as the collections write them
        quote: Jonathan Pollard's short but intensive espionage career ...
        source: pollard-damage-assessment-source
        page: 20                          # the source's page (PDF page) the quote is on
        options: [One entity, Two entities]          # optional: the answers it offers
        asked_by: {actor: "agent:claude-code", task: tsk-2tm6rpa6hj, run: 2026-11-23-haiku-pageflow-lag-smoke}
        to: person                        # optional: written by `ask_person` (a question meant for the person); engine and sweep questions have none
        asked: "2026-11-23T13:29:25Z"
        answer: {choice: One entity, text: "...", by: person, at: "2026-11-24T09:00:00Z"}   # once answered
        dismissed: {by: person, at: "..."}                                                  # or once dismissed

Writes go through `hydra.api.questions` (operations `ask_person` and `answer_question`: a preview, then a confirm
under the write lock, one history step). This module only reads, makes and changes the document."""
from __future__ import annotations

import hashlib
from pathlib import Path

from hydra.archive import io, layout

FILE = f"{layout.REVIEW_DIR}/questions.yaml"
PREFIX = "ask-"
HEADER = ("# .hydra/review/questions.yaml — questions an agent asked the person (hydra/review/questions.py).\n"
          "# Each waits on the Review page until it is answered or dismissed; then it stays here, with what was said.\n")


def path(root) -> Path:
    return Path(root) / FILE


def load(root) -> list[dict]:
    """Every question in the file, in the order they were asked; [] when there is no file."""
    doc = io.read_yaml(path(root), None)
    rows = (doc or {}).get("questions") if isinstance(doc, dict) else None
    return [q for q in rows or [] if isinstance(q, dict) and q.get("id")]


def save(root, rows: list[dict]) -> Path:
    return io.write_atomic(path(root), HEADER + io.dumps_yaml({"questions": rows}))


def key(question: str, records, quote: str | None) -> str:
    """The id of a question: the same question about the same records and quote is the same question."""
    text = "\x00".join([" ".join(str(question).split()), ",".join(sorted(str(r) for r in records or ())),
                        " ".join(str(quote or "").split())])
    return PREFIX + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def status(q: dict) -> str:
    """open, answered or dismissed."""
    return "answered" if q.get("answer") else "dismissed" if q.get("dismissed") else "open"


def find(root, qid: str) -> dict | None:
    return next((q for q in load(root) if q["id"] == qid), None)


def open_(root) -> list[dict]:
    return [q for q in load(root) if status(q) == "open"]


def closed(root) -> list[dict]:
    return [q for q in load(root) if status(q) != "open"]


def make(question: str, records=(), quote: str | None = None, source: str | None = None, page: int | None = None,
         options=(), suggestion: str | None = None, kind: str | None = None, asked_by: dict | None = None,
         asked: str | None = None, actions: dict | None = None, to: str | None = None) -> dict:
    """One question as the file keeps it: empty fields left out. `actions` {option: {do, ...}} is what choosing an
    option does when the person answers it (geo/fit.py run_action: repoint a place, or keep it)."""
    q = {"id": key(question, records, quote), "question": " ".join(str(question).split()),
         "suggestion": " ".join(str(suggestion or "").split()) or None, "kind": (kind or "").strip() or None,
         "records": list(dict.fromkeys(str(r) for r in records or ())), "quote": " ".join(str(quote or "").split()) or None,
         "source": (source or "").strip() or None, "page": page, "options": list(dict.fromkeys(str(o) for o in options or ())),
         "asked_by": {k: v for k, v in (asked_by or {}).items() if v} or None, "to": (to or "").strip() or None, "asked": asked,
         "actions": {str(o): a for o, a in (actions or {}).items() if isinstance(a, dict) and str(o) in {str(x) for x in options or ()}}}
    return {k: v for k, v in q.items() if v not in (None, [], "", {})}


def add(rows: list[dict], q: dict) -> list[dict]:
    """`rows` with `q` added; a question already there is left as it is (asked once)."""
    return rows if any(r["id"] == q["id"] for r in rows) else [*rows, q]


def said(q: dict) -> str:
    """What the person said, in words: the option and the text, or Dismissed."""
    a = q.get("answer") or {}
    if a:
        return " — ".join(x for x in (a.get("choice"), a.get("text")) if x) or "Answered"
    return "Dismissed" if q.get("dismissed") else ""


def change(rows: list[dict], qid: str, choice: str | None = None, text: str | None = None, dismiss: bool = False,
           reopen: bool = False, by: str = "person", at: str | None = None) -> list[dict]:
    """`rows` with question `qid` answered (`choice` one of its options and/or `text`), dismissed, or reopened.
    Raises ValueError for a question that is not there, an answer it cannot take, or one already given."""
    out, hit = [], None
    for q in rows:
        if q["id"] != qid:
            out.append(q)
            continue
        hit = q = dict(q)
        if reopen:
            q.pop("answer", None)
            q.pop("dismissed", None)
        elif status(q) != "open":
            raise ValueError(f"question {qid} is already {status(q)}; reopen it first")
        elif dismiss:
            q["dismissed"] = {k: v for k, v in (("by", by), ("at", at)) if v}
        else:
            choice = (choice or "").strip() or None
            text = " ".join(str(text or "").split()) or None
            if not choice and not text:
                raise ValueError("an answer is one of the question's options, or words of your own")
            if choice and choice not in (q.get("options") or []):
                raise ValueError(f"{choice!r} is not one of the question's options")
            q["answer"] = {k: v for k, v in (("choice", choice), ("text", text), ("by", by), ("at", at)) if v}
        out.append(q)
    if hit is None:
        raise ValueError(f"no question {qid}")
    return out
