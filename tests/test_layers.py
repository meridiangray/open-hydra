"""test_layers.py: imports go one way, base → model → engine → web → apps (hydra-docs plans/imports.md §2).

Scans every import in src/hydra, including imports inside functions. A module may import its own layer or a lower
one. `ALLOWED` lists today's upward edges; it only shrinks: the test fails on a new upward edge and on a listed edge
that is gone (delete its row in the same change).

A hydra import inside a function is allowed only with a reason on its line: `# lazy: cycle` (the two modules import
each other), `# lazy: upward` (an edge in ALLOWED), `# lazy: startup` (keeps a start-up path quick) or
`# lazy: optional` (an optional dependency). Everything else goes at the top of the file (owner, 2026-11-23: "we
should fix the imports in functions as soon as possible"). `LAZY_CEILING` counts the ones left; it may only fall."""
from __future__ import annotations

import ast
import functools
import warnings
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "hydra"

# layer number, name, top-level names under hydra (a subpackage name covers all its modules)
LAYERS = [
    (0, "base", "__init__ common archive text schema "
                "templating media rarity"),
    (1, "model", "sources "
                 "identity universe"),
    (2, "engine", "build enrich machine "
                  "agents records "   # these orchestrate builds, workflows and suggestions: engine, nothing below imports them
                  "checks geo review shape structure wikidata api operations"),
    (3, "web", "wiki"),
    (4, "apps", "cli __main__"),
]
# single modules that sit lower than their folder
MODULE_LAYER = {
    "hydra.cli.style": 0,
    "hydra.review.ids": 1, "hydra.review.verdicts": 1, "hydra.review.ledger": 1,
    "hydra.shape.captions": 1, "hydra.shape.rules": 1, "hydra.structure.fold": 1,
    "hydra.universe.hid": 0, "hydra.identity.types": 0, "hydra.wikidata.mapping": 0,        # pure: base modules import them
    "hydra.archive.collections_io": 1, "hydra.archive.collmeta": 1,                         # collection files: model (archive/ is base)
    "hydra.archive.packer": 2, "hydra.archive.upgrade": 2,                                  # writing a pack, moving a format-2 archive: engine
    "hydra.archive.history.store": 2,                                                             # compare builds both sides: engine (articles and chatstore moved up with it)
    "hydra.archive.history.found": 2, "hydra.archive.history.merge": 2, "hydra.archive.history.savedialog": 2,                # history's parts sit with store
    "hydra.archive.history.rewrite": 2, "hydra.archive.history.saves": 2,
    "hydra.archive.history.branches": 2, "hydra.archive.history.read": 2,                   # read: compare builds both sides
    "hydra.archive.history.fetch": 2,                                                       # B228: brings a branch home, with store
    "hydra.schema.vocab": 1,                                                                # adds the sourceKind words from sources.kinds: model
    "hydra.schema.kinship": 1,                                                              # the Family relationship words: model (schema/ is base)
    "hydra.schema.card": 2, "hydra.schema.props": 2,                                                                # which properties a type shows, in which theme: engine
    "hydra.sources.catalog": 2,                                                             # the sources an archive's entities cite: engine (sources/ is model)
    "hydra.review.trace": 1, "hydra.structure.cycles": 1, "hydra.shape.entities": 1,        # pure folds: review.ledger, shape.rules and universe.layer read them
    "hydra.structure.direction": 1, "hydra.universe.compose": 2,                            # new in plans/cycles.md W6, W7
    "hydra.universe.build": 2, "hydra.universe.backdrop": 2, "hydra.universe.members": 2,                                                         # it runs the whole universe build: engine
    "hydra.records.holders": 0,                                                             # this process's holder name: base (records/ is engine)
    "hydra.records.scope": 1, "hydra.records.recparse": 1, "hydra.records.stubs": 1,        # model (records/ is engine)
    "hydra.records.query": 1,
    "hydra.build.gencache": 0,                                                              # one generation key per archive: base (build/ is engine)
    "hydra.machine.userdirs": 0, "hydra.machine.secrets": 0,                                # base (machine/ is engine)
    "hydra.machine.profile": 1, "hydra.machine.chatconf": 1,                                # model (machine/ is engine)
}
MCP_LAYER = 5          # hydra_mcp, a separate package above everything in hydra

_TOP = {name: n for n, _, names in LAYERS for name in names.split()}


def layer(mod: str) -> int | None:
    if mod in MODULE_LAYER:
        return MODULE_LAYER[mod]
    parts = mod.split(".")
    if parts[0] == "hydra_mcp":
        return MCP_LAYER
    if parts[0] != "hydra":
        return None
    return _TOP.get(parts[1] if len(parts) > 1 else "__init__")


