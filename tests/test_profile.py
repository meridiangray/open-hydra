"""hydra.machine.profile: the person's local profile (the desktop app's routes over it are tested in hydra-desktop)."""
import pytest

from hydra.machine import profile

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))


def test_first_load_makes_a_profile_with_a_codename():
    p = profile.load()
    assert len(p["codename"].split()) == 2 and p["name"] == "" and p["fields"] == [] and p["badges"] == []
    assert profile.path().is_file()
    assert profile.load()["codename"] == p["codename"]
    assert profile.author() == p["codename"]


def test_codename_lists_are_clean_and_deterministic():
    assert len(profile.ADJECTIVES) >= 50 and len(profile.NOUNS) >= 50
    assert len(set(profile.ADJECTIVES)) == len(profile.ADJECTIVES) and len(set(profile.NOUNS)) == len(profile.NOUNS)
    assert not set(profile.ADJECTIVES) & set(profile.NOUNS)
    banned = {"agent", "operative", "shadow", "ghost", "blood", "war", "king", "queen", "lord", "boss", "chief", "admin"}
    assert not banned & (set(profile.ADJECTIVES) | set(profile.NOUNS))
    assert profile.codename("00000000") == profile.codename("00000000")


def test_reroll_changes_the_codename_and_keeps_the_rest():
    profile.save({"name": "Ada"})
    before = profile.load()["codename"]
    after = profile.reroll()
    assert after["codename"] != before and after["name"] == "Ada"


def test_author():
    profile.save({"name": "Ada Example", "handle": "@ada"})
    assert profile.author() == "Ada Example (@ada)"
    profile.save({"handle": "ada"})
    assert profile.author() == f"{profile.load()['codename']} (@ada)"


def test_save_checks_and_normalises():
    p = profile.save({"name": " Ada ", "bio": "Line one\nline two", "badges": ["user", "user"],
                      "fields": [{"label": "Site", "value": "https://example.org", "kind": "website"}, {}]})
    assert p["name"] == "Ada" and p["badges"] == ["user"] and len(p["fields"]) == 1
    for bad in ({"name": "x" * 81}, {"handle": "no spaces"}, {"badges": ["../x"]}, {"portrait": "portrait-00000000.png"},
                {"fields": [{"label": "a", "value": "nope", "kind": "link"}]},
                {"fields": [{"label": "a", "value": "x", "kind": "email"}]},
                {"fields": [{"label": "a", "value": "x", "kind": "myspace"}]},
                {"bio": "api_key: abcdef"}, {"bio": "ghp_" + "a" * 30}, {"fields": [{}] * 21}):
        with pytest.raises(ValueError):
            profile.save(bad)
    assert profile.load()["name"] == "Ada"


def test_detect():
    assert profile.detect("https://github.com/ada") == "github"
    assert profile.detect("https://www.twitter.com/ada") == "x"
    assert profile.detect("@ada@mastodon.social") == "mastodon"
    assert profile.detect("@ada.bsky.social") == "bluesky"
    assert profile.detect("ada@example.org") == "email"
    assert profile.detect("https://example.org") == "website"
    assert profile.detect("hello") == "text"


def test_portrait_checks_and_sweeps():
    with pytest.raises(ValueError):
        profile.set_portrait(b"not an image")
    with pytest.raises(ValueError):
        profile.set_portrait(PNG + b"\0" * profile.PORTRAIT_MAX)
    a = profile.set_portrait(PNG)
    assert profile.save({"portrait": a})["portrait"] == a
    b = profile.set_portrait(PNG)
    profile.save({"portrait": b})
    assert profile.portrait_path(a) is None and profile.portrait_path(b)
    assert profile.save({"portrait": ""})["portrait"] == ""
    assert profile.portrait_path(b) is None
