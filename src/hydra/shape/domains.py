"""domains.py — the presets of the views' Filter (Domains block): each a set of Types, Links and Archetypes to keep.

Files, first holding an id wins (see archetypes.py, universe/backdrop.py):

    .hydra/rules/domains.yaml                    the archive's own
    universe/backdrop/domains.yaml               its universe's
    <config folder>/domains.yaml                 this machine's (userdirs.config_dir())
    hydra's .hydra/rules/defaults/domains.yaml   what hydra ships (the format is described there)

    presets(root)               -> {id: {label, icon, types, links, archetypes, match}}
    keeps(preset, chain, fits)  does an entry of a schema with this extends chain, fitting these archetypes, stay
"""
from __future__ import annotations

from pathlib import Path

import yaml

from hydra.machine import userdirs
from hydra.archive import layout, resources, yamlcache
from hydra.shape.archetypes import ID
from hydra.universe import backdrop

OWN = f"{layout.RULES_DIR}/domains.yaml"
SHIPPED = resources.TEMPLATE / layout.RULES_DIR / "defaults" / "domains.yaml"
READS = {"*": ("label", "icon", "types", "links", "archetypes", "match")}    # the keys _check reads (archive/rulekeys.py)


class DomainError(ValueError):
    pass


def files(root) -> list[Path]:
    out = []
    if root:
        out += [Path(root) / OWN, Path(root) / backdrop.BACKDROP / "domains.yaml"]
    out += [userdirs.config_dir() / "domains.yaml", SHIPPED]
    return [f for f in out if f.is_file()]


def _names(say, d: dict, key: str) -> list[str]:
    v = d.get(key) or []
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise say(f"{key}: a list of names")
    return list(v)


def _check(pid, d, where: Path) -> dict:
    say = lambda msg: DomainError(f"{where}: {pid}: {msg}")
    if not ID.fullmatch(str(pid)):
        raise DomainError(f"{where}: a preset id is lowercase letters, digits and -: {pid!r}")
    if not isinstance(d, dict):
        raise say("a mapping of label, icon, types, links, archetypes, match")
    types, links, arch = (_names(say, d, k) for k in ("types", "links", "archetypes"))
    if not (types or links or arch):
        raise say("lists nothing to keep: give types, links or archetypes")
    match = str(d.get("match") or "all")
    if match not in ("all", "any"):
        raise say("match: all or any")
    if match == "any" and types and arch:
        raise say("match: any cannot combine types and archetypes; use all")
    return {"label": str(d.get("label") or pid), "icon": str(d.get("icon") or ""), "types": types,
            "links": links, "archetypes": arch, "match": match}


def presets(root=None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for f in files(root):
        try:
            doc = yamlcache.parse_kept(f.read_text(encoding="utf-8")) or {}      # once per distinct text: every view asks
        except yaml.YAMLError as exc:
            raise DomainError(f"{f}: not valid YAML: {exc}") from None
        if not isinstance(doc, dict):
            raise DomainError(f"{f}: a mapping of preset id to its definition")
        for pid, d in doc.items():
            if pid not in out:
                out[pid] = {**_check(pid, d, f), "from": str(f)}
    return out


def keeps(p: dict, chain, fits) -> bool:
    t = bool(p["types"]) and any(s in chain for s in p["types"])
    a = bool(p["archetypes"]) and any(x in fits for x in p["archetypes"])
    if p["match"] == "any":
        return t or a or not (p["types"] or p["archetypes"])
    return (t or not p["types"]) and (a or not p["archetypes"])
