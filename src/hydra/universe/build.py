"""build.py — the universe build, as the rest of hydra calls it: `build(root, ...)` and `pages_current(root)`.

The composition (members + H-table in, `universe/.parsed/` out) is `universe.compose`, which takes the function that
compiles a member archive as an argument. This module is the layer above it: it is the one that knows the archive
build (`hydra.build.run`), and gives `compose.build` that as `compile_`.

`hydra-ctl build` runs the identity half for a universe of one (`self` alone), reusing the archive it has just
compiled, so every build of such an archive gives its entities Hs. `hydra-ctl universe build` runs it all, every member.
"""
from __future__ import annotations

from hydra.build import run as hbuild
from hydra.universe import compose
from hydra.universe.compose import _fill, mark_scope, pages_current, pages_inputs  # noqa: F401  (re-exported: callers and tests use them here)


def _compile(root) -> dict:
    """A member archive compiled in memory (nothing written): what `layer.load_member` reads."""
    cap: dict = {}
    hbuild.build_archive(root, write=False, capture=cap)
    return cap


def _fill_hook(*a, **kw):
    return _fill(*a, **kw)                    # looked up here at call time, so `universe.build._fill` can be swapped


def build(root, **kw) -> dict:
    """The universe build of `root` (`compose.build`: its arguments and the write lock), compiling members with the archive build."""
    return compose.build(root, compile_=_compile, fill=_fill_hook, **kw)
