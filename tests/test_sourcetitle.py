import pytest

from hydra.sources.sourcetitle import clean

LONG = ("Saudi signs Dh4bn deal to build 1km tallest tower | The NationalMenu SearchUserUserUserChevronSearchChevronChevronChevron"
        "Sticky Menu SearchUserUserUserPlay/PausePlay/PauseLinkXFacebookLinkedInShare nativeArrowThe National News Logo")


@pytest.mark.parametrize("raw,want", [
    (LONG, "Saudi signs Dh4bn deal to build 1km tallest tower"),
    ("A study of rivers - BBC News", "A study of rivers"),
    ("Jeddah Tower | Wikipedia", "Jeddah Tower"),
    ("Plain title", "Plain title"),
    ("Menu", ""),
    ("ChevronChevronChevron", ""),
    ("Chevron Right Chevron Right", ""),
    ("", ""),
    ("Long-term care - a review", "Long-term care - a review"),
])
def test_clean(raw, want):
    assert clean(raw) == want


def test_long_is_cut():
    assert len(clean("word " * 100)) <= 140


def test_scrub_leaves_names_alone():
    from hydra.sources.sourcetitle import scrub
    assert scrub("Mohammed bin Salman - Crown Prince") == "Mohammed bin Salman - Crown Prince"
    assert scrub("A | B") == "A | B"
    assert scrub(LONG) == "Saudi signs Dh4bn deal to build 1km tallest tower"
