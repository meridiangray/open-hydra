"""palettes.py — the chart palettes: the table and nothing else (docs/plans/chart-palettes.md).

A palette is a named set of colours for one job: categorical (8 steps, a fixed order, never cycled), sequential
(7 steps, one hue) or diverging (7 steps, two hues round a grey middle). Each has a light set and a dark set, stepped
for its mode (the dark set is not the light one flipped). themes.py emits the active ones as CSS variables
`--cat-1..8`, `--seq-1..7`, `--div-1..7`; charts read only those. tests/test_palettes.py checks every palette against
every shipped theme's ground, light and dark.

Pair is ordered group hues first: slot k and slot k + 4 are the darker and lighter member of one hue.
Sequential and diverging steps run from the step nearest the ground to the strongest.

The schemes follow the ideas of ColorBrewer (Cynthia Brewer, Mark Harrower and The Pennsylvania State University;
Apache License 2.0, https://colorbrewer2.org): muted qualitative sets, single-hue ramps, brown-teal and red-blue
diverging scales. The steps here are re-stepped so each passes the checks above on every theme."""
from __future__ import annotations

PALETTES = {
    "field": {"name": "Field", "job": "categorical",
              "light": ["#1d94aa", "#bf6057", "#7a80ce", "#8c4d7f", "#3c8f50", "#525900", "#4781c3", "#a16035"],
              "dark": ["#1da1bb", "#cd865f", "#6698e4", "#d47caf", "#28a177", "#b48d23", "#569cd3", "#c0954a"]},
    "ink": {"name": "Ink", "job": "categorical",
            "light": ["#506be7", "#c64c07", "#099a91", "#e84e6a", "#2a9215", "#965cc1", "#729000", "#c14b78"],
            "dark": ["#1f9de7", "#e86655", "#2bb0a4", "#f06c77", "#6da20b", "#a678e9", "#7ba31e", "#d56ba8"]},
    "pair": {"name": "Pair", "job": "categorical",
             "light": ["#4077dd", "#086b45", "#ba1f19", "#8a3ab4", "#135788", "#359102", "#ca6870", "#8b79c8"],
             "dark": ["#7e9cde", "#35a180", "#fb6938", "#b080be", "#248fff", "#68b51d", "#c8778b", "#b779fa"]},
    "blue": {"name": "Blue", "job": "sequential",
             "light": ["#79a3d8", "#5a8ccc", "#3a76bf", "#125fb2", "#094b91", "#023871", "#002652"],
             "dark": ["#567eb1", "#5c8ece", "#629fec", "#73b1ff", "#94c3fe", "#b4d4fd", "#d2e5fe"]},
    "green": {"name": "Green", "job": "sequential",
              "light": ["#79af84", "#599c68", "#35884d", "#007432", "#005d26", "#00471a", "#00310f"],
              "dark": ["#558a61", "#5b9e6a", "#60b274", "#65c67d", "#83d695", "#9fe5ad", "#bbf4c5"]},
    "amber": {"name": "Amber", "job": "sequential",
              "light": ["#c2985d", "#b17f32", "#9d6900", "#815603", "#684400", "#503200", "#392200"],
              "dark": ["#9b7338", "#b38134", "#cc902e", "#e49e22", "#f0b256", "#fcc77b", "#feddb1"]},
    "grey": {"name": "Grey", "job": "sequential",
             "light": ["#a0a0a0", "#8a8a8a", "#757575", "#606060", "#4c4c4c", "#393939", "#272727"],
             "dark": ["#7c7c7c", "#8c8c8c", "#9d9d9d", "#aeaeae", "#bfbfbf", "#d1d1d1", "#e3e3e3"]},
    "brown-teal": {"name": "Brown–Teal", "job": "diverging",
                   "light": ["#8f5300", "#b37736", "#ceb196", "#e8e8e8", "#93c2be", "#079a94", "#02736e"],
                   "dark": ["#dd881b", "#ad7130", "#72583f", "#333333", "#3a6764", "#0a938e", "#15b5af"]},
    "red-blue": {"name": "Red–Blue", "job": "diverging",
                 "light": ["#a83634", "#c06a64", "#d6aca7", "#e8e8e8", "#a2bad8", "#5788c7", "#1762b6"],
                 "dark": ["#ed756e", "#b9645e", "#78534f", "#333333", "#4b5f7a", "#5182c1", "#59a0f9"]},
}
DEFAULT = {"categorical": "field", "sequential": "blue", "diverging": "brown-teal"}
PREFIX = {"categorical": "cat", "sequential": "seq", "diverging": "div"}


def variables(key: str, mode: str) -> dict[str, str]:
    """A palette's steps as theme variables, {"cat-1": "#..."}: the names themes.py emits (and a theme file may set)."""
    p = PALETTES[key]
    return {f"{PREFIX[p['job']]}-{i}": c for i, c in enumerate(p[mode], 1)}


def active(mode: str) -> dict[str, str]:
    """The default palette of each job, as theme variables."""
    return {k: v for job, key in DEFAULT.items() for k, v in variables(key, mode).items()}


def categorical() -> list[str]:
    """The categorical palettes' keys, in the order the picker lists them."""
    return [k for k, p in PALETTES.items() if p["job"] == "categorical"]
