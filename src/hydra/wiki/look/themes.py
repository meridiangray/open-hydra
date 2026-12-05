"""themes.py — the colour themes a wiki can be drawn in: hydra's own, theme files a person adds, and the themes of
an installed VS Code.

    built in      THEMES (dune, shore, tide, heath, fen, quay, light), each light; a palette with a dark set (DARK) is also "<Name> Night"
    theme files   *.yaml, *.yml or *.json in a themes folder, first holding a name wins (universe/backdrop.py):
                    universe/backdrop/themes/      the archive's universe
                    <config folder>/themes/        this machine's (%APPDATA%\\Hydra\\themes, ~/.config/Hydra/themes)
                    hydra/wiki/themes/             the examples hydra ships
                  A file's name is the theme's name. A VS Code colour theme file (it has `colors`) dropped there
                  is read as one too.
    VS Code       every colour theme an installed VS Code (or Insiders, VSCodium, Cursor) extension contributes,
                  named `vsc-<its label>`; read in place, never copied

A theme file:

    label: Nord                            what the Settings page shows
    base: dune                             the built-in theme it starts from (default dune)
    fonts: {heading: "Georgia,serif", body: "system-ui,sans-serif"}
    radius: 8px
    mode: light                            one-mode file (light or dark); without it the file is a light theme, and one with a dark set also lists "<Name> Night"
    light: {bg: "#eceff4", ink: "#2e3440", link: "#5e81ac", accent: "#d08770", ...}   any colour variable
    dark:  {bg: "#002b36", ...}                                                       (THEMES lists them)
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
from hydra.universe import backdrop
from hydra.wiki.look import assets, icons, palettes

# A theme is colours and a few shapes. Body text is always `ink`: colour is for links (close to the ink),
# for small accents (icons, bars, chips) and for the header, never for ordinary text.
_SANS = "system-ui,-apple-system,'Segoe UI',sans-serif"
_CLASSIC = {"panel": "var(--soft)", "accent": "var(--link)", "accent2": "var(--warnline)", "headink": "var(--ink)",
            "radius": "4px", "shadow": "none", "serif": "var(--sans)", "sans": _SANS, "tint": "var(--head)",
            "th": "var(--head)"}
# `th`: the light surface of table headers, bars and bands (not the header: in dune that one is dark)
_SHORE = {"accent": "#c87a4f", "accent2": "#e89b68", "red": "#b2452b", "radius": "12px", "sans": _SANS, "th": "var(--soft)",
          "serif": "var(--sans)"}
THEMES = {
    "dune": {**_SHORE, "bg": "#f6ede7", "ink": "#22201d", "muted": "#564d47", "line": "#e6d2c6", "soft": "#f1e3da",
             "head": "#fffaf7", "headink": "#22201d", "link": "#1b5e52", "visited": "#3d6f66", "warn": "#f9e6d8",
             "warnline": "#c87a4f", "chip": "#efe0d6", "chip_c": "#f6d7c2", "chip_d": "#d7e7e3", "input": "#fffaf7",
             "panel": "#fffaf7", "tint": "#e6b9a6", "shadow": "0 1px 3px rgba(60,35,20,.06)"},
    "shore": {**_SHORE, "bg": "#fbf8f5", "ink": "#1d2624", "muted": "#636c69", "line": "#e7dcd4", "soft": "#f6efe9",
              "head": "#ffffff", "headink": "#1d2624", "link": "#0f4a44", "visited": "#2a6560", "warn": "#fbeee4",
              "warnline": "#d98a58", "chip": "#eef2f4", "chip_c": "#f9e2d2", "chip_d": "#dcebe8", "input": "#ffffff",
              "panel": "#ffffff", "tint": "#f9ece4", "shadow": "0 1px 2px rgba(15,74,68,.05),0 4px 14px rgba(15,74,68,.04)"},
    "tide": {**_SHORE, "bg": "#f3f6f8", "ink": "#1b2427", "muted": "#556269", "line": "#d6e1e7", "soft": "#eaf0f3",
             "head": "#ffffff", "headink": "#1b2427", "link": "#1f5d57", "visited": "#2a7570", "warn": "#fbefe6",
             "warnline": "#e89b68", "chip": "#e3ebef", "chip_c": "#f8e1d1", "chip_d": "#d9ebe8", "input": "#ffffff",
             "panel": "#ffffff", "tint": "#d6e1e7", "radius": "8px", "serif": "var(--sans)",
             "shadow": "0 1px 2px rgba(27,36,39,.05)"},
    "heath": {**_SHORE, "bg": "#f6f2f3", "ink": "#231e22", "muted": "#5c5158", "line": "#e3d6da", "soft": "#efe8ea",
              "head": "#fffdfd", "headink": "#231e22", "link": "#5b2f73", "visited": "#764a8c", "warn": "#f8e9dc",
              "accent": "#9a4f12", "accent2": "#a85f1c", "red": "#a8362b", "warnline": "#a8641f", "chip": "#ece3e6",
              "chip_c": "#f3dccb", "chip_d": "#e2dcea", "input": "#fffdfd", "panel": "#fffdfd", "tint": "#e4d3dc",
              "barline": "#b5446e", "radius": "10px", "shadow": "0 1px 3px rgba(60,30,50,.06)"},
    "fen": {**_SHORE, "bg": "#f3f2ea", "ink": "#22251c", "muted": "#55594a", "line": "#dcdac8", "soft": "#ebe9dc",
            "head": "#fdfcf7", "headink": "#22251c", "link": "#35552a", "visited": "#4a693a", "warn": "#f6ead6",
            "accent": "#a2481f", "accent2": "#a85a2a", "red": "#a8362b", "warnline": "#9a5d1a", "chip": "#e7e6d6",
            "chip_c": "#f1dcc5", "chip_d": "#dbe6d3", "input": "#fdfcf7", "panel": "#fdfcf7", "tint": "#dcdcc2",
            "radius": "8px", "shadow": "0 1px 2px rgba(40,50,25,.06)"},
    "quay": {**_SHORE, "bg": "#f4f3f1", "ink": "#1e2227", "muted": "#575d63", "line": "#dad7d0", "soft": "#eceae6",
             "head": "#ffffff", "headink": "#1e2227", "link": "#274f86", "visited": "#47598f", "warn": "#f8ecdc",
             "accent": "#a4561a", "accent2": "#a8621f", "red": "#b03a2e", "warnline": "#9a6420", "chip": "#e8e6e1",
             "chip_c": "#f3dfc8", "chip_d": "#d9e3ee", "input": "#ffffff", "panel": "#ffffff", "tint": "#d7dde5",
             "barline": "var(--link)", "radius": "6px", "shadow": "0 1px 2px rgba(30,34,39,.06)"},
    "light": {**_CLASSIC, "bg": "#ffffff", "ink": "#202122", "muted": "#54595d", "line": "#a2a9b1", "soft": "#f8f9fa",
              "head": "#eaecf0", "link": "#3366cc", "visited": "#6b4ba1", "red": "#d73333", "warn": "#fef6e7",
              "warnline": "#9a6700", "chip": "#eaecf0", "chip_c": "#fff3cd", "chip_d": "#d5fdf4", "input": "#ffffff"},
}
DEFAULT_THEME = "dune"
# B74: themes the wiki no longer offers. A stored pick of one (a reader's browser, wiki.yaml, --theme) quietly loads the default.
REMOVED = frozenset({"tan", "solarized"})
# the order the Settings page lists them in: these first, then the other built-in, theme files, VS Code themes
FIRST = ("dune", "shore", "tide", "heath", "fen", "quay", "nord")

# Each palette theme's dark mode: the same accents, lightened to read on a dark ground; text plain and light.
_DARK = {"red": "#e07a63", "warnline": "#c87a4f", "accent": "#e09a6f", "accent2": "#e8a87a",
         "shadow": "0 1px 2px rgba(0,0,0,.35)"}
DARK = {
    "shore": {**_DARK, "bg": "#121a19", "ink": "#e9e3dd", "muted": "#9aa5a1", "line": "#2b3734", "soft": "#1e2a27",
              "head": "#141e1c", "headink": "#e9e3dd", "link": "#86c9bd", "visited": "#a3d3ca", "warn": "#2f231a",
              "chip": "#243330", "chip_c": "#3b2b21", "chip_d": "#1f3733", "input": "#18221f", "panel": "#18221f",
              "tint": "#1d2b28"},
    "dune": {**_DARK, "bg": "#141618", "ink": "#ece8e3", "muted": "#9a9fa3", "line": "#2c3135", "soft": "#1e2225",
             "head": "#1b2022", "headink": "#ece8e3", "link": "#84c7bb", "visited": "#a3cfc6", "warn": "#29282a",
             "chip": "#252a2d", "chip_c": "#2e2c29", "chip_d": "#1f302d", "input": "#191c1e", "panel": "#1a1d20",
             "tint": "#222a29", "wash": "#8fa3b8",
             "accent": "#9db4cc", "accent2": "#d9b872", "warnline": "#d9b872"},
    "tide": {**_DARK, "bg": "#11171d", "ink": "#e3e9ee", "muted": "#93a3ad", "line": "#2a3540", "soft": "#1d2731",
             "head": "#161e26", "headink": "#e3e9ee", "link": "#7fc6bc", "visited": "#9fd3cb", "warn": "#2e241c",
             "chip": "#222d38", "chip_c": "#3a2c22", "chip_d": "#1d3533", "input": "#18212a", "panel": "#18212a",
             "tint": "#1f2c37"},
    "heath": {**_DARK, "bg": "#181416", "ink": "#ece5e8", "muted": "#a69ba1", "line": "#342c31", "soft": "#231d21",
              "head": "#1c171a", "headink": "#ece5e8", "link": "#d0a8e6", "visited": "#dcbcec", "warn": "#2c2119",
              "accent": "#e2a35a", "accent2": "#ecb877", "red": "#e8806b", "warnline": "#d99a52", "chip": "#2c2429",
              "chip_c": "#3a2b21", "chip_d": "#2a2535", "input": "#1f1a1d", "panel": "#1f1a1d", "tint": "#2a2128",
              "barline": "#e48fb4"},
    "fen": {**_DARK, "bg": "#151813", "ink": "#e6e9dc", "muted": "#a0a692", "line": "#2f3629", "soft": "#20251b",
            "head": "#191d15", "headink": "#e6e9dc", "link": "#a8d18f", "visited": "#bcdfa6", "warn": "#2c2318",
            "accent": "#e2946a", "accent2": "#ecab86", "red": "#e8806b", "warnline": "#d49058", "chip": "#272d21",
            "chip_c": "#3a2b20", "chip_d": "#243024", "input": "#1c2018", "panel": "#1c2018", "tint": "#252d20",
            "barline": "var(--link)"},
    "quay": {**_DARK, "bg": "#14171b", "ink": "#e6e9ec", "muted": "#9aa3ab", "line": "#2d343b", "soft": "#1f242a",
             "head": "#181c20", "headink": "#e6e9ec", "link": "#8db5ec", "visited": "#a7c5f0", "warn": "#2b2319",
             "accent": "#e3a05c", "accent2": "#edb67c", "red": "#ea8470", "warnline": "#d99a52", "chip": "#262c33",
             "chip_c": "#392d22", "chip_d": "#22303f", "input": "#1b1f24", "panel": "#1b1f24", "tint": "#232b33",
             "barline": "var(--link)"},
}


# The rarity scale (hydra/rarity/layer.py: grey, green, blue, purple, gold, orange) in every theme, light and dark: the values
# Apollo draws (app.css --rarity-N). Legendary (5) is the medals' gold, --gold below (owner 2026-12-03: "keep it and move it into
# the hydra's default current palette so the wiki matches"). A theme file may set `--rarity-N` under light or dark.
RARITY = {"light": {f"rarity-{i}": c for i, c in enumerate(("#79838c", "#3f8a52", "#3a6fb5", "#8250b8", "var(--gold)", "#d4702a"), 1)},
          "dark": {f"rarity-{i}": c for i, c in enumerate(("#9aa5ae", "#63b077", "#6a9be0", "#a98bdc", "var(--gold)", "#ee9150"), 1)}}

# The medals (Apollo app.css .mm: bronze Haiku, silver Sonnet, gold Opus), one metal each in light and dark; a theme file may set
# `--bronze`, `--silver` or `--gold` under light or dark.
METALS = {"light": {"bronze": "#a0643a", "silver": "#8c96a0", "gold": "#b8892b"},
          "dark": {"bronze": "#c98250", "silver": "#aab4be", "gold": "#d9a93f"}}


def _vars(t: dict) -> str:
    return "".join(f"--{k.replace('_', '-')}:{v};" for k, v in t.items())


FONT_KEYS = {"heading": "serif", "body": "sans"}       # wiki.yaml theme.fonts -> the variables they set


def sheet(theme: str = DEFAULT_THEME, custom: dict | None = None, mode: str = "light") -> str:
    """The theme's variables, then the stylesheet (`css` below is the one that takes a loaded theme)."""
    return theme_vars(theme, custom, mode) + "\n" + assets.text("wiki.css")


