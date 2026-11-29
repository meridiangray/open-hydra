"""rules.py: each record against the rule files the archive has (lag-check plan §3.2), read-only.

    rule_check(root, records=None) -> {findings, stale, counted}

`records` are record ids (as a collection keeps them, or `self/pfx:id`); None checks every record. Each rule file is
the archive's own, else the one hydra ships (the loaders do that: `kinship`, `vocab`, `fold.load_direction`, `schema`).

    kinship.yaml                  a Family word's direction (quote, then birth dates), the relative's gender, the word listed
    schema ranges + direction.yaml each end of a record is a type its property allows (a Representation of Places fails);
                                  an end that is the other end. A party end that is a Place or a Position carries
                                  `suggest`, the ends it likely means (checks/ranges.py); one the person kept as written
                                  is not raised again
    vocabularies.yaml             a covered property (status, capacity) holds a listed word; a Representation names capacity
                                  and transaction
    positions.yaml                problems the file compiles with; an Occupancy role the positions do not place
facts.yaml is not built, so it is not read. Flags for a person, never a fix, on what no rule file covers:
    kinship.yaml: child-first     "Jonathan ..., where his father is Morris" with the record running the other way
    claim: employment             an Employment whose quote reports a claim or a story naming the employer
    positions.yaml: person        a Position named like a Person of the archive
Not done: a Place placed in another country than the document's (Georgetown): Places carry no country, only a guessed
latitude and longitude, so "outside the document's context" cannot be read from the data.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from hydra.schema import dates, kinship, loader as schema, vocab
from hydra.archive import layout, resources, yamlcache
from hydra.checks import ranges
from hydra.checks.common import View, finding, name_of, readonly, result
from hydra.checks.values import _flat
from hydra.review import questions as Q
from hydra.shape import rules as shape_rules
from hydra.structure import fold

MIN_PARENT_GAP = 14       # years between a parent's birth and a child's; less is flagged
CHILD_REACH = 200         # characters between the owner of "his father" and the pronoun
CLAIM_REACH = 120         # characters between a claim word and the employer it names
CLAIM = re.compile(r"\b(?:claim(?:s|ed|ing)?|boast(?:s|ed|ing)?|bragg?(?:s|ed|ing)?|pretend(?:s|ed|ing)?|"
                   r"purport(?:s|ed|edly)?|falsely|lied|lying|stor(?:y|ies)\s+(?:about|of)|fabricat\w+|"
                   r"(?:said|says|told\s+\w+(?:\s+\w+)?)\s+(?:that\s+)?(?:he|she|they)\s+(?:was|were|had|worked|served))\b")


def _own(root, rel: str) -> Path:
    own = Path(root) / rel
    return own if yamlcache.is_file(own) else resources.TEMPLATE / rel


def _names(view: View, rid: str, weak: bool = False) -> list[str]:
    rec = view.recs[rid]
    vals = view.values(rid, "name") + view.values(rid, "alias") + (view.values(rid, "weakAlias") if weak else [])
    return [v for v in dict.fromkeys(vals) if len(v) >= 4] or ([name_of(rec)] if name_of(rec) else [])


def _mentions(q: str, who: dict[str, list[str]]) -> list[tuple[int, int, str]]:
    """(start, end, who) for each place a name of one end is in the quote; a name both ends share is no answer."""
    ql, found = q.lower(), []
    for tag, names in who.items():
        for n in names:
            for m in re.finditer(rf"(?<!\w){re.escape(n.lower())}(?!\w)", ql):
                found.append((m.start(), m.end(), tag))
    spans = {}
    for s, e, tag in found:
        spans.setdefault((s, e), set()).add(tag)
    return sorted((s, e, next(iter(t))) for (s, e), t in spans.items() if len(t) == 1)


def _reading(q: str, word: str, person: list[str], relative: list[str]) -> str | None:
    """Which way the quote ties the two ends by the kin word: "ok" (the relative is the person's `word`),
    "reversed" (the person is the relative's), or None (it does not say). Reads "X, the father of Y" and "Y's father, X"."""
    ms = _mentions(q, {"p": person, "r": relative})
    w = re.escape(word.lower()).replace(r"\-", r"[- ]")
    ql = q.lower()
    for m in re.finditer(rf"(?<!\w){w}(?!\w)", ql):
        before = [x for x in ms if x[1] <= m.start() and m.start() - x[1] <= 40]
        after = [x for x in ms if x[0] >= m.end() and x[0] - m.end() <= 40]
        if after and re.fullmatch(r"\s*of\s+", ql[m.end():after[0][0]]) and before:
            holder, other = before[-1][2], after[0][2]
            if holder != other:
                return "ok" if holder == "r" else "reversed"
        poss = re.search(r"(?:'s|’s)\s+$", ql[:m.start()])
        if poss and after:
            owners = [x for x in ms if x[1] <= poss.start() and poss.start() - x[1] <= 2]
            holder = after[0][2]
            if owners and owners[-1][2] != holder and re.fullmatch(r"\s*(?:is|was|,)?\s*", ql[m.end():after[0][0]]):
                return "ok" if holder == "r" else "reversed"
    return None


def _own_reading(q: str, word: str, person: list[str], relative: list[str]) -> str | None:
    """The sentence names no "of" or "'s" but a pronoun: "Jonathan ..., where his father is Morris". The end named
    closest before "his/her/their <word>" owns the kin word; "ok" if that is the person, "reversed" if the relative
    (a person has a `father` or a `son`, so the owner is the person whichever way the word runs). The other end must
    be named in the quote too."""
    ms = _mentions(q, {"p": person, "r": relative})
    if len({x[2] for x in ms}) < 2:
        return None
    w = re.escape(word.lower()).replace(r"\-", r"[- ]")
    for m in re.finditer(rf"(?<!\w)(?:his|her|their)\s+{w}(?!\w)", q.lower()):
        before = [x for x in ms if x[1] <= m.start() and m.start() - x[1] <= CHILD_REACH]
        if before:
            return "ok" if before[-1][2] == "p" else "reversed"
    return None


def _claim_slice(q: str, employer: list[str]) -> str | None:
    """The stretch of the quote where a claim, a story or a boast comes shortly before the employer's name, in one sentence."""
    ql = q.lower()
    for n in employer:
        for m in re.finditer(rf"(?<!\w){re.escape(n.lower())}(?!\w)", ql):
            lo = max(0, m.start() - CLAIM_REACH)
            seg = ql[lo:m.start()]
            seg = seg[seg.rfind(". ") + 2:] if ". " in seg else seg           # the same sentence only
            c = CLAIM.search(seg)
            if c:
                a = m.start() - len(seg) + c.start()
                return q[a:m.end()]
    return None


def _gender(v: str) -> str | None:
    v = v.strip().lower()
    return "male" if v in ("m", "male", "man") else "female" if v in ("f", "female", "woman") else None


def _family(view, kin, rec, out, F):
    p_id = next((i for pn, i, _ in view.ends(rec) if pn == "person"), None)
    r_id = next((i for pn, i, _ in view.ends(rec) if pn == "relative"), None)
    word = (view.prop(rec, "relationship") or [""])[0]
    rid = rec["id"]
    if not word:
        return
    if kin.base(word) not in kin.words:
        out.append(F("warn", rec, "kinship.yaml: word", f"the word '{word}' is not in kinship.yaml, so it reads as a plain sideways tie.",
                     "Add the word to .hydra/rules/kinship.yaml (what it says and its gender), or use a listed word."))
    if p_id and p_id == r_id:
        out.append(F("error", rec, "kinship.yaml: ends", "the person and the relative are the same entity.",
                     "Name the relative: a different person."))
        return
    if not (p_id and r_id):
        return
    kind = next((k for k in kinship.KINDS if kin.is_(word, k)), None)
    # the relative's gender against the word
    want = kin.gender(word)
    got = {_gender(v) for v in view.values(r_id, "gender")} - {None}
    if want and got and want not in got:
        out.append(F("error", rec, "kinship.yaml: gender",
                     f"'{word}' says the relative is {want}; {view.recs[r_id].get('properties', {}).get('name', [r_id])[0]} is recorded {'/'.join(sorted(got))}.",
                     "Swap the ends if the tie is the other way, or fix the word or the gender."))
    # the word's direction against the quote
    if kind in ("parent", "child"):
        read = _reading(view.quote(rec), kin.base(word), _names(view, p_id), _names(view, r_id))
        if read == "reversed":
            out.append(F("error", rec, "kinship.yaml: direction",
                         f"the quote says the person is the relative's {kin.base(word)}, but the record says the relative is the person's {kin.base(word)}.",
                         "Swap `person` and `relative` (the word names the relative from the person's side)."))
        elif read is None and _own_reading(view.quote(rec), kin.base(word), _names(view, p_id, True), _names(view, r_id, True)) == "reversed":
            out.append(F("warn", rec, "kinship.yaml: child-first",
                         f"the quote names the relative first and then says \"his/her {kin.base(word)}\", so the relative owns the {kin.base(word)}; "
                         f"the record says the relative is the person's {kin.base(word)}.",
                         "Read the sentence; swap `person` and `relative` if the one named first is the one who has the "
                         f"{kin.base(word)}."))
        # generation against birth dates
        py, ry = (dates.year((view.values(i, "birthDate") or [None])[0]) for i in (p_id, r_id))
        if py and ry:
            parent, child = (ry, py) if kind == "parent" else (py, ry)
            if parent >= child:
                out.append(F("error", rec, "kinship.yaml: generation",
                             f"the {'relative' if kind == 'parent' else 'person'} is the parent but was born in {parent}, the child in {child}.",
                             "Swap `person` and `relative`, or check the birth dates."))
            elif child - parent < MIN_PARENT_GAP:
                out.append(F("warn", rec, "kinship.yaml: generation",
                             f"a parent born {parent} and a child born {child}: {child - parent} years apart.",
                             "Check the birth dates against the text."))


def _claim_as_employment(view, rec, out, F):
    q = view.quote(rec)
    emp = next((i for pn, i, _ in view.ends(rec) if pn == "employer"), None)
    if not q or not emp:
        return
    hit = _claim_slice(q, _names(view, emp, True))
    if hit:
        f = F("warn", rec, "claim: employment",
              f"the quote reports a claim or a story, not a job: \"{hit}\".",
              "Read the sentence; if the person only said it, record it as a claim (or drop it), not as Employment.")
        f["quote"] = hit
        out.append(f)


def _position_named_person(view, rec, out, F, people):
    n = _flat(name_of(rec))
    if n and n in people:
        who = people[n]
        f = F("warn", rec, "positions.yaml: person",
              f"the Position '{name_of(rec)}' is the name of a person in this archive ({who[1]}).",
              "A post is named by its title; record the person as a Person, with the post as an Occupancy or Employment role.")
        f["records"] = [rec["id"], who[0]]
        f["quote"] = view.quote(rec)
        out.append(f)


def kept_as_written(root) -> set[tuple[str, str, str]]:
    """(record, property, end) the person kept as written on a "schema range" question (its option's action
    `keep-as-written`): asked once, settled, never raised again."""
    out = set()
    for q in Q.load(root):
        a = (q.get("answer") or {}).get("choice")
        act = (q.get("actions") or {}).get(a) if a else None
        if isinstance(act, dict) and act.get("do") == "keep-as-written":
            out.add((str(act.get("record")), str(act.get("prop")), str(act.get("end"))))
    return out


def _ranges(view, rec, out, F, direction, kept=frozenset()):
    sch = rec.get("schema") or "Thing"
    props = schema.resolve(sch)["props"]
    ends = []
    for pname, eid, tgt in view.ends(rec):
        d = props.get(pname) or {}
        rng = d.get("range")
        ts = tgt.get("schema") or "Thing"
        if rng and ts in schema.SCHEMA and not schema.is_a(ts, rng) and (rec["id"], pname, eid) not in kept:
            f = F("error", rec, "schema range",
                  f"{sch}.{pname} takes a {rng}, but '{name_of(tgt) or eid}' is a {ts}.",
                  f"Use a {rng} for `{pname}` (for a place, a GeoLink or the body that holds it), or change the record's schema.")
            if rng == "LegalEntity" and (ts == "Place" or schema.is_a(ts, "Position")):
                f["prop"], f["end"] = pname, eid
                f["suggest"] = ranges.suggestions(view, rec, pname, eid)   # a state is its government; a post its holder or body
            out.append(f)
        ends.append((pname, eid))
    edge = (schema.SCHEMA.get(sch) or {}).get("edge")
    if edge:
        a = next((e for p, e in ends if p == edge.get("source")), None)
        b = next((e for p, e in ends if p == edge.get("target")), None)
        if a and b and view.key(a) == view.key(b):
            out.append(F("error", rec, "direction.yaml: ends", f"both ends of the {sch} are the same entity.",
                         "Name the other end, or drop the record."))


def _vocab(view, vocabs, rec, out, F):
    sch = rec.get("schema") or "Thing"
    for want in vocab.covered(vocabs):
        s, _, p = want.partition(".")
        if not schema.is_a(sch, s):
            continue
        for v in view.prop(rec, p):
            if vocab.outside(vocabs, sch, p, v):
                name, voc = vocab.lookup(vocabs, sch, p)
                out.append(F("error" if voc.get("strict") else "warn", rec, "vocabularies.yaml: value",
                             f"{p} '{v}' is not one of the {name} words ({', '.join(sorted(voc['values']))}).",
                             f"Use a listed word, or add '{v}' to .hydra/rules/{'sourcekinds' if voc.get('strict') else 'vocabularies'}.yaml."))
    if schema.is_a(sch, "Representation"):
        if not view.prop(rec, "capacity"):
            out.append(F("warn", rec, "capacity.yaml: capacity", "the Representation names no capacity.",
                         "Say in what capacity the agent acts (officer, negotiator, signatory, ...) if the text does."))
        if not view.prop(rec, "transaction"):
            out.append(F("warn", rec, "capacity.yaml: transaction", "the Representation names no transaction.",
                         "Name the deal the agent acts in, if the text does."))


def _positions(view, pos, rec, out, F):
    if rec.get("schema") == "Occupancy":
        for role in view.prop(rec, "role"):
            if not shape_rules.canonical(role, pos):
                out.append(F("warn", rec, "positions.yaml: role", f"the role '{role}' is not a position or title in positions.yaml.",
                             "Add it as a title of the position it means, in .hydra/rules/positions.yaml."))


def rule_check(root, records=None, view=None) -> dict:
    with readonly(root):
        view = view or View(root)
        root = Path(root)
        kin = kinship.load(root)
        vocabs = vocab.load(root)
        direction = fold.load_direction(_own(root, layout.DIRECTION))
        generic = yamlcache.load(root / layout.DEFAULT_POSITIONS) if yamlcache.is_file(root / layout.DEFAULT_POSITIONS) else \
            (yamlcache.load(resources.TEMPLATE / layout.DEFAULT_POSITIONS) if yamlcache.is_file(resources.TEMPLATE / layout.DEFAULT_POSITIONS) else {})
        declared = yamlcache.load(_own(root, layout.POSITIONS)) if yamlcache.is_file(_own(root, layout.POSITIONS)) else {}
        compiled = shape_rules.compile_rules(generic or {}, declared or {}, (), direction)
        findings: list[dict] = []
        ids = view.selected(records)
        kept = kept_as_written(root)

        def F(sev, rec, rule, what, fix):
            return finding("rules", sev, view.entity_of(rec), [rec["id"]], what, fix, rule=rule)

        people: dict[str, tuple[str, str]] = {}                 # flat name of a Person -> (record id, name)
        for r2 in view.recs.values():
            if (r2.get("schema") or "") in schema.SCHEMA and schema.is_a(r2["schema"], "Person"):
                for n in view.prop(r2, "name") + view.prop(r2, "alias"):
                    if len(_flat(n).split()) > 1:
                        people.setdefault(_flat(n), (r2["id"], n))
        for rid in ids:
            rec = view.recs[rid]
            sch = rec.get("schema") or "Thing"
            if sch not in schema.SCHEMA:
                findings.append(F("error", rec, "schema", f"'{sch}' is not a type this archive's schema has.", "Use a schema type from `describe_schema`."))
                continue
            _ranges(view, rec, findings, F, direction, kept)
            if schema.is_a(sch, "Family"):
                _family(view, kin, rec, findings, F)
            if schema.is_a(sch, "Employment"):
                _claim_as_employment(view, rec, findings, F)
            if schema.is_a(sch, "Position"):
                _position_named_person(view, rec, findings, F, people)
            _vocab(view, vocabs, rec, findings, F)
            _positions(view, compiled["positions"], rec, findings, F)
        if records is None:
            for issue in compiled["issues"]:
                findings.append(finding("rules", "warn", layout.POSITIONS, [], f"positions.yaml: {issue}",
                                        "Fix the position in .hydra/rules/positions.yaml.", rule="positions.yaml: file"))
        by = Counter(f["rule"] for f in findings)
        counted = {"records": len(ids), "findings_by_rule": dict(by),
                   "findings_by_severity": dict(Counter(f["severity"] for f in findings))}
        return result(view, findings, counted)
