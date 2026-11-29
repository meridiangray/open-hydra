"""build.py: the Bazaar package hydra/atlas-standard, an OSM-like symbology for the Atlas.

    ..\\..\\..\\hydra-venv\\Scripts\\python.exe hydra-git/packages/atlas-standard/build.py

style/atlas.yaml is the package's one table (hydra/geo/atlasstyle.py reads its shape). This script checks it, copies the
Tabler icons it names from this machine's icon library (hydra.machine.iconlib: never downloaded here, never substituted)
into pkg/icons/, writes pkg/hydra-package.yaml and builds hydra-atlas-standard-<version>.hydrapkg into the registry that ships
inside hydra. The registry's index.yaml row is added by hand.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import yaml

from hydra.archive import layout
from hydra.geo import atlasstyle
from hydra.machine import iconlib, packages

HERE = Path(__file__).resolve().parent
PKG = HERE / "pkg"
REGISTRY = HERE.parents[1] / "src" / "hydra" / "registry"
NAME, VERSION = "hydra/atlas-standard", "0.0.2"


def icon_names(table: dict) -> list[str]:
    return sorted({d["icon"] for d in table["points"].values()})


def build() -> Path:
    table = atlasstyle.check(yaml.safe_load((HERE / "style" / "atlas.yaml").read_text(encoding="utf-8")), "style/atlas.yaml")
    shutil.rmtree(PKG, ignore_errors=True)
    (PKG / "style").mkdir(parents=True)
    shutil.copyfile(HERE / "style" / "atlas.yaml", PKG / "style" / "atlas.yaml")
    with tempfile.TemporaryDirectory() as tmp:
        for token in icon_names(table):
            if not token.startswith("tabler-"):
                raise SystemExit(f"{token}: this package's icons are Tabler's (tabler-<name>)")
            iconlib.import_to(tmp, "tabler:" + token.removeprefix("tabler-"))
        src = Path(tmp) / layout.RESOURCES_DIR / "icons"
        shutil.copytree(src, PKG / "icons")
    n = {k: len(table[k]) for k in ("lines", "areas", "points")}
    doc = {"name": NAME, "version": VERSION, "publisher": "Hydra", "category": "symbology", "shelves": ["icons", "symbology"],
           "summary": f"An OSM-like Atlas style: {n['points']} point classes with their own icons, {n['lines']} lines and {n['areas']} areas, light and dark.",
           "description": "The Atlas drawn with road, rail, river, border and land-use classes in a muted map palette, and a specific "
                          "icon for every aspect role, geo tool and place type (cities, airports, ports, embassies, bases, prisons, "
                          "campuses, mosques and churches, mines, power and oil sites). Installed, the Atlas and the Streets "
                          "basemap take their colours and widths from it, and the aspect chips and geo tools their icons.",
           "tags": ["atlas", "icons", "map", "osm"], "licence": ["MIT"],
           "attribution": f"Tabler Icons {iconlib.TABLER} (MIT); the map palette and class table are Hydra's, after OpenStreetMap's tag classes",
           "depends": [], "provides": {"symbology": {"icons": "icons/", "atlas": "style/atlas.yaml"}}}
    (PKG / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=10**6), encoding="utf-8")
    return packages.build(PKG, REGISTRY / f"hydra-atlas-standard-{VERSION}{packages.EXT}")


if __name__ == "__main__":
    print(build())
    sys.exit(0)
