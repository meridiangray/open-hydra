"""Integrity (hydra-docs plans/integrity.md items 1 and 2): a relationship's context links are resolved like its ends,
and a reference answered `none` stays unlinked through rebuilds and merges until the answer is cleared.

    deals    Ann Lee owns Acme (deal "Big Deal": only a Person has that name), Bolt (deal "Sale of Bolt": an Event),
             Cog (deal "Twin Deal": two Events), Dyne (deal written as the id of one of the twins), and Elm (deal
             written as the id of the Person)
    none     Ann Lee owns "Acme", and two Companies are named Acme
"""
import json

from hydra.archive import layout, resources
from hydra.build import run as hbuild
from hydra.cli import init as hinit
from hydra.review import decide, ids
from hydra.review import todo as htodo
from hydra.universe import build, layer

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def _archive(path, records):
    hinit.create(path, name="a", prefix="a", universe=True)
    (path / "collections" / "a.json").write_text(json.dumps(records), encoding="utf-8")
    return path


def _pages(root):
    return {p["body"]: p for p in layer.read_parsed(root, "pages.jsonl")}


def _page(root, title, schema=None):
    got = [p for p in _pages(root).values() if p["title"] == title and (schema is None or p["schema"] == schema)]
    assert len(got) == 1, (title, [p["schema"] for p in got])
    return got[0]


def _rel(page, name_or_body):
    """Ann Lee's Ownership relation to one asset, by the asset's H or name."""
    got = [r for r in page["relations"] if r.get("edge") == "Ownership"
           and (r.get("other") == name_or_body or r.get("name") == name_or_body)]
    assert len(got) == 1, name_or_body
    return got[0]


def _ref_row(root, record, prop, value):
    return resources.review_rows(root).get(ids.reference_key(record, prop, value))


def _rebuild(root):
    hbuild.build_archive(root)
    build.build(root)


def _deals(tmp_path):
    root = _archive(tmp_path / "deals", [
        P("ann", "Person", name="Ann Lee"),
        P("px", "Person", name="Big Deal"),
        *[P(c, "Company", name=n) for c, n in (("c1", "Acme"), ("c2", "Bolt"), ("c3", "Cog"), ("c4", "Dyne"), ("c5", "Elm"))],
        P("e1", "Event", name="Sale of Bolt", date="2001"),
        P("e2", "Event", name="Twin Deal", date="2002"),
        P("e3", "Event", name="Twin Deal", date="2009"),
        P("o1", "Ownership", owner="Ann Lee", asset="Acme", transaction="Big Deal"),
        P("o2", "Ownership", owner="Ann Lee", asset="Bolt", transaction="Sale of Bolt"),
        P("o3", "Ownership", owner="Ann Lee", asset="Cog", transaction="Twin Deal"),
        P("o4", "Ownership", owner="Ann Lee", asset="Dyne", transaction="e3"),
        P("o5", "Ownership", owner="Ann Lee", asset="Elm", transaction="px"),
    ])
    _rebuild(root)
    return root


def test_context_link_of_the_wrong_type_stays_text(tmp_path):
    root = _deals(tmp_path)
    ann, person = _page(root, "Ann Lee"), _page(root, "Big Deal", "Person")
    for asset in ("Acme", "Elm"):                       # by name, and by the id of the Person: a deal is an Event
        r = _rel(ann, _page(root, asset)["body"])
        assert "transaction" not in r and person["body"] not in json.dumps(r.get("links") or {})
        assert r["context"] == [{"prop": "transaction", "label": "Transaction", "name": "Big Deal", "red": True}]
    assert _ref_row(root, "a:o3", "transaction", "Twin Deal")               # the build's questions are there...
    assert _ref_row(root, "a:o1", "transaction", "Big Deal") is None        # ...but no match is text, not a question


