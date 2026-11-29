"""suggeststate.py — what Suggest remembers: the suggestions a person dismissed, and the decisions Dismiss wrote in Review's
name. Moved out of suggest.py so enrichlog (reset, purge) can read and clear it without importing the suggestion engine;
suggest re-exports every name, so `suggest._CACHE.clear()` and `suggest.dismissed(...)` keep working.

    suggestion_id(rule, key)   `<code>.<key>` (CODES: `mrg`, `wkf`...): a suggestion's id, as every store keeps it
    rule_of(sid)               the rule a suggestion id is of: `wkf` -> `wikidata-find`
    dismissal_key(body, sid)   `sug-<H body>.<suggestion id>`: the verdicts key of a dismissed suggestion
    dismissed(root, body)      the suggestion ids dismissed for one entry
    decisions_made(root, body) what Dismiss decided in Review's place that still stands
    _CACHE                     suggest's per-archive cache of built suggestions (cleared when a decision changes)
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from hydra.shape import archetypes
from hydra.archive import layout, yamlcache
from hydra.records import keeping
from hydra.review import answer as cli, verdicts as vd
from hydra.universe import redirects

KEY = "sug-"
CODES = {"merge": "mrg", "coref": "crf", "resolve": "rsv", "places": "plc", "wikidata": "wkd", "wikidata-find": "wkf",
         "wikipedia": "wkp", "commons": "cmn", "footnotes": "ftn"}   # a rule's code in its suggestions' ids (format 4)
PROBES = f"{layout.CACHE_DIR}/probes"
_CACHE: dict[str, tuple[tuple, dict]] = {}
MADE = f"{layout.REVIEW_DIR}/suggest-dismissed.yaml"     # {H body: {suggestion id: {key|archetype, said}}}: decisions Dismiss made in Review's name


def _qid(page: dict) -> str | None:
    for k in page.get("keys") or ():
        if k.get("ns") == "wikidata" and re.fullmatch(r"Q\d+", str(k.get("key") or ""), re.I):
            return str(k["key"]).upper()
    return None


def suggestion_id(rule: str, key: str | None = None) -> str:
    """A suggestion's id, as `sug-` keys, Dismiss's notes and the Links ledger store it: `<code>.<key>`, or the code
    alone (a probe: one per enricher). A rule with no code in CODES (a cast's) keeps its own name."""
    code = CODES.get(rule, rule)
    return f"{code}.{key}" if key else code


def rule_of(sid: str) -> str:
    """The rule a suggestion id is of (`wkf` -> `wikidata-find`, `mrg.mrg-…` -> `merge`, `locate.x` -> `locate`)."""
    code = str(sid).partition(".")[0]
    return next((r for r, c in CODES.items() if c == code), code)


def dismissal_key(body: str, sid: str) -> str:
    return f"{KEY}{body}.{sid}"


def dismissed(root, body: str) -> set[str]:
    """The suggestion ids dismissed for this entry, those kept under a body merged into it included."""
    pres = tuple(f"{KEY}{b}." for b in redirects.gathered(root, body))
    return {k.split(".", 1)[1] for k in vd.load(root)[0] if k.startswith(pres)}


def _made(root) -> dict[str, dict[str, dict]]:
    """{live H body: {suggestion id: note}}: a merged entry's notes joined under the body that holds it now."""
    f = Path(root) / MADE
    doc = yamlcache.load(f) if f.is_file() else None
    return redirects.folded(root, {str(b): {str(k): dict(v) for k, v in x.items() if isinstance(v, dict)}
                                   for b, x in (doc.items() if isinstance(doc, dict) else ()) if isinstance(x, dict)})


def _keep_made(root, body: str, sid: str, note: dict | None) -> None:
    body = redirects.live(root, body)
    doc = _made(root)
    if note is None:
        doc.get(body, {}).pop(sid, None)
    else:
        keeping.keep(root, body, by="dismiss")             # kept under the entry's body: its H is published first
        doc.setdefault(body, {})[sid] = note
    doc = {b: dict(sorted(x.items())) for b, x in sorted(doc.items()) if x}
    f = Path(root) / MADE
    if doc:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=10 ** 9), encoding="utf-8")
    elif f.is_file():
        f.unlink()


def decisions_made(root, body: str) -> list[dict]:
    """The decisions Dismiss wrote for this entry in Review's place that still stand as written (a later answer in
    Review keeps its own): [{id, kind: merge|archetype, key|archetype}]."""
    out = []
    given = vd.load(root)[0]
    body = redirects.live(root, body)
    for sid, n in _made(root).get(body, {}).items():
        if n.get("kind") == "merge":
            st = vd.status_of(given, n["key"]) or vd.status_of(given, cli.h_key(Path(root), n["key"]))
            if st == "rejected":
                out.append({"id": sid, **n})
        elif n.get("kind") == "archetype" and archetypes.decisions(root).get(body, {}).get(n.get("archetype")) == "no":
            out.append({"id": sid, **n})
    return out
