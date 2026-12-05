"""The Wikidata layer (.hydra/schema/wikidata/): hydra's P-codes as data of their own, beside FtM and the extensions,
applied after the model loads (plans/wikidata-layer.md, WD1-WD4)."""
import re

from hydra.archive import layout
from hydra.schema import loader as schema
from hydra.schema import wdlayer, wdprops
from hydra.wikidata import mapping

from _paths import TEMPLATE


def _layer(root, text: str, name: str = "properties"):
    f = root / layout.WIKIDATA_LAYER / f"{name}.yaml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def test_the_layer_is_the_table_every_write_stamps():
    layer = wdlayer.load()
    assert layer["properties"] == wdprops.table()
    assert layer["none"] == []
    assert layer["classes"] == mapping.load(None)["classes"]         # the import's classes, as shipped
    inv = wdprops.inverse(mapping.load(None))                          # the shipped import map adds nothing the layer lacks
    assert {k: layer["properties"].get(k) for k in inv} == inv
    assert wdprops.code("GeoLink.seat") == "P159" and wdprops.code("organization", "Membership") == "P463"


def test_every_layer_key_resolves_in_the_loaded_model():
    assert wdlayer.errors() == []


def test_a_key_the_model_lacks_is_reported(tmp_path):
    _layer(tmp_path, 'properties: {Person.nosuch: "P1", nosuchfield: "P2", Nope.name: "P3", GeoLink.nowhere: "P4",\n'
                     '  GeoLink.work: "P937", GeoLink.entity: "P5", Person.country: "P17", name: "X1"}\n'
                     'none: [Person.alsonot, GeoLink.work]\n')
    _layer(tmp_path, "classes: {Q5: Person, Q1: Nobody}\n", "classes")
    got = wdlayer.errors(tmp_path)
    assert got == ["properties.Person.nosuch: Person has no field 'nosuch'",
                   "properties.nosuchfield: no type has a field 'nosuchfield'",
                   "properties.Nope.name: no type 'Nope'",
                   "properties.GeoLink.nowhere: GeoLink has no field 'nowhere' and geo.yaml no role by that name",
                   "properties.name: 'X1' is not a Wikidata property code (P followed by digits)",
                   "none.Person.alsonot: Person has no field 'alsonot'",
                   "none.GeoLink.work: also mapped in properties (to P937)",
                   "classes.Q1: no type 'Nobody'"], got
    # GeoLink.work is a role of rules/geo.yaml, GeoLink.entity a field, Person.country a field of a parent (Thing)


def test_the_schema_loader_does_not_read_the_layer():
    schema.load(root=str(TEMPLATE))
    assert not {"properties", "classes", "none"} & set(schema.SCHEMA)
    assert not [p for p in schema.config_files(TEMPLATE) if p.startswith(layout.WIKIDATA_LAYER + "/")]
    assert not schema.in_config_scope(f"{layout.WIKIDATA_LAYER}/properties.yaml")


def test_the_layer_is_in_no_stamp_of_the_model_or_the_pages(tmp_path):
    from hydra.cli import init as hinit
    from hydra.universe import compose
    root = hinit.create(tmp_path / "a", name="a", prefix="a")                # a new archive carries the layer, as shipped
    assert (root / layout.WIKIDATA_LAYER / "properties.yaml").is_file()
    stamps = (schema.ftm_hash(root), schema.config_hash({r: p.read_bytes() for r, p in schema.config_files(root).items()}))
    for names in (schema.config_files(root), compose.pages_inputs(root)):
        assert layout.DIRECTION in names and not [n for n in names if n.startswith(layout.WIKIDATA_LAYER)]
    _layer(root, 'properties: {name: "P2561"}\n')
    assert (schema.ftm_hash(root), schema.config_hash({r: p.read_bytes() for r, p in schema.config_files(root).items()})) == stamps


def test_no_wikidata_key_inside_ftm_or_the_extensions():
    found = [f"{p.relative_to(TEMPLATE).as_posix()}:{i}" for d in (layout.FTM_DIR, layout.EXTENSIONS_DIR)
             for p in sorted((TEMPLATE / d).rglob("*.yaml"))
             for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if re.match(r"\s*wikidata\s*:", line)]
    assert not found, found


def test_an_archive_without_a_layer_reads_the_shipped_one(tmp_path):
    (tmp_path / ".hydra").mkdir()
    assert wdlayer.path(tmp_path, "properties") == TEMPLATE / layout.WIKIDATA_LAYER / "properties.yaml"
    assert wdprops.table(tmp_path) == wdprops.table()