def theme_vars(theme: str = DEFAULT_THEME, custom: dict | None = None, mode: str = "light") -> str:
    """The theme's colours in its one mode: a theme is light or dark, never both (a palette's dark set is its own theme,
    "<Name> Night"). `data-mode` on <html> is set from the theme (mode.js, THEME_PICK), never chosen apart from it.
    `custom`: wiki.yaml `theme:` over it: `fonts` {heading, body}, `radius`, and any variable under
    `light` / `dark` (bg, ink, muted, line, soft, panel, head, headink, link, accent, accent2, tint...).
    """
    name = theme if theme in THEMES else DEFAULT_THEME
    c = custom if isinstance(custom, dict) else {}
    shared = {FONT_KEYS[k]: v for k, v in (c.get("fonts") or {}).items() if k in FONT_KEYS and v}
    if c.get("radius"):
        shared["radius"] = c["radius"]
    mode = "dark" if mode == "dark" else "light"
    light = {**RARITY["light"], **METALS["light"], **palettes.active("light"), **THEMES[name], **shared, **{k: v for k, v in (c.get("light") or {}).items() if v}}
    vs = light if mode == "light" else {**light, **RARITY["dark"], **METALS["dark"], **palettes.active("dark"), **DARK.get(name, {}), **shared,
                                        **{k: v for k, v in (c.get("dark") or {}).items() if v}}
    out = ":root{" + _vars(vs) + f"color-scheme:{mode}}}\n"
    out += "".join(f"[data-chart-palette={k}]{{{_vars(palettes.variables(k, mode))}}}\n" for k in palettes.categorical())
    if "on_chip" in vs:                                   # B74: chips filled so the ink would not read take their own text colour
        out += ".badge,.tqp-tags span{color:var(--on-chip)}\n"
    return out