def _modules() -> dict[str, Path]:
    out = {}
    for p in SRC.rglob("*.py"):
        parts = ["hydra", *p.relative_to(SRC).with_suffix("").parts]
        if parts[-1] == "__init__":
            parts = parts[:-1]
        out[".".join(parts)] = p
    return out


@functools.lru_cache(maxsize=1)
def scan() -> tuple[frozenset[tuple[str, str]], tuple[tuple[str, int, str], ...], list[str]]:
    """(upward edges as (importer, imported), hydra imports inside functions as (module, line, reason or ""),
    modules with no layer)."""
    mods = _modules()

    def resolve(name: str) -> str:
        if name.startswith("hydra_mcp"):
            return name.split(".")[0] + ("." + name.split(".")[1] if "." in name else "")
        while name and name not in mods:
            name = name.rpartition(".")[0]
        return name

    up, lazy = set(), []
    for mod, path in mods.items():
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        with warnings.catch_warnings():              # invalid escapes in a few sources: Ruff reports those
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(text)
        pkg = mod.split(".") if path.name == "__init__.py" else mod.split(".")[:-1]
        top = {id(n) for n in tree.body}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                targets = [resolve(a.name) for a in node.names if a.name.split(".")[0] in ("hydra", "hydra_mcp")]
            elif isinstance(node, ast.ImportFrom):
                base = (".".join(pkg[: len(pkg) - node.level + 1] + ([node.module] if node.module else []))
                        if node.level else (node.module or ""))
                if base.split(".")[0] not in ("hydra", "hydra_mcp"):
                    continue
                if base.startswith("hydra_mcp"):
                    targets = [resolve(f"{base}.{a.name}") for a in node.names]
                else:
                    targets = [resolve(f"{base}.{a.name}") if f"{base}.{a.name}" in mods else resolve(base)
                               for a in node.names]
            else:
                continue
            targets = [t for t in targets if t and t != mod]
            if targets and id(node) not in top:
                said = " ".join(lines[node.lineno - 1:node.end_lineno]).partition("# lazy:")[2].split()
                lazy.append((mod, node.lineno, said[0] if said else ""))
            for t in targets:
                a, b = layer(mod), layer(t)
                if a is not None and b is not None and b > a:
                    up.add((mod, t))
    unplaced = sorted(m for m in mods if layer(m) is None)
    return frozenset(up), tuple(lazy), unplaced


# Today's upward edges (2026-11-23). Remove a row when its edge is fixed; never add one.
ALLOWED = {
    ("hydra.build.rebuilder", "hydra.wiki.pages.notifications"),
    ("hydra.enrich.suggest", "hydra.cli.hints"),
    ("hydra.enrich.suggest", "hydra.cli.todo"),
    ("hydra.enrich.suggest", "hydra.wiki.labels.labgeo"),
}

LAZY_CEILING = 52


def test_every_module_has_a_layer():
    _, _, unplaced = scan()
    assert not unplaced, f"add these to LAYERS or MODULE_LAYER in tests/test_layers.py: {unplaced}"


def test_no_new_upward_imports():
    up, _, _ = scan()
    new = sorted(up - ALLOWED)
    assert not new, ("these imports point to a higher layer (plans/imports.md §2); move the code down or pass it "
                     "in instead:\n" + "\n".join(f"  {a} -> {b}" for a, b in new))


def test_allowed_list_only_shrinks():
    up, _, _ = scan()
    gone = sorted(ALLOWED - up)
    assert not gone, "fixed, so delete these rows from ALLOWED:\n" + "\n".join(f"  {a} -> {b}" for a, b in gone)


REASONS = {"cycle", "upward", "startup", "optional"}


def test_every_import_inside_a_function_says_why():
    _, lazy, _ = scan()
    bad = [f"  {m}:{n}" + (f" (# lazy: {r}?)" if r else "") for m, n, r in lazy if r not in REASONS]
    assert not bad, ("a hydra import inside a function: move it to the top of the file, or end its line with "
                     "`# lazy: cycle|upward|startup|optional`:\n" + "\n".join(bad))


def test_imports_inside_functions_only_fall():
    _, lazy, _ = scan()
    assert len(lazy) <= LAZY_CEILING, (f"{len(lazy)} hydra imports inside functions, ceiling {LAZY_CEILING}: import "
                                       "at the top, or lower the ceiling when a change lowers the count")
