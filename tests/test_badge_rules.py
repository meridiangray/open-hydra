"""Badge rules: the structured `when:` form, the older `title:`/`ongoing:`, the archive's badges.yaml, and saving."""
import re

import pytest
import yaml

from hydra.archive import layout
from hydra.wiki import site
from hydra.wiki.views import pagectx
from hydra.wiki.look import badges, symbology, symrules
from test_wiki import dynasty

OLD = {   # the regexes the built-in rules were written as, before they became `when:`
    "king": r"^(?:founder and first )?king\b", "ruler": r"\bimam\b|\bruler of\b|\bsovereign\b",
    "crown": r"\bcrown prince\b(?!(?:'s)?\s+(?:court|office))", "governor": r"\b(?:governor|viceroy|emir)\b",
    "minister": r"\bminist(?:er|ry)\b", "ambassador": r"\b(?:ambassador|envoy)\b",
    "security": r"intelligence|national guard|commander|forces|defen[cs]e|security|air force|\barmy\b",
    "air": r"air force|air base|aviator|\bpilot\b|air operations", "guard": r"national guard",
    "land": r"land forces|ground forces|\barmy\b|armou?red|infantry", "navy": r"\bnavy\b|naval",
    "energy": r"petroleum|\boil\b|energy|mineral", "aviation": r"astronaut|space|aviation|aviator|airlines",
    "finance": r"\bbank|financ|investor|investment|holding|stakeholder",
    "media": r"media|broadcast|television|newspaper|marketing group|\bpress\b|publish",
    "sport": r"football|\bsports?\b|olympic|athlete|equestrian|racer|jumper|esports",
    "academia": r"universit|professor|educat|academic|\bschool\b|student union",
    "arts": r"\bpoet\b|photographer|designer|artist|composer|fashion|jewel|\bwriter\b|novelist",
    "philan": r"philanthrop|charit|foundation|relief|red crescent|welfare society|humanitarian",
    "business": r"businessman|business|chairman|company|entrepreneur|corporat",
}
TEXTS = ["Minister of Defence", "Ministry of Tests", "King of Saudi Arabia", "Founder and First King", "Kingdom builder", "Crown Prince",
         "Crown Prince's Court adviser", "Deputy Crown Prince", "Imam of Najd", "Governor of Riyadh", "Emirate of Sharjah", "Special Envoy",
         "Commander of the National Guard", "Chief of Air Force Staff", "Army pilot", "Armoured corps", "Naval attache", "Navy",
         "Petroleum engineer", "Boiler maker", "oil trader", "Aerospace", "Airlines CEO", "Bank of Tests", "Banker", "Banking", "Multimedia",
         "Press officer", "Compress", "Sports federation", "Esports", "University lecturer", "Schoolmaster", "School", "Poet", "Poetry",
         "Writer", "Jewellery maker", "Red Crescent", "Businessman", "Business school", "Corporation", "Holding company", "Sovereign of X"]


def rules(given=None, base=None):
    return badges.RuleSet(given, True, base)


def facts(**kw):
    return {"posts": [], "other": [], "ongoing": False, "notes": "", "fields": {}, "fits": set(), **kw}


def test_defaults_match_the_regexes_they_replaced():
    rs = rules()
    assert set(OLD) <= set(rs.rules)
    for key, rx in OLD.items():
        rx = re.compile(rx, re.I)
        when = rs.cond[key][0]
        for t in TEXTS:
            if rs.rules[key]["group"] == "role":
                assert any(c.post(t) for c in when) == bool(rx.search(t)), (key, t)
            else:
                assert any(c.page(facts(posts=[t])) for c in when) == bool(rx.search(t)), (key, t, "title")
                assert any(c.page(facts(other=[t])) for c in when) == bool(rx.search(t)), (key, t, "occupation")


def fires(spec, f, group="industry"):
    rs = rules({"x": {"label": "X", "group": group, **spec}})
    when, exc = rs.cond["x"]
    return any(c.page(f) for c in when) and not any(c.page(f) for c in exc)


