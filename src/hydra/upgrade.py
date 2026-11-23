"""upgrade.py — move a format-2 archive to format 3, in one previewed step.

    plan(root)            [(what, apply)] the changes format 3 makes to this archive, in order; [] when there are none
    run(root, confirm)    the plan's words; with `confirm`, every change is made and one history step taken

What format 3 changes (hydra-docs/docs/notes/format-3.md):

    collections/manifest.json          prefixes go to `hydra.yaml collections.<name>.prefix`; the file is deleted
                                       (the list of collections is `.hydra/parsed/collections.json`, derived)
    `format`                           stamped in hydra.yaml only (the build no longer writes it elsewhere)
    .hydra/wiki.yaml                   a stray probe: its settings join the root `wiki.yaml`; the file goes
    session/                           removed; an image in it moves to `.hydra/resources/media/`
    universe/review/archetypes.yaml    `arch-H-<body>: {<archetype>: yes|no}` lines of universe/review/verdicts.yaml
    hints `set: {badge: x}`            `set: {badges: [x]}` (one name per display field)
    `"schema": "Siting"`               `"schema": "GeoLink"` in collections/ and the source entries (ingest.SCHEMA_RENAMES);
                                       this one is also run on an archive already at format 3 (an in-format fix: `format`
                                       stays), previewed and written the same way

Nothing is lost: a file hydra cannot place is left where it is and named. `format: 3` is written last, so an
interrupted upgrade runs again."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import yaml

from hydra import layout, manifest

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
    media = root / layout.RESOURCES_DIR / "media"
    d = root / "session"
    for f in sorted(p for p in d.rglob("*") if p.is_file()):
        if f.name == ".gitkeep":
            f.unlink()
        elif f.suffix.lower() in IMAGES:
            media.mkdir(parents=True, exist_ok=True)
            dest = media / f.name
            n = 1
            while dest.exists():
                dest, n = media / f"{f.stem}-{n}{f.suffix}", n + 1
            shutil.move(str(f), str(dest))
        else:
            left.append(f.relative_to(root).as_posix())
    for sub in sorted((x for x in d.rglob("*") if x.is_dir()), key=lambda x: -len(x.parts)):
        if not any(sub.iterdir()):
            sub.rmdir()                                    # a folder emptied above
    if not any(d.iterdir()):
        d.rmdir()
    return left


def _archetypes(root: Path) -> None:
    from hydra.universe import layer
    old = root / "universe" / "review" / "archetypes.yaml"
    doc = yaml.safe_load(old.read_text(encoding="utf-8")) or {}
    for body, by in sorted(doc.items()):
        if isinstance(by, dict):
            layer.set_pin(root, f"arch-H-{body}", {str(a): str(v) for a, v in sorted(by.items()) if v in ("yes", "no")})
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
    from hydra import ingest, resources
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
    from hydra import ingest
    for f in _old_schema_files(root):
        text = f.read_text(encoding="utf-8")
        for old, new in ingest.SCHEMA_RENAMES.items():
            text = re.sub(r'("schema"\s*:\s*)"%s"' % re.escape(old), rf'\1"{new}"', text)
        f.write_text(text, encoding="utf-8", newline="")


def in_format_steps(root) -> list[tuple[str, object]]:
    """The changes that keep an archive's format: what is still written under an old name. [] when there are none."""
    from hydra import ingest
    root = Path(root)
    found = _old_schema_files(root)
    if not found:
        return []
    olds = sorted({o for s in found.values() for o in s})
    what = ", ".join(f"'{o}' -> '{ingest.SCHEMA_RENAMES[o]}'" for o in olds)
    return [(f"schema {what} in {len(found)} file(s) of collections/ and the source entries", lambda: _rename_schemas(root))]


def plan(root) -> list[tuple[str, object]]:
    root = Path(root)
    steps: list[tuple[str, object]] = []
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
        steps.append(("universe/review/archetypes.yaml becomes arch-H-<body> lines in universe/review/verdicts.yaml",
                      lambda: _archetypes(root)))
    if _has_old_badge(root):
        steps.append((f"{layout.HINTS}: `badge:` is written `badges: [..]`", lambda: _hints(root)))
    steps += in_format_steps(root)
    steps.append((f"hydra.yaml: format {manifest.read(root).get('format', '(none)')} -> {layout.FORMAT_VERSION}",
                  lambda: manifest.set_top(manifest.path(root), "format", layout.FORMAT_VERSION)))
    return steps


def run(root, confirm: bool, say=print) -> int:
    from hydra import history, resources
    root = Path(root)
    got = resources.archive_format(root)
    current = got is not None and got >= layout.FORMAT_VERSION
    if current:
        steps = in_format_steps(root)
        if not steps:
            say(f"{root} is already format {got}; nothing to do")
            return 0
        say(f"Updating {root} (format {got}, which stays):")
    else:
        steps = plan(root)
        say(f"Upgrading {root} from format {got if got is not None else '(unstamped)'} to {layout.FORMAT_VERSION}:")
    for what, _ in steps:
        say(f"  - {what}")
    if not confirm:
        say("Nothing changed. Run again with --confirm to make these changes as one history step.")
        return 0
    left = []
    for _, apply in steps:
        r = apply()
        left += r if isinstance(r, list) else []
    sid = history.auto(root, "Rename old schema names" if current else f"Upgrade to format {layout.FORMAT_VERSION}")
    say(("Updated" if current else f"Upgraded to format {layout.FORMAT_VERSION}") + (f" (history step {sid[:12]})" if sid else "") + ".")
    for f in left:
        say(f"  left in place, hydra does not read it: {f}")
    say("Build again to refresh what was derived: hydra-ctl build " + str(root))
    return 0
