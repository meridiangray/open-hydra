"""archetypes: kinds of entry, and how well each entry fits one (hydra/archetypes.py).

    hydra-ctl archetypes [<dir>] list                         every archetype, where it is defined, its signs
    hydra-ctl archetypes [<dir>] score [--archetype ID] [--min N] [--json]
                                                              each entry's score against each archetype it is measured by
    hydra-ctl archetypes [<dir>] decide <body> <ID> yes|no|clear
                                                              say an entry is, or is not, one (the Review page does this too)
    hydra-ctl archetypes [<dir>] sign <ID> name|prop|link|key|wikidata <value> [--weight N]
                                                              add a sign to an archetype in the archive's own file
                                                              (a shipped one is copied there first). wikidata takes
                                                              P31=Q3917681 or P39=any

A Wikidata sign is read from the archive's cached items (.hydra/cache/wikidata/), never fetched; `hydra-ctl
wikidata prop P…` says what a property code means."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import yaml

from hydra.shape import archetypes as A
from hydra.archive import layout, resources


def _pages(root) -> dict:
    return {p["body"]: p for p in resources.read_jsonl(Path(root) / layout.UNIVERSE_PARSED / "pages.jsonl")
            if (p.get("scope") or {}).get("in", True)}


def _sign(kind: str, value: str, weight: float) -> dict:
    if kind == "wikidata":
        m = re.fullmatch(r"(P\d+)=(any|Q\d+(?:,Q\d+)*)", value.strip(), re.I)
        if not m:
            raise SystemExit("hydra: a wikidata sign is P31=Q5 (several: P31=Q5,Q6) or P39=any")
        pid, vals = m.group(1).upper(), m.group(2)
        s: dict = {"wikidata": {pid: "any" if vals.lower() == "any" else [v.upper() for v in vals.split(",")]}}
    elif kind == "link" and "," in value:
        s = {"link": [v.strip() for v in value.split(",") if v.strip()]}
    else:
        s = {kind: value}
    if weight != 1:
        s["weight"] = weight
    return s


def main(argv: list[str] | None = None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl archetypes", description="Kinds of entry, and how well each entry fits one.")
    ap.add_argument("words", nargs="+", metavar="[dir] action ...")
    ap.add_argument("--archetype", help="score: only this archetype")
    ap.add_argument("--min", type=int, default=0, help="score: only scores at or above this")
    ap.add_argument("--json", action="store_true", help="score: as JSON")
    ap.add_argument("--weight", type=float, default=1, help="sign: its weight (default 1)")
    a = ap.parse_args(argv)
    words = list(a.words)
    lead = words.pop(0) if words and resources.names_archive(words[0]) and len(words) > 1 else None
    root = resources.archive(lead)
    action = words.pop(0) if words else "list"
    try:
        if action == "list":
            for aid, d in A.definitions(root).items():
                say(f"{aid}  {d['label']}  [{', '.join(d['schema'])}]  fit {d['fit']}%  ({d['from']})")
                for i in range(len(d["signs"])):
                    say(f"    {d['signs'][i]['weight']:g}  {A.explain(d, i)}")
            return 0
        if action == "score":
            rows = [r for r in A.report(root, _pages(root), a.archetype) if r["score"] >= a.min]
            if a.json:
                say(json.dumps(rows, ensure_ascii=False, indent=1))
                return 0
            for r in rows:
                mark = {"yes": " yes", "no": " no"}.get(r["said"], " fits" if r["score"] >= r["fit"] else "")
                say(f"{r['score']:>3}%{mark:<5}  {r['label']}  {r['title']}  ({r['body']})")
            return 0
        if action == "decide":
            if len(words) != 3:
                raise SystemExit("hydra: decide <body> <archetype> yes|no|clear")
            say(A.decide(root, *words))
            return 0
        if action == "sign":
            if len(words) != 3 or words[1] not in A.SIGNS:
                raise SystemExit(f"hydra: sign <archetype> {'|'.join(A.SIGNS)} <value>")
            aid, kind, value = words
            defs = A.definitions(root)
            if aid not in defs:
                raise SystemExit(f"hydra: no archetype {aid!r} (see `hydra-ctl archetypes list`)")
            own = Path(root) / A.OWN
            doc = (yaml.safe_load(own.read_text(encoding="utf-8")) or {}) if own.is_file() else {}
            if aid not in doc:                         # copy the definition in force, so the archive's own wins
                src = yaml.safe_load(Path(defs[aid]["from"]).read_text(encoding="utf-8"))[aid]
                doc[aid] = src
            doc[aid].setdefault("signs", []).append(_sign(kind, value, a.weight))
            own.parent.mkdir(parents=True, exist_ok=True)
            own.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
            A.definitions(root)                        # still valid?
            say(f"{aid}: added {kind} {value} to {own}")
            return 0
        raise SystemExit("hydra: archetypes list | score | decide | sign")
    except A.ArchetypeError as exc:
        raise SystemExit(f"hydra: {exc}") from None
