"""Page templates (hydra/templating.py) over a package's `pages/` folder: HTML renders with autoescape and strict
names; CSS and JS are read as written, once. The desktop's pages and their tests live in hydra-desktop."""
import pytest

from hydra import templating

PAGES = templating.for_package("pagesdemo")              # tests/pagesdemo/pages/


def test_raw_is_not_a_template_and_is_cached():
    css = PAGES.raw("hello.css")
    assert "{{" in css and css is PAGES.raw("hello.css") and templating.for_package("pagesdemo") is PAGES


def test_undefined_name_is_an_error():
    with pytest.raises(Exception):
        PAGES.render("hello.html", look={"mode": "light"})
    page = PAGES.render("hello.html", look={"mode": "light", "title": "<b>"}, css=PAGES.raw("hello.css"),
                        text="</script><script>alert(1)</script>", boot={"x": "</script>"})
    assert "&lt;b&gt;" in page and "<script>alert" not in page and "{{ left as written }}" in page
