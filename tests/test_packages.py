"""Packages (hydra/packages.py): manifest, build, install, verify, remove, lock, registry, lookup chain."""
import gzip
import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pytest
import yaml

from hydra.shape import archetypes as A
from hydra.machine import packages as P
from hydra.cli import package as cli
from hydra.universe import backdrop

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" class="lucide"><path d="M1 1"/></svg>'


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "reg"))
    root = tmp_path / "arch"
    (root / ".hydra").mkdir(parents=True)
    return tmp_path, root


def make(tmp, name="example/symbols", version="1.0.0", icon="zzz", extra=None):
    d = tmp / ("src-" + name.replace("/", "-") + version + icon)
    (d / "icons").mkdir(parents=True)
    (d / "icons" / f"{icon}.svg").write_text(SVG, encoding="utf-8")
    (d / "rules").mkdir()
    (d / "rules" / "badges.yaml").write_text("hints:\n- {match: {schema: Vessel}, set: {badge: zzz}}\n", encoding="utf-8")
    (d / "rules" / "archetypes.yaml").write_text(
        "pkgkind: {label: Pkg kind, schema: [Person], signs: [{name: x}]}\n", encoding="utf-8")
    doc = {"name": name, "version": version, "licence": ["ISC"], "attribution": "me",
           "provides": {"symbology": {"icons": "icons/", "badges": "rules/badges.yaml"}, "archetypes": "rules/archetypes.yaml"}}
    doc.update(extra or {})
    (d / P.MANIFEST).write_text(yaml.safe_dump(doc), encoding="utf-8")
    return d


def test_manifest_validation():
    ok = {"name": "a/b", "version": "1", "licence": ["MIT"], "provides": {"themes": ["themes/x.yaml"]}}
    assert P.problems(dict(ok)) == []
    for bad in ({**ok, "extra": 1}, {**ok, "name": "nope"}, {**ok, "version": 1.5}, {**ok, "licence": []},
                {**ok, "provides": {}}, {**ok, "provides": {"themes": ["../x"]}}, {**ok, "provides": {"x": 1}},
                {**ok, "provides": {"geo": [{"layer": "adm0", "file": "g", "bogus": 1}]}},
                {**ok, "files": {"a": "md5:1"}}, {**ok, "depends": ["x"]}):
        assert P.problems(dict(bad)), bad


def test_build_install_verify_remove(env):
    tmp, root = env
    pkg = P.build(make(tmp))
    assert pkg.suffix == ".hydrapkg"
    row = P.install(pkg, "machine", root)
    assert row["path"] == tmp / "cfg" / "packages" / "example" / "symbols" / f"1.0.0-{row['sha256'][:12]}"
    assert P.install(pkg, "machine", root)["path"] == row["path"]         # again: same bytes, nothing overwritten
    assert P.verify(root) == []
    (row["path"] / "icons" / "zzz.svg").write_text("tampered")
    assert any("sha256" in b for b in P.verify(root))
    assert P.remove("example/symbols", "machine", root) == 1           # this archive's lock line only
    assert row["path"].exists() and P.read_lock(root) == []
    assert P.prune([root]) == {"removed": ["example/symbols 1.0.0"], "kept": [], "archives": [str(root)], "skipped": []}
    assert not row["path"].exists()


def test_the_store_is_shared_and_prune_keeps_what_any_known_archive_locks(env):
    tmp, root = env
    other = tmp / "other"
    (other / ".hydra").mkdir(parents=True)
    d = make(tmp)
    row = P.install(d, "machine", root)
    P.install(d, "machine", other)                                # same bytes: no second copy, one more lock line
    assert [r["sha256"] for r in P.read_lock(other)] == [row["sha256"]] and len(P.installed(root)) == 1
    P.remove("example/symbols", "machine", root)
    assert P.read_lock(root) == [] and P.prune([root], dry_run=True)["removed"] == ["example/symbols 1.0.0"]
    assert P.prune([root, other])["removed"] == [] and row["path"].exists()      # other still names it
    (tmp / "cfg").mkdir(exist_ok=True)
    (tmp / "cfg" / "desktop.json").write_text(json.dumps({"recent": [str(other)]}), encoding="utf-8")
    assert P.prune([root])["removed"] == [] and row["path"].exists()      # known through the desktop recents
    P.remove("example/symbols", "machine", other)
    assert P.prune([root])["removed"] == ["example/symbols 1.0.0"] and not row["path"].exists()
    assert not (tmp / "cfg" / "packages" / "example").exists()


