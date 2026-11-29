"""The chart palettes (wiki/look/palettes.py) against every shipped theme's ground, light and dark, and their CSS variables.

The checks are computed, not looked at (docs/plans/chart-palettes.md, "Checks"), after the dataviz method's validator:
    categorical   OKLCH lightness band, a chroma floor, neighbouring slots far enough apart in OKLab (x100) for normal
                  vision (15) and under protanopia / deuteranopia (Machado 2009; target 8, floor 6), every mark
                  at least 3:1 against the ground
    sequential    lightness rises step by step, the lightest step at least 2:1 against the ground
    diverging     both arms the same length, a grey middle, lightness rising toward it from both ends
The thresholds are the method's; a failing palette is re-stepped, never a threshold loosened."""
import math
import re

import pytest

from hydra.wiki.look import palettes, themes

BAND = {"light": (0.43, 0.78), "dark": (0.48, 0.70)}      # OKLCH lightness
CHROMA_FLOOR = 0.10
CVD_TARGET, CVD_FLOOR, NORMAL_FLOOR = 8.0, 6.0, 15.0
PAIR_MATES = 9.0                   # the dark set is held under 0.70 lightness and 3:1 on Nord's dark panel, which leaves a pair about 9 apart
CONTRAST_MIN, LIGHT_END_MIN = 3.0, 2.0
MACHADO = {"protan": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
           "deutan": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881))}


def lin(h):
    h = h.lstrip("#")
    return tuple((c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))


def lum(h):
    r, g, b = lin(h)
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def oklab(rgb):
    r, g, b = rgb
    l = (.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3)
    m = (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3)
    s = (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3)
    return (.2104542553 * l + .7936177850 * m - .0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + .4505937099 * s,
            .0259040371 * l + .7827717662 * m - .8086757660 * s)


def lch(h):
    L, a, b = oklab(lin(h))
    return L, math.hypot(a, b)


def simulated(h, kind):
    r = lin(h)
    return tuple(max(0.0, min(1.0, sum(m * c for m, c in zip(row, r)))) for row in MACHADO[kind])


def delta(a, b, kind=None):
    pa, pb = (simulated(a, kind), simulated(b, kind)) if kind else (lin(a), lin(b))
    return 100 * math.dist(oklab(pa), oklab(pb))


def categorical_problems(steps, mode, ground, floor=CVD_FLOOR):
    """Every way the eight steps fail on this ground, as sentences (none: they pass)."""
    out = []
    lo, hi = BAND[mode]
    for c in steps:
        L, C = lch(c)
        if not lo <= L <= hi:
            out.append(f"{c} lightness {L:.2f} outside {lo}-{hi}")
        if C < CHROMA_FLOOR:
            out.append(f"{c} chroma {C:.3f} below {CHROMA_FLOOR}")
        if contrast(c, ground) < CONTRAST_MIN:
            out.append(f"{c} contrast {contrast(c, ground):.2f} against {ground} below {CONTRAST_MIN}")
    for a, b in zip(steps, steps[1:]):
        if delta(a, b) < NORMAL_FLOOR:
            out.append(f"{a}/{b} normal vision {delta(a, b):.1f} below {NORMAL_FLOOR}")
        for kind in MACHADO:
            if delta(a, b, kind) < floor:
                out.append(f"{a}/{b} {kind} {delta(a, b, kind):.1f} below {floor}")
    return out


def cvd_worst(steps):
    return min(delta(a, b, k) for a, b in zip(steps, steps[1:]) for k in MACHADO)


def sequential_problems(steps, ground):
    out = []
    ls = [lch(c)[0] for c in steps]
    if not (all(x > y for x, y in zip(ls, ls[1:])) or all(x < y for x, y in zip(ls, ls[1:]))):
        out.append(f"lightness not monotonic: {[round(x, 3) for x in ls]}")
    near = min(contrast(c, ground) for c in steps)
    if near < LIGHT_END_MIN:
        out.append(f"the step nearest the ground is {near:.2f}:1, below {LIGHT_END_MIN}")
    return out


def diverging_problems(steps, mode, ground):
    out = []
    n = len(steps)
    if n % 2 == 0:
        return [f"{n} steps have no middle"]
    k = n // 2
    mid = steps[k]
    if lch(mid)[1] > 0.03:
        out.append(f"middle {mid} is not grey (chroma {lch(mid)[1]:.3f})")
    ls = [lch(c)[0] for c in steps]
    up = (lambda a, b: a <= b) if mode == "light" else (lambda a, b: a >= b)      # toward the middle: lighter on a light ground, darker on a dark one
    if not (all(up(a, b) for a, b in zip(ls[:k], ls[1:k + 1])) and all(up(b, a) for a, b in zip(ls[k:], ls[k + 1:]))):
        out.append(f"lightness does not run to the middle from both ends: {[round(x, 3) for x in ls]}")
    if min(contrast(c, ground) for c in (steps[0], steps[-1])) < CONTRAST_MIN:
        out.append("an end of the scale is under 3:1 against the ground")
    return out