SLUG =re.compile(r"[^a-z0-9]+")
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


def _rgb(h: str):
    h = h.lstrip("#")
    if len(h) in (3, 4):
        h = "".join(ch * 2 for ch in h)
    try:
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return None


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two #hex colours (1 when either is not one)."""
    la = []
    for h in (a, b):
        c = _rgb(h) if isinstance(h, str) else None
        if not c:
            return 1.0
        c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
        la.append(.2126 * c[0] + .7152 * c[1] + .0722 * c[2])
    hi, lo = max(la), min(la)
    return (hi + .05) / (lo + .05)


def _toward(h: str, ground: str, ratio: float) -> str:
    """`h` mixed toward `ground` until it is no more than `ratio`:1 against it (as dark as the other dark themes draw a line)."""
    a, g = _rgb(h), _rgb(ground)
    if not a or not g or contrast(h, ground) <= ratio:
        return h
    lo, hi = 0.0, 1.0                                          # share of `h` kept
    for _ in range(12):
        mid = (lo + hi) / 2
        c = "#" + "".join(f"{round((x * mid + y * (1 - mid)) * 255):02x}" for x, y in zip(a, g))
        lo, hi = (mid, hi) if contrast(c, ground) <= ratio else (lo, mid)
    return "#" + "".join(f"{round((x * lo + y * (1 - lo)) * 255):02x}" for x, y in zip(a, g))