def test_remove_without_an_archive_is_refused_and_state_follows_the_lock(env):
    tmp, root = env
    reg = tmp / "registry"
    reg.mkdir()
    P.build(make(tmp), reg / "a.hydrapkg")
    P.write_index(reg)
    assert P.state(None, [str(reg)])[0]["installed"] == []               # nothing open: nothing installed
    with pytest.raises(P.PackageError, match="archive"):
        P.remove("example/symbols", "machine", None)
    P.install("example/symbols", "machine", root, [str(reg)])
    (row,) = P.state(root, [str(reg)])
    assert row["installed"] == ["1.0.0"] and row["current"] and row["stored"] and not row["update"]
    other = tmp / "other"
    (other / ".hydra").mkdir(parents=True)
    (row,) = P.state(other, [str(reg)])
    assert row["installed"] == [] and row["stored"]                       # in the store, not in this archive


def test_vendor_carries_the_package_inside_the_archive(env):
    tmp, root = env
    d = make(tmp, icon="vend")
    row = P.install(d, "machine", root)
    assert P.vendor(root) == ["example/symbols 1.0.0"] and P.vendor(root) == []
    P.remove("example/symbols", "machine", root)
    P.install(d, "machine", root)
    P.prune([])                                                           # nobody is known: the store goes
    assert not row["path"].exists()
    assert [p["name"] for p in P.active(root)] == ["example/symbols"]     # still resolves, from the archive's own copy
    assert (P.dirs(root, "icons")[0] / "vend.svg").is_file()


def test_install_from_folder_and_universe_scope(env):
    tmp, root = env
    row = P.install(make(tmp), "universe", root)
    assert row["path"].is_relative_to(root / "universe" / "backdrop" / "packages")
    with pytest.raises(P.PackageError):
        P.install(make(tmp, "a/b"), "universe", None)


def test_traversal_and_hash_refused(env):
    tmp, root = env
    pkg = P.build(make(tmp))
    good = zipfile.ZipFile(pkg)

    def zipped(change=None, add=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n in good.namelist():
                z.writestr(n, (change or {}).get(n, good.read(n)))
            if add:
                z.writestr(add, "x")
        return buf.getvalue()
    for evil in ("../evil.txt", "/abs.txt", "a/../../b"):
        with pytest.raises(P.PackageError):
            P.read_zip(zipped(add=evil))
    with pytest.raises(P.PackageError, match="sha256"):
        P.read_zip(zipped(change={"icons/zzz.svg": b"changed"}))
    with pytest.raises(P.PackageError, match="not list"):
        P.read_zip(zipped(add="extra.txt"))
    assert not (tmp / "cfg" / "packages").exists()


def test_lock_roundtrip_and_sync(env, monkeypatch):
    tmp, root = env
    reg = tmp / "registry"
    reg.mkdir()
    pkg = P.build(make(tmp))
    (reg / pkg.name).write_bytes(pkg.read_bytes())
    P.write_index(reg)
    row = P.install(reg / pkg.name, "machine", root)
    assert P.read_lock(root) == [{"name": "example/symbols", "version": "1.0.0", "sha256": row["sha256"], "scope": "machine"}]
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp / "cfg2"))             # another machine, the same archive
    assert P.find("example/symbols") == []
    assert P.sync(root, [str(reg)]) == ["example/symbols 1.0.0"]
    assert P.find("example/symbols")[0]["sha256"] == row["sha256"]
    assert P.sync(root, [str(reg)]) == []
    other = P.build(make(tmp, icon="yyy"))                               # a registry holding other bytes: refused
    (reg / pkg.name).write_bytes(other.read_bytes())
    P.write_index(reg)
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp / "cfg3"))
    with pytest.raises(P.PackageError, match="no registry"):
        P.sync(root, [str(reg)])


