"""mapvendor.py — fetch the map's browser libraries (the Map view: wiki/geomap.py).

Seven pinned npm packages, each checked against the integrity hash npm publishes (or its kept files against theirs: KEPT), unpacked into
`wiki/assets/vendor/` with their licences. `python -m hydra.wiki.look.mapvendor` does it once
for a working copy; the wheel build does the same (setup.py), so the repo never stores them (the folder
is gitignored). Kept free of hydra imports so setup.py can load it before the package exists.

    maplibre-gl          BSD-3-Clause  the map renderer (ES modules; it loads its worker from beside itself)
    @protomaps/basemaps  BSD-3-Clause  the basemap style: layers and flavours for Protomaps vector tiles
    d3                   ISC           d3 v7, one UMD script: the Graph view's force layout (wiki/graph.py)
    terra-draw           MIT           drawing and editing shapes: the Atlas's + Feature (assets/geodraw.js)
    terra-draw-maplibre-gl-adapter  MIT   its MapLibre adapter; it imports "terra-draw", so the page carries an
                                       import map to the vendored copy (wiki/geomap.py)
    vis-timeline         Apache-2.0 OR MIT  the standalone UMD build (bundles vis-data) and its CSS: the Timeline view
                                       (wiki/timelineview.py)
    gsap                 GreenSock Standard "No Charge" License  the core only (no plugins): the Graph's motion (assets/graph.js);
                                       its licence is not in the package: assets/LICENSE-gsap.md

The basemap's fonts (SIL OFL 1.1) and sprites (MIT) are not packaged: the wiki fetches them with the
tiles and keeps them in the basemap cache (hydra/geo/basemap.py).
"""
from __future__ import annotations

import base64
import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path

DIR = Path(__file__).parents[1] / "assets" / "vendor"

LIBS = {   # npm package -> (version, integrity, {file in the tarball: name it is kept as})
    "maplibre-gl": ("6.16.0",
                    "sha512-gApO66EMtoDZuio680RUBvskR7ahFd/NNhLN4tBAs+Y7FeT4gQV8zVFgYVMRmFxQznOEzecW19w6xOd9XjZjiA==",
                    {"package/dist/maplibre-gl.mjs": "maplibre-gl.mjs",
                     "package/dist/maplibre-gl-worker.mjs": "maplibre-gl-worker.mjs",
                     "package/dist/maplibre-gl.css": "maplibre-gl.css",
                     "package/LICENSE.txt": "LICENSE-maplibre-gl.txt"}),
    "terra-draw": ("1.40.0",
                   "sha512-HMq/Eo0pU5nAm+KqKYYCoTChenh5PWXOFguIwIM1+w6jy7+smBElC3a7NRRqLGBb9oq/zOVZYypFUMui+JeqIA==",
                   {"package/dist/terra-draw.modern.js": "terra-draw.mjs"}),         # its licence is not in the
                                                                                    # package: assets/LICENSE-terra-draw.md
    "terra-draw-maplibre-gl-adapter": ("1.5.0",
                                       "sha512-wUv7WDIKln+cWkJOJZ68cOLwFhcBXlSN3GF56Dx8GLnmTTnQEZbIyzWRHjsxhn+TOXvxBOlCDl5JmCghIW3L4g==",
                                       {"package/dist/terra-draw-maplibre-gl-adapter.modern.js": "terra-draw-maplibre-gl-adapter.mjs"}),
    "d3": ("7.9.0",
           "sha512-e1U46jVP+w7Iut8Jt8ri1YsPOvFpg46k+K8TpCb0P+zjCkjkPnV7WzfDJzMHy1LnA+wj5pLT1wjO901gLXeEhA==",
           {"package/dist/d3.min.js": "d3.min.js", "package/LICENSE": "LICENSE-d3.txt"}),   # the Graph view
    "vis-timeline": ("8.5.6",
                     "sha512-Ga0ZkqZrcdB+oW7eRVLfZgw9JmjUnCrQ6zdK3uAso39210fKLmvtUAXPHeNnZpOYnrQDqSYPkXjfJMD9jE5mhQ==",
                     {"package/standalone/umd/vis-timeline-graph2d.min.js": "vis-timeline-graph2d.min.js",
                      "package/dist/vis-timeline-graph2d.min.css": "vis-timeline-graph2d.min.css",
                      "package/LICENSE.md": "LICENSE-vis-timeline.md"}),   # the Timeline view
    "@protomaps/basemaps": ("5.7.2",
                            "sha512-K1Yk6bWdULulYg+R2QRVXx4NzJZan5YQhpejEG0c1/sXruJrfPIPZuakpf3jwAgVmjIRVQwAv+yRafDeN0aaUQ==",
                            {"package/dist/esm/index.js": "basemaps.mjs"}),   # its licence is not in the
                                                                              # package: assets/LICENSE-protomaps-basemaps.md
    "gsap": ("3.13.0", None, {"package/dist/gsap.min.js": "gsap.min.js"}),       # the Graph's motion; checked by KEPT below
}
# a package added without npm's tarball hash on hand: each file it keeps is checked against its own hash instead
KEPT = {"gsap.min.js": "sha512-NcZdtrT77bJr4STcmsGAESr06BYGE8woZdSdEgqnpyqac7sugNO+Tr4bGwGF3MsnEkGKhU2KL2xh6Ec+BqsaHA=="}
FILES = [kept for _, _, files in LIBS.values() for kept in files.values()]


def missing(dest: Path = DIR) -> list[str]:
    return [f for f in FILES if not (Path(dest) / f).is_file()]


TIMELINE_FILES = ("vis-timeline-graph2d.min.js", "vis-timeline-graph2d.min.css")   # the Timeline view's two (wiki/timelineview.py)


def timeline_available() -> bool:
    return not any(f in missing() for f in TIMELINE_FILES)


def _same(blob: bytes, integrity: str) -> bool:
    """Whether `blob` has the hash an integrity string ("sha512-<base64>") names."""
    algo, want = integrity.split("-", 1)
    return base64.b64encode(hashlib.new(algo, blob).digest()).decode() == want


def fetch(dest: Path = DIR) -> Path:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for name, (ver, integrity, files) in LIBS.items():
        base = name.rsplit("/", 1)[-1]
        url = f"https://registry.npmjs.org/{name}/-/{base}-{ver}.tgz"
        with urllib.request.urlopen(url, timeout=120) as r:
            blob = r.read()
        if integrity and not _same(blob, integrity):
            raise RuntimeError(f"{name} {ver}: the download does not match its published hash")
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
            names = set(tf.getnames())
            for inner, kept in files.items():
                if inner not in names:
                    raise RuntimeError(f"{name} {ver} has no {inner}")
                with tf.extractfile(inner) as source:
                    data = source.read()
                if not integrity and not _same(data, KEPT[kept]):
                    raise RuntimeError(f"{name} {ver}: {kept} does not match its pinned hash")
                (dest / kept).write_bytes(data)
    (dest / "VERSIONS.txt").write_text("".join(f"{n} {v[0]}\n" for n, v in LIBS.items()), encoding="utf-8")
    return dest


if __name__ == "__main__":
    print(fetch())
