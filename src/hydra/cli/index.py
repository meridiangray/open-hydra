"""index: write the indexes beside what an archive keeps.

    hydra-ctl index sources [<dir>] [--rebuild]
    hydra-ctl index records [<dir>] [--rebuild]
    hydra-ctl index upstream [<dir>]

`sources` writes the source index (hydra.sources.sourceindex: the extracted text, its pages, printed page numbers and
sections) of every kept source that has none; with `--rebuild` of every one. A source is indexed when it is kept, so
this is for an archive from before the index.

`records` writes the record index (hydra.archive.recordindex: one row per record, where each note stands) of every collection
and source entry, all again (`--rebuild` says so, as for sources); the writes that change records keep it, so this is for an archive from before it
or from before a row grew."""
from __future__ import annotations

import shutil
from pathlib import Path

from hydra.api import sources as src
from hydra.archive import layout, recordindex, resources, upstream
from hydra.geo import register
from hydra.records import entities
from hydra.cli import style

MOVED = (("wikidata/items", "wikidata"), ("wikidata/props", "wikidata-property"), ("wikipedia", "wikipedia"))   # cache folder -> namespace

USAGE = "usage: hydra-ctl index sources [<dir>] [--rebuild] | records [<dir>] [--rebuild] | upstream [<dir>]"


def backfill_upstream(root: Path) -> dict:
    """The upstream entry (archive/upstream.py) of every register key the records hold, from this machine's register,
    and the Wikidata / Wikipedia answers moved in from `.hydra/cache`. No network."""
    held = sorted({str(v) for r in recordindex.index(root).records() for v in r["props"].get("upstream") or ()
                   if str(v).split(":", 1)[0].lower() in upstream.PLACES})
    got = register.store().keep(root, held) if held else []
    moved = {}
    for sub, ns in MOVED:
        src_dir, dst = root / layout.CACHE_DIR / sub, upstream.folder(root, ns)
        files = [f for f in src_dir.glob("*.json")] if src_dir.is_dir() else []
        for f in files:
            dst.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), dst / f.name)
        if files:
            moved[ns] = len(files)
    return {"register": len(got), "held": len(held), "moved": moved}


def main(argv: list[str]) -> int:
    flags = {a for a in argv if a.startswith("-")}
    pos = [a for a in argv if not a.startswith("-")]
    if flags - {"--rebuild"} or not pos or pos[0] not in ("sources", "records", "upstream") or len(pos) > 2 or (pos[0] == "records" and flags - {"--rebuild"}):
        style.usage(USAGE)
    root = resources.archive(pos[1] if len(pos) == 2 else None)
    if pos[0] == "records":
        recordindex.rebuild(root, entities.record_hs(root))
        print(f"{sum(m['count'] for m in recordindex.index(root).counts().values())} records indexed")
        return 0
    if pos[0] == "upstream":
        got = backfill_upstream(root)
        print(f"{got['register']} register entries kept for {got['held']} keys held; moved in: {got['moved'] or 'nothing'}")
        return 0
    got = src.backfill(root, rebuild="--rebuild" in flags)
    print(f"{got['built']} indexed, {got['kept']} already indexed, {got['no_text']} with no text")
    for f in got["failed"]:
        print(f"failed {f['source']}: {f['why']}")
    return 1 if got["failed"] else 0
