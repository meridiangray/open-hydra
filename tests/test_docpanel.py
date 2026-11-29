"""B187: the Documents page's panel: event dates at their precision, page marks, merged tables."""
from hydra.wiki.views import docpanel, eventdates


def test_a_date_is_shown_at_the_precision_it_was_recorded():
    assert [eventdates.shown(d) for d in ("1985-11-21", "1985-11", "1985", "", None, "+1971-03-05", "circa 1900")] == \
        ["21 Nov 1985", "Nov 1985", "1985", "", "", "5 Mar 1971", "circa 1900"]


def test_events_run_oldest_first_then_the_undated_in_the_order_of_the_text():
    ev = [("c", None, 30), ("a", "1985-11-21", 5), ("b", "1985-11", 1), ("d", None, 10), ("e", "1971", 9), ("f", "1985", 2)]
    got = eventdates.chronological(ev, lambda x: x[1], lambda x: x[2])
    assert [x[0] for x in got] == ["e", "f", "b", "a", "d", "c"]


def test_a_place_in_the_document_is_a_compact_mark_with_the_pdf_page_on_hover():
    assert docpanel.at_mark("p. 4 (PDF p. 23)") == "<sup class=pg title='PDF p. 23'>p. 4</sup>"
    assert docpanel.at_mark("PDF p. 4", "span") == "<span class=pg>PDF p. 4</span>"
    assert docpanel.at_mark("") == ""


def test_what_the_entities_say_is_one_table_per_section_with_the_entity_once_per_run():
    row = lambda name, role, frm, at: f"<tr><td>{name}{at}</td><td>{role}</td><td>{frm}</td><td></td></tr>"
    head = "<tr><th>Employee</th><th>Role</th><th>From</th><th>Until</th></tr>"
    sec = lambda *rows: f"<h2>Employees</h2><table class=wikitable>{head}{''.join(rows)}</table>"
    mark = "<sup class=pg title='PDF p. 29'>p. 10</sup>"
    out = docpanel.merged([("<a href='/e/x'>Org X</a>", sec(row("A", "analyst", "1984", mark), row("B", "", "—", ""))),
                           ("<a href='/e/y'>Org Y</a>", sec(row("C", "clerk", "1990-05", "")))])
    assert out.count("<table") == 1 and out.count("<h2 class=gl>Employees</h2>") == 1
    assert out.count("<td class=en><a") == 2 and "<td class=en></td>" in out          # the entity shown at the first row of its run
    assert "<th>Until</th>" not in out and "<th class=pgc>Page</th>" in out           # an empty column is dropped
    assert "<td class=pgc><sup class=pg title='PDF p. 29'>p. 10</sup></td>" in out and "<th>Organization</th>" in out
    assert "<td class=nw>1990-05</td>" in out


def test_a_section_of_a_shape_it_does_not_know_is_refused_so_the_entity_page_shape_stays():
    import pytest
    with pytest.raises(ValueError):
        docpanel.merged([("<a>X</a>", "<h2>Chart</h2><svg></svg>")])
