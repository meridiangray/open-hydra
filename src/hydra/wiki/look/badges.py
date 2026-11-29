"""badges.py — badges worked out from what a page's records say, so no rule has to be written per person.

A person's dated posts and occupations are already in the archive (Occupancy edges to Position pages, and
`position` values). A badge is a rule over those titles and a few other facts:

    now          holds a post with no end date and no death recorded
    king, ruler, crown, governor, minister, ambassador, security      from a post's title (first that fits)
    air, land, navy, guard       service branch, from any title or occupation
    business, finance, energy, media, sport, aviation, academia, arts, philan      industry, the same way

The rules below are the starting set, and name no archive's own bodies or clubs. Three layers, each over the last:
DEFAULTS, then the archive's `.hydra/rules/badges.yaml` (what the Symbology page writes), then wiki.yaml `badge_rules:`.
All use one format, a mapping of badge key to rule; `key: null` drops a rule, and a rule naming a key already there
changes only what it says (a new `when:` replaces the old conditions):

    judge:
      label: Judge
      group: role                       # role (first matching role rule per post), service or industry
      icon: scale                       # a file name under resources/icons/
      tip: Sat as a judge
      when:                             # any one of these fires the badge
        - {in: title, has: [judge, magistrate]}
      except:                           # optional: none of these may hold
        - {in: title, has: [acting judge]}

A condition is one of (the Symbology page's labels in quotes):

    {in: title, has: [words]}               "Post title mentions"      whole words or phrases, any case
    {in: title, starts: [words]}            "Post title starts with"
    {in: occupation, has: [words]}          "Occupation mentions"      the page's `position` values
    {in: notes, has: [words]}               "Notes mention"            the page's notes
    {in: field, field: prop, has: [words]}  "A field says"             any infobox field, by property name
    {open_post: true}                       "Holds a post with no end date"   (and no death recorded)
    {archetype: id}                         "Fits an archetype"        see archetypes.py
    {pattern: regex, in: title|occupation|notes}   "Pattern (advanced)"   the only place a regular expression appears

In a word, `*` stands for any letters: `universit*` is a prefix, `*media*` is anywhere in a word. Still accepted:
`title: <regex>` (a Pattern over post titles, and over occupations too in a service or industry rule) and
`ongoing: true` (an open post). `hydra-ctl wiki <archive> badges` lists the rules as sentences and how many pages
each reaches.
"""
from __future__ import annotations

import re
from pathlib import Path
from hydra.machine import packages
from hydra.shape import archetypes
from hydra.archive import layout, rulekeys as rk, yamlcache
from hydra.wiki.look import icons
from hydra.wiki.views import pagectx

GROUPS = ("role", "service", "industry")
ROLE_TONE = {"now": "ok", "king": "c", "ruler": "c", "crown": "c"}
GROUP_TONE = {"role": "c", "service": "d", "industry": ""}
# the keys of a rule, described once (archive/rulekeys.py): the Symbology page draws its pane from this; READS and KEYS come from it
DESC = {"*": [rk.key("label", "name"), rk.key("icon", "icon"),
             rk.key("group", "enum", "Group", "Badge", opts=[(g, g.capitalize()) for g in GROUPS], always=True),
             rk.key("tip", "text", "Tip", "Badge"), rk.key("short", "text", "Short", "Badge"),
             rk.key("when", "terms", "When", "Match", always=True), rk.key("except", "terms", "Except", "Match"),
             rk.key("title", "hidden"), rk.key("ongoing", "hidden")]}      # title and ongoing: the older spellings, still read
READS = rk.reads(DESC)
KEYS = set(READS["*"])
METHOD_KEYS = ("title", "ongoing", "when")
KEY_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")
IN = ("title", "occupation", "notes")

# method id -> the label a person reads
METHODS = {
    "title-has": "Post title mentions",
    "title-starts": "Post title starts with",
    "occupation-has": "Occupation mentions",
    "notes-has": "Notes mention",
    "field-has": "A field says",
    "open-post": "Holds a post with no end date",
    "archetype": "Fits an archetype",
    "pattern": "Pattern (advanced)",
}


