"""archiveconf.py — what the Archive Configuration page and an entity's photo slot write.

    set_name         hydra.yaml `name:` and universe.yaml `title:`            (the archive's name)
    set_header       wiki.yaml `title: {text, sub}`                            (the left rail's heading)
    set_title_style  wiki.yaml `title_style: {font, size, weight, tracking, case, align}`   (the rail title's type)
    set_logo         .hydra/resources/brand/logo.png + logo-original.<ext>      (the rail's square)
    set_rail_shade   wiki.yaml `rail_image: {shade}`, set_rail_art .hydra/resources/brand/rail-art.svg + `{art}`   (the rail's header, wiki/look/bookmark.py)
    set_card         .hydra/resources/brand/header-card.<ext> + `header_card:`  (the front page's header box)
    add_photo        .hydra/resources/media/<hash>.<ext>, linked to an entity   (the infobox's picture)

Each writer checks the upload, writes, then takes one history step. The wiki config goes in
`universe/wiki.yaml`, the layer that is read over every member's own `wiki.yaml`.
Nothing here rebuilds: the caller does (`rebuild`), once, after the write.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from hydra import media
from hydra.build import run as build
from hydra.schema import loader as hschema
from hydra.archive import layout, manifest
from hydra.archive.history import store as history
from hydra.shape import hints
from hydra.shape.rules import flow
from hydra.universe import build as ubuild
from hydra.wiki.look import bookmark, themes

MAX_BYTES = 10 * 1024 * 1024
BRAND = f"{layout.RESOURCES_DIR}/brand"
MEDIA = layout.MEDIA_DIR
UPLOADS = layout.MEDIA_UPLOADS                  # which hash came from where: {sha256: {source, entity, kind}}
SOURCE = "owner upload"


class Refused(ValueError):
    """The upload or value cannot be taken; the message is for the person."""


# ------------------------------------------------------------------ uploads

def kind_of(data: bytes) -> str:
    """The image's extension by its first bytes (never by its name): png, jpg, webp, gif or svg."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    head = data[:2048].lstrip(b"\xef\xbb\xbf \t\r\n")
    if head.startswith((b"<svg", b"<?xml", b"<!--", b"<!DOCTYPE svg")) and b"<svg" in data[:8192]:
        return "svg"
    raise Refused("That is not a PNG, JPEG, WebP, GIF or SVG image.")


def check_svg(data: bytes) -> None:
    """Refuse an SVG that could run or fetch anything: scripts, event attributes, foreign objects, links out."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("The SVG is not UTF-8 text.") from None
    low = text.lower()
    if re.search(r"<\s*(script|foreignobject|iframe|embed|object)\b", low):
        raise Refused("The SVG holds a script or embedded content.")
    if re.search(r"\son[a-z]+\s*=", low):
        raise Refused("The SVG has event attributes (on...=).")
    if re.search(r"javascript:|data:text/html|<!entity", low):
        raise Refused("The SVG has a script link or an entity.")
    for m in re.finditer(r"(?:href|src)\s*=\s*[\"']\s*([^\"']*)", low):
        if not m.group(1).startswith("#"):
            raise Refused("The SVG refers to something outside itself.")
    for m in re.finditer(r"url\(\s*[\"']?([^)\"']*)", low):
        if not m.group(1).startswith("#"):
            raise Refused("The SVG refers to something outside itself.")
    if re.search(r"@import", low):
        raise Refused("The SVG refers to something outside itself.")


def check_image(data: bytes) -> str:
    """The extension of an acceptable upload; raises Refused."""
    if not data:
        raise Refused("The file is empty.")
    if len(data) > MAX_BYTES:
        raise Refused(f"The file is over {MAX_BYTES // 2**20} MB.")
    ext = kind_of(data)
    if ext == "svg":
        check_svg(data)
    return ext


# ------------------------------------------------------------------ yaml, edited in place

_set_top, _drop_top = manifest.set_top, manifest.drop_top      # one writer for hydra.yaml and wiki.yaml keys


def wiki_yaml(root) -> Path:
    return Path(root) / layout.UNIVERSE_WIKI


def read(root) -> dict:
    """What the page shows: {name, title, sub, about, description, author, theme, view, logo, original, card: {file, focus, title_over} | None}."""
    root = Path(root)
    man = yaml.safe_load((root / layout.MANIFEST).read_text(encoding="utf-8")) if (root / layout.MANIFEST).is_file() else {}
    conf = yaml.safe_load(wiki_yaml(root).read_text(encoding="utf-8")) if wiki_yaml(root).is_file() else {}
    conf = conf if isinstance(conf, dict) else {}
    t = conf.get("title")
    title, sub = (t.get("text") or "", t.get("sub") or "") if isinstance(t, dict) else (t or "", "")
    card = conf.get("header_card") if isinstance(conf.get("header_card"), dict) else None
    th = conf.get("theme") if isinstance(conf.get("theme"), dict) else {}
    return {"name": str((man or {}).get("name") or ""), "title": title, "sub": sub,
            "about": str(conf.get("about") or ""), "author": str((man or {}).get("author") or ""),
            "description": str((man or {}).get("description") or ""),
            "theme": str(th.get("base") or ""), "view": str(conf.get("view") or ""),
            "rail_shape": "circle" if isinstance(conf.get("rail_image"), dict) and conf["rail_image"].get("shape") == "circle" else "square",
            "rail_shade": _shade(conf.get("rail_image")),
            "rail_art": bool(_art(root, conf.get("rail_image"))),
            "title_style": title_diff(conf.get("title_style")) if _style_ok(conf.get("title_style")) else {},
            "logo": (root / BRAND / "logo.png").is_file(),
            "original": next((p.name for p in sorted((root / BRAND).glob("logo-original.*"))), "") if (root / BRAND).is_dir() else "",
            "card": card}


def _shade(ri) -> str:
    """The bookmark's shade in a stored `rail_image:`, the default when none (or an unknown one) is there."""
    s = ri.get("shade") if isinstance(ri, dict) else None
    return s if s in bookmark.SHADES else bookmark.DEFAULT