# the strongest a dark theme's border / chip fill stands from its ground: Tide dark's line is 1.44:1; a VS Code dark theme's
# lighter grey (Dark Emerald's #616161 chips, drawn as rings round avatars and pills) reads as a pale border in the wiki
DARK_EDGE = 1.45


def _spread(h: str) -> float:
    """How far apart a colour's strongest and weakest channels are (0 for a grey, near 1 for a vivid colour)."""
    c = _rgb(h)
    return max(c) - min(c) if c else 0.0


def _mix(a: str, b: str, share: float) -> str:
    """`share` of `a` over the rest of `b`."""
    x, y = _rgb(a), _rgb(b)
    return "#" + "".join(f"{round((p * share + q * (1 - share)) * 255):02x}" for p, q in zip(x, y))


# a dark theme on a flat grey ground with a vivid accent it also uses for its hover / selection fills (Dark Emerald: #1F1F1F
# under #059669, hover #064e3b) takes its lining and its surfaces' faint tint from that accent, so the borders and panel edges belong to the theme instead of reading as plain grey
GREY_GROUND, VIVID_ACCENT, TINTED_PICK, SURFACE_TINT = .008, .4, .1, .06
LINE_EDGE, RING_EDGE = 1.3, DARK_EDGE
SURFACES = ("bg", "soft", "panel", "th", "head", "input")


