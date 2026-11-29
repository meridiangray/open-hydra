"""symrules.py — the rule files the Symbology page edits, as its pane draws them, and the one writer.

Each file is a `_File`: where the archive's own rules are, the keys of a rule (the loader's own description, archive/rulekeys.py),
the rule as the loader has it when the archive has none (a default, a package's), how to check an edit and what to rebuild.

    FILES                     {name: _File}: badges, archetypes, positions, hints (a position's icon), types, atlas-lines, atlas-areas, atlas-points
    set_(root, file, key, path, value)    the one writer. `path` is a declared key (or a {key: value} of several); the rule is copied
                              from the default or package one when the archive has none, the keys are set (a null removes one),
                              the whole is checked as the loader will read it, written, and the history takes a step. `path` ""
                              with no value removes the archive's rule (Reset); with a rule as the value writes it whole (Override).
    override(root, file, key) the archive's own copy of the default or package rule
    revert(root, file)        the file as it was before the last change the page made (from the archive's history)
    panes(wiki, m)            {id: pane}: for every selection its keys with their values, its source, its reach and its findings
"""
from __future__ import annotations

import copy
import json
import re
from collections import Counter
from pathlib import Path

import yaml

from hydra.archive import layout, rulekeys as rk
from hydra.archive.history import store as history
from hydra.geo import aspects, atlasstyle, conf as gconf
from hydra.rarity import layer as rlayer
from hydra.shape import archetypes, hints, rules as shape_rules
from hydra.universe import build as ubuild
from hydra.wiki import manage
from hydra.wiki.look import badges, icons, rarity, symbology as sym

SAY = "wiki symbology"                  # the history message's start: revert looks for it


# ---- reading and writing a rule inside a dotted path ----------------------------------------------------------------------

def _get(rule, path: str):
    cur = rule
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    return cur


def _put(rule: dict, path: str, value) -> None:
    """`value` at a dotted path (None removes it, and the empty parents)."""
    parts = path.split(".")
    chain = [rule]
    for p in parts[:-1]:
        nxt = chain[-1].get(p)
        if not isinstance(nxt, dict):
            if value is None:
                return
            nxt = chain[-1][p] = {}
        chain.append(nxt)
    if value is None:
        chain[-1].pop(parts[-1], None)
        for i in range(len(parts) - 2, -1, -1):
            if not chain[i + 1]:
                chain[i].pop(parts[i], None)
    else:
        chain[-1][parts[-1]] = value


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _drawn(desc) -> list[dict]:
    """The keys a pane draws: the ones that sit in a section."""
    return [d for d in desc if d["sec"] and d["kind"] != "hidden"]


def _apply(f: "_File", root, rule: dict, k: str, v) -> None:
    """One key of `rule` set to `v` as its kind keeps it (a colour for each mode, a pair as a mapping, an icon adopted into the archive)."""
    d = next((x for x in f.desc if x["k"] == k and x["kind"] != "hidden"), None)
    if d is None:
        raise ValueError(f"no key '{k}' in a {f.name} rule")
    at, kind = d.get("at") or [k], d["kind"]
    if kind == "colour2":
        v = v if isinstance(v, dict) else {}
        for path, mode in zip(at, ("light", "dark")):
            c = v.get(mode)
            if c and not atlasstyle.COLOUR.fullmatch(str(c)):
                raise ValueError(f"{d['h']}: a #rrggbb colour")
            _put(rule, path, c or None)
        return
    if kind == "icon":
        v = sym._adopt(root, v) if isinstance(v, str) and ":" in v else v
        if v and v not in sym.library(root):
            raise ValueError(f"no icon '{v}' in the library")
    elif kind == "pair":
        v = {str(v[0]): v[1]} if isinstance(v, (list, tuple)) and len(v) == 2 and v[0] else None
    elif kind == "toggle":
        v = True if v else None
    elif kind == "number":
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
            raise ValueError(f"{d['h']}: a number")
        v = int(v) if isinstance(v, float) and v == int(v) else v
    elif kind == "zoom":
        if not (isinstance(v, list) and all(isinstance(s, list) and len(s) == 2 for s in v)):
            raise ValueError(f"{d['h']}: stops of zoom and px")
        v = v[0][1] if len(v) == 1 and not isinstance(_get(rule, k), list) else [list(s) for s in v]
    elif kind in ("words", "multi", "nums", "terms", "signs"):
        v = list(v) if isinstance(v, list) else ([v] if v else [])
    elif kind in ("text", "enum", "select", "colour", "level"):
        v = v if not isinstance(v, str) else v.strip()
        if kind == "colour" and v and not atlasstyle.COLOUR.fullmatch(v):
            raise ValueError(f"{d['h']}: a #rrggbb colour")
    _put(rule, at[0], None if _empty(v) else v)


