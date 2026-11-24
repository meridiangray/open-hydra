"""hints.py — adding a rule to `.hydra/rules/hints.yaml`, and placing the image it names.

Moved down from cli/hints.py so the wiki, the MCP server and the suggestions share it; the `hints` command keeps its
argv parsing and the numbered listing. `flow` (one-line YAML) lives in rules.py, which enrichlog also reads."""
from __future__ import annotations

import filecmp
import re
import shutil
from pathlib import Path

import yaml

from hydra.checks import lint
from hydra.build import run as build
from hydra.schema import loader as schema
from hydra.archive import layout, resources
from hydra.cli import style
from hydra.shape import rules
from hydra.shape.rules import flow
from hydra.structure import fold

FOLDER = {"portrait": "portraits", "thumb": "icons", "logo": "logos"}
IMAGE_TYPES = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif")


def _hits(root: Path) -> dict[int, int] | None:
    """{rule index: nodes it put an image on} from the last build's declared read, or None unbuilt."""
    return rules.image_reach(root)


def place_image(root: Path, image: Path, kind: str) -> str:
    """The image's path inside .hydra/resources/, copying it there if it is not."""
    base = (root / layout.RESOURCES_DIR).resolve()
    src = image.expanduser().resolve()
    if not src.is_file() and not image.is_absolute() and (base / image).is_file():
        src = (base / image).resolve()            # a path inside .hydra/resources/, as the rules write it
    if not src.is_file():
        raise SystemExit(f"hydra: {image} not found (here or in {layout.RESOURCES_DIR}/)")
    if src.suffix.lower() not in IMAGE_TYPES:
        raise SystemExit(f"hydra: {image.name} is not an image ({', '.join(IMAGE_TYPES)})")
    if src.is_relative_to(base):
        return src.relative_to(base).as_posix()
    dest = base / FOLDER[kind] / src.name
    if dest.exists() and not filecmp.cmp(src, dest, shallow=False):
        raise SystemExit(f"hydra: a different {dest.name} is already in {layout.RESOURCES_DIR}/{FOLDER[kind]}/; "
                         "rename your file, or point at the one there")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        shutil.copyfile(src, dest)
    return dest.relative_to(base).as_posix()


def set_rule(root: Path, kind: str, image: Path, match: dict, no_build: bool, say) -> int:
    if not match:
        raise SystemExit("hydra: say which entities: --schema, --position, --titled and/or --name")
    if "titled" in match:
        try:
            re.compile(match["titled"]["contains"])
        except re.error as e:
            raise SystemExit(f"hydra: --titled is not a valid regular expression: {e}")
    hp = root / layout.HINTS
    before = hp.read_text(encoding="utf-8") if hp.is_file() else ""
    old = (yaml.safe_load(before) or {}) if before.strip() else {}
    if not isinstance(old, dict) or not isinstance(old.get("hints") or [], list):
        raise SystemExit(f"hydra: {layout.HINTS} is not a `hints:` list; fix it first (`check` says how)")
    rows = old.get("hints") or []
    path = str(image) if kind == "badge" else place_image(root, image, kind)    # a badge is a token, not a file
    rule = {"match": match, "set": {"badges": [path]} if kind == "badge" else {kind: path}}    # one name per field: badges is a list
    for i, h in enumerate(rows):
        if h == rule:
            say(f"{style.aside('already there')} as hints[{i}]: {flow(match)}   {flow(rule['set'])}")
            return 0
    if not before.strip():
        text = "hints:\n"
    elif "hints" not in old:
        text = before.rstrip("\n") + "\nhints:\n"
    else:
        text = before if before.endswith("\n") else before + "\n"
    text += f"  - match: {flow(match)}\n    set:   {flow(rule['set'])}\n"
    new = yaml.safe_load(text) or {}
    i = len(rows)
    if (new.get("hints") or [])[:-1] != rows or (new.get("hints") or [None])[-1] != rule:
        raise SystemExit(f"hydra: {layout.HINTS} does not end with its `hints:` list, so the rule cannot be "
                         f"added safely; add it under `hints:` by hand:\n  - match: {flow(match)}\n"
                         f"    set:   {flow(rule['set'])}")
    hp.parent.mkdir(parents=True, exist_ok=True)
    hp.write_text(text, encoding="utf-8")
    schema.load(root=root)
    fam = root / layout.DIRECTION
    found = [x for x in lint.check(root, fold.load_direction(fam if fam.is_file() else None))
             if x["file"] == layout.HINTS and x["where"] == f"hints[{i}]" and x["level"] in ("error", "warning")]
    if found:
        hp.write_text(before, encoding="utf-8") if before else hp.unlink()
        raise SystemExit("hydra: not added, " + "; ".join(x["message"] for x in found))
    say(f"{style.verb('Added')} hints[{i}]: {flow(match)}   {style.accent(flow(rule['set']))}")
    if "hints" in resources.defaults_off(root):
        style.warn("hints are switched off in hydra.yaml (`defaults on hints`): the rule is not read")
        return 0
    if not no_build:
        say(build.report(root, build.build_archive(root), verb="Rebuilt"))
        n = (_hits(root) or {}).get(i, 0)
        say(f"  {style.aside('reaches')}   {n} {'node' if n == 1 else 'nodes'}" if n else
            f"  {style.note('matches nobody yet')}: check the spelling, or `node find` the entity")
    return 0

