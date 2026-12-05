"""Full-schema-surface coverage gates — run against EVERY loaded schema and
EVERY param.yaml file, never a hand-picked subset.

These exist because of a specific, real failure mode: logic validated by
hand against 2-3 example schemas (Person, Organization, Membership) ships
looking correct, while the other ~35 schemas in schema/ftm/followthemoney/
silently misbehave because nobody ran anything against them. Each test here
re-derives its expectation from the live schema on every run — it is a
check against reality, not a list of remembered facts that can go stale.

Run with: python3 -m pytest -v
"""
import glob
from pathlib import Path

import yaml


from hydra.schema import loader as schema  # noqa: E402

from _paths import HYDRA as ROOT  # noqa: E402
from _paths import DEMO as DEMO_DIR  # noqa: E402
TEMPLATE = ROOT / "src" / "hydra" / "template"
PARAM_FILES = sorted(glob.glob(str(TEMPLATE / ".hydra" / "schema" / "params" / "*.param.yaml")))


def _load():
    schema.load(root=str(TEMPLATE))


def test_every_param_file_field_is_a_real_property():
    """Catches drift: a <Type>.param.yaml listing match/distinct/fold fields
    that no longer exist on the live schema (renamed/removed upstream)."""
    _load()
    drift = []
    for pf in PARAM_FILES:
        doc = yaml.safe_load(open(pf)) or {}
        sname = doc.get("schema") or Path(pf).stem.split(".param")[0]
        assert sname in schema.SCHEMA, f"{pf}: schema {sname!r} does not exist"
        props = schema.resolve(sname)["props"]
        for cat in ("match", "distinct", "fold"):
            for p in doc.get(cat) or []:
                if p not in props:
                    drift.append(f"{sname}.{cat}: {p!r} is not a real property")
    assert not drift, "param.yaml drift:\n" + "\n".join(drift)


def test_every_entity_typed_property_has_a_resolvable_range():
    """A `range` that resolves to zero concrete schemas is a dead end for
    order.py's class graph — this would mean a relationship nobody could
    ever actually fold onto anything."""
    _load()
    all_schemas = sorted(schema.SCHEMA)
    dead_ends = []
    for sname in all_schemas:
        for p, pd in schema.resolve(sname)["props"].items():
            if pd.get("type") != "entity" or not pd.get("range"):
                continue
            concretes = [s for s in all_schemas if schema.is_a(s, pd["range"])
                         and not schema.SCHEMA[s].get("abstract", False)]
            if not concretes:
                dead_ends.append(f"{sname}.{p} ranges over {pd['range']!r}, "
                                  "0 concrete schemas satisfy it")
    assert not dead_ends, "\n".join(dead_ends)


def test_wide_ranges_are_not_all_flagged_abstract():
    """Documents the specific bug this file exists to prevent: `abstract`
    is NOT a reliable signal for "does this range need is-a expansion".
    If this ever starts failing because every wide range got its flag
    fixed upstream, that's good news — relax the assertion, don't delete
    the test; the coverage check above still has to run against the real
    is-a closure regardless of what the flag says."""
    _load()
    all_schemas = sorted(schema.SCHEMA)
    wide, unflagged_wide = {}, []
    for sname in all_schemas:
        for p, pd in schema.resolve(sname)["props"].items():
            if pd.get("type") != "entity" or not pd.get("range"):
                continue
            rng = pd["range"]
            concretes = {s for s in all_schemas if schema.is_a(s, rng)
                         and not schema.SCHEMA[s].get("abstract", False)}
            if len(concretes) > 1:
                wide.setdefault(rng, concretes)
    for rng in wide:
        if not schema.SCHEMA[rng].get("abstract", False):
            unflagged_wide.append(rng)
    # as of this writing: LegalEntity, Document, Asset, Folder, Organization,
    # Vehicle, Contract are all wide (>1 concrete schema) and abstract=False.
    assert unflagged_wide, (
        "expected at least one wide, unflagged range to exist — if this "
        "assertion fails, re-verify order.py never branches on `abstract`"
    )
    assert "LegalEntity" in unflagged_wide, (
        "LegalEntity (51 properties, 5 concrete classes, abstract=False) "
        "is the canary for this whole test file"
    )


