"""The mini rail is one component (owner 2026-11-20, BG2): minirail.js places it, minirail.css alone styles it, act.js
says what it carries. The page's stylesheet never styles the rail, and the rail's never styles the page."""
import re

from hydra.wiki import export
from hydra.wiki.look import assets

from test_wiki import dynasty


def _rules(css: str):
    """(selector list, at-rule context) for every style rule, comments dropped; @keyframes bodies skipped."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, stack, i, sel = [], [], 0, ""
    for tok in re.split(r"([{}])", css):
        if tok == "{":
            s = sel.strip()
            stack.append(s)
            if not s.startswith("@") and not any(x.startswith("@keyframes") for x in stack[:-1]):
                out.append((s, [x for x in stack[:-1] if x.startswith("@")]))
            sel = ""
        elif tok == "}":
            if stack:
                stack.pop()
            sel = ""
        else:
            sel = tok.split(";")[-1] if stack and not stack[-1].startswith("@") else tok
    return out


def test_wiki_css_holds_no_rail_rule():
    css = assets.text("wiki.css")
    for bad in ("#hydra-act", ".act-", "data-minirail", "hydra-toprail", "window-rail", ".sg-chat", ".ch-win", ".ch-btn"):
        assert bad not in css, f"{bad} is styled in wiki.css: the rail's rules live in minirail.css"


def test_every_minirail_rule_is_under_the_component():
    rules = _rules(assets.text("minirail.css"))
    assert len(rules) > 60
    for sel, _ in rules:
        for one in sel.split(","):
            one = one.strip()
            assert re.match(r"(#hydra-act(-layer)?|\.sg-chat)\b", one), f"minirail.css styles outside the rail: {one!r}"


def test_every_page_links_the_rail_before_what_it_carries(tmp_path):
    root = dynasty(tmp_path)
    out, _ = export.site(root, tmp_path / "out")
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "<link rel=stylesheet href='a/minirail.css'>" in page
    assert page.index("<script src='a/minirail.js'>") < page.index("<script src='a/act.js'>")
    assert (out / "a" / "minirail.css").is_file() and (out / "a" / "minirail.js").is_file()


def test_the_rail_has_two_variants_and_no_bar():
    js = assets.text("minirail.js")
    assert "'embedded'" in js and "'bar'" not in js and "'top'" not in js
    assert "#hydra-act.embedded" in assets.text("minirail.css")       # the window bar's side: hydra-desktop's tests


def test_suggestion_lists_stay_hidden_when_hidden():
    """A tab's list is shown by the `hidden` attribute; no rule in the window layer may out-rank it with a display."""
    css = assets.text("minirail.css")
    assert ".sg-win .sg-list[hidden]" in css and ".sg-win .sg-added[hidden]" in css
    assert css.index(".sg-win .sg-list[hidden]") > css.index(".sg-win .sg-list{display:flex")


def test_pill_items_are_defined_once_and_kept_as_one_list():
    """B69: the pill's items live in act.js's ITEMS; the person's order is one machine pref; Settings reads, never repeats, them."""
    from hydra.wiki.pages import uiprefs
    act, mini, setjs = assets.text("act.js"), assets.text("minirail.js"), assets.text("minirailset.js")
    assert uiprefs.scope("hydra-minirail-items") == "machine"
    assert "TABS3" not in act and "const ITEMS = [" in act and "ITEM_MAX = 5" in act
    for item in ("transform", "enrich", "find", "rename"):
        assert f"id: '{item}'" in act
    assert "id: 'chat'" not in act and "hydra-minirail-items" in mini             # Chat is the anchor, not an item; the self-heal knows the key
    assert "HydraAct" in setjs and "Transform" not in setjs                       # Settings asks act.js what the items are
    assert ".mr-panel" in assets.text("minirail.css") and "mr-dots" not in act    # the items past the fifth sit in the › More panel, one list
