"""renames.py: the names an older archive or FtM uses, read as hydra spells them now (split out of ingest, which re-exports them)."""
from __future__ import annotations

FTM_RENAMES = {"proof": "sources"}               # standard FtM name -> hydra's (export writes them back)
SCHEMA_RENAMES = {"Siting": "GeoLink"}           # a schema's old name -> its name now: records, types and params of an older archive read as the new
LEGACY_LABELS = {"Siting": "Geo link", "Sitings": "Geo links", "is sited at": "is at", "Sited here": "Linked here"}
                                                 # what an older archive's own copy of a renamed type says, as the new type says it


def schema_name(name):
    """A schema's name as hydra spells it now."""
    return SCHEMA_RENAMES.get(name, name)
