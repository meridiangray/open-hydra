"""format-upgrade S6: every reader of the build asks `records.entities`, and the catalog keeps the build current. A
record changed and built by another process (`hydra build`, as the MCP or a run builds) reaches the Atlas of a wiki
already serving, `geo.query` and Labels, with no universe build by hand and no restart."""
import json
import re
import subprocess
import sys
import threading
import urllib.request

from hydra.archive import layout, writelock
from hydra.build import run as build
from hydra.enrich import labels
from hydra.geo import query
from hydra.records import entities
from hydra.wiki import site
from test_labgeo import _make  # noqa: F401


def _rename(root, old: str, name: str, country: str) -> str:
    """The record named `old` takes a new name and country, written into its collection file. -> its id."""
    f = root / layout.COLLECTIONS_DIR / "base.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    rec = next(r for r in recs if r["properties"]["name"] == [old])
    rec["properties"].update(name=[name], country=[country])
    f.write_text(json.dumps(recs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return rec["id"]


def _atlas(port: int) -> str:
    """The data the Atlas page draws (its geomap-data script)."""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/map", timeout=120) as r:
        page = r.read().decode("utf-8")
    return re.search(r"<script type=application/json id=geomap-data>(.*?)</script>", page, re.S).group(1)


def _stale(root) -> bool:
    return not json.loads((root / layout.UNIVERSE_PARSED / "report.json").read_text(encoding="utf-8"))["pages_built"]


def test_a_record_built_elsewhere_reaches_every_reader_with_no_universe_build_and_no_restart(built, monkeypatch):
    monkeypatch.setenv("HYDRA_NO_WARM", "1")
    root = built("labgeo", _make, "geo")
    httpd, _ = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert "Vale Holdings" in _atlas(httpd.server_port)
        rid = _rename(root, "Vale Holdings", "Vale Group", "ae")
        subprocess.run([sys.executable, "-m", "hydra", "build", str(root)], check=True, capture_output=True)
        assert _stale(root)                                             # the archive build wrote the canon alone

        atlas = _atlas(httpd.server_port)                               # the wiki already serving, not restarted
        assert "Vale Group" in atlas and "Vale Holdings" not in atlas
        cat = entities.catalog(root)
        assert not _stale(root) and httpd.current().generation == cat.build_id

        b = cat.body_of_record(rid)
        m = query.load(root)                                            # geo.query: the pages and geo/ of one build
        assert m.pages[b]["title"] == "Vale Group" and m.rows[b]["countries"] == ["ae"]
        assert labels._pages(root)[b]["title"] == "Vale Group"          # Labels
        assert labels.own_props(root, b)["country"] == ["ae"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_catalog_is_kept_per_stamp_and_the_last_one_served_while_another_writer_holds_the_archive(built):
    root = built("labgeo", _make, "geo")
    cat = entities.catalog(root)
    assert entities.catalog(root) is cat                                # nothing moved: the one kept, a few stats
    _rename(root, "Vale Holdings", "Vale Group", "ae")
    build.build_archive(root)
    assert _stale(root)

    held, done = threading.Event(), threading.Event()

    def writer():
        with writelock.hold(root, "another writer"):
            held.set()
            done.wait(60)
    t = threading.Thread(target=writer, daemon=True)
    t.start()
    try:
        assert held.wait(30)
        assert entities.catalog(root) is cat                            # served as it was, not waited for
        assert _stale(root)
    finally:
        done.set()
        t.join(30)
    now = entities.catalog(root)                                        # the writer is done: the pages made current
    assert now is not cat and not _stale(root)
    assert "Vale Group" in {p["title"] for p in now.pages.values()}
    assert entities.built(root).canon.keys() == now.canon.keys()
