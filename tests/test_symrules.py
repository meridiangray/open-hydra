"""The Symbology panes (wiki/look/symrules.py): each rule file's declared keys cover what its loader reads, the one writer
round-trips for every group, Override writes the archive's own file, Revert restores it, and the lint reports unknown keys."""
import subprocess
from pathlib import Path

import pytest
import yaml

from hydra.archive import layout, rulekeys
from hydra.checks import lint
from hydra.geo import atlasstyle
from hydra.machine import packages as P
from hydra.rarity import layer as rlayer
from hydra.shape import archetypes, rules as shape_rules
from hydra.wiki import site
from hydra.wiki.look import badges, icons, symbology, symrules
from test_wiki import dynasty

SHIPPED = Path(P.BUILTIN) / "hydra-atlas-standard-0.0.2.hydrapkg"


def yml(root, rel):
    return yaml.safe_load((Path(root) / rel).read_text(encoding="utf-8"))


# ---- the descriptions

def test_every_declared_key_has_a_known_kind_and_a_section_when_drawn():
    for name, f in symrules.FILES.items():
        for d in f.desc:
            assert d["kind"] in rulekeys.KINDS, (name, d["k"])
            if d["kind"] not in ("hidden", "name", "icon"):
                assert d["sec"], (name, d["k"])
    assert rulekeys.reads({"a.*": [rulekeys.key("x", "colour2", at=["l.f", "d.f"]), rulekeys.key("y", "text")]}) == \
        {"a.*": ("l", "d", "y"), "a.*.l": ("f",), "a.*.d": ("f",)}


def test_badge_descriptions_are_what_the_loader_reads():
    assert set(badges.READS["*"]) == {"label", "short", "group", "icon", "tip", "title", "ongoing", "when", "except"} == badges.KEYS
    assert {k for d in badges.DEFAULTS.values() for k in d} <= badges.KEYS


def test_archetype_descriptions_are_what_the_loader_reads():
    assert set(archetypes.READS["*"]) == {"label", "icon", "colour", "schema", "fit", "signs", "geometry", "multi", "osm", "aspect",
                                          "rarity", "rarity_reason", "show"}
    assert set(archetypes.READS["*.signs.*"]) == {*archetypes.SIGNS, "value", "to", "min", "weight"}
    shipped = yaml.safe_load(archetypes.SHIPPED.read_text(encoding="utf-8"))
    assert {k for d in shipped.values() for k in d} <= set(archetypes.READS["*"])


def test_rarity_description_is_what_an_entry_keeps():
    full = rlayer._entry("H-d4-x", 5, "person", "run", "why", [1], "wiki", "tabler:crown", "position")
    assert set(rlayer.READS["*"]) == set(full)


def test_position_and_hint_descriptions_match_the_strict_models():
    assert set(shape_rules.POSITION_KEYS) == set(lint.PositionModel.model_fields)
    assert set(rulekeys.names(shape_rules.HINT_DESC, "hints.*")) == set(lint.HintRule.model_fields)
    assert set(rulekeys.names(shape_rules.HINT_DESC, "hints.*.set")) == set(lint.SetModel.model_fields)
    assert set(icons.TYPE_DESC) == {"icons.*"}


def test_atlas_description_is_what_the_tables_use():
    pkg = yaml.safe_load((Path(__file__).parents[1] / "packages" / "atlas-standard" / "style" / "atlas.yaml").read_text(encoding="utf-8"))
    for table in (pkg, atlasstyle.builtin()):
        assert set(table) <= set(atlasstyle.READS[""])
        for sec in ("lines", "areas", "points"):
            used = {k for d in table.get(sec, {}).values() for k in d}
            assert used <= set(atlasstyle.READS[f"{sec}.*"]), (sec, used - set(atlasstyle.READS[f"{sec}.*"]))
        assert {k for d in table["lines"].values() for k in d.get("casing", {})} <= set(atlasstyle.READS["lines.*.casing"])
        assert {k for d in table["areas"].values() for m in ("light", "dark") for k in d[m]} <= set(atlasstyle.READS["areas.*.light"])
    assert set(atlasstyle.READS["lines.*"]) - {"label", "light", "dark", "width", "opacity", "casing", "dash", "atlas", "flavour"} == set()


def test_lint_reports_an_unknown_key_in_the_new_rule_files(tmp_path):
    root = tmp_path / "a"
    (root / ".hydra" / "rules").mkdir(parents=True)
    (root / layout.ATLAS_STYLE).write_text("lines:\n  road-a: {light: '#123456', glow: 3}\nsmudge: {}\n", encoding="utf-8")
    (root / layout.RARITY).write_text("H-d4-x: {level: 5, by: person, reason: r, mood: sad}\n", encoding="utf-8")
    got = {(x["file"], x["where"]) for x in lint._rule_keys(root)}
    assert (layout.ATLAS_STYLE, "lines.road-a.glow") in got and (layout.ATLAS_STYLE, "smudge") in got
    assert (layout.RARITY, "H-d4-x.mood") in got


