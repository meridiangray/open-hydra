"""The mini chat (AK-chat): standard replies from the archive (wiki/chatreply.py) and its sessions (chatstore.py)."""
import json

import pytest

from hydra.machine import chatstore
from hydra.archive.history import store as history
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import chatreply
from tests.test_wiki import dynasty  # noqa: F401


def _wiki(tmp_path):
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    body = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    return root, w, body, Links(static=False)


def test_each_choice_answers_from_the_archive(tmp_path):
    root, w, body, L = _wiki(tmp_path)
    about = chatreply.reply(w, L, body, "About")
    assert "Old King" in about["text"] and "person" in about["text"].lower() and "About" not in about["next"]
    for q in ("Sources", "Gaps", "Suggestions", "Charts"):
        got = chatreply.reply(w, L, body, q)
        assert got["text"] and q not in got["next"] and set(got) == {"text", "links", "next"}


def test_archive_choices_and_typed_text(tmp_path):
    root, w, body, L = _wiki(tmp_path)
    for q in ("Help", "Review", "Sources", "Labels"):
        assert chatreply.reply(w, L, "", q)["text"]
    typed = chatreply.reply(w, L, body, "who was he?")
    assert "cannot answer typed" in typed["text"] and typed["next"] == chatreply.ENTRY
    assert chatreply.reply(w, L, "no-such-entity", "About")["text"] == "That entry is not in this archive."



@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    return tmp_path / "cfg"


def test_session_append_and_read_back(tmp_path, cfg):
    root = tmp_path / "arch"
    root.mkdir()
    sid = chatstore.append(root, "abc", {"who": "me", "text": "About"})
    assert chatstore.append(root, "abc", {"who": "reply", "text": "A person.", "links": [{"t": "x", "href": "/x"}], "next": ["Gaps"]}) == sid
    got_sid, msgs = chatstore.current(root, "abc")
    assert got_sid == sid and [m["who"] for m in msgs] == ["me", "reply"] and msgs[0]["entity"] == "abc"
    assert msgs[1]["next"] == ["Gaps"]
    f = cfg / "chats" / chatstore.archive_key(root) / f"{sid}.jsonl"
    assert f.is_file() and len(f.read_text(encoding="utf-8").splitlines()) == 2
    assert chatstore.current(root, "")[0] is None            # the archive thread is its own session
    chatstore.append(root, "", {"who": "me", "text": "Help"})
    assert chatstore.current(root, "")[1][0]["entity"] is None


def test_unknown_archive_and_bad_input(tmp_path, cfg):
    assert chatstore.current(tmp_path / "never-seen", "abc") == (None, [])
    assert chatstore.archive_key(tmp_path / "a" / "same") != chatstore.archive_key(tmp_path / "b" / "same")
    with pytest.raises(chatstore.ChatError):
        chatstore.append(tmp_path, "../x", {"who": "me", "text": "x"})
    with pytest.raises(chatstore.ChatError):
        chatstore.append(tmp_path, "abc", {"who": "bot", "text": "x"})
    with pytest.raises(chatstore.ChatError):
        chatstore.attach(tmp_path / "never-seen", "abc")


def test_attach_copies_the_session_into_the_archive_as_one_step(tmp_path, cfg):
    root = dynasty(tmp_path)
    sid = chatstore.append(root, "abc", {"who": "me", "text": "About"})
    chatstore.append(root, "abc", {"who": "reply", "text": "A person."})
    assert chatstore.attached(root, "abc") == []             # nothing is attached without the click
    before = len(history.log(root))
    rel = chatstore.attach(root, "abc")
    assert rel == f".hydra/chats/{sid}.jsonl"
    lines = (root / rel).read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["who"] for x in lines] == ["me", "reply"]
    assert chatstore.attached(root, "abc")[0][0] == sid
    assert len(history.log(root)) in (before, before + 1)
