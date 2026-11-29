"""hydra.schema.card: the one shape card (the page-flow engine's judge prompts and MCP `describe_schema` both read it)."""
from hydra.cli import init as hinit
from hydra.schema import card, loader as hschema


def test_the_card_names_what_each_end_of_a_link_means(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    root = hinit.create(tmp_path / "a", name="t", prefix="t", universe=True)
    hschema.load(root=root)
    text = card.card(root, {"Person", "Company"})
    own = next(l for l in text.splitlines() if l.startswith("- Ownership:"))
    assert own.startswith("- Ownership: owner (") and "-> asset (" in own
    mem = next(l for l in text.splitlines() if l.startswith("- Membership:"))
    assert "member (" in mem and "organization (" in mem
    assert set(card.ties({"Person", "Company"})) >= {"Ownership", "Membership"}
