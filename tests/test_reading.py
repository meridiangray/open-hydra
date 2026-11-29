"""LC5 (hydra-docs plans/lag-check.md §4): `_meta.reading`, an OCR-corrected reading of a quote kept beside it. The
quote stays as the text layer reads it and is still checked word for word; a reading may fix only OCR damage; save and
amend keep it; the entity page shows it with the OCR form on hover."""
import json
import re

import pytest

from hydra.api import Ctx, records, registry
from hydra.archive import layout
from hydra.archive.history import store as history
from hydra.build import run as hbuild
from hydra.cli import init as hinit
from hydra.records import reading
from hydra.schema import loader as schema
from hydra.universe import build
from hydra.wiki import site
from hydra.wiki.links import Links

OCR = "In July 1984, a letter of indebtedness from the Navy ~ederal Credit Union reported a loan to Pollard."
READ = "In July 1984, a letter of indebtedness from the Navy Federal Credit Union reported a loan to Pollard."
TEXT = OCR + " He was hired in 1979."


# ---- the test of a reading -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("ocr,new", [
    ("the Navy ~ederal Credit Union", "the Navy Federal Credit Union"),          # a lost letter
    ("Ch} Aubrey E. Robinson", "Chief Aubrey E. Robinson"),                       # up to three
    ("he rnet the Israeli attache", "he met the Israeli attache"),               # rn/m
    ("the Naval lnvestigative Service in 1985", "the Naval Investigative Service in 1985"),   # l/I
    ("Wi11iam paid $5,000 in 1984", "William paid $5,000 in 1984"),             # 1/l, the digits that are digits kept
    ("the c0mpany's Oslo office", "the company's Oslo office"),                 # 0/o
    ("Georqe Smith", "George Smith"),                                           # q/g
    ("the infor- mation he passed", "the information he passed"),               # a word broken at a line
    ("the infor-\nmation he passed", "the infor-mation he passed"),
    ("he  met  them  ofthe  ship", "he met them of the ship"),                  # spacing
    ("the ﬁrst ofﬁcer", "the first officer"),                         # ligatures
    ("he said “no” and left — it’s done", "he said \"no\" and left - it's done"),   # typography
])
def test_a_reading_that_fixes_only_ocr_damage_is_accepted(ocr, new):
    assert reading.problem(ocr, new) is None and reading.reading_ok(ocr, new)


@pytest.mark.parametrize("ocr,new,said", [
    ("he met the Israeli attache", "he met an Israeli attache", "changes 'the' to 'an'"),   # another word
    ("he met the Israeli attache", "he met the Israeli diplomat", "changes 'attache' to 'diplomat'"),
    ("Pollard met Sella in 1984.", "Pollard met Sella in 1985.", "changes '1984.' to '1985.'"),   # a date
    ("the Navy ~ederal Credit Union", "the Navy Federal Credit Union Inc.", "adds 'Inc.'"),
    ("In 19~5 he left", "In 1985 he left", "changes"),                         # a ~ stands for letters, not digits
    ("he met the attache", "He met the attache", "changes 'he' to 'He'"),       # case
    ("he met the attache.", "he met the attache", "changes 'attache.' to 'attache'"),   # punctuation
    ("Pollard was paid by Israel.", "Israel paid Pollard.", ""),                # a paraphrase
])
def test_a_reading_that_rewords_is_refused_with_its_reason(ocr, new, said):
    why = reading.problem(ocr, new)
    assert why and said in why and "only where OCR damages it" in why, why


def test_no_reading_without_a_change_and_a_name_reading_may_drop_header_words():
    assert "same as the text" in reading.problem("he met them", "he  met them")
    assert "is empty" in reading.problem("he met them", " ")
    assert reading.reading_ok("MORI DocID Yagur", "Yagur", kind="name")
    assert not reading.reading_ok("MORI DocID Yagur", "Yagur")                  # a quote keeps its words
    assert not reading.reading_ok("Ch~ Robinson", "Ch~ Robinson", kind="name")


# ---- check, save and amend -------------------------------------------------------------------------------------------

def _union(**meta):
    rec = {"id": "nfcu", "schema": "Organization", "properties": {"name": ["Navy Federal Credit Union"],
                                                                  "weakAlias": ["Navy ~ederal Credit Union"],
                                                                  "notes": [OCR]}}
    return {**rec, **({"_meta": meta} if meta else {})}


def collection(root):
    return json.loads((root / layout.COLLECTIONS_DIR / "loans.json").read_text(encoding="utf-8"))


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "case", name="case", prefix="c")
    schema.load(root=root)
    out = records.ingest(root, [_union(reading={"notes": READ})], {"text": TEXT, "title": "Loans"}, "loans",
                         rebuild=False)
    assert out["saved"], out
    history.snapshot(root, "start", force=True)
    return root


def test_save_keeps_the_reading_beside_the_quote(arch):
    (rec,) = collection(arch)
    assert rec["properties"]["notes"] == [OCR] and rec["_meta"]["reading"] == {"notes": READ}


