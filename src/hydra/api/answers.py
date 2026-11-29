"""api/answers.py — answering a review question (an open end, a merge, a place ...) with a verdict.

Moved from hydra-mcp (plans/imports.md I2c); `hydra_mcp.agent` re-exports these names. Keeps the evidence an answer
rests on beside the verdicts; the value a choice stands for is `hydra.review.answer`."""
from __future__ import annotations

from pathlib import Path

import yaml

from hydra.archive import layout
from hydra.api import hooks
from hydra.api.errors import IngestError
from hydra.api.records import _rebuild
from hydra.api.sources import AGENT
from hydra.archive.history import store as history
from hydra.records import entities
from hydra.review import answer as hanswer, verdicts as hverdicts
from hydra.universe import build as ubuild


def _evidence_file(root: Path) -> Path:
    return root / layout.INTERNAL / "review-evidence.yaml"


def _evidence(root: Path) -> dict:
    f = _evidence_file(root)
    try:
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) if f.is_file() else None
    except (OSError, yaml.YAMLError):
        doc = None
    return doc if isinstance(doc, dict) else {}


def _keep_evidence(root: Path, key: str, quote: str | None, source: str | None) -> None:
    """The words and the source an answer rests on, kept beside the verdicts (their file takes only the verdict)."""
    doc = _evidence(root)
    if quote or source:
        doc[key] = {k: v for k, v in (("quote", quote), ("source", source)) if v}
    elif key in doc:
        del doc[key]
    else:
        return
    f = _evidence_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump(doc, sort_keys=True, allow_unicode=True, width=10 ** 9), encoding="utf-8")


def answer(root: Path, key: str, choice: str, confirm: bool = False, quote: str | None = None,
           source: str | None = None) -> dict:
    try:
        value = hanswer.value_for(root, key, choice)
    except SystemExit as e:
        raise IngestError(str(e.code).removeprefix("hydra: ")) from None
    target = hanswer.h_key(root, key)
    out = {"id": key, "choice": choice, "writes": {target: value},
           **({"evidence": {k: v for k, v in (("quote", quote), ("source", source)) if v}} if quote or source else {})}
    if not confirm:
        return {**out, "next": "confirm with the person, then call again with confirm=true"}
    with history.hold(root, f"hydra-mcp answer {key}: {choice}", who=AGENT) as step:    # one step, the moves with it
        if value is None:                             # clear: from every verdicts file that holds it, as the Review page does
            hverdicts.clear_everywhere(root, key, target)
        line = hverdicts.set_verdict(root / layout.VERDICTS, target, value)
        _keep_evidence(root, target, quote if value is not None else None, source if value is not None else None)
        rep = _rebuild(root)
        moved = entities.rekey_redirected(root, confirm=True, by=AGENT)    # a Same that merged two kept Hs
        if key.startswith("end-"):                    # an open end is drawn from the pages, so they are rebuilt too
            ubuild.build(root)
    hooks.emit("log", root, f"answer {key}: {choice}")
    return {**out, "recorded": line, "build": rep, **({"moved": [m.line() for m in moved]} if moved else {}),
            "snapshot": step.snapshot}

