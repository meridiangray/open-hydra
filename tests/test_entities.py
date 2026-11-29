"""entities.py: the one strict resolver. A reference names one entity or is refused; on mapsaud (a copy) every
reader that names one entry agrees with it, and none of them takes a shared title."""
from collections import Counter

import pytest

from hydra.structure import graphquery
from hydra.enrich import labels
from hydra.records import entities, scope
from hydra.geo import query as gquery


@pytest.fixture(scope="module")
def saud(demos):
    return demos / "mapsaud"


def _readers(root, cat):
    """Every component that turns one reference into one body: entities first, then the others."""
    pages = dict(cat.pages)
    graph, geo = graphquery._Graph(root), gquery.load(root)
    names, _ = scope._resolver(list(pages.values()))

    def only(r):                                    # scope's resolver names every match: one, or it is no answer
        got = names(r)
        if len(got) != 1:
            raise LookupError(sorted(got))
        return next(iter(got))
    return {"entities": lambda r: cat.resolve(r, names="unique").body, "graph": graph.resolve, "geo": geo.resolve,
            "labels": lambda r: labels._resolve(root, [r], pages)[0]["body"], "scope": only}


def _try(f, ref):
    try:
        return f(ref)
    except Exception as e:                          # each reader refuses with its own error
        return type(e).__name__


def test_resolver_parity(saud):
    cat = entities.catalog(saud)
    khc = cat.resolve("saud:khc").body
    keyed = next(p for p in cat.pages.values() if p.get("keys") and (p.get("scope") or {}).get("in", True))
    # a title exactly one page has (mapsaud's own data moves: since 2026-11-25 the Wikipedia article
    # "Kingdom Holding Company" is a kept source, so that title is shared and resolves as ambiguous)
    titles = Counter(p["title"].casefold() for p in cat.pages.values())
    lone = next(p for p in cat.pages.values() if titles[p["title"].casefold()] == 1 and (p.get("scope") or {}).get("in", True))
    key = f"{keyed['keys'][0]['ns']}:{keyed['keys'][0]['key']}"
    table = [  # reference, the body it names, the readers that do not take this form (documented gaps)
        (cat.page(khc)["h"], khc, ()),
        (khc, khc, ()),
        (f"H-{khc}", khc, ()),
        (key, keyed["body"], ()),
        ("saud:khc", khc, ()),
        ("self/saud:khc", khc, ()),
        ("khc", khc, ("labels", "scope")),          # a bare record id: entities and geo take it when one page has it
        (lone["title"], lone["body"], ()),          # a title one page has
    ]
    readers = _readers(saud, cat)
    for ref, want, gaps in table:
        for name, f in readers.items():
            got = _try(f, ref)
            assert got == want or name in gaps, (ref, name, got)


def test_shared_titles_are_refused_everywhere(saud):
    cat = entities.catalog(saud)
    shared = [t for t, n in Counter(p["title"].casefold() for p in cat.pages.values()).items() if n > 1]
    assert len(shared) >= 9                                     # Bazza, Turki bin Abdullah, Saud bin Abdulaziz...
    readers = _readers(saud, cat)
    for t in shared:
        title = next(p["title"] for p in cat.pages.values() if p["title"].casefold() == t)
        with pytest.raises(entities.Ambiguous) as e:
            cat.resolve(title, names="unique")
        assert len(e.value.hs) >= 2 and all(h in str(e.value) for h in e.value.hs)
        for name, f in readers.items():
            assert _try(f, title) not in {c["body"] for c in e.value.candidates}, (title, name)


def test_never_fuzzy(saud):
    cat = entities.catalog(saud)
    for ref in ("Saud bin Abdul", "Abdul Elah bin Sau", "Kingdom Holding"):
        with pytest.raises(entities.NotFound) as e:
            cat.resolve(ref, names="unique")
        assert e.value.candidates                               # near hits are offered as hints, never taken
    assert cat.search("Abdul Elah bin Sau")[0]["title"] == "Abdul Elah bin Saud"


def test_follow_takes_redirects():
    rows = [{"body": "aaaaaaaaaaaa", "h": "H-p0-aaaaaaaaaaaa", "title": "A", "schema": "Person", "members": ["self/x:a"]}]
    canon = [{"body": "bbbbbbbbbbbb", "redirect": "aaaaaaaaaaaa"}]
    table = {"cccccccccccc": {"redirect": "bbbbbbbbbbbb"}}
    cat = entities.Catalog(rows, canon, table)
    assert cat.follow("cccccccccccc") == "aaaaaaaaaaaa"
    hit = cat.resolve("H-cccccccccccc")
    assert hit.body == "aaaaaaaaaaaa" and hit.how == "redirect"
    assert cat.resolve("H-p0-aaaaaaaaaaaa").how == "h"
