"""templating.py — page templates as files: one Jinja2 environment over `hydra/pages/`.

`render("desktop/home.html", **ctx)` fills an HTML template (autoescape on, undefined names are errors).
`raw("desktop/home.css")` returns a CSS or JS file's text untouched, for the template to insert with
`{{ css }}`; those files are never parsed as templates. Values a script needs go in a
`<script type="application/json">{{ data|tojson }}</script>` block, never into the script text."""
from __future__ import annotations

from functools import lru_cache
from importlib import resources

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape
from markupsafe import Markup

_env = Environment(loader=PackageLoader("hydra", "pages"), autoescape=select_autoescape(["html"]),
                   undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)


def render(name: str, **ctx) -> str:
    return _env.get_template(name).render(**ctx)


@lru_cache(maxsize=None)
def raw(name: str) -> Markup:
    """A page's CSS or JS file as trusted text (read once)."""
    return Markup(resources.files("hydra").joinpath("pages", *name.split("/")).read_text(encoding="utf-8"))