def _dump(root, rel: str, doc: dict) -> None:
    """The file rewritten from `doc`, the comment block at its top kept."""
    f = Path(root) / rel
    head = []
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                break
            head.append(line)
    f.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, default_flow_style=None, width=120) if doc else ""
    f.write_text("\n".join(head).rstrip("\n") + ("\n\n" if head else "") + body, encoding="utf-8")


def _load(root, rel: str):
    f = Path(root) / rel
    doc = yaml.safe_load(f.read_text(encoding="utf-8")) if f.is_file() else None
    if doc is not None and not isinstance(doc, dict):
        raise ValueError(f"{rel}: a mapping; fix it by hand first")
    return doc or {}


# ---- the files ------------------------------------------------------------------------------------------------------------

class _File:
    name = ""
    rel = ""
    desc: list = []
    rebuild = False                 # the archive's read (positions, hints, icons) is built, so a change needs one
    said_in = ""                    # how a change names the file in the history (default: its path)

    def own(self, root) -> dict:
        """{id: rule}: the archive's own rules as written."""
        raise NotImplementedError

    def effective(self, root, key: str) -> dict:
        """The rule as it stands when the archive has none of its own (a copy to start an edit from)."""
        return {}

    def store(self, root, rules: dict) -> None:
        raise NotImplementedError

    def check(self, root, rules: dict, key: str) -> None:
        pass

    def words(self, key: str, rule: dict) -> str:
        return f"{self.rel}: {key}"


class _Badges(_File):
    name, rel, desc = "badges", layout.BADGES, badges.DESC["*"]

    def own(self, root):
        return {k: dict(v or {}) for k, v in badges.archive_rules(root).items() if isinstance(v, dict)}

    def effective(self, root, key):
        return copy.deepcopy(badges.DEFAULTS.get(key, {}))

    def store(self, root, rules):
        _dump(root, self.rel, rules)

    def check(self, root, rules, key):
        doc, _ = manage.read(root)
        if isinstance(doc.get("badge_rules"), dict) and key in doc["badge_rules"]:
            raise ValueError(f"wiki.yaml badge_rules also sets '{key}' and wins over this file: change it there")
        if not badges.KEY_RE.fullmatch(key):
            raise ValueError("a badge key is lowercase letters, digits, - and _")
        rule = rules.get(key)
        if rule is None:
            return
        if key not in badges.DEFAULTS and not rule.get("label"):
            raise ValueError("name the badge (its label)")
        try:
            rs = badges.RuleSet(None, True, rules)
            known = archetypes.definitions(root)
            for c in rs.rules[key]["when"] + rs.rules[key]["except"]:
                if "archetype" in c and c["archetype"] not in known:
                    raise ValueError(f"no archetype '{c['archetype']}'")
        except ValueError as e:
            raise ValueError(str(e).removeprefix(".hydra/rules/badges.yaml: "))


class _Archetypes(_File):
    name, rel, desc = "archetypes", archetypes.OWN, archetypes.DESC["*"]

    def own(self, root):
        return {k: dict(v) for k, v in _load(root, self.rel).items() if isinstance(v, dict)}

    def effective(self, root, key):
        for f in archetypes.files(root):
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            if isinstance(doc, dict) and isinstance(doc.get(key), dict):
                return copy.deepcopy(doc[key])
        return {}

    def store(self, root, rules):
        _dump(root, self.rel, rules)

    def check(self, root, rules, key):
        if key in rules:
            if not archetypes.ID.fullmatch(key):
                raise ValueError("an archetype id is lowercase letters, digits and -")
            archetypes._check(key, rules[key], Path(self.rel))
            icon = rules[key].get("icon")
            if icon and icon not in sym.library(root):
                raise ValueError(f"no icon '{icon}' in the library")