def test_the_check_refuses_a_paraphrase_and_still_reads_the_raw_quote(arch):
    ctx = Ctx(arch, actor="agent:test")
    ok = registry.get("check_records")(ctx, {"records": [_union(reading={"notes": READ})], "source": {"text": TEXT},
                                             "collection": "loans"})
    assert ok["ok"] and ok["records"][0]["_meta"]["reading"] == {"notes": READ}
    bad = registry.get("check_records")(ctx, {"records": [_union(reading={"notes": READ.replace("a loan", "the loan")})],
                                              "source": {"text": TEXT}, "collection": "loans"})
    assert not bad["ok"] and bad["errors"] == [
        "nfcu._meta.reading.notes: the reading changes 'a' to 'the'; a reading may differ from the text only where OCR "
        f"damages it ({reading.CONFUSABLES}), so it never rewords the quote"]
    fixed = _union(reading={"notes": READ})                       # the reading given as the quote: not in the source
    fixed["properties"]["notes"] = [READ]
    out = records.check_records(arch, [fixed], "loans", source={"text": TEXT})
    assert [e for e in out["errors"] if e.startswith("nfcu.notes:") and "word for word" in e]
    assert [e for e in out["errors"] if "same as the text" in e]


@pytest.mark.parametrize("meta,why", [
    ({"reading": {"name": "Navy Federal Credit Union"}}, "a reading is kept for notes only"),
    ({"reading": "the sentence"}, "give a map of property to its reading"),
])
def test_a_reading_has_its_shape(arch, meta, why):
    out = records.check_records(arch, [_union(**meta)], "loans", source={"text": TEXT})
    assert not out["ok"] and any(why in e for e in out["errors"]), out["errors"]


def test_amend_keeps_the_reading_and_null_removes_it(arch):
    op, ctx = registry.get("amend_records"), Ctx(arch, actor="agent:test", confirm=True)
    op(ctx, {"collection": "loans", "records": [_union()]})                    # the quote given again: its reading stays
    assert collection(arch)[0]["_meta"]["reading"] == {"notes": READ}
    pre = records.amend_records(arch, "loans", [_union(reading={"notes": None})], confirm=False)
    assert pre["diff"]["nfcu"] == {"_meta.reading.notes": {"now": READ, "new": None}}
    op(ctx, {"collection": "loans", "records": [_union(reading={"notes": None})]})
    assert "_meta" not in collection(arch)[0]
    pre = records.amend_records(arch, "loans", [_union(reading={"notes": READ})], confirm=False)
    assert pre["diff"]["nfcu"] == {"_meta.reading.notes": {"now": None, "new": READ}} and "errors" not in pre
    op(ctx, {"collection": "loans", "records": [_union(reading={"notes": READ})]})
    assert collection(arch)[0]["_meta"]["reading"] == {"notes": READ}
    bad = records.amend_records(arch, "loans", [_union(reading={"notes": "A loan was reported."})], confirm=False)
    assert bad["saved"] is False and bad["errors"][0].startswith("nfcu._meta.reading.notes: the reading")


def test_a_quote_given_again_changed_drops_its_old_reading(arch):
    rec = _union()
    rec["properties"]["notes"] = ["He was hired in 1979."]
    out = records.amend_records(arch, "loans", [rec], confirm=True)
    assert out["saved"] and "reading" not in (collection(arch)[0].get("_meta") or {})


# ---- the page ---------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def wiki(tmp_path_factory):
    root = hinit.create(tmp_path_factory.mktemp("rd") / "a", name="rd", prefix="rd")
    union = _union(reading={"notes": READ})
    union["properties"].update(sources=["doc"], country=["us"])          # a value with a footnote: References
    rows = [union, {"id": "hand", "schema": "Person", "properties": {"name": ["Jonathan Pollard"], "sources": ["doc"],
                                                                     "nationality": ["us"],
                                                                     "notes": ["He was hired in 1979."]},
                    "_meta": {"reading": {"notes": "He was hired by the Navy in 1979."}}}]   # a hand edit: not shown
    (root / layout.SOURCE_ENTRIES).mkdir(parents=True, exist_ok=True)
    (root / layout.SOURCE_ENTRIES / "doc.json").write_text(json.dumps([{"id": "doc", "schema": "Document", "properties": {
        "title": ["Damage assessment"], "bodyText": [TEXT]}}]), encoding="utf-8")
    (root / layout.COLLECTIONS_DIR / "loans.json").write_text(json.dumps(rows), encoding="utf-8")
    hbuild.build_archive(root)
    build.build(root)
    return site.Wiki(root)


def render(w, title):
    body = next(b for b, p in w.pages.items() if p["title"] == title)
    return w.render_page(Links(static=False), body)


def test_the_page_shows_the_reading_with_the_ocr_form_on_hover(wiki):
    wiki.conf["panel"] = [{"label": "As recorded", "sections": ["recorded"]}]   # B186: off unless wiki.yaml names it
    html = render(wiki, "Navy Federal Credit Union")
    del wiki.conf["panel"]
    hover = f"class=rd title='{OCR}'"
    assert f"<q {hover}>{READ}</q>" in html                                    # References, Notes
    assert f"<dd {hover}>{READ}</dd>" in html                                   # As recorded
    assert f"<q>{OCR}</q>" not in html and f"<dd>{OCR}</dd>" not in html


def test_a_reading_the_save_never_checked_is_not_shown(wiki):
    html = render(wiki, "Jonathan Pollard")
    assert "<q>He was hired in 1979.</q>" in html and "class=rd" not in html and "by the Navy" not in html
