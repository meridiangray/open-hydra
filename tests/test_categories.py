"""categories.py: the one table of entity categories, and the walk up FtM ancestry for types it does not list."""
from hydra.schema import categories, loader


def test_table_order_and_names():
    assert [c["key"] for c in categories.CATEGORIES] == ["people", "bodies", "places", "events", "ties", "posts", "money", "assets", "documents"]
    assert [c["label"] for c in categories.CATEGORIES][5] == "Positions"


def test_every_listed_type_is_in_one_category_only():
    seen = {}
    for c in categories.CATEGORIES:
        for s in c["schemas"]:
            assert s not in seen, f"{s} is in {seen[s]} and {c['key']}"
            seen[s] = c["key"]


def test_each_category_has_an_icon_and_a_theme_token_never_a_colour():
    for c in categories.CATEGORIES:
        assert c["icon"] and c["token"].startswith("--") and "#" not in c["token"]


def test_listed_types():
    loader.ensure()
    got = {"Person": "people", "PublicBody": "bodies", "Company": "bodies", "Place": "places", "Event": "events", "Employment": "ties",
           "GeoLink": "ties", "Position": "posts", "Payment": "money", "Ownership": "money", "Vessel": "assets", "Image": "documents"}
    for schema, key in got.items():
        assert categories.category(schema) == key, schema


def test_unlisted_types_follow_their_ancestors():
    loader.ensure()
    for s in loader.SCHEMA:                                          # an Organization subtype is Bodies
        if loader.is_a(s, "Organization") and s not in ("Company",):
            assert categories.category(s) == "bodies", s
    assert categories.category("Documentation") == "ties"            # an unlisted Interval is Ties
    assert categories.category("Interest") == "ties"
    assert categories.category("Thing") == "other"
    assert categories.category("NoSuchType") == "other"
    assert categories.category(None) == "other"


def test_listing_for_a_server():
    rows = categories.listing()
    assert rows[0] == {"key": "people", "label": "People", "icon": "user", "token": "--cat-1", "schema": "Person"}
    assert categories.label("other") == "Other" and categories.token("nope") == "--muted"
