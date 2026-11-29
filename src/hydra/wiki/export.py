"""export.py — the static site: `wiki site` writes every page as a flat file (`site`, `SITE_MARK`)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from hydra import media
from hydra.archive import layout, writelock
from hydra.wiki.links import Links
from hydra.wiki.look import assets, flags, themes
from hydra.wiki.site import Wiki
from hydra.wiki.views import org, radial


def site(root, out, states=("c", "p", "d"), theme: str | None = None) -> tuple[Path, list[str]]:
    """Write the static site; -> (folder, bodies emitted as pages)."""
    out = Path(out)
    _check_out(root, out)
    inside = out.resolve().is_relative_to(Path(root).resolve())
    if inside:                                          # writes inside the archive: one writer at a time
        with writelock.hold(root, "wiki-site"):
            return _site(root, out, states, theme)
    return _site(root, out, states, theme)


SITE_MARK = ".hydra-site"


def _check_out(root, out: Path) -> None:
    """Refuse an output folder `wiki site` must not empty: the archive, a parent of it, `.`, a drive root, the
    home folder, or any non-empty folder an earlier site build did not make (it leaves SITE_MARK)."""
    o, r = out.resolve(), Path(root).resolve()
    home = Path.home().resolve()
    if o == r or o in r.parents or o == o.parent or o == home or home.is_relative_to(o):
        raise SystemExit(f"hydra: {out} is not a folder a site can be written to (the archive, one of its parents, "
                         f"a drive root or the home folder)")
    if out.is_dir() and any(out.iterdir()) and not (o / SITE_MARK).is_file():
        raise SystemExit(f"hydra: {out} is not empty and was not written by `wiki site`; "
                         f"name a new or empty folder")
    if out.exists() and not out.is_dir():
        raise SystemExit(f"hydra: {out} is a file")


def _site(root, out: Path, states, theme) -> tuple[Path, list[str]]:
    was = flags.ENABLED                     # off only while the static pages are written: the live wiki in this process keeps its flags
    flags.ENABLED = False
    try:
        return _write_site(root, out, states, theme)
    finally:
        flags.ENABLED = was


def _write_site(root, out: Path, states, theme) -> tuple[Path, list[str]]:
    wiki = Wiki(root, states)
    L = Links(static=True)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / SITE_MARK).write_text("written by hydra-ctl wiki site; may be replaced by the next build\n", encoding="utf-8")
    keep = set(wiki.pages)
    write = lambda name, text: (out / name).write_text(assets.link(text, True), encoding="utf-8")      # the shared scripts: a/<name>, written below
    assets.USED.clear()
    write("wiki.css", themes.css(themes.pick(wiki.conf, theme, root), wiki.conf.get("theme")) + "\n" + assets.text("wiki.css"))
    write("index.html", wiki.render_home(L))
    if wiki.listed:
        write("radial.html", radial.render(wiki, L))
    if wiki.on_org:
        write("org.html", org.render(wiki, L))
    write("search.html", wiki.frame(L, "Search", "<h1>Search</h1><ul id=hits></ul>", "") .replace(
        "</body>", f"{assets.tag('search.js')}</body>"))
    (out / "search.json").write_text(json.dumps([r for r in wiki.search_rows if r["b"] in keep],
                                                ensure_ascii=False), encoding="utf-8")
    for b in keep:
        write(L.page(b), wiki.render_page(L, b))
        write(L.talk(b), wiki.render_talk(L, b))
    for b, row in wiki.canon.items():
        if b in keep:
            continue
        code, target = wiki.status(b)
        if code == 301 and target in keep:
            write(L.page(b), f"<!DOCTYPE html><meta charset=utf-8><meta http-equiv=refresh content='0; url={L.page(target)}'>"
                             f"<link rel=canonical href='{L.page(target)}'><a href='{L.page(target)}'>moved</a>")
        elif code == 410:
            write(L.page(b), wiki.render_gone(L, b))
    for (kind, key) in wiki.cats:
        write(L.cat(kind, key), wiki.render_cat(L, kind, key))
    for key, bodies in wiki.names.items():
        if len(bodies) > 1:
            write(L.name(key), wiki.render_name(L, key))
    for y in wiki.years:
        write(L.year(y), wiki.render_year(L, y))
    write(L.years(), wiki.render_years(L))
    dest = media.FolderStore(out / "media")                                  # the images the pages show, through the media interface
    shown = media.derived_store(root)
    for m in shown.list():
        dest.put(shown.get(m.key), name=m.name)
    brand = Path(root) / layout.RESOURCES_DIR / "brand"                      # D6: the rail image and the header card
    if brand.is_dir():
        shutil.copytree(brand, out / "brand")
    (out / "a").mkdir()                                                      # the shared scripts the pages link, beside them (works from file://)
    for name in sorted(assets.USED):
        (out / "a" / name).write_text(assets.text(name), encoding="utf-8")
    return out, sorted(keep)