def _art(root, ri) -> str:
    """The file name of the bookmark's graphic when `rail_image:` names one that is there, else ""."""
    a = ri.get("art") if isinstance(ri, dict) else None
    return a if a == bookmark.ART and (Path(root) / BRAND / a).is_file() else ""


# ------------------------------------------------------------------ the rail title's type

FONTS = {"georgia": ("Georgia", "Georgia,'Times New Roman',serif"),
         "serif": ("System serif", "ui-serif,'Times New Roman',serif"),
         "sans": ("System sans (the body font)", "var(--sans)"),
         "mono": ("System monospace", "ui-monospace,'Cascadia Mono',Consolas,Menlo,monospace"),
         "palatino": ("Palatino / Book Antiqua", "'Palatino Linotype',Palatino,'Book Antiqua','URW Palladio L',serif"),
         "garamond": ("Garamond", "Garamond,'EB Garamond','Cormorant Garamond','Times New Roman',serif"),
         "optima": ("Optima / Candara", "Optima,Candara,'Segoe UI','Trebuchet MS',sans-serif"),
         "futura": ("Futura / Century Gothic", "Futura,'Century Gothic','Avenir Next','Trebuchet MS',sans-serif"),
         "theme": ("The theme's heading font (default)", "var(--serif)")}
CASES = {"normal": "As written", "upper": "UPPERCASE", "smallcaps": "Small caps"}
TITLE_DEFAULT = {"font": "theme", "size": 1.55, "weight": 400, "tracking": 0.012, "case": "normal", "align": "center"}
TITLE_RANGE = {"size": (1.0, 2.2), "tracking": (-0.02, 0.2)}
WEIGHTS = (300, 400, 600, 700)


def title_style(given) -> dict:
    """The title style in full (defaults filled in), every value checked; raises Refused. None or {} is the default."""
    if given in (None, ""):
        given = {}
    if not isinstance(given, dict):
        raise Refused("The title style is a mapping of font, size, weight, tracking, case and align.")
    extra = sorted(set(given) - set(TITLE_DEFAULT))
    if extra:
        raise Refused(f"{', '.join(extra)} is not a title style setting")
    out = {**TITLE_DEFAULT, **{k: v for k, v in given.items() if v not in (None, "")}}
    if out["font"] not in FONTS:
        raise Refused(f"The font is one of: {', '.join(FONTS)}.")
    if out["case"] not in CASES:
        raise Refused(f"The case is one of: {', '.join(CASES)}.")
    if out["align"] not in ("left", "center", "right"):
        raise Refused("The alignment is left, center or right.")
    try:
        out["weight"] = int(out["weight"])
        for k in ("size", "tracking"):
            out[k] = round(float(out[k]), 3)
    except (TypeError, ValueError):
        raise Refused("Size, weight and letter spacing are numbers.") from None
    if out["weight"] not in WEIGHTS:
        raise Refused(f"The weight is one of: {', '.join(map(str, WEIGHTS))}.")
    for k, (lo, hi) in TITLE_RANGE.items():
        if not lo <= out[k] <= hi:
            raise Refused(f"{k.capitalize()} runs from {lo} to {hi}.")
    return out