def _sub(*words: str) -> list[str]:
    """Words matched anywhere inside a word (`*w*`), as the old substring rules did."""
    return [f"*{w}*" for w in words]


def _both(*words: str) -> list[dict]:
    """The same words in a post's title and in an occupation (service and industry rules read both)."""
    return [{"in": "title", "has": list(words)}, {"in": "occupation", "has": list(words)}]


DEFAULTS: dict[str, dict] = {
    "now":        {"label": "In office", "group": "role", "icon": "tabler-circle-dot", "when": [{"open_post": True}],
                   "tip": "Holds a post with no recorded end date"},
    "king":       {"label": "King", "group": "role", "icon": "tabler-crown",
                   "when": [{"in": "title", "starts": ["king", "founder and first king"]}], "tip": "Monarch / King"},
    "ruler":      {"label": "Ruler", "group": "role", "icon": "tabler-building-castle",
                   "when": [{"in": "title", "has": ["imam", "ruler of", "sovereign"]}], "tip": "Ruler (Imam / Emir / Sovereign)"},
    "crown":      {"label": "Crown prince", "group": "role", "icon": "tabler-crown",
                   "when": [{"pattern": r"\bcrown prince\b(?!(?:'s)?\s+(?:court|office))", "in": "title"}],
                   "tip": "Was crown prince or deputy crown prince"},
    "governor":   {"label": "Governor", "group": "role", "icon": "tabler-building-community",
                   "when": [{"in": "title", "has": ["governor", "viceroy", "emir"]}], "tip": "Held a governorship or emirate"},
    "minister":   {"label": "Minister", "group": "role", "icon": "tabler-building-arch",
                   "when": [{"in": "title", "has": ["minister", "ministry"]}], "tip": "Held a ministry"},
    "ambassador": {"label": "Ambassador", "group": "role", "icon": "tabler-flag",
                   "when": [{"in": "title", "has": ["ambassador", "envoy"]}], "tip": "Served as an ambassador"},
    "security":   {"label": "Military", "group": "role", "icon": "tabler-shield-chevron",
                   "when": [{"in": "title", "has": _sub("intelligence", "national guard", "commander", "forces", "defence", "defense",
                                                        "security", "air force") + ["army"]}],
                   "tip": "Military or intelligence command"},
    "air":        {"label": "Air force", "group": "service", "icon": "tabler-plane",
                   "when": _both(*_sub("air force", "air base", "aviator"), "pilot", "*air operations*"),
                   "tip": "Air Force / aviation service"},
    "guard":      {"label": "National Guard", "group": "service", "icon": "tabler-shield-check", "when": _both(*_sub("national guard")),
                   "tip": "National Guard"},
    "land":       {"label": "Land forces", "group": "service", "icon": "tabler-swords",
                   "when": _both(*_sub("land forces", "ground forces"), "army", *_sub("armored", "armoured", "infantry")),
                   "tip": "Land forces / army service"},
    "navy":       {"label": "Navy", "group": "service", "icon": "tabler-anchor", "when": _both("navy", "*naval*"), "tip": "Naval service"},
    "energy":     {"label": "Energy", "group": "industry", "icon": "tabler-bolt",
                   "when": _both(*_sub("petroleum"), "oil", *_sub("energy", "mineral")), "tip": "Oil, energy or minerals"},
    "aviation":   {"label": "Aviation", "group": "industry", "icon": "tabler-plane-departure",
                   "when": _both(*_sub("astronaut", "space", "aviation", "aviator", "airlines")), "tip": "Aviation or spaceflight"},
    "finance":    {"label": "Finance", "group": "industry", "icon": "tabler-coin",
                   "when": _both("bank*", *_sub("financ", "investor", "investment", "holding", "stakeholder")),
                   "tip": "Finance, banking or investment"},
    "media":      {"label": "Media", "group": "industry", "icon": "tabler-news",
                   "when": _both(*_sub("media", "broadcast", "television", "newspaper", "marketing group"), "press", "*publish*"),
                   "tip": "Media, press or broadcasting"},
    "sport":      {"label": "Sport", "group": "industry", "icon": "tabler-trophy",
                   "when": _both("sport", "sports", *_sub("football", "olympic", "athlete", "equestrian", "racer", "jumper", "esports")),
                   "tip": "Sport administration or competition"},
    "academia":   {"label": "Academia", "group": "industry", "icon": "tabler-school",
                   "when": _both(*_sub("universit", "professor", "educat", "academic"), "school", "*student union*"),
                   "tip": "Academia or education"},
    "arts":       {"label": "Arts", "group": "industry", "icon": "tabler-palette",
                   "when": _both("poet", *_sub("photographer", "designer", "artist", "composer", "fashion", "jewel"), "writer", "*novelist*"),
                   "tip": "Arts, poetry, photography or design"},
    "philan":     {"label": "Philanthropy", "group": "industry", "icon": "tabler-heart-handshake",
                   "when": _both(*_sub("philanthrop", "charit", "foundation", "relief", "red crescent", "welfare society", "humanitarian")),
                   "tip": "Philanthropy or charitable foundations"},
    "business":   {"label": "Business", "group": "industry", "icon": "tabler-chart-bar",
                   "when": _both(*_sub("businessman", "business", "chairman", "company", "entrepreneur", "corporat")),
                   "tip": "Business / corporate"},
}