class _Positions(_File):
    name, rel, desc, rebuild = "positions", layout.POSITIONS, shape_rules.POSITION_DESC["positions.*"], True

    def own(self, root):
        return {k: dict(v or {}) for k, v in shape_rules._positions_of(_load(root, self.rel)).items()}

    def effective(self, root, key):
        d = shape_rules._positions_of(_load(root, layout.DEFAULT_POSITIONS)).get(key) or {}
        return copy.deepcopy(d)

    def store(self, root, rules):
        doc = _load(root, self.rel)
        doc = {k: v for k, v in doc.items() if k != "positions" and k in ("carry",)}
        _dump(root, self.rel, {"positions": rules, **doc} if rules else doc)

    def check(self, root, rules, key):
        got = shape_rules.compile_rules(_load(root, layout.DEFAULT_POSITIONS), {"positions": rules})
        bad = [i for i in got.get("issues") or () if "is not read" in i or "must be a mapping" in i or "cycle" in i]
        if bad:
            raise ValueError("; ".join(bad))


class _Hints(_File):
    """A position's icon: the hints.yaml rule that matches that position alone and sets a thumb."""
    name, rel, desc, rebuild = "hints", layout.HINTS, [rk.key("icon", "icon")], True

    @staticmethod
    def _rows(root) -> list:
        doc = _load(root, layout.HINTS)
        return [h for h in doc.get("hints") or [] if isinstance(h, dict)]

    @staticmethod
    def rule_of(rows, position):
        return next((i for i, h in enumerate(rows) if h.get("match") == {"position": position} and isinstance(h.get("set"), dict)
                     and "thumb" in h["set"]), None)

    def own(self, root):
        rows = self._rows(root)
        out = {}
        for h in rows:
            m, s = h.get("match") or {}, h.get("set") or {}
            if list(m) == ["position"] and "thumb" in s:
                out.setdefault(str(m["position"]), {"icon": re.sub(r"^icons/|\.svg$", "", str(s["thumb"])).replace(".svg", "")})
        return out

    def store(self, root, rules):
        raise NotImplementedError("a position's icon is written by set_")


class _Types(_File):
    name, rel, desc, rebuild = "types", "wiki.yaml", icons.TYPE_DESC["icons.*"], True
    said_in = "wiki.yaml icons"

    def own(self, root):
        doc, _ = manage.read(root)
        return {str(k): {"icon": str(v)} for k, v in (doc.get("icons") if isinstance(doc.get("icons"), dict) else {}).items()}

    def effective(self, root, key):
        return {"icon": icons.SCHEMA_ICON.get(key, "")}

    def store(self, root, rules):
        doc, text = manage.read(root)
        table = {k: v["icon"] for k, v in rules.items() if v.get("icon")}
        doc = {**doc, "icons": table} if table else {k: v for k, v in doc.items() if k != "icons"}
        manage.write(root, doc, text, force=False)        # a wiki.yaml with comments is never rewritten


class _Atlas(_File):
    rel = layout.ATLAS_STYLE

    def __init__(self, section: str):
        self.section, self.name = section, f"atlas-{section}"
        self.desc = atlasstyle.DESC[f"{section}.*"]

    def own(self, root):
        return {k: dict(v) for k, v in atlasstyle.own(root).get(self.section, {}).items()}

    def effective(self, root, key):
        return copy.deepcopy(atlasstyle.base(root)[self.section].get(key) or {})

    def store(self, root, rules):
        doc = atlasstyle.own(root)
        doc[self.section] = rules
        _dump(root, self.rel, {k: v for k, v in doc.items() if v})

    def check(self, root, rules, key):
        mine = atlasstyle.own(root)
        mine[self.section] = rules
        b = atlasstyle.base(root)
        try:
            atlasstyle.check(atlasstyle.over({k: b[k] for k in atlasstyle.SECTIONS}, mine), self.rel)
        except atlasstyle.StyleError as e:
            raise ValueError(str(e).removeprefix(f"{self.rel}: "))


FILES = {f.name: f for f in (_Badges(), _Archetypes(), _Positions(), _Hints(), _Types(), _Atlas("lines"), _Atlas("areas"), _Atlas("points"))}


# ---- the one writer -------------------------------------------------------------------------------------------------------

