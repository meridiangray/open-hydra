"""Health-check fixes: a relationship made by Appoint or Affiliate keeps the sources of the field it came from; freshness
catches a same-size edit inside one mtime tick; `suggest.probe` and `labels.apply` each take one history step."""
import json
import os

import pytest

from hydra.enrich import labels, suggest
from hydra.build import freshness
from hydra.archive import layout, yamlcache
from hydra.archive.history import store as history
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.universe import build as ubuild

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def make(root, recs):
    hinit.create(root, name="hc", prefix="hc", universe=True)
    (root / "collections" / "hc.json").write_text(json.dumps(recs), encoding="utf-8")
    assert cli(["build", str(root)]) == 0 and cli(["universe", str(root), "build"]) == 0
    return root


def body(root, title):
    return next(b for b, p in suggest._ctx(root)["pages"].items() if p["title"] == title)


# ---- L2 ----------------------------------------------------------------------------------------------------

def test_appoint_and_affiliate_carry_the_sources_of_the_field(tmp_path):
    root = make(tmp_path / "l2", [
        P("note", "Document", title="A note"),
        P("pm", "Position", name="Prime Minister"), P("v1", "Company", name="Vale Holdings"),
        P("ann", "Person", name="Ann Lee", position="Prime Minister", sources="hc:note", notes="Ann Lee is the Prime Minister."),
        P("bo", "Person", name="Bo Grant", position="Chairman of Vale Holdings")])
    ann = body(root, "Ann Lee")
    got = suggest.cast(root, ann, "appoint", "Prime Minister")
    props = got["apply"]["args"]["records"][0]["properties"]
    assert props["holder"] == ["hc:ann"] and props["post"] == ["hc:pm"]
    assert props["sources"] == ["hc:note"] and props["notes"] == ["Ann Lee is the Prime Minister."]
    page = suggest._ctx(root)["pages"][ann]
    far = {**got["candidates"][0]}
    aff = suggest._cast_apply(page, "affiliate", suggest.casts(root)["affiliate"], "position", "Prime Minister",
                              {**far, "record": "hc:v1"}, root)
    assert aff["args"]["records"][0]["properties"]["sources"] == ["hc:note"]
    bare = suggest._cast_apply(page, "appoint", suggest.casts(root)["appoint"], "position", "Prime Minister", far)
    assert "sources" not in bare["args"]["records"][0]["properties"]                    # no root: nothing to read
    bo = suggest._ctx(root)["pages"][body(root, "Bo Grant")]
    none = suggest._cast_apply(bo, "affiliate", suggest.casts(root)["affiliate"], "position",
                               "Chairman of Vale Holdings", {**far, "record": "hc:v1"}, root)
    assert "sources" not in none["args"]["records"][0]["properties"]                     # the record cites nothing


# ---- L4 ----------------------------------------------------------------------------------------------------

def _same_size_edit(f, old, new):
    st = os.stat(f)
    f.write_text(f.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))                # the edit keeps size and mtime
    after = os.stat(f)
    assert (after.st_size, after.st_mtime_ns) == (st.st_size, st.st_mtime_ns)


def test_yamlcache_sees_a_same_size_edit_in_the_same_tick(tmp_path):
    root = make(tmp_path / "l4a", [P("a", "Person", name="Ann Lee")])
    f = root / "rules" / "probe.yaml"
    f.parent.mkdir(exist_ok=True)
    f.write_text("x: aaaa\n", encoding="utf-8")
    assert yamlcache.load(f) == {"x": "aaaa"}
    _same_size_edit(f, "aaaa", "bbbb")
    assert yamlcache.load(f) == {"x": "bbbb"}
    big = root / "rules" / "big.yaml"                                # over the cap: the stamp alone, as before
    big.write_text("x: " + "a" * (yamlcache.HASH_MAX + 1) + "\n", encoding="utf-8")
    assert yamlcache.load(big)["x"].startswith("a")


def test_the_build_fingerprint_sees_a_same_size_edit_in_the_same_tick(tmp_path):
    root = make(tmp_path / "l4b", [P("a", "Person", name="Ann Lee")])
    before = freshness.fingerprint(root)
    _same_size_edit(root / "collections" / "hc.json", "Ann Lee", "Bob Lee")
    assert freshness.changed_inputs(before, freshness.fingerprint(root)) == ["collections/hc.json"]


def test_pages_are_current_only_when_strictly_newer_than_their_inputs(tmp_path):
    root = make(tmp_path / "l4c", [P("a", "Person", name="Ann Lee")])
    pages = root / layout.UNIVERSE_PARSED / "pages.jsonl"
    canon = root / layout.CANON
    canon.touch()
    os.utime(canon, ns=(1, 1))
    future = os.stat(pages).st_mtime_ns + 10**12
    os.utime(pages, ns=(future, future))
    assert ubuild.pages_current(root)
    os.utime(canon, ns=(future, future))                            # an edit in the same tick as the build
    assert not ubuild.pages_current(root)


# ---- L6 ----------------------------------------------------------------------------------------------------

def test_a_probe_publishes_in_one_history_step(tmp_path):
    root = make(tmp_path / "l6a", [P("ann", "Person", name="Ann Lee", upstream="wikidata:Q42")])
    ann = body(root, "Ann Lee")
    n = len(history.log(root, limit=500))
    fetch = {"wikidata": lambda page, req: {"qid": "Q42", "items": {"Q42": {"id": "Q42", "labels": {}, "descriptions": {},
                                                                              "claims": {}}}}}
    suggest.probe(root, ann, "wikidata", fetchers=fetch)
    log = history.log(root, limit=500)
    assert len(log) == n + 1 and log[0]["message"] == "probe wikidata on Ann Lee" and log[0]["author"] == "probe"


def test_labels_apply_takes_one_step_for_all_its_tokens(tmp_path):
    root = make(tmp_path / "l6b", [P("pm", "Position", name="Governor of North"), P("g2", "Position", name="Governor of South")])
    n = len(history.log(root, limit=500))
    out = labels.apply(root, ["Governor of North"], "post:Governor country:gb", "~sourceless")
    log = history.log(root, limit=500)
    assert len(out["written"]) == 2 and len(log) == n + 1 and out["snapshot"] == history.head(root)[1]
    assert log[0]["message"].startswith("labelling: post:Governor country:gb on 1 entry")
