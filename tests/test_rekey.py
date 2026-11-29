"""Follow on read, rekey on write, anchors (format-upgrade S4; hid-coherence-audit §7 steps 5, 6 and 7).

A merge, a split or a redirect never orphans what is kept under an H: readers gather a merged entry's stores through
`universe/redirects`, `entities.rekey` moves them (previewed, one history step), the archive's Same answer and
`universe merge` call it, a prefix rename moves `end-` and `date-` decisions, and an H-table row's `not` and
`upstream` pins hold through any of its live members."""
import hashlib
import json

import pytest

from hydra.archive import layout, resources
from hydra.archive.history import store as history
from hydra.build import run as hbuild
from hydra.checks import lint
from hydra.cli import collections as hcoll
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.cli import pack as hpack
from hydra.enrich import enrichlog, suggeststate
from hydra.geo import bind, located
from hydra.records import articles, entities
from hydra.review import decide, verdicts as vd
from hydra.shape import archetypes
from hydra.universe import build as ubuild, hid, layer, members, review, table
from hydra.wiki.pages import favorites

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def archive(path, name, records, universe=True):
    hinit.create(path, name=name, prefix=name, universe=universe)
    (path / "collections" / f"{name}.json").write_text(json.dumps(records), encoding="utf-8")
    return path


def canon(root):
    return layer.read_parsed(root, "canon.jsonl")


def live(root, title):
    return sorted(r["body"] for r in canon(root) if r["title"] == title and not r.get("redirect"))


def files(root) -> dict:
    """Every file under .hydra and universe (what a preview must not change), by its hash."""
    out = {}
    for d in (root / layout.INTERNAL, root / layout.UNIVERSE_DIR):
        for f in sorted(d.rglob("*")):
            if f.is_file() and layout.HISTORY_DIR not in f.relative_to(root).as_posix():
                out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


@pytest.fixture
def two(tmp_path, monkeypatch):
    """Two Ann Lees the build proposes as one (a sameAs question; the tests using it run with hydra's default
    same_name: review), and two places."""
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    root = archive(tmp_path / "a", "a", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Ann Lee"),
                                         P("o1", "Company", name="Vale Holdings"), P("o2", "Company", name="Moss Farm")])
    hbuild.build_archive(root)
    ubuild.build(root)
    return root


def keep_on(root, b: str, tag: str, place: str, aid: str | None) -> dict:
    """An article, an enrichment (hidden), an archetype answer, a chosen place, a dismissed suggestion and a favourite
    kept under H `b`."""
    articles.add(root, b, f"About {tag}", f"{tag} sailed.")
    row = enrichlog.append(root, b, "wikidata", "Wikidata", {}, {"files": [f"portraits/{tag}.jpg"]})
    enrichlog.hide(root, b, row["id"])
    if aid:
        archetypes.decide(root, b, aid, "yes" if tag == "A" else "no")
    bind._write_choice(root, b, [place])
    vd.set_verdict(root / layout.VERDICTS, suggeststate.dismissal_key(b, f"lead.{tag}"), "rejected")
    favorites.add(root, {b}, b)
    return row


def stores_read_on(root, b: str, rows: list[dict], aid: str | None, place: str):
    """What the survivor `b` shows: both entries' articles, ledgers, hides, answers and dismissals; its own place."""
    assert {s["heading"] for s in articles.load(root, b)} == {"About A", "About B"}
    assert {r["id"] for r in enrichlog.read(root, b)} == {r["id"] for r in rows}
    assert enrichlog.hidden_ids(root, b) == {r["id"] for r in rows}            # hidden values stay hidden
    assert suggeststate.dismissed(root, b) == {"lead.A", "lead.B"}
    if aid:
        assert archetypes.decisions(root)[b] == {aid: "yes"}                   # its own answer wins
    assert located.chosen(root)[b] == [place]
    assert favorites._read(root) == [b]


