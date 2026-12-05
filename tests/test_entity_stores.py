"""entities.keep and the store registry (format-upgrade S3): every writer that keeps data under an entity body stores it
under a published H, `check` names a store on a computed or dead body, the upgrade step "Publish stored bodies"
publishes what is already stored, and the catalog never serves canon and pages of two builds."""
import json
import os
import shutil

import pytest

from hydra.archive import layout, upgrade, vcs, vcsread, writelock
from hydra.build import run as build
from hydra.checks import lint
from hydra.cli import main as cli
from hydra.enrich import enrichlog, suggeststate
from hydra.geo import bind
from hydra.machine import chatstore
from hydra.records import articles, entities
from hydra.shape import archetypes
from hydra.universe import layer, review, table
from hydra.wiki.pages import favorites

from test_suggest import P, case, register  # noqa: F401  (fixtures)


@pytest.fixture
def copy(case, tmp_path):
    c = tmp_path / "c"
    shutil.copytree(case, c)
    return c


def body(root, title):
    return next(r["body"] for r in layer.read_parsed(root, "canon.jsonl") if r["title"] == title and not r.get("redirect"))


def computed(root, title):
    b = body(root, title)
    assert entities.computed(root, b), title
    return b


def test_computed_body_never_stored(copy, monkeypatch, tmp_path):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    ann, bo, cy, vale, pm = (computed(copy, t) for t in ("Ann Lee", "Bo Grant", "Cy Moss", "Vale Holdings", "Prime Minister"))
    aid = next(iter(archetypes.definitions(copy)))
    articles.add(copy, ann, "Life", "Ann sailed.")
    archetypes.decide(copy, bo, aid, "yes")
    review.caption(copy, f"H-{cy}", "Cy")
    bind._write_choice(copy, ann, [vale])                       # the location body in the value is kept too
    row = enrichlog.append(copy, bo, "wikidata", "Wikidata", {}, {"files": ["portraits/x.jpg"]})
    enrichlog.hide(copy, bo, row["id"])
    suggeststate._keep_made(copy, cy, "s1", {"kind": "merge", "key": "mrg-x"})
    favorites.add(copy, {pm}, pm)
    chatstore.append(copy, ann, {"who": "me", "text": "hello"})
    chatstore.attach(copy, ann)
    rows = table.load(copy)
    got = entities.uses(copy, (entities.ARCHIVE,))
    assert {u.store for u in got} >= {"articles", "arc-H", "cap", "geo-H", "geo-H value", "enrich", "hdn", "sug-made",
                                      "favorites", "chats"}
    assert [u for u in got if u.body not in rows] == []
    assert {ann, bo, cy, vale, pm} <= set(rows) and entities.unsafe(copy) == []

    # a store written past `keep` (as the format-2 upgrade did), and one on a body nothing holds: `check` names both
    left = next(b for b, r in {x["body"]: x for x in layer.read_parsed(copy, "canon.jsonl")}.items()
                if entities.computed(copy, b))
    layer.set_pin(copy, f"{archetypes.KEY}{left}", {aid: "no"})
    (copy / layout.ARTICLES_DIR / "zzzzzzzzzzzz.md").write_text("<!-- section s1 -->\nGone.\n", encoding="utf-8")
    found = {(i["code"], i["where"]) for i in lint.store_issues(copy)}
    assert found == {("stores.computed-body", f"{archetypes.KEY}{left}"), ("stores.dead-body", "zzzzzzzzzzzz.md")}
    issues = build.build_archive(copy, write=False)["issues"]
    assert {i["code"] for i in issues} >= {"stores.computed-body", "stores.dead-body"}


def test_keep_follows_a_redirect_and_leaves_what_is_no_h(copy):
    ann, bo = body(copy, "Ann Lee"), body(copy, "Bo Grant")
    assert entities.keep(copy, "s", by="t") == "s"                  # no H: as publish_one, untouched
    review.publish(copy, [ann, bo])
    review.merge(copy, f"H-{ann}", f"H-{bo}")                       # the younger published H redirects
    rows = table.load(copy)
    gone = next(b for b in (ann, bo) if rows.get(b, {}).get("redirect"))
    assert entities.keep(copy, gone) == rows[gone]["redirect"]


def test_canon_pages_one_stamp(copy):
    def report():
        return json.loads((copy / layout.UNIVERSE_PARSED / "report.json").read_text(encoding="utf-8"))
    assert report()["pages_built"]
    entities.catalog(copy, build=False)                             # canon and pages of one build: served
    assert cli(["build", str(copy), "--force"]) == 0                # the archive build writes the canon alone
    assert report()["pages_built"] is False
    with pytest.raises(entities.Stale):
        entities.catalog(copy, build=False)
    cat = entities.catalog(copy)                                    # rebuilds the pages first
    r = report()
    assert r["pages_built"] and cat.stamp[0] == r["build_id"]
    assert set(cat.pages) <= set(cat.canon)


def test_upgrade_publishes_stored_bodies(copy, capsys):
    aid = next(iter(archetypes.definitions(copy)))
    left = computed(copy, "Cy Moss")
    layer.set_pin(copy, f"{archetypes.KEY}{left}", {aid: "yes"})    # stored before `keep` existed
    review.publish(copy, [body(copy, "Bo Grant")])                  # an H already in the table keeps its id
    vcs.init(copy)
    vcs.commit(copy, "before the upgrade", kind="edits")
    before = table.load(copy)
    assert upgrade.run(copy, False) == 0
    said = capsys.readouterr().out
    assert "stored bodies: 1 computed H(s)" in said and "1 arc-H" in said and "Nothing changed" in said
    assert table.load(copy) == before

    lock = writelock.path(copy)                                     # beside another writer: refused, nothing changed
    lock.write_text(json.dumps({"holder": "wiki", "pid": os.getppid(), "since": "2026-11-26T00:00:00Z",
                                "host": writelock.HOST, "token": "x"}), encoding="utf-8")
    assert upgrade.run(copy, False) == 1 and "wiki is writing" in capsys.readouterr().out
    with pytest.raises(writelock.Busy):
        upgrade.run(copy, True)
    lock.unlink()
    assert table.load(copy) == before

    steps = len(vcsread.log(copy, "HEAD", 500))
    assert upgrade.run(copy, True) == 0
    after = table.load(copy)
    assert after[left]["state"] == "p" and after[left]["by"] == "upgrade"
    assert {b: r["h"] for b, r in before.items()} == {b: after[b]["h"] for b in before}       # every H keeps its id
    log = vcsread.log(copy, "HEAD", 500)
    assert len(log) == steps + 1 and log[0]["subject"].startswith("Publish stored bodies")   # with the fixture's re-mint
    assert entities.unsafe(copy) == []
    assert upgrade.run(copy, True) == 0 and "nothing to do" in capsys.readouterr().out    # idempotent