# ---- the writer, for each group

def test_archetype_round_trip_override_and_reset(tmp_path):
    root = dynasty(tmp_path)
    symrules.set_(root, "archetypes", "tester", {"label": "Tester", "schema": ["Person"], "signs": [{"name": "king"}, {"prop": "gender"}],
                                                 "colour": "#112233", "fit": 50, "geometry": "point", "aspect": "seat"})
    mine = yml(root, archetypes.OWN)["tester"]
    assert mine["fit"] == 50 and mine["colour"] == "#112233" and mine["schema"] == ["Person"]
    assert archetypes.definitions(root)["tester"]["fit"] == 50
    symrules.set_(root, "archetypes", "tester", "fit", None)                       # a null removes the key: the default 60 again
    assert "fit" not in yml(root, archetypes.OWN)["tester"] and archetypes.definitions(root)["tester"]["fit"] == archetypes.FIT
    with pytest.raises(ValueError, match="fit"):
        symrules.set_(root, "archetypes", "tester", "fit", 500)
    shipped = next(iter(yaml.safe_load(archetypes.SHIPPED.read_text(encoding="utf-8"))))
    assert shipped not in (yml(root, archetypes.OWN) or {})
    symrules.override(root, "archetypes", shipped)                                    # the default rule copied into the archive's own file
    assert yml(root, archetypes.OWN)[shipped]["schema"]
    with pytest.raises(ValueError, match="already"):
        symrules.override(root, "archetypes", shipped)
    symrules.set_(root, "archetypes", shipped)                                        # Reset
    assert shipped not in yml(root, archetypes.OWN)


def test_position_round_trip(tmp_path):
    root = dynasty(tmp_path)
    symrules.set_(root, "positions", "Leader", {"titles": ["boss", "chief of chiefs"]})
    mine = yml(root, layout.POSITIONS)["positions"]["Leader"]
    assert "chief of chiefs" in mine["titles"]
    symrules.set_(root, "positions", "Leader", "outside", True)
    assert yml(root, layout.POSITIONS)["positions"]["Leader"]["outside"] is True
    with pytest.raises(ValueError):
        symrules.set_(root, "positions", "Leader", "below", ["Leader"])                # a rank below itself is a cycle
    symrules.set_(root, "positions", "Leader")
    assert "Leader" not in (yml(root, layout.POSITIONS) or {}).get("positions", {})


def test_type_and_position_icons(tmp_path):
    root = dynasty(tmp_path)
    symrules.set_(root, "types", "Person", "icon", "star")
    assert yml(root, "wiki.yaml")["icons"] == {"Person": "star"}
    symrules.set_(root, "types", "Person")
    assert "icons" not in yml(root, "wiki.yaml")
    symrules.set_(root, "hints", "Leader", "icon", "star")
    symrules.set_(root, "hints", "Leader", "icon", "crown")                           # the same rule's thumb changes: no second rule
    rows = yml(root, layout.HINTS)["hints"]
    assert [h["set"]["thumb"] for h in rows if h["match"] == {"position": "Leader"} and "thumb" in h["set"]] == ["icons/crown.svg"]
    with pytest.raises(ValueError, match="no icon"):
        symrules.set_(root, "hints", "Leader", "icon", "nonesuch")


def test_atlas_classes_keep_only_what_they_change(tmp_path):
    root = dynasty(tmp_path)
    before = atlasstyle.for_map(root)["lines"]["road-a"]
    symrules.set_(root, "atlas-lines", "road-a", {"colour": {"light": "#112233", "dark": "#445566"}, "opacity": 0.4})
    assert yml(root, layout.ATLAS_STYLE) == {"lines": {"road-a": {"light": "#112233", "dark": "#445566", "opacity": 0.4}}}
    after = atlasstyle.for_map(root)["lines"]["road-a"]
    assert after["light"] == "#112233" and after["opacity"] == 0.4 and after["width"] == before["width"]
    assert atlasstyle.load(root)["lines"]["road-a"]["atlas"] == "road-a"
    symrules.set_(root, "atlas-lines", "road-a", "width", [[3, 1], [9, 2.5]])
    assert atlasstyle.for_map(root)["lines"]["road-a"]["width"] == [[3, 1], [9, 2.5]]
    with pytest.raises(ValueError, match="colour"):
        symrules.set_(root, "atlas-lines", "road-a", "colour", {"light": "red", "dark": "#445566"})
    symrules.set_(root, "atlas-lines", "road-a")                                      # Reset
    assert atlasstyle.for_map(root)["lines"]["road-a"] == before and not (Path(root) / layout.ATLAS_STYLE).read_text(encoding="utf-8").strip()
    symrules.override(root, "atlas-areas", "water")                                   # Override: the whole class, in the archive's file
    assert yml(root, layout.ATLAS_STYLE)["areas"]["water"]["light"]["fill"] == atlasstyle.builtin()["areas"]["water"]["light"]["fill"]
    symrules.set_(root, "atlas-areas", "water", "fill", {"light": "#aabbcc", "dark": "#001122"})
    assert atlasstyle.for_map(root)["areas"]["water"]["light"]["fill"] == "#aabbcc"
    assert atlasstyle.for_map(root)["areas"]["water"]["light"]["outline"] == atlasstyle.builtin()["areas"]["water"]["light"]["outline"]


