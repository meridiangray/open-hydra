"""templating.py — page templates as files: a Jinja2 environment over a package's `pages/` folder.

`for_package("hydra_desktop")` is that package's `Pages`: `.render("home.html", **ctx)` fills an HTML template
(autoescape on, undefined names are errors); `.raw("home.css")` returns a CSS or JS file's text untouched, for the
template to insert with `{{ css }}`; those files are never parsed as templates. Values a script needs go in a
`<script type="application/json">{{ data|tojson }}</script>` block, never into the script text.

`render` and `raw` here are hydra's own (`hydra/pages/`, none today; planned for the wiki's markup). Each
environment is made on first use, so a package without a `pages/` folder imports fine."""
from __future__ import annotations

import threading
from functools import lru_cache
from importlib import resources

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape
from markupsafe import Markup


class Pages:
    """The templates in one package's `pages/` folder."""

    def __init__(self, package: str, folder: str = "pages"):
        self.package, self.folder = package, folder
        self._env = None
        self._raw: dict[str, Markup] = {}
        self._lock = threading.Lock()

    def env(self) -> Environment:
        with self._lock:
            if self._env is None:
                self._env = Environment(loader=PackageLoader(self.package, self.folder),
                                        autoescape=select_autoescape(["html"]), undefined=StrictUndefined,
                                        trim_blocks=True, lstrip_blocks=True)
            return self._env

    def render(self, name: str, **ctx) -> str:
        return self.env().get_template(name).render(**ctx)

    def raw(self, name: str) -> Markup:
        """A page's CSS or JS file as trusted text (read once)."""
        got = self._raw.get(name)
        if got is None:
            text = resources.files(self.package).joinpath(self.folder, *name.split("/")).read_text(encoding="utf-8")
            got = self._raw.setdefault(name, Markup(text))
        return got


@lru_cache(maxsize=None)
def for_package(package: str, folder: str = "pages") -> Pages:
    """The one `Pages` of `package` (its `folder`, `pages/` by default)."""
    return Pages(package, folder)


def render(name: str, **ctx) -> str:
    return for_package("hydra").render(name, **ctx)


def raw(name: str) -> Markup:
    """A page's CSS or JS file under `hydra/pages/` as trusted text (read once)."""
    return for_package("hydra").raw(name)
