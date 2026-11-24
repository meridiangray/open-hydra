"""D11: article sections: storage, the safe Markdown subset, forking, footnotes, the page, the POST routes."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from hydra.records import articles
from hydra.archive import history, layout
from hydra.wiki import site
from hydra.wiki.views import articleview

from test_wiki import dynasty

FROM = "enwiki:Test_page@123456"


@pytest.fixture
def root(tmp_path):
    return dynasty(tmp_path)


def king(root):
    w = site.Wiki(root)
    return w, next(b for b, p in w.pages.items() if p["title"] == "Old King")


def test_add_edit_move_delete_and_history(root):
    w, b = king(root)
    before = len(history.log(root))
    a = articles.add(root, b, "First", "Test text one.")
    c = articles.add(root, b, "Second", "Test text two.")
    assert (root / layout.ARTICLES_DIR / f"{b}.md").is_file()
    articles.move(root, b, c["id"], -1)
    assert [s["heading"] for s in articles.load(root, b)] == ["Second", "First"]
    articles.edit(root, b, a["id"], "First renamed", "Changed.")
    articles.delete(root, b, c["id"])
    got = articles.load(root, b)
    assert [(s["heading"], s["text"]) for s in got] == [("First renamed", "Changed.")]
    assert len(history.log(root)) >= before + 5
    articles.delete(root, b, a["id"])
    assert not (root / layout.ARTICLES_DIR / f"{b}.md").exists()
    with pytest.raises(articles.Refused):
        articles.add(root, b, "", "no heading")
    with pytest.raises(articles.Refused):
        articles.path(root, "../x")


def test_imported_is_read_only_until_forked(root):
    w, b = king(root)
    s = articles.add(root, b, "Lead", "Test import text.", from_=FROM)
    assert articles.is_imported(s) and s["licence"] == "CC BY-SA 4.0"
    with pytest.raises(articles.Refused):
        articles.replace_import(root, b, "s9", "x", FROM)
    articles.replace_import(root, b, s["id"], "Test import text, newer.", "enwiki:Test_page@999")
    f = articles.edit(root, b, s["id"], "Lead", "Our own words.")
    assert f["forked"] and f["from"] == "enwiki:Test_page@999" and f["licence"] == "CC BY-SA 4.0"
    with pytest.raises(articles.Refused):                      # now ours: an import no longer replaces it
        articles.replace_import(root, b, s["id"], "x", FROM)
    assert articles.load(root, b)[0]["text"] == "Our own words."


def test_marker_in_text_cannot_split_a_section(root):
    w, b = king(root)
    articles.add(root, b, "One", "a\n<!-- section s2 -->\nb")
    articles.add(root, b, "Two", "c")
    assert [s["text"] for s in articles.load(root, b)][1] == "c" and len(articles.load(root, b)) == 2


def test_markdown_is_a_safe_subset():
    md = articleview.markdown
    assert md("a <script>x</script> & b") == "<p>a &lt;script&gt;x&lt;/script&gt; &amp; b</p>"
    assert md("**bold** and *em* and _em2_") == "<p><strong>bold</strong> and <em>em</em> and <em>em2</em></p>"
    assert md("[ok](https://example.org/a?b=1&c=2)") == "<p><a href='https://example.org/a?b=1&amp;c=2' rel=noreferrer>ok</a></p>"
    assert "<a" not in md("[bad](javascript:alert(1))") and "<a" not in md("[bad](data:text/html,x)")
    assert md("- one\n- two\n\npara") == "<ul><li>one</li><li>two</li></ul><p>para</p>"
    assert md("1. a\n2. b") == "<ol><li>a</li><li>b</li></ol>"
    assert "<img" not in md("<img src=x onerror=y> ![i](http://x/y.png)")
    assert md("x[^src-1 p.23]y", lambda sid, at: f"<N {sid}|{at}>") == "<p>x<N src-1|p.23>y</p>"


def test_page_renders_sections_licence_and_footnotes(root):
    w, b = king(root)
    articles.add(root, b, "Lead", "Test imported words.", from_=FROM)
    articles.add(root, b, "Own", "Test own words.[^nosuch-source p.23] Again.[^nosuch-source p.23] And [^other]")
    w = site.Wiki(root)
    n = max([c["n"] for c in w.pages[b]["citations"]] or [0]) + 1
    html = w.render_page(site.Links(static=True), b)
    assert "class=articles" in html
    assert "Test imported words." in html and "oldid=123456" in html and "CC BY-SA 4.0" in html
    assert "<textarea" not in html and "data-a=edit" not in html           # static: nobody edits
    assert html.count(f"href='#cite-{n}'") == 2 and f"href='#cite-{n + 1}'" in html  # same source and place: one note
    assert f"id='cite-{n}'" in html and f"id='cite-{n + 1}'" in html and "nosuch-source, p.23" in html


def test_footnotes_follow_existing_numbering(root):
    w, b = king(root)
    p = w.pages[b]
    n = max([c["n"] for c in p["citations"]] or [0])
    notes = articleview.Notes(w, site.Links(static=True), p)
    assert f"#cite-{n + 1}'" in notes.mark("zz-1", "")
    assert notes.first == n + 1


def test_server_routes_and_editor_controls(root):
    httpd, w = site.serve(root, 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}"

    def post(path, data, header=True):
        req = urllib.request.Request(url + path, json.dumps(data).encode(),
                                     {"Content-Type": "application/json", **({"X-Hydra-Review": "1"} if header else {})})
        try:
            r = urllib.request.urlopen(req)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        b = next(k for k, p in w.pages.items() if p["title"] == "Old King")
        assert post("/article/add", {"body": b, "heading": "H", "text": "T"}, header=False)[0] == 403
        assert post("/article/add", {"body": "nonexistent1", "heading": "H", "text": "T"})[0] == 400
        assert post("/article/add", {"body": b, "heading": "", "text": "T"})[0] == 400
        assert post("/article/add", {"body": b, "heading": "Test heading", "text": "Test <b>text</b>"})[0] == 200
        sid = articles.load(root, b)[0]["id"]
        code, out = post("/article/preview", {"body": b, "text": "**x** <i>y</i>"})
        assert code == 200 and out["html"] == "<p><strong>x</strong> &lt;i&gt;y&lt;/i&gt;</p>"
        page = urllib.request.urlopen(f"{url}/e/{b}").read().decode()
        assert "Test heading" in page and "Test &lt;b&gt;text&lt;/b&gt;" in page and "class='art-tools m-only'" in page
        assert post("/article/edit", {"body": b, "id": sid, "heading": "Renamed", "text": "New"})[0] == 200
        assert post("/article/move", {"body": b, "id": sid, "delta": 1})[0] == 200
        assert post("/article/delete", {"body": b, "id": sid})[0] == 200
        assert articles.load(root, b) == []
    finally:
        httpd.shutdown()
        httpd.server_close()
