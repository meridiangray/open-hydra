"""wikitables.py: the pictures in a Wikipedia page's tables, each with the labels that sit under (or beside) it.

One call, no network: `pictures(html)` takes the HTML a MediaWiki `action=parse` returns (the same text Documents' Retrieve
keeps) and gives, per table, one row per picture cell: the Commons file, the thumbnail address Wikipedia drew, and the text of
the cells in the same column below it (rank pages: the rank's name, its Arabic, its transliteration), plus the row's own label
(the branch). Rowspan / colspan are expanded into a grid first, so the column a label belongs to is the picture's column.

    for t in pictures(html):
        for p in t["pictures"]:
            p["file"], p["labels"], p["row"]   # "17.RSA-LG.svg", ["فريق", "Fariq"], "Saudi Arabian Army"

Built for insignia pages ("Military ranks of …", "Ranks and insignia of …"), general for any table of pictures with labels.
Flag icons and other pictures under `min_px` wide are skipped (a branch's flag beside its name is a label, not a picture).
"""
from __future__ import annotations

import html as H
import re
from html.parser import HTMLParser
from urllib.parse import unquote


class _Tables(HTMLParser):
    """Each table as rows of cells: {text, imgs: [{file, src, w}], span: (rowspan, colspan), th}. Nested tables are their own."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[dict] = []
        self.stack: list[dict] = []          # open tables
        self.cell: dict | None = None
        self.skip = 0                        # inside <style> / <sup class=reference>: text not kept
        self.heading = ""                    # the last h2 / h3 / h4 text, the table's section
        self._h: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("h2", "h3", "h4"):
            self._h = []
        elif tag == "table":
            t = {"rows": [], "caption": "", "section": self.heading}
            self.tables.append(t)
            self.stack.append({"t": t, "cell": self.cell})
            self.cell = None
        elif not self.stack:
            return
        elif tag == "tr":
            self.stack[-1]["t"]["rows"].append([])
        elif tag in ("td", "th"):
            rows = self.stack[-1]["t"]["rows"] or [[]]
            if not self.stack[-1]["t"]["rows"]:
                self.stack[-1]["t"]["rows"].append(rows[0])
            self.cell = {"text": [], "imgs": [], "th": tag == "th",
                         "span": (int(a.get("rowspan") or 1), int(a.get("colspan") or 1))}
            self.stack[-1]["t"]["rows"][-1].append(self.cell)
        elif tag in ("style", "script") or (tag == "sup" and "reference" in (a.get("class") or "")):
            self.skip += 1
        elif tag == "img" and self.cell is not None:
            src = a.get("src") or ""
            m = re.search(r"/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/?]+)", src)
            if m:
                self.cell["imgs"].append({"file": unquote(m.group(1)), "src": ("https:" + src) if src.startswith("//") else src,
                                          "w": int(a.get("width") or 0), "alt": a.get("alt") or ""})
        elif tag == "br" and self.cell is not None and not self.skip:
            self.cell["text"].append("\n")

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4") and self._h is not None:
            self.heading = " ".join("".join(self._h).split())
            self._h = None
        elif tag == "table" and self.stack:
            self.cell = self.stack.pop()["cell"]
        elif tag in ("style", "script") and self.skip:
            self.skip -= 1
        elif tag == "sup" and self.skip:
            self.skip -= 1
        elif tag in ("td", "th"):
            self.cell = None

    def handle_data(self, data):
        if self._h is not None:
            self._h.append(data)
        if self.cell is not None and not self.skip:
            self.cell["text"].append(data)


def _grid(rows: list[list[dict]]) -> list[list[dict | None]]:
    """Rowspan / colspan expanded: grid[r][c] is the cell covering that slot (the same dict repeated)."""
    grid: list[list[dict | None]] = []
    for r, row in enumerate(rows):
        while len(grid) <= r:
            grid.append([])
        c = 0
        for cell in row:
            while c < len(grid[r]) and grid[r][c] is not None:
                c += 1
            rs, cs = cell["span"]
            for dr in range(rs):
                while len(grid) <= r + dr:
                    grid.append([])
                line = grid[r + dr]
                while len(line) < c + cs:
                    line.append(None)
                for dc in range(cs):
                    line[c + dc] = cell
            c += cs
    return grid


def _text(cell: dict | None) -> list[str]:
    """A cell's text as its lines, spaces tidied, empty lines dropped."""
    if not cell:
        return []
    raw = H.unescape("".join(cell["text"])).translate(_MARKS)
    return [" ".join(x.split()) for x in raw.split("\n") if x.strip()]


_MARKS = {ord(c): None for c in "‎‏‪‫‬‭‮⁦⁧⁨⁩"}   # direction marks


def thumb(src: str, px: int = 128) -> str:
    """The same Commons thumbnail at `px` wide (an SVG comes back as a PNG rendering): `/40px-` → `/128px-`."""
    return re.sub(r"/\d+px-", f"/{px}px-", src, count=1)


def pictures(html: str, min_px: int = 30) -> list[dict]:
    """Per table holding pictures: {section, row_label…, pictures: [{file, src, labels, row, col}]}. A picture's `labels` are the
    text lines of the cells below it in its column until the next picture row; `row` is the text of the row's first cell when that
    cell holds no picture (a branch name)."""
    p = _Tables()
    p.feed(html)
    out = []
    for t in p.tables:
        grid = _grid(t["rows"])
        def n_pics(line):
            return sum(1 for i, c in enumerate(line) if c and any(im["w"] >= min_px for im in c["imgs"]) and (i == 0 or line[i - 1] is not c))
        # a row with one picture counts too (a rank table's lone Field Marshal); a table with a single picture is kept only when
        # that picture has labels under it (below), so a lone infobox photo with no caption row is not a "table of pictures"
        pic_rows = [r for r, line in enumerate(grid) if n_pics(line) >= 1]
        if not pic_rows:
            continue
        single = sum(n_pics(grid[r]) for r in pic_rows) == 1
        found = []
        for k, r in enumerate(pic_rows):
            stop = pic_rows[k + 1] if k + 1 < len(pic_rows) else len(grid)
            line = grid[r]
            first = line[0] if line else None
            row_label = " ".join(_text(first)) if first and not any(im["w"] >= min_px for im in first["imgs"]) else ""
            row_label = re.sub(r"\s*\bv\s*t\s*e$", "", row_label)      # a navbox's "v t e" links after the name
            seen = set()
            for c, cell in enumerate(line):
                if not cell or id(cell) in seen:
                    continue
                seen.add(id(cell))
                for im in (x for x in cell["imgs"] if x["w"] >= min_px):
                    labels, below = [], set()
                    for rr in range(r + 1, stop):
                        under = grid[rr][c] if c < len(grid[rr]) else None
                        if under is not None and under is not cell and id(under) not in below and not under["imgs"]:
                            below.add(id(under))
                            labels += _text(under)
                    found.append({"file": im["file"], "src": im["src"], "labels": labels, "row": row_label, "col": c})
        if single and not (found and found[0]["labels"]):
            continue
        out.append({"section": t["section"], "pictures": found})
    return out
