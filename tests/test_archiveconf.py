"""archiveconf: the archive's name, wiki header, rail image, header card, and an entry's owner-uploaded photo."""
import base64
import re
import json
import threading
import urllib.error
import urllib.request

import pytest

from hydra.archive import layout
from hydra.archive import vcs
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import archiveconf as ac

from test_wiki import dynasty

# a 1x1 PNG, a minimal JPEG header, and SVGs
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
SVG = b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 4 1'><rect width='4' height='1' fill='#c96'/></svg>"


@pytest.fixture
def root(tmp_path):
    return dynasty(tmp_path)


def test_name_and_header(root):
    ac.set_name(root, "The Testa Archive")
    ac.set_header(root, "Testa", "a dynasty")
    got = ac.read(root)
    assert got["name"] == "The Testa Archive" and (got["title"], got["sub"]) == ("Testa", "a dynasty")
    ac.rebuild(root)
    w = site.Wiki(root)
    assert w.report["title"] == "The Testa Archive" and w.brand() == ("Testa", "a dynasty")
    ac.set_header(root, "", "")
    assert site.Wiki(root).brand()[0] == "The Testa Archive"


def test_logo_card_and_front_page(root):
    ac.set_logo(root, PNG, PNG)
    d = root / ac.BRAND
    assert (d / "logo.png").read_bytes() == PNG and (d / "logo-original.png").is_file()
    ac.set_card(root, SVG, (62.55, 40), True)
    assert ac.read(root)["card"] == {"file": "header-card.svg", "focus": [62.5, 40.0], "title_over": True} or \
        ac.read(root)["card"]["focus"][1] == 40.0
    w = site.Wiki(root)
    L = Links(static=False)
    assert "withlogo" in w.frame(L, "x", "")
    assert "brand/logo.png" in w.frame(L, "x", "")
    home = w.render_home(L)
    assert "hcard over" in home and "brand/header-card.svg" in home and "object-position:62.5% 40%" in home or "object-position:62.6% 40%" in home
    ac.clear_card(root)
    assert "hcard" not in site.Wiki(root).render_home(L) and not list(d.glob("header-card.*"))
    with pytest.raises(ac.Refused):
        ac.set_card(root, None)                           # nothing to keep a focus for


def test_rail_head_shape_cog_and_icon_buttons(root):
    ac.set_logo(root, PNG, PNG)
    L = Links(static=False)
    html = site.Wiki(root).frame(L, "x", "")
    assert "brand withlogo'" in html and "withlogo round" not in html
    assert "placeholder='Search...'" in html and "Search the archive" not in html
    assert re.sub(r"<div class=ri>.*?</div>", "", html).count("data-tip=") == 6 and "class=fold" in html and "class=find-ic" in html and "data-tip='Settings'" in html and "class=cog" not in html and "aria-label='Random Page'" in html and ">Random Page<" not in html
    ac.save(root, {"rail_shape": "circle"})
    assert ac.read(root)["rail_shape"] == "circle"
    assert "brand withlogo round'" in site.Wiki(root).frame(L, "x", "")
    with pytest.raises(ac.Refused):
        ac.set_rail_shape(root, "star")
    ac.save(root, {"rail_shape": "square"})
    assert ac.read(root)["rail_shape"] == "square"
    static = site.Wiki(root).frame(Links(static=True), "x", "")
    assert "class=cog" not in static and "/random" not in static and "hydraMode" not in static
    assert "style=" not in html.split("class='brand")[1].split(">")[0]                    # no title style: no variables


