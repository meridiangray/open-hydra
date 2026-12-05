"""clusters — judged groupings of records that belong together (hydra-docs plans/clusters.md).

    layer.py     the authored file `.hydra/clusters.yaml`, its checks on a write, the re-pointing after a rebuild and the pages
                 a cluster stands on (derived from its members' citations, never stored)

A cluster is a judgement, not something a source states, so it is never an entity: no H id, no wiki page, not in the build's
entity counts, never a row of `universe/canon.jsonl`. Its id is `clu-<body>`, a prefix reserved for it (api/mint.py RESERVED)."""