def title_diff(given) -> dict:
    """Only the keys of a title style that differ from the defaults: what wiki.yaml holds."""
    full = title_style(given)
    return {k: full[k] for k in TITLE_DEFAULT if full[k] != TITLE_DEFAULT[k]}


def title_vars(given) -> str:
    """The CSS variables of a stored title style, for the rail title's style attribute; "" for the default. Unusable values are dropped."""
    try:
        d = title_diff(given)
    except Refused:
        return ""
    v = []
    if "font" in d:
        v.append('--ts-font:' + FONTS[d['font']][1].replace("'", '"'))   # the style attribute is single-quoted
    if "size" in d:
        v.append(f"--ts-size:{d['size']}rem")
    if "weight" in d:
        v.append(f"--ts-weight:{d['weight']}")
    if "tracking" in d:
        v.append(f"--ts-track:{d['tracking']}em")
    if "case" in d:
        v.append("--ts-tt:uppercase" if d["case"] == "upper" else "--ts-fv:small-caps")
    if d.get("align") == "left":
        v.append("--ts-ai:flex-start;--ts-ta:left")
    elif d.get("align") == "right":
        v.append("--ts-ai:flex-end;--ts-ta:right")
    return ";".join(v)


def _style_ok(given) -> bool:
    try:
        title_style(given)
        return True
    except Refused:
        return False


def _clean(text, limit=120) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) > limit:
        raise Refused(f"Keep it under {limit} characters.")
    return text


# ------------------------------------------------------------------ writers

def set_name(root, name: str, step: bool = True) -> None:
    name = _clean(name, 80)
    if not name:
        raise Refused("The archive needs a name.")
    root = Path(root)
    _set_top(root / layout.MANIFEST, "name", name)
    uni = root / layout.UNIVERSE_DIR / "universe.yaml"
    if uni.is_file():
        _set_top(uni, "title", name)
    if step:
        history.auto(root, "Archive name")


def set_header(root, text: str, sub: str, step: bool = True) -> None:
    text, sub = _clean(text), _clean(sub)
    root = Path(root)
    if not text and not sub:
        _drop_top(wiki_yaml(root), "title")
    else:
        _set_top(wiki_yaml(root), "title", {"text": text, **({"sub": sub} if sub else {})})
    if step:
        history.auto(root, "Wiki header")


def set_logo(root, png: bytes, original: bytes | None = None, step: bool = True) -> None:
    """The rail's square (the browser's 256 px crop) and the image it was cut from."""
    if kind_of(png) != "png":
        raise Refused("The cropped logo must be a PNG.")
    if len(png) > MAX_BYTES:
        raise Refused(f"The file is over {MAX_BYTES // 2**20} MB.")
    ext = check_image(original) if original else None
    d = Path(root) / BRAND
    d.mkdir(parents=True, exist_ok=True)
    (d / "logo.png").write_bytes(png)
    if original:
        for old in d.glob("logo-original.*"):
            old.unlink()
        (d / f"logo-original.{ext}").write_bytes(original)
    if step:
        history.auto(root, "Wiki logo")


def _focus(focus) -> list:
    try:
        x, y = (max(0.0, min(100.0, round(float(v), 1))) for v in focus)
    except (TypeError, ValueError):
        raise Refused("The focal point is two numbers, as percentages.") from None
    return [x, y]


def set_card(root, data: bytes | None, focus=(50, 50), title_over: bool = False, step: bool = True) -> None:
    """The front page's header image (a new one when `data` is given), its focal point and the title over it."""
    root = Path(root)
    cur = (read(root).get("card") or {}).get("file")
    d = root / BRAND
    if data is not None:
        ext = check_image(data)
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("header-card.*"):
            old.unlink()
        name = f"header-card.{ext}"
        (d / name).write_bytes(data)
    elif cur and (d / cur).is_file():
        name = cur
    else:
        raise Refused("Choose an image first.")
    _set_top(wiki_yaml(root), "header_card", {"file": name, "focus": _focus(focus), "title_over": bool(title_over)})
    if step:
        history.auto(root, "Header card")