def _lining(v: dict, bg: str) -> tuple[str, dict]:
    """(ground, variables) of a dark theme, its lining and surfaces tinted from the accent when the ground is neutral grey and
    the accent vivid; unchanged otherwise."""
    accent = v.get("accent") or v.get("link")
    pick = max((_spread(v[k]) for k in ("tint", "navbg") if v.get(k)), default=0)       # the theme's own hover / selection fill is coloured too
    if not accent or _spread(bg) > GREY_GROUND or _spread(accent) < VIVID_ACCENT or pick < TINTED_PICK:
        return bg, v
    v = {k: (_mix(accent, x, SURFACE_TINT) if k in SURFACES and len(x) == 7 and _spread(x) <= GREY_GROUND else x) for k, x in v.items()}
    ground = v["bg"]
    v["line"] = _toward(accent, ground, LINE_EDGE)
    v["chip"] = _toward(accent, ground, RING_EDGE)
    return ground, v


def _on(fill: str, today: str, *tries: str) -> str | None:
    """The text colour for a fill: None while `today` (what the stylesheet uses) already reads at AA (4.5:1), else the
    first of `tries` that does, else the one that reads best."""
    if contrast(fill, today) >= 4.5:
        return None
    ok = [t for t in tries if t and contrast(fill, t) >= 4.5]
    return ok[0] if ok else max((t for t in tries if t), key=lambda t: contrast(fill, t))


def _first(c: dict, *keys):
    for k in keys:
        v = c.get(k)
        if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{3,8}", v) and not re.fullmatch(r"#[0-9a-fA-F]{6}0[0-9a-fA-F]|#[0-9a-fA-F]{3}0", v):
            return v                                  # a colour, not a fully (or almost) transparent one
    return None


def from_vscode(doc: dict, ui: str | None = None, fix: dict | None = None) -> tuple[str, dict, dict]:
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
    v = {k: x for k, x in {**v, **(fix or {})}.items() if x}
    if mode == "dark":
        bg, v = _lining(v, bg)
        for k in ("line", "chip"):
            if v.get(k):
                v[k] = _toward(v[k], bg, DARK_EDGE)
    # text on a blue / accent / chip fill (--on-link, --on-accent, --on-chip): the theme's own button / badge text, else white
    # or black, only where the stylesheet's usual text (the ground colour, or the ink on a chip) would not read at AA
    on = [("on_link", "link", bg), ("on_accent", "accent", bg), ("on_chip", "chip", ink)]
    for k, fill, today in on:
        if v.get(fill):
            got = _on(v[fill], today, _first(c, "button.foreground", "badge.foreground"), "#ffffff", "#000000")
            if got:
                v[k] = got
    soft, line, muted = v.get("soft", bg), v.get("line", v.get("muted", ink)), v.get("muted", ink)
    roads = "#ffffff" if mode == "light" else soft
    m = {"background": bg, "earth": bg, "water": v.get("input", soft), "buildings": soft, "pier": soft,
         "boundaries": line, "other": roads, "minor_a": roads, "minor_b": roads, "link": line, "major": line,
         "highway": line, "city_label": ink, "subplace_label": muted, "state_label": muted, "country_label": muted,
         "city_label_halo": bg, "subplace_label_halo": bg, "state_label_halo": bg}
    return mode, v, m