def set_(root, file: str, key: str, path="", value=None, who: str | None = None) -> str:
    """See the module's docstring. -> what was written, in words. ValueError when it cannot be."""
    root = Path(root)
    f = FILES.get(file)
    if f is None or not isinstance(key, str) or not key:
        raise ValueError("say what to set: a file, a rule and a key")
    if history.enabled(root) and not history.head(root)[1]:       # the first step of an archive with no history: the files as they were, so Revert has a before
        history.auto(root, "before the first symbology change", who=who)
    if isinstance(path, dict):
        edits = path
    elif path:
        edits = {path: value}
    else:
        edits = None
    if isinstance(f, _Hints):
        said = _set_icon(root, key, edits, f)
    else:
        mine = f.own(root)
        if edits is None and isinstance(value, dict):                  # Override: the rule, whole
            mine[key] = copy.deepcopy(value)
            said = f"{f.said_in or f.rel}: {key} → its own copy"
        elif edits is None:                                            # Reset: the archive's rule goes
            if key not in mine:
                return f"{f.said_in or f.rel}: {key} is already the default"
            mine.pop(key)
            said = f"{f.said_in or f.rel}: {key} → (default)"
        else:
            rule = copy.deepcopy(mine[key]) if key in mine else f.effective(root, key)
            for k, v in edits.items():
                _apply(f, root, rule, k, v)
            if key not in mine and isinstance(f, _Atlas):                # only what the class changes, over the package's
                base = f.effective(root, key)
                rule = {a: b for a, b in rule.items() if base.get(a) != b} if key in atlasstyle.base(root)[f.section] else rule
            mine[key] = rule
            said = f"{f.said_in or f.rel}: {key} " + ", ".join(sorted(edits))
        f.check(root, mine, key)
        f.store(root, mine)
    if f.rebuild:
        ubuild.build(root)
    history.auto(root, f"{SAY}: {said}", who=who)
    return said


def _set_icon(root: Path, position: str, edits, f: _Hints) -> str:
    """A position's icon: the one hints.yaml rule that matches it alone has its thumb changed, or the rule is added."""
    if edits is None or set(edits) != {"icon"}:
        raise ValueError("a position's icon is the one key set here")
    token = sym._adopt(root, edits["icon"] or "")
    if not token or token not in sym.library(root):
        raise ValueError(f"no icon '{token}' in the library" if token else "a position's icon is a rule in hints.yaml: remove it there")
    own = root / layout.RESOURCES_DIR / "icons" / f"{token}.svg"
    src = own if own.is_file() else sym.resources.TEMPLATE / layout.RESOURCES_DIR / "icons" / f"{token}.svg"
    doc = _load(root, layout.HINTS)
    rows = doc.get("hints") if isinstance(doc.get("hints"), list) else []
    i = f.rule_of(rows, position)
    if i is None:
        hints.set_rule(root, "thumb", src, {"position": position}, no_build=True, say=lambda *_: None)
    else:
        rows[i]["set"]["thumb"] = f"icons/{token}.svg"
        _dump(root, layout.HINTS, {**doc, "hints": rows})
    return f"hints.yaml: position {position} → icons/{token}.svg"


def override(root, file: str, key: str, who: str | None = None) -> str:
    """The archive's own copy of a default or package rule, to change."""
    f = FILES[file]
    if key in f.own(Path(root)):
        raise ValueError("this rule is already the archive's own")
    rule = f.effective(Path(root), key)
    if not rule:
        raise ValueError("there is no default rule to copy")
    return set_(root, file, key, "", rule, who)


# ---- revert: the file as it was before the page's last change to it --------------------------------------------------------

def last_change(root, rel: str) -> dict | None:
    """{id, parent, at, who, said} of the newest step the page took that changed `rel`."""
    try:
        for s in history.log(root, limit=60):
            if not str(s.get("message", "")).startswith(SAY):
                continue
            parent = s["parents"][0] if s.get("parents") else None
            before = history.snap(root, parent)["files"].get(rel) if parent else None
            if s["files"].get(rel) != before:
                return {"id": s["id"], "parent": parent, "before": before, "at": str(s.get("time", ""))[:16].replace("T", " "),
                        "who": s.get("author", ""), "said": str(s["message"]).removeprefix(SAY + ": ").removeprefix(rel + ": ")}
    except (SystemExit, OSError, ValueError, KeyError):
        pass
    return None