def test_propgroups_reads_its_codes_through_the_layer(tmp_path):
    from hydra.schema import propgroups
    assert not hasattr(propgroups, "EXTRA_CODES")
    assert propgroups.code_of("email", "Person") == wdprops.code("email", "Person") == "P968"
    assert propgroups.code_of("title", "Person") == "P511" and propgroups.code_of("title", "Contract") == "P1476"
    _layer(tmp_path, 'properties: {email: "P2"}\n')
    assert propgroups.code_of("email", "Person", tmp_path) == "P2"               # the archive's layer reaches the panel
    assert propgroups.code_of("address", "Person") == "P6375" and propgroups.code_of("address", "Company") == "P159"


def test_the_archive_s_own_layer_and_map_lay_on_top(tmp_path):
    _layer(tmp_path, 'properties: {name: "P2561", GeoLink.seat: "P1"}\nnone: [GeoLink.died]\n')
    assert wdprops.code("name", "Person", tmp_path) == "P2561"
    assert wdprops.code("GeoLink.seat", None, tmp_path) == "P1"                # the archive's key wins
    assert wdprops.code("GeoLink.work", None, tmp_path) == "P937"              # the shipped layer stays underneath
    assert wdprops.code("GeoLink.died", None, tmp_path) is None                # ... but for what the archive's none: takes away
    assert wdlayer.load(tmp_path)["none"] == ["GeoLink.died"]
    assert wdprops.code("birthDate", "Person", tmp_path) == "P569"             # the shipped map, read backwards, on top
    f = tmp_path / layout.WIKIDATA
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("common: {P1: name}\n", encoding="utf-8")                    # the archive's own map wins over its layer
    assert wdprops.code("name", "Person", tmp_path) == "P1"
    assert wdprops.code("birthDate", "Person", tmp_path) == "P569"             # the shipped layer under the own map still has it


def test_codes_added_to_the_shipped_layer_reach_an_archive_with_an_older_copy(tmp_path):
    from hydra.cli import init as hinit
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    f = root / layout.WIKIDATA_LAYER / "properties.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace('  email: "P968"\n', ""), encoding="utf-8")   # a copy made before
    assert wdprops.code("email", "Person", root) == "P968"
    assert wdprops.table(root) == wdprops.table()


def test_the_table_is_cached_on_every_file_it_reads(tmp_path):
    root = tmp_path / "a"
    (root / ".hydra").mkdir(parents=True)
    assert wdprops.code("nickname", "Person", root) is None
    _legacy(root, "Person", "nickname", "P1449")                                 # an extension file: not read (format 4)
    assert wdprops.code("nickname", "Person", root) is None
    _layer(root, 'properties: {Person.nickname: "P2"}\n')                        # the own layer appears, over it
    assert wdprops.code("nickname", "Person", root) == "P2"
    _layer(root, 'properties: {Person.nickname: "P33"}\n')                       # and changes
    assert wdprops.code("nickname", "Person", root) == "P33"
    f = root / layout.WIKIDATA
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("properties: {Person: {P4: nickname}}\n", encoding="utf-8")    # the archive's own map, on top of all
    assert wdprops.code("nickname", "Person", root) == "P4"


# ---- codes an archive wrote into extensions/archive.yaml before the layer ----------------------------------------------

def _legacy(root, sname, prop, code, extra=""):
    f = root / wdlayer.LEGACY
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"# my own properties\n{sname}:\n  properties:\n    {prop}:\n      label: Nickname  # shown\n"
                 f"      type: string\n      wikidata: {code}\n{extra}", encoding="utf-8")
    return f


def test_an_old_extension_code_is_found_but_not_read(tmp_path):
    root = tmp_path / "a"
    (root / ".hydra").mkdir(parents=True)
    _legacy(root, "Person", "nickname", "P1449", "Company:\n  properties:\n    motto: {label: Motto, type: string, wikidata: P1451}\n")
    assert wdlayer.legacy(root) == {"Person.nickname": "P1449", "Company.motto": "P1451"}      # what upgrade moves
    assert wdprops.code("nickname", "Person", root) is None and wdprops.code("motto", "Company", root) is None