# ---- discovery ----

# The installed VS Code themes the Settings page offers (owner, 2026-11-21); every other one still loads by name.
# B134: a VS Code theme's own colours that do not read as the wiki's variables (per theme: GitHub Dark's border is the near-black of its
# panels, which looks grey and flat here; Tokyo Night's comment grey is 2.4:1 and its link 4.4:1, its error red a dim grey), laid over what from_vscode reads
VSCODE_FIX = {"vsc-github-dark": {"line": "#080b10"},
              "vsc-tokyo-night": {"line": "#292e42", "muted": "#8a90b0", "link": "#7aa2f7", "visited": "#bb9af7", "accent": "#bb9af7",
                                  "accent2": "#e0af68", "red": "#f7768e"}}
# The installed VS Code themes the Settings page offers (owner, 2026-11-21); every other one still loads by name.
VSCODE_OFFERED = frozenset({"vsc-2-light-lynx-theme-pro", "vsc-3-night-lynx-theme-pro", "vsc-github-dark",
                            "vsc-github-light-high-contrast", "vsc-dark-emerald", "vsc-tokyo-night"})


def _shipped() -> Path:
    return Path(__file__).resolve().parents[1] / "themes"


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
    out = {n: {"name": n, "label": n.capitalize(), "kind": "builtin"} for n in THEMES}
    for n, x in _files(root).items():
        if n not in REMOVED:
            out.setdefault(n, x)
    for n, x in _vscode(_stamp(_vscode_roots())).items():
        out.setdefault(n, x)
    for n, x in list(out.items()):                           # B134: a palette with a dark set is two themes, the dark one "<Name> Night"
        if x["kind"] != "vscode" and _has_night(x):
            out.setdefault(n + NIGHT, {**x, "name": n + NIGHT, "night": n})
    return out


NIGHT = "-night"


def _has_night(x: dict) -> bool:
    if x["kind"] == "builtin":
        return x["name"] in DARK
    try:
        got = _load_file(x["path"], Path(x["path"]).stat().st_mtime_ns)
    except (ThemeError, OSError, ValueError):
        return False
    return not got.get("mode") and (got["base"] in DARK or bool(got.get("dark")))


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
def _vscode_theme(path: str, mtime: int, ui=None, fix: tuple = ()) -> tuple:
    """A VS Code theme file, read once per version of it (Settings lists every one, each visit). Shared: read only."""
    return from_vscode(_vscode_file(Path(path)), ui, dict(fix))


def load(name_or_path: str, root=None, cat: dict | None = None) -> dict:
    """A theme as {name, label, kind, base, light, dark, fonts, radius, map, mode}: `mode` set when the theme
    has only one (a VS Code theme), which the reader's light/dark switch then follows. `cat`: the catalog, when the
    caller already has it (a listing loads every theme: one catalog, not one per theme)."""
    cat = catalog(root) if cat is None else cat
    if name_or_path in REMOVED:
        name_or_path = DEFAULT_THEME
    p = Path(name_or_path)
    if name_or_path not in cat and p.suffix.lower() in SUFFIXES and p.is_file():
        x = {"name": slug(p.stem), "kind": "file", "path": str(p.resolve())}
    else:
        x = cat.get(name_or_path)
    if not x:
        raise ThemeError(f"no theme {name_or_path!r}: a theme's name (`hydra-ctl wiki themes` lists the {len(cat)} there are) "
                         "or a path to a .yaml or .json theme file")
    night = x.get("night")
    if night:                                                 # B134: the dark set of a palette, as a theme of its own
        t = load(night, root, cat)
        return {**t, "name": x["name"], "label": f"{t.get('label') or night} Night", "mode": "dark", "night": night}
    if x["kind"] == "builtin":                                # every theme has one mode: a built-in's own is light
        return {**x, "base": x["name"], "mode": "light"}
    if x["kind"] == "vscode":
        f = Path(x["path"])
        mode, vars_, m = _vscode_theme(str(f), f.stat().st_mtime_ns, x.get("ui"), tuple(VSCODE_FIX.get(x["name"], {}).items()))
        return {**x, "base": "dune", "mode": mode, mode: vars_, "map": {mode: m}}
    got = _load_file(x["path"], Path(x["path"]).stat().st_mtime_ns)
    if got["base"] not in THEMES:
        raise ThemeError(f"{x['path']}: base must be one of {', '.join(THEMES)}")
    return {**x, "mode": "light", **got}