def test_context_link_of_the_right_type_links_by_name_and_by_id(tmp_path):
    root = _deals(tmp_path)
    ann = _page(root, "Ann Lee")
    sale = _page(root, "Sale of Bolt")["body"]
    r = _rel(ann, _page(root, "Bolt")["body"])
    assert r["transaction"] == sale and r["links"] == {"transaction": [sale]} and "context" not in r
    twin = next(p["body"] for p in _pages(root).values() if p["title"] == "Twin Deal"
                and any(m.endswith(":e3") for m in p["members"]))
    r = _rel(ann, _page(root, "Dyne")["body"])                     # the id goes first: one twin, exactly
    assert r["links"] == {"transaction": [twin]} and "context" not in r


def test_two_candidates_make_a_review_question(tmp_path):
    root = _deals(tmp_path)
    r = _rel(_page(root, "Ann Lee"), _page(root, "Cog")["body"])
    assert "links" not in r and r["context"] == [
        {"prop": "transaction", "label": "Transaction", "name": "Twin Deal", "unresolved": True}]
    row = _ref_row(root, "a:o3", "transaction", "Twin Deal")
    assert row["status"] == "proposed" and sorted(c["id"] for c in row["candidates"]) == ["a:e2", "a:e3"]
    assert htodo.kind_of(row) == "references"                         # open on the Review page


# ---- "none" -------------------------------------------------------------------------------------------------------


def _two_acmes(tmp_path, monkeypatch):
    monkeypatch.setattr(decide.history, "auto", lambda *a, **k: None)
    root = _archive(tmp_path / "none", [
        P("ann", "Person", name="Ann Lee"),
        P("c1", "Company", name="Acme", jurisdiction="gb"),
        P("c2", "Company", name="Acme", jurisdiction="fr"),
        P("o1", "Ownership", owner="Ann Lee", asset="Acme"),
    ])
    _rebuild(root)
    key = ids.reference_key("a:o1", "asset", "Acme")
    assert resources.review_rows(root)[key]["status"] == "proposed"
    return root, key


def _open_refs(root):
    return [r for r in resources.review_rows(root).values() if htodo.kind_of(r) == "references"]


def _acme_rel(root):
    return _rel(_page(root, "Ann Lee"), "Acme")


def test_none_holds_through_rebuilds_and_clearing_asks_again(tmp_path, monkeypatch):
    root, key = _two_acmes(tmp_path, monkeypatch)
    decide.answer(root, key, "none")
    for _ in range(2):
        _rebuild(root)
        assert resources.review_rows(root)[key]["status"] == "dismissed" and not _open_refs(root)
        r = _acme_rel(root)
        assert r.get("other") is None and r.get("red") and not r.get("unresolved")
    decide.answer(root, key, "clear")
    assert resources.review_rows(root)[key]["status"] == "proposed"
    assert _acme_rel(root).get("unresolved")


def test_none_holds_when_the_name_later_resolves_through_a_merge(tmp_path, monkeypatch):
    """The bug: a `none` answer only dismissed the question; once the two Acmes merged, the next build linked it."""
    root, key = _two_acmes(tmp_path, monkeypatch)
    decide.answer(root, key, "none")
    merge = next(r for r in resources.review_rows(root).values()
                 if r.get("rel") == "sameAs" and {r["a"], r["b"]} == {"a:c1", "a:c2"})
    decide.answer(root, merge["id"], "confirm")
    _rebuild(root)
    acme = _page(root, "Acme")
    assert len(acme["members"]) == 2                                  # one Acme now: the name alone would link it
    r = _acme_rel(root)
    assert r.get("other") is None and r.get("name") == "Acme"
    assert not any(x.get("edge") == "Ownership" for x in acme["relations"])
    assert resources.review_rows(root)[key]["status"] == "dismissed" and not _open_refs(root)
    decide.answer(root, key, "clear")                                 # cleared: the build links it again
    assert _rel(_page(root, "Ann Lee"), _page(root, "Acme")["body"])
    assert resources.review_rows(root).get(key) is None                # and nothing is asked: one Acme fits
