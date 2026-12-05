"""B358 A3: saves take the write lock; the wiki says when it serves an older build; the CLI lock follows the command's archive."""
import json
import threading
import urllib.request

import pytest

from hydra.archive import writelock
from hydra.cli import init as hinit
from hydra.records import entities
from hydra.wiki import site
from test_wiki import dynasty


def test_wiki_says_when_the_newest_build_cannot_be_read(tmp_path, monkeypatch):
    root = dynasty(tmp_path)
    server, w = site.serve(root, 0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    get = lambda: urllib.request.urlopen(url).read().decode("utf-8")
    real = entities.catalog
    try:
        assert "Showing an older build" not in get()
        monkeypatch.setattr(entities, "catalog", lambda *a, **k: (_ for _ in ()).throw(OSError("torn")))
        assert "Showing an older build: the newest could not be read (" in get()
        monkeypatch.setattr(entities, "catalog", real)
        assert "Showing an older build" not in get()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_cli_lock_and_snapshot_find_the_archive_after_the_subcommand(tmp_path, monkeypatch):
    from hydra import cli
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    assert cli._archive_arg(["task", "new", str(root)]) == str(root)
    assert cli._archive_arg(["task", "new", "-x"]) is None
    held = []
    real = writelock.hold
    monkeypatch.setattr(writelock, "hold", lambda r, *a, **k: (held.append(r), real(r, *a, **k))[1])
    with cli._write_lock(["task", "new", str(root)]):
        pass
    assert held and str(held[0]) == str(root)
