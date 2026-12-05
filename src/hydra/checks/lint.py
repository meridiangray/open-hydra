"""lint.py — every problem in an archive, as one list of issues.

An issue is `{level, code, file, where, message}`:

    error    the entry was skipped (the build goes on without it)
    warning  probably a mistake
    info     worth knowing; nothing was skipped

`check(root)` finds what the files and the schema alone show (no build needed), among them a file the format does
not name (`archive.unknown-file`), a rule-file key its loader does not read (`rules.unknown-key`) and, by the last
universe build, data kept under a computed or dead H (`stores.computed-body`, `stores.dead-body`: `store_issues`);
`build_issues(...)` adds what only a build can see (orphan verdicts, dead pins,
hint rules that match nothing, literal and duplicate ids). Only a file that is
not valid YAML or JSON stops a build; everything else lands here."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from hydra.schema import dates, loader as schema
from hydra.archive import archivespec, layout, vcs, resources, rulekeys, yamlcache, collmeta, manifest as manifest_mod
from hydra.agents import launchers
from hydra.enrich import castrules, suggeststate
from hydra.geo import atlasstyle, conf as geo_conf
from hydra.clusters import layer as clusters_layer
from hydra.rarity import layer as rarity_layer
from hydra.records import entities, scope, stubs
from hydra.schema import keys as keys_mod, kinship, standards, vocab
from hydra.shape import archetypes, domains
from hydra.sources import kinds as source_kinds
from hydra.identity import classify
from hydra.identity.types import norm_text
from hydra.records.ingest import resolve_prefixes, SCHEMA_RENAMES, parse_records, raw_records
from hydra.review import verdicts as vd
from hydra.shape import rules
from hydra.structure import fold as fold_mod
from hydra.universe import bridge, table

LEVELS = ("error", "warning", "info")


def issue(level: str, code: str, file: str, where: str, message: str) -> dict:
    return {"level": level, "code": code, "file": file, "where": where, "message": message}


# ---- shapes ------------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Names = list[str] | str | None


class PositionModel(_Strict):
    below: Names = None
    above: Names = None
    titles: Names = None
    outside: bool | None = None


class SetModel(_Strict):
    position: str | None = None
    badges: Names = None
    thumb: str | None = None
    portrait: str | None = None
    logo: str | None = None


class HintRule(_Strict):
    match: dict[str, Any] | None = None
    set: SetModel | None = None


class HintsFile(_Strict):
    hints: list[HintRule] = []


class DirectionFile(_Strict):
    above: list[str] = []
    lateral: list[str] = []
    dual: list[str] = []
    governing: list[str] = []
    edge_positions: dict[str, str] = {}
    exclude: list[str] = []
    ignore: list[str] = []         # `Schema.prop`: entity properties that are deliberately neither


class ParamFile(_Strict):
    schema_name: str | None = Field(default=None, alias="schema")
    match: list[str] | None = None
    distinct: list[str] | None = None
    fold: list[str] | None = None
    same_name: str | None = None


DISPLAY_FIELDS = ("thumb", "portrait", "logo", "badge", "badges", "icon")   # render fields, filled by hints.yaml only

_NOT_POSITIONS = ("positions", "carry", "hints", "model", "subject")


def _shape(model, doc, file: str, code: str, prefix: str = "") -> list[dict]:
    try:
        model.model_validate(doc)
        return []
    except ValidationError as e:
        return [issue("error", code, file, prefix + ".".join(str(x) for x in err["loc"]),
                      err["msg"] + "; ignored") for err in e.errors()]


def _yaml(root: Path, rel: str, out: list) -> Any:
    p = root / rel
    if not yamlcache.is_file(p) or resources.is_off(root, rel):      # switched off: not read
        return None
    try:
        return yamlcache.load(p)
    except yaml.YAMLError as e:
        out.append(issue("error", "file.yaml", rel, "", f"not valid YAML: {e}"))
        return None


# ---- static checks -----------------------------------------------------------


def check(root, direction: dict | None = None) -> list[dict]:
    """Everything the files and the loaded schema show. `schema.load(root)` first."""
    root = Path(root)
    out: list[dict] = []
    fam_doc = _yaml(root, layout.DIRECTION, out)
    direction = direction if direction is not None else fold_mod.load_direction(
        root / layout.DIRECTION if (root / layout.DIRECTION).is_file() else None)
    generic = _yaml(root, layout.DEFAULT_POSITIONS, out)
    declared = _yaml(root, layout.POSITIONS, out)
    out += _positions(generic, declared)
    out += _hints(root, _yaml(root, layout.HINTS, out), generic, declared, direction)
    out += _direction(fam_doc, direction)
    out += _params(root)
    out += _verdict_values(root)
    out += _collections(root)
    out += _old_layout(root)
    out += _archive_manifest(_yaml(root, layout.MANIFEST, out), root)
    out += _rules_files(root)
    out += _rule_keys(root)
    out += _unknown_files(root)
    out += store_issues(root)
    out += _unlogged(root)
    return out


def _unlogged(root: Path) -> list[dict]:
    """An H-table row the change log does not explain (universe/table.unexplained): edited by hand, or written by a
    writer that does not log."""
    return [issue("warning", "universe.unlogged", layout.CANON, f"H-{b}",
                  f"H-{b} changed outside the log ({layout.CHANGES}): its last row there is not its row in the H-table")
            for b in table.unexplained(root)] if (root / layout.CANON).is_file() else []


# The rule files whose loaders name the keys they read (archive/rulekeys.py), with each loader's READS. hints.yaml and
# positions.yaml are held to HintsFile and PositionModel above (their keys are declared in shape/rules.py POSITION_DESC / HINT_DESC);
# badges.yaml's loader refuses a key it does not know (wiki/look/badges.py DESC: the wiki layer, above this one). rarity.yaml and
# atlas-style.yaml take their READS from the descriptions beside their loaders (rarity/layer.py, geo/atlasstyle.py).
# capacity.yaml and groups.yaml are read by the wiki (wiki/model.py), above this layer; wikidata.yaml's loader
# (wikidata/mapping.py) must stay out of the build's imports (test_freshness_code): none of the three is listed.
RULE_KEYS = ((layout.KEYS, keys_mod.READS), (layout.KINSHIP, kinship.READS), (layout.STANDARDS, standards.READS),
             (layout.VOCABULARIES, vocab.READS), (layout.SCOPE, scope.READS),
             (layout.GEO, geo_conf.READS), (archetypes.OWN, archetypes.READS), (domains.OWN, domains.READS),
             (launchers.OWN, launchers.READS), (castrules.CASTS, castrules.CAST_READS),
             (castrules.ENRICHERS, castrules.ENRICHER_READS), (source_kinds.OWN, source_kinds.READS),
             (layout.RARITY, rarity_layer.READS), (layout.CLUSTERS, clusters_layer.READS), (layout.ATLAS_STYLE, atlasstyle.READS))


def _rule_keys(root: Path) -> list[dict]:
    """`rules.unknown-key`: a key of a rule file its loader never reads. A file that does not parse is reported by
    the reader that loads it, not again here."""
    out = []
    for rel, reads in RULE_KEYS:
        p = root / rel
        if not yamlcache.is_file(p) or resources.is_off(root, rel):
            continue
        try:
            doc = yamlcache.load(p)
        except yaml.YAMLError:
            continue
        for where, key, known in rulekeys.unread(doc, reads):
            out.append(issue("warning", "rules.unknown-key", rel, where,
                             f"'{key}' is not read here; ignored (read: {', '.join(known)})"))
    return out


def _unknown_files(root: Path) -> list[dict]:
    """`archive.unknown-file`: a file the format (archive/files.yaml) does not name. hydra never reads it; it may be a
    leftover, or a feature that shipped without its line in the spec. Folders the spec names whole are not walked."""
    whole = tuple(f["path"][:-2] for f in archivespec.catalogue()
                  if f["path"].endswith("/**") and "*" not in f["path"][:-3])
    out = []
    for dirpath, dirs, names in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__") and f"{rel_dir}{d}/" not in whole)
        for n in sorted(names):
            rel = rel_dir + n
            if not n.endswith((".bak", ".part")) and rel not in vcs.ROOT_FILES and archivespec.lookup(rel) is None:
                out.append(issue("warning", "archive.unknown-file", rel, "",
                                 "not a file of the archive format (archive/files.yaml names no such file); hydra does not read it"))
    return out


RULE_FILES = (layout.KEYS, layout.KINSHIP, layout.SCOPE, layout.STANDARDS, layout.VOCABULARIES,
              layout.WIKIDATA, layout.CAPACITY, layout.GROUPS, "wiki.yaml",
              layout.UNIVERSE_WIKI, layout.UNIVERSE_VERDICTS)
WIKI_FILES = ("wiki.yaml", layout.UNIVERSE_WIKI)       # checked against archive/wiki.schema.yaml


def _rules_files(root: Path) -> list[dict]:
    """The rules and config YAMLs beyond the ones `check` reads closely: each must parse
    and be a mapping (a string or a list in one silently does nothing); a wiki.yaml is also
    held to the spec (`archive/wiki.schema.yaml`): a key it does not name is ignored."""
    out = []
    for rel in RULE_FILES:
        doc = _yaml(root, rel, out)
        if doc is not None and not isinstance(doc, dict):
            out.append(issue("error", "rules.shape", rel, "", "must be a mapping; ignored"))
        elif doc and rel in WIKI_FILES:
            out += _wiki_conf(doc, rel)
    return out


def _says(p: archivespec.Problem) -> str:
    """One problem as a sentence: the value, when it is short, then what is wrong with it."""
    v = p.value
    shown = f"'{v}' " if isinstance(v, (str, int, float)) and not isinstance(v, bool) and len(str(v)) < 60 \
        and p.keyword in ("enum", "pattern", "minimum", "maximum", "const", "minLength") else ""
    return shown + p.message


def _wiki_conf(doc: dict, rel: str) -> list[dict]:
    """wiki.yaml against the spec: `wiki.unknown-key` for a key the format does not name, `wiki.bad-value` for a
    value of the wrong shape. Neither stops the wiki; hydra ignores what it does not read."""
    out = []
    settings = ", ".join(archivespec.properties("wiki"))
    for p in archivespec.validate(doc, "wiki"):
        where = archivespec.where(p.path)
        if p.keyword == "additionalProperties" and len(p.path) == 1:
            out.append(issue("warning", "wiki.unknown-key", rel, where, f"'{p.value}' is not a wiki setting; ignored (settings: {settings})"))
        else:
            out.append(issue("warning", "wiki.bad-value", rel, where, f"{_says(p)}; ignored"))
    return out


# What a failed `hydra.yaml` value says, by the key it sits under: the code, and what hydra does instead.
_MANIFEST_CODES = {"format": ("archive.bad-format", f"this hydra writes {layout.FORMAT_VERSION}"),
                   "search": ("archive.bad-search", "searches use all"),
                   "same_name": ("archive.bad-same-name", "review is used"),
                   "prefix": ("archive.bad-prefix", "collections use their own names"),
                   resources.OFF_KEY: ("archive.bad-default", "ignored"),
                   "subject": ("archive.bad-subject", "ignored"),
                   "collections": ("archive.bad-collections", "ignored"),
                   "collection_groups": ("archive.bad-groups", "ignored")}


def _archive_manifest(doc, root=None) -> list[dict]:
    """hydra.yaml against the spec (`archive/hydra.schema.yaml`): its keys and the values a command reads. A value
    that is not understood would be ignored without a word, so it is reported."""
    rel = layout.MANIFEST
    if doc is None:
        return []
    if not isinstance(doc, dict):
        return [issue("error", "archive.shape", rel, "", "must be a mapping of settings")]
    out = []
    problems = archivespec.validate(doc, "hydra")
    for p in problems:
        top = p.path[0] if p.path else ""
        if p.keyword == "additionalProperties" and len(p.path) == 1:
            out.append(issue("warning", "archive.unknown-key", rel, str(p.value), f"'{p.value}' is not a setting; ignored "
                             f"(settings: {', '.join(archivespec.properties('hydra'))})"))
            continue
        code, tail = _MANIFEST_CODES.get(top, ("archive.bad-value", "ignored"))
        where = resources.OFF_KEY if top == resources.OFF_KEY else archivespec.where(p.path)
        out.append(issue("warning", code, rel, where, f"{_says(p)}; {tail}"))
    if isinstance(doc.get("format"), int) and not isinstance(doc["format"], bool) and doc["format"] < layout.FORMAT_VERSION:
        out.append(issue("warning", "archive.old-format", rel, "format",
                         f"format {doc['format']}: this hydra opens it read-only; `hydra-ctl upgrade` moves it to "
                         f"format {layout.FORMAT_VERSION}"))
    stamped = doc.get("ftm")
    if root and isinstance(stamped, str) and (real := schema.ftm_hash(root)) and real != stamped:
        out.append(issue("warning", "archive.ftm-changed", rel, "ftm",
                         f"the FtM types in {layout.FTM_DIR} are not the ones this archive was stamped with "
                         f"({stamped[:12]}, now {real[:12]}); restore them, or stamp the new hash"))
    colls = doc.get("collections")
    if isinstance(colls, dict):
        ok_focus = None
        for n, entry in colls.items():
            views = entry.get("views") if isinstance(entry, dict) else None
            if not isinstance(views, dict):
                continue
            for v, raw in views.items():
                if any(p.path[:4] == ("collections", n, "views", v) for p in problems):
                    continue                                       # a malformed view is reported above
                for s in collmeta.specs(raw):
                    f = s.get("focus")
                    if f is not None:
                        ok_focus = ok_focus or (collmeta.focus_checker(root) if root else (lambda _f: True))
                        if not ok_focus(f):
                            out.append(issue("warning", "archive.bad-collections", rel, f"collections.{n}.views",
                                             f"{v}: focus {f!r} names no entity"))
    groups = doc.get("collection_groups")
    if isinstance(groups, dict):
        known = set(colls) if isinstance(colls, dict) else set()
        files = resources.record_files(root)[0] if root else []
        have = known | {f.stem for f in files}
        for g, spec in groups.items():
            if isinstance(spec, dict) and isinstance(spec.get("collections"), list):
                for k in spec["collections"]:
                    if isinstance(k, str) and k not in have:
                        out.append(issue("warning", "archive.bad-groups", rel, f"collection_groups.{g}", f"no collection '{k}'"))
    return out


# the folders an archive kept at its top level before they moved into .hydra/
OLD_LAYOUT = ("rules", "schema", "sources", "resources", "parsed")


def _old_layout(root: Path) -> list[dict]:
    """A folder the old layout kept beside collections/ is never read: its rules,
    decisions or media would be lost without a word. Rules are an error."""
    return [issue("error" if name == "rules" else "warning", "layout.old-folder", f"{name}/", "",
                  f"not read: hydra reads {layout.INTERNAL}/{name}/" +
                  ("; the last build is rebuilt there, so this one can be deleted" if name == "parsed"
                   else "; move what you need there"))
            for name in OLD_LAYOUT if (root / name).is_dir()]


def _positions(generic, declared) -> list[dict]:
    out = []
    for rel, doc in ((layout.DEFAULT_POSITIONS, generic), (layout.POSITIONS, declared)):
        if doc is None:
            continue
        if not isinstance(doc, dict):
            out.append(issue("error", "positions.shape", rel, "", "must be a mapping; ignored"))
            continue
        for name, d in rules._positions_of(doc).items():
            if d is not None:
                out += _shape(PositionModel, d, rel, "positions.shape", f"{name}.")
            if isinstance(d, dict) and d.get("outside") and (d.get("below") or d.get("above")):
                out.append(issue("warning", "positions.outside-with-relations", rel, name,
                                 "`outside: true` never takes part in placement; its below/above do nothing"))
    titles: dict[str, list[str]] = {}
    compiled = rules.compile_rules(generic if isinstance(generic, dict) else None,
                                   declared if isinstance(declared, dict) else None)["positions"]
    for name, d in compiled.items():
        for t in [name] + list(d.get("titles") or []):
            owners = titles.setdefault(norm_text(t), [])
            if name not in owners:
                owners.append(name)
    for t, owners in sorted(titles.items()):
        if t and len(owners) > 1:
            out.append(issue("warning", "positions.title-twice", layout.POSITIONS, t,
                             f"title '{t}' maps to {owners}; the first, {owners[0]}, wins"))
    return out


def _prop_names() -> set[str]:
    return {p for s in schema.SCHEMA for p in schema.resolve(s)["props"]}


def _hints(root: Path, doc, generic, declared, direction) -> list[dict]:
    rel = layout.HINTS
    if doc is None:
        return []
    if not isinstance(doc, dict):
        return [issue("error", "hints.shape", rel, "", "must be a mapping with a `hints:` list; ignored")]
    out = [issue("error", "hints.id-keyed", rel, k, "id-keyed entries are no longer read; write a "
                 "`match:` rule") for k in doc if k != "hints"]
    out += _shape(HintsFile, {"hints": doc.get("hints") or []}, rel, "hints.shape")
    positions = rules.compile_rules(generic if isinstance(generic, dict) else None,
                                    declared if isinstance(declared, dict) else None,
                                    direction=direction)["positions"]
    props = _prop_names()
    for i, h in enumerate(doc.get("hints") or []):
        if not isinstance(h, dict):
            continue
        where = f"hints[{i}]"
        when = rules.rule_when(h)
        if not when or not rules.rule_set(h):
            out.append(issue("error", "hints.incomplete", rel, where,
                             "needs `match:` and `set:` (position, badges, thumb, portrait or logo); skipped"))
            continue
        for p in rules.bad_patterns(when):
            out.append(issue("error", "hints.bad-regex", rel, where,
                             f"'{p}' is not a valid regular expression; rule skipped"))
        for k, v in _match_terms(h.get("match") or {}):
            if k == "schema" and v not in schema.SCHEMA:
                out.append(issue("warning", "hints.unknown-schema", rel, where, f"no schema '{v}'"))
            elif k == "position" and v not in positions:
                out.append(issue("warning", "hints.unknown-position", rel, where, f"no position '{v}'"))
            elif k == "linked_by" and v not in schema.SCHEMA:
                out.append(issue("warning", "hints.unknown-schema", rel, where, f"no schema '{v}'"))
            elif k == "titled":
                if not (isinstance(v, (str, list)) or (isinstance(v, dict) and "contains" in v)):
                    out.append(issue("error", "hints.bad-titled", rel, where,
                                     "`titled:` takes a title, a list of titles or {contains: pattern}"))
            elif k not in ("schema", "position", "linked_by", "any", "record"):
                for name in str(k).split("|"):
                    if name.strip() not in props:
                        out.append(issue("warning", "hints.unknown-property", rel, where,
                                         f"no schema has a property '{name.strip()}'"))
        eff = rules.rule_set(h)
        if eff.get("position") and rules.uses_titled(when):
            out.append(issue("error", "hints.titled-position", rel, where,
                             "a `titled:` rule is display only and never sets a position; position ignored"))
        base = (root / layout.RESOURCES_DIR).resolve()
        for k in rules.IMAGES:
            path = eff.get(k)
            if not path or "://" in str(path):
                continue
            f = (base / str(path)).resolve()
            if not f.is_relative_to(base):
                out.append(issue("error", "hints.media-outside", rel, where,
                                 f"{k} '{path}' points outside {layout.RESOURCES_DIR}; not shown"))
            elif not f.is_file():
                out.append(issue("info", "hints.missing-media", rel, where,
                                 f"{layout.RESOURCES_DIR}/{path} does not exist"))
    return out


def _match_terms(match: dict):
    for k, v in (match or {}).items():
        if k == "any":
            for m in v if isinstance(v, list) else []:
                yield from _match_terms(m)
        else:
            yield k, v


def _direction(doc, direction: dict) -> list[dict]:
    rel = layout.DIRECTION
    if doc is None:
        return []
    out = _shape(DirectionFile, doc, rel, "direction.shape") if isinstance(doc, dict) else \
        [issue("error", "direction.shape", rel, "", "must be a mapping")]
    props = _prop_names()
    for name in direction.get("above") or []:
        if name not in props:
            out.append(issue("warning", "direction.unknown-property", rel, f"above.{name}",
                             f"no schema has a property '{name}'"))
    for key in ("lateral", "dual", "governing", "exclude"):
        for s in direction.get(key) or []:
            if s not in schema.SCHEMA:
                out.append(issue("warning", "direction.unknown-schema", rel, f"{key}.{s}", f"no schema '{s}'"))
    for s in direction.get("edge_positions") or {}:
        if s not in schema.SCHEMA:
            out.append(issue("warning", "direction.unknown-schema", rel, f"edge_positions.{s}", f"no schema '{s}'"))
    excl = direction.get("exclude") or []
    for s in excl:
        cover = [x for x in excl if x != s and s in schema.SCHEMA and schema.is_a(s, x)]
        if cover:
            out.append(issue("info", "direction.redundant-exclude", rel, f"exclude.{s}",
                             f"already covered by {cover[0]}"))
    above = set(direction.get("above") or [])
    for s, sc in sorted(schema.SCHEMA.items()):
        e = sc.get("edge")
        if e and not sc.get("abstract") and e["source"] in above and e["target"] in above:
            out.append(issue("info", "direction.both-ends-above", rel, s,
                             f"both ends ({e['source']}, {e['target']}) are in `above`; the target, "
                             f"{e['target']}, is the parent"))
    ignore = set((doc or {}).get("ignore") or []) if isinstance(doc, dict) else set()
    lateral = set(direction.get("lateral") or [])
    for s, sc in sorted(schema.SCHEMA.items()):
        if sc.get("abstract") or sc.get("edge") or s in lateral or schema.is_a(s, "Similar") \
                or any(schema.is_a(s, x) for x in excl):
            continue
        for p in sc.get("properties") or {}:
            pd = schema.resolve(s)["props"][p]
            if pd.get("type") != "entity" or pd.get("hidden") or p in above or f"{s}.{p}" in ignore:
                continue
            out.append(issue("info", "direction.unclassified", rel, f"{s}.{p}",
                             "an entity property that is neither a parent link nor in `ignore:`"))
    return out


def _params(root: Path) -> list[dict]:
    d = root / layout.PARAMS_DIR
    if not d.is_dir():
        return []
    out = []
    for fp in sorted(d.glob("*.param.yaml")):
        rel = f"{layout.PARAMS_DIR}/{fp.name}"
        doc = _yaml(root, rel, out)
        if isinstance(doc, dict):
            out += _shape(ParamFile, doc, rel, "params.shape")
    for msg in classify.param_issues(d, schema.SCHEMA):
        name = msg.split(" ", 2)[1]
        out.append(issue("error" if "skipped" in msg else "warning", "params.reference",
                         f"{layout.PARAMS_DIR}/{name}", "", msg.split(": ", 1)[1]))
    return out


def _verdict_values(root: Path) -> list[dict]:
    out = []
    for f in vd.files(root):
        rel = f.relative_to(root).as_posix()
        doc = _yaml(root, rel, out)
        if doc is None:
            continue
        if not isinstance(doc, dict):
            out.append(issue("error", "verdicts.shape", rel, "", "must be a mapping; ignored"))
            continue
        for k, v in doc.items():
            if not vd.valid(k, v):
                out.append(issue("error", "verdicts.bad-value", rel, str(k),
                                 f"{v!r} is not a decision this key takes; ignored"))
    return out


def _collections(root: Path) -> list[dict]:
    out = []
    manifest = manifest_mod.prefix_conf(root)
    names = []
    for f in resources.record_files(root)[0]:
        names.append(f.stem)
        rel = f"{layout.COLLECTIONS_DIR}/{f.name}"
        try:
            recs = parse_records(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            out.append(issue("error", "file.json", rel, "", f"not valid JSON: {e}"))
            continue
        old = sorted({str(r.get("schema")) for r in raw_records(f.read_text(encoding="utf-8"))} & set(SCHEMA_RENAMES))
        for o in old:
            out.append(issue("info", "records.old-schema", rel, o,
                             f"records still say schema '{o}', now '{SCHEMA_RENAMES[o]}' (read as the new name); "
                             "run `hydra-ctl upgrade` to rewrite them"))
        for r in recs:
            s = r.get("schema")
            if s not in schema.SCHEMA:
                out.append(issue("warning", "records.unknown-schema", rel, r["id"],
                                 f"no schema '{s}'; kept as a plain node"))
                continue
            props = schema.resolve(s)["props"]
            for p, vals in (r.get("properties") or {}).items():
                pd = props.get(p)
                if pd is None and p in DISPLAY_FIELDS:
                    out.append(issue("warning", "records.display-field", rel, f"{r['id']}.{p}",
                                     f"'{p}' is not read from records: images and badges are linked to "
                                     f"entities by rules in {layout.HINTS}, from the entity's own fields"))
                elif pd is None:
                    out.append(issue("info", "records.unknown-property", rel, f"{r['id']}.{p}",
                                     f"{s} has no property '{p}'; carried along, not used"))
                elif pd.get("type") == "date":
                    for v in vals:
                        if dates.bounds(v) is None:
                            out.append(issue("warning", "records.bad-date", rel, f"{r['id']}.{p}",
                                             f"'{v}' is not a date (YYYY, YYYY-MM or YYYY-MM-DD); "
                                             "treated as undated"))
    declared = (manifest.get("collections") or {}) if isinstance(manifest, dict) else {}
    chosen = resolve_prefixes(names, manifest)
    for c in names:
        t = (declared.get(c) or {}).get("prefix") if isinstance(declared.get(c), dict) else None
        if t and chosen[c] != t:
            out.append(issue("warning", "manifest.bad-prefix", layout.MANIFEST, f"collections.{c}.prefix",
                             f"'{t}' is not a valid prefix; '{chosen[c]}' is used"))
    return out


# ---- stores on a body that may move (records/entities.py; reads the last universe build, never builds) ---------

_DEAD_ELSEWHERE = ("cap-H", "plu-H")          # their dead keys: universe/bridge.dead_keys (verdicts.dead-h)


def store_issues(root) -> list[dict]:
    """A store (records/entities.STORES) keeping data under a body that may move or is gone, by the last universe
    build: `stores.computed-body` (nothing holds the H: a key or an earlier record joining the entry moves it, and the
    data is left behind; `hydra-ctl upgrade` publishes it) and `stores.dead-body` (no H of the last build or the
    H-table is that body, or its H holds no record now)."""
    out = []
    for u, why in entities.unsafe(root):
        if why == "computed":
            out.append(issue("warning", "stores.computed-body", u.file, u.key,
                             f"{u.store} keeps data under H-{u.body}, which the last build only computed; it moves when "
                             "the entry gains a key or an earlier record: `hydra-ctl upgrade` publishes it"))
        elif u.store not in _DEAD_ELSEWHERE:
            out.append(issue("warning", "stores.dead-body", u.file, u.key,
                             f"{u.store} keeps data under H-{u.body}, which no entry of the last build holds"))
    merged = dict(entities.redirected(root))            # read through the merge already; a rekey moves it for good
    kept = [u.body for u in entities.uses(root, (entities.ARCHIVE,)) if u.body in merged] if merged else []
    for old, new in sorted(merged.items()):
        n = kept.count(old)
        if n:
            out.append(issue("info", "stores.merged-body", layout.CANON, f"H-{old}",
                             f"{n} kept item(s) under H-{old}, which is merged into H-{new}; they are read there, and "
                             f"`hydra-ctl universe rekey H-{old} H-{new} --confirm` moves them"))
    return out


# ---- after a build -----------------------------------------------------------


def build_issues(*, compile_issues, verdict_disagreements, verdicts, ledger, nodes, records,
                 report, duplicates, prefix_report, subject_in_hierarchy, record_count, record_guide) -> list[dict]:
    """What only a build shows."""
    out = []
    for msg in compile_issues:
        file = (layout.DEFAULT_POSITIONS if msg.startswith("generic:") else
                layout.POSITIONS if msg.startswith("declared:") else f"{layout.RULES_DIR}/")
        level = "error" if ("ignored" in msg or "no longer read" in msg or "must be a mapping" in msg) else (
            "info" if ("is now" in msg or "belongs in .hydra/rules/hints.yaml" in msg) else "warning")
        out.append(issue(level, "rules.compile", file, "", msg.split(": ", 1)[1]
                         if msg.startswith(("generic:", "declared:")) else msg))
    for msg in verdict_disagreements:
        out.append(issue("warning", "verdicts.disagree", layout.REVIEW_DIR, msg.split(":", 1)[0][8:], msg))
    rows = {e["id"] for e in ledger}
    by_id = {r["id"]: r for r in records}
    for k, v in sorted(verdicts.items()):
        if k.startswith((bridge.CAP_H, bridge.PLACE_H, "geo-H-")):   # decisions by H: universe/bridge.dead_keys and
                                                             # the geo build (geo.dead-primary) check them
            continue
        if k.startswith((suggeststate.KEY, vd.HIDE)):  # kept under an H body, no ledger row: store_issues checks them
            continue
        if k.startswith(stubs.KEY):                   # a graduated name: records/stubs.py
            if v not in schema.SCHEMA:
                out.append(issue("warning", "verdicts.bad-stub", layout.VERDICTS, k, f"no schema '{v}'; ignored"))
            elif "stub:" + k[len(stubs.KEY):] not in by_id:
                out.append(issue("warning", "verdicts.dead-pin", layout.VERDICTS, k,
                                 "no link value names it any more; ignored"))
            continue
        if k.startswith(vd.DATE):                 # a missing date nobody could give: review/missing.py
            if k[len(vd.DATE):].rpartition(".")[0] not in by_id:
                out.append(issue("warning", "verdicts.dead-pin", layout.VERDICTS, k, "no such record; ignored"))
            continue
        if k.startswith(vd.END):                      # an open end's answer: the relationship record it is about
            if k[len(vd.END):] not in by_id:
                out.append(issue("warning", "verdicts.dead-pin", layout.VERDICTS, k, f"no record '{k[len(vd.END):]}'; ignored"))
            continue
        if k.startswith("cap-"):
            rid = k[4:]
            rec = by_id.get(rid)
            if rec is None and rid not in nodes:
                out.append(issue("warning", "verdicts.dead-pin", layout.VERDICTS, k, f"no record '{rid}'"))
            elif v not in ((rec or {}).get("properties") or {}).get("name", []) and \
                    v not in ((nodes.get(rid) or {}).get("props") or {}).get("name", []):
                out.append(issue("warning", "verdicts.dead-pin", layout.VERDICTS, k,
                                 f"'{v}' is not one of this record's names; ignored"))
        elif k.startswith("ref-"):
            if k not in rows:
                out.append(issue("warning", "verdicts.orphan", layout.VERDICTS, k,
                                 "no reference row has this key (its record, property or value changed?)"))
            elif v != vd.NONE and v not in by_id and v not in nodes:
                out.append(issue("warning", "verdicts.dead-pin", layout.VERDICTS, k, f"no record '{v}'"))
        elif k not in rows:
            out.append(issue("warning", "verdicts.orphan", layout.VERDICTS, k,
                             "no ledger row has this key (the records it decided may have changed)"))
    for m in report.get("override_misses") or []:
        where, _, rest = m.partition(" ")
        if "no longer read" in m:
            continue                                      # reported by check() as hints.id-keyed
        if not rest:
            out.append(issue("info", "hints.no-match", layout.HINTS, where, "matches no node"))
    for r in records or []:
        if r.get("_source") and not schema.is_a(r.get("schema") or "Thing", "Document"):
            out.append(issue("warning", "sources.not-a-document", layout.SOURCE_ENTRIES, r["id"],
                             f"{r.get('schema')} in {layout.SOURCE_ENTRIES}: a source is a Document (Article, Page, ...); "
                             "put entities in collections/"))
    for e in report["ties"].get("literal_ids") or []:
        out.append(issue("warning", "records.literal-id", f"{layout.COLLECTIONS_DIR}/", f"{e['record']}.{e['prop']}",
                         f"'{e['value']}' is the id of a record this field cannot point at (wrong type); "
                         "it is resolved as a name instead"))
    for d in duplicates:
        out.append(issue("error", "records.duplicate-id", f"{layout.COLLECTIONS_DIR}/{d['dropped']}", d["id"],
                         f"also in {d['kept']}; the first record is kept, this one dropped"))
    if prefix_report:
        for c in prefix_report["collisions"]:
            out.append(issue("warning", "prefixes.collision", layout.MANIFEST, c["id"],
                             f"collections {c['collections']} share a prefix and this id"))
        for f in prefix_report.get("fallbacks") or []:
            out.append(issue("warning", "prefixes.archive-collision", layout.MANIFEST,
                             f"collections.{f['collection']}",
                             f"{f['collection']} shares {f['shared']} id(s) with a collection already under the "
                             f"archive's prefix; it uses its own prefix, '{f['prefix']}'"))
        for a in prefix_report["ambiguous_pointers"]:
            out.append(issue("warning", "prefixes.ambiguous-pointer", f"{layout.COLLECTIONS_DIR}/", f"{a['record']}.{a['prop']}",
                             f"'{a['value']}' is an id in {a['collections']}; left unprefixed"))
    if subject_in_hierarchy:
        out.append(issue("error", "rules.subject-misplaced", layout.POSITIONS, "subject",
                         "`subject:` belongs in hydra.yaml; ignored here"))
    if record_count > record_guide:
        out.append(issue("warning", "archive.size", f"{layout.COLLECTIONS_DIR}/", "", f"{record_count} records: archives "
                         f"above ~{record_guide:,} build slowly; consider splitting it"))
    return out


def sort(issues: list[dict]) -> list[dict]:
    """Errors first, then by file, code and place; duplicates dropped."""
    seen, out = set(), []
    for i in sorted(issues, key=lambda i: (LEVELS.index(i["level"]), i["file"], i["code"], i["where"],
                                           i["message"])):
        k = tuple(i.values())
        if k not in seen:
            seen.add(k)
            out.append(i)
    return out