def test_atlas_point_over_the_package(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "reg"))
    root = dynasty(tmp_path)
    P.install(SHIPPED, "machine", root)
    base = atlasstyle.load(root)["points"]["role.seat"]
    symrules.set_(root, "atlas-points", "role.seat", {"icon": "star", "group": "Admin"})
    assert yml(root, layout.ATLAS_STYLE)["points"]["role.seat"] == {"icon": "star", "group": "Admin"}
    got = atlasstyle.load(root)["points"]["role.seat"]
    assert got["icon"] == "star" and got["group"] == "Admin" and got["label"] == base["label"] and got["role"] == "seat"
    assert atlasstyle.role_icons(root)["seat"] == "star"
    with pytest.raises(ValueError, match="group"):
        symrules.set_(root, "atlas-points", "role.seat", "group", "Nowhere")
    m = symbology.model(site.Wiki(root))
    pane = m["panes"]["x:p/role.seat"]
    assert pane["src"]["tag"] == "Archive" and pane["src"]["act"] == "reset" and pane["binds"] == "role seat"


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def commit(root, msg):
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", msg)


def test_revert_puts_the_file_back_from_the_last_commit_that_touched_it(tmp_path):
    root = dynasty(tmp_path)
    git(root, "init", "-q")
    commit(root, "before")
    symrules.set_(root, "badges", "minister", "tip", "Ran a ministry")
    commit(root, "ministry tip")
    assert yml(root, layout.BADGES)["minister"]["tip"] == "Ran a ministry"
    assert symrules.last_change(root, layout.BADGES)["said"] == "ministry tip"
    symrules.set_(root, "badges", "minister", "tip", "Ran it twice")
    commit(root, "twice")
    symrules.revert(root, "badges")                                                  # back to before the last commit that touched it
    assert yml(root, layout.BADGES)["minister"]["tip"] == "Ran a ministry"
    commit(root, "revert")
    symrules.revert(root, "badges")                                                  # the revert commit is the last one: it is undone
    assert yml(root, layout.BADGES)["minister"]["tip"] == "Ran it twice"


def test_revert_without_a_repository_has_nothing_to_revert(tmp_path):
    root = dynasty(tmp_path)
    with pytest.raises(ValueError, match="nothing to revert"):
        symrules.revert(root, "badges")


def test_revert_says_when_the_history_could_not_be_read(tmp_path, monkeypatch):
    root = dynasty(tmp_path)
    git(root, "init", "-q")
    commit(root, "before")
    with pytest.raises(ValueError, match="nothing to revert"):                       # read fine, no commit touched it
        symrules.revert(root, "badges")
    def broken(*a, **k):
        raise OSError("history is locked")
    monkeypatch.setattr(symrules.vcsread, "log", broken)
    with pytest.raises(ValueError, match="could not read the history.*locked"):
        symrules.revert(root, "badges")


# ---- the model

def test_every_selection_has_a_pane_with_its_keys_source_reach_and_findings(tmp_path):
    root = dynasty(tmp_path)
    m = symbology.model(site.Wiki(root))
    ids = {*(f"t:{t['key']}" for t in m["types"]), *(f"b:{b['key']}" for b in m["badges"]), *(f"p:{p['key']}" for p in m["positions"]),
           *(f"r:{r['level']}" for r in m["rarity"]), *(f"a:{a['id']}" for a in m["archetypeMarks"]),
           *(f"x:{c}/{x['id']}" for c, sec in (("l", "lines"), ("a", "areas"), ("p", "points")) for x in m["atlas"][sec])}
    assert set(m["panes"]) == ids
    for p in m["panes"].values():
        assert {"keys", "src", "reach", "find", "on", "file", "to"} <= set(p) and p["src"]["tag"] in ("Default", "Archive", "Package", "Fixed", "wiki.yaml", "Backdrop", "Machine")
    b = m["panes"]["b:minister"]
    assert [k["k"] for k in b["keys"]] == ["group", "tip", "short", "when", "except"] and b["src"]["act"] == "override"
    assert m["panes"]["r:3"]["src"]["tag"] == "Fixed" and set(m["decl"]) == set(symrules.FILES)
