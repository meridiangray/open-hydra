"""catalog.py: the Wikidata property catalogue, kept on this machine.

One file for every archive on the machine: `<config dir>/wikidata/properties.json`,

    {fetched, source, count, properties: {"P1449": {label, description, aliases, datatype, subject_types, equivalents}}}

    fetch(get=None, say=None)  -> status   fills the file from the Wikidata Query Service (the MediaWiki API when the query
                                           times out). Run only by the person: `hydra-ctl wikidata properties --fetch`.
                                           One generic query for every property, in English; no archive data is sent.
    status(path=None)          -> {fetched, source, count} | {"catalogue": "missing", "do": ...}
    load(path=None)            -> the catalogue, or None when none has been fetched
    lookup(code, cat=None)     -> one property's entry, or None
    match(field, schema=None, type=None, cat=None) -> candidates for a field name, scored with reasons; with no catalogue,
                                           {"catalogue": "missing", "do": ...}. Local only.

`get(url, params)` is the one place that reaches the network; tests pass their own.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from hydra.schema import loader as sch
from hydra.machine import userdirs

SPARQL = "https://query.wikidata.org/sparql"
API = "https://www.wikidata.org/w/api.php"
UA = "hydra-ctl properties catalogue"
MISSING = {"catalogue": "missing", "do": "the person runs hydra-ctl wikidata properties --fetch"}

QUERY = """SELECT ?p ?pLabel ?pDescription ?type
  (GROUP_CONCAT(DISTINCT ?alias; separator="|") AS ?aliases)
  (GROUP_CONCAT(DISTINCT ?subject; separator="|") AS ?subjects)
  (GROUP_CONCAT(DISTINCT ?equiv; separator="|") AS ?equivs)
