"""links.py — where a link goes: the live server's routes, or the static site's flat files (`Links`).

Lives apart from site.py so the pages that only build links (facets, domainspage) need not import the whole site;
`site.Links` and `site._slug` are the same objects.
"""
from __future__ import annotations

import html
import re
import urllib.parse

from hydra.wiki.look import mapvendor


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", html.unescape(text).lower()).strip("-")


class Links:
    """Where a link goes: the live server's routes, or the static site's flat files."""

    def __init__(self, static: bool):
        self.static = static

    def page(self, body):
        return f"e-{body}.html" if self.static else f"/e/{body}"

    def talk(self, body):
        return f"talk-{body}.html" if self.static else f"/talk/{body}"

    def cat(self, kind, key):
        return f"c-{kind}-{re.sub(r'[^A-Za-z0-9_.-]', '_', key)}.html" if self.static \
            else f"/c/{kind}/{urllib.parse.quote(key, safe='')}"

    def home(self):
        return "index.html" if self.static else "/"

    def search(self):
        return "search.html" if self.static else "/search"

    def name(self, key):
        return f"n-{_slug(key)}.html" if self.static else f"/n/{urllib.parse.quote(key, safe='')}"

    def year(self, y):
        return f"y-{y}.html" if self.static else f"/y/{y}"

    def years(self):
        return "years.html" if self.static else "/years"

    def timeline(self, body=None):               # the timeline (vis-timeline): live only, and only when its library is shipped
        if self.static or not mapvendor.timeline_available():
            return None
        return "/timeline" + (f"?focus={urllib.parse.quote(body)}" if body else "")

    def radial(self, body=None):                 # the radial view; a body centres it on that entry
        return ("radial.html" if self.static else "/radial") + (f"#{body}" if body else "")

    def org(self, body=None):                    # the org chart; a body opens the tree that holds it
        return ("org.html" if self.static else "/org") + (f"#{body}" if body else "")

    def graph(self, body=None):                  # the directed graph: live only (it needs d3); a body focuses it
        return None if self.static else "/graph?open=1" + (f"&focus={urllib.parse.quote(body)}" if body else "")   # open=1: the mode last used (graphmode.js)

    def chart(self, body=None):                  # the one Graph shortcut: the remembered mode on the live wiki, the radial on the static site
        return self.graph(body) or self.radial(body)

    def map(self, body=None):                    # the map: live only (the static site has no tile server)
        return None if self.static else "/atlas" + (f"#{body}" if body else "")

    def browse(self):                            # the static site has no browse page: the index stands in
        return "index.html" if self.static else "/browse"

    def asset(self, rel):
        return rel if self.static else f"/{rel}"

    def change(self, sid):                       # a change's review page: the live wiki only
        return None if self.static else f"/changes/{sid}"

    def changes(self):
        return None if self.static else "/changes"
