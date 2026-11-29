"""The Documents Trace's rows (wiki/pages/doctrace.py, B81): found.py's rows named for the rail, and the route that serves them."""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_found import arch  # noqa: E402,F401
from hydra.archive import layout  # noqa: E402
from hydra.archive.history import categories  # noqa: E402
from hydra.cli import init as hinit  # noqa: E402
from hydra.universe import build  # noqa: E402
from hydra.wiki import site  # noqa: E402
from hydra.wiki.pages import doctrace, documentspage  # noqa: E402
from hydra.wiki.links import Links  # noqa: E402


def _make(root):
    from conftest import built_copy  # noqa: F401
    root = hinit.create(root, name="a", prefix="a")
    shutil.copytree(src / layout.COLLECTIONS_DIR, root / layout.COLLECTIONS_DIR, dirs_exist_ok=True)
    shutil.copytree(src / layout.SOURCE_ENTRIES, root / layout.SOURCE_ENTRIES, dirs_exist_ok=True)
    build.build(root)
    return root


def wiki(arch):
    global src
    src = arch
    from conftest import built_copy
    return site.Wiki(built_copy("doctrace", _make, arch.parent / "built"))


def source_body(w):
    return next(c["body"] for c in w.source_catalog["documents"] if c["title"] == "The Book")


def test_a_row_carries_its_name_its_kind_and_the_ends_of_a_link(arch):
    w = wiki(arch)
    got = doctrace.found(w, source_body(w))
    rows = {r["record"]: r for r in got["rows"]}
    assert rows["per-rock"]["n"] == "Mr. Rockefeller" and rows["per-rock"]["k"] == "Person" and rows["per-rock"]["b"]
    own = rows["own-url"]
    assert own["k"] == "Ownership" and own["n"] == "" and [e["n"] for e in own["ends"]] == ["Mr. Rockefeller", "Maid of Erie"]
    assert own["ends"][0]["b"] == rows["per-rock"]["b"]
    assert rows["evt-late"]["k"] == "Event" and rows["evt-late"]["cat"] == "event"


def test_the_categories_and_icons_are_the_ones_the_rows_hold(arch):
    w = wiki(arch)
    got = doctrace.found(w, source_body(w))
    keys = [c[0] for c in got["cats"]]
    assert set(keys) == {r["cat"] for r in got["rows"]}
    table = [c[0] for c in categories.CATEGORIES]
    assert keys == sorted(keys, key=table.index)                        # the table's order
    assert [c[2] for c in got["cats"] if c[0] == "ent"] == ["users"] and "users" in got["icons"]


def test_a_page_that_is_not_a_kept_source_raises(arch):
    w = wiki(arch)
    other = next(b for b, p in w.pages.items() if p["title"] == "Mr. Rockefeller")
    with pytest.raises(doctrace.Error):
        doctrace.found(w, other)
    with pytest.raises(doctrace.Error):
        doctrace.found(w, "nothere")


def test_the_page_loads_the_trace_and_a_static_site_does_not(arch):
    w = wiki(arch)
    live = documentspage.render(w, Links(static=False))
    assert "doctrace.js" in live and "data-tab=page" in live
    assert json.loads(live.split("id=dc-data>")[1].split("</script>")[0])["trace"] is True
    static = documentspage.render(w, Links(static=True))
    assert json.loads(static.split("id=dc-data>")[1].split("</script>")[0])["trace"] is False


def test_the_route_serves_the_rows_to_this_wiki_only(arch):
    import threading
    import urllib.error
    import urllib.request
    w = wiki(arch)
    httpd, _ = site.serve(w.root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    at = httpd.server_address[1]
    try:
        def get(b, **headers):
            req = urllib.request.Request(f"http://127.0.0.1:{at}/documents/found?b={b}", headers=headers)
            return urllib.request.urlopen(req)
        got = json.loads(get(source_body(w), **{"X-Hydra-Review": "1"}).read())
        assert {r["record"] for r in got["rows"]} >= {"per-rock", "evt-late"} and got["by_time"]
        for headers, code in (({}, 403), ({"X-Hydra-Review": "1", "Host": "elsewhere.example"}, 403)):
            with pytest.raises(urllib.error.HTTPError) as err:
                get(source_body(w), **headers)
            assert err.value.code == code
        with pytest.raises(urllib.error.HTTPError) as err:
            get("nothere", **{"X-Hydra-Review": "1"})
        assert err.value.code == 404
    finally:
        httpd.shutdown()


def test_the_selected_cards_trace_has_one_line_per_source_the_entity_is_found_in(arch):
    w = wiki(arch)
    rock = next(r for r in doctrace.found(w, source_body(w))["rows"] if r["record"] == "per-rock")["b"]
    lines = doctrace.of_entity(w, rock)
    assert [x["t"] for x in lines] == ["The Book"] and lines[0]["b"] == source_body(w)
    assert lines[0]["cat"] and lines[0]["record"] and "pages" in lines[0]
    assert w.card(Links(static=False), rock)["trace"] == lines
    assert doctrace.of_entity(w, source_body(w)) == []                  # a source is not found in itself


def test_a_row_carries_its_own_date_and_the_date_order_puts_the_dated_first(arch):
    w = wiki(arch)
    got = doctrace.found(w, source_body(w))
    rows = {r["record"]: r for r in got["rows"]}
    assert rows["evt-gone"]["date"] == "1871-05" and rows["evt-gone"]["d"] == "May 1871"
    assert rows["evt-late"]["d"] == "" and rows["per-rock"]["date"] is None
    text = [r["record"] for r in got["rows"]]
    assert got["by_date"] == ["evt-gone"] + [i for i in text if i != "evt-gone"]