@pytest.mark.proof
def test_rekey_preview_confirm_one_step(two):
    root = two
    a, b = live(root, "Ann Lee")
    va, mf = live(root, "Vale Holdings")[0], live(root, "Moss Farm")[0]
    aid = next(iter(archetypes.definitions(root)), None)
    rows = [keep_on(root, a, "A", va, aid), keep_on(root, b, "B", mf, aid)]
    keep = review.merge(root, f"H-{a}", f"H-{b}")
    gone = b if keep == a else a
    assert table.load(root)[gone]["redirect"] == keep
    stores_read_on(root, keep, rows, aid if keep == a else None, va if keep == a else mf)    # read through the merge

    said = [i for i in lint.store_issues(root) if i["code"] == "stores.merged-body"]
    assert len(said) == 1 and f"H-{gone}" in said[0]["message"]

    before, steps = files(root), len(history.log(root))
    plan = entities.rekey(root, gone, keep)                                     # the preview writes nothing
    assert files(root) == before and len(history.log(root)) == steps
    assert {m.use.store for m in plan} >= {"articles", "enrich", "hdn", "geo-H", "sug", "favorites"}
    assert {m.how for m in plan if m.use.store in ("articles", "enrich", "favorites")} == {"join", "rewrite"}
    assert all(m.line() for m in plan)

    assert entities.rekey(root, f"H-{gone}", f"H-c0-{keep}", confirm=True, by="test") == plan
    assert len(history.log(root)) == steps + 1                                  # one history step
    assert [u for u in entities.uses(root) if u.body == gone] == []
    assert not articles.path(root, gone).is_file() and not enrichlog.path(root, gone).is_file()
    stores_read_on(root, keep, rows, aid if keep == a else None, va if keep == a else mf)
    assert entities.rekey(root, gone, keep) == []                               # nothing left to move
    assert not [i for i in lint.store_issues(root) if i["code"] == "stores.merged-body"]

    with pytest.raises(ValueError):
        entities.rekey(root, keep, keep)
    with pytest.raises(ValueError):
        entities.rekey(root, keep, gone)                                        # the merged H is no survivor


@pytest.mark.proof
def test_body_stores_follow_merge(two):
    """The archive's Same answer: both entries' stores end on the surviving page; hidden values stay hidden."""
    root = two
    a, b = live(root, "Ann Lee")
    va, mf = live(root, "Vale Holdings")[0], live(root, "Moss Farm")[0]
    aid = next(iter(archetypes.definitions(root)), None)
    rows = [keep_on(root, a, "A", va, aid), keep_on(root, b, "B", mf, aid)]
    key = next(k for k, r in resources.review_rows(root).items() if r.get("rel") == "sameAs")
    steps = len(history.log(root))
    decide.answer(root, key, "confirm")
    assert len(history.log(root)) == steps + 1                                  # the answer and the moves: one step
    (keep,) = live(root, "Ann Lee")
    gone = b if keep == a else a
    assert next(r for r in canon(root) if r["body"] == gone)["redirect"] == keep
    assert [u for u in entities.uses(root) if u.body == gone] == []
    stores_read_on(root, keep, rows, aid if keep == a else None, va if keep == a else mf)


@pytest.mark.proof
def test_cli_merge_and_split_move_stores(two, capsys):
    root = two
    a, b = live(root, "Ann Lee")
    articles.add(root, a, "Life", "Ann sailed.")
    articles.add(root, b, "Work", "Ann farmed.")
    assert cli(["universe", str(root), "merge", f"H-{a}", f"H-{b}", "--by", "test"]) == 0
    keep = next(x for x in (a, b) if not table.load(root)[x].get("redirect"))
    gone = b if keep == a else a
    assert "articles:" in capsys.readouterr().out
    assert not articles.path(root, gone).is_file()
    assert [s["heading"] for s in articles.read(articles.path(root, keep))] == (
        ["Life", "Work"] if keep == a else ["Work", "Life"])
    hbuild.build_archive(root)
    assert cli(["universe", str(root), "split", f"H-{keep}", "self/a:p2" if keep == a else "self/a:p1"]) == 0
    out = capsys.readouterr().out
    assert "kept on H-" in out and articles.path(root, keep).is_file()       # a split moves nothing unless told
    new = next(x for x, r in table.load(root).items() if keep in (r.get("not") or ()))
    assert cli(["universe", str(root), "rekey", f"H-{keep}", f"H-{new}"]) == 0
    assert "Would move" in capsys.readouterr().out and articles.path(root, keep).is_file()
    assert cli(["universe", str(root), "rekey", f"H-{keep}", f"H-{new}", "--confirm"]) == 0
    assert articles.path(root, new).is_file() and not articles.path(root, keep).is_file()


@pytest.fixture
def eve(tmp_path, monkeypatch):
    """self: Eve Ray (s1) and Eve R. (s2, idNumber E-9), decided one H anchored at s1 and never one with reg's Eve Ray
    (r1, idNumber E-9: the identifier would join them); api: E. Ray, pinned upstream to the decided H."""
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    case = archive(tmp_path / "case", "case", [P("s1", "Person", name="Eve Ray"),
                                               P("s2", "Person", name="Eve R.", idNumber="E-9")])
    reg = archive(tmp_path / "reg", "reg", [P("r1", "Person", name="Eve Ray", idNumber="E-9")], universe=False)
    members.embed(case, reg, "reg")
    uid = str(layer.read_manifest(case)["uid"])
    A, B = hid.derive(uid, "self/case:s1"), hid.derive(uid, "reg/reg:r1")
    rows = {}
    table.promote(rows, A, "d", anchor="self/case:s1", members=["self/case:s1", "self/case:s2"])["not"] = [B]
    table.promote(rows, B, "d", anchor="reg/reg:r1", members=["reg/reg:r1"])["not"] = [A]
    table.save(case, rows)
    api = archive(tmp_path / "api", "api", [P("q1", "Person", name="E. Ray", upstream=f"H-{A}")], universe=False)
    members.link(case, api, "api")
    return case, A, B