def test_a_new_code_is_written_into_the_archive_s_layer_keeping_its_comments(tmp_path):
    from hydra.cli import init as hinit
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    f = root / layout.WIKIDATA_LAYER / "properties.yaml"
    before = f.read_text(encoding="utf-8")
    wdlayer.set_codes(root, {"Person.nickname": "P1449", "website": "P856"})
    after = f.read_text(encoding="utf-8")
    assert after.startswith(before.split("properties:")[0])                      # the comments, as they were
    assert after.count('website: "P856"') == 1 and '  Person.nickname: "P1449"\n' in after
    assert wdlayer.load(root)["properties"]["Person.nickname"] == "P1449" and wdlayer.load(root)["none"] == []
    bare = tmp_path / "b"
    (bare / ".hydra").mkdir(parents=True)
    wdlayer.set_codes(bare, {"Person.nickname": "P1449"})                         # no layer of its own: one is made
    own = wdlayer._doc(bare / layout.WIKIDATA_LAYER / "properties.yaml")
    assert own == {"properties": {"Person.nickname": "P1449"}, "none": []}
    assert wdprops.code("nickname", "Person", bare) == "P1449" and wdprops.code("GeoLink.seat", None, bare) == "P159"


def test_upgrade_moves_old_extension_codes_into_the_layer_previewed_first(tmp_path, capsys):
    from hydra.archive import upgrade
    from hydra.archive import vcsread
    from hydra.cli import init as hinit
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    ext = _legacy(root, "Person", "nickname", "P1449", "Company:\n  properties:\n    motto: {label: Motto, type: string, wikidata: P1451}\n")
    text = ext.read_text(encoding="utf-8")
    schema.load(root=root)
    codes = {(p, s): wdprops.code(p, s, root) for s in ("Person", "Company") for p in schema.resolve(s)["props"]}
    assert codes[("nickname", "Person")] is None                                 # not read until it moves
    steps = len(vcsread.log(root, "HEAD", 500))
    assert upgrade.run(root, False) == 0
    said = capsys.readouterr().out
    assert "2 Wikidata code(s) (Person.nickname P1449, Company.motto P1451) move to .hydra/schema/wikidata/properties.yaml" in said
    assert "Nothing changed" in said and ext.read_text(encoding="utf-8") == text
    assert upgrade.run(root, True) == 0
    assert wdlayer.legacy(root) == {} and "wikidata" not in ext.read_text(encoding="utf-8")
    assert ext.read_text(encoding="utf-8") == text.replace("      wikidata: P1449\n", "").replace(", wikidata: P1451", "")
    own = wdlayer._doc(root / layout.WIKIDATA_LAYER / "properties.yaml")["properties"]
    assert own["Person.nickname"] == "P1449" and own["Company.motto"] == "P1451"
    schema.load(root=root)
    assert {(p, s): wdprops.code(p, s, root) for s in ("Person", "Company") for p in schema.resolve(s)["props"]} == {
        **codes, ("nickname", "Person"): "P1449", ("motto", "Company"): "P1451"}
    snaps = vcsread.log(root, "HEAD", 500)                                     # the edits first, then the move
    assert len(snaps) == steps + 2 and [s["subject"] for s in snaps[:2]] == ["Move Wikidata codes to the layer", "Edits before upgrade"]
    assert upgrade.run(root, True) == 0 and "nothing to do" in capsys.readouterr().out


# ---- hydra-ctl check ------------------------------------------------------------------------------------------------------

def test_check_names_a_layer_key_the_model_lacks(tmp_path, capsys):
    from hydra.cli import check as check_cli, init as hinit, main as cli
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    assert not [i for i in check_cli.run(root) if i["code"].startswith("wikidata.")]
    wdlayer.set_codes(root, {"Person.shoeSize": "P1"})
    got = [i for i in check_cli.run(root) if i["code"].startswith("wikidata.")]
    assert got == [{"level": "error", "code": "wikidata.layer", "file": ".hydra/schema/wikidata/properties.yaml",
                    "where": "properties.Person.shoeSize", "message": "Person has no field 'shoeSize'"}]
    capsys.readouterr()
    assert cli(["check", str(root)]) == 1
    out = capsys.readouterr().out
    assert "wikidata.layer" in out and "properties.Person.shoeSize" in out and "Person has no field 'shoeSize'" in out
    _legacy(root, "Person", "nickname", "P1449")
    assert [i["code"] for i in check_cli.run(root) if i["code"] == "wikidata.old-place"] == ["wikidata.old-place"]
