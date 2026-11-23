"""propgroups.py: the concrete entity types a person can make by hand, and every property of each, grouped.

The data behind the Labels page's New entity panel (wiki/labnew.py, assets/labnew.js):

    types(root=None)             -> [{name, label, group, icon, start, props, common}]   one per concrete FtM type
    relations(schema)            -> [[label, edge schema, other end's range, code, side]]   the links the type can take
    group_of(prop, ftm_type)     -> the property group a property sits in
    code_of(prop, schema, root)  -> the Wikidata property code, or ""

A type is a non-abstract, non-edge descendant of Thing, minus documents and notes (those are sources, not entities)
and Feature (drawn on the map). `start` is the schema's own `featured` minus identifier-typed properties and the name:
the few fields the form opens with. `props` is every non-hidden property, [prop, label, FtM type, group, wikidata code, range (a link property's)]:
the form's + Property selector reaches all of them. `common` is Scribble's list of the properties worth filling in.
The ideas come from Scribble (docs/notes/hydrascribble_alignment.md); no code does.
"""
from __future__ import annotations

from hydra import schema

GROUPS = ["Common", "Wikidata", "Geography", "Names", "Dates", "Person", "Organization", "Money", "Online", "Identifiers", "Links", "Other"]
COMMON_TYPES = ["Person", "Organization", "Company", "PublicBody", "Position", "RealEstate", "Address", "Vessel", "Airplane", "Event"]
TYPE_GROUPS = ["People and bodies", "Places", "Vehicles", "Assets", "Events", "Accounts"]
TYPE_GROUP = {"Person": 0, "Organization": 0, "Company": 0, "PublicBody": 0, "LegalEntity": 0, "Position": 0,
              "Address": 1, "RealEstate": 1, "Place": 1, "Vessel": 2, "Airplane": 2, "Vehicle": 2,
              "Asset": 3, "Security": 3, "BankAccount": 3, "CryptoWallet": 3, "Contract": 3, "License": 3, "CallForTenders": 3,
              "Event": 4, "Trip": 4, "Project": 4, "CourtCase": 4, "Assessment": 4, "UserAccount": 5}
ICON = {"Person": "user", "Organization": "building-2", "Company": "building", "PublicBody": "landmark", "LegalEntity": "building-2",
        "Position": "network", "Address": "house", "RealEstate": "house", "Place": "map-pin", "Vessel": "ship", "Airplane": "plane",
        "Vehicle": "route", "Asset": "gem", "Security": "chart-donut-3", "BankAccount": "coins", "CryptoWallet": "coins",
        "Contract": "file-text", "License": "file-text", "CallForTenders": "file-text", "Event": "calendar", "Trip": "route",
        "Project": "checklist", "CourtCase": "landmark", "Assessment": "checklist", "UserAccount": "user"}
NOT_ENTRY = {"name", "sources", "upstream", "createdAt", "modifiedAt", "retrievedAt"}     # the name has its own box; the rest the app writes
NOT_TYPES = {"Feature"}

# Wikidata codes checked on wikidata.org that hydra/wdprops.py does not hold (2026-11-19); `title` of a Person is the honorific
EXTRA_CODES = {"email": "P968", "phone": "P1329", "website": "P856", "title": "P1476", "Person.title": "P511", "politicalAssociation": "P102",
               "height": "P2048", "weight": "P2067", "portOfRegistration": "P532", "flag": "P8047", "operator": "P137", "owner": "P127",
               "countryOfOrigin": "P495", "legalForm": "P1454", "full": "P6375", "latitude": "P625", "longitude": "P625",
               "imoNumber": "P458", "isin": "P946"}