def test_each_condition_method():
    assert fires({"when": [{"in": "title", "has": ["minister", "Chief of Staff"]}]}, facts(posts=["chief  of staff to X"]))
    assert not fires({"when": [{"in": "title", "has": ["mini"]}]}, facts(posts=["Minister"]))              # whole words
    assert fires({"when": [{"in": "title", "has": ["universit*"]}]}, facts(posts=["University of X"]))     # * is a prefix
    assert fires({"when": [{"in": "title", "starts": ["king"]}]}, facts(posts=["King of X"]))
    assert not fires({"when": [{"in": "title", "starts": ["king"]}]}, facts(posts=["Brother of the King"]))
    assert fires({"when": [{"in": "occupation", "has": ["poet"]}]}, facts(other=["Poet"]))
    assert not fires({"when": [{"in": "occupation", "has": ["poet"]}]}, facts(posts=["Poet"]))
    assert fires({"when": [{"in": "notes", "has": ["Roles as recorded"]}]}, facts(notes="Roles as recorded: x"))
    assert fires({"when": [{"in": "field", "field": "position", "has": ["judge"]}]}, facts(fields={"position": ["Chief Judge"]}))
    assert not fires({"when": [{"in": "field", "field": "title", "has": ["judge"]}]}, facts(fields={"position": ["Judge"]}))
    assert fires({"when": [{"open_post": True}]}, facts(ongoing=True)) and not fires({"when": [{"open_post": True}]}, facts())
    assert fires({"when": [{"archetype": "embassy"}]}, facts(fits={"embassy"}))
    assert not fires({"when": [{"archetype": "embassy"}]}, facts(fits={"other"}))
    assert fires({"when": [{"pattern": r"^dr\b", "in": "notes"}]}, facts(notes="Dr Who"))
    assert fires({"when": [{"in": "notes", "has": ["a"]}, {"open_post": True}]}, facts(ongoing=True))       # any one


def test_except_blocks():
    spec = {"when": [{"in": "title", "has": ["judge"]}], "except": [{"in": "title", "has": ["acting judge"]}]}
    assert fires(spec, facts(posts=["Judge"]))
    assert not fires(spec, facts(posts=["Acting judge"]))
    spec = {"when": [{"in": "title", "has": ["judge"]}], "except": [{"in": "notes", "has": ["disputed"]}]}
    assert not fires(spec, facts(posts=["Judge"], notes="disputed"))
    role = rules({"j": {"label": "J", "group": "role", "when": [{"in": "title", "has": ["judge"]}],
                        "except": [{"in": "title", "has": ["acting judge"]}]}})
    assert role.post_role("Judge") == "j" and role.post_role("Acting Judge") is None


def test_legacy_title_and_ongoing_are_patterns_and_open_posts():
    rs = rules({"j": {"label": "J", "group": "role", "title": r"\bjudge\b"}, "s": {"label": "S", "group": "service", "title": "spy"},
                "o": {"label": "O", "group": "role", "ongoing": True}})
    assert rs.rules["j"]["when"] == [{"pattern": r"\bjudge\b", "in": "title"}]
    assert rs.rules["s"]["when"] == [{"pattern": "spy", "in": "title"}, {"pattern": "spy", "in": "occupation"}]
    assert rs.rules["o"]["when"] == [{"open_post": True}]
    assert rs.post_role("Chief Judge") == "j" and rs.post_role("Nothing") is None
    assert badges.describe(rs.rules["j"]) == r"Pattern (advanced) in post titles: \bjudge\b"
    assert badges.describe(rs.rules["o"]) == "Holds a post with no end date"
    assert badges.describe(rules().rules["minister"]) == "Post title mentions minister, ministry"


def test_layers_and_validation():
    base = {"minister": {"label": "Secretary"}, "judge": {"label": "Judge", "group": "role", "when": [{"in": "title", "has": ["judge"]}]}}
    rs = rules({"judge": {"label": "Justice"}}, base)
    assert rs.rules["minister"]["label"] == "Secretary" and rs.source["minister"] == "archive"
    assert rs.rules["judge"]["label"] == "Justice" and rs.source["judge"] == "wiki.yaml"
    assert rs.rules["judge"]["when"] == [{"in": "title", "has": ["judge"]}]
    rs = rules({"minister": {"title": "x"}}, {"minister": {"when": [{"in": "title", "has": ["a"]}]}})
    assert rs.rules["minister"]["when"] == [{"pattern": "x", "in": "title"}]
    for bad, msg in [({"when": [{"in": "title"}]}, "has:"), ({"when": [{"in": "title", "has": []}]}, "list of words"),
                     ({"when": [{"in": "colour", "has": ["a"]}]}, "`in:`"), ({"when": [{"pattern": "("}]}, "regular expression"),
                     ({"when": [{"in": "field", "has": ["a"]}]}, "names the field"), ({"when": []}, "list of conditions"),
                     ({"group": "role"}, "say when it applies"), ({"when": [{"open_post": True}], "title": "x"}, "not both"),
                     ({"when": [{"in": "notes", "starts": ["a"]}]}, "starts"), ({"group": "pirates", "title": "x"}, "group")]:
        with pytest.raises(ValueError, match=msg):
            rules({"x": {"label": "X", **bad}})


def test_dynasty_badges_are_unchanged(tmp_path):
    w = site.Wiki(dynasty(tmp_path))
    got = {w.title(b): badges.derive(w, p, pagectx.Ctx(w, None, p)) for b, p in w.pages.items() if p["schema"] == "Person"}
    assert got["Old King"] == ["minister"] and got["Amir One"] == ["minister"]
    assert got["The Queen"] == [] and got["Amira Two"] == []


