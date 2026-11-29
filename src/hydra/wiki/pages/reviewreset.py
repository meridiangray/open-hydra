"""reviewreset.py — the Review page's Reset: forget the answers the page itself recorded (merges, places, references, names,
stubs, ends, dates, archetypes), so their questions are asked again. Other verdicts (a drawn geometry, a dismissed suggestion,
a hidden enrichment) and the records themselves stay."""
from __future__ import annotations

from pathlib import Path

from hydra.wiki.pages import reviewqueue
from hydra.shape import archetypes as A
from hydra.build import run as build
from hydra.archive.history import store as history
from hydra.review import answer as cli, verdicts as vd
from hydra.universe import build as ubuild, layer

KINDS = ("merge", "place", "ref", "cap", "stub", "end", "date", "arch")


def keys(root) -> list[str]:
    """The decisions Reset would clear."""
    return [d["key"] for d in reviewqueue.decided(root) if d["g"] in KINDS]


def reset(root) -> int:
    """Clear them as one change: the same writes as an answer of "clear", then one rebuild and one history entry."""
    root = Path(root)
    mine = keys(root)
    if not mine:
        return 0
    arch = [k for k in mine if k.startswith(reviewqueue.ARCH)]
    now = A.decisions(root)                            # written straight back: an archetype since removed cannot be "decided" any more
    for body in {k[len(reviewqueue.ARCH):].partition("--")[0] for k in arch}:
        left = {a: v for a, v in now.get(body, {}).items() if f"{reviewqueue.ARCH}{body}--{a}" not in arch}
        layer.set_pin(root, A.KEY + body, dict(sorted(left.items())) or None)
    flat = [k for k in mine if k not in arch]
    if flat:
        wanted = {x for k in flat for x in (k, cli.h_key(root, k))}
        for f in vd.files(root):
            doc = vd._yaml(f)
            for x in sorted(wanted & set(doc if isinstance(doc, dict) else ())):
                vd.set_verdict(f, x, None)
        build.build_archive(root)
        ubuild.build(root)
    history.auto(root, f"wiki review: reset {len(mine)} answers")
    return len(mine)
