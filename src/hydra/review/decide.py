"""decide.py — the wiki Review page's answer: record one decision, then rebuild the archive and its pages.

    answer(root, key, choice)    `hydra-ctl answer`'s write for a card's key, then the archive and its pages rebuilt;
                                 choice "clear" removes the decision wherever it is written
    ARCH                         the key prefix of an archetype question: arc-<H body>--<archetype id>

This is the page's copy of the review answer (the CLI's is cli/answer.py, the MCP's api/answers.py); the union of the
three waits for the owner's rules. It moved here from wiki/reviewqueue.py, which re-exports every name."""
from __future__ import annotations

from pathlib import Path

from hydra.shape import archetypes as A
from hydra.build import run as build
from hydra.archive import layout, writelock
from hydra.archive.history import store as history
from hydra.records import entities
from hydra.review import answer as cli, cutoffs, missing, verdicts as vd
from hydra.universe import build as ubuild

ARCH = "arc-"         # arc-<H body>--<archetype id>: is this entry one of these? (hydra/archetypes.py)


def _pages(root: Path) -> dict:
    return entities.catalog(root).listed


def _open_arch(root) -> dict[str, list[dict]]:
    """Per entry (H body), the archetype rows it fits that nobody has said yes or no to, best score first."""
    try:
        rows = A.report(root, _pages(Path(root)))
    except (A.ArchetypeError, OSError):
        return {}
    out: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda r: (-r["score"], r["archetype"])):
        if not r["said"] and r["score"] >= r["fit"]:
            out.setdefault(r["body"], []).append(r)
    return out


def _answer_arch(root, key: str, choice: str) -> str:
    body, _, aid = key[len(ARCH):].partition("--")
    if aid != "*":
        return A.decide(root, body, aid, {"confirm": "yes", "reject": "no"}.get(choice, choice))
    listed = [r["archetype"] for r in _open_arch(root).get(body, [])]
    if not listed:
        raise ValueError("nothing is open to decide for this entry")
    if choice == "both":
        yes = listed
    elif choice == "neither":
        yes = []
    elif choice in listed:
        yes = [choice]
    else:
        raise ValueError(f"{choice!r} is not one of: {', '.join(listed)}, both, neither")
    return "; ".join(A.decide(root, body, a, "yes" if a in yes else "no") for a in listed)


def answer(root, key: str, choice: str) -> str:
    """Record one decision as `hydra-ctl answer` does (choice "clear" removes it from every verdicts
    file that holds it), then rebuild the archive and its pages. Returns what was written.
    The write holds the archive's write lock (re-entrant, so the wiki's POST that already holds it goes straight
    on); another writer for longer than `writelock.WAIT` gives `writelock.Busy`, and nothing is written. That lock
    also keeps two threads of this process apart; there is no separate in-process lock here."""
    root = Path(root)
    with writelock.hold(root, "wiki-review"):
        said, builds = record(root, key, choice)
        if builds:
            rebuild(root, f"wiki review: answer {key} {choice}")
        return said


def record(root, key: str, choice: str) -> tuple[str, bool]:
    """The write half of `answer`: the decision is written (and, for a kind that changes no record, its history step is
    taken). -> (what was written, whether the archive and its pages must now be rebuilt: `rebuild`). The caller holds the
    archive's write lock; the wiki's page answers at once with this and runs `rebuild` behind the reader."""
    root = Path(root)
    if not isinstance(key, str) or not key or not isinstance(choice, str) or not choice:
        raise ValueError("an answer needs a key and a choice")
    if key.startswith("sug-"):                             # a dismissed suggestion: only "clear" offers it again
        if choice != "clear":
            raise ValueError("a dismissed suggestion can only be cleared")
        vd.set_verdict(root / layout.VERDICTS, key, None)
        history.auto(root, f"wiki review: offer {key} again")
        return f"Cleared {key}", False
    if key.startswith(ARCH):                               # kept in the universe by H body: no rebuild
        said = _answer_arch(root, key, choice)
        history.auto(root, f"wiki review: archetype {key} {choice}")
        return said, False
    if choice.startswith("set:") and (key.startswith(("end-", missing.KEY))):     # a typed date and its state: the record itself
        return _answer_date(root, key, choice), False
    if key.startswith(missing.KEY):                        # a date nobody could give: kept so it is not asked again
        if choice not in ("unknown", "clear"):
            raise ValueError("a missing date takes a date with its state, unknown, or clear")
        if key not in {x["key"] for x in missing.asks(root)} and choice != "clear":
            raise ValueError(f"{key} is not a date this archive expects")
        vd.set_verdict(root / layout.VERDICTS, key, "unknown" if choice == "unknown" else None)
        history.auto(root, f"wiki review: answer {key} {choice}")
        return (f"Cleared {key}" if choice == "clear" else f"{key}: unknown"), False
    value = cli.value_for(root, key, choice)
    k = cli.h_key(root, key)
    if value is None:
        vd.clear_everywhere(root, key, k)                   # only the files that hold it are written
        said = f"Cleared {key}"
    else:
        said = vd.set_verdict(root / layout.VERDICTS, k, value) or ""
    return said, True


def rebuild(root, message: str) -> None:
    """The archive and its pages rebuilt from the verdicts as written, with the one history step (`message`) that covers
    them. The caller holds the archive's write lock. The archive's compile is handed to the pages build, so the records
    are compiled once; but a Same that merged two kept Hs moves what was kept (`rekey`), and the pages then compile afresh."""
    root = Path(root)
    with history.hold(root, message):
        cap: dict = {}
        build.build_archive(root, capture=cap)
        moved = entities.rekey_redirected(root, confirm=True, by="review")     # a Same that merged two kept Hs: the survivor
        ubuild.build(root, **({} if moved else {"capture": cap}))             # takes what was kept under the other


def _answer_date(root, key: str, choice: str) -> str:
    """`set:<date>|<state>`: the date is written onto the record (an open end's `endDate`, or the missing property)."""
    date, state = missing.parse(choice)
    if key.startswith(cutoffs.vd.END):
        rec, prop = key[len(cutoffs.vd.END):], "endDate"
        if key not in {x["key"] for x in cutoffs.links(root)}:
            raise ValueError(f"{key} is not an open end")
    else:
        rec, _, prop = key[len(missing.KEY):].rpartition(".")
        if key not in {x["key"] for x in missing.asks(root)}:
            raise ValueError(f"{key} is not a date this archive expects")
    try:
        said = missing.set_date(root, rec, prop, date, state)
    except missing.Refused as e:
        raise ValueError(str(e)) from None
    if key.startswith(cutoffs.vd.END):                     # the end is stated now: the judgement it replaces goes
        vd.set_verdict(root / layout.VERDICTS, key, None)
    return said
