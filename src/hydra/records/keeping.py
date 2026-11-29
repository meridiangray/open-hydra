"""keeping.py — the body to store something under: `keep` (format-upgrade §2.4 rule 2, hid-coherence-audit §7 step 4).

    keep(root, ref, by)       -> the body to store under: published first when the last build only computed it
    computed(root, body)      is it an H the last universe build only computed (no table row, not redirected)?
    states(root)              -> ({body: parsed canon row}, the H-table), or None with no universe build to judge by

`records/entities.py` names these with the store registry (`entities.keep` is this `keep`). The writers that registry
reads its names from (enrichlog, suggeststate, archetypes, chatstore, articles) import them from here, so the registry
can import those writers at the top of its file.
"""
from __future__ import annotations


from hydra.universe import hid, layer, redirects, review, table


def states(root) -> tuple[dict, dict] | None:
    """({body: parsed canon row}, the H-table) of the last universe build; None when there is none to judge by."""
    built = review.last_build(root) if layer.is_universe(root) else None
    return None if built is None else (built, table.load(root))


def is_computed(body: str, built: dict, rows: dict) -> bool:
    """Of `states`: an H the build derived that nothing holds (no table row, not redirected)."""
    r = built.get(body)
    return bool(r) and body not in rows and r.get("state") == "c" and not r.get("redirect")


def computed(root, body: str) -> bool:
    """Is `body` an H the last universe build only computed (no H-table row, not redirected), so that it would move?"""
    got = states(root)
    return bool(got) and hid.is_h(body) and is_computed(hid.body(body), *got)


def keep(root, ref, by: str = "") -> str:
    """The body to store something under for the H `ref` names (an H, or a bare body). Followed through the H-table's
    redirects and the last build's to the H that holds its records now, then published when the last build only
    computed it (`universe/review.publish_one`, which writes the H-table through `table.save`), so the body cannot move
    when the entry gains a key or an earlier record. The one way to get a body to store under (format-upgrade §2.4
    rule 2). As `publish_one`: unchanged in a universe never built, and for anything that is no H; RuntimeError when the
    universe was built but its parsed canon is gone."""
    if not hid.is_h(str(ref).strip()):
        return ref
    body = hid.body(str(ref).strip())
    got = states(root)
    if got:
        body = redirects.chain(body, got[0], got[1])
    return review.publish_one(root, body, by=by)