def custom(t: dict) -> dict:
    """A loaded theme as theme_vars' `custom` (wiki.yaml `theme:` has the same shape)."""
    return {k: t[k] for k in ("light", "dark", "fonts", "radius") if t.get(k)}


def css(t: dict, conf_theme: dict | None = None) -> str:
    """A theme's variables (with the archive's wiki.yaml `theme:` over a built-in one), and its map colours as
    --map-light-<key> and --map-dark-<key> variables, which geomap.js lays over its own basemap colours."""
    c = custom(t) if t["kind"] != "builtin" else (conf_theme if isinstance(conf_theme, dict) else {})
    out = theme_vars(t["base"], c, t.get("mode") or "light")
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
    if asked:
        return load(asked, root)
    base = ((conf or {}).get("theme") or {}).get("base") if isinstance((conf or {}).get("theme"), dict) else None
    if base:
        try:
            return load(str(base), root)
        except (ThemeError, OSError, ValueError) as exc:
            print(f"hydra: wiki.yaml theme.base: {exc}")
    return load(DEFAULT_THEME, root)


def _resolve(pal: dict, k: str, d: int = 0) -> str:
    v = str(pal.get(k) or "")
    return _resolve(pal, v[6:-1].replace("-", "_"), d + 1) if v.startswith("var(--") and v.endswith(")") and d < 4 else v


# the colours a picker card's header preview is drawn from (the top bar and the rail's bookmark: wiki.css `B74: themes`)
PREVIEW = ("bg", "ink", "head", "headink", "panel", "soft", "line", "link", "accent", "tint", "th")


def palette(t: dict) -> dict:
    """The theme's resolved colours in its one mode (as theme_vars draws them)."""
    name = t["base"]
    shared = {FONT_KEYS[k]: v for k, v in (t.get("fonts") or {}).items() if k in FONT_KEYS and v}
    lt = {**THEMES[name], **shared, **(t.get("light") or {})}
    return {**lt, **DARK.get(name, {}), **shared, **(t.get("dark") or {})} if t.get("mode") == "dark" else lt


def listing(root=None) -> list[dict]:
    """For the Settings page: every theme with its label, kind, mode, four colours to show it by, and the colours of
    its header preview (`pv`), each drawn in its own mode."""
    rows = []
    cat = catalog(root)
    base = lambda kv: kv[1].get("night") or kv[0]                                    # a Night theme lists beside its light one
    rank = lambda kv: (FIRST.index(base(kv)) if base(kv) in FIRST else len(FIRST),
                       {"builtin": 0, "file": 1, "vscode": 2}[kv[1]["kind"]], base(kv), kv[0])
    for n, x in sorted(cat.items(), key=rank):
        if x["kind"] == "vscode" and n not in VSCODE_OFFERED:
            continue                                  # installed but not offered (a theme already chosen still loads)
        try:
            t = load(n, root, cat)
        except (ThemeError, OSError, ValueError) as exc:
            if x["kind"] == "file":                   # a person's own file: say why it is left out
                print(f"hydra: theme {n}: {exc}")
            continue                                  # a VS Code theme leaning on VS Code's defaults: not one we can draw
        pal = palette(t)
        rows.append({"name": n, "label": t.get("label") or n, "kind": t["kind"], "mode": t.get("mode") or "",
                     "from": x.get("from") or "", "sw": [_resolve(pal, k) for k in ("bg", "ink", "link", "accent")],
                     "pv": {k: _resolve(pal, k) for k in PREVIEW}})
    return rows


