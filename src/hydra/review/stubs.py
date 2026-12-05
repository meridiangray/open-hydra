"""stubs.py — graduating a stub: a name links hold that no record has becomes one bare entity.

Moved down from cli/stubs.py (the `stubs` command keeps its listing and argv) so `hydra.api.stubs` does not import the
front end. Writes the `stb-<slug>` verdict, then rebuilds unless told not to."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from hydra.build import run as build
from hydra.schema import loader as schema
from hydra.archive import layout
from hydra.records import stubs as st
from hydra.cli import style
from hydra.review import verdicts as vd
from hydra.review.verdicts import set_verdict
from hydra.text import a as article


def graduated(root) -> list[dict]:
    """The stubs the decisions graduate: [{slug, name, links, fields, as}], from
    the last build (the links that now point at each)."""
    root = Path(root)
    chosen = st.decided(vd.load(root)[0])
    if not chosen:
        return []
    p = root / layout.CLAIMS_JSONL
    rows = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()] \
        if p.is_file() else []
    schema.ensure_for(root)
    names: dict[str, Counter] = {}
    links: dict[str, Counter] = {}
    for r in rows:
        if st.is_stub(r.get("record")) and r["prop"] == "name":
            names.setdefault(r["record"][len(st.PREFIX) + 1:], Counter())[r["value"]] += 1
            continue
        pdefs = schema.resolve(r["schema"])["props"] if r.get("schema") in schema.SCHEMA else {}
        if (pdefs.get(r["prop"]) or {}).get("type") == "entity" and st.slug(r["value"]) in chosen:
            links.setdefault(st.slug(r["value"]), Counter())[f"{r['schema']}.{r['prop']}"] += 1
    return [{"slug": s, "name": (names.get(s) or Counter({s: 1})).most_common(1)[0][0],
             "links": sum((links.get(s) or Counter()).values()), "fields": list(links.get(s) or []), "as": v}
            for s, v in sorted(chosen.items())]


def _rebuild(root, say) -> None:
    say(build.report(root, build.build_archive(root), verb="Rebuilt"))


def graduate(root, name: str, as_: str, no_build: bool, say) -> int:
    s = st.slug(name)
    found = {e["slug"]: e for e in st.found(root)}
    if s not in found:
        if s in st.decided(vd.load(root)[0]):
            raise SystemExit(f"hydra: '{name}' is already graduated (`stubs drop` undoes it)")
        raise SystemExit(f"hydra: no link names '{name}' without a record (`stubs` lists the names)")
    e = found[s]
    schema.ensure_for(root)
    sname = as_ or e["fits"]
    if not sname:
        raise SystemExit(f"hydra: the fields naming '{name}' ({' '.join(e['fields'])}) fit no one schema; "
                         f"pass --as")
    kind = next((k for k in schema.SCHEMA if k.lower() == sname.lower()), None)
    if not kind:
        raise SystemExit(f"hydra: no schema '{sname}'")
    if e["fits"] and not schema.is_a(kind, e["fits"]):
        raise SystemExit(f"hydra: {(lambda t: t[0].upper() + t[1:])(article(kind))} cannot be what {' '.join(e['fields'])} points at (it takes {article(e['fits'])})")
    set_verdict(root / layout.VERDICTS, st.key(name), kind)
    say(style.aside("  graduated") + f"   {e['name']}   " + style.aside(kind) + f"   {st.PREFIX}:{s}")
    if not no_build:
        _rebuild(root, say)
    return 0