RULES: dict[str, dict] = {}
ENABLED = True


_ROYAL = r"(?:crown\s+prince|king|queen|prince|princess|emir|sheikh|sultan|president)"
_NAME = r"[A-Z][\w'’-]*"


def _scrub(title: str) -> str:
    """A title without references to other people's offices or namesakes, so "adviser to King Salman",
    "named after Queen Rania" or "Sheikh Zayed University" is not read as that person's reign."""
    t = re.sub(r"\b(?:adviser|advisor|aide|assistant|secretary)\s+(?:to|at|of)\b[^;,]*", " ", title or "", flags=re.I)
    t = re.sub(rf"\b(?:named (?:for|after))\s+{_ROYAL}\b[^;,]*", " ", t, flags=re.I)
    t = re.sub(rf"\b{_ROYAL}\s+{_NAME}(?:\s+(?:bin|ibn|bint|al[-\s])\s*{_NAME})*(?:\s+{_NAME})*", " ", t, flags=re.I)
    return re.sub(r"\s{2,}", " ", t).strip()


# ---------------------------------------------------------------------------------------------- conditions

def words_rx(words: list[str], starts: bool = False) -> re.Pattern:
    """Words and phrases as one case-insensitive, word-bounded regex. `*` inside a word is any letters."""
    parts = []
    for w in words:
        segs = [r"\s+".join(re.escape(x) for x in s.split()) for s in w.strip().split("*")]
        parts.append(r"\w*".join(segs))
    return re.compile(("^" if starts else r"(?<!\w)") + "(?:" + "|".join(parts) + r")(?!\w)", re.I)


def method_of(c: dict) -> str:
    if "open_post" in c:
        return "open-post"
    if "archetype" in c:
        return "archetype"
    if "pattern" in c:
        return "pattern"
    if "starts" in c:
        return "title-starts"
    return {"title": "title-has", "occupation": "occupation-has", "notes": "notes-has", "field": "field-has"}[c["in"]]


def _words(v, where: str) -> list[str]:
    v = [v] if isinstance(v, str) else v
    if not isinstance(v, list) or not v or not all(isinstance(w, (str, int, float)) and str(w).strip() for w in v):
        raise ValueError(f"{where}: give a list of words or phrases")
    return [" ".join(str(w).split()) for w in v]