# the group of a property by its name, before its FtM type decides
BY_NAME = {
    "Geography": {"birthPlace", "latitude", "longitude", "portOfRegistration", "city", "street", "street2", "region", "postalCode", "state",
                  "postOfficeBox", "subnationalArea", "startLocation", "endLocation", "location", "bankAddress", "area", "radius", "adminLevel",
                  "navigationArea", "placeType", "flag", "registrationPort"},
    "Names": {"firstName", "secondName", "middleName", "fatherName", "motherName", "lastName", "nameSuffix", "title"},
    "Person": {"gender", "ethnicity", "religion", "education", "position", "political", "politicalAssociation", "height", "weight",
               "eyeColor", "hairColor", "appearance", "spokenLanguage", "language", "military"},
    "Organization": {"legalForm", "status", "sector", "classification", "taxStatus", "department", "numberOfSeats", "program", "category"},
    "Money": {"amount", "amountEur", "amountUsd", "currency", "currencySymbol", "capital", "balance", "maxBalance", "collateral", "paymentOptions"},
}
BY_TYPE = {"country": "Geography", "address": "Geography", "name": "Names", "date": "Dates", "url": "Online", "email": "Online",
           "phone": "Online", "ip": "Online", "identifier": "Identifiers", "iban": "Identifiers", "entity": "Links",
           "gender": "Person", "language": "Person"}


def group_of(prop: str, ftm_type: str) -> str:
    for g, names in BY_NAME.items():
        if prop in names:
            return g
    return BY_TYPE.get(ftm_type, "Other")


def code_of(prop: str, sname: str | None = None, root=None) -> str:
    from hydra import wdprops
    t = wdprops.table(root)
    if prop == "address" and sname and not schema.is_a(sname, "Organization"):
        return "P6375"                     # a street address; P159 (headquarters location) is an organization's alone
    return EXTRA_CODES.get(f"{sname}.{prop}") or t.get(f"{sname}.{prop}") or t.get(prop) or EXTRA_CODES.get(prop) or ""


def names(root=None) -> list[str]:
    """The concrete types, in their groups' order, then by label."""
    schema.ensure_for(root) if root else schema.ensure()
    out = [n for n, s in schema.SCHEMA.items() if not s["abstract"] and not s["edge"] and schema.is_a(n, "Thing")
           and not schema.is_a(n, "Document") and not schema.is_a(n, "Note") and n not in NOT_TYPES]
    return sorted(out, key=lambda n: (TYPE_GROUP.get(n, 9), schema.SCHEMA[n]["label"].casefold()))


def one(name: str, root=None) -> dict:
    s = schema.SCHEMA[name]
    pdefs = schema.resolve(name)["props"]
    props = [[p, d["label"], d["type"], group_of(p, d["type"]), code_of(p, name, root), d.get("range") or ""]
             for p, d in pdefs.items() if not d.get("hidden") and p not in NOT_ENTRY]
    have = {p[0] for p in props}
    return {"name": name, "label": s["label"], "group": TYPE_GROUPS[TYPE_GROUP[name]] if name in TYPE_GROUP else "Other",
            "icon": ICON.get(name, "circle-dot"),
            "start": [p for p in s["featured"] if p in have and pdefs[p]["type"] not in ("identifier", "iban")],
            "props": props, "common": [p for p in COMMON.get(name, []) if p in have]}


def types(root=None) -> list[dict]:
    return [one(n, root) for n in names(root)]


# how a link reads from each end, [from the source, from the target]; an edge not here reads by its schema's own label
WORDS = {"Membership": ["Member of", "Has member"], "Directorship": ["Director of", "Directed by"], "Employment": ["Works for", "Employs"],
         "Occupancy": ["Holds", "Held by"], "Ownership": ["Owns", "Owned by"], "Payment": ["Paid", "Paid by"], "Debt": ["Owes", "Owed by"],
         "Representation": ["Represents", "Represented by"], "Succession": ["Precedes", "Follows"], "ContractAward": ["Awarded to", "Supplier of"],
         "ProjectParticipant": ["Takes part in", "Has participant"], "CourtCaseParty": ["Party to", "Has party"],
         "Associate": ["Associated with"], "Family": ["Related to"], "UnknownLink": ["Linked to"]}
SKIP = {"Documentation", "GeoLink", "Placement"}