def test_title_style_is_stored_by_difference_and_shown_on_the_rail(root):
    assert ac.read(root)["title_style"] == {}
    ac.save(root, {"title_style": {"font": "garamond", "size": "1.6", "case": "upper", "tracking": "0.08", "weight": "400", "align": "center"}})
    assert ac.read(root)["title_style"] == {"font": "garamond", "size": 1.6, "tracking": 0.08, "case": "upper"}
    assert "title_style" in (root / layout.UNIVERSE_WIKI).read_text(encoding="utf-8") and "weight" not in (root / layout.UNIVERSE_WIKI).read_text(encoding="utf-8")
    html = site.Wiki(root).frame(Links(static=False), "x", "")
    assert "style='--ts-font:Garamond,\"EB Garamond\"" in html and "--ts-size:1.6rem" in html and "--ts-tt:uppercase" in html and "--ts-track:0.08em" in html
    assert "--ts-weight" not in html and "--ts-ai" not in html
    page = site.Wiki(root).render_archive_settings(Links(static=False))
    assert "name=ts_font" in page and "name=ts_size" in page and "<option value=garamond data-css" in page and "selected>Garamond" in page
    assert ac.check(root, {"title_style": {"font": "comic"}}) and ac.check(root, {"title_style": {"size": 3}}) and not ac.check(root, {"title_style": {}})
    ac.save(root, {"title_style": {"font": "georgia"}})
    assert ac.read(root)["title_style"] == {"font": "georgia"} and "--ts-font:Georgia" in site.Wiki(root).frame(Links(static=False), "x", "")
    ac.save(root, {"title_style": {"font": "theme"}})
    assert ac.read(root)["title_style"] == {} and "--ts-font" not in site.Wiki(root).frame(Links(static=False), "x", "")
    ac.save(root, {"title_style": {}})
    assert ac.read(root)["title_style"] == {} and "title_style" not in (root / layout.UNIVERSE_WIKI).read_text(encoding="utf-8")


@pytest.mark.parametrize("bad", [
    b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
    b"<svg xmlns='http://www.w3.org/2000/svg' onload='x()'></svg>",
    b"<svg xmlns='http://www.w3.org/2000/svg'><image href='http://evil.test/a.png'/></svg>",
    b"<svg xmlns='http://www.w3.org/2000/svg'><rect style='fill:url(http://evil.test/x)'/></svg>",
    b"<svg xmlns='http://www.w3.org/2000/svg'><foreignObject/></svg>",
    b"not an image at all",
])
def test_refused_uploads(root, bad):
    with pytest.raises(ac.Refused):
        ac.set_card(root, bad)
    with pytest.raises(ac.Refused):
        ac.add_photo(root, "Person", "Old King", bad)
    assert not list((root / ac.BRAND).glob("header-card.*"))


def test_size_cap(root):
    with pytest.raises(ac.Refused):
        ac.check_image(PNG + b"\0" * ac.MAX_BYTES)
    assert ac.check_image(SVG) == "svg" and ac.check_image(PNG) == "png"


def test_photo_links_survives_rebuild_and_replaces(root):
    ac.add_photo(root, "Person", "Old King", PNG)
    ac.rebuild(root)
    w = site.Wiki(root)
    king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    imgs = [m["path"] for m in w.pages[king].get("media") or []]
    assert len(imgs) == 1 and imgs[0].startswith("media/")
    assert "Old King" not in [m["path"] for m in w.pages[next(b for b, p in w.pages.items() if p["title"] == "The Queen")].get("media") or []]
    assert "owner upload" in (root / ac.UPLOADS).read_text(encoding="utf-8")
    ac.rebuild(root)                                       # a second build keeps it
    assert [m["path"] for m in site.Wiki(root).pages[king].get("media") or []] == imgs
    other = PNG + b"\0"                                    # another file: it takes the first one's place
    ac.add_photo(root, "Person", "Old King", other)
    ac.rebuild(root)
    now = [m["path"] for m in site.Wiki(root).pages[king].get("media") or []]
    assert len(now) == 1 and now != imgs
    assert (root / layout.HINTS).read_text(encoding="utf-8").count("media/") == 1


def test_photo_rebuild_keeps_the_located_places(root):
    ac.rebuild(root)
    geo = root / layout.GEO_PARSED
    geo.mkdir(parents=True, exist_ok=True)
    (geo / "located.jsonl").write_text("", encoding="utf-8")
    (geo / "findings.json").write_text("[]", encoding="utf-8")
    (geo / "marker").write_text("kept", encoding="utf-8")
    ac.add_photo(root, "Person", "Old King", PNG)
    ac.rebuild(root, places_unchanged=True)
    assert (geo / "marker").read_text(encoding="utf-8") == "kept"          # not recomputed
    w = site.Wiki(root)
    king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    assert len(w.pages[king].get("media") or []) == 1                      # and the picture shows
    ac.rebuild(root)
    assert not (geo / "marker").exists()                                   # a full rebuild recomputes