def holder(root, ref):
    return next(r for r in canon(root) if ref in r["members"])


def test_not_survives_anchor_loss(eve):
    case, A, B = eve
    hbuild.build_archive(case)
    ubuild.build(case)
    assert holder(case, "self/case:s2")["body"] == A and holder(case, "reg/reg:r1")["body"] == B
    assert holder(case, "api/api:q1")["body"] == A
    f = case / "collections" / "case.json"
    f.write_text(json.dumps([r for r in json.loads(f.read_text(encoding="utf-8")) if r["id"] != "s1"]), encoding="utf-8")
    hbuild.build_archive(case)                                  # the anchor record is gone
    r = ubuild.build(case)
    eve2 = holder(case, "self/case:s2")
    assert eve2["body"] == A and "reg/reg:r1" not in eve2["members"]          # the rejection holds
    assert holder(case, "reg/reg:r1")["body"] == B
    assert "api/api:q1" in eve2["members"]                                    # and so does the pin
    assert not any("names no published H" in w for w in r["warnings"])


def test_prefix_rename_rekeys_all(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    root = archive(tmp_path / "a", "a", [P("p1", "Person", name="Ann Lee", deathDate="1990"),
                                         P("o1", "Company", name="Vale Holdings"),
                                         P("m1", "Membership", member="p1", organization="o1", role="chair")])
    hbuild.build_archive(root)
    f = root / layout.VERDICTS
    vd.set_verdict(f, "end-a:m1", {"end": "1999", "basis": "ended:a:m1"})
    vd.set_verdict(f, "dat-a:p1.birthDate", "unknown")
    said = []
    assert hcoll.set_prefix(root, "a", "zz", rekey=False, no_build=True, say=said.append) == 1   # they would orphan
    assert hcoll.set_prefix(root, "a", "zz", rekey=True, no_build=True, say=said.append) == 0
    got = vd.load(root)[0]
    assert got.get("end-zz:m1") == {"end": "1999", "basis": "ended:zz:m1"}
    assert got.get("dat-zz:p1.birthDate") == "unknown"
    assert not any(k.startswith(("end-a:", "dat-a:")) for k in got)


@pytest.mark.proof
def test_body_stability(tmp_path, monkeypatch):
    """An entry's published body stays through a rebuild, a content edit, a survivor change, the anchor record's
    deletion, a prefix rename, and a pack and unpack (hid-coherence-audit §7)."""
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    root = archive(tmp_path / "a", "a", [P("p1", "Person", name="Ann Lee", idNumber="9"), P("p2", "Person", name="A. Lee"),
                                         P("o1", "Company", name="Vale Holdings")])
    hbuild.build_archive(root)
    ann = lambda r=root: next(x["body"] for x in canon(r) if not x.get("redirect")
                              and any(m.endswith(":p2") for m in x["members"]))
    one, two_ = holder(root, "self/a:p1")["body"], ann()
    review.publish(root, [one, two_])
    keep = review.merge(root, f"H-{one}", f"H-{two_}")
    anchor = table.load(root)[keep]["anchor"]
    hbuild.build_archive(root)
    assert ann() == keep
    assert cli(["build", str(root), "--force"]) == 0
    assert ann() == keep                                                         # a rebuild
    f = root / "collections" / "a.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    next(r for r in recs if r["id"] == "p2")["properties"]["nationality"] = ["gb"]
    f.write_text(json.dumps(recs), encoding="utf-8")
    hbuild.build_archive(root)
    assert ann() == keep                                                         # a content edit
    (root / "collections" / "reg.json").write_text(json.dumps([P("r1", "Person", name="Ann Lee", idNumber="9",
                                                                 birthDate="1970", nationality="gb")]), encoding="utf-8")
    hbuild.build_archive(root)
    assert ann() == keep                                                         # a richer record becomes the survivor
    recs = [r for r in json.loads(f.read_text(encoding="utf-8")) if f"self/a:{r['id']}" != anchor]
    f.write_text(json.dumps(recs), encoding="utf-8")
    hbuild.build_archive(root)
    assert ann() == keep                                                         # the anchor record is gone
    assert hcoll.set_prefix(root, "a", "zz", rekey=True, no_build=False, say=lambda *_: None) == 0
    assert ann() == keep                                                         # a prefix rename
    out, _, _ = hpack.pack(root, tmp_path / "a.hydra", with_parsed=False)
    dest, _ = hpack.unpack(out, tmp_path / "opened")
    hbuild.build_archive(dest)
    assert ann(dest) == keep                                                     # pack and unpack