def check_cond(c, where: str) -> dict:
    """One condition in its canonical form, or a ValueError saying what is wrong with it."""
    if not isinstance(c, dict):
        raise ValueError(f"{where}: a condition is a mapping like {{in: title, has: [minister]}}")
    known = {"in", "has", "starts", "field", "open_post", "archetype", "pattern"}
    if bad := set(c) - known:
        raise ValueError(f"{where}: unknown key(s) {sorted(bad)}; a condition uses {sorted(known)}")
    if "open_post" in c:
        if c["open_post"] is not True or len(c) > 1:
            raise ValueError(f"{where}: `open_post: true` stands alone")
        return {"open_post": True}
    if "archetype" in c:
        if not isinstance(c["archetype"], str) or not c["archetype"].strip() or len(c) > 1:
            raise ValueError(f"{where}: `archetype:` is one archetype id")
        return {"archetype": c["archetype"].strip()}
    if "pattern" in c:
        where_in = c.get("in", "title")
        if where_in not in IN or set(c) - {"pattern", "in"}:
            raise ValueError(f"{where}: a pattern reads `in:` one of {IN}")
        try:
            re.compile(str(c["pattern"]))
        except re.error as e:
            raise ValueError(f"{where}: the pattern is not a valid regular expression: {e}")
        return {"pattern": str(c["pattern"]), "in": where_in}
    src = c.get("in")
    if src not in (*IN, "field"):
        raise ValueError(f"{where}: `in:` is one of {(*IN, 'field')}, or give open_post, archetype or pattern")
    if src == "field":
        if not isinstance(c.get("field"), str) or not c["field"].strip():
            raise ValueError(f"{where}: `in: field` names the field: {{in: field, field: position, has: [...]}}")
    elif "field" in c:
        raise ValueError(f"{where}: `field:` goes with `in: field`")
    if ("has" in c) == ("starts" in c):
        raise ValueError(f"{where}: give `has:` or `starts:` (a list of words)")
    if "starts" in c and src != "title":
        raise ValueError(f"{where}: `starts:` reads post titles (`in: title`)")
    out = {"in": src}
    if src == "field":
        out["field"] = c["field"].strip()
    key = "has" if "has" in c else "starts"
    out[key] = _words(c[key], f"{where}: {key}")
    return out


def cond_text(c: dict) -> str:
    """A condition as a person reads it: "Post title mentions minister, ministry"."""
    m = method_of(c)
    label = METHODS[m]
    if m == "open-post":
        return label
    if m == "archetype":
        return f"Fits the archetype {c['archetype']}"
    if m == "pattern":
        what = {"title": "post titles", "occupation": "occupations", "notes": "notes"}[c["in"]]
        return f"{label} in {what}: {c['pattern']}"
    ws = ", ".join(c.get("has") or c.get("starts"))
    return f"{label} {c['field']}: {ws}" if m == "field-has" else f"{label} {ws}"


def describe(rule: dict) -> str:
    out = "; or ".join(cond_text(c) for c in rule.get("when") or ())
    if rule.get("except"):
        out += " — except " + "; or ".join(cond_text(c) for c in rule["except"])
    return out


def normalize(spec: dict, group: str, where: str) -> tuple[list[dict], list[dict]]:
    """(when, except) of a rule spec: `when:`, or the older `title:` and `ongoing:` read as conditions."""
    if "when" in spec:
        if "title" in spec or "ongoing" in spec:
            raise ValueError(f"{where}: give `when:` or the older `title:`/`ongoing:`, not both")
        when = spec["when"]
        if not isinstance(when, list) or not when:
            raise ValueError(f"{where}: `when:` is a list of conditions")
        when = [check_cond(c, f"{where}: when[{i}]") for i, c in enumerate(when)]
    else:
        when = []
        if spec.get("title"):
            when += [check_cond({"pattern": str(spec["title"]), "in": s}, f"{where}: title")
                     for s in (("title",) if group == "role" else ("title", "occupation"))]
        if spec.get("ongoing"):
            when.append({"open_post": True})
        if not when:
            raise ValueError(f"{where}: say when it applies: `when:` (a list of conditions), or `title:` (a regular expression), or `ongoing: true`")
    exc = spec.get("except") or []
    if not isinstance(exc, list):
        raise ValueError(f"{where}: `except:` is a list of conditions")
    return when, [check_cond(c, f"{where}: except[{i}]") for i, c in enumerate(exc)]