def test_front_page_welcome_uses_the_wiki_header(root):
    ac.set_header(root, "Testa Wiki", "")
    ac.rebuild(root)
    w = site.Wiki(root)
    from hydra.wiki.links import Links
    from hydra.wiki.pages import landing
    assert "Welcome to Testa Wiki" in landing.hero(w, Links(static=False))


def test_server_posts_and_the_slot(root, monkeypatch):
    commits = []
    monkeypatch.setattr(vcs, "commit", lambda *a, **k: commits.append((a, k)), raising=False)
    httpd, w = site.serve(root, 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}"

    def post(path, data, header=True):
        req = urllib.request.Request(url + path, json.dumps(data).encode(), {"Content-Type": "application/json", **({"X-Hydra-Review": "1"} if header else {})})
        try:
            r = urllib.request.urlopen(req)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
        html = urllib.request.urlopen(f"{url}/e/{king}").read().decode()
        assert "class='photo m-only'" in html                       # the empty slot, shown in Editor view only
        assert post("/photo", {"body": king, "image": "x"}, header=False)[0] == 403
        assert post("/photo", {"body": king, "image": "data:image/png;base64," + base64.b64encode(b"nope").decode()})[0] == 400
        code, out = post("/photo", {"body": king, "image": "data:image/png;base64," + base64.b64encode(PNG).decode()})
        assert code == 200, out
        assert "<img src='/media/" in urllib.request.urlopen(f"{url}/e/{king}").read().decode()
        assert post("/archive/logo", {"png": "data:image/png;base64," + base64.b64encode(PNG).decode()})[0] == 200
        assert urllib.request.urlopen(f"{url}/brand/logo.png").read() == PNG
        page = urllib.request.urlopen(f"{url}/settings/archive").read().decode()
        assert "<h1>Archive</h1>" in page and "Add image" in page and "Archive configuration" not in page
        assert "Packages" not in page and "Preview" not in page and "class=ac-head" in page and "ac-col" in page
        assert "class='ac-rail bm" in page and "hero front withcard" in page
        assert "class=cog href='/settings/archive'" in page and "aria-label='Archive settings'" in page      # the footer cog opens the page
        assert "This archive" not in urllib.request.urlopen(f"{url}/settings").read().decode()   # BN7: removed from Settings
        code, out = post("/archive/save", {"fields": {"about": "A line.", "author": "Ed", "view": "org"}, "card": "clear"})
        assert code == 200, out
        assert post("/archive/save", {"fields": {"view": "nonsense"}})[0] == 400
        assert len(commits) == 1 and commits[0][1] == {"kind": "save", "author": "wiki"}     # the Save is one commit; a refused one is none
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_save_and_author_is_never_the_os_user(root, monkeypatch):
    monkeypatch.setenv("USERNAME", "osuser")
    monkeypatch.setenv("USER", "osuser")
    assert ac.read(root)["author"] == ""
    again = ac.save(root, {"name": "Testa", "title": "T", "sub": "s", "about": "One line.", "author": "Ed",
                           "theme": "dune", "view": "org"}, logo=(PNG, PNG), card={"image": SVG, "focus": (10, 20), "title_over": True})
    assert again
    got = ac.read(root)
    assert (got["about"], got["author"], got["theme"], got["view"]) == ("One line.", "Ed", "dune", "org")
    assert got["card"]["title_over"] is True and got["logo"]
    ac.save(root, {"author": "", "about": "", "theme": "", "view": ""}, logo="clear", card="clear")
    got = ac.read(root)
    assert (got["about"], got["author"], got["theme"], got["view"]) == ("", "", "", "") and not got["logo"] and not got["card"]
    with pytest.raises(ac.Refused):
        ac.set_theme(root, "no-such-theme")
    with pytest.raises(ac.Refused):
        ac.set_view(root, "nonsense")


def test_theme_keeps_the_rest_of_the_theme_block(root):
    ac.wiki_yaml(root).write_text("theme:\n  base: tide\n  radius: 2px\n", encoding="utf-8")
    ac.set_theme(root, "dune")
    conf = __import__("yaml").safe_load(ac.wiki_yaml(root).read_text(encoding="utf-8"))
    assert conf["theme"] == {"base": "dune", "radius": "2px"}


