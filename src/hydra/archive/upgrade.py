"""upgrade.py — move an older archive (format 2 or 3) to format 4, in one previewed step.

    plan(root)            [(what, apply)] the changes the move makes to this archive, in order; [] when there are none
    run(root, confirm)    the plan's words; with `confirm`, every change is made, recorded in `.hydra/upgraded.json`,
                          one commit made and the archive and its universe built again, under the write lock
                          (writelock.Busy while another writer holds it). Edits not yet committed are committed
                          first ("Edits before upgrade"); the old snapshot store (`.hydra/history/` and the `history:`
                          key of hydra.yaml) is removed once the repository has its first commit. The preview also
                          says when another writer holds the lock (refusal(root) says which). On a format-4 archive
                          whose last build is older than its files (an edit since), the archive is built first (derived files only): the
                          in-format steps judge by that build; with none to make, nothing changes
    reminted(root)        {old id: minted id} the re-mint step moved (`.hydra/reminted.json`); {} when none
    upgraded(root)        {format: what the move to it did} (`.hydra/upgraded.json`); {} when none

What format 4 changes (hydra-docs/docs/plans/format-upgrade.md, "Format 4 built"):

    the stored decision keys           three letters (id-prefixes §2b, items 5-14): `merge-` -> `mrg-`, `place-` ->
                                       `plu-` (`place-H-` -> `plu-H-`), `contra-` -> `cnt-`, `stub-` -> `stb-`, `date-`
                                       -> `dat-`, `arch-H-` -> `arc-H-`, `arch-` -> `arc-`, `hide-` -> `hdn-`, and a
                                       suggestion id's rule (`merge.` -> `mrg.`, `wikidata-find` -> `wkf`, ...:
                                       enrich/suggeststate.CODES) in every stored file that names them: verdicts,
                                       Dismiss's notes, the Links ledger, questions, tasks
    pictures                           under resources/{portraits,logos,thumbs,media}/ into the media store, named by
                                       their hash, and the rules that name them pointed there (media/migrate.py)
    universe/changes.jsonl             the H change log, seeded with one `seeded` row per H-table row
    the build                          the archive and its universe built again once the step is taken

What format 3 changed (hydra-docs/docs/notes/format-3.md), still made on a format-2 archive:

    collections/manifest.json          prefixes go to `hydra.yaml collections.<name>.prefix`; the file is deleted
                                       (the list of collections is `.hydra/parsed/collections.json`, derived)
    `format`                           stamped in hydra.yaml only (the build no longer writes it elsewhere)
    .hydra/wiki.yaml                   a stray probe: its settings join the root `wiki.yaml`; the file goes
    session/                           removed; an image in it goes into the media store (`.hydra/resources/media/<sha256>.<ext>`)
    universe/review/archetypes.yaml    `arch-H-<body>: {<archetype>: yes|no}` lines of universe/review/verdicts.yaml
    hints `set: {badge: x}`            `set: {badges: [x]}` (one name per display field)
    an old schema name                 `"schema"` rewritten to the current name in collections/ and the source entries
                                       (ingest.SCHEMA_RENAMES; empty until a type is renamed); also run on an archive
                                       already current (an in-format fix: `format` stays), previewed and written the same way
    `wikidata:` keys in                move to the archive's own Wikidata layer, .hydra/schema/wikidata/properties.yaml
    .hydra/schema/extensions/archive.yaml   (made if missing; wdlayer.move_legacy); also an in-format fix. The old keys are
                                       not read until then (format 4)
    an id with a renamed code          re-keyed to the code now (api/mint.LEGACY: GeoLink `sit-x` -> `geo-x`, the ten
                                       characters kept): the records, every stored file that names them (references,
                                       citations, review files, `cap-` keys), the decisions whose keys hash them
                                       (traced through the rows of the files as they are now) and the H-table. A `sit-x` beside a
                                       `geo-x` in one collection is that link written again: the old one goes. Also
                                       an in-format fix; it refuses while another writer holds the archive's lock
    an id not minted                   a record id that is not `<code>-<ten base32>` (a page flow's working ids saved before
                                       2026-11-25: `person-ann-lee`, `p37-ce2`, `p37-t1`, `p37-l1t2`; `evt-<name>`; a
                                       hand-made one) or is minted under another kind's code (`ent-` on a Person) gets a
                                       minted id (api/mint.remint), moved like a renamed code above. Computed Hs on these
                                       records are published first, so their bodies stay; a sameAs decision keeps its
                                       basis. The old ids are written to `.hydra/reminted.json` ({prefix, ids: {old: new}},
                                       a page-flow run's minted.json shape), where an old run's working id finds its record.
                                       Documents, pages, `stub:` names, Hs, one-word ids and an id that is the record's
                                       own key elsewhere (`Q42` with `upstream: wikidata:Q42`, as the Wikidata reader
                                       writes it) stay. Also an in-format fix
    a body a store keeps data under    published when the last universe build only computed it (entities.STORES: an
                                       `arch-H` line, an article, a chosen place...), so it keeps its id when the entry
                                       gains a key or an earlier record ("Publish stored bodies"; universe/review.publish,
                                       which writes the H-table through table.save). Also an in-format fix; it runs before
                                       the re-key steps, and needs a universe build to judge by

Nothing is lost: a file hydra cannot place is left where it is and named. `format:` is written last, so an
interrupted upgrade runs again."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
from datetime import datetime, timezone
from pathlib import Path

import yaml

from hydra import media
from hydra.api import mint
from hydra.enrich import suggeststate
from hydra.media import migrate
from hydra.records import entities, ingest, stubs
from hydra.archive import collections_io, layout, manifest, resources, vcs, vcsread, writelock
from hydra.build import freshness, run as build
from hydra.review import decide, ids, verdicts as vd
from hydra.schema import keys as hkeys, wdlayer
from hydra.shape import archetypes
from hydra.universe import bridge, build as ubuild, hid, layer, review as ureview, table

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}


def _manifest_prefixes(root: Path) -> dict[str, str]:
    p = root / layout.OLD_COLLECTIONS_MANIFEST
    if not p.is_file():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8")) or {}
    except ValueError:
        return {}
    return {n: e["prefix"] for n, e in (doc.get("collections") or {}).items()
            if isinstance(e, dict) and isinstance(e.get("prefix"), str)}


def _move_prefixes(root: Path) -> None:
    colls = dict(manifest.read(root).get("collections") or {})
    for n, p in _manifest_prefixes(root).items():
        entry = dict(colls.get(n) or {})
        entry.setdefault("prefix", p)                      # a choice already in hydra.yaml stands
        colls[n] = entry
    if colls:
        manifest.set_top(manifest.path(root), "collections", colls)
    (root / layout.OLD_COLLECTIONS_MANIFEST).unlink()


def _stray_wiki(root: Path) -> None:
    stray, mine = root / layout.INTERNAL / "wiki.yaml", root / "wiki.yaml"
    text = stray.read_text(encoding="utf-8")
    doc = yaml.safe_load(text) or {}
    if doc and isinstance(doc, dict):
        have = (yaml.safe_load(mine.read_text(encoding="utf-8")) or {}) if mine.is_file() else {}
        for k, v in doc.items():
            if k not in have:                              # the root file speaks first
                manifest.set_top(mine, k, v)
    stray.unlink()


def _session(root: Path) -> list[str]:
    """The files of session/ that are not images or markers: they stay, and are named."""
    left = []
    store = media.archive_store(root)
    d = root / "session"
    for f in sorted(p for p in d.rglob("*") if p.is_file()):
        if f.name == ".gitkeep":
            f.unlink()
        elif f.suffix.lower() in IMAGES:
            store.put(f)
            f.unlink()
        else:
            left.append(f.relative_to(root).as_posix())
    for sub in sorted((x for x in d.rglob("*") if x.is_dir()), key=lambda x: -len(x.parts)):
        if not any(sub.iterdir()):
            sub.rmdir()                                    # a folder emptied above
    if not any(d.iterdir()):
        d.rmdir()
    return left


def _archetypes(root: Path) -> None:
    """Each body's decisions as an `arch-H-<body>` line, the body kept first (`entities.keep`: a computed H is published,
    a redirected one followed). A universe built once but without its parsed canon now cannot publish: the line is
    written under the body as it was, and `check` names it (the step "Publish stored bodies" takes it after a build)."""
    old = root / "universe" / "review" / "archetypes.yaml"
    doc = yaml.safe_load(old.read_text(encoding="utf-8")) or {}
    for body, by in sorted(doc.items()):
        if isinstance(by, dict):
            try:
                body = entities.keep(root, str(body), by="upgrade")
            except RuntimeError:
                pass
            mine = {**(archetypes.decisions(root).get(body) or {}),          # two bodies one H holds now: both answers
                    **{str(a): str(v) for a, v in by.items() if v in ("yes", "no")}}
            layer.set_pin(root, f"{archetypes.KEY}{body}", dict(sorted(mine.items())))
    old.unlink()


_FLOW = re.compile(r"""(\bset:\s*\{[^}\n]*?)\bbadge:\s*("[^"\n]*"|'[^'\n]*'|[^,}\s]+)""")
_BLOCK = re.compile(r"^(\s+)badge:\s*(\S.*?)\s*$")