class _Cond:
    """A condition ready to run. `post(t)` reads one post title; `page(f)` reads everything about a page."""

    def __init__(self, c: dict):
        self.c, self.m = c, method_of(c)
        if self.m in ("title-has", "occupation-has", "notes-has", "field-has"):
            self.rx = words_rx(c["has"])
        elif self.m == "title-starts":
            self.rx = words_rx(c["starts"], starts=True)
        elif self.m == "pattern":
            self.rx = re.compile(c["pattern"], re.I)
        self.on_post = self.m in ("title-has", "title-starts") or (self.m == "pattern" and c["in"] == "title")

    def post(self, t: str) -> bool:
        return self.on_post and bool(self.rx.search(t))

    def page(self, f: dict) -> bool:
        m = self.m
        if self.on_post:
            return any(self.rx.search(t) for t in f["posts"])
        if m == "open-post":
            return f["ongoing"]
        if m == "archetype":
            return self.c["archetype"] in f["fits"]
        src = "field" if m == "field-has" else self.c["in"] if m == "pattern" else m.split("-")[0]
        if src == "occupation":
            return any(self.rx.search(t) for t in f["other"])
        if src == "notes":
            return bool(self.rx.search(f["notes"]))
        return any(self.rx.search(v) for v in f["fields"].get(self.c["field"], ()))


class RuleSet:
    """The derived-badge rule table: DEFAULTS, the archive's badges.yaml (`base`), then wiki.yaml `badge_rules:` (`given`)."""

    def __init__(self, given: dict | None = None, enabled=True, base: dict | None = None):
        rules = {k: {**v, "when": [dict(c) for c in v["when"]]} for k, v in DEFAULTS.items()}
        self.source = {k: "default" for k in rules}
        for layer, name, src in ((base, ".hydra/rules/badges.yaml", "archive"), (given, "wiki.yaml badge_rules", "wiki.yaml")):
            self._layer(rules, layer, name, src)
        self.rules: dict[str, dict] = {}
        self.cond: dict[str, tuple[list[_Cond], list[_Cond]]] = {}
        for key, r in rules.items():
            where = f"{self._where.get(key, 'badge_rules')}: {key}"
            when, exc = normalize(r, r["group"], where)
            self.rules[key] = {k: v for k, v in r.items() if k not in METHOD_KEYS and k != "except"} | {"when": when, "except": exc}
            self.cond[key] = ([_Cond(c) for c in when], [_Cond(c) for c in exc])
        self.enabled = enabled is not False
        self.uses_archetype = any(c.m == "archetype" for w, e in self.cond.values() for c in (*w, *e))

    _where: dict = {}

    def _layer(self, rules, given, name, src):
        if given is not None and not isinstance(given, dict):
            raise ValueError(f"{name}: must be a mapping of badge key to rule")
        self._where = getattr(self, "_where", {}) or {}
        self._where = dict(self._where)
        for key, spec in (given or {}).items():
            key = str(key)
            if spec is None:
                rules.pop(key, None)
                self.source.pop(key, None)
                continue
            if not isinstance(spec, dict):
                raise ValueError(f"{name}: {key}: a mapping with label, group, icon, when ...")
            if bad := set(spec) - KEYS:
                raise ValueError(f"{name}: {key}: unknown key(s) {sorted(bad)}; known: {sorted(KEYS)}")
            if spec.get("group", rules.get(key, {}).get("group", "role")) not in GROUPS:
                raise ValueError(f"{name}: {key}: group is one of {GROUPS}")
            base = rules.get(key, {"group": "role", "label": key.replace("_", " ").capitalize()})
            if any(k in spec for k in METHOD_KEYS):          # a new way of matching replaces the old one
                base = {k: v for k, v in base.items() if k not in METHOD_KEYS}
            rules[key] = {**base, **spec}
            self.source[key] = src
            self._where[key] = name

    # ---- running

    def tone(self, key: str) -> str:
        return ROLE_TONE.get(key) or GROUP_TONE.get(self.rules[key]["group"], "")

    def _split(self, key):
        r = self.rules[key]
        when, exc = self.cond[key]
        return r["group"] == "role", when, exc

    def post_role(self, title: str) -> str | None:
        """The first role rule a post title fits."""
        t = _scrub(title)
        for k in self.rules:
            role, when, exc = self._split(k)
            if role and any(c.post(t) for c in when) and not any(c.post(t) for c in exc):
                return k
        return None

    def _post(self, t: str):
        """The role rule one (scrubbed) post title fits first, else None."""
        return next((k for k in self.rules if self._split(k)[0]
                     and any(x.post(t) for x in self.cond[k][0]) and not any(x.post(t) for x in self.cond[k][1])), None)

    def of_post(self, title: str):
        """The badge key a post earns by its own title (what its holders earn for holding it), else None."""
        return self._post(_scrub(title)) if self.enabled else None

    def derive(self, wiki, p, c) -> list[str]:
        """The badge keys a page earns, in rule order. Empty for anything but a person."""
        if not self.enabled or p["schema"] != c.reg.roles.PERSON:
            return []
        f = _facts(wiki, p, c, self.uses_archetype)
        got = set()
        for t in f["posts"]:                                 # each post is one role: the first rule that fits it
            k = self._post(t)
            if k:
                got.add(k)
        for k in self.rules:
            if k in got:
                continue
            role, when, exc = self._split(k)
            if any(x.page(f) for x in when if not (role and x.on_post)) and not any(x.page(f) for x in exc if not (role and x.on_post)):
                got.add(k)
        return [k for k in self.rules if k in got]