def clear_card(root, step: bool = True) -> None:
    root = Path(root)
    for old in (root / BRAND).glob("header-card.*"):
        old.unlink()
    _drop_top(wiki_yaml(root), "header_card")
    if step:
        history.auto(root, "Header card removed")


def clear_logo(root, step: bool = True) -> None:
    root = Path(root)
    for old in (root / BRAND).glob("logo*"):
        old.unlink()
    if step:
        history.auto(root, "Wiki logo removed")


VIEWS = (("wiki", "Wiki"), ("geo", "Atlas"), ("radial", "Radial"), ("org", "Org chart"),
         ("messaging", "Communications"), ("agentic", "Agentic"), ("blank", "Blank"))      # wiki.schema.yaml `view`


def _put_wiki(root, key: str, value) -> None:
    """A top-level wiki.yaml key, dropped when the value is empty."""
    (_drop_top(wiki_yaml(root), key) if value in ("", None) else _set_top(wiki_yaml(root), key, value))


def set_about(root, text: str, step: bool = True) -> None:
    _put_wiki(root, "about", _clean(text, 300))
    if step:
        history.auto(root, "Archive about")


def set_description(root, text: str, step: bool = True) -> None:
    """hydra.yaml `description:`, a few paragraphs shown on the front page. Line breaks stay; empty drops it."""
    text = "\n".join(ln.rstrip() for ln in str(text or "").splitlines()).strip()
    if len(text) > 4000:
        raise Refused("Keep the description under 4000 characters.")
    path = Path(root) / layout.MANIFEST
    (_drop_top(path, "description") if not text else _set_top(path, "description", text))
    if step:
        history.auto(root, "Archive description")


def set_author(root, name: str, step: bool = True) -> None:
    """hydra.yaml `author:`, the default author of saves. Empty drops it: it is never filled from the OS user."""
    name = _clean(name, 80)
    path = Path(root) / layout.MANIFEST
    (_drop_top(path, "author") if not name else _set_top(path, "author", name))
    if step:
        history.auto(root, "Archive author")


def set_theme(root, base: str, step: bool = True) -> None:
    """wiki.yaml `theme.base:`, keeping the rest of `theme:`."""
    base = str(base or "").strip()
    if base and base not in themes.catalog(root):
        raise Refused("That theme is not one this archive can use.")
    conf = yaml.safe_load(wiki_yaml(root).read_text(encoding="utf-8")) if wiki_yaml(root).is_file() else {}
    th = dict((conf or {}).get("theme") or {}) if isinstance((conf or {}).get("theme"), dict) else {}
    th.pop("base", None)
    if base:
        th = {"base": base, **th}
    _put_wiki(root, "theme", th or None)
    if step:
        history.auto(root, "Archive theme")


def set_view(root, view: str, step: bool = True) -> None:
    view = str(view or "").strip()
    if view and view not in dict(VIEWS):
        raise Refused("That is not a view the wiki opens at.")
    _put_wiki(root, "view", view)
    if step:
        history.auto(root, "Archive view")


def _put_rail(root, **keys) -> None:
    """wiki.yaml `rail_image:` with these keys changed (a None or default value drops its key), the others kept."""
    conf = yaml.safe_load(wiki_yaml(root).read_text(encoding="utf-8")) if wiki_yaml(root).is_file() else {}
    cur = dict((conf or {}).get("rail_image") or {}) if isinstance((conf or {}).get("rail_image"), dict) else {}
    cur.update(keys)
    drop = {"shape": "square", "shade": bookmark.DEFAULT}
    _put_wiki(root, "rail_image", {k: v for k, v in cur.items() if v not in (None, "") and drop.get(k) != v} or None)


def set_rail_shape(root, shape: str, step: bool = True) -> None:
    """wiki.yaml `rail_image: {shape: square|circle}`; square is the default and is not written."""
    shape = str(shape or "square").strip()
    if shape not in ("square", "circle"):
        raise Refused("The rail image is a square or a circle.")
    _put_rail(root, shape=shape)
    if step:
        history.auto(root, "Rail image shape")


def set_rail_shade(root, shade: str, step: bool = True) -> None:
    """wiki.yaml `rail_image: {shade}`: the bookmark's shade, one of bookmark.SHADES; the default is not written."""
    shade = str(shade or bookmark.DEFAULT).strip()
    if shade not in bookmark.SHADES:
        raise Refused("That is not a shade the rail header has.")
    _put_rail(root, shade=shade)
    if step:
        history.auto(root, "Rail header shade")


