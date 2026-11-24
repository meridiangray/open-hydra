"""archivespec.py — the archive format's spec, as the JSON Schemas hydra ships (format 3 plan, step 2).

The schemas (draft 2020-12, YAML) live in `hydra/template/.hydra/schema/archive/`, a vendored copy that
open-hydra-schema publishes as `archive/`; hydra reads this copy, so it works offline. `files.yaml` names
every file of an archive and the schema that checks it.

    spec_dir()                  the folder the schemas are read from
    schema(name)                one schema as a dict (`hydra`, `wiki`, `hydra.schema.yaml`...)
    catalogue()                 [{path, kind, parse, schema, status, note}] from files.yaml
    lookup(rel)                 the catalogue entry that names an archive-relative path, or None
    validate(doc, name)         [Problem] — what is wrong with `doc` against schema `name`; [] when it is valid
    properties(name)            the top-level keys schema `name` names, in order
    read(entry, path)           the documents a file holds, parsed as its entry says: [(label, doc)]

The validator is a small one, written for the keywords the schemas use (type, enum, const, properties,
patternProperties, additionalProperties, propertyNames, required, items, minItems, maxItems, minProperties,
minimum, maximum, minLength, maxLength, pattern, anyOf, oneOf, allOf, $ref); it adds no dependency. A test
holds it to `jsonschema`'s answers wherever that package is installed. `x-message` on a node is what a reader
is told when that node fails; `x-unknown-key` names what an unlisted key is ("spec key"); other `x-` keys are notes.
"""
from __future__ import annotations

import datetime
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

import yaml

from hydra.archive import layout, resources

SPEC_REL = f"{layout.SCHEMA_DIR}/archive"


class Problem(NamedTuple):
    path: tuple          # keys and indexes from the document's root to the offending value
    keyword: str         # the schema keyword that failed (`additionalProperties`, `enum`, `type`...)
    message: str         # for a person: what is wrong, without the path
    value: Any = None    # the offending value, or the unexpected key for additionalProperties


def spec_dir() -> Path:
    return resources.TEMPLATE / SPEC_REL


@lru_cache(maxsize=None)
def _load(name: str) -> dict:
    n = name if name.endswith(".yaml") else f"{name}.schema.yaml"
    return yaml.safe_load((spec_dir() / n).read_text(encoding="utf-8"))


def schema(name: str) -> dict:
    return _load(name)


def properties(name: str) -> list[str]:
    return list((schema(name).get("properties") or {}))


# ---- the catalogue -------------------------------------------------------------------------------------

def _glob(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r"\Z")


@lru_cache(maxsize=None)
def catalogue() -> tuple:
    doc = yaml.safe_load((spec_dir() / "files.yaml").read_text(encoding="utf-8"))
    return tuple({**f, "_rx": _glob(f["path"])} for f in doc["files"])


def lookup(rel: str) -> dict | None:
    rel = rel.replace("\\", "/")
    return next((f for f in catalogue() if f["_rx"].match(rel)), None)


def read(entry: dict, path: Path) -> list[tuple[str, Any]]:
    """The documents a file holds as its catalogue entry parses it: one for yaml, json and front matter, one per
    row for jsonl and records. Raises ValueError (or yaml.YAMLError) for a file that does not parse."""
    how = entry.get("parse", "none")
    if how == "none":
        return []
    text = path.read_text(encoding="utf-8-sig")
    if how == "yaml":
        doc = yaml.safe_load(text)
        return [("", {} if doc is None else doc)]          # a file of comments alone holds nothing
    if how == "json":
        return [("", json.loads(text))]
    if how in ("jsonl", "records"):
        if how == "records":
            try:
                data = json.loads(text) if text.strip() else []
                rows = data if isinstance(data, list) else data.get("entities", [data])
                return [(f"[{i}]", r) for i, r in enumerate(rows)]
            except json.JSONDecodeError:
                pass                                             # JSON lines
        return [(f"line {i}", json.loads(l)) for i, l in enumerate(text.splitlines(), 1) if l.strip()]
    if how == "front-matter":
        m = re.match(r"---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", text, re.S)
        if not m:
            raise ValueError("no YAML front matter between `---` lines")
        return [("", yaml.safe_load(m.group(1)))]
    raise ValueError(f"unknown parse {how!r}")


# ---- the validator -------------------------------------------------------------------------------------

