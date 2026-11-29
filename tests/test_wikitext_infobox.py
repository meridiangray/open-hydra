"""webtext.wiki_text: a Wikipedia article's kept text has no raw infobox parameters, no template leftovers and no empty brackets."""
from hydra.api import webtext

RAW = """{{Infobox royalty
| name = Al Waleed
| image = Al Waleed bin Talal 2015.jpg
| caption = Al Waleed in 2015
| birth_place = [[Jeddah]], Saudi Arabia
| reign_type1 = Alma mater
| reign1 = {{plainlist|
* [[Menlo College]]
* [[Syracuse University]]
}}
| occupation = Chairman and CEO of [[Kingdom Holding Company]]
| reign_type = Years active
| reign = 1979–present
| spouses = {{plainlist|
* [[Dorrah]] {{small|(m. 1979; div. 1983)}}
* Ameera<br>Another
}}
| issue = {{hlist|Princess Reem|Prince Khalid}}
| father = [[Talal bin Abdulaziz Al Saud|Talal]]
}}
'''Prince Al Waleed''' ({{IPAc-en|ɑː|l|w|ə|ˈ|l|iː|d}}; born 7 March 1955) is a billionaire.<ref>x</ref> Note () here.

== Early life ==
He studied.
"""


def _text():
    return webtext.wiki_text(RAW)[0]


def test_no_raw_parameter_names_or_template_leftovers():
    t = _text()
    for raw in ("image:", "caption:", "reign_type", "reign1", "{{", "}}", "plainlist", "|"):
        assert raw not in t
    assert "Image" not in t and "Caption" not in t


def test_infobox_labels_are_the_articles_own_and_items_stay_apart():
    t = _text()
    assert "Alma mater: Menlo College; Syracuse University" in t
    assert "Years active: 1979–present" in t
    assert "Issue: Princess Reem; Prince Khalid" in t
    assert "Dorrah (m. 1979; div. 1983); Ameera; Another" in t


def test_infobox_block_is_set_apart_from_the_article():
    head, _, body = _text().partition("\n\n")
    assert head.startswith("Infobox\n") and "Birth place: Jeddah, Saudi Arabia" in head
    assert body.startswith("Prince Al Waleed")


def test_brackets_left_by_removed_pronunciation_are_tidied():
    t = _text()
    assert "(born 7 March 1955)" in t and "(;" not in t and "()" not in t


OLD = """image: Al Waleed bin Talal 2015.jpg
caption: Al Waleed in 2015
birth_place: Jeddah, Saudi Arabia
reign_type1: Alma mater
reign1: Menlo CollegeSyracuse University
reign_type: Years active
reign: 1979–present
spouses: {{plainlist|
father: Talal bin Abdulaziz Al Saud

Prince Al Waleed (; born 7 March 1955) is a billionaire.
"""


def test_an_old_kept_text_gets_the_clean_block_and_keeps_its_article_words():
    got = webtext.reclean_wiki(OLD)
    head, _, body = got.partition("\n\n")
    assert head.splitlines() == ["Infobox", "Birth place: Jeddah, Saudi Arabia", "Alma mater: Menlo CollegeSyracuse University",
                                 "Years active: 1979–present", "Father: Talal bin Abdulaziz Al Saud"]
    assert body == "Prince Al Waleed (born 7 March 1955) is a billionaire.\n"
    rows = [("Alma mater", "Menlo College; Syracuse University")]
    assert "Alma mater: Menlo College; Syracuse University" in webtext.reclean_wiki(OLD, rows)


def test_a_text_without_the_old_block_is_left_alone():
    plain = "Prince Al Waleed (; born 1955) is a billionaire.\n\nHe studied.\n"
    assert webtext.reclean_wiki(plain) == plain
    assert webtext.reclean_wiki(webtext.wiki_text(RAW)[0]) == webtext.wiki_text(RAW)[0]
