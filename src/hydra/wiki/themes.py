"""themes.py — the colour themes a wiki can be drawn in: hydra's own, theme files a person adds, and the themes of
an installed VS Code.

    built in      site.THEMES (shore, dune, tide, tan, light), each with its dark mode (site.DARK)
    theme files   *.yaml, *.yml or *.json in a themes folder, first holding a name wins (universe/backdrop.py):
                    universe/backdrop/themes/      the archive's universe
                    <config folder>/themes/        this machine's (%APPDATA%\\Hydra\\themes, ~/.config/Hydra/themes)
                    hydra/wiki/themes/             the examples hydra ships
                  A file's name is the theme's name. A VS Code colour theme file (it has `colors`) dropped there
                  is read as one too.
    VS Code       every colour theme an installed VS Code (or Insiders, VSCodium, Cursor) extension contributes,
                  named `vsc-<its label>`; read in place, never copied

A theme file:

    label: Solarized                       what the Settings page shows
    base: dune                             the built-in theme it starts from (default dune)
    fonts: {heading: "Georgia,serif", body: "system-ui,sans-serif"}
    radius: 8px
    light: {bg: "#fdf6e3", ink: "#073642", link: "#268bd2", accent: "#cb4b16", ...}   any colour variable
    dark:  {bg: "#002b36", ...}                                                       (site.THEMES lists them)
    map:   {light: {water: "#...", earth: "#..."}, dark: {...}}    basemap colours (Protomaps flavour keys)

`--theme` on `hydra-ctl wiki serve|site` and `hydra-desktop` takes any of these names, or a path to a file.
The Settings page lists them all; a reader's choice is kept in their browser and served as /theme/<name>.css.
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

import yaml

SLUG = re.compile(r"[^a-z0-9]+")
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
SUFFIXES = (".yaml", ".yml", ".json")


class ThemeError(ValueError):
    pass


def slug(s: str) -> str:
    return SLUG.sub("-", s.lower()).strip("-")[:60] or "theme"


# ---- reading VS Code theme files: JSON with comments and trailing commas, maybe `include`-ing another ----

def jsonc(text: str):
    """JSON with // and /* */ comments and trailing commas, as VS Code writes its themes."""
    out, i, n, s = [], 0, len(text), None
    while i < n:
        c = text[i]
        if s:
            out.append(c)
            if c == "\\":
                out.append(text[i + 1:i + 2])
                i += 2
                continue
            if c == s:
                s = None
        elif c == '"':
            s = c
            out.append(c)
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        else:
            out.append(c)
        i += 1
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join(out)))


def _vscode_file(path: Path, depth: int = 0) -> dict:
    doc = jsonc(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict):
        raise ThemeError(f"{path}: not a theme")
    colors = {}
    if doc.get("include") and depth < 4:
        inc = (path.parent / doc["include"]).resolve()
        if inc.suffix == ".json" and inc.is_file():
            colors.update(_vscode_file(inc, depth + 1).get("colors") or {})
    colors.update(doc.get("colors") or {})
    return {"name": doc.get("name"), "type": doc.get("type"), "colors": colors}


def _first(c: dict, *keys):
    for k in keys:
        v = c.get(k)
        if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{3,8}", v) and not re.fullmatch(r"#[0-9a-fA-F]{6}0[0-9a-fA-F]|#[0-9a-fA-F]{3}0", v):
            return v                                  # a colour, not a fully (or almost) transparent one
    return None


