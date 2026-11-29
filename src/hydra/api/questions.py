"""api/questions.py — a question for the person, as operations (hydra-docs plans/lag-check.md §2: "a fix it cannot make
becomes a Review card for the person").

    ask_person        an agent asks; the question waits on the Review page as a card
    answer_question   the person answers it (an option or their own words), dismisses it, or reopens it

Both are writes through the pipeline: a preview, then with `confirm` the write under the archive's lock, as one
history step. The questions live in `.hydra/review/questions.yaml` (hydra.review.questions); nothing is rebuilt, as a
question changes no record. Import this module to register the operations."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_serializer

from hydra.archive import collections_io, layout
from hydra.api import sources as hsources
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError, IngestError
from hydra.api.pipeline import Plan
from hydra.api.registry import operation
from hydra.geo import bind as gbind
from hydra.review import actions as record_actions
from hydra.review import questions as Q

MAX_TEXT = 2000                       # a question, a suggestion or an answer: a few sentences, never a page
MAX_QUOTE = 4000


class AskArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=MAX_TEXT, description="the question, in plain words for the person")
    records: list[str] = Field([], max_length=50, description="the ids of the records it concerns, as the collections write them")
    quote: str | None = Field(None, max_length=MAX_QUOTE, description="the sentence of the source it rests on, word for word")
    source: str | None = Field(None, description="the kept source the quote is from (its id)")
    page: int | None = Field(None, ge=1, description="the source's page the quote is on (PDF page, from 1)")
    options: list[str] = Field([], max_length=9, description="the answers to offer (at most 9); the person may also answer in their own words")
    suggestion: str | None = Field(None, max_length=MAX_TEXT, description="what you would do, if the person agrees")
    kind: str | None = Field(None, max_length=60, description="a short word for the kind of question (for example `schema range`, `same-name`)")
    actions: dict[str, dict] = Field({}, description="what choosing an option does, {option: {do: repoint|keep, body, key?}} (kind `place-fit`), or {do: amend|pin|merge|split|keep-as-written, ...} (hydra/review/actions.py); it runs only when the person picks it")


class AskResult(BaseModel):
    id: str
    status: str
    asked: bool


def _archive(ctx: Ctx) -> Path:
    if not (ctx.root / layout.MANIFEST).is_file():
        raise ApiError("not_found", f"no archive at {ctx.root}", "pass the archive folder")
    return ctx.root


def _known_records(root: Path, ids: list[str]) -> list[str]:
    """The ids of `ids` that no collection and no source entry holds."""
    entries = None
    out = []
    for rid in ids:
        if collections_io.find(root, rid):
            continue
        entries = hsources.source_entries(root) if entries is None else entries
        if hsources.find_entry(entries, rid) is None:
            out.append(rid)
    return out


@operation(name="ask_person", writes=True, toolset="core", cli="questions ask", result=AskResult)
def ask_op(ctx: Ctx, args: AskArgs) -> Plan:
    """Ask the person a question you cannot settle from the source: it waits for them on the wiki's Review page.

    Give the record ids it concerns, the sentence it rests on with its source and page, and the answers to offer if
    there are a few. Asking the same question about the same records and quote again is the same question (one card).
    Previews unless `confirm`. The answer comes later, from the person; never answer it yourself."""
    root = _archive(ctx)
    records = [r.strip() for r in args.records if r and r.strip()]
    missing = _known_records(root, records)
    if missing:
        raise ApiError("invalid", f"no record {', '.join(missing[:5])} in this archive", "give the ids the collections hold")
    if args.source:
        try:
            hsources.existing_source(root, args.source)
        except IngestError as e:
            raise ApiError("invalid", str(e)) from None
    if args.page is not None and not args.source:
        raise ApiError("invalid", "a page needs its source", "pass `source` with `page`")
    options = [o.strip() for o in args.options if o and o.strip()]
    if any(len(o) > 200 for o in options):
        raise ApiError("invalid", "an option is a short answer (200 characters at most)")
    q = Q.make(args.question, records, args.quote, args.source, args.page, options, args.suggestion, args.kind,
               asked_by={"actor": ctx.actor, "task": ctx.task, "run": ctx.run}, asked=ctx.now(), actions=args.actions, to="person")
    have = Q.find(root, q["id"])
    if have is not None:
        st = Q.status(have)
        return Plan(would={"exists": True, "id": have["id"], "status": st}, message=f"ask the person: {have['id']} (asked before)",
                    apply=lambda: AskResult(id=have["id"], status=st, asked=False),
                    lines=(f"{have['id']} was asked before ({st})",))

    def apply():
        Q.save(root, Q.add(Q.load(root), q))
        return AskResult(id=q["id"], status="open", asked=True)
    return Plan(would={"ask": q}, message=f"ask the person: {q['id']}", apply=apply, lines=(f"ask {q['id']}: {q['question'][:120]}",))


class AnswerArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(description="the question's id (`ask-…`)")
    action: Literal["answer", "dismiss", "reopen"] = Field("answer", description="answer it, dismiss it, or open it again")
    choice: str | None = Field(None, max_length=200, description="the option the person picked")
    text: str | None = Field(None, max_length=MAX_TEXT, description="the person's answer in their own words")


class AnswerResult(BaseModel):
    id: str
    status: str
    said: str
    did: dict | None = None                             # what the option's action wrote (place-fit), when it had one

    @model_serializer(mode="wrap")
    def _no_empty_did(self, handler):
        out = handler(self)
        if out.get("did") is None:
            out.pop("did", None)
        return out


@operation(name="answer_question", writes=True, toolset="enrich", cli="questions answer", result=AnswerResult)
def answer_op(ctx: Ctx, args: AnswerArgs) -> Plan:
    """The person's answer to a question an agent asked (`ask_person`): one of its options, their own words, or both;
    or dismiss it, or open an answered one again. The answer is kept with the question. Previews unless `confirm`."""
    root = _archive(ctx)
    rows = Q.load(root)
    try:
        new = Q.change(rows, args.id, choice=args.choice, text=args.text, dismiss=args.action == "dismiss",
                       reopen=args.action == "reopen", by=ctx.actor, at=ctx.now())
    except ValueError as e:
        raise ApiError("not_found" if str(e).startswith("no question") else "invalid", str(e)) from None
    q = next(x for x in new if x["id"] == args.id)
    out = AnswerResult(id=q["id"], status=Q.status(q), said=Q.said(q))
    word = {"answer": "answer", "dismiss": "dismiss", "reopen": "reopen"}[args.action]

    def apply():
        Q.save(root, Q.change(Q.load(root), args.id, choice=args.choice, text=args.text, dismiss=args.action == "dismiss",
                              reopen=args.action == "reopen", by=ctx.actor, at=ctx.now()))
        act = (q.get("actions") or {}).get(args.choice or "") if args.action == "answer" else None
        if act:                                         # the person's click is the consent: a place-fit option does its work
            try:                                        # a record option (amend, pin, merge, keep as written): review/actions.py
                out.did = record_actions.run(root, act, who=ctx.actor) if act.get("do") in record_actions.DOS \
                    else gbind.run_action(root, act, who=ctx.actor)
            except Exception as e:                      # the answer stays; the person is told what did not happen
                out.did = {"error": str(e)}
        return out
    return Plan(would={word: q}, message=f"{word} question {q['id']}", apply=apply,
                lines=(f"{word} {q['id']}" + (f": {out.said}" if out.said else ""),))