def shipped():
    """[(theme, mode, ground name, ground hex)] for every built-in and shipped theme file (a palette's Night is a theme of its own)."""
    rows = []
    for name, x in themes.catalog().items():
        if x["kind"] == "vscode":
            continue
        t = themes.load(name)
        for g in ("bg", "panel"):
            rows.append((name, t["mode"], g, themes._resolve(themes.palette(t), g)))
    return rows


GROUNDS = shipped()
CAT = [k for k, p in palettes.PALETTES.items() if p["job"] == "categorical"]
SEQ = [k for k, p in palettes.PALETTES.items() if p["job"] == "sequential"]
DIV = [k for k, p in palettes.PALETTES.items() if p["job"] == "diverging"]


def test_the_table_is_what_the_plan_names():
    assert [p["name"] for p in palettes.PALETTES.values() if p["job"] == "categorical"] == ["Field", "Ink", "Pair"]
    assert [p["name"] for p in palettes.PALETTES.values() if p["job"] == "sequential"] == ["Blue", "Green", "Amber", "Grey"]
    assert [p["name"] for p in palettes.PALETTES.values() if p["job"] == "diverging"] == ["Brown–Teal", "Red–Blue"]
    assert palettes.DEFAULT == {"categorical": "field", "sequential": "blue", "diverging": "brown-teal"}
    for p in palettes.PALETTES.values():
        n = {"categorical": 8, "sequential": 7, "diverging": 7}[p["job"]]
        for mode in ("light", "dark"):
            assert len(p[mode]) == n and all(re.fullmatch(r"#[0-9a-f]{6}", c) for c in p[mode]), (p["name"], mode)


@pytest.mark.parametrize("key", CAT)
@pytest.mark.parametrize("theme,mode,which,ground", GROUNDS)
def test_categorical(key, theme, mode, which, ground):
    problems = categorical_problems(palettes.PALETTES[key][mode], mode, ground)
    assert not problems, f"{key} on {theme} {mode} {which} {ground}: {problems}"


@pytest.mark.parametrize("key", [k for k in CAT if k != "pair"])
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_categorical_reaches_the_target(key, mode):
    assert cvd_worst(palettes.PALETTES[key][mode]) >= CVD_TARGET


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_pair_members_tell_apart(mode):
    """Pair: slot k and slot k + 4 are one hue, darker and lighter; the two read as two."""
    steps = palettes.PALETTES["pair"][mode]
    for a, b in zip(steps, steps[4:]):
        assert delta(a, b) >= PAIR_MATES and min(delta(a, b, k) for k in MACHADO) >= CVD_FLOOR, (a, b)


@pytest.mark.parametrize("key", SEQ)
@pytest.mark.parametrize("theme,mode,which,ground", GROUNDS)
def test_sequential(key, theme, mode, which, ground):
    problems = sequential_problems(palettes.PALETTES[key][mode], ground)
    assert not problems, f"{key} on {theme} {mode} {which} {ground}: {problems}"


@pytest.mark.parametrize("key", DIV)
@pytest.mark.parametrize("theme,mode,which,ground", GROUNDS)
def test_diverging(key, theme, mode, which, ground):
    problems = diverging_problems(palettes.PALETTES[key][mode], mode, ground)
    assert not problems, f"{key} on {theme} {mode} {which} {ground}: {problems}"


def test_the_theme_emits_the_variables_of_its_one_mode():
    root, dark = themes.theme_vars("tide"), themes.theme_vars("tide", mode="dark")
    assert "color-scheme:light" in root and "color-scheme:dark" in dark and "prefers-color-scheme" not in root + dark
    for n in range(1, 9):
        assert f"--cat-{n}:{palettes.PALETTES['field']['light'][n - 1]};" in root
        assert f"--cat-{n}:{palettes.PALETTES['field']['dark'][n - 1]};" in dark
    for n in range(1, 8):
        assert f"--seq-{n}:{palettes.PALETTES['blue']['light'][n - 1]};" in root
        assert f"--div-{n}:{palettes.PALETTES['brown-teal']['dark'][n - 1]};" in dark


def test_every_categorical_palette_can_be_picked_by_attribute():
    css, dark = themes.theme_vars("tide"), themes.theme_vars("tide", mode="dark")
    for key in CAT:
        assert f"[data-chart-palette={key}]" in css
        assert palettes.PALETTES[key]["dark"][0] in dark.split(f"[data-chart-palette={key}]", 1)[1].split("}", 1)[0]


def test_a_theme_file_overrides_steps_and_the_table_keeps_its_own():
    custom = {"light": {"cat-3": "#123456"}, "dark": {"cat-3": "#654321"}}
    assert "--cat-3:#123456;" in themes.theme_vars("tide", custom).split("\n", 1)[0]
    assert "--cat-3:#654321;" in themes.theme_vars("tide", custom, "dark")
    assert palettes.PALETTES["field"]["light"][2] != "#123456"