def test_lookup_chain_order(env):
    tmp, root = env
    cfg_icons = tmp / "cfg" / "icons"                                    # machine config, then a package, then the
    cfg_icons.mkdir(parents=True)                                        # universe backdrop, then the archive's own
    (cfg_icons / "zzz.svg").write_text(SVG.replace("M1 1", "MACHINE"))
    P.install(P.build(make(tmp)), "machine", root)
    from hydra.wiki.look import icons

    def pick():
        icons._cache.clear()
        return icons.svg(root, "zzz")
    assert "M1 1" in pick()                                              # the package beats the machine's file
    ub = root / "universe" / "backdrop" / "icons"
    ub.mkdir(parents=True)
    (ub / "zzz.svg").write_text(SVG.replace("M1 1", "UNIVERSE"))
    assert "UNIVERSE" in pick()                                          # the universe backdrop beats the package
    own = root / ".hydra" / "resources" / "icons"
    own.mkdir(parents=True)
    (own / "zzz.svg").write_text(SVG.replace("M1 1", "OWN"))
    assert "OWN" in pick()
    dirs = backdrop.dirs(root, "icons")
    assert dirs[0] == own and dirs[1] == ub and "packages" in str(dirs[2]) and dirs[3] == cfg_icons
    assert "pkgkind" in A.definitions(root)                              # archetypes join the chain too
    assert [r["match"]["schema"] for r in P.hint_rules(root)] == ["Vessel"]


def test_lock_order_first_wins(env):
    tmp, root = env
    P.install(P.build(make(tmp, "a/one")), "machine", root)
    P.install(P.build(make(tmp, "a/two")), "machine", root)
    assert [p["name"] for p in P.active(root)] == ["a/one", "a/two"]
    P.write_lock(root, list(reversed(P.read_lock(root))))
    assert [p["name"] for p in P.active(root)] == ["a/two", "a/one"]


def test_register_layer_via_package(env):
    tmp, root = env
    d = tmp / "geo-pkg"
    (d / "geo").mkdir(parents=True)
    (d / "geo" / "adm0.json.gz").write_bytes(gzip.compress(json.dumps({"features": []}).encode()))
    (d / P.MANIFEST).write_text(yaml.safe_dump({"name": "t/geo", "version": "1", "licence": ["CC0-1.0"],
        "provides": {"geo": [{"layer": "adm0", "file": "geo/adm0.json.gz", "critical": True}]}}), encoding="utf-8")
    P.install(d, "machine", root)
    assert (tmp / "reg" / "adm0.json.gz").is_file()
    P.remove("t/geo", "machine", root)
    assert P.prune([root])["kept"] == ["t/geo 1"] and (tmp / "reg" / "adm0.json.gz").is_file()   # critical: stays
    doc = yaml.safe_load((d / P.MANIFEST).read_text(encoding="utf-8"))
    doc["provides"]["geo"][0]["critical"] = False
    (d / P.MANIFEST).write_text(yaml.safe_dump(doc), encoding="utf-8")
    P.install(d, "machine", root)
    P.remove("t/geo", "machine", root)
    assert P.prune([root])["removed"] == ["t/geo 1"] and not (tmp / "reg" / "adm0.json.gz").exists()


def test_depends_refused(env):
    tmp, root = env
    with pytest.raises(P.PackageError, match="depends"):
        P.install(make(tmp, extra={"depends": ["x/missing"]}), "machine", root)


def test_cli_and_example_scripts(env):
    tmp, root = env
    spec = importlib.util.spec_from_file_location("build_packages", Path(__file__).parents[1] / "scripts" / "build_packages.py")
    bp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bp)
    out = tmp / "out"
    out.mkdir()
    sym = bp.example_symbols(out)
    fixtures = tmp / "layers"
    fixtures.mkdir()
    from hydra.geo import registerdata
    for s in registerdata.LAYERS.values():
        if s.get("critical"):
            (fixtures / s["file"]).write_bytes(gzip.compress(b'{"features":[]}'))
    geo = bp.standard_geo(out, fixtures)
    doc, _, _ = P.read_zip(geo.read_bytes())
    assert doc["name"] == "hydra/standard-geo" and all(g["critical"] for g in doc["provides"]["geo"])
    assert {g["layer"] for g in doc["provides"]["geo"]} == {"adm0", "admin1", "cities", "places", "transport"}
    assert "CC-BY-4.0" in doc["licence"]
    P.write_index(out)
    msgs = []
    assert cli.main(["install", str(sym)], say=msgs.append) == 0
    assert cli.main(["list"], say=msgs.append) == 0
    assert cli.main(["search", "symbols", "--registry", str(out)], say=msgs.append) == 0
    assert any("example/symbols" in m for m in msgs)
    assert cli.main(["verify"], say=msgs.append) == 0
    with pytest.raises(SystemExit):                                            # remove names an archive
        cli.main(["remove", "example/symbols"], say=msgs.append)
    (root / "hydra.yaml").write_text("name: t", encoding="utf-8")
    assert cli.main(["vendor", "--archive", str(root)], say=msgs.append) == 0
    assert cli.main(["remove", "example/symbols", "--archive", str(root)], say=msgs.append) == 0
    assert cli.main(["prune", "--archive", str(root), "--dry-run"], say=msgs.append) == 0
    assert cli.main(["install", str(tmp / "missing.hydrapkg")], say=msgs.append) == 1