def revert(root, file: str, who: str | None = None) -> str:
    root = Path(root)
    f = FILES[file]
    got = last_change(root, f.rel)
    if not got:
        raise ValueError("nothing to revert: the page has not changed this file")
    p = root / f.rel
    if got["before"]:
        p.write_bytes(history.get(root, got["before"]))
    elif p.is_file():
        p.unlink()
    icons._cache.clear()
    if f.rebuild:
        ubuild.build(root)
    said = f"{f.rel}: back to before “{got['said']}”"
    history.auto(root, f"{SAY}: {said}", who=who)
    return said


# ---- the panes ------------------------------------------------------------------------------------------------------------

def _key(d: dict, rule: dict, own: dict | None, special: dict, opts: dict) -> dict:
    k, kind = d["k"], d["kind"]
    at = d.get("at") or [k]
    if k in special:
        v = special[k]
    elif kind == "colour2":
        v = {"light": _get(rule, at[0]), "dark": _get(rule, at[1])}
        v = v if any(v.values()) else None
    else:
        v = _get(rule, k)
        if kind == "pair":
            v = list(v.items())[0] if isinstance(v, dict) and v else None
        elif kind == "zoom" and isinstance(v, (int, float)):
            v = [[0, v]]
        elif kind in ("words", "multi") and isinstance(v, str):
            v = [v]
    o = d.get("opts")
    out = {x: d[x] for x in ("k", "h", "kind", "sec", "step", "unit", "default", "always", "plain", "text") if x in d}
    out["v"] = v
    out["set"] = bool(own) and any(_get(own, a) is not None for a in at)
    if o is not None:
        out["opts"] = opts.get(o, []) if isinstance(o, str) else [list(x) for x in o]
    return out


class _Ctx:
    """What the panes share, read once: the declared read's nodes, the archive's rule files and the last change to each."""

    def __init__(self, wiki, m):
        self.wiki, self.m, self.root = wiki, m, Path(wiki.root)
        try:
            self.nodes = json.loads((self.root / layout.READS["declared"]).read_text(encoding="utf-8")).get("nodes") or {}
        except (OSError, ValueError):
            self.nodes = {}
        self._hist: dict = {}
        self.own = {n: f.own(self.root) for n, f in FILES.items() if n != "hints"}
        self.own["hints"] = FILES["hints"].own(self.root)
        self.listed = [wiki.pages[b] for b in wiki.listed]

    def hist(self, f: _File):
        if f.rel not in self._hist:
            h = last_change(self.root, f.rel)
            self._hist[f.rel] = {x: h[x] for x in ("at", "who", "said")} if h else None
        return self._hist[f.rel]


def _names(wiki, bodies, n=6) -> list[dict]:
    return [{"name": wiki.title(b), "b": b, "schema": wiki.pages[b].get("schema") or ""} for b in list(bodies)[:n] if b in wiki.pages]


def _unread(f: _File, own: dict | None) -> list[dict]:
    """A key the archive's own rule sets that the loader never reads (the lint's `rules.unknown-key`, said here)."""
    if not own:
        return []
    known = set(rk.names({"*": f.desc}, "*"))
    return [{"lv": "warn", "code": "rules.unknown-key", "k": "",
             "text": f"'{k}' is not read here; ignored (read: {', '.join(sorted(known))})"} for k in own if k not in known]


