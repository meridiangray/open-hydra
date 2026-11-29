"""docstructure.py — which adapter reads a kept source, and the spans it gives (plans/doc-structure.md, DS3).

    adapter_for(url, file_name)          "wikitext", "pdf" or "plain": the rules that can read a kept text with no page
    spans_for(name, text, ranges, pdf)   the spans of `name` over a kept text (a PDF's file gives its line sizes)
    tag(name)                            "pdf@1": the adapter and its version, as the sidecar names it
    current(doc, name, text)             is a stored sidecar good for this text and this adapter version

A web page kept as HTML gets its spans when it is kept (`webtext.html_structure` reads the markup; the kept text has
lost it), under the adapter name "html". `sources.build_structure` rebuilds the rest, and keeps an "html" sidecar that
still fits its text.
"""
from __future__ import annotations

import urllib.parse
from pathlib import Path

from hydra.sources import adapters, pdflayout, structure


def tag(name: str) -> str:
    return f"{name}@{adapters.VERSION[name]}"


def adapter_for(url: str, file_name: str) -> str:
    if str(file_name).lower().endswith(".pdf"):
        return "pdf"
    host = urllib.parse.urlsplit(url or "").netloc.lower()
    if host.endswith("wikipedia.org") and "/wiki/" in (url or ""):
        return "wikitext"
    return "plain"


def spans_for(name: str, text: str, ranges: list[dict] | None = None, pdf_file: Path | None = None) -> list[dict]:
    if name == "pdf":
        lines = None
        if pdf_file is not None and ranges:
            try:
                lines = pdflayout.locate(text, ranges, pdflayout.line_sizes(pdf_file))
            except (OSError, ValueError, KeyError):          # a file the layer cannot be read from: no headings
                lines = None
        return adapters.pdf(text, ranges, lines)
    return adapters.wikitext(text) if name == "wikitext" else adapters.plain(text)


def current(doc: dict | None, name: str, text: str) -> bool:
    return structure.fits(doc, text) and doc["adapter"] == tag(name)