def configure(given: dict | None = None, enabled=True, base: dict | None = None) -> None:
    """The rules for the wiki being read (the module-level fallback registry)."""
    global ENABLED
    rs = RuleSet(given, enabled, base)
    RULES.clear()
    RULES.update(rs.rules)
    ENABLED = rs.enabled


def archive_rules(root) -> dict:
    """The archive's own rules (.hydra/rules/badges.yaml): a mapping of badge key to rule, {} when there is none."""
    f = Path(root) / layout.BADGES
    if not f.is_file():
        return {}
    doc = yamlcache.load(f)
    if doc is None:
        return {}
    if not isinstance(doc, dict):
        raise ValueError(f"{layout.BADGES}: a mapping of badge key to rule")
    return doc


def _fits(wiki) -> dict:
    """{body: [archetype ids it fits]}, measured once per wiki."""
    got = getattr(wiki, "_badge_fits", None)
    if got is None:
        defs = archetypes.definitions(wiki.root)
        got = archetypes.fits(archetypes.measure(wiki.root, wiki.pages, defs), defs) if defs else {}
        wiki._badge_fits = got
    return got


def _facts(wiki, p, c, archetype=False) -> dict:
    """What a rule can read of a person: post titles, occupations (both scrubbed), notes, fields, an open post, fits."""
    posts, other, ongoing = _texts(wiki, p, c)
    notes = p.get("notes") or ""
    fields = {}
    for box in p.get("infobox") or ():
        fields.setdefault(box["prop"], []).extend(str(v.get("value") or v.get("h") or "") for v in box.get("values") or ())
    return {"posts": [_scrub(t) for t in posts], "other": [_scrub(t) for t in other], "ongoing": ongoing,
            "notes": "\n".join(notes) if isinstance(notes, list) else str(notes), "fields": fields,
            "fits": set(_fits(wiki).get(p["body"], ())) if archetype else set()}


