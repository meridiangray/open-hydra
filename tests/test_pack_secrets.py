"""Packs carry their packages (G1); no secrets in packs or history (G12)."""
import zipfile

import pytest

from hydra.machine import packages as P
from hydra.archive import secretfiles
from hydra.archive.history import store as history, saves
from hydra.cli import pack as hpack
from test_packages import make


@pytest.fixture
def arch(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "reg"))
    root = tmp_path / "arch"
    (root / ".hydra").mkdir(parents=True)
    (root / "collections").mkdir()
    (root / "hydra.yaml").write_text("name: Demo\nformat: 4\n", encoding="utf-8")
    return tmp_path, root


def test_pack_carries_the_locked_package_and_opens_on_a_fresh_machine(arch, monkeypatch):
    tmp, root = arch
    P.install(make(tmp, icon="carried"), "machine", root)
    out, n, _ = hpack.pack(root, tmp / "a.hydra")
    names = zipfile.ZipFile(out).namelist()
    assert any(x.startswith(".hydra/packages/vendor/") and x.endswith("icons/carried.svg") for x in names)
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp / "other-machine"))      # a fresh machine store
    P.invalidate()
    dest, _ = hpack.unpack(out, tmp / "opened")
    assert [p["name"] for p in P.active(dest)] == ["example/symbols"]
    assert (P.dirs(dest, "icons")[0] / "carried.svg").is_file()


def test_without_packages_keeps_the_pack_small(arch):
    tmp, root = arch
    P.install(make(tmp, icon="small"), "machine", root)
    out, _, _ = hpack.pack(root, tmp / "b.hydra", with_packages=False)
    assert not any("/vendor/" in x for x in zipfile.ZipFile(out).namelist())


def test_ui_settings_stay_out_of_a_pack_unless_asked(arch):
    tmp, root = arch
    (root / ".hydra" / "ui").mkdir()
    (root / ".hydra" / "ui" / "settings.json").write_text("{}", encoding="utf-8")
    assert ".hydra/ui/settings.json" not in zipfile.ZipFile(hpack.pack(root, tmp / "c.hydra")[0]).namelist()
    assert ".hydra/ui/settings.json" in zipfile.ZipFile(hpack.pack(root, tmp / "d.hydra", with_ui=True)[0]).namelist()


@pytest.mark.parametrize("name", ["server.pem", "a.key", "id_rsa", "id_rsa.pub", "id_ed25519", ".env", ".env.local",
                                  "secrets.yaml", "x.p12", "x.pfx", "credentials.json", "sub/Credentials.JSON"])
def test_secret_names_are_recognised(name):
    assert secretfiles.is_secret(name)


@pytest.mark.parametrize("name", ["keys.yaml", "environment.md", "people.json", "monkey.txt", "secret-santa.json"])
def test_ordinary_names_are_not_secrets(name):
    assert not secretfiles.is_secret(name)


def test_pack_refuses_a_secret_by_name(arch):
    tmp, root = arch
    (root / "collections" / "credentials.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        hpack.pack(root, tmp / "e.hydra")
    assert "collections/credentials.json" in str(e.value) and "secret" in str(e.value) and "\n" not in str(e.value)
    assert not (tmp / "e.hydra").exists()


def test_history_snapshot_refuses_a_secret_by_name(arch):
    tmp, root = arch
    assert history.snapshot(root, "first") is not None
    (root / ".hydra" / "deploy.pem").write_text("-----BEGIN-----", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        history.snapshot(root, "second")
    assert ".hydra/deploy.pem" in str(e.value)
    with pytest.raises(SystemExit):
        saves.save(root, "a save")
    (root / ".hydra" / "deploy.pem").unlink()
    assert history.snapshot(root, "third", force=True)


def test_citation_period_sits_inside_the_closing_quote():
    from hydra.wiki.views import articleview
    from hydra.wiki.pages import sourcebrowser

    class L:
        static = False
        page = staticmethod(lambda b: "/p/" + b)
    class W:
        root = None
    import hydra.wiki.look.icons as icons
    icons_svg, icons.svg = icons.svg, lambda *a, **k: ""
    try:
        html = sourcebrowser.cite_html(W(), L, {"title": "A Title", "author": "Ann", "body": "", "url": "http://x.org/a", "publisher": "Pub"})
        assert "A Title</a>.” " in html and "”." not in html
        assert "Why?” " in sourcebrowser.cite_html(W(), L, {"title": "Why?", "body": "", "url": "", "author": ""})
    finally:
        icons.svg = icons_svg
    import inspect
    assert "&rdquo;," not in inspect.getsource(articleview) and ",&rdquo; " in inspect.getsource(articleview)
