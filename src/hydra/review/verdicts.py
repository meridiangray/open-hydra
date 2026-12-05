"""verdicts.py — reading and applying the decisions in `.hydra/review/**/verdicts.yaml` (any depth).

One flat map, `{key: value}` (keys from ids.py):

    mrg-… / plu-…       confirmed | rejected, or {status, basis}
    ref-…               the record id this reference means (a pin)
    cap-<id>            the name to show for that record (a pin)
    stb-<slug>          the schema a name no record has is graduated as (stubs.py)
    dat-<record id>.<prop>   unknown: a date nobody could give (review/missing.py), not asked again
    end-<record id>     where an open-ended post stopped: {end, basis}, {state: holds} or {state: unknown}
                        (a judgement: the build draws it as an inferred end, never as a stated endDate)

`basis` is a fingerprint of the evidence at the time of the decision. A confirm
whose basis no longer matches lapses to `confirmed-stale` (shown again, not
applied); a rejection stays applied and is marked `stale`. Every reader goes
through `status()`, so both value forms work for every kind of row."""
from __future__ import annotations

import re
from pathlib import Path

import yaml


from hydra.archive import layout, yamlcache
from hydra.archive.io import write_atomic
from hydra.review import ids

STATUSES = ("confirmed", "rejected")
NONE = "none"           # a `ref-` answer: the text names nothing in this archive
END = "end-"
DATE = "dat-"            # dat-<record id>.<prop>: a missing date nobody could give (review/missing.py)
PIN_PREFIXES = ("ref-", "cap-", "stb-", "geo-", END, DATE)   # geo-H-<body>: the primary geometry a person chose
END_KINDS = ("Occupancy", "Employment", "Membership")   # the links an `end-<record id>` answers (review/cutoffs.py)
HIDE = "hdn-"           # hdn-<H body>.<ledger id>: an enrichment kept off the page (enrich/enrichlog.py)
END_STATES = ("holds", "unknown")
_END_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
_END_BASIS = re.compile(r"^[a-z-]+:.+$")


def valid_end(v) -> bool:
    """`{end: YYYY[-MM[-DD]], basis: <kind>:<id>}`, `{state: holds}` or `{state: unknown}`."""
    if not isinstance(v, dict):
        return False
    if set(v) == {"state"}:
        return v["state"] in END_STATES
    return (set(v) == {"end", "basis"} and isinstance(v["end"], str) and bool(_END_DATE.match(v["end"]))
            and isinstance(v["basis"], str) and bool(_END_BASIS.match(v["basis"])))


def ends(verdicts: dict | None) -> dict[str, dict]:
    """The `end-` decisions: record id -> {end, basis} or {state}."""
    return {k[len(END):]: v for k, v in (verdicts or {}).items()
            if isinstance(k, str) and k.startswith(END) and valid_end(v)}


def status(v) -> str | None:
    """The decision a verdict value records, whichever form it is written in."""
    return v.get("status") if isinstance(v, dict) else v


def basis(v) -> str | None:
    return v.get("basis") if isinstance(v, dict) else None


def status_of(verdicts: dict, key: str) -> str | None:
    return status((verdicts or {}).get(key))


def valid(key, v) -> bool:
    if isinstance(key, str) and key.startswith(END):
        return valid_end(v)
    if isinstance(key, str) and key.startswith(PIN_PREFIXES):
        return isinstance(v, str) and bool(v)
    return status(v) in STATUSES