# ---- the Bazaar's manifest fields and generated previews ----------------------------------------------
STORE = {"summary": "One line.", "publisher": "Someone", "tags": ["colour", "dark mode"], "category": "theme", "preview": "art.png"}


def test_store_fields_validate():
    ok = {"name": "a/b", "version": "1", "licence": ["MIT"], "provides": {"themes": ["themes/x.yaml"]}}
    assert P.problems({**ok, **STORE}) == []
    for bad in ({"summary": "two\nlines"}, {"summary": "x" * 141}, {"publisher": 3}, {"tags": "colour"}, {"tags": ["UPPER"]},
                {"tags": ["a"] * 9}, {"category": "shiny"}, {"preview": "art.exe"}, {"preview": "../art.png"}):
        assert P.problems({**ok, **bad}), bad


def test_preview_must_be_in_the_package(env):
    tmp, _ = env
    d = make(tmp, extra={"preview": "art.png"})
    with pytest.raises(P.PackageError, match="art.png"):
        P.build(d)
    (d / "art.png").write_bytes(b"\x89PNG")
    z = P.build(d)
    doc, _text, files = P.read_zip(z.read_bytes())
    assert doc["preview"] == "art.png"
    from hydra.wiki.look import bazaar
    art = bazaar.build_art(doc, files)
    assert art["image"].startswith("data:image/png;base64,")


def test_index_carries_store_fields_and_featured(env):
    tmp, _ = env
    reg = tmp / "registry"
    reg.mkdir()
    P.build(make(tmp, extra={"summary": "Five icons.", "publisher": "Me", "tags": ["icons"], "category": "icons"}), reg / "a.hydrapkg")
    P.write_index(reg, featured=["example/symbols"])
    row = P.index(str(reg))[0]
    assert (row["summary"], row["publisher"], row["tags"], row["category"], row["featured"]) == ("Five icons.", "Me", ["icons"], "icons", True)
    assert row["size"] == (reg / "a.hydrapkg").stat().st_size


def test_category_is_inferred_from_what_a_package_provides():
    from hydra.wiki.look import bazaar
    assert bazaar.category({"provides": ["themes"]}) == "theme"
    assert bazaar.category({"provides": ["geo"]}) == "reference-layers"
    assert bazaar.category({"provides": ["archetypes"]}) == "archetypes"
    assert bazaar.category({"provides": ["symbology", "archetypes"]}) == "symbology"
    assert bazaar.category({"provides": ["geo"], "category": "geographic-context"}) == "geographic-context"


def test_clean_svg_keeps_shapes_and_drops_script():
    from hydra.wiki.look import bazaar
    out = bazaar.clean_svg('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="none" stroke="currentColor" onload="x()">'
                           '<script>alert(1)</script><path d="M1 1" style="fill:url(http://x)"/><image href="http://x"/></svg>')
    assert "<path" in out and "script" not in out and "onload" not in out and "style" not in out and "image" not in out
    assert bazaar.clean_svg("not xml") == ""


def test_theme_art_resolves_variables_and_modes():
    from hydra.wiki.look import bazaar
    a = bazaar.theme_art("label: Mine\nbase: dune\nlight: {bg: '#fff', link: '#123456'}\n", "mine")
    assert a["label"] == "Mine" and a["light"]["bg"] == "#fff" and a["light"]["link"] == "#123456"
    assert a["dark"] and a["dark"]["bg"] != "#fff"                                # dune brings its dark mode
    assert not any("var(" in v for v in a["light"].values())
    assert bazaar.theme_art("label: Plain\nbase: light\n", "plain")["dark"] is None   # the classic themes have none


