"""The H-ID display form: prefix upper case for people, stored form and lookups unchanged."""
from hydra.universe import hid

STORED = "H-p0-4m1qk4kqbtm9"


def test_display_upper_cases_prefix_only():
    assert hid.display(STORED) == "H-P0-4m1qk4kqbtm9"
    assert hid.display("H-d4-7k2m9q4xbz3t") == "H-D4-7k2m9q4xbz3t"
    assert hid.display("H-cb-7k2m9q4xbz3t") == "H-CB-7k2m9q4xbz3t"


def test_display_leaves_non_h_alone():
    for t in ("H-7k2m9q4xbz3t", "Paris", "", "acme:abcdef123456", None):
        assert hid.display(t) == t


def test_display_form_resolves():
    shown = hid.display(STORED)
    assert hid.normalise(shown) == STORED
    assert hid.parse(shown) == hid.parse(STORED) == ("p", 0, "4m1qk4kqbtm9")
    assert hid.body(shown) == "4m1qk4kqbtm9" and hid.is_h(shown)
    assert hid.pin_key("pollard:" + shown) == "H-4m1qk4kqbtm9"
    assert hid.parse("h-P0-4m1qk4kqbtm9")[2] == "4m1qk4kqbtm9"


def test_body_case_is_not_folded():
    assert not hid.is_h("H-P0-4M1QK4KQBTM9")