def from_vscode(doc: dict, ui: str | None = None) -> tuple[str, dict, dict]:
    """A VS Code theme as hydra's colour variables: (mode, variables, map colours). The mode is the theme's
    `type` (or the extension's uiTheme): dark for vs-dark and hc-black, else light."""
    c = doc.get("colors") or {}
    kind = str(doc.get("type") or "").lower() or {"vs-dark": "dark", "hc-black": "dark"}.get(str(ui), "light")
    mode = "dark" if kind in ("dark", "hc", "hc-black") else "light"
    bg = _first(c, "editor.background", "sideBar.background")
    ink = _first(c, "editor.foreground", "foreground")
    if not bg or not ink:
        raise ThemeError("a VS Code theme without editor.background and editor.foreground")
    v = {
        "bg": bg, "ink": ink,
        "muted": _first(c, "descriptionForeground", "editorLineNumber.foreground", "tab.inactiveForeground"),
        "line": _first(c, "panel.border", "editorGroup.border", "sideBar.border", "widget.border", "input.border", "editorWidget.border"),
        "soft": _first(c, "sideBar.background", "editorWidget.background", "panel.background"),
        "panel": _first(c, "editorWidget.background", "sideBar.background", "panel.background"),
        "head": _first(c, "titleBar.activeBackground", "sideBarSectionHeader.background", "activityBar.background"),
        "headink": _first(c, "titleBar.activeForeground", "sideBarTitle.foreground"),
        "link": _first(c, "textLink.foreground", "editorLink.activeForeground", "button.background", "focusBorder"),
        "visited": _first(c, "textLink.activeForeground", "textLink.foreground"),
        "accent": _first(c, "focusBorder", "activityBarBadge.background", "button.background", "tab.activeBorder"),
        "accent2": _first(c, "tab.activeBorder", "editorCursor.foreground", "badge.background"),
        "red": _first(c, "errorForeground", "editorError.foreground"),
        "warn": _first(c, "inputValidation.warningBackground", "editorWarning.background"),
        "warnline": _first(c, "editorWarning.foreground", "list.warningForeground", "inputValidation.warningBorder"),
        "chip": _first(c, "badge.background", "button.secondaryBackground", "editorWidget.background"),
        "input": _first(c, "input.background", "dropdown.background"),
        "tint": _first(c, "list.hoverBackground", "editor.selectionHighlightBackground", "editor.selectionBackground"),
        "th": _first(c, "sideBarSectionHeader.background", "sideBar.background"),
        "navink": _first(c, "list.activeSelectionForeground", "sideBarTitle.foreground", "foreground"),
        "navbg": _first(c, "list.activeSelectionBackground", "list.hoverBackground"),
    }
    v = {k: x for k, x in v.items() if x}
    soft, line, muted = v.get("soft", bg), v.get("line", v.get("muted", ink)), v.get("muted", ink)
    roads = "#ffffff" if mode == "light" else soft
    m = {"background": bg, "earth": bg, "water": v.get("input", soft), "buildings": soft, "pier": soft,
         "boundaries": line, "other": roads, "minor_a": roads, "minor_b": roads, "link": line, "major": line,
         "highway": line, "city_label": ink, "subplace_label": muted, "state_label": muted, "country_label": muted,
         "city_label_halo": bg, "subplace_label_halo": bg, "state_label_halo": bg}
    return mode, v, m


# ---- discovery ----

# The installed VS Code themes the Settings page offers (owner, 2026-11-21); every other one still loads by name.
VSCODE_OFFERED = frozenset({"vsc-2-light-lynx-theme-pro", "vsc-3-night-lynx-theme-pro", "vsc-github-dark",
                            "vsc-github-light-high-contrast", "vsc-dark-emerald"})


def _shipped() -> Path:
    return Path(__file__).resolve().parent / "themes"


def _vscode_roots() -> list[Path]:
    home = Path.home()
    names = (".vscode", ".vscode-insiders", ".vscode-oss", ".cursor", ".windsurf")
    out = [home / n / "extensions" for n in names]
    if os.environ.get("VSCODE_EXTENSIONS"):
        out.insert(0, Path(os.environ["VSCODE_EXTENSIONS"]))
    return [p for p in out if p.is_dir()]


def _stamp(dirs) -> tuple:
    return tuple((str(d), d.stat().st_mtime_ns) for d in dirs if d.is_dir())


