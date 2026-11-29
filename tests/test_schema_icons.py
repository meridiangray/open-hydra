"""Every schema of the composed schema has a shipped icon of its own or an inherited one; only Thing keeps the dashed circle."""
from hydra.archive import layout, resources
from hydra.schema import loader as hschema
from hydra.wiki.look import icons

SHIPPED = resources.TEMPLATE / layout.RESOURCES_DIR / "icons"


def test_every_schema_has_a_shipped_icon():
    hschema.load()
    missing = []
    for name in hschema.SCHEMA:
        tok = icons.token(name)
        if name == "Thing":
            continue
        if not tok or tok == icons.PLACEHOLDER or not (SHIPPED / f"{icons.FILE.get(tok, tok)}.svg").is_file():
            missing.append(f"{name}: {tok!r}")
    assert not missing, missing


def test_every_mapped_icon_file_ships():
    bad = [f"{k}: {v}" for k, v in icons.SCHEMA_ICON.items() if not (SHIPPED / f"{icons.FILE.get(v, v)}.svg").is_file()]
    assert not bad, bad
