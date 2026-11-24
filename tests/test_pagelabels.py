"""Citations hold the printed page (`pages`) and the PDF page (`pdfPages`); pagelabels maps one to the other."""
import json

from _paths import HYDRA  # noqa: F401
from hydra.sources import citations, pagelabels
from hydra.archive import layout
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
    (tmp_path / layout.MANIFEST).write_text("name: t\nformat: 3\n", encoding="utf-8")
    f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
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
