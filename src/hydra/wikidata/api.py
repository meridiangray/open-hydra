"""api.py — asking Wikidata: items and properties, cached on disk.

    fetch(qids, folder)      -> {Q: item}: the items asked for, then every item their claims point at
    describe(pids, folder)   -> {P: {label, description, datatype, formatter}}
    search(text, limit)      -> [{qid, label, description}]: items for a name (asks the net)
    wikipedia(title)         -> {title, description, extract, url}: the article's summary (asks the net)
    label(item)              -> the English label

Answers are kept one file each in the folder given (an archive's `.hydra/upstream/wikidata` for items and
`.hydra/upstream/wikidata-property` for properties: archive/upstream.py), so a second run asks nothing. `wbgetentities` takes 50 ids at a time; 40 are sent."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://www.wikidata.org/w/api.php"
UA = "hydra-ctl (https://github.com/meridiangray/open-hydra)"
BATCH = 40
PAUSE = 0.3                               # seconds between requests: Wikidata asks clients to be gentle


def _get(params: dict) -> dict:
    req = urllib.request.Request(f"{API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except (urllib.error.URLError, TimeoutError) as e:
        raise SystemExit(f"hydra: could not reach Wikidata: {getattr(e, 'reason', e)}") from None


def label(item) -> str:
    """The English label. Wikidata keeps a name that is alike in every language under `mul`."""
    labels = (item or {}).get("labels") or {}
    return (labels.get("en") or labels.get("mul") or {}).get("value", "")


def _cached(folder: Path, ids, ask) -> dict[str, dict]:
    """{id: answer} for ids: from files in folder, the rest from ask(batch) -> {id: answer} (then saved)."""
    folder.mkdir(parents=True, exist_ok=True)
    out, need = {}, []
    for i in ids:
        f = folder / f"{i}.json"
        if f.is_file():
            out[i] = json.loads(f.read_text(encoding="utf-8"))
        else:
            need.append(i)
    for n in range(0, len(need), BATCH):
        for i, answer in ask(need[n:n + BATCH]).items():
            out[i] = answer
            (folder / f"{i}.json").write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
        time.sleep(PAUSE)
    return out


def _entities(ids, props) -> dict[str, dict]:
    got = _get({"action": "wbgetentities", "ids": "|".join(ids), "format": "json",
                "props": props, "languages": "en|mul"})
    return {i: e for i, e in (got.get("entities") or {}).items() if "missing" not in e}


def _linked(item) -> set[str]:
    """The items a claim, or one of its qualifiers, points at."""
    out = set()
    for claims in (item.get("claims") or {}).values():
        for c in claims:
            snaks = [c["mainsnak"]] + [s for qs in (c.get("qualifiers") or {}).values() for s in qs]
            for s in snaks:
                v = (s.get("datavalue") or {}).get("value")
                if isinstance(v, dict) and str(v.get("id", "")).startswith("Q"):
                    out.add(v["id"])
    return out


def fetch(qids, folder, refs: bool = True) -> dict[str, dict]:
    """{Q: item} for the items asked for and, with refs, every item their claims point at."""
    items_dir = Path(folder)
    ask = lambda batch: _entities(batch, "labels|aliases|descriptions|claims")
    out = _cached(items_dir, list(qids), ask)
    if refs:
        wanted = sorted(set().union(*(_linked(out[q]) for q in qids if q in out)) - set(out))
        out.update(_cached(items_dir, wanted, ask))
    return out


def describe(pids, folder) -> dict[str, dict]:
    """{P: {label, description, datatype, formatter}}. `formatter` is the property's URL pattern
    (`https://viaf.org/viaf/$1`) when it is an identifier, else ''."""
    def ask(batch):
        out = {}
        for pid, e in _entities(batch, "labels|descriptions|datatype|claims").items():
            fmt = [c["mainsnak"]["datavalue"]["value"] for c in (e.get("claims") or {}).get("P1630", [])
                   if c["mainsnak"].get("datavalue")]
            out[pid] = {"label": label(e), "datatype": e.get("datatype", ""), "formatter": fmt[0] if fmt else "",
                        "description": ((e.get("descriptions") or {}).get("en") or {}).get("value", "")}
        return out
    return _cached(Path(folder), list(pids), ask)


def search(text: str, limit: int = 5) -> list[dict]:
    """[{qid, label, description}]: Wikidata's best items for a name (`wbsearchentities`), best first. Asks the net."""
    got = _get({"action": "wbsearchentities", "search": text, "language": "en", "format": "json", "limit": limit})
    return [{"qid": h["id"], "label": h.get("label") or "", "description": h.get("description") or ""}
            for h in got.get("search") or [] if h.get("id")]


def wikipedia(title: str) -> dict:
    """The English Wikipedia article's own summary, {title, description, extract, url}; {} when there is no such article.
    Asks the net."""
    url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"), safe="")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
            got = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise OSError(f"could not reach Wikipedia: {e}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise OSError(f"could not reach Wikipedia: {getattr(e, 'reason', e)}") from None
    return {"title": got.get("title") or title, "description": got.get("description") or "",
            "extract": got.get("extract") or "",
            "url": ((got.get("content_urls") or {}).get("desktop") or {}).get("page") or ""}
