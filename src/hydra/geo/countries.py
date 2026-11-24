"""countries.py — the countries by ISO code: {iso code: [name, lon, lat]}, from the machine's register or the file hydra ships.

Moved out of wiki/geomap.py (which re-exports `countries` and `countries_now`) so the pages that only ask
"is this a country" need not import the Map.
"""
from __future__ import annotations

import json
import os
import time
from functools import lru_cache
from pathlib import Path

from hydra.geo import register

_KEPT: tuple = (0.0, None, None)


def countries() -> dict[str, list]:
    """countries_now(), kept for 5 seconds: a page asks it once per country of every entry (the Labels page ~1,700
    times), and each asking looks for up to three files (AU3). A register installed meanwhile is seen 5 s later."""
    global _KEPT
    now, home = time.monotonic(), os.environ.get("HYDRA_REGISTER_DIR")      # what moves the register's home
    if _KEPT[1] is None or now - _KEPT[0] > 5 or _KEPT[2] != home:
        _KEPT = (now, countries_now(), home)
    return _KEPT[1]


def countries_now() -> dict[str, list]:
    """{iso code: [name, lon, lat]}: a country's name and where its label goes. A register installed on this machine
    (it may be newer) is read from its adm0 layer; the one hydra ships is the same Natural Earth source as
    geo/countries.json (12 KB), read instead: loading the 2.7 MB layer only to ask "is this a country" cost the first
    page of every session over a second."""
    st = register.store()
    where = st._where("adm0")
    if (not where or where[1]) and _COUNTRIES.is_file():
        return _from_file()
    lay = st.layer("adm0")
    return _from_register(lay.path, lay.path.stat().st_mtime_ns) if lay else {}


_COUNTRIES = Path(__file__).resolve().parent / "countries.json"


@lru_cache(maxsize=2)
def _from_register(path, stamp) -> dict[str, list]:
    lay = register.store().layer("adm0")
    return {e["p"]["key"].split(":", 1)[1].lower(): [e["p"]["name"], *e["p"]["at"]]
            for e in lay.entries if e["p"]["key"].startswith("iso3166:")}


@lru_cache(maxsize=1)
def _from_file() -> dict[str, list]:
    doc = json.loads(_COUNTRIES.read_text(encoding="utf-8"))
    return doc["countries"]
