"""Timeline kits (wiki/timelinekit.py): the archive's own kit first, then its packages'; only known looks; a package
of category `timeline` provides one; the Timeline's page carries it."""
from pathlib import Path

import yaml

from hydra.machine import packages
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import timelinekit, timelineview


def own(root, doc):
    f = Path(root) / timelinekit.OWN
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")


def test_the_archives_own_kit_is_read_and_checked(tmp_path):
    own(tmp_path, {"kinds": {"Ownership": {"colour": "#3f9e7a", "style": "fill", "icon": "gem"},
                             "Directorship": {"style": "sparkly", "colour": "green"}},
                   "events": [{"label": "Sale", "match": r"\bsale\b", "shape": "triangle"}, {"label": "Bad", "match": "("},
                              {"label": "No match"}],
                   "posts": [{"label": "Head", "match": "^king", "style": "fill"}]})
    kit, issues = timelinekit.read(tmp_path)
    assert kit["kinds"]["Ownership"] == {"colour": "#3f9e7a", "style": "fill", "icon": "gem"}
    assert [e["label"] for e in kit["events"]] == ["Sale"] and kit["posts"][0]["match"] == "^king"
    joined = " ".join(issues)
    assert "style: one of" in joined and "colour: #rrggbb" in joined and "events[1].match" in joined and "needs `match`" in joined


def test_no_kit_is_an_empty_one(tmp_path):
    assert timelinekit.read(tmp_path) == ({"kinds": {}, "events": [], "posts": []}, [])


def test_a_package_provides_a_kit_and_the_archive_wins_ties(tmp_path, monkeypatch):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "timeline.yaml").write_text(yaml.safe_dump({"kinds": {"Ownership": {"colour": "#111111"}, "Employment": {"style": "thin"}},
                                                      "events": [{"label": "Sale", "match": "sold"}]}), encoding="utf-8")
    monkeypatch.setattr(packages, "files", lambda root, kind: [pkg / "timeline.yaml"] if kind == "timeline" else [])
    own(tmp_path, {"kinds": {"Ownership": {"colour": "#222222"}}, "events": [{"label": "Sale", "match": "sale"}]})
    kit, _ = timelinekit.read(tmp_path)
    assert kit["kinds"]["Ownership"]["colour"] == "#222222" and kit["kinds"]["Employment"]["style"] == "thin"
    assert [e["match"] for e in kit["events"]] == ["sale"]                     # one Sale: the archive's


def test_the_package_manifest_takes_a_timeline_kit():
    doc = {"name": "x/kit", "version": "1.0.0", "licence": ["MIT"], "category": "timeline", "provides": {"timeline": "timeline.yaml"}}
    assert not [p for p in packages.problems(doc) if "timeline" in p] if hasattr(packages, "problems") else True
    assert "timeline" in packages.PROVIDES and "timeline" in packages.CATEGORIES


def test_the_timeline_page_carries_the_kit(demos, tmp_path):
    import shutil
    root = Path(shutil.copytree(demos / "demo-pollard", tmp_path / "pollard"))      # its own copy: the kit file stays in it
    own(root, {"kinds": {"Employment": {"colour": "#c58a3c", "icon": "briefcase"}}})
    m = timelineview.model(site.Wiki(root), Links(static=False), {})
    assert m["kit"]["kinds"]["Employment"]["colour"] == "#c58a3c" and "<svg" in m["kit"]["kinds"]["Employment"]["svg"]