@lru_cache(maxsize=4)
def _vscode(stamp: tuple) -> dict[str, dict]:
    out = {}
    for base, _ in stamp:
        for pkg in sorted(Path(base).glob("*/package.json")):
            try:
                doc = json.loads(pkg.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            for t in ((doc.get("contributes") or {}).get("themes") or ()):
                if not isinstance(t, dict) or not t.get("path"):
                    continue
                label = str(t.get("label") or t.get("id") or Path(t["path"]).stem)
                if label.startswith("%"):                    # a localized label: the file's own name instead
                    label = Path(t["path"]).stem.replace("-color-theme", "")
                name = "vsc-" + slug(label)
                f = (pkg.parent / t["path"]).resolve()
                if name not in out and f.suffix == ".json" and f.is_file():
                    out[name] = {"name": name, "label": label, "kind": "vscode", "path": str(f),
                                 "ui": t.get("uiTheme"), "from": doc.get("displayName") or doc.get("name") or pkg.parent.name}
    return out


def _files(root) -> dict[str, dict]:
    from hydra.universe import backdrop
    out = {}
    for d in backdrop.dirs(root, "themes"):
        for f in sorted(d.iterdir()):
            if f.suffix.lower() in SUFFIXES and NAME.fullmatch(f.stem.lower()) and f.stem.lower() not in out:
                out[f.stem.lower()] = {"name": f.stem.lower(), "kind": "file", "path": str(f),
                                       "shipped": d == _shipped()}
    return out


def catalog(root=None) -> dict[str, dict]:
    """Every theme there is, by name: {name, label, kind: builtin | file | vscode, path?}. Labels of theme files
    are read lazily (load) so listing stays cheap."""
    from hydra.wiki import site
    out = {n: {"name": n, "label": n.capitalize(), "kind": "builtin"} for n in site.THEMES}
    for n, x in _files(root).items():
        out.setdefault(n, x)
    for n, x in _vscode(_stamp(_vscode_roots())).items():
        out.setdefault(n, x)
    return out


def _palette(raw: dict, where: str) -> dict:
    if not isinstance(raw, dict):
        raise ThemeError(f"{where}: a mapping of colour variable to value")
    bad = [k for k, v in raw.items() if not isinstance(v, (str, int, float)) or re.search(r"[;{}<>]", str(v))]
    if bad:
        raise ThemeError(f"{where}: values must be plain CSS values: {', '.join(map(str, bad))}")
    return {str(k).replace("-", "_"): str(v) for k, v in raw.items()}


@lru_cache(maxsize=64)
def _load_file(path: str, mtime: int) -> dict:
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    doc = (jsonc(text) if p.suffix.lower() == ".json" else yaml.safe_load(text)) or {}
    if not isinstance(doc, dict):
        raise ThemeError(f"{path}: a theme is a mapping")
    if "colors" in doc and "light" not in doc and "dark" not in doc:          # a VS Code theme file, dropped in
        mode, vars_, m = from_vscode(_vscode_file(p))
        return {"label": doc.get("name") or p.stem, "base": "dune", "mode": mode, mode: vars_, "map": {mode: m}}
    out = {"label": str(doc.get("label") or p.stem), "base": str(doc.get("base") or "dune")}
    for k in ("light", "dark"):
        if doc.get(k):
            out[k] = _palette(doc[k], f"{path}: {k}")
    if doc.get("fonts"):
        out["fonts"] = {k: str(v) for k, v in dict(doc["fonts"]).items()}
    if doc.get("radius"):
        out["radius"] = str(doc["radius"])
    if isinstance(doc.get("map"), dict):
        out["map"] = {k: _palette(v, f"{path}: map.{k}") for k, v in doc["map"].items() if k in ("light", "dark")}
    if doc.get("mode") in ("light", "dark"):
        out["mode"] = doc["mode"]
    return out


@lru_cache(maxsize=256)
def _vscode_theme(path: str, mtime: int, ui=None) -> tuple:
    """A VS Code theme file, read once per version of it (Settings lists every one, each visit). Shared: read only."""
    return from_vscode(_vscode_file(Path(path)), ui)


def load(name_or_path: str, root=None, cat: dict | None = None) -> dict:
    """A theme as {name, label, kind, base, light, dark, fonts, radius, map, mode}: `mode` set when the theme
    has only one (a VS Code theme), which the reader's light/dark switch then follows. `cat`: the catalog, when the
    caller already has it (a listing loads every theme: one catalog, not one per theme)."""
    from hydra.wiki import site
    cat = catalog(root) if cat is None else cat
    p = Path(name_or_path)
    if name_or_path not in cat and p.suffix.lower() in SUFFIXES and p.is_file():
        x = {"name": slug(p.stem), "kind": "file", "path": str(p.resolve())}
    else:
        x = cat.get(name_or_path)
    if not x:
        raise ThemeError(f"no theme {name_or_path!r}: a theme's name (`hydra-ctl wiki themes` lists the {len(cat)} there are) "
                         "or a path to a .yaml or .json theme file")
    if x["kind"] == "builtin":
        return {**x, "base": x["name"]}
    if x["kind"] == "vscode":
        f = Path(x["path"])
        mode, vars_, m = _vscode_theme(str(f), f.stat().st_mtime_ns, x.get("ui"))
        return {**x, "base": "dune", "mode": mode, mode: vars_, "map": {mode: m}}
    got = _load_file(x["path"], Path(x["path"]).stat().st_mtime_ns)
    if got["base"] not in site.THEMES:
        raise ThemeError(f"{x['path']}: base must be one of {', '.join(site.THEMES)}")
    return {**x, **got}


def custom(t: dict) -> dict:
    """A loaded theme as site.theme_vars' `custom` (wiki.yaml `theme:` has the same shape)."""
    out = {k: t[k] for k in ("light", "dark", "fonts", "radius") if t.get(k)}
    if t.get("mode") and t.get(t["mode"]):                    # one mode only: it serves for both
        out["light"] = out["dark"] = t[t["mode"]]
    return out


def css(t: dict, conf_theme: dict | None = None) -> str:
    """A theme's variables (with the archive's wiki.yaml `theme:` over a built-in one), and its map colours as
    --map-light-<key> and --map-dark-<key> variables, which geomap.js lays over its own basemap colours."""
    from hydra.wiki import site
    c = custom(t) if t["kind"] != "builtin" else (conf_theme if isinstance(conf_theme, dict) else {})
    out = site.theme_vars(t["base"], c)
    maps = dict(t.get("map") or {})
    if t.get("mode") and t["mode"] in maps:                  # one mode only: its basemap serves for both
        maps = {"light": maps[t["mode"]], "dark": maps[t["mode"]]}
    body = "".join(f"--map-{mode}-{k.replace('_', '-')}:{v};" for mode, m in maps.items() for k, v in m.items())
    if t.get("mode"):                                         # one mode only: the map draws that mode's basemap
        body += f"--theme-mode:{t['mode']};"
    return out + (f":root{{{body}}}\n" if body else "")


def pick(conf: dict | None, asked: str | None = None, root=None) -> dict:
    """The theme in use: the one asked for (`--theme`: a name or a file; unknown is an error), else wiki.yaml
    `theme.base` (unknown: the default, with a word on the console), else the default."""
    from hydra.wiki import site
    if asked:
        return load(asked, root)
    base = ((conf or {}).get("theme") or {}).get("base") if isinstance((conf or {}).get("theme"), dict) else None
    if base:
        try:
            return load(str(base), root)
        except (ThemeError, OSError, ValueError) as exc:
            print(f"hydra: wiki.yaml theme.base: {exc}")
    return load(site.DEFAULT_THEME, root)


def listing(root=None) -> list[dict]:
    """For the Settings page: every theme with its label, kind, mode and four colours to show it by."""
    from hydra.wiki import site
    rows = []
    cat = catalog(root)
    for n, x in sorted(cat.items(), key=lambda kv: ({"builtin": 0, "file": 1, "vscode": 2}[kv[1]["kind"]], kv[0])):
        if x["kind"] == "vscode" and n not in VSCODE_OFFERED:
            continue                                  # installed but not offered (a theme already chosen still loads)
        try:
            t = load(n, root, cat)
        except (ThemeError, OSError, ValueError) as exc:
            if x["kind"] == "file":                   # a person's own file: say why it is left out
                print(f"hydra: theme {n}: {exc}")
            continue                                  # a VS Code theme leaning on VS Code's defaults: not one we can draw
        pal = {**site.THEMES[t["base"]], **(t.get(t.get("mode") or "light") or {})}
        val = lambda k, d=0: (lambda v: val(v[6:-1], d + 1) if v.startswith("var(--") and d < 4 else v)(str(pal.get(k) or ""))
        rows.append({"name": n, "label": t.get("label") or n, "kind": t["kind"], "mode": t.get("mode") or "",
                     "from": x.get("from") or "", "sw": [val(k) for k in ("bg", "ink", "link", "accent")]})
    return rows
