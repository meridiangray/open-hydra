"""Citations hold the printed page (`pages`) and the PDF page (`pdfPages`); pagelabels maps one to the other."""
import json

from _paths import HYDRA  # noqa: F401
from hydra.sources import citations, pagelabels
from hydra.archive import layout, recordindex
from hydra.cli import citepages


def _pages():
    t = {}
    for p in range(1, 9):                                    # PDF pages 3..6 print 1..4; 7.. restart as I-1
        foot = {3: "1", 4: "2", 5: "x ?", 6: "4", 7: "I-1", 8: "I - 2"}.get(p, "")
        t[p] = f"MORI DocID\nbody {p}\n{foot}\n~~~"
    return t


def test_labels_are_confirmed_by_a_neighbour_and_gaps_between_are_filled():
    lab = pagelabels.labels_of_pages(_pages())
    assert lab == {3: "1", 4: "2", 5: "3", 6: "4", 7: "I-1", 8: "I-2"}
    assert 1 not in lab and 2 not in lab                     # nothing printed: nothing guessed


def test_a_lone_number_with_no_neighbour_is_not_a_label():
    t = {p: "body\n" for p in range(1, 8)}
    t[4] = "body\n17"
    assert pagelabels.labels_of_pages(t) == {}


def test_printed_and_pdf_conversion():
    lab = pagelabels.labels_of_pages(_pages())
    assert pagelabels.printed_for("3", lab) == "1" and pagelabels.printed_for("3-4", lab) == "1-2"
    assert pagelabels.printed_for("6-7", lab) == "4, I-1" and pagelabels.printed_for("2", lab) is None
    assert pagelabels.pdf_for("I-1", lab) == "7" and pagelabels.pdf_for("1-2", lab) == "3-4"
    assert pagelabels.pdf_for("9", lab) is None
    lab[9] = "1"                                             # "1" on two pages: which one is not known
    assert pagelabels.pdf_for("1", lab) is None


def test_where_shows_both_pages():
    assert citations.where({"pages": "1", "pdfPages": "20", "locator": "box 2"}) == "p. 1 (PDF p. 20) · box 2"
    assert citations.where({"pdfPages": "20-21"}) == "PDF pp. 20–21"
    assert citations.where({"pages": "I-16", "pdfPages": "126"}) == "I-16 (PDF p. 126)"
    assert citations.where({"pages": "14"}) == "p. 14"


def _archive(tmp_path, rows):
    f = tmp_path / citations.PATH
    f.parent.mkdir(parents=True)
    (tmp_path / layout.MANIFEST).write_text(f"name: t\nformat: {layout.FORMAT_VERSION}\n", encoding="utf-8")
    f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    recordindex.rebuild(tmp_path)
    return tmp_path


def test_citepages_previews_then_moves_pdf_pages(tmp_path, capsys):
    rows = [{"record": "a:1", "source": "a:doc-x", "pages": "20", "quote": "q1"},
            {"record": "a:2", "source": "a:doc-x", "pages": "I-16", "quote": "q2"},
            {"record": "a:3", "source": "a:doc-x", "pages": "5", "pdfPages": "30"},
            {"record": "a:4", "source": "a:doc-y", "pages": "7"}]
    root = _archive(tmp_path, rows)
    before = (root / citations.PATH).read_text()
    p = citepages.plan(root, "doc-x")
    assert p["counts"]["move"] == 1 and p["counts"]["printed_already"] == 1 and p["counts"]["already"] == 1
    assert p["rows"] == [{"record": "a:1", "source": "a:doc-x", "pdfPages": "20", "quote": "q1"}]
    assert (root / citations.PATH).read_text() == before
    citepages.main([str(root), "a:doc-x"])
    assert "preview only" in capsys.readouterr().out and (root / citations.PATH).read_text() == before
    citepages.main([str(root), "a:doc-x", "--confirm"])
    got = {k[0]: v for k, v in citations.load(root).items()}
    assert got["a:1"]["pdfPages"] == "20" and got["a:1"]["pages"] == ""
    assert got["a:2"]["pages"] == "I-16" and got["a:4"]["pages"] == "7"


def test_labels_tab_row_keeps_every_tab():
    """B91: Organization vanished from the tab row whenever the page opened on an event or a document; every tab stays. CZ641: a
    tab the entry cannot have is dimmed but still works: a click or its number key moves to the next entry that has it; the page
    opens on an entry the richer tabs apply to."""
    from hydra.wiki.look import assets
    js = assets.script("labelling.js")
    assert "const TABS = ALL_TABS;" in js and "ALL_TABS.filter" not in js
    assert "b.disabled = true" not in js and "if (tabOff(k)) b.classList.add('off');" in js
    assert js.count("if (tabOff(k)) { const nb = nextWith(k); if (nb) focus(nb); }") == 2 and "function nextWith(k)" in js
    assert "if (tabOff(TAB) && cards.geo) TAB = 'geo';" in js and "applies(b, TAB) && rich(b)" in js


def test_labels_tags_tab_dims_when_no_tag_fits_the_kind():
    """B103: an Event or a Position opened Tags with "No tags in this archive." while the archive has tags; the tab dims for a kind no tag applies to."""
    from hydra.wiki.look import assets
    js = assets.script("labelling.js")
    assert "if (k === 'tag') { const t = D.tagsFor && D.tagsFor[N[FOCUS].s]; return !!t && !t.length; }" in js


def test_labels_selected_card_full_width_cells_take_their_own_line():
    """B103: the Selected card's infobox grid put the rarity row's single cell in the label column and shifted every row after it."""
    from hydra.wiki.look import assets
    css = assets.script("wiki.css")
    assert ".vs-sel .lb-info .infobox td[colspan]{grid-column:1 / -1}" in css


def test_labels_post_tab_only_for_kinds_that_can_hold_a_post():
    """B103: Post dims for every kind but a Person (the server's `can` lists it, the tab row and the first-entry pick use it)."""
    from hydra.wiki.look import assets
    js = assets.script("labelling.js")
    assert "['org', 'own', 'evt', 'fam', 'post'].includes(k)" in js and "['org', 'own', 'evt', 'fam', 'post'].includes(tab)" in js
    src = open("src/hydra/wiki/labels/labelling.py", encoding="utf-8").read()
    assert '("post", schema.is_a(sc, "Person"))' in src


def test_labels_post_rail_stays_in_place_awaiting_a_pick():
    """B165 (owner 2026-11-27): Post's rail (Position, Years, Where, Add) is always drawn, idle until a position is picked;
    the tab shows it with nothing in hand, Esc empties it before the entry is put down."""
    from hydra.wiki.look import assets
    js, css = assets.script("labelling.js"), assets.script("wiki.css")
    assert "rail.classList.toggle('idle', !on)" in js and "(FOCUS || TAB === 'post' || TAB === 'org')" in js
    assert "cards.post?.unselect?.()" in js
    assert ".lt-post{display:grid;grid-template-columns:minmax(0,1fr) 17rem" in css and ".lt-prail.idle" in css
