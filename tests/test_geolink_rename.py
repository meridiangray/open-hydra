"""`Siting` became `GeoLink`: an older archive's records, schema copy and params read as the new name, `hydra-ctl upgrade`
rewrites them (also in an archive already at format 3), and nothing in the wiki says the old name."""
import json
import re


from hydra.checks import lint
from hydra.records import ingest
from hydra.schema import loader as schema
from hydra.archive import layout
from hydra.cli import main as cli
from hydra.geo import query
from hydra.archive import history
from hydra.wiki import site

from test_geo import P, make

OLD = {"id": "g:s1", "schema": "Siting", "properties": {"entity": ["gp"], "location": ["gv"], "role": ["seat"]}}
RECORDS = [P("gp", "RealEstate", name="Glympton Park"), P("gv", "Place", name="Glympton"), OLD]


def old_archive(tmp_path):
    root = make(tmp_path, RECORDS, name="oldgeo")
    # the copy `make` hands over is built from the records; write the file as an older archive had it, one record per line
    f = root / "collections" / "geo.json"
    f.write_text(json.dumps(RECORDS, indent=1) + "\n", encoding="utf-8")
    return root, f


def test_records_under_the_old_schema_name_load_as_geolink():
    got = ingest.parse_records(json.dumps([OLD, {"entity": {"id": "x", "schema": "Siting"}, "composed": {"role": ["seat"]}}]))
    assert [r["schema"] for r in got] == ["GeoLink", "GeoLink"]
    assert ingest.SCHEMA_RENAMES == {"Siting": "GeoLink"} and ingest.schema_name("Person") == "Person"


def test_an_old_record_builds_into_the_located_rows_and_is_named_by_lint(tmp_path):
    root, _ = old_archive(tmp_path)
    assert cli(["build", str(root)]) == 0 and cli(["universe", str(root), "build"]) == 0
    m = query.load(root)
    row = next(r for r in m.rows.values() if r["schema"] == "RealEstate")
    assert [s["role"] for s in row["geolinks"]] == ["seat"]
    found = [i for i in lint.check(root) if i["code"] == "records.old-schema"]
    assert len(found) == 1 and found[0]["level"] == "info" and "hydra-ctl upgrade" in found[0]["message"]
    assert not any(i["code"] == "records.unknown-schema" for i in lint.check(root))


def test_upgrade_rewrites_the_old_name_in_one_history_step_previewed_first(tmp_path, capsys):
    root, f = old_archive(tmp_path)
    before = f.read_text(encoding="utf-8")
    steps = len(history.log(root)) if history.head(root)[1] else 0
    assert cli(["upgrade", str(root)]) == 0                                     # already format 3: only the name moves
    said = capsys.readouterr().out
    assert "'Siting' -> 'GeoLink'" in said and "Nothing changed" in said and "format 3" in said
    assert f.read_text(encoding="utf-8") == before
    assert cli(["upgrade", str(root), "--confirm"]) == 0
    after = f.read_text(encoding="utf-8")
    assert after == before.replace('"Siting"', '"GeoLink"') and "Siting" not in after       # the file as it was, but for the name
    snaps = history.log(root)
    assert len(snaps) == steps + 1 and snaps[0]["message"] == "Rename old schema names"
    assert [r["schema"] for r in json.loads(after)][-1] == "GeoLink"
    assert not any(i["code"] == "records.old-schema" for i in lint.check(root))
    assert cli(["upgrade", str(root), "--confirm"]) == 0
    assert "nothing to do" in capsys.readouterr().out
    assert layout.FORMAT_VERSION == 3


def test_an_archive_copy_of_the_old_type_and_its_params_read_as_the_new_type(demos):
    root = demos / "mapsaud"                                                    # made before the rename: its own `Siting` type
    assert (root / ".hydra" / "schema" / "params" / "Siting.param.yaml").is_file()
    schema.load(root=root)
    try:
        assert "Siting" not in schema.SCHEMA and schema.SCHEMA["GeoLink"]["label"] == "Geo link"
        assert schema.SCHEMA["GeoLink"]["edge"]["label"] == "is at"
        from hydra.identity import classify
        assert classify.load_overrides(root / ".hydra" / "schema" / "params", "GeoLink")["match"] == ["entity", "location", "role"]
        assert not [i for i in classify.param_issues(root / ".hydra" / "schema" / "params", schema.SCHEMA) if "Siting" in i]
    finally:
        schema.load()


def test_the_wiki_never_says_siting(tmp_path):
    root, _ = old_archive(tmp_path)
    assert cli(["build", str(root)]) == 0 and cli(["universe", str(root), "build"]) == 0
    w = site.Wiki(root)
    html = "".join(w.render_page(site.Links(static=False), b) for b in w.pages)
    assert not re.search(r"siting", html, re.I)


def test_the_type_reads_geo_link_and_the_old_name_is_only_a_rename():
    schema.load()
    s = schema.SCHEMA["GeoLink"]
    assert s["label"] == "Geo link" and s["edge"]["label"] == "is at" and "Siting" not in schema.SCHEMA
    assert s["properties"]["entity"]["revname"] == "geolinks" and s["properties"]["location"]["revname"] == "geolinked"
    assert s["properties"]["location"]["reverse"] == "Linked here"
