"""citepages: move a PDF's page numbers in `pages` into `pdfPages`, for one source.

    hydra-ctl citepages [<dir>] <source> [--printed] [--confirm]

Citations used to keep the PDF page in `pages` (the page-flow driver wrote them so). `pages` now means the number
printed on the document and `pdfPages` the page of the file. For the named source (its id, `prefix:id` or not),
each citation whose `pages` is plain digits ("20", "20-21") and has no `pdfPages` is rewritten with that value as
`pdfPages` and `pages` left blank; `--printed` then fills `pages` from the page's own printed number where the
kept PDF's page numbers can be read and confirmed (hydra-mcp must be installed), else it stays blank. A `pages`
such as "I-16" is already a printed number and is left. Previews by default: it counts what would change and
writes nothing. `--confirm` appends the rewritten rows to `.hydra/sources/citations.jsonl` (the latest row of a
pair wins, as for every citation; earlier rows stay)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from hydra import citations, layout, pagelabels, resources
from hydra.cli import style

USAGE = "usage: hydra-ctl citepages [<dir>] <source> [--printed] [--confirm]"
PDF_PAGE = re.compile(r"^\s*\d+\s*(?:[-–]\s*\d+)?\s*$")


def plan(root, source: str, printed: bool = False) -> dict:
    """What the move would do for `source`: {rows: [new rows], counts: {...}}; nothing is written."""
    root = Path(root)
    want = source.split(":", 1)[-1]
    latest: dict[tuple, dict] = {}
    for r in resources.read_jsonl_kept(root / citations.PATH):
        key = (r.get("record"), r.get("source"))
        if isinstance(key[0], str) and isinstance(key[1], str) and key[1].split(":", 1)[-1] == want:
            latest[key] = r
    counts = dict(rows=len(latest), move=0, already=0, printed_already=0, no_pages=0, printed_filled=0, printed_blank=0)
    labels: dict = {}
    if printed:
        try:
            from hydra_mcp import sources as src
        except ImportError:
            raise SystemExit("hydra: --printed needs hydra-mcp installed (it reads the PDF's page numbers)")
        sid = next((k[1] for k in latest), None)
        labels = src.page_labels_of(root, sid) if sid else {}
        counts["labelled_pdf_pages"] = len(labels)
    out = []
    for key, r in latest.items():
        pages, pdf = str(r.get("pages") or "").strip(), str(r.get("pdfPages") or "").strip()
        if pdf:
            counts["already"] += 1
        elif not pages:
            counts["no_pages"] += 1
        elif not PDF_PAGE.match(pages):
            counts["printed_already"] += 1
        else:
            counts["move"] += 1
            row = {k: v for k, v in r.items() if k != "pages"}
            row["pdfPages"] = pages
            got = pagelabels.printed_for(pages.replace("–", "-"), labels) if printed else None
            if got:
                row["pages"] = got
                counts["printed_filled"] += 1
            elif printed:
                counts["printed_blank"] += 1
            out.append(row)
    return {"rows": out, "counts": counts}


def main(argv: list[str]) -> None:
    flags = {a for a in argv if a.startswith("-")}
    if flags - {"--confirm", "--printed"} or "-h" in argv:
        style.usage(USAGE)
    pos = [a for a in argv if not a.startswith("-")]
    where = next((a for a in pos if resources.names_archive(a)), None)
    rest = [a for a in pos if a != where]
    if len(rest) != 1:
        style.usage(USAGE)
    root = resources.archive(where)
    p = plan(root, rest[0], "--printed" in flags)
    c = p["counts"]
    print(f"{rest[0]}: {c['rows']} citations; {c['move']} hold a PDF page in `pages` (moved to `pdfPages`); "
          f"{c['already']} already have `pdfPages`; {c['printed_already']} `pages` are not plain digits (kept as printed); "
          f"{c['no_pages']} have no pages")
    if "--printed" in flags:
        print(f"printed page filled for {c['printed_filled']}, left blank for {c['printed_blank']} "
              f"({c.get('labelled_pdf_pages', 0)} PDF pages have a confirmed printed number)")
    if "--confirm" not in flags:
        print("preview only: nothing written; add --confirm to write")
        return
    f = root / citations.PATH
    with f.open("a", encoding="utf-8") as fh:
        for row in p["rows"]:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"wrote {len(p['rows'])} rows to {f}")