def _texts(wiki, p, c) -> tuple[list[str], list[str], bool]:
    """(post titles, occupations, holds an open post) for a person."""
    posts, other, ongoing = [], [], False
    dead = bool(c.first(p["body"], "deathDate"))
    for r in c.rels(p, c.reg.roles.TENURE, "source"):
        if r.get("other"):
            posts.append(wiki.title(r, qualified=False))
        if not r.get("endDate") and not dead:
            ongoing = True
    other += [str(v.get("value") or "") for v in c.values(p, "position")]
    return posts, other, ongoing


def derive(wiki, p, c) -> list[str]:
    """The badge keys a page earns, in rule order. Empty for anything but a person.
    Reads the page's own registry (`c.reg.badges`), so a collection's rules apply."""
    return c.reg.badges.derive(wiki, p, c)


def tone(key: str, reg=None) -> str:
    rules = (reg.badges.rules if reg is not None else RULES)
    return ROLE_TONE.get(key) or GROUP_TONE.get(rules[key]["group"], "")


def hints(wiki, p) -> list[dict]:
    """The hint badges a page holds (hints.yaml, a package's rules/badges.yaml: the parsed read's `badge` / `badges`) in the same
    shape as a derived rule: key, label, tip, group, icon. The domain badges, flags and tokens the archive hides are left out."""
    labels = {**packages.badge_labels(wiki.root), **pagectx.BADGES, **(wiki.conf_for(p).get("badges") or {})}      # a package's own name for its badge first
    out, seen = [], set()
    for token in [p.get("badge"), *(p.get("badges") or [])]:
        if not token or token in seen or token in icons.SCHEMA_TOKENS or token.startswith("flag-") or labels.get(token, True) is None:
            continue
        seen.add(token)
        out.append({"key": token, "label": str(labels.get(token) or token.replace("-", " ").capitalize()), "tip": "", "group": "hint", "icon": token})
    return out


def shown(wiki, p, c) -> list[dict]:
    """Every badge a page draws, once: the derived ones in rule order, then its hint badges (the one list rail and circles draw)."""
    conf = wiki.conf_for(p).get("derived_badges")
    limit = conf.get("max", 8) if isinstance(conf, dict) else 8
    got = [{"key": k, **{f: c.reg.badges.rules[k].get(f) or "" for f in ("label", "tip", "icon")}, "group": c.reg.badges.rules[k]["group"]}
           for k in c.reg.badges.derive(wiki, p, c)[:limit]]
    return got + [h for h in hints(wiki, p) if h["key"] not in {g["key"] for g in got}]


def rail(wiki, p, c) -> str:
    """The badges as a row of pills under the title: an icon, a short label, the rule's tooltip."""
    import html
    pills = [f"<span class='bd g-{b['group']} k-{html.escape(b['key'])}' title='{html.escape(b['tip'])}'>"
             f"{icons.svg(wiki.root, b['icon'], 16)}{html.escape(b['label'] or b['key'])}</span>" for b in shown(wiki, p, c)]
    return f"<div class=brail>{''.join(pills)}</div>" if pills else ""


def circles(wiki, p, c) -> str:
    """The badges as icon-only circles in their colour, in their own labelled section of the infobox under the portrait;
    the label is the tooltip."""
    import html
    dots = []
    for b in shown(wiki, p, c):
        tip = f"{b['label'] or b['key']}: {b['tip']}" if b["tip"] else (b["label"] or b["key"])
        dots.append(f"<span class='bdc g-{b['group']} k-{html.escape(b['key'])}' title='{html.escape(tip)}'>{icons.svg(wiki.root, b['icon'], 18)}</span>")
    if not dots:
        return ""
    return (f"<tr><td colspan=2 class=bdcs><div class=bdhead>Badges</div>"
            f"<div class=bdrow>{''.join(dots)}</div></td></tr>")
