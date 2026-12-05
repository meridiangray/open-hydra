"""countries.py — the countries by ISO code: {iso code: [name, lon, lat]}, from the file hydra ships (Natural Earth, public domain).

Moved out of wiki/geomap.py (which re-exports `countries`) so the pages that only ask "is this a country" need not
import the Map. The machine's register is not read: this is the same Natural Earth source as its adm0 layer.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_COUNTRIES = Path(__file__).resolve().parent / "countries.json"


@lru_cache(maxsize=1)
def countries() -> dict[str, list]:
    """{iso code: [name, lon, lat]}: a country's name and where its label goes."""
    return json.loads(_COUNTRIES.read_text(encoding="utf-8"))["countries"]