def set_rail_art(root, svg: bytes | None, step: bool = True) -> None:
    """The bookmark's vector graphic: the cleaned SVG kept as .hydra/resources/brand/rail-art.svg and named in
    `rail_image: {art}`; None takes it away."""
    d = Path(root) / BRAND
    if svg is None:
        (d / bookmark.ART).unlink(missing_ok=True)
        _put_rail(root, art=None)
    else:
        try:
            clean = bookmark.clean(svg)
        except bookmark.Refused as exc:
            raise Refused(str(exc)) from None
        d.mkdir(parents=True, exist_ok=True)
        (d / bookmark.ART).write_bytes(clean)
        _put_rail(root, art=bookmark.ART)
    if step:
        history.auto(root, "Rail header graphic" if svg is not None else "Rail header graphic removed")


def set_title_style(root, style, step: bool = True) -> None:
    """wiki.yaml `title_style:`, only the keys that differ from the defaults; all-default drops it."""
    _put_wiki(root, "title_style", title_diff(style) or None)
    if step:
        history.auto(root, "Rail title style")


def check(root, fields: dict) -> list[str]:
    """What is wrong with `fields` (what `save` would refuse), writing nothing: [] when each value is acceptable."""
    bad = []
    for k, v in fields.items():
        try:
            if k in ("name", "title", "sub", "author"):
                _clean(v, 80 if k in ("name", "author") else 120)
                if k == "name" and not _clean(v, 80):
                    raise Refused("The archive needs a name.")
            elif k == "about":
                _clean(v, 300)
            elif k == "description":
                if len(str(v or "").strip()) > 4000:
                    raise Refused("Keep the description under 4000 characters.")
            elif k == "theme":
                if str(v or "").strip() and str(v).strip() not in themes.catalog(root):
                    raise Refused("That theme is not one this archive can use.")
            elif k == "view":
                if str(v or "").strip() and str(v).strip() not in dict(VIEWS):
                    raise Refused("That is not a view the wiki opens at.")
            elif k == "rail_shape":
                if str(v or "square").strip() not in ("square", "circle"):
                    raise Refused("The rail image is a square or a circle.")
            elif k == "rail_shade":
                if str(v or bookmark.DEFAULT).strip() not in bookmark.SHADES:
                    raise Refused("That is not a shade the rail header has.")
            elif k == "title_style":
                title_style(v)
            else:
                raise Refused(f"{k} is not a setting")
        except Refused as e:
            bad.append(f"{k}: {e}")
    return bad


def save(root, fields: dict | None = None, logo=None, card=None, who: str | None = None, art=None) -> bool:
    """Everything the Archive page holds, as one history step. `fields`: any of name, title, sub, about, description, author, theme,
    view, rail_shape, rail_shade, title_style (a mapping). `logo`: None (leave), "clear", or (png, original). `card`: None, "clear", or {image, focus, title_over}.
    `art`: None (leave), "clear", or the SVG bytes of the rail header's graphic.
    Returns whether the archive must be built again (a name or header changed)."""
    f = {k: v for k, v in (fields or {}).items() if v is not None}
    bad = check(root, f)                                     # refuse everything before writing anything
    if bad:
        raise Refused("; ".join(bad))
    if logo and logo != "clear":
        if kind_of(logo[0]) != "png":
            raise Refused("The cropped logo must be a PNG.")
        if len(logo[0]) > MAX_BYTES:
            raise Refused(f"The file is over {MAX_BYTES // 2**20} MB.")
        if logo[1]:
            check_image(logo[1])
    if card and card != "clear":
        if card.get("image") is not None:
            check_image(card["image"])
        elif not (read(root).get("card") or {}).get("file"):
            raise Refused("Choose an image first.")
        _focus(card.get("focus") or (50, 50))
    if art and art != "clear":
        try:
            bookmark.clean(art)
        except bookmark.Refused as exc:
            raise Refused(str(exc)) from None
    with history.hold(root, "Archive settings", who=who):    # one step: all of it, or (on an error) none is taken
        again = _save_writes(root, f, logo, card)
        if art:
            set_rail_art(root, None if art == "clear" else art, step=False)
    return again