def panes(wiki, m: dict) -> dict:
    """{selection id: pane}. The ids are the page's own: t:<schema>, b:<badge>, p:<position>, r:<level>, a:<archetype>, x:p|l|a/<class>."""
    cx, root, out = _Ctx(wiki, m), Path(wiki.root), {}
    pages = Counter(p["schema"] for p in cx.listed)
    sources = {"default": ("Default", "hydra"), "archive": ("Archive", ""), "wiki.yaml": ("wiki.yaml", "")}

    def pane(id, group, kind, name, f, key, rule, src, reach, on, *, special=None, find=(), token="", fixed=False, extra=None, opts=None, own=None):
        keys = [_key(d, rule, own, special or {}, opts or {}) for d in _drawn(f.desc)] if f else []
        h = cx.hist(f) if f else None
        out[id] = {"id": id, "group": group, "kind": kind, "name": name, "file": f.name if f else "", "key": key, "to": f.rel if f else "",
                   "token": token, "fixedName": fixed, "src": src, "keys": keys, "reach": reach, "on": on,
                   "find": [*find, *(_unread(f, own) if f else [])], "hist": h, **(extra or {})}

    def src_of(f, own, default_file):
        if own is not None:
            return {"tag": "Archive", "file": f.rel, "act": "reset", "actText": "Reset to default"}
        return {"tag": "Default", "who": "hydra", "file": default_file, "act": "override"}

    # -- badges
    schemas = sorted({p["schema"] for p in cx.listed} | {s for d in m["archetypeMarks"] for s in ([d["schema"]] if isinstance(d["schema"], str) else d["schema"])})
    f = FILES["badges"]
    for b in m["badges"]:
        k, own = b["key"], cx.own["badges"].get(b["key"])
        rule = wiki.reg.badges.rules[k]
        words = [w for c in b["when"] for w in (c.get("has") or c.get("starts") or ())]
        find = []
        if not b["pages"] and words:
            where = sorted({"post title" if c.get("in") in ("title", None) else c.get("in") or "" for c in b["when"] if "in" in c})
            find.append({"lv": "warn", "code": "badge.no-reach", "k": "when",
                         "text": f"No {' or '.join(w for w in where if w) or 'entry'} in this archive has any of these terms."})
        if b["source"] == "wiki.yaml":
            s = {"tag": "wiki.yaml", "lock": True, "file": "wiki.yaml badge_rules"}
        elif b["source"] == "archive":
            s = {"tag": "Archive", "file": f.rel, "act": "reset", "actText": "Reset to default" if k in badges.DEFAULTS else "Delete"}
        else:
            s = {"tag": "Default", "who": "hydra", "file": "wiki/look/badges.py", "act": "override"}
        pane("b:" + k, b["group"], f"{b['group'].capitalize()} badge", b["label"], f, k, rule, s,
             {"n": b["pages"], "unit": ["page", "pages"], "names": [{"name": x} for x in b["examples"]]}, ["Entry page", "Cards"],
             special={"when": b["when"], "except": b["except"]}, find=find, token=b["icon"], own=own, extra={"locked": b["source"] == "wiki.yaml", "pv": "badge"})

    # -- types
    f = FILES["types"]
    for t in m["types"]:
        names = _names(wiki, [b for b in wiki.listed if wiki.pages[b]["schema"] == t["key"]])
        own = cx.own["types"].get(t["key"])
        pane("t:" + t["key"], "types", "Entry type", t["label"], f, t["key"], {}, src_of(f, own, "wiki/look/icons.py"),
             {"n": t["n"], "unit": ["entry", "entries"], "names": names}, ["Entry page", "Cards", "Graph", "Search"], token=t["icon"], fixed=True,
             extra={"schemaKey": t["key"]})

    # -- positions
    f = FILES["positions"]
    holders: dict = {}
    for n in cx.nodes.values():
        if n.get("position"):
            holders.setdefault(n["position"], []).append(n.get("caption") or "")
    reach = shape_rules.image_reach(root)
    defaults = shape_rules._positions_of(_load(root, layout.DEFAULT_POSITIONS))
    names = [p["key"] for p in m["positions"]]
    for p in m["positions"]:
        k = p["key"]
        own, dflt = cx.own["positions"].get(k), defaults.get(k)
        eff = {x: [*(dflt or {}).get(x, []), *[y for y in (own or {}).get(x, []) if y not in (dflt or {}).get(x, [])]] if x == "titles" else
               ((own or {}).get(x) if own and x in own else (dflt or {}).get(x)) for x in ("below", "above", "titles")}
        eff["outside"] = bool((own or {}).get("outside", (dflt or {}).get("outside", False)))
        hi, find = _hint_index(root, k), []
        if hi >= 0 and reach is not None and not reach.get(hi):
            find.append({"lv": "warn", "code": "hints.override-miss", "k": "icon", "text": f"Its icon rule (hints.yaml rule {hi + 1}) matches no entry."})
        pane("p:" + k, "positions", "Position · outside the ladder" if p["outside"] else "Position", k, f, k, eff,
             src_of(f, own, layout.DEFAULT_POSITIONS),
             {"n": p["n"], "unit": ["holder", "holders"], "names": [{"name": x} for x in sorted(holders.get(k, []), key=str.lower)[:6]]},
             ["Org Chart", "Entry page", "Cards"], find=find, fixed=True, opts={"positions": [[x, x] for x in names if x != k]},
             token=_thumb_token(root, k) , own=own,
             extra={"iconSrc": f"hints.yaml rule {hi + 1}" if hi >= 0 else "", "iconFile": "hints", "pv": "ladder"})

    # -- rarity (the scale is fixed; its entries are set by agents and people)
    rows = rlayer.read(root)
    for r in m["rarity"]:
        lv = r["level"]
        held = [{"key": key, "reason": e.get("reason", ""), "by": e.get("by", "")} for key, e in rows.items() if e.get("level") == lv] if lv else []
        pane(f"r:{lv}", "rarity", f"Rarity level {lv} of {len(rlayer.SCALE)}" if lv else "Rarity", r["name"], None, str(lv), {},
             {"tag": "Fixed", "lock": True, "who": "hydra", "file": "rarity/layer.py", "also": layout.RARITY},
             {"n": r["n"], "unit": ["entry", "entries"], "names": _rarity_names(wiki, r["name"])}, ["Entry page", "Cards", "Labels"], fixed=True,
             extra={"colour": f"--rarity-{lv}" if lv else "", "tone": r["tone"], "rows": held, "pv": "gem",
                    "byArchetype": [[a["label"], a["reason"]] for a in m["archetypeMarks"] if a["rarity"] == lv],
                    "byPosition": [[x["name"], x["reason"]] for x in m["rarityPositions"] if x["level"] == lv]})

    # -- archetypes
    f = FILES["archetypes"]
    fits = _fits(wiki)
    fitting: dict = {}
    for b, ids in fits.items():
        for a in ids:
            fitting.setdefault(a, []).append(b)
    gconf = _roles(root)
    for a in m["archetypeMarks"]:
        k, own = a["id"], cx.own["archetypes"].get(a["id"])
        raw = f.effective(root, k)
        defs = archetypes.definitions(root).get(k, {})
        where = Path(defs.get("from", "")).as_posix()
        if own:
            s = {"tag": "Archive", "file": f.rel, "act": "reset", "actText": "Reset to default" if str(archetypes.SHIPPED) != where and _shipped(k) else "Delete"}
        else:
            tag = "Default" if where == Path(archetypes.SHIPPED).as_posix() else "Package" if "packages" in where else "Backdrop" if "backdrop" in where else "Machine"
            s = {"tag": tag, "who": "hydra" if tag == "Default" else "", "file": where.split("/.hydra/")[-1] if "/.hydra/" in where else Path(where).name, "act": "override"}
        find = []
        schema = [raw.get("schema")] if isinstance(raw.get("schema"), str) else list(raw.get("schema") or [])
        if schema and not any(x in pages for x in schema):
            find.append({"lv": "warn", "code": "archetype.no-entries", "k": "schema",
                         "text": f"No entry in this archive is {' or '.join(schema)}, so nothing can fit."})
        sigs = [_sign(x) for x in raw.get("signs") or [] if isinstance(x, dict)]
        pane("a:" + k, "archetypes", "Archetype", a["label"], f, k, raw, s,
             {"n": len(fitting.get(k, [])), "unit": ["entry fits", "entries fit"], "names": _names(wiki, fitting.get(k, []))},
             ["Review", *(["Atlas"] if raw.get("geometry") else []), "Chips"], special={"signs": sigs}, find=find, token=raw.get("icon", ""), own=own,
             opts={"schemas": [[x, x] for x in schemas], "roles": [[x, x] for x in gconf]},
             extra={"colour": raw.get("colour", ""), "geometry": raw.get("geometry", ""), "pv": "chip"})

    # -- the Atlas
    atl = m["atlas"]
    base = atlasstyle.base(root)
    own_all = {sec: cx.own[f"atlas-{sec}"] for sec in ("lines", "areas", "points")}
    where = "built-in" if atl["source"] == "built-in" else atl["source"]
    for sec, items, letter, kind in (("lines", atl["lines"], "l", "Atlas line"), ("areas", atl["areas"], "a", "Atlas area"), ("points", atl["points"], "p", "Atlas point")):
        f = FILES[f"atlas-{sec}"]
        merged = atlasstyle.load(root)[sec]
        for it in items:
            k = it["id"]
            own = own_all[sec].get(k)
            if own:
                s = {"tag": "Archive", "file": f.rel, "act": "reset", "actText": "Reset to default" if k in base[sec] else "Delete"}
            elif where == "built-in":
                s = {"tag": "Default", "who": "hydra", "file": "geo/atlas-style.yaml", "act": "override"}
            else:
                s = {"tag": "Package", "who": where, "file": "style/atlas.yaml", "act": "override"}
            rule = merged.get(k) or {}
            find, special, ex = [], {}, {}
            if sec == "points":
                bind = next(((x, rule[x]) for x in ("kind", "role", "osm") if rule.get(x)), None)
                special["group"] = rule.get("group")
                ex = {"binds": f"{bind[0]} {bind[1]}" if bind else "", "groups": {g: v for g, v in merged_groups(root).items()}}
                if rule.get("kind"):
                    gk = (gconf_kinds(root) or {}).get(rule["kind"]) or {}
                    if gk.get("icon"):
                        find.append({"lv": "info", "code": "symbology.two-sources", "k": "icon",
                                     "text": f"geo.yaml kinds.{rule['kind']} also names an icon ({gk['icon']}). The package's is the one drawn."})
            reach = {"paints": it.get("paints")} if sec != "points" else {"tools": [f"{it['label']} tool"] if rule.get("kind") else []}
            on = ["Atlas", "Streets"] if sec != "points" else ["Atlas", *(["Geo tools"] if rule.get("kind") else []), *(["Aspect chips"] if rule.get("role") else [])]
            pane(f"x:{letter}/{k}", f"atlas-{sec}", kind, it["label"], f, k, rule, s, reach, on, special=special, find=find, token=rule.get("icon", ""),
                 own=own, opts={"groups": [[g, g] for g in merged_groups(root)]}, extra={**ex, "pv": "map", "land": atl["land"]})
    return out


