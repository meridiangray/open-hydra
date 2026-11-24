"""One group name per source family on the Sources page (hydra.sources.provenance.family)."""
import pytest

from hydra.sources import provenance


@pytest.mark.parametrize("publisher,url,want", [
    ("Wikipedia", "", "Wikipedia"),
    ("English Wikipedia", "", "Wikipedia"),
    ("en.wikipedia.org", "", "Wikipedia"),
    ("", "https://en.wikipedia.org/wiki/X", "Wikipedia"),
    ("wikipedia", "https://de.m.wikipedia.org/wiki/X", "Wikipedia (de)"),
    ("", "https://fr.wikipedia.org/wiki/X", "Wikipedia (fr)"),
    ("www.arada.com", "https://arada.com/x", "arada.com"),
    ("Reuters", "https://www.reuters.com/a", "Reuters"),
    ("", "https://www.nbcnews.com/a", "nbcnews.com"),
    ("", "", ""),
])
def test_family(publisher, url, want):
    assert provenance.family(publisher, url) == want
