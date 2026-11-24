"""The archive on disk: its format, files, lock, packs and history. `layout` (paths), `manifest` (hydra.yaml),
`archivespec` (the format's JSON Schemas), `io` (reading and writing files), `yamlcache`, `writelock`, `safepath`,
`secretfiles`, `resources` (shared resources, the active archive), `collections_io` and `collmeta` (collection files),
`packfile` and `packer` (opening and writing `.hydra` packs), `history` (snapshots), `upgrade` (format 2 to 3).
Nothing is imported here, so no import cycle can start in this file."""
