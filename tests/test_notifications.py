"""Notifications (wiki/notifications.py, assets/notify.js): each type read from data the archive keeps, on a scratch
archive: a history step that adds a collection, a source, a geo link; a new open question; a task blocked or done; a
rebuild behind the reader; steps not saved. A list opened is read; the badge is the first waiting type."""
import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from hydra.agents import tasks
from hydra.archive import layout, vcs
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.wiki.pages import notifications as N
from hydra.wiki.look import assets

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def commit(root, msg):
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", msg)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("nt") / "nt"
    hinit.create(root, name="nt", prefix="nt", universe=True)
    recs = [P("ann", "Person", name="Ann Lee", birthDate="1950"), P("v1", "Company", name="Vale Holdings"),
            P("o1", "Person", name="Dee Park", birthDate="1950"), P("o2", "Person", name="Dee Park", birthDate="1951")]
    (root / "collections" / "nt.json").write_text(json.dumps(recs), encoding="utf-8")
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0
    git(root, "init", "-q")
    (root / ".gitignore").write_text(vcs.ignore_text(), encoding="utf-8")
    commit(root, "start")
    return root


@pytest.fixture()
def root(built, tmp_path):
    out = tmp_path / "a"
    shutil.copytree(built, out)
    return out


def write(root, name, recs, rel=None):
    f = root / (rel or f"{layout.COLLECTIONS_DIR}/{name}.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(recs), encoding="utf-8")
    return commit(root, f"wrote {name}")


def minis(line):
    return {(t, n, add) for t, n, add in line["m"]}


def test_what_is_already_there_is_seen_the_first_time(root):
    s = N.state(root)
    assert not set(s["types"]) & {"geo", "src", "col", "rev", "err", "ask", "done"}
    assert s["top"] == ""
    assert json.loads((root / layout.UI_DIR / "settings.json").read_text(encoding="utf-8"))[N.SEEN_KEY]


def test_a_new_collection_appears_with_its_records_by_type_and_seen_clears_it(root):
    N.state(root)
    sid = write(root, "extra", [P("c1", "Company", name="Alpha Co"), P("c2", "Company", name="Beta Co"),
                                P("own", "Ownership", owner="Alpha Co", asset="Beta Co")])
    s = N.state(root)
    col = s["types"]["col"]
    assert col["n"] == 1 and s["top"] == "col"
    line = col["lines"][0]
    assert line["t"] == "extra" and line["u"] and line["href"] == f"/changes/{sid}"
    company = N._token("Company")
    assert (company, 2, True) in minis(line) and (N._token("Ownership"), 1, True) in minis(line)   # each tie type has its own icon (CZ319)
    assert all(t in s["icons"] for t, _, _ in line["m"])
    N.seen(root, ["col"])
    s = N.state(root)
    assert "col" not in s["types"]


def test_a_new_source_counts_the_records_that_cite_it(root):
    N.state(root)
    write(root, "src-report", [P("doc-r1", "Article", title="A Report")], rel=f"{layout.SOURCE_ENTRIES}/src-report.json")
    write(root, "cited", [P("p1", "Person", name="Cy Moss", sources="doc-r1"), P("p2", "Person", name="Di Moss", sources="doc-r1")])
    s = N.state(root)
    src = s["types"]["src"]
    assert src["n"] == 1
    assert src["lines"][0]["t"] == "A Report" and (N._token("Person"), 2, True) in minis(src["lines"][0])
    assert s["types"]["col"]["n"] == 1                                   # the citing records came in a new collection


def test_a_geo_link_appears_named_by_its_entity(root):
    N.state(root)
    write(root, "geo", [P("pla-1", "Place", name="Galveston"),
                        P("sit-1", "GeoLink", entity="nt:ann", location="pla-1", role="birth")])
    s = N.state(root)
    geo = s["types"]["geo"]
    assert geo["n"] == 1
    line = geo["lines"][0]
    assert line["t"] == "Ann Lee" and minis(line) == {("map-pin", 1, True), ("link", 1, True)}
    recs = json.loads((root / "collections" / "geo.json").read_text(encoding="utf-8"))
    recs[0]["properties"]["name"] = ["Galveston, Texas"]
    write(root, "geo", recs)
    s = N.state(root)
    assert s["types"]["geo"]["n"] == 2 and minis(s["types"]["geo"]["lines"][0]) == {("pencil", 1, False)}
    N.seen(root, ["geo"])
    assert "geo" not in N.state(root)["types"]


def test_a_new_review_question_is_counted_per_kind(root):
    N.state(root)
    recs = json.loads((root / "collections" / "nt.json").read_text(encoding="utf-8"))
    recs += [P("e1", "Person", name="Eve Kay", birthDate="1960"), P("e2", "Person", name="Eve Kay", birthDate="1961")]
    (root / "collections" / "nt.json").write_text(json.dumps(recs), encoding="utf-8")
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0
    s = N.state(root)
    rev = s["types"]["rev"]
    assert rev["n"] >= 1
    dup = next(l for l in rev["lines"] if l["t"] == "Duplicates")
    assert dup["u"] and dup["href"] == "/review#merge" and all(not add for _, _, add in dup["m"])
    N.seen(root, ["rev"])
    assert "rev" not in N.state(root)["types"]


def test_tasks_blocked_need_you_and_tasks_done_are_done(root):
    N.state(root)
    a = tasks.create_task(root, "Find the ministers", confirm=True)
    b = tasks.create_task(root, "Check the dates", confirm=True)
    tasks.close_task(root, a["id"], status="blocked", summary="which Ministry?")
    tasks.close_task(root, b["id"], status="done", force=True)
    s = N.state(root)
    assert s["types"]["ask"]["lines"][0]["t"] == "Find the ministers" and s["types"]["ask"]["n"] == 1
    assert s["types"]["done"]["lines"][0]["t"] == "Check the dates"
    assert s["top"] == "ask"


def test_rebuild_failed_then_built(root):
    N.state(root)
    N.rebuilt(root, "failed")
    s = N.state(root)
    assert s["top"] == "err" and s["types"]["err"]["lines"][0]["t"] == "Rebuild"
    N.rebuilt(root, "built")                                             # retried: the failure goes
    s = N.state(root)
    assert "err" not in s["types"] and s["top"] == "done"
    N.rebuilt(root, "fresh")                                             # nothing rebuilt: nothing said
    assert N.state(root)["top"] == "done"


def test_priority_failed_needs_you_done_then_the_domain_types(root):
    N.state(root)
    write(root, "extra", [P("c1", "Company", name="Alpha Co")])
    write(root, "geo", [P("pla-1", "Place", name="Galveston")])
    a = tasks.create_task(root, "Find the ministers", confirm=True)
    tasks.close_task(root, a["id"], status="blocked", summary="which?")
    N.rebuilt(root, "failed")
    s = N.state(root)
    assert s["order"][:5] == ["err", "ask", "geo", "col", "save"] and s["top"] == "err"
    N.seen(root, ["err"])
    assert N.state(root)["top"] == "ask"
    N.seen(root, ["ask"])
    assert N.state(root)["top"] == "geo"
    N.seen(root, ["geo"])
    assert N.state(root)["top"] == "col"
    N.seen(root, ["col"])
    s = N.state(root)
    assert s["top"] == "" and s["order"] == ["save"]                       # Save waits in the menu, never on the badge


def test_save_waits_until_saved_and_seen_does_not_clear_it(root):
    N.state(root)
    write(root, "extra", [P("c1", "Company", name="Alpha Co")])
    s = N.state(root)
    assert s["types"]["save"]["n"] >= 1 and s["types"]["save"]["lines"][0]["href"].startswith("/changes/")
    assert "save" not in N.state(root, writable=False)["types"]
    N.seen(root, ["save"])
    assert "save" in N.state(root)["types"]
    commit(root, "Saved\n\nKind: save")
    assert "save" not in N.state(root)["types"]


def test_routes_read_and_mark_seen(root):
    from hydra.wiki import site
    N.state(root)
    write(root, "extra", [P("c1", "Company", name="Alpha Co")])
    httpd, _ = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(data, header=True):
        req = urllib.request.Request(url + "/notifications/seen", json.dumps(data).encode(),
                                     {"Content-Type": "application/json", **({"X-Hydra-Review": "1"} if header else {})})
        try:
            r = urllib.request.urlopen(req)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        got = json.loads(urllib.request.urlopen(url + "/notifications.json").read())
        assert got["top"] == "col" and got["types"]["col"]["n"] == 1
        assert post({"types": ["col"]}, header=False)[0] == 403
        assert post({"types": "col"})[0] == 400
        code, got = post({"types": ["col"]})
        assert code == 200 and "col" not in got["types"]
        page = urllib.request.urlopen(url + "/").read().decode()
        assert "/a/notify." in page and page.index("/a/act.") < page.index("/a/notify.")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_client_is_the_rail_component():
    js, css = assets.text("notify.js"), assets.text("minirail.css")
    assert "/notifications.json" in js and "/notifications/seen" in js and "X-Hydra-Review" in js
    assert "#hydra-act-layer>.nt-menu" in css and ".nt-win .mc .add::before" in css
    assert "prefers-reduced-motion:reduce){#hydra-act-layer>.ch-btn .nb.ask" in css
    assert ".nt-menu" not in assets.text("wiki.css") and ".nt-win" not in assets.text("wiki.css")
    assert "chatEls" in assets.text("act.js") and "HydraNotify?.panel(" in assets.text("act.js") and "HydraNotify?.menu()" not in assets.text("act.js")   # B90: the bell opens the panel; the chat always opens the chat
