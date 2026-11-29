"""hydra.operations — Hydra's side of the operations plan (hydra-docs plans/operations.md): the applier that takes
what an operation proposed (plain dicts, no scribble-zero import) and writes it through the api pipeline.

    known_keys(root)                         every import key (`sha256:<hash>`, `zotero:KEY`, `calibre:<uuid>/<id>`, `archivebox:<timestamp>`) of the kept sources
    kept_state(root)                         {key: the item fields its source already has}, for amend-or-skip
    apply_sources(root, items, actor, ...)   keep / amend / skip the items of an import; one history step

Its operation is registered in a registry of its own, so it is not an MCP tool or a CLI word."""
from hydra.operations.sources import apply_sources, kept_state, known_keys

__all__ = ["apply_sources", "kept_state", "known_keys"]