def declared() -> dict:
    """{file: the keys its pane draws}: what a rule that does not exist yet (a new badge) is drawn from."""
    return {n: [{x: d[x] for x in ("k", "h", "kind", "sec", "always", "step", "unit", "plain", "text", "default") if x in d}
                | ({"opts": [list(o) for o in d["opts"]]} if isinstance(d.get("opts"), list) else {}) for d in _drawn(f.desc)]
            for n, f in FILES.items()}


# ---- the small readers the panes use --------------------------------------------------------------------------------------

def _hint_index(root, position: str) -> int:
    rows = _load(root, layout.HINTS).get("hints") or []
    return next((i for i, h in enumerate(rows) if isinstance(h, dict) and h.get("match") == {"position": position} and "thumb" in (h.get("set") or {})), -1)


def _thumb_token(root, position: str) -> str:
    rows = _load(root, layout.HINTS).get("hints") or []
    i = _hint_index(root, position)
    return re.sub(r"^icons/|\.svg$", "", str(rows[i]["set"]["thumb"])) if i >= 0 else ""


def _rarity_names(wiki, name: str) -> list[dict]:
    return _names(wiki, [b for b in wiki.listed if name in rarity.facet(wiki, b)])


def _fits(wiki) -> dict:
    try:
        return badges._fits(wiki)
    except Exception:
        return {}