def test_art_for_each_kind_of_package(env):
    from hydra.wiki.look import bazaar
    tmp, _ = env
    d = make(tmp)
    doc, _t, files = P.read_zip(P.build(d).read_bytes())
    art = bazaar.build_art(doc, files)
    assert [i["name"] for i in art["icons"]] == ["zzz"] and art["icons"][0]["svg"].startswith("<svg")
    assert art["rules"] == [{"on": "Vessel", "badge": "zzz"}]
    assert art["archetypes"][0]["id"] == "pkgkind" and art["archetypes"][0]["label"] == "Pkg kind"
    assert [f[0] for f in art["files"]][0] == "icons/zzz.svg"
    ring = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
    geo = gzip.compress(json.dumps({"features": [{"geometry": {"type": "Polygon", "coordinates": [ring]}},
                                                  {"geometry": {"type": "Point", "coordinates": [1, 1]}}]}).encode())
    g = bazaar.build_art({"provides": {"geo": [{"layer": "adm0", "file": "geo/a.json.gz", "critical": True}]}}, {"geo/a.json.gz": geo})
    assert g["outline"].startswith("M") and g["outline"].endswith("Z") and g["geo"][0]["critical"] is True


def test_changes_compare_with_this_archive(env):
    from hydra.wiki.look import bazaar
    tmp, root = env
    d = make(tmp, icon="crown")                       # hydra ships a crown icon, but not this drawing
    doc, _t, files = P.read_zip(P.build(d).read_bytes())
    art = bazaar.build_art(doc, files)
    ch = {(c["k"], c["what"]): c["items"] for c in bazaar.changes(root, art)}
    assert ("replaces", "icons") in ch and ch[("replaces", "icons")] == ["crown"]
    assert ch[("adds", "archetypes")] == ["Pkg kind"]
    assert ("adds", "badge rules") in ch


def test_art_is_cached_on_disk(env):
    from hydra.wiki.look import bazaar
    tmp, _ = env
    z = P.build(make(tmp), tmp / "p.hydrapkg")
    row = {"url": str(z), "sha256": "ab" * 32}
    bazaar._mem.clear()
    first = bazaar.art(row)
    assert first["icons"] and list((tmp / "cfg" / "cache" / "bazaar").glob("*.json"))
    z.unlink()                                        # the second read needs no package
    bazaar._mem.clear()
    assert bazaar.art(row) == first


def test_builtin_registry_is_first_and_never_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path))
    assert P.registries() == [P.BUILTIN]
    P.set_registries([P.BUILTIN, str(tmp_path / "other")])
    assert P.configured() == [str(tmp_path / "other")]
    assert P.registries()[0] == P.BUILTIN
    names = {r["name"] for r in P.index(P.BUILTIN)}
    assert {"hydra/theme-dune", "hydra/archetypes", "hydra/icons-lucide", "hydra/context-kurdistan", "example/symbols"} <= names


def test_card_block_validates():
    ok = {"name": "a/b", "version": "1", "licence": ["MIT"], "provides": {"themes": ["themes/x.yaml"]}}
    assert P.problems({**ok, "card": {"cover": "c.png", "accent": "#336699", "tagline": "Short."}}) == []
    for bad in ({"cover": "c.exe"}, {"cover": "../c.png"}, {"accent": "red"}, {"tagline": "a\nb"}, {"tagline": "x" * 81},
                {"colour": "#fff"}, "text"):
        assert P.problems({**ok, "card": bad}), bad


def test_card_cover_must_be_in_the_package_and_replaces_art(env):
    tmp, _ = env
    d = make(tmp, extra={"card": {"cover": "c.png", "accent": "#336699", "tagline": "Five icons."}})
    with pytest.raises(P.PackageError, match="c.png"):
        P.build(d)
    (d / "c.png").write_bytes(b"\x89PNG")
    doc, _text, files = P.read_zip(P.build(d).read_bytes())
    assert doc["files"]["c.png"].startswith("sha256:")
    from hydra.wiki.look import bazaar
    art = bazaar.build_art(doc, files)
    assert art["card"]["cover"].startswith("data:image/png;base64,") and art["card"]["accent"] == "#336699"
    assert art["card"]["tagline"] == "Five icons."