def _kind(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "integer" if v.is_integer() else "number"
    if isinstance(v, (str, datetime.date)):
        return "string"
    if isinstance(v, dict):
        return "object"
    if isinstance(v, (list, tuple)):
        return "array"
    return type(v).__name__


def _is(v, t: str) -> bool:
    k = _kind(v)
    return k == t or (t == "number" and k == "integer")


def _eq(a, b) -> bool:
    return _kind(a) == _kind(b) and a == b


def _ref(ref: str, root: dict, here: str) -> tuple[dict, dict, str]:
    """-> (schema node, its document's root, its file name)."""
    file, _, frag = ref.partition("#")
    doc, name = (root, here) if not file else (_load(file), file)
    node = doc
    for part in [p for p in frag.split("/") if p]:
        node = node[part]
    return node, doc, name


def _alt_fits(alt: dict, v, root: dict, here: str) -> bool:
    """Whether a branch of anyOf is the one a value of this kind is meant for (its own type, through $ref)."""
    if "$ref" in alt:
        alt, root, here = _ref(alt["$ref"], root, here)
    t = alt.get("type")
    return t is not None and _is(v, t if isinstance(t, str) else t[0])


def _msg(s: dict, default: str) -> str:
    return str(s.get("x-message") or default)


def _walk(v, s: dict, root: dict, here: str, path: tuple, out: list) -> None:
    if s is True or s == {}:
        return
    if "$ref" in s:
        node, doc, name = _ref(s["$ref"], root, here)
        _walk(v, node, doc, name, path, out)
    if "type" in s:
        want = [s["type"]] if isinstance(s["type"], str) else list(s["type"])
        if not any(_is(v, t) for t in want):
            out.append(Problem(path, "type", _msg(s, f"must be {' or '.join(want)}, not {_kind(v)}"), v))
            return
    if "const" in s and not _eq(v, s["const"]):
        out.append(Problem(path, "const", _msg(s, f"must be {s['const']!r}"), v))
    if "enum" in s and not any(_eq(v, e) for e in s["enum"]):
        out.append(Problem(path, "enum", _msg(s, f"is not one of {', '.join(str(e) for e in s['enum'])}"), v))
    for key, mode in (("anyOf", "any"), ("oneOf", "one")):
        if key in s:
            hits, tried = 0, []
            for alt in s[key]:
                sub: list = []
                _walk(v, alt, root, here, path, sub)
                hits += not sub
                if _alt_fits(alt, v, root, here):
                    tried.append(sub)
            if hits == 0 and len(tried) == 1:                   # one form is meant: say what is wrong inside it
                out.extend(tried[0])
            elif hits == 0 or (mode == "one" and hits > 1):
                out.append(Problem(path, key, _msg(s, "does not match any allowed form"), v))
    for alt in s.get("allOf", ()):
        _walk(v, alt, root, here, path, out)
    if isinstance(v, str):
        if "minLength" in s and len(v) < s["minLength"]:
            out.append(Problem(path, "minLength", _msg(s, f"must not be shorter than {s['minLength']}"), v))
        if "maxLength" in s and len(v) > s["maxLength"]:
            out.append(Problem(path, "maxLength", _msg(s, f"is over {s['maxLength']} characters"), v))
        if "pattern" in s and not re.search(s["pattern"], v):
            out.append(Problem(path, "pattern", _msg(s, f"does not match {s['pattern']}"), v))
    if _kind(v) in ("integer", "number") and not isinstance(v, bool):
        if "minimum" in s and v < s["minimum"]:
            out.append(Problem(path, "minimum", _msg(s, f"must be at least {s['minimum']}"), v))
        if "maximum" in s and v > s["maximum"]:
            out.append(Problem(path, "maximum", _msg(s, f"must be at most {s['maximum']}"), v))
    if isinstance(v, (list, tuple)):
        if "minItems" in s and len(v) < s["minItems"]:
            out.append(Problem(path, "minItems", _msg(s, f"needs at least {s['minItems']} items"), v))
        if "maxItems" in s and len(v) > s["maxItems"]:
            out.append(Problem(path, "maxItems", _msg(s, f"takes at most {s['maxItems']} items"), v))
        if isinstance(s.get("items"), dict):
            for i, x in enumerate(v):
                _walk(x, s["items"], root, here, path + (i,), out)
    if isinstance(v, dict):
        _walk_object(v, s, root, here, path, out)


def _walk_object(v: dict, s: dict, root: dict, here: str, path: tuple, out: list) -> None:
    if "minProperties" in s and len(v) < s["minProperties"]:
        out.append(Problem(path, "minProperties", _msg(s, f"needs at least {s['minProperties']} keys"), v))
    for r in s.get("required", ()):
        if r not in v:
            out.append(Problem(path, "required", _msg(s, f"needs '{r}'"), r))
    props, pats = s.get("properties") or {}, s.get("patternProperties") or {}
    extra = s.get("additionalProperties", True)
    names = s.get("propertyNames")
    for k, x in v.items():
        key = str(k)
        sub: list = []
        if names is not None:
            _walk(key, names, root, here, path + (k,), sub)
            if sub:
                out.append(Problem(path + (k,), "propertyNames", _msg(names, f"'{key}' is not an allowed key"), key))
        matched = False
        if key in props:
            matched = True
            _walk(x, props[key], root, here, path + (k,), out)
        for pat, ps in pats.items():
            if re.search(pat, key):
                matched = True
                _walk(x, ps, root, here, path + (k,), out)
        if not matched:
            if extra is False:
                if not (names is not None and sub):             # an unnamed key is reported once
                    what = s.get("x-unknown-key")           # "spec key": the schema's own word for what is not allowed
                    out.append(Problem(path + (k,), "additionalProperties",
                                       f"unknown {what} {key}; allowed: {', '.join(props)}" if what else f"'{key}' is not named by the format", key))
            elif isinstance(extra, dict):
                _walk(x, extra, root, here, path + (k,), out)


def validate(doc, name: str) -> list[Problem]:
    """What is wrong with `doc` against the schema `name`; [] when it is valid."""
    n = name if name.endswith(".yaml") else f"{name}.schema.yaml"
    root = _load(n)
    out: list[Problem] = []
    _walk(doc, root, root, n, (), out)
    return out


def where(path: tuple) -> str:
    """A path as a reader writes it: `collections.pollard.views.org`, `hints[2]`."""
    s = ""
    for p in path:
        s += f"[{p}]" if isinstance(p, int) else (("." if s else "") + str(p))
    return s
