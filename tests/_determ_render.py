"""Helper of test_determinism.py: print what /collections and /labelling/types.json answer for the archive at argv[1]."""
import json
import sys

from hydra.wiki import site
from hydra.wiki.labels import labnew
from hydra.wiki.links import Links

root = sys.argv[1]
w = site.Wiki(root)
print(json.dumps({"collections": w.render_collections(Links(static=False)), "types": json.dumps(labnew.types(w))}))
