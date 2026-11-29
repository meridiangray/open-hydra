"""review.publish_one: every writer that stores something under an H body publishes the H first, so the body survives the
entry gaining a key or a sorting-earlier record (a Wikidata import)."""
import json
import shutil

import pytest

from hydra.shape import archetypes
from hydra.enrich import suggest
from hydra.records import articles
from hydra.cli import main as cli
from hydra.geo import bind
from hydra.universe import table, review

from test_suggest import P, case, register  # noqa: F401  (fixtures)


@pytest.fixture
def copy(case, tmp_path):
    c = tmp_path / "c"
    shutil.copytree(case, c)
    return c


def body(root, title):
    return next(r["body"] for r in review.layer.read_parsed(root, "canon.jsonl") if r["title"] == title and not r.get("redirect"))


def state(root, b):
    return (table.load(root).get(b) or {}).get("state")


def rebuild(root):
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0


def gain_key(root, rid, qid):
    """What a Wikidata import does: a record that sorts earlier joins the entry through a shared key."""
    f = root / "collections" / "case.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    next(r for r in recs if r["id"] == rid)["properties"]["upstream"] = [f"wikidata:{qid}"]
    recs.append(P("0w", "Person", name="Cy Moss", upstream=f"wikidata:{qid}"))     # `0w` sorts before `cy`
    f.write_text(json.dumps(recs), encoding="utf-8")
    rebuild(root)


def test_publish_one_is_a_no_op_for_a_published_h(copy):
    b = body(copy, "Cy Moss")
    assert state(copy, b) is None
    assert review.publish_one(copy, b, by="t") == b and state(copy, b) == "p"
    seq = table.load(copy)[b]["seq"]
    review.publish_one(copy, b, by="again")
    assert table.load(copy)[b]["seq"] == seq and len(table.load(copy)) == 1


def test_article_survives_a_key_joining_the_entry(case, tmp_path):
    root = tmp_path / "k"
    shutil.copytree(case, root)
    b = body(root, "Cy Moss")
    articles.add(root, b, "Life", "Cy cooked.")
    assert state(root, b) == "p"
    gain_key(root, "cy", "Q99")
    assert body(root, "Cy Moss") == b
    assert articles.load(root, b)[0]["text"] == "Cy cooked."
    from hydra.wiki import site
    from hydra.wiki.links import Links
    w = site.Wiki(root)
    html = w.render_page(Links(static=True), b)
    assert "Cy cooked." in html


def test_the_body_moves_without_publishing(case, tmp_path):
    root = tmp_path / "m"
    shutil.copytree(case, root)
    b = body(root, "Cy Moss")
    gain_key(root, "cy", "Q98")
    assert body(root, "Cy Moss") != b


def test_dismiss_publishes_first(copy):
    b = body(copy, "Ann Lee")
    s = next(x["id"] for x in suggest.suggestions(copy, b))
    suggest.dismiss(copy, b, s)
    assert state(copy, b) == "p"


def test_archetype_decision_publishes_first(copy):
    b = body(copy, "Ann Lee")
    aid = next(iter(archetypes.definitions(copy)))
    archetypes.decide(copy, b, aid, "yes")
    assert state(copy, b) == "p"


def test_geo_primary_choice_publishes_first(copy):
    b = body(copy, "Ann Lee")
    bind._write_choice(copy, b, ["abcdefghjkmn"])
    assert state(copy, b) == "p"


def test_probe_publishes_first(copy):
    b = body(copy, "Ann Lee")
    suggest.probe(copy, b, "wikidata", fetchers={"wikidata": lambda page, req: {"qid": "Q42", "items": {}}})
    assert state(copy, b) == "p"
