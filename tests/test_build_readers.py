"""test_build_readers.py: who reads the universe build's output directly (hydra-docs plans/modularization.md §4).

The last universe build lives in `universe/.parsed/` (`layout.UNIVERSE_PARSED`, its `geo/` part `layout.GEO_PARSED`,
`pages.jsonl`, `canon.jsonl`, `report.json`, ...). Every reader asks `hydra.records.entities` for them (`catalog`, which
keeps them current, and `built` for the parsed canon alone; format-upgrade S6) instead of opening those files. This
scans every .py in src/hydra and ../hydra-mcp/src/hydra_mcp, ignoring comments and docstrings, for a module that names
`UNIVERSE_PARSED` or
`GEO_PARSED`, calls `read_parsed`, or spells a build file (`pages.jsonl`, `.parsed`) in a string. `READERS` lists
today's modules, each with what it does there; it only shrinks: the test fails on a new reader and on a listed module
that no longer reads (delete its row in the same change). The homes stay: `layout` names the folder, `universe.layer`
reads it (`read_parsed`), `universe.compose` writes it, `records.entities` is the catalog."""
from __future__ import annotations

import ast
import re
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "hydra"
MCP = ROOT.parent / "hydra-mcp" / "src" / "hydra_mcp"

NAMES = {"UNIVERSE_PARSED", "GEO_PARSED"}          # layout's names for the build folder
CALLS = {"read_parsed"}                            # universe.layer's reader of one build file
TEXT = re.compile(r"pages\.jsonl?\b|(?:^|/)\.parsed\b")   # a build file spelled out in a string

# module -> what it does with the build output. Today (2026-11-26, S6: every reader of the built entities moved onto
# records.entities).
READERS: dict[str, str] = {
    # the homes: these stay
    "hydra.archive.layout": "home: names the folder (UNIVERSE_PARSED, GEO_PARSED)",
    "hydra.universe.layer": "home: read_parsed, the one reader of a build file",
    "hydra.universe.compose": "home: writes the build (pages.jsonl, geo/, the swap) and checks it is current",
    "hydra.records.entities": "home: catalog(), the entities of the last build, kept current per build stamp; built()",
    # the folder as a path, not its contents
    "hydra.archive.history.store": "leaves the build folder out of a save",
    "hydra.archive.packer": "leaves the build folder out of a pack",
    "hydra.archive.upgrade": "leaves the build folder out of a re-key (it is rebuilt after)",
    "hydra.archive.resources": "knows which folders only a build writes (damaged-file messages)",
    "hydra.build.rebuilder": "is the build current: report.json code stamp, pages.jsonl present",
    "hydra.geo.located": "writes and reads geo/ (located.jsonl, features.geojson): readers ask entities.catalog first",
    "hydra.universe.review": "canon.jsonl and the build folder for review",
    "hydra.universe.redirects": "the built canon's redirects (the one redirect chain, S4), cached on its stat",
    "hydra.wiki.pages.notifications": "report.json's stamp and time",
    "hydra.wiki.views.viewside": "is geo/located.jsonl there",
    "hydra_mcp.agent": "leaves .parsed out of the agent's scratch copy",
    "hydra_mcp.guidelines": "is pages.jsonl there",
}


def _files():
    for base, pkg in ((SRC, "hydra"), (MCP, "hydra_mcp")):
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.py")):
            parts = [pkg, *p.relative_to(base).with_suffix("").parts]
            if parts[-1] == "__init__":
                parts = parts[:-1]
            yield ".".join(parts), p


def _docstrings(tree) -> set[int]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def _hits(p: Path) -> list[tuple[int, str]]:
    """(line, what) for each place `p` touches the build output."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(p.read_text(encoding="utf-8"))
    skip, out = _docstrings(tree), []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in NAMES | CALLS:
            out.append((node.lineno, node.id))
        elif isinstance(node, ast.Attribute) and node.attr in NAMES | CALLS:
            out.append((node.lineno, node.attr))
        elif isinstance(node, ast.alias) and node.name in NAMES | CALLS:
            out.append((node.lineno, node.name))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            m = TEXT.search(node.value)
            if m:
                out.append((node.lineno, m.group(0)))
    return sorted(set(out))


def _scan() -> dict[str, list[tuple[int, str]]]:
    return {mod: h for mod, p in _files() if (h := _hits(p))}


def test_no_new_build_output_reader():
    new = sorted(set(_scan()) - set(READERS))
    assert not new, (f"module(s) read the universe build output directly {new}: ask hydra.records.entities.catalog "
                     "for the entities instead (plans/modularization.md §4)")


def test_listed_build_output_readers_still_read():
    gone = sorted(set(READERS) - set(_scan()))
    assert not gone, f"listed module(s) no longer read the build output {gone}: delete their rows from READERS"