def _save_writes(root, f: dict, logo, card) -> bool:
    cur = read(root)
    again = False
    if "name" in f and _clean(f["name"], 80) != cur["name"]:
        set_name(root, f["name"], step=False)
        again = True
    if "title" in f or "sub" in f:
        t, sb = str(f.get("title", cur["title"])), str(f.get("sub", cur["sub"]))
        if (_clean(t), _clean(sb)) != (cur["title"], cur["sub"]):
            set_header(root, t, sb, step=False)
            again = True
    for key, fn in (("about", set_about), ("description", set_description), ("author", set_author), ("theme", set_theme), ("view", set_view), ("rail_shape", set_rail_shape), ("rail_shade", set_rail_shade)):
        if key in f and str(f[key]).strip() != cur[key].strip():
            fn(root, f[key], step=False)
    if "title_style" in f and title_diff(f["title_style"]) != cur["title_style"]:
        set_title_style(root, f["title_style"], step=False)
    if logo == "clear":
        clear_logo(root, step=False)
    elif logo:
        set_logo(root, logo[0], logo[1], step=False)
    if card == "clear":
        clear_card(root, step=False)
    elif card:
        set_card(root, card.get("image"), card.get("focus") or (50, 50), card.get("title_over"), step=False)
    return again


UPLOAD_KINDS = {"portrait": "Photo", "logo": "Logo"}      # what a picture dropped on an entry's page is to it
LOGO_TYPES = ("Organization",)      # a company, public body or other body: its upload is a logo unless the person says (a Person is a LegalEntity in FtM)


def upload_kind(schema_name: str) -> str:
    """The kind a picture dropped on this type's page starts as: a logo for a body, a photo for anything else."""
    try:
        return "logo" if any(hschema.is_a(schema_name, t) for t in LOGO_TYPES) else "portrait"
    except (KeyError, ValueError):
        return "portrait"


def add_photo(root, schema: str, name: str, data: bytes, kind: str = "portrait", records=()) -> str:
    """Keep the picture under resources/media/ by content hash and link it to the entity as its `kind` (portrait or
    logo), the way `link_image` does. With `records` (the entry's own record ids) the rule pins that one entry, so a
    namesake never gets it and a rename keeps it; without, it matches schema + name (older uploads did). A new upload
    replaces this entry's earlier upload of the same kind only: a logo leaves the photo. Returns its path inside
    resources/. A rebuild makes it show."""
    if kind not in UPLOAD_KINDS:
        raise Refused(f"A picture here is one of: {', '.join(UPLOAD_KINDS)}.")
    ext = check_image(data)
    name = str(name or "").strip()
    records = sorted({str(r) for r in records if str(r).strip()})
    if not records and (not name or not schema):
        raise Refused("Say which entity.")
    root = Path(root)
    meta = media.archive_store(root).put(data, name=f"x.{ext}")
    sha, rel = meta.key, media.resource_path(meta)
    legacy = {"schema": schema, "name": name} if schema and name else None
    match = {"record": records} if records else legacy
    _unlink_photos(root, match, kind)                 # a replacement stands where the last upload of this kind stood
    if legacy and legacy != match:
        _unlink_photos(root, legacy, kind)            # and an older upload matched by name gives way to it
    hints.set_rule(root, kind, Path(rel), match, True, lambda *_: None)
    ups = root / UPLOADS
    seen = (yaml.safe_load(ups.read_text(encoding="utf-8")) if ups.is_file() else None) or {}
    seen[sha] = {"source": SOURCE, "entity": f"{schema}: {name}" if name else ", ".join(records), "kind": kind}
    ups.write_text(yaml.safe_dump(seen, allow_unicode=True, sort_keys=True), encoding="utf-8")
    history.auto(root, f"{UPLOAD_KINDS[kind]} for {name or ', '.join(records)}")
    return rel


def _unlink_photos(root: Path, match: dict, kind: str = "portrait") -> None:
    """Take this entity's earlier owner-upload rules of `kind` out of hints.yaml (the two lines `set_rule` wrote)."""
    hp = root / layout.HINTS
    if not hp.is_file():
        return
    text = hp.read_text(encoding="utf-8")
    pat = re.compile(rf"  - match: {re.escape(flow(match))}\n    set:   \{{{re.escape(kind)}: media/[0-9a-f]+\.[a-z]+\}}\n")
    new = pat.sub("", text)
    if new != text:
        hp.write_text(new, encoding="utf-8")


def rebuild(root, *, places_unchanged: bool = False) -> None:
    """Build again so the wiki shows the change. `places_unchanged`: nothing that was set can move a place (a
    portrait), so the located places stay as built; the archive is compiled once and the universe reuses it."""
    cap: dict = {}
    build.build_archive(root, capture=cap)
    ubuild.build(root, capture=cap, keep_geo=places_unchanged)