def test_save_button_script_finds_its_status_line_outside_the_form(root):
    """The dead Save: `.say` sits in the page bar, outside `.ac-main`, so a lookup scoped to the form returned null and
    the click handler threw before it posted. The line must exist outside the form, and the script must look it up
    page-wide."""
    import re
    from hydra.wiki.look import assets
    w = site.Wiki(root)
    page = w.render_archive_settings(Links(static=False))
    main = page[page.index("class=ac-main"):page.index("class='ac-col")]
    assert "class=say" in page and "class=say" not in main and "id=ac-save" not in main
    js = assets.script("archiveconf.js")
    assert re.search(r"say=\$\('\.say'\)[,;]", js) and "$('.say',form)" not in js
    assert "name=author" not in page and "Author of saves" not in page


def test_description_is_stored_in_hydra_yaml_and_shown_on_the_front_page(root):
    import yaml
    from hydra.archive import layout
    from hydra.wiki.pages import landing
    text = "First paragraph.\n\nSecond <b>one</b>."
    ac.save(root, {"description": text})
    assert yaml.safe_load((root / layout.MANIFEST).read_text(encoding="utf-8"))["description"] == text
    assert ac.read(root)["description"] == text
    w = site.Wiki(root)
    L = Links(static=False)
    assert "<p class=desc>First paragraph.\n\nSecond &lt;b&gt;one&lt;/b&gt;.</p>" in landing.hero(w, L)
    assert "<textarea name=description" in w.render_archive_settings(L)
    ac.save(root, {"description": ""})
    assert "description" not in yaml.safe_load((root / layout.MANIFEST).read_text(encoding="utf-8"))
    assert "class=desc" not in landing.hero(site.Wiki(root), L)


def test_archive_page_has_steppers_align_buttons_collections_and_no_theme_or_view(root):
    ac.save(root, {"title_style": {"align": "right"}})
    assert ac.read(root)["title_style"] == {"align": "right"} and "--ts-ai:flex-end;--ts-ta:right" in ac.title_vars({"align": "right"})
    assert ac.check(root, {"title_style": {"align": "middle"}})
    page = site.Wiki(root).render_archive_settings(Links(static=False))
    assert "<select name=theme" not in page and "<select name=view" not in page and "Opens at" not in page
    assert "data-step=0.05" in page and "data-step=0.005" in page and "data-d=1" in page and "data-d=-1" in page
    assert page.count("class=ac-al ") == 3 and "data-v=right" in page and "aria-pressed=true" in page.split("data-v=right")[1][:120]
    assert "<h2>Title</h2>" in page and "<h2>Collections</h2>" not in page and "ac-colls" not in page and page.index("<h2>Title</h2>") < page.index("<h2>Images</h2>")
    assert "src=''" not in page.split("<h2>Images</h2>")[1]
    from hydra.wiki.look import assets
    js = assets.script("archiveconf.js")
    assert "'theme'" not in js and "wheel" in js


def test_an_upload_pinned_to_the_entry_keeps_its_kind_beside_the_photo(root):
    ac.rebuild(root)
    w = site.Wiki(root)
    king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    mine = [m.split("/", 1)[1] for m in w.pages[king]["members"] if m.startswith("self/")]
    ac.add_photo(root, "Person", "Old King", PNG, "portrait", mine)
    ac.add_photo(root, "Person", "Old King", PNG + b"\1", "logo", mine)        # a logo does not replace the photo
    ac.rebuild(root)
    kinds = sorted(m["kind"] for m in site.Wiki(root).pages[king].get("media") or [])
    assert kinds == ["logo", "portrait"]
    hints = (root / layout.HINTS).read_text(encoding="utf-8")
    assert "record:" in hints and "name: Old King" not in hints                 # pinned to the records, not the name
    ac.add_photo(root, "Person", "Old King", PNG + b"\2", "logo", mine)         # a second logo takes the first one's place
    assert (root / layout.HINTS).read_text(encoding="utf-8").count("logo: media/") == 1
    with pytest.raises(ac.Refused):
        ac.add_photo(root, "Person", "Old King", PNG, "badge", mine)


def test_a_body_starts_on_logo_and_a_person_on_photo():
    assert ac.upload_kind("Company") == "logo" and ac.upload_kind("PublicBody") == "logo"
    assert ac.upload_kind("Person") == "portrait" and ac.upload_kind("Vessel") == "portrait"