def relations(sname: str, root=None) -> list[list]:
    """The edge schemata the type can be an end of: [label, edge schema, the other end's range, code, side] (side `s`: the
    type is the source end, `t`: the target end), as Scribble's relations_for. Documentation and GeoLink are not here:
    documents are sources, a place is the Geography tab's, and a rank is the Post tab's."""
    from hydra import wdprops
    schema.ensure()
    table = wdprops.table(root)
    out = []
    for n, s in schema.SCHEMA.items():
        e = s.get("edge")
        if not e or s["abstract"] or n in SKIP:
            continue
        pdefs = schema.resolve(n)["props"]
        for side, mine, other in (("s", e["source"], e["target"]), ("t", e["target"], e["source"])):
            rng, orng = (pdefs.get(mine) or {}).get("range"), (pdefs.get(other) or {}).get("range")
            if not (rng and orng and schema.is_a(sname, rng)):
                continue
            words = WORDS.get(n) or [e["label"][:1].upper() + e["label"][1:]]
            if side == "t" and len(words) < 2:
                continue                                    # the same words from either end: the source side says it
            label = words[0 if side == "s" else 1]
            out.append([label, n, orng, table.get(f"{n}.{other}") or "", side])
    return sorted(out, key=lambda r: (r[1], r[4]))


# Scribble's common() per type: the fields worth filling in (the schema's featured, required, caption and entity properties,
# merged up its chain), for the types hydra holds. Made once by loading scribble/scribble/ftm.py with importlib and calling
# common() on each type; kept to properties hydra's schema has, the identifier-typed ones out, `legalForm` and `status` out for
# Person (Scribble's chain pulls them in from LegalEntity) and `name` out (it has its own box). A literal: nothing reads Scribble.
COMMON = {
    "Address": ["full", "city", "street", "country", "summary", "remarks", "postalCode", "region", "state", "alias", "description", "address", "notes", "keywords", "sourceUrl"],
    "Airplane": ["type", "country", "operator", "owner", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "Assessment": ["publishDate", "author", "country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "Asset": ["country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "BankAccount": ["bankName", "iban", "bank", "country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "CallForTenders": ["authority", "onBehalfOf", "tenderers", "title", "country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl", "date", "startDate", "endDate", "recordId", "publisher"],
    "Company": ["jurisdiction", "incorporationDate", "alias", "dissolutionDate", "legalForm", "status", "sector", "email", "phone", "website", "address", "notes", "country", "summary", "description", "keywords", "sourceUrl"],
    "Contract": ["authority", "contractDate", "procedureNumber", "project", "title", "country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "CourtCase": ["fileDate", "country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "CryptoWallet": ["currency", "summary", "holder", "country", "alias", "description", "address", "notes", "keywords", "sourceUrl"],
    "Event": ["summary", "date", "location", "organizer", "involved", "startDate", "endDate", "description", "recordId", "sourceUrl", "publisher", "country", "alias", "address", "notes", "keywords"],
    "LegalEntity": ["country", "legalForm", "status", "email", "phone", "website", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "License": ["authority", "contractDate", "commodities", "procedureNumber", "project", "title", "country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "Organization": ["country", "legalForm", "status", "alias", "sector", "jurisdiction", "incorporationDate", "dissolutionDate", "email", "phone", "website", "address", "notes", "summary", "description", "keywords", "sourceUrl"],
    "Person": ["nationality", "birthDate", "lastName", "email", "phone", "title", "firstName", "secondName", "fatherName", "motherName", "birthPlace", "birthCountry", "deathDate", "citizenship", "gender", "position", "education", "religion", "political", "spokenLanguage", "address", "notes", "country", "website", "alias", "summary", "description", "keywords", "sourceUrl"],
    "Place": [],
    "Position": ["country", "subnationalArea", "organization", "inceptionDate", "dissolutionDate", "numberOfSeats", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "Project": ["startDate", "date", "endDate", "summary", "description", "recordId", "sourceUrl", "publisher", "country", "alias", "address", "notes", "keywords"],
    "PublicBody": ["country", "legalForm", "status", "alias", "sector", "jurisdiction", "incorporationDate", "dissolutionDate", "email", "phone", "website", "address", "notes", "summary", "description", "keywords", "sourceUrl"],
    "RealEstate": ["address", "country", "parent", "alias", "summary", "description", "notes", "keywords", "sourceUrl"],
    "Security": ["issuer", "country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "Trip": ["endLocation", "startLocation", "vehicle", "startDate", "endDate", "summary", "date", "location", "organizer", "involved", "description", "recordId", "sourceUrl", "publisher", "country", "alias", "address", "notes", "keywords"],
    "UserAccount": ["username", "service", "email", "owner", "country", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "Vehicle": ["type", "country", "owner", "operator", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],
    "Vessel": ["type", "flag", "country", "owner", "operator", "alias", "summary", "description", "address", "notes", "keywords", "sourceUrl"],}
