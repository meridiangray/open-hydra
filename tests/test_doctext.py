"""The Documents Text step (B82): GET /documents/text, the marks it hands the page, and the page's event contract."""
import json
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import documentspage
from tests.test_wiki import dynasty  # noqa: F401


def fake():
    return SimpleNamespace(root="r", pages={"doc": {"members": ["self/arch:doc-1"]}}, body_of_record=lambda rid: {"per-a": "a"}.get(rid),
                           title=lambda b: {"a": "Ada"}[b])


def row(rid, at, more=(), placed="quote", cat="ent", field="citation"):
    return {"record": rid, "schema": "Person", "cat": cat, "field": field, "quote": "q", "at": at, "page": None, "placed": placed,
            "more": [{"at": a, "quote": "q"} for a in more], "saved": None, "by": "id"}


def patch(monkeypatch, text, rows, ranges=()):
    monkeypatch.setattr(documentspage.kept, "text_of", lambda root, sid: text)
    monkeypatch.setattr(documentspage.kept, "page_ranges_of", lambda root, sid: list(ranges))
    monkeypatch.setattr(documentspage.found, "found", lambda root, sid: {"rows": rows})
    monkeypatch.setattr(documentspage, "_ends", lambda root, ids: {i: "A → B" for i in ids})


def test_marks_are_the_placed_quotes_main_then_quieter_ones_in_text_order(monkeypatch):
    w = fake()
    rows = [row("per-a", [10, 20], more=[[2, 5]]), row("own-x", None, placed="page"), row("own-y", [0, 0], placed="name"),
            row("own-z", [30, 40], cat="org", field="notes")]
    patch(monkeypatch, "x" * 50, rows, [{"page": 1, "start": 0, "end": 25}, {"page": 2, "start": 25, "end": 50}])
    got = documentspage.text(w, "doc")
    assert [(m["r"], m["s"], m["e"], m["q"], m["c"], m["f"]) for m in got["marks"]] == [
        ("per-a", 2, 5, 1, "ent", "citation"), ("per-a", 10, 20, 0, "ent", "citation"), ("own-z", 30, 40, 0, "org", "notes")]
    assert got["pages"] == [{"p": 1, "s": 0}, {"p": 2, "s": 25}]
    assert got["records"]["per-a"] == {"t": "Ada", "k": "Person", "h": Links(static=False).page("a")}
    assert got["records"]["own-z"]["t"] == "A → B"                                  # a link without a page of its own is named by its ends
    assert set(got["records"]) == {"per-a", "own-z"}                                  # only what a mark names


def test_offsets_count_utf16_units_as_the_pages_script_does(monkeypatch):
    w = fake()
    text = "a\U0001F600b quote here"                       # one astral character: two units in JavaScript
    patch(monkeypatch, text, [row("per-a", [text.index("quote"), text.index("quote") + 5])], [{"page": 1, "start": 0, "end": len(text)}])
    m = documentspage.text(w, "doc")["marks"][0]
    js = text.encode("utf-16-le")
    assert js[m["s"] * 2:m["e"] * 2].decode("utf-16-le") == "quote"


def test_no_kept_text_gives_nothing(monkeypatch):
    w = fake()
    patch(monkeypatch, "", [])
    assert documentspage.text(w, "doc") == {"text": "", "pages": [], "marks": [], "records": {}}
    assert documentspage.text(w, "nowhere")["marks"] == []


def test_the_route_answers_this_wikis_own_script_only(tmp_path):
    httpd, w = site.serve(dynasty(tmp_path), 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/documents/text?b=nothing"
    try:
        urllib.request.urlopen(urllib.request.Request(url))
        raise AssertionError("served without the header")
    except urllib.error.HTTPError as exc:
        assert exc.code == 403
    got = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"X-Hydra-Review": "1"})))
    assert got == {"text": "", "pages": [], "marks": [], "records": {}}
    httpd.shutdown()


def test_the_script_keeps_its_event_contract():
    from pathlib import Path
    src = (Path(documentspage.__file__).parent.parent / "assets" / "documents.js").read_text(encoding="utf-8")
    for needle in ("'hydra:doc-mark'", "'hydra:doc-locate'", "/documents/text?b=", "#dc-text mark", "ev.preventDefault(); }"):
        assert needle in src
    assert "fetch('/documents/text" in src and src.index("fetch('/documents/text") > src.index("async function text(d)")   # only when the step opens