def _shipped(aid: str) -> bool:
    doc = yaml.safe_load(archetypes.SHIPPED.read_text(encoding="utf-8")) if archetypes.SHIPPED.is_file() else {}
    return isinstance(doc, dict) and aid in doc


def _sign(s: dict) -> dict:
    k = next(x for x in archetypes.SIGNS if x in s)
    v = s[k]
    if k == "wikidata" and isinstance(v, dict):
        v = "; ".join(f"{p}: {', '.join(q) if isinstance(q, list) else q}" for p, q in v.items())
    elif isinstance(v, list):
        v = " or ".join(map(str, v))
    return {"k": k, "v": str(v), "more": " · ".join(x for x in (f"to {s['to']}" if s.get("to") else "", f"at least {s['min']}" if s.get("min") else "",
                                                               f"= {s['value']}" if s.get("value") else "") if x), "w": s.get("weight", 1), "raw": s}


def _roles(root) -> list[str]:
    try:
        conf = gconf.load(root)
    except (ValueError, OSError, SystemExit):
        conf = {"roles": {}}
    return sorted({*aspects.ICONS, *conf.get("roles", {})} - {"label"})


def gconf_kinds(root) -> dict:
    try:
        return gconf.load(root).get("kinds") or {}
    except (ValueError, OSError, SystemExit):
        return {}


def merged_groups(root) -> dict:
    return atlasstyle.load(root).get("groups") or {}