def badge_lines(text: str) -> str:
    """hints.yaml with `badge: x` (a line's `set:` map, or a block key) written as `badges: [x]`; comments as they were."""
    out = []
    for line in text.split("\n"):
        if not line.lstrip().startswith("#"):
            line = _FLOW.sub(lambda m: f"{m.group(1)}badges: [{m.group(2)}]", line)
            line = _BLOCK.sub(lambda m: f"{m.group(1)}badges: [{m.group(2)}]", line)
        out.append(line)
    return "\n".join(out)


def _hints(root: Path) -> None:
    p = root / layout.HINTS
    p.write_text(badge_lines(p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")


def _has_old_badge(root: Path) -> bool:
    p = root / layout.HINTS
    return p.is_file() and badge_lines(p.read_text(encoding="utf-8")) != p.read_text(encoding="utf-8")


def _old_schema_files(root: Path) -> dict[Path, set[str]]:
    """{record file: the old schema names its records still carry} (ingest.SCHEMA_RENAMES), collections and source entries."""
    out = {}
    for f in [*resources.record_files(root)[0], *resources.record_files(root)[1]]:
        try:
            old = {str(r.get("schema")) for r in ingest.raw_records(f.read_text(encoding="utf-8"))} & set(ingest.SCHEMA_RENAMES)
        except (ValueError, OSError):
            continue
        if old:
            out[f] = old
    return out


def _rename_schemas(root: Path) -> None:
    """Rewrite each old schema name where a record says it, the file otherwise as it was."""
    for f in _old_schema_files(root):
        text = f.read_bytes().decode("utf-8")                # bytes, so a file's own line endings (CRLF) stay
        for old, new in ingest.SCHEMA_RENAMES.items():
            text = re.sub(r'("schema"\s*:\s*)"%s"' % re.escape(old), rf'\1"{new}"', text)
        collections_io.restore(f, text.encode("utf-8"))


# ---- ids with a renamed code (mint.LEGACY: GeoLink `sit-` -> `geo-`) ----------------------------------------------

STORED = {".json", ".jsonl", ".jsonld", ".yaml", ".yml"}       # the files an id is stored in
DERIVED = (layout.PARSED_DIR, layout.UNIVERSE_PARSED, layout.CACHE_DIR, layout.HISTORY_DIR, ".git")   # rebuilt, or history's own
LEGACY_TOKEN = re.compile(r"(?<![0-9A-Za-z])(?:%s)-[%s]{%d}(?![0-9a-z])"
                          % ("|".join(mint.LEGACY), mint.ALPHABET, mint.SIZE))


def legacy_ids(root) -> dict[str, str]:
    """{record id: its id now} for every stored record whose minted id has a renamed code (no collection tag)."""
    cols, entries = resources.record_files(root)
    out = {}
    for f in [*cols, *entries]:
        try:
            recs = ingest.raw_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for r in recs:
            local = str(r.get("id") or "").rpartition(":")[2]
            new = mint.renamed(local)
            if new:
                out[local] = new
    return out


def _twins(root, olds: dict[str, str]) -> dict[Path, set[str]]:
    """{collection file: its old ids whose new id it already holds} (the link written again after the rename)."""
    out = {}
    for f in resources.record_files(root)[0]:
        recs = collections_io.read(f)[0] or []
        have = {str(r.get("id") or "").rpartition(":")[2] for r in recs if isinstance(r, dict)}
        twins = {i for i in have if i in olds and olds[i] in have}
        if twins:
            out[f] = twins
    return out


def _row_key(row: dict, ren) -> str | None:
    """The key a decision on this build row has once its ids are renamed (review/ids.py)."""
    if row.get("rel") == "sameAs":
        return ids.merge_key(ren(row["a"]), ren(row["b"]))
    if row.get("rel") == "placedUnder":
        return ids.place_key(ren(row["sub"]), ren(row["sup"]))
    if row.get("rel") == "references":
        return ids.reference_key(ren(row["record"]), row["prop"], ren(row["value"]))
    return None


def _new_key(key, rows: dict, ren) -> str | None:
    """A decision key that hashes record ids, as it reads once they are renamed; None for any other key."""
    if not isinstance(key, str):
        return None
    if key in rows:
        return _row_key(rows[key], ren)
    if key.startswith("contra-") and key[len("contra-"):] in rows:       # a rejected sameAs merged anyway: its merge's key
        new = _row_key(rows[key[len("contra-"):]], ren)
        return ids.contradiction_key(new) if new else None
    return None


def _stored_files(root: Path) -> list[Path]:
    """The files that store ids: STORED, and a task's file (its front matter's claims name records as evidence)."""
    return [p for p in sorted(root.rglob("*")) if p.is_file()
            and (p.suffix.lower() in STORED or p.suffix.lower() == ".md" and p.parent == root / layout.TASKS_DIR)
            and not p.relative_to(root).as_posix().startswith(DERIVED)]


_MEMBER = re.compile(r"([^\s\"'/:\[\]{},|]+)/[^\s\"'/:\[\]{},|]*:$")    # `<member>/<tag>:` just before an id (canon.jsonl)


def _other_member(text: str, at: int) -> bool:
    """Whether the id at `at` is named as another universe member's record (`reg/case:a1`): not this archive's to move."""
    m = _MEMBER.search(text[max(0, at - 200):at])
    return bool(m and m.group(1) != layer.SELF)


def _is_key(text: str, at: int, spaces: set[str]) -> bool:
    """Whether the id at `at` is the key part of another system's `ns:key` (`wikidata:Q42`, a declared namespace): the
    record that shares the Q-number is renamed, the key it is pinned to is not (it would change the basis of its
    decisions and point at nothing)."""
    m = re.search(r"([A-Za-z0-9_.\-]+):$", text[max(0, at - 64):at])
    return bool(m and m.group(1).lower() in spaces)


def _renamer(olds: dict[str, str]):
    """ren(x): a record id or ref (`p37-t1`, `draft:p37-t1`, `self/draft:p37-t1`) under its new id; anything else as it was."""
    def ren(x):
        if not isinstance(x, str):
            return x
        head, sep, local = x.rpartition(":")
        if local not in olds or _other_member(head + sep, len(head + sep)):
            return x
        return f"{head}{sep}{olds[local]}"
    return ren


def _computed_hs(root: Path, olds) -> list[str]:
    """The bodies of the last build's computed Hs (no table row) with a member among `olds` (ids, no collection tag)."""
    canon = root / layout.UNIVERSE_PARSED / "canon.jsonl"
    if not (layer.is_universe(root) and canon.is_file()):
        return []
    ren = _renamer({o: "" for o in olds})
    return sorted({r["body"] for r in resources.read_jsonl(canon)
                   if r.get("state") == "c" and not r.get("redirect") and r.get("body")
                   and any(ren(m) != m for m in r.get("members") or ())})


def _freeze_hs(root: Path, olds) -> int:
    """A computed H's body is derived from its anchor record's id, so it would move with the id: every computed H with a
    member being re-keyed is published first (universe/review.publish), and its body stays. -> how many."""
    bodies = _computed_hs(root, olds)
    return ureview.publish(root, bodies, by="upgrade") if bodies else 0


def _rebase(root: Path, moved: list[tuple[Path, str, dict]]) -> None:
    """A sameAs decision keeps the basis it was made on: a basis hashes the two records in id order, which a new id can
    turn round, so a decision that was current is given its row's basis under the new ids (built in memory, nothing
    written), and does not read as stale."""
    if not moved:
        return
    cap: dict = {}
    build.build_archive(root, write=False, capture=cap)
    now = {r["id"]: r for r in cap.get("ledger") or () if isinstance(r, dict) and r.get("id")}
    for f, key, v in moved:
        b = (now.get(key) or {}).get("basis")
        if b and b != vd.basis(v):
            vd.set_verdict(f, key, {**v, "basis": b})


def _rows_now(root: Path) -> dict[str, dict]:
    """{key: review row} of the archive's files as they are now, so a decision is traced by the ids its key hashes
    now: the last build's rows while that build still stands, else built in memory (nothing written). The last build
    is behind when an earlier step of this run moved ids (a `sit-` record re-keyed before the re-mint traces a reference
    from it) or the files changed after it."""
    if freshness.up_to_date(root):
        return resources.review_rows(root)
    cap: dict = {}
    build.build_archive(root, write=False, capture=cap)
    return {r["id"]: r for r in cap.get("ledger") or () if isinstance(r, dict) and r.get("id")}


def _rekey(root: Path, olds: dict[str, str], token: re.Pattern, keep: tuple[str, ...] = ()) -> None:
    """Records under new ids ({old id: new id}, no collection tag), in every stored file that names them (`token` finds
    an old id), the decisions whose keys hash them (traced through the rows of the files as they are now) and the
    H-table, whose computed Hs are published first so they keep their bodies. `keep`: stored files (archive-relative)
    left as written. One machinery for every re-key step."""
    ren = _renamer(olds)
    spaces = set(hkeys.load(root)["namespaces"])
    rows = _rows_now(root)                                 # before anything moves: they still hold the old ids
    _freeze_hs(root, olds)
    moved = []
    for f in vd.files(root):
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for k, v in (doc.items() if isinstance(doc, dict) else ()):
            new = _new_key(k, rows, ren)
            if new and new != k:
                vd.set_verdict(f, k, None)
                if new not in doc:                         # a decision already made under the new key stands
                    vd.set_verdict(f, new, v)
                    if vd.basis(v) and vd.basis(v) == (rows.get(k) or {}).get("basis"):
                        moved.append((f, new, v))
    if layer.is_universe(root) and token.search((root / layout.CANON).read_text(encoding="utf-8")
                                                if (root / layout.CANON).is_file() else ""):
        h_rows = table.load(root)                          # `self/<id>` anchors and members follow, sorted again
        for row in h_rows.values():
            row["anchor"], row["members"] = ren(row["anchor"]), sorted(ren(m) for m in row.get("members") or [])
        table.save(root, h_rows)
    for f in _stored_files(root):                          # records, references, citations, review files, `cap-` keys
        if f.relative_to(root).as_posix() in keep:
            continue
        try:
            text = f.read_bytes().decode("utf-8")          # bytes, so a file's own line endings (CRLF) stay
        except (UnicodeDecodeError, OSError):
            continue
        new = token.sub(lambda m: m.group(0) if _other_member(text, m.start()) or _is_key(text, m.start(), spaces)
                        else olds.get(m.group(0), m.group(0)), text)
        if new != text:
            collections_io.restore(f, new.encode("utf-8"))
    _rebase(root, moved)


def _rekey_legacy(root: Path) -> None:
    olds = legacy_ids(root)
    for f, twins in _twins(root, olds).items():           # the newer write of the same link stays
        recs, lines = collections_io.read(f)
        collections_io.write(f, [r for r in recs if str(r.get("id") or "").rpartition(":")[2] not in twins], lines)
    _rekey(root, olds, LEGACY_TOKEN, keep=(REMINTED,))


def _legacy_step(root: Path) -> tuple[str, object, str] | None:
    olds = legacy_ids(root)
    if not olds:
        return None
    codes = ", ".join(f"'{o}-' -> '{n}-'" for o, n in mint.LEGACY.items() if any(i.startswith(o + "-") for i in olds))
    twins = sum(len(t) for t in _twins(root, olds).values())
    return (f"ids {codes}: {len(olds)} record(s) re-keyed (the ten characters kept) in the records, every stored "
            "file that names them, the decisions filed under them and the H-table"
            + (f"; {twins} also written under the new id, so the old copy goes" if twins else ""),
            lambda: _rekey_legacy(root), "Re-key " + codes.replace("'", ""))


# ---- ids not minted (a page flow's working ids, `evt-<name>`, `ent-<hash>`, hand-made ones) -------------------------

REMINTED = f"{layout.INTERNAL}/reminted.json"   # {"prefix": tag, "ids": {old id: minted id}}, the shape of a page-flow run's
                                                # `pageflow/minted.json`: an old id is looked up here once it has moved
_SPLIT = re.compile(r"[-_0-9]")                 # an id with none of these is one plain word: too common to follow through files


def _code(schema) -> str | None:
    try:
        return mint.code_for(ingest.SCHEMA_RENAMES.get(str(schema), str(schema)))
    except mint.MintError:
        return None


def _own_key(conf: dict, record: dict, local: str) -> bool:
    """Whether the record's id is a key it carries from another system (schema/keys.of_record: `upstream`, a declared
    property), compared as that namespace compares its keys."""
    props = record.get("properties") if isinstance(record.get("properties"), dict) else {}
    for k in hkeys.of_record(conf, props):
        ns, _, key = k.partition(":")
        if key == hkeys.norm(conf, ns, local):
            return True
    return False


def bespoke_ids(root) -> dict[str, str]:
    """{record id (no collection tag): its schema} for every stored record whose id is not minted (api/mint.LOCAL), or is
    minted under another kind's code (an `ent-` drawn as a Person): page-flow working ids (`person-ann-lee`, `p37-ce2`,
    `p37-t1`, `p37-l1t2`), `evt-<name>`, hand-made ones. Left as they are: a Document or a page of one (its id comes from
    its file), a `stub:` name, an H, an id under a renamed code (`renamed`, the step above), a schema with no code, an
    id that is one plain word, and an id that is the record's own key in another system (`Q42` carrying `upstream:
    wikidata:Q42`: the Wikidata reader writes its records so and merges a later read by that id, and the key is written
    in titles, addresses and logs that are not this record's id)."""
    cols, entries = resources.record_files(root)
    conf = hkeys.load(root)
    out: dict[str, str] = {}
    for f in [*cols, *entries]:
        try:
            recs = ingest.raw_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for r in recs:
            rid = str(r.get("id") or "")
            local, code = rid.rpartition(":")[2], _code(r.get("schema"))
            if (not local or local in out or code in (None, "doc") or "stub:" in rid or hid.is_h(local)
                    or not _SPLIT.search(local) or mint.renamed(local) or _own_key(conf, r, local)):
                continue
            if not mint.LOCAL.match(local) or local[:3] != code:
                out[local] = str(r.get("schema"))
    return out


def reminted(root) -> dict[str, str]:
    """{old id: minted id}: what "Re-mint bespoke ids" moved in this archive, so an old id (a page-flow run's folder names
    them) still finds its record. {} when nothing was."""
    try:
        doc = json.loads((Path(root) / REMINTED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    got = doc.get("ids") if isinstance(doc, dict) else None
    return {str(k): str(v) for k, v in (got or {}).items()}


def _remint(root: Path) -> None:
    found, have = bespoke_ids(root), reminted(root)
    cols, entries = resources.record_files(root)
    taken = set(have.values())
    for f in [*cols, *entries]:
        try:
            taken |= {str(r.get("id") or "").rpartition(":")[2] for r in ingest.raw_records(f.read_text(encoding="utf-8"))}
        except (ValueError, OSError):
            continue
    _, olds = mint.remint([{"id": o, "schema": s} for o, s in sorted(found.items()) if o not in have], taken)
    olds = {**have, **olds}             # an old id written again (a run from before): the id it took then, and so for its references
    _rekey(root, olds, re.compile(r"(?<![A-Za-z0-9_.\-])(?:%s)(?![A-Za-z0-9_]|-[A-Za-z0-9])"
                                  % "|".join(map(re.escape, sorted(olds, key=len, reverse=True)))), keep=(REMINTED,))
    p = root / REMINTED
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"prefix": manifest.read(root).get("prefix"), "ids": dict(sorted(olds.items()))},
                            indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _remint_step(root: Path) -> tuple[str, object, str] | None:
    found = bespoke_ids(root)
    if not found:
        return None
    hs = len(_computed_hs(root, found))
    return (f"ids not minted: {len(found)} record(s) (a page flow's working ids, `evt-<name>`, hand-made ones) get minted "
            "ids, the code of their schema and ten random characters, in the records, every stored file that names them, "
            "the decisions filed under them and the H-table"
            + (f"; {hs} computed H(s) on them published first, so they keep their ids" if hs else "")
            + f"; each old id stays findable in {REMINTED}",
            lambda: _remint(root), "Re-mint bespoke ids")


# ---- bodies the archive keeps data under that only a build computed (format-upgrade S3) -----------------------------

def _stored_computed(root: Path) -> list:
    """[entities.Use]: the archive's stores on an H the last universe build only computed (`entities.unsafe`)."""
    return [u for u, why in entities.unsafe(root) if why == "computed"]


def _publish_stored(root: Path) -> None:
    bodies = sorted({u.body for u in _stored_computed(root)})       # read again here: what the preview counted may have moved
    if bodies:
        ureview.publish(root, bodies, by="upgrade")


def _stored_step(root: Path) -> tuple[str, object, str] | None:
    got = _stored_computed(root)
    if not got:
        return None
    bodies = {u.body for u in got}
    per = {}
    for u in got:
        per[u.store] = per.get(u.store, 0) + 1
    return (f"stored bodies: {len(bodies)} computed H(s) the archive keeps data under "
            f"({', '.join(f'{n} {s}' for s, n in sorted(per.items()))}) are published, so they keep their ids when the "
            "entry gains a key or an earlier record", lambda: _publish_stored(root), "Publish stored bodies")


# ---- format 4: the stored decision keys in three letters (id-prefixes §2b, items 5-14) -------------------------------

_B = "[0-9a-hjkmnp-tv-z]{12}"                                    # an H body (hid.BODY)
_RULES = "|".join(sorted(map(re.escape, suggeststate.CODES), key=len, reverse=True))

# (pattern, its new form): a format-3 archive's stored decision keys, wherever a stored file names them, in order. Each
# pattern's groups are (what comes before the old part, the old part, what comes after it); the new form is a prefix,
# or a map from the old part (a suggestion rule's name -> its code)
SHORT_KEYS = (
    (re.compile(r"(?<![\w-])()(contra-merge-)([0-9a-f]{16})(?![0-9a-f])"), ids.CONTRA + ids.MERGE),
    (re.compile(r"(?<![\w-])()(merge-)([0-9a-f]{16})(?![0-9a-f])"), ids.MERGE),
    (re.compile(rf"(?<![\w-])()(place-H-)({_B}-{_B})(?![0-9a-z])"), bridge.PLACE_H),
    (re.compile(r"(?<![\w-])()(place-)([0-9a-f]{16})(?![0-9a-f])"), ids.PLACE),
    (re.compile(rf"(?<![\w-])()(arch-H-)({_B})(?![0-9a-z])"), archetypes.KEY),
    (re.compile(rf"(?<![\w-])()(arch-)({_B}--)"), decide.ARCH),
    (re.compile(rf"(?<![\w-])()(hide-)({_B}\.)"), vd.HIDE),
    # a suggestion id's rule: `sug-<body>.<id>`, the Links ledger's `<body>|<id>` and a merge's own `merge.<key>` there
    (re.compile(rf"(?<![0-9a-z])(sug-{_B}\.)({_RULES})()(?![\w-])"), suggeststate.CODES),
    (re.compile(rf"(?<![0-9a-z])({_B}\|)({_RULES})()(?![\w-])"), suggeststate.CODES),
    (re.compile(r"(?<![\w.-])()(merge)(\.mrg-[0-9a-f]{16})"), suggeststate.CODES),
)
SHORT_IN = {   # only in one kind of file: Dismiss's notes are kept under suggestion ids; a verdict file's own keys
    "made": ((re.compile(rf"(?m)^(\s+['\"]?)({_RULES})(['\"]?(?:\.|:(?:\s|$)))"), suggeststate.CODES),),
    "verdicts": ((re.compile(r"(?m)^(['\"]?)(stub-)(\S*?)(?=['\"]?:(?:\s|$))"), stubs.KEY),
                 (re.compile(r"(?m)^(['\"]?)(date-)(\S*?)(?=['\"]?:(?:\s|$))"), vd.DATE),
                 (re.compile(r"(?m)^(#\s+)(merge-…/place-…)(:)"), f"{ids.MERGE}…/{ids.PLACE}…"),     # the header init
                 (re.compile(r"(?m)^(#\s+)(stub-)(<name>:)"), stubs.KEY)),                          # wrote, as it says now
}
UPGRADED = f"{layout.INTERNAL}/upgraded.json"    # {format: what the move to it did}


def _short_text(text: str, rules, keys: dict) -> str:
    """`text` with every old decision key `rules` find in its short form; each one moved is added to `keys` {old: new}."""
    for pat, new in rules:
        def sub(m, new=new):
            lead, old, rest = m.groups()
            got = lead + (new[old] if isinstance(new, dict) else new) + rest
            if not lead.startswith("#"):                   # a comment is rewritten, not counted
                keys[m.group(0)] = got
            return got
        text = pat.sub(sub, text)
    return text


def short_keys(root) -> tuple[dict[Path, bytes], dict[str, str]]:
    """({stored file: its bytes with the short keys}, {old key: new key}) for the files that change; writes nothing."""
    root = Path(root)
    verdicts = {f.relative_to(root).as_posix() for f in [*vd.files(root), root / layout.UNIVERSE_VERDICTS] if f.is_file()}
    out, keys = {}, {}
    for f in _stored_files(root):
        rel = f.relative_to(root).as_posix()
        if rel in (REMINTED, UPGRADED):
            continue
        try:
            text = f.read_bytes().decode("utf-8")          # bytes, so a file's own line endings (CRLF) stay
        except (UnicodeDecodeError, OSError):
            continue
        rules = SHORT_KEYS + (SHORT_IN["made"] if rel == suggeststate.MADE else ()) \
            + (SHORT_IN["verdicts"] if rel in verdicts else ())
        new = _short_text(text, rules, keys)
        if new != text:
            out[f] = new.encode("utf-8")
    return out, keys


def upgraded(root) -> dict:
    """{format: what the move to it did} (`.hydra/upgraded.json`); {} when nothing was recorded."""
    try:
        doc = json.loads((Path(root) / UPGRADED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _record(root: Path, fmt: int, done: dict) -> None:
    doc = upgraded(root)
    doc[str(fmt)] = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **done}
    p = root / UPGRADED
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def _format4(root: Path, done: dict) -> list[tuple[str, object]]:
    """The steps from format 3 to 4, each filling `done` (what `.hydra/upgraded.json` records) when it runs."""
    steps = []
    files, keys = short_keys(root)
    if files:
        def rekey():
            got, moved = short_keys(root)              # read again: an earlier step may have written one of them
            for f, data in got.items():
                f.write_bytes(data)
            done["keys"] = dict(sorted(moved.items()))
            done["files"] = sorted(f.relative_to(root).as_posix() for f in got)
        steps.append((f"decision keys: {len(keys)} stored key(s) in {len(files)} file(s) take their three-letter form "
                      f"(merge- -> {ids.MERGE}, place- -> {ids.PLACE}, stub- -> {stubs.KEY}, date- -> {vd.DATE}, "
                      f"arch-H- -> {archetypes.KEY}, hide- -> {vd.HIDE}, a suggestion's rule -> its code...)", rekey))
    pics = migrate.pending(root)
    if pics:
        def pictures():
            got = migrate.migrate_media(root)
            done["media"] = {"moved": got["moved"], "rewrote": got["rewrote"], "paths": got["paths"]}
        steps.append((f"media: {len(pics)} picture(s) under {layout.RESOURCES_DIR}/ go into the media store "
                      f"({layout.MEDIA_DIR}/<sha256>.<ext>), and the rules that name them point there", pictures))
    if layer.is_universe(root) and table.load(root):
        def seed():
            done["logged"] = table.seed(root)
        steps.append((f"{layout.CHANGES}: the H change log, one `seeded` row per H-table row "
                      f"({len(table.load(root))})", seed))
    return steps


def _in_format(root: Path) -> list[tuple[str, object, str]]:
    """[(what, apply, commit title)]: the in-format changes, each with the words of its commit."""
    out: list[tuple[str, object, str]] = []
    found = _old_schema_files(root)
    if found:
        olds = sorted({o for s in found.values() for o in s})
        what = ", ".join(f"'{o}' -> '{ingest.SCHEMA_RENAMES[o]}'" for o in olds)
        out.append((f"schema {what} in {len(found)} file(s) of collections/ and the source entries",
                    lambda: _rename_schemas(root), "Rename old schema names"))
    codes = wdlayer.legacy(root)
    if codes:
        out.append((f"{wdlayer.LEGACY}: {len(codes)} Wikidata code(s) ({', '.join(f'{k} {v}' for k, v in codes.items())}) "
                    f"move to {layout.WIKIDATA_LAYER}/properties.yaml, the archive's own Wikidata layer; "
                    "where they are read again", lambda: wdlayer.move_legacy(root), "Move Wikidata codes to the layer"))
    for step in (_stored_step(root), _legacy_step(root), _remint_step(root)):    # published first: a re-key moves anchors
        if step:
            out.append(step)
    return out


def in_format_steps(root) -> list[tuple[str, object]]:
    """The changes that keep an archive's format: what is still written under an old name or in an old place. [] when
    there are none."""
    return [(what, apply) for what, apply, _ in _in_format(Path(root))]


def plan(root, done: dict | None = None) -> list[tuple[str, object]]:
    """The move of an older archive to this format, in order: format 2's steps, format 4's (`done` gathers what they
    did, for `.hydra/upgraded.json`), the in-format fixes (judged again once the steps before them are made: the short
    keys can reveal a store on a computed H), then the new number."""
    root = Path(root)
    done = {} if done is None else done
    steps: list[tuple[str, object]] = []
    if not vcsread.is_repo(root):                      # first, so the commit after the steps shows what they changed
        steps.append(("the archive becomes a git repository (.git, .gitignore, .gitattributes)", lambda: vcs.init(root)))
    steps += _git_rules(root)
    steps += _old_store(root, first=not vcsread.is_repo(root))
    if (root / layout.OLD_COLLECTIONS_MANIFEST).is_file():
        n = len(_manifest_prefixes(root))
        steps.append((f"{layout.OLD_COLLECTIONS_MANIFEST}: {n} prefix(es) move to hydra.yaml collections.<name>.prefix; "
                      "the file is deleted", lambda: _move_prefixes(root)))
    if (root / layout.INTERNAL / "wiki.yaml").is_file():
        steps.append((f"{layout.INTERNAL}/wiki.yaml (read by nothing): its settings join wiki.yaml; the file is deleted",
                      lambda: _stray_wiki(root)))
    if (root / "session").is_dir():
        imgs = sum(1 for p in (root / "session").rglob("*") if p.suffix.lower() in IMAGES)
        steps.append(("session/ is removed" + (f"; {imgs} image(s) move to {layout.RESOURCES_DIR}/media/" if imgs else ""),
                      lambda: _session(root)))
    if (root / "universe" / "review" / "archetypes.yaml").is_file():
        steps.append((f"universe/review/archetypes.yaml becomes {archetypes.KEY}<body> lines in universe/review/verdicts.yaml",
                      lambda: _archetypes(root)))
    if _has_old_badge(root):
        steps.append((f"{layout.HINTS}: `badge:` is written `badges: [..]`", lambda: _hints(root)))
    steps += _format4(root, done)
    fixes = _in_format(root)
    steps.append(("in-format fixes, judged once the steps above are made" + (": " if fixes else " (none found now)")
                  + "; ".join(w for w, _, _ in fixes), lambda: [r for _, a, _ in _in_format(root) for r in _list(a())]))
    steps.append((f"hydra.yaml: format {manifest.read(root).get('format', '(none)')} -> {layout.FORMAT_VERSION}",
                  lambda: manifest.set_top(manifest.path(root), "format", layout.FORMAT_VERSION)))
    return steps


def _list(r) -> list:
    return r if isinstance(r, list) else []


def _git_rules(root: Path) -> list[tuple[str, object]]:
    """An existing repository whose `.gitignore` / `.gitattributes` are older than today's: brought up to date, index too."""
    if not vcsread.is_repo(root) or vcs.rules_current(root):
        return []
    return [("git's rules are brought up to date (.gitignore, .gitattributes: media through Git LFS, the merge rules, "
             "derived files untracked)", lambda: vcs.refresh(root))]


def _old_store(root: Path, first: bool = False) -> list[tuple[str, object]]:
    """The old snapshot store's removal: its folder and the `history:` key of hydra.yaml. Only once the repository has
    its first commit (`first`: the plan's own step makes it before these run)."""
    if not (first or vcsread.head(root)):
        return []
    out: list[tuple[str, object]] = []
    old = root / layout.HISTORY_DIR
    if old.is_dir():
        out.append((f"{layout.HISTORY_DIR}/ (the old snapshot store) is removed; git holds the history now",
                    lambda: _remove_tree(old)))
    if "history" in manifest.read(root):
        out.append(("hydra.yaml: the `history:` key (the old snapshot store's switch) is removed",
                    lambda: manifest.drop_top(manifest.path(root), "history")))
    return out


def _remove_tree(d: Path) -> None:
    def clear(fn, p, *_):
        os.chmod(p, stat.S_IWRITE)
        fn(p)
    shutil.rmtree(d, onexc=clear)


def _writer(root: Path) -> str | None:
    """Another process writing this archive now, in words, or None."""
    if writelock.held(root) or not (w := writelock.status(root)):
        return None
    return f"{w.get('holder') or 'another process'} is writing this archive (since {w.get('since') or '?'})"


def _unsaved(root: Path) -> bool:
    """Changes not committed: the upgrade commits them first, so its own commit holds only what it changed."""
    return bool(vcsread.is_repo(root) and vcsread.head(root) and vcsread.dirty(root))


def refusal(root) -> str | None:
    """Why `run` will not change this archive now, or None."""
    return _writer(Path(root))


def _build_behind(root: Path) -> bool:
    """The in-format steps judge by the last build (its computed Hs, the stores on them, its review rows): one older
    than the archive's files (an edit since) would have them judge another archive, so it is built
    again first (derived files only). Not while another process writes (the run is refused then). -> whether it built."""
    if freshness.up_to_date(root) or refusal(root):
        return False
    try:
        with writelock.hold(root, "upgrade", wait=0):
            build.build_archive(root)
    except build.NothingToBuild:
        return False
    return True


def _rebuild(root: Path) -> bool:
    """The archive built again, and its universe: every derived file from the moved files. -> whether it built."""
    try:
        build.build_archive(root)
    except build.NothingToBuild:
        return False
    if layer.is_universe(root):
        ubuild.build(root)
    return True


def run(root, confirm: bool, say=print) -> int:
    root = Path(root)
    got = resources.archive_format(root)
    current = got is not None and got >= layout.FORMAT_VERSION
    titles, done = "", {}
    if current:
        built = _build_behind(root)
        fixes = _in_format(root)
        rules, old = _git_rules(root), _old_store(root)
        steps = [(w, a) for w, a, _ in fixes] + rules + old
        titles = "; ".join([t for _, _, t in fixes] + (["Git rules brought up to date"] if rules else [])
                           + (["Remove the old snapshot store"] if old else []))
        if not steps:
            say(f"{root} is already format {got}; nothing to do")
            return 0
        say(f"Updating {root} (format {got}, which stays):")
        if built:
            say("  (the last build was older than the archive's files: built again first, so the steps judge by it)")
    else:
        steps = plan(root, done)
        say(f"Upgrading {root} from format {got if got is not None else '(unstamped)'} to {layout.FORMAT_VERSION}:")
    if _unsaved(root):
        say("  - the edits not yet committed are committed first (\"Edits before upgrade\")")
    for what, _ in steps:
        say(f"  - {what}")
    if not confirm:
        if why := refusal(root):
            say(f"Not now: {why}. Nothing changed.")
            return 1
        say("Nothing changed. Run again with --confirm to make these changes"
            + ("." if current else ", then build the archive and its universe again."))
        return 0
    left = []
    with writelock.hold(root, "upgrade", wait=0):           # another writer holds the archive: Busy, nothing changed
        if _unsaved(root):                                  # looked at under the lock, so no writer slips in between
            vcs.commit(root, "Edits before upgrade", kind="edits", author="hydra-ctl")
        for _, apply in steps:
            left += _list(apply())
        if not current:
            _record(root, layout.FORMAT_VERSION, done)
        sid = vcs.commit(root, (titles if current else f"Upgrade to format {layout.FORMAT_VERSION}") or "Update", kind="upgrade")
        rebuilt = not current and _rebuild(root)
    say(("Updated" if current else f"Upgraded to format {layout.FORMAT_VERSION}") + (f" (commit {sid[:12]})" if sid else "") + ".")
    if done:
        media_ = done.get("media") or {}
        say(f"  {len(done.get('keys') or {})} key(s) re-keyed in {len(done.get('files') or [])} file(s); "
            f"{media_.get('moved', 0)} picture(s) moved, {len(media_.get('rewrote') or [])} rule file(s) rewritten; "
            f"{done.get('logged', 0)} H(s) seeded in {layout.CHANGES}. Recorded in {UPGRADED}.")
    for f in left:
        say(f"  left in place, hydra does not read it: {f}")
    say("Built again: the archive and its universe." if rebuilt
        else "Build again to refresh what was derived: hydra-ctl build " + str(root))
    return 0