def test_every_schema_used_in_demo_corpus_has_param_coverage_or_is_flagged():
    """Every schema actually appearing in demo/collections/*.json either has
    a <Type>.param.yaml or is explicitly accounted for — no silent gap
    between "what we tested" and "what real data uses"."""
    import json
    demo_dir = DEMO_DIR
    used = set()
    for f in sorted(demo_dir.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(d, list):
            used |= {r.get("schema") for r in d}
    have_params = {Path(p).stem.split(".param")[0] for p in PARAM_FILES}
    missing = used - have_params
    assert not missing, f"schemas used in demo/ with no param file: {sorted(missing)}"


# ---- the archive format's spec (format 3 plan, steps 1-2) ----------------------------------------------------------
# `hydra/template/.hydra/schema/archive/` holds one JSON Schema per authored file and `files.yaml`, which names every
# file an archive may hold. These tests walk the template and the demo archives and fail on any file, `hydra.yaml` /
# `wiki.yaml` key or record-level key the spec does not name: a feature cannot land without its spec line.
import fnmatch  # noqa: E402
import re  # noqa: E402

import pytest  # noqa: E402

from hydra.archive import archivespec as spec  # noqa: E402

def archives(demos):
    """The template and a session copy of each demo (the tests never read the owner's `archive-demos/`)."""
    return {"template": TEMPLATE, **{p.name: p for p in sorted(demos.iterdir()) if p.is_dir()}}

# Format 3 has no exceptions: `collections/manifest.json`, `.hydra/wiki.yaml` and `session/` went with
# `hydra-ctl upgrade`, so a file the spec does not name is a failure, whichever archive holds it.
FORMAT_2_EXCEPTIONS: tuple = ()
# Demo archives carry exports of their own beside the archive (not format).
DEMO_ONLY = ("*.mmd",)


def _files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith((".bak", ".part")):
            yield p, p.relative_to(root).as_posix()


def _excepted(rel: str, name: str) -> bool:
    if any(spec._glob(g).match(rel) for g in FORMAT_2_EXCEPTIONS):
        return True
    return name != "template" and any(fnmatch.fnmatch(rel, g) for g in DEMO_ONLY)


def test_every_file_of_the_template_and_the_demos_is_named_by_the_spec(demos):
    unnamed = [f"{name}: {rel}" for name, root in archives(demos).items() for _, rel in _files(root)
               if not _excepted(rel, name) and spec.lookup(rel) is None]
    assert not unnamed, "files the spec (archive/files.yaml) does not name:\n" + "\n".join(unnamed)


def test_every_authored_document_satisfies_its_schema(demos):
    """hydra.yaml and wiki.yaml keys, record envelopes, citations, canon rows, verdicts, universe manifests...: every
    key must be named, every value must have its shape."""
    bad, checked = [], 0
    for name, root in archives(demos).items():
        for p, rel in _files(root):
            entry = None if _excepted(rel, name) else spec.lookup(rel)
            if not entry or not entry.get("schema"):
                continue
            try:
                docs = spec.read(entry, p)
            except (ValueError, yaml.YAMLError) as e:
                bad.append(f"{name}: {rel}: does not parse: {e}")
                continue
            for label, doc in docs:
                checked += 1
                for pr in spec.validate(doc, entry["schema"])[:5]:
                    bad.append(f"{name}: {rel} {label} {spec.where(pr.path)}: {pr.message}")
    assert checked > 1000, "the walk found almost nothing to check"
    assert not bad, f"{len(bad)} problems against the spec:\n" + "\n".join(bad[:40])


def test_the_spec_names_no_schema_that_is_missing_or_unused():
    d = spec.spec_dir()
    used = {f["schema"] for f in spec.catalogue() if f.get("schema")}
    have = {p.name for p in d.glob("*.schema.yaml")}
    assert used <= have, f"files.yaml names schemas that are not there: {sorted(used - have)}"
    refs = {m for p in have for m in re.findall(r"\$ref: ([\w.-]+\.schema\.yaml)", (d / p).read_text(encoding="utf-8"))}
    assert have <= used | refs, f"schemas no file uses: {sorted(have - used - refs)}"


def test_hydra_and_wiki_yaml_name_every_key_the_code_reads():
    """The lists that were kept by hand: MANIFEST_KEYS in lint, the wiki's `Read so far` docstring."""
    assert set(spec.properties("hydra")) == {"name", "prefix", "format", "ftm", "subject", "search", "same_name", "history",
                                              "author", "description", "tasks", "collections", "collection_groups", "defaults_off"}
    assert {"title", "theme", "header_card", "badge_rules", "define", "radial", "map", "landing", "panel"} <= set(spec.properties("wiki"))
    assert len(spec.properties("wiki")) >= 25


def test_a_key_the_spec_does_not_name_is_found():
    got = spec.validate({"name": "x", "colour": "red", "collections": {"a": {"views": {"org": {"focuss": "x"}}, "wiki": {"nope": 1}}}}, "hydra")
    assert {spec.where(p.path) for p in got} >= {"colour", "collections.a.views.org.focuss", "collections.a.wiki.nope"}
    rec = spec.validate({"id": "a", "schema": "Person", "properties": {"name": ["A"]}, "image": "x.png"}, "record")
    assert [p.path for p in rec] == [("image",)]                    # a record does not name its own picture


# `_meta.cites` (api/records.py: the source ids a relationship cites by URL) and `_meta.extra` (schema/props.py
# route_extras: values for properties the type lacks, `{field: {values, wd}}`), in the shapes the code writes
GOOD_META = [
    {"cites": ["src-1", "src-2"]},
    {"extra": {"native label": {"values": ["Testa"], "wd": "P1705"}, "colour": {"values": ["red", "blue"], "wd": None}}},
    {"extra": {"colour": {"values": []}}, "wd": {"owner": "P127"}, "cites": []},
    {"reading": {"notes": "In July 1984 the Navy Federal Credit Union reported a loan."}},   # LC5: an OCR reading
    {"reading": {}, "basis": {"notes": "reported"}},
]
BAD_META = [
    {"cites": "src-1"}, {"cites": [""]}, {"cites": [3]},
    {"extra": {"colour": ["red"]}}, {"extra": {"colour": {"wd": "P1"}}}, {"extra": {"colour": {"values": "red"}}},
    {"extra": {"colour": {"values": ["red"], "wd": "Q5"}}}, {"extra": {"colour": {"values": ["red"], "note": "x"}}},
    {"extra": {"": {"values": ["red"]}}}, {"inferred": {"endDate": "1950"}},
    {"reading": "the sentence"}, {"reading": {"notes": ["the sentence"]}}, {"reading": {"notes": ""}},
    {"reading": {"notes": None}}, {"reading": {"no tes": "x"}},
]
# the Wikidata layer (.hydra/schema/wikidata/): properties.yaml and classes.yaml
GOOD_LAYER = [
    {"properties": {"country": "P17", "GeoLink.seat": "P159", "Person.birthDate": "P569"}, "none": ["GeoLink.entrance"]},
    {"properties": {}, "none": []}, {"classes": {"Q5": "Person", "Q4830453": "Company"}},
]
BAD_LAYER = [
    {}, {"colour": "red"}, {"properties": {"country": "17"}}, {"properties": {"country": "Q17"}},
    {"properties": {"Country": "P17"}}, {"properties": {"Person.Name": "P1"}}, {"properties": {"a.b.c": "P1"}},
    {"none": "entrance"}, {"none": ["GeoLink entrance"]}, {"classes": {"5": "Person"}}, {"classes": {"Q5": "person"}},
]


# .hydra/review/questions.yaml (review/questions.py): what an agent asked the person, and what was said
GOOD_QUESTIONS = [
    {"questions": []},
    {"questions": [{"id": "ask-0123456789ab", "question": "Is 'State of Israel' the client here?", "records": ["p20-t5"],
                    "quote": "on behalf of Israel", "source": "src-1", "page": 20, "options": ["Yes", "No"],
                    "suggestion": "Use a LegalEntity.", "kind": "schema range",
                    "asked_by": {"actor": "agent:claude-code", "task": "tsk-2tm6rpa6hj", "run": "smoke"},
                    "asked": "2026-11-23T13:29:25Z"}]},
    {"questions": [{"id": "ask-0123456789ab", "question": "Q?", "answer": {"text": "the Navy", "by": "person", "at": "x"}},
                   {"id": "ask-0123456789ac", "question": "Q?", "answer": {"choice": "Yes"}},
                   {"id": "ask-0123456789ad", "question": "Q?", "dismissed": {"by": "person"}}]},
]
BAD_QUESTIONS = [
    {"asked": []}, {"questions": {"ask-0123456789ab": {}}}, {"questions": [{"question": "Q?"}]},
    {"questions": [{"id": "q-1", "question": "Q?"}]}, {"questions": [{"id": "ask-0123456789ab", "question": ""}]},
    {"questions": [{"id": "ask-0123456789ab", "question": "Q?", "page": 0}]},
    {"questions": [{"id": "ask-0123456789ab", "question": "Q?", "records": "p20-t5"}]},
    {"questions": [{"id": "ask-0123456789ab", "question": "Q?", "answer": {"by": "person"}}]},
    {"questions": [{"id": "ask-0123456789ab", "question": "Q?", "colour": "red"}]},
    {"questions": [{"id": "ask-0123456789ab", "question": "Q?", "asked_by": {"task": "t"}}]},
]


def test_the_questions_file_has_its_shape():
    entry = spec.lookup(".hydra/review/questions.yaml")
    assert entry and entry["schema"] == "questions.schema.yaml" and entry["kind"] == "authored", entry
    for d in GOOD_QUESTIONS:
        assert not spec.validate(d, "questions"), (d, spec.validate(d, "questions"))
    for d in BAD_QUESTIONS:
        assert spec.validate(d, "questions"), f"the spec accepts {d} as a questions file"
    from hydra.review import questions as Q                       # what the code writes is what the spec takes
    q = Q.make("Is it one entity?", ["a", "b"], "A and B.", "src-1", 3, ["One", "Two"], asked_by={"actor": "agent:x"},
               asked="2026-11-24T10:00:00Z")
    rows = Q.change(Q.add([], q), q["id"], choice="One", text="the same man", at="2026-11-24T10:01:00Z")
    assert not spec.validate({"questions": rows}, "questions")


def test_meta_cites_and_extra_and_the_wikidata_layer_have_their_shapes():
    rec = lambda m: {"id": "a", "schema": "Ownership", "properties": {}, "_meta": m}
    for m in GOOD_META:
        assert not spec.validate(rec(m), "record"), (m, spec.validate(rec(m), "record"))
    for m in BAD_META:
        assert spec.validate(rec(m), "record"), f"the spec accepts _meta {m}"
    for d in GOOD_LAYER:
        assert not spec.validate(d, "wikidata"), (d, spec.validate(d, "wikidata"))
    for d in BAD_LAYER:
        assert spec.validate(d, "wikidata"), f"the spec accepts {d} as a layer file"
    for name in ("properties", "classes"):                     # the shipped layer, by the entry files.yaml gives it
        entry = spec.lookup(f".hydra/schema/wikidata/{name}.yaml")
        assert entry and entry["schema"] == "wikidata.schema.yaml" and entry["parse"] == "yaml", entry


def test_the_validator_agrees_with_jsonschema(demos):
    """The validator is ours (no dependency); where `jsonschema` is installed it must say the same on every document
    of the walk and on a set of known mistakes."""
    js = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    from referencing.jsonschema import DRAFT202012
    d = spec.spec_dir()
    schemas = {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in d.glob("*.schema.yaml")}
    reg = referencing.Registry().with_resources((s["$id"], DRAFT202012.create_resource(s)) for s in schemas.values())
    for s in schemas.values():
        js.Draft202012Validator.check_schema(s)

    def theirs(doc, name):
        return not list(js.Draft202012Validator(schemas[name], registry=reg).iter_errors(doc))

    mistakes = [
        ("hydra.schema.yaml", {"name": "x", "colour": "red"}), ("hydra.schema.yaml", {"format": "two"}),
        ("hydra.schema.yaml", {"format": True}), ("hydra.schema.yaml", {"search": "name"}),
        ("hydra.schema.yaml", {"defaults_off": ["direction"]}), ("hydra.schema.yaml", {"prefix": "Main"}),
        ("hydra.schema.yaml", {"prefix": "session"}), ("hydra.schema.yaml", {"history": "maybe"}),
        ("hydra.schema.yaml", {"collections": {"a": {"views": {"org": {"depth": 0}}}}}),
        ("hydra.schema.yaml", {"collections": {"a": {"views": {"org": [{"focus": "x"}, {"within": "world"}]}}}}),
        ("hydra.schema.yaml", {"collection_groups": {"g": {"title": "T"}}}),
        ("wiki.schema.yaml", {"flags": "oval"}), ("wiki.schema.yaml", {"radial": {"depth": 4}}),
        ("wiki.schema.yaml", {"identifiers": {"x": {"label": "X", "url": "no-id"}}}),
        ("wiki.schema.yaml", {"roles": {"boss": "Boss"}}), ("record.schema.yaml", {"id": "a", "schema": "Person"}),
        ("record.schema.yaml", {"id": "a", "schema": "Person", "properties": {"name": "A"}}),
        ("verdicts.schema.yaml", {"mrg-abc": "confirmed"}), ("verdicts.schema.yaml", {"colour-x": "red"}),
        ("verdicts.schema.yaml", {"mrg-0123456789abcdef": "maybe"}),
        *[("record.schema.yaml", {"id": "a", "schema": "Ownership", "properties": {}, "_meta": m}) for m in BAD_META],
        *[("wikidata.schema.yaml", d) for d in BAD_LAYER],
        *[("questions.schema.yaml", d) for d in BAD_QUESTIONS],
    ]
    fine = [
        ("hydra.schema.yaml", {"name": "x", "history": True, "format": 2, "collections": {"a": {"title": "A", "views": {"org": True, "map": [{"focus": "H-d0-7k2m9q4xbz3t", "depth": 3}]}}}}),
        ("wiki.schema.yaml", {"title": {"text": "T", "sub": "S"}, "flags": "none", "derived_badges": {"max": 6}}),
        ("verdicts.schema.yaml", {"mrg-0123456789abcdef": {"status": "rejected", "basis": "x"}, "cap-a:b": "Name"}),
        ("record.schema.yaml", {"id": "a", "schema": "Person", "properties": {"name": ["A"]}, "_meta": {"approx": {"birthDate": "circa"}}}),
        *[("record.schema.yaml", {"id": "a", "schema": "Ownership", "properties": {}, "_meta": m}) for m in GOOD_META],
        *[("wikidata.schema.yaml", d) for d in GOOD_LAYER],
        *[("questions.schema.yaml", d) for d in GOOD_QUESTIONS],
    ]
    for name, doc in mistakes:
        assert not theirs(doc, name), f"jsonschema accepts {doc} as {name}: the sample is not a mistake"
        assert spec.validate(doc, name), f"we accept {doc} as {name}"
    for name, doc in fine:
        assert theirs(doc, name) and not spec.validate(doc, name), (name, doc, spec.validate(doc, name))
    for name, root in archives(demos).items():
        for p, rel in _files(root):
            entry = None if _excepted(rel, name) else spec.lookup(rel)
            if entry and entry.get("schema"):
                for label, doc in spec.read(entry, p)[:200]:
                    assert theirs(doc, entry["schema"]) == (not spec.validate(doc, entry["schema"])), (name, rel, label)


def test_the_vendored_spec_is_the_published_one():
    """open-hydra-schema/archive/ is where the spec is published (sync.py); a copy that differs has drifted."""
    pub = ROOT.parent / "open-hydra-schema" / "archive"
    if not pub.is_dir():
        pytest.skip("open-hydra-schema is not beside this repository")
    mine = {p.name: p.read_bytes().replace(b"\r\n", b"\n") for p in spec.spec_dir().iterdir() if p.is_file()}
    theirs = {p.name: p.read_bytes().replace(b"\r\n", b"\n") for p in pub.iterdir() if p.suffix == ".yaml"}
    assert mine == theirs, "run open-hydra-schema/sync.py"


def test_the_spec_folder_is_not_read_as_types():
    """`.hydra/schema/archive/` holds JSON Schemas; schema.py must not take their `properties:` for a type."""
    _load()
    assert not {"properties", "$defs", "title", "description"} & set(schema.SCHEMA)
    assert all(not p.startswith(".hydra/schema/archive/") for p in schema.config_files(TEMPLATE))


# ---- what `check` says about files and rule keys the format does not name (format-upgrade plan, S1) ------------------

def test_check_names_a_file_the_spec_does_not(tmp_path):
    from _template import copy_template
    from hydra.checks import lint
    root = copy_template(tmp_path / "a")
    (root / "notes.txt").write_text("mine", encoding="utf-8")
    (root / ".hydra" / "stray.yaml").write_text("a: 1\n", encoding="utf-8")
    (root / ".hydra" / "history" / "objects").mkdir(parents=True, exist_ok=True)
    (root / ".hydra" / "history" / "objects" / "ab").write_text("x", encoding="utf-8")     # inside a folder named whole
    _load()
    got = sorted(i["file"] for i in lint.check(root) if i["code"] == "archive.unknown-file")
    assert got == [".hydra/stray.yaml", "notes.txt"]
    assert all(i["level"] == "warning" for i in lint.check(root) if i["code"] == "archive.unknown-file")


def test_rulekeys_names_each_key_a_loader_does_not_read():
    from hydra.archive import rulekeys
    reads = {"": ("primary", "namespaces"), "namespaces.*": ("label", "url")}
    doc = {"primary": [], "primery": [], "namespaces": {"lei": {"label": "LEI", "lable": "x"}, "imo": None}}
    assert [(w, k) for w, k, _ in rulekeys.unread(doc, reads)] == [("primery", "primery"), ("namespaces.lei.lable", "lable")]
    assert rulekeys.unread({"launchers": [{"id": "a", "colour": 1}]}, {"launchers.*": ("id",)})[0][:2] == ("launchers[0].colour", "colour")
    assert rulekeys.unread(["not", "a", "mapping"], reads) == []
    assert rulekeys.unread(None, reads) == []


def test_check_warns_about_a_rule_key_no_loader_reads(tmp_path):
    from _template import copy_template
    from hydra.checks import lint
    root = copy_template(tmp_path / "a")
    (root / ".hydra/rules/keys.yaml").write_text(
        "primery: [wikidata]\nnamespaces:\n  wikidata: {label: Wikidata, lable: W}\n", encoding="utf-8")
    (root / ".hydra/rules/scope.yaml").write_text("seeds: {collection: [a]}\n", encoding="utf-8")
    _load()
    got = {(i["file"], i["where"]) for i in lint.check(root) if i["code"] == "rules.unknown-key"}
    assert {(".hydra/rules/keys.yaml", "primery"), (".hydra/rules/keys.yaml", "namespaces.wikidata.lable"),
            (".hydra/rules/scope.yaml", "seeds.collection")} <= got
    assert all(i["level"] == "warning" for i in lint.check(root) if i["code"] == "rules.unknown-key")


def test_every_loader_that_names_its_keys_is_checked():
    """A rule file whose loader declares READS is in lint.RULE_KEYS, and every file there is a rule file (or rarity.yaml, the authored layer)."""
    from hydra.archive import layout
    from hydra.checks import lint
    rels = [rel for rel, _ in lint.RULE_KEYS]
    assert len(rels) == len(set(rels)) and all(r.startswith(".hydra/rules/") or r in (layout.RARITY, layout.CLUSTERS) for r in rels)
    assert all(spec.lookup(r) for r in rels)


DRAFT = ROOT.parent / "apollo" / "archives" / "draft"


@pytest.fixture(scope="module")
def draft_copy(tmp_path_factory):
    """A copy of Draft (read once, never written), without the folders the spec names whole."""
    import shutil
    if not (DRAFT / "hydra.yaml").is_file():
        pytest.skip("apollo/archives/draft is not beside this repository")
    dest = tmp_path_factory.mktemp("draft") / "draft"
    shutil.copytree(DRAFT, dest, ignore=shutil.ignore_patterns("history", "cache", "parsed", ".parsed", "files", "*.lock"))
    return dest


def test_every_file_of_a_copy_of_draft_is_named_by_the_spec(draft_copy):
    unnamed = [rel for _, rel in _files(draft_copy) if spec.lookup(rel) is None]
    assert not unnamed, "files the spec does not name, in Draft:\n" + "\n".join(unnamed)