def _yaml(path: Path):
    return (yamlcache.parse_kept(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}


def files(root) -> list[Path]:
    """Every `verdicts.yaml` under `.hydra/review/`, at any depth; the top one first."""
    dyn = Path(root) / layout.REVIEW_DIR
    top = [dyn / "verdicts.yaml"] if (dyn / "verdicts.yaml").is_file() else []
    return top + sorted(p for p in dyn.rglob("verdicts.yaml") if p.parent != dyn) if dyn.is_dir() else []


def load(root) -> tuple[dict, list[str]]:
    """Union of every verdicts.yaml under `.hydra/review/`. Two files disagreeing
    about one decision: the safe answer (`rejected`) wins; disagreeing pins
    cancel. Disagreements are returned."""
    root = Path(root)
    merged, where, issues = {}, {}, []
    for f in files(root):
        doc = _yaml(f)
        for k, v in (doc.items() if isinstance(doc, dict) else []):
            if not valid(k, v):
                continue
            if k in merged and merged[k] != v:
                issues.append(f"verdict {k}: {where[k]} says {merged[k]}, {f.name} says {v}")
                if k.startswith(PIN_PREFIXES):
                    merged.pop(k)
                else:
                    merged[k] = "rejected"
                continue
            merged.setdefault(k, v)
            where.setdefault(k, f.relative_to(root).as_posix())
    return merged, issues


def pins_from(verdicts: dict | None) -> dict[str, str]:
    """The `ref-` decisions: reference key -> chosen record id, or `none` ("this
    text names nothing in the archive": a decision, never followed as a pin;
    `said_none` reads it)."""
    return {k: v for k, v in (verdicts or {}).items()
            if isinstance(k, str) and k.startswith("ref-") and isinstance(v, str)}


def pin_target(pins: dict, record_id: str, prop: str, value: str, exists) -> str | None:
    """The pinned record id for this reference, if it still exists (a pin to a
    vanished record is ignored, never followed)."""
    pid = pins.get(ids.reference_key(record_id, prop, value))
    return pid if pid and pid != NONE and exists(pid) else None


def said_none(pins: dict, record_id: str, prop: str, value: str) -> bool:
    """A person answered this reference `none`: it stays unlinked, whatever a later
    build could match it to, until the answer is cleared. Keyed by the record that
    wrote the value, like every `ref-` decision, so it holds through merges."""
    return pins.get(ids.reference_key(record_id, prop, value)) == NONE


def apply(row: dict, verdict) -> None:
    """Set `row["status"]` from a verdict, honouring `basis` when it has one."""
    st = status(verdict)
    if not st:
        return
    vb = basis(verdict)
    drifted = bool(vb and row.get("basis") and vb != row["basis"])
    if st == "confirmed" and drifted:
        row["status"], row["was"] = "confirmed-stale", "confirmed"
    elif st == "rejected" and drifted:
        row["status"], row["stale"] = "rejected", True
    else:
        row["status"] = st


def clear_everywhere(root, key: str, *also: str) -> list[Path]:
    """Remove `key` (and any `also` forms of it) from every verdicts file under `.hydra/review/` that holds it,
    nested ones included; files that do not hold it are not written. Returns the files changed."""
    changed: list[Path] = []
    for f in files(root):
        doc = _yaml(f)
        held = [k for k in dict.fromkeys((key, *also)) if isinstance(doc, dict) and k in doc]
        for k in held:
            set_verdict(f, k, None)
        if held:
            changed.append(f)
    return changed


def set_verdict(path: Path, key: str, value) -> str | None:
    """Write `key: value` (or remove the key when value is None) in a verdicts
    file, touching only that key's lines. Returns the line written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8").split("\n") if path.is_file() else []
    out, i, head = [], 0, re.compile(rf"^{re.escape(key)}\s*:")
    while i < len(lines):
        if head.match(lines[i]):
            i += 1
            while i < len(lines) and lines[i][:1] in (" ", "\t") and lines[i].strip():
                i += 1                                    # the key's continuation lines
            continue
        out.append(lines[i])
        i += 1
    line = None
    if value is not None:
        if isinstance(value, dict):          # {status, basis} inline, on the key's one line
            line = f"{key}: " + yaml.safe_dump(value, sort_keys=False, default_flow_style=True,
                                               allow_unicode=True, width=10 ** 9).strip()
        else:
            line = yaml.safe_dump({key: value}, default_flow_style=False, allow_unicode=True,
                                  width=10 ** 9).strip()
        while out and out[-1] == "":
            out.pop()
        out.append(line)
    text = "\n".join(out).rstrip("\n") + "\n"
    parsed = yaml.safe_load(text) or {}
    if value is not None and parsed.get(key) != value or value is None and key in parsed:
        raise SystemExit(f"hydra: could not write {key} to {path} safely; file left unchanged")
    write_atomic(path, text)
    return line