# the text colour on each solid fill: the fill var, its text var, the colour the stylesheet used before (so a theme that already reads keeps it)
ON_FILLS = (("link", "--on-link", "--panel"), ("chip", "--on-chip", "--ink"), ("accent", "--on-accent", "--panel"))


def _css_hex(css: str, var: str) -> str | None:
    m = re.search(r"(?<![\w-])" + re.escape(var) + r":(#[0-9a-fA-F]{6})", css)
    return m.group(1) if m else None


# B259: the marks drawn on a selected (--chip) row: each keeps its own colour where it reads at 3:1 on the fill, else --on-chip
SEL_MARKS = ("muted", "link", "accent", "warnline", "red", "line")


def _mix(a: str, b: str, t: float) -> str:
    """`a` at t, `b` at 1-t, as hex (what CSS color-mix in srgb draws)."""
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * t + int(b[i:i + 2], 16) * (1 - t)):02x}" for i in (1, 3, 5))


def cell_empty(css: str) -> str:
    """B262: the empty heatmap cell. Apollo draws it as --line mixed 60% into --panel (Tide 72%); where that is darker than 3:1 on --panel
    (the high-contrast themes, whose --line is near black) it is the lightest mix of the two that still reads 3:1 (WCAG non-text). "" where
    today's mix is fine, so the stylesheet's own mix stays."""
    line, panel = _css_hex(css, "--line"), _css_hex(css, "--panel")
    if not line or not panel or contrast(panel, _mix(line, panel, .72)) <= 3 or contrast(panel, line) < 3:
        return ""
    lo, hi = 0.0, 1.0
    for _ in range(20):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if contrast(panel, _mix(line, panel, mid)) >= 3 else (mid, hi)
    return _mix(line, panel, hi)


def with_on(css: str) -> str:
    """Gives a theme rule the --on-link / --on-chip / --on-accent it lacks: the colour already used if it reads at 4.5:1 (WCAG)
    on the fill, else the theme ink, else white, else black. A value the theme sets itself is kept."""
    add = ""
    for fill, name, usual in ON_FILLS:
        f = _css_hex(css, "--" + fill)
        if not f or re.search(re.escape(name) + ":", css):
            continue
        tries = [c for c in (_css_hex(css, usual), _css_hex(css, "--ink"), "#ffffff", "#000000") if c]
        ok = [c for c in tries if contrast(f, c) >= 4.5]
        add += f"{name}:{ok[0] if ok else max(tries, key=lambda c: contrast(f, c))};"
    chip, on = _css_hex(css, "--chip"), _css_hex(add and ";" + add, "--on-chip") or _css_hex(css, "--on-chip")
    for k in SEL_MARKS if chip and on else ():
        c = _css_hex(css, "--" + k)
        if c and not re.search(r"--sel-" + k + ":", css):
            add += f"--sel-{k}:{c if contrast(chip, c) >= 3 else on};"
    cell = cell_empty(css)
    if cell and "--cell-empty:" not in css:
        add += f"--cell-empty:{cell};"
    return css.replace(";color-scheme:", ";" + add + "color-scheme:", 1) if add else css


def export_look(root=None) -> dict:
    """B138: the theme table and the gem mark in one piece, for an app that draws Hydra's look (Apollo's generator reads it
    at build time). `themes`: every theme the Settings page offers, in its order, as {name, label, kind, mode, night, sw, pv,
    css}: `night` is the light theme a "<Name> Night" belongs to ("" otherwise) and `css` the theme's variables as one
    `:root[data-theme="<name>"]{...}` rule, in the theme's one mode (rarity colours included). `gem`: the rarity gem's
    svg (Tabler's filled diamond, the mark rarity.py draws), drawn with `fill: currentColor`."""
    cat = catalog(root)
    out = []
    for row in listing(root):
        n = row["name"]
        body = css(load(n, root, cat)).split("\n", 1)[0]
        assert body.startswith(":root{"), body[:40]
        out.append({**{k: row[k] for k in ("name", "label", "kind", "mode", "sw", "pv")},
                    "night": cat[n].get("night") or "",
                    "css": with_on(f':root[data-theme="{n}"]' + body[len(":root"):])})
    return {"themes": out, "gem": icons.svg(root, "tabler:diamond-filled", 14)}
