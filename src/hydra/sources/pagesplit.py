"""pagesplit.py: the one page split of a source's text: a PDF's own pages, else consecutive parts of about `PART_CHARS`
characters. The page-flow driver, Apollo and the MCP `read_source` all split here, so page N is the same text everywhere.

    pages_of(read)               {page: text} of a read's `page_ranges` (pages hydra found empty are left out)
    parts_of(read, size)         {part: text} for a source with no pages: parts cut at a blank line, a line end or a space
    split_pages(read, size)      ({page: text}, parted): a PDF's pages, else its parts (`parted` True)

A `read` is any dict with `text` and optionally `page_ranges` ([{page, start, end}]): `hydra.api.files.read(path)`,
or a kept source's text and ranges."""
from __future__ import annotations

PART_CHARS = 3500


def pages_of(read: dict) -> dict[int, str]:
    """{page number: its text} from a read's `page_ranges`."""
    text = read["text"]
    return {r["page"]: text[r["start"]:r["end"]] for r in read.get("page_ranges") or ()}


def parts_of(read: dict, size: int = PART_CHARS) -> dict[int, str]:
    """{part number: its text} for a source with no pages (text, HTML): consecutive parts of about `size` characters, cut
    at a blank line (else a line end, else a space), so a part never splits a word. Parts count from 1 and stand for
    pages everywhere in the flow; each is a slice of hydra's text, so quotes still check against it."""
    text = read["text"]
    out, start, n = {}, 0, 1
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            for sep in ("\n\n", "\n", " "):
                cut = text.rfind(sep, start + size // 2, end)
                if cut > 0:
                    end = cut + len(sep)
                    break
        if text[start:end].strip():
            out[n] = text[start:end]
            n += 1
        start = end
    return out


def split_pages(read: dict, size: int | None = None) -> tuple[dict[int, str], bool]:
    """The one page split: ({page number: its text}, parted). A PDF gives hydra's own pages; a source with none gives
    its parts of `size` characters (`parted` True)."""
    text = pages_of(read)
    if text:
        return text, False
    return parts_of(read, int(size or PART_CHARS)), True