def test_archive_file_and_saving(tmp_path):
    root = dynasty(tmp_path)
    said = symrules.set_(root, "badges", "judge", {"label": "Judge", "group": "role", "icon": "crown", "when": [{"in": "notes", "has": ["Testa"]}]})
    assert "judge" in said
    doc = yaml.safe_load((root / layout.BADGES).read_text(encoding="utf-8"))
    assert doc["judge"]["when"] == [{"in": "notes", "has": ["Testa"]}]
    w = site.Wiki(root)
    assert w.reg.badges.source["judge"] == "archive"
    old = next(p for p in w.pages.values() if p["title"] == "Old King")
    assert "judge" in badges.derive(w, old, pagectx.Ctx(w, None, old))
    assert any(b["key"] == "judge" and b["pages"] == 1 and b["rule"] == "Notes mention Testa" for b in symbology.model(w)["badges"])
    symrules.set_(root, "badges", "minister", "icon", "star")                    # a default rule: only the key changed is written
    assert yaml.safe_load((root / layout.BADGES).read_text(encoding="utf-8"))["minister"]["icon"] == "star"
    assert site.Wiki(root).reg.badges.rules["minister"]["icon"] == "star"
    symrules.set_(root, "badges", "judge")                                       # Reset: the archive's rule goes
    assert "judge" not in yaml.safe_load((root / layout.BADGES).read_text(encoding="utf-8"))


def test_saving_refuses_bad_rules(tmp_path):
    root = dynasty(tmp_path)
    for edits, msg in [({"label": "X", "when": [{"in": "title"}]}, "has:"), ({"label": "X"}, "say when"),
                       ({"label": "X", "icon": "nonesuch", "when": [{"open_post": True}]}, "no icon"),
                       ({"label": "X", "when": [{"archetype": "nonesuch"}]}, "no archetype"), ({"label": "X", "nonesuch": 1}, "no key")]:
        with pytest.raises(ValueError, match=msg):
            symrules.set_(root, "badges", "x", edits)
    with pytest.raises(ValueError, match="lowercase"):
        symrules.set_(root, "badges", "Bad Key", {"label": "X", "when": [{"open_post": True}]})
    (root / "wiki.yaml").write_text("badge_rules:" + chr(10) + "  judge: {label: J, group: role, title: judge}" + chr(10), encoding="utf-8")
    with pytest.raises(ValueError, match="wiki.yaml badge_rules also sets"):
        symrules.set_(root, "badges", "judge", {"label": "X", "when": [{"open_post": True}]})
    assert not (root / layout.BADGES).exists()


def test_hint_badges_draw_with_the_derived_ones_in_the_rail_the_circles_and_the_chips(tmp_path):
    from hydra.wiki.views import chips
    w = site.Wiki(dynasty(tmp_path))
    b, p = next((b, p) for b, p in w.pages.items() if w.title(b) == "Old King")
    p = {**p, "badges": ["crown-rank", "user", "flag-sa"], "badge": "crown-rank"}
    c = pagectx.Ctx(w, None, p)
    shown = badges.shown(w, p, c)
    assert [x["key"] for x in shown] == ["minister", "crown-rank"] and shown[1]["group"] == "hint" and shown[1]["label"] == "Crown rank"
    assert "k-crown-rank" in badges.rail(w, p, c) and "k-crown-rank" in badges.circles(w, p, c) and "k-minister" in badges.rail(w, p, c)
    assert [ch.text for ch in chips.derived(w, None, p, c)] == ["Minister", "Crown rank"]
    assert [x["key"] for x in badges.shown(w, {**p, "badges": [], "badge": None}, c)] == ["minister"]


def test_every_role_icon_the_shipped_geo_rules_name_is_in_the_library():
    import yaml
    from hydra.archive import resources
    doc = yaml.safe_load((resources.TEMPLATE / ".hydra" / "rules" / "geo.yaml").read_text(encoding="utf-8"))
    icons = resources.TEMPLATE / ".hydra" / "resources" / "icons"
    missing = [(k, v["icon"]) for k, v in (doc.get("roles") or {}).items() if v.get("icon") and not (icons / f"{v['icon']}.svg").is_file()]
    assert missing == []


def test_symbology_sets_no_link_colour_or_mark():
    assert sorted(symrules.FILES) == ["archetypes", "atlas-areas", "atlas-lines", "atlas-points", "badges", "hints", "positions", "types"]
    with pytest.raises(ValueError):
        symrules.set_("/nowhere", "link-colour", "Ownership", "colour", "#112233")


def test_a_bare_icon_name_finds_the_librarys_tabler_file(tmp_path):
    from hydra.wiki.look import icons
    root = dynasty(tmp_path)
    assert icons.svg(root, "plane-departure").startswith("<svg") and icons.svg(root, "no-such-icon-xyz") == ""