WHERE {
  ?p a wikibase:Property; wikibase:propertyType ?type.
  OPTIONAL { ?p skos:altLabel ?alias. FILTER(LANG(?alias) = "en") }
  OPTIONAL { ?p p:P2302 ?c. ?c ps:P2302 wd:Q21503250; pq:P2308 ?subject. }
  OPTIONAL { ?p wdt:P1628 ?equiv. }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
GROUP BY ?p ?pLabel ?pDescription ?type"""


class FetchError(RuntimeError):
    pass


def path() -> Path:
    return userdirs.config_dir() / "wikidata" / "properties.json"


_CACHE: dict = {}


def load(file=None) -> dict | None:
    f = Path(file) if file else path()
    try:
        st = f.stat()
    except OSError:
        return None
    key = (str(f), st.st_size, st.st_mtime_ns)
    if _CACHE.get("key") != key:
        try:
            _CACHE.update(key=key, cat=json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None
    return _CACHE["cat"]


def status(file=None) -> dict:
    cat = load(file)
    if not cat:
        return dict(MISSING)
    return {"fetched": cat.get("fetched"), "source": cat.get("source"), "count": cat.get("count", len(cat.get("properties") or {}))}


def lookup(code: str, cat: dict | None = None) -> dict | None:
    cat = cat if cat is not None else load()
    return ((cat or {}).get("properties") or {}).get(str(code or "").strip().upper())


# ---- fetching ------------------------------------------------------------------------------------------------------

def _get(url: str, params: dict) -> dict:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                 headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def _kebab(uri: str) -> str:
    """http://wikiba.se/ontology#WikibaseItem -> wikibase-item."""
    name = str(uri).rsplit("#", 1)[-1].rsplit("/", 1)[-1]
    special = {"Monolingualtext": "monolingualtext", "Url": "url", "Time": "time", "Quantity": "quantity", "String": "string",
               "CommonsMedia": "commonsMedia", "GlobeCoordinate": "globe-coordinate", "ExternalId": "external-id",
               "WikibaseItem": "wikibase-item", "WikibaseProperty": "wikibase-property"}
    return special.get(name) or re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def _id(uri: str) -> str:
    return str(uri).rsplit("/", 1)[-1]


def _from_sparql(doc: dict) -> dict:
    out = {}
    for b in (doc.get("results") or {}).get("bindings") or []:
        v = lambda k: (b.get(k) or {}).get("value", "")
        code = _id(v("p"))
        if not re.fullmatch(r"P\d+", code):
            continue
        out[code] = {"label": v("pLabel") if v("pLabel") != code else "", "description": v("pDescription"),
                     "aliases": sorted({a for a in v("aliases").split("|") if a}),
                     "datatype": _kebab(v("type")),
                     "subject_types": sorted({_id(s) for s in v("subjects").split("|") if s}),
                     "equivalents": sorted({e for e in v("equivs").split("|") if e})}
    return out


def _claim_ids(claims: dict, prop: str, qualifier: str | None = None) -> list[str]:
    out = []
    for c in claims.get(prop) or []:
        if qualifier:
            for q in ((c.get("qualifiers") or {}).get(qualifier) or []):
                val = (q.get("datavalue") or {}).get("value")
                if isinstance(val, dict) and val.get("id"):
                    out.append(val["id"])
        else:
            val = (c.get("mainsnak") or {}).get("datavalue", {}).get("value")
            out.append(val if isinstance(val, str) else (val or {}).get("id", ""))
    return [x for x in out if x]


def _from_api(get, say=None) -> dict:
    codes, cont = [], {}
    while True:
        doc = get(API, {"action": "query", "list": "allpages", "apnamespace": 120, "aplimit": 500, "format": "json", **cont})
        codes += [p["title"].split(":", 1)[-1] for p in (doc.get("query") or {}).get("allpages") or []]
        cont = doc.get("continue") or {}
        if not cont:
            break
    out = {}
    for i in range(0, len(codes), 50):
        doc = get(API, {"action": "wbgetentities", "ids": "|".join(codes[i:i + 50]), "format": "json", "languages": "en",
                        "props": "labels|descriptions|aliases|datatype|claims"})
        for code, e in (doc.get("entities") or {}).items():
            if "missing" in e:
                continue
            claims = e.get("claims") or {}
            subjects = []
            for c in claims.get("P2302") or []:                        # property constraint
                if ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value", {}).get("id") == "Q21503250":
                    subjects += _claim_ids({"c": [c]}, "c", "P2308")
            out[code] = {"label": (e.get("labels") or {}).get("en", {}).get("value", ""),
                         "description": (e.get("descriptions") or {}).get("en", {}).get("value", ""),
                         "aliases": sorted({a["value"] for a in (e.get("aliases") or {}).get("en", [])}),
                         "datatype": e.get("datatype", ""), "subject_types": sorted(set(subjects)),
                         "equivalents": sorted(set(_claim_ids(claims, "P1628")))}
        if say:
            say(f"{min(i + 50, len(codes))} of {len(codes)} properties")
    return out


def fetch(get=None, say=None, file=None) -> dict:
    """Fill the catalogue. Only the person runs this (hydra-ctl wikidata properties --fetch)."""
    get = get or _get
    source = "sparql"
    try:
        props = _from_sparql(get(SPARQL, {"query": QUERY, "format": "json"}))
        if not props:
            raise FetchError("the query returned nothing")
    except (OSError, ValueError, FetchError, KeyError) as first:      # timed out, refused, or not JSON
        if say:
            say(f"the query service did not answer ({first}); asking the API")
        source = "api"
        try:
            props = _from_api(get, say)
        except (OSError, ValueError, KeyError) as e:
            raise FetchError(f"could not reach Wikidata: {e}") from None
    if not props:
        raise FetchError("Wikidata answered with no properties")
    doc = {"fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": source, "count": len(props),
           "properties": dict(sorted(props.items(), key=lambda kv: int(kv[0][1:])))}
    f = Path(file) if file else path()
    f.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=f.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(doc, h, ensure_ascii=False)
    os.replace(tmp, f)
    return {"fetched": doc["fetched"], "source": source, "count": len(props)}


# ---- matching ------------------------------------------------------------------------------------------------------

STOP = {"of", "the", "a", "an", "in", "for", "to", "or", "and", "by", "on"}
FITS = {"date": {"time"}, "entity": {"wikibase-item"}, "url": {"url"}, "email": {"string", "url"}, "number": {"quantity"},
        "identifier": {"external-id", "string"}, "string": {"string", "monolingualtext"}, "text": {"string", "monolingualtext"},
        "name": {"string", "monolingualtext"}, "country": {"wikibase-item"}, "language": {"wikibase-item"},
        "phone": {"string"}, "address": {"string", "monolingualtext"}}
# what a subject-type constraint names for a schema (Q5 human, Q43229 organization, ...)
SUBJECTS = {"Person": {"Q5"}, "LegalEntity": {"Q43229", "Q4830453", "Q5"}, "Organization": {"Q43229"},
            "Company": {"Q4830453", "Q783794", "Q43229"}, "PublicBody": {"Q327333", "Q43229"},
            "Address": {"Q319608"}, "Place": {"Q2221906", "Q618123"}, "Vessel": {"Q11446"}, "Airplane": {"Q11436"},
            "Event": {"Q1656682"}, "Position": {"Q4164871"}}


def words(text: str) -> list[str]:
    """camelCase, snake_case and plain text as lower-case words."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", str(text or ""))
    return [w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w]


def _key(text: str) -> frozenset:
    return frozenset(w for w in words(text) if w not in STOP)


def _flat(text: str) -> str:
    return "".join(w for w in words(text) if w not in STOP)


def match(field: str, schema: str | None = None, type: str | None = None, cat: dict | None = None, limit: int = 5):
    cat = cat if cat is not None else load()
    if not cat or not cat.get("properties"):
        return dict(MISSING)
    want = _key(field)
    if not want:
        return []
    flat = _flat(field)
    subjects = set()
    if schema:
        for a in (sch.ancestors(schema) or (schema,)):
            subjects |= SUBJECTS.get(a, set())
    out = []
    for code, p in cat["properties"].items():
        score, why = 0.0, []
        label = _key(p.get("label", ""))
        if label and label == want:
            score, why = 1.0, [f"label '{p['label']}'"]
        else:
            for a in p.get("aliases") or []:
                if _key(a) == want:
                    score, why = 0.9, [f"alias '{a}'"]
                    break
            if not score and p.get("label") and _flat(p["label"]) == flat:      # nick_name, nickname
                score, why = 0.95, [f"label '{p['label']}'"]
            if not score and any(_flat(a) == flat for a in p.get("aliases") or []):
                score, why = 0.85, ["alias"]
            if not score and label:
                inter = len(want & label)
                if inter:
                    score = 0.7 * inter / len(want | label)
                    why = [f"label '{p['label']}' shares {', '.join(sorted(want & label))}"]
        if score <= 0.0:
            continue
        if type and p.get("datatype") in FITS.get(type, ()):
            score, why = score + 0.1, why + [f"datatype {p['datatype']}"]
        if subjects and subjects & set(p.get("subject_types") or []):
            score, why = score + 0.1, why + [f"subject {sorted(subjects & set(p['subject_types']))[0]}"]
        if score >= 0.35:
            out.append({"code": code, "label": p.get("label", ""), "datatype": p.get("datatype", ""),
                        "score": round(min(score, 1.2), 2), "why": why})
    out.sort(key=lambda r: (-r["score"], int(r["code"][1:])))
    return out[:limit]
