"""A source's title for display: the page's own words, without the icon and menu names a scraper picked up with them
("Saudi signs a deal | The NationalMenu SearchUserUserChevronChevron..." -> "Saudi signs a deal"). Display only: stored records are not rewritten."""
import re

_UI = ("Chevron(?: ?(?:Right|Left|Down|Up))?", "Menu", "Search", "User", "Play/Pause", "Share(?: native)?", "Facebook", "LinkedIn", "WhatsApp", "Bluesky",
       "Threads", "Mail", "Printer", "Print", "Arrow", "Sticky", "Skip to (?:main )?content", "Logo", "Close", "Open", "Link")
_WORD = "(?:" + "|".join(_UI) + ")"
_GLUED = re.compile(r"(?<=[a-z.!?)\"'])(?=" + _WORD + r")|\s+(?=" + _WORD + r"{2,})|\s+(?=Skip to (?:main )?content)")
_RUN = re.compile(r"(?:" + _WORD + r"[\s/]*){2,}")        # two or more UI words in a row, glued or spaced
_CUT = re.compile(r"(?:(?<=[a-z.!?)\"'])(?:Menu|Chevron|Search|Skip to (?:main )?content)|\b(?:Skip to (?:main )?content)\b)")
_SEP = re.compile(r"\s+[|·»•]\s+|\s+[-–—]\s+(?=[A-Z][\w .&']{0,40}$)")      # " | Site name", " - Site name" at the end
_ONLY = re.compile(r"^(?:" + _WORD + r"[\s/]*)+$", re.I)


def clean(title: str, limit: int = 140) -> str:
    """The title without UI words and site names; "" when only UI words were there, the original when it held no other pattern."""
    raw = re.sub(r"\s+", " ", str(title or "")).strip()
    t = raw
    m = _CUT.search(t)
    if m and m.start() > 0:
        t = t[:m.start()]
    m = _RUN.search(t)
    if m and m.start() > 0:
        t = t[:m.start()]
    elif m and not t[m.end():].strip():
        t = ""
    parts = [p.strip() for p in _SEP.split(t) if p.strip() and not _ONLY.match(p.strip())]
    t = parts[0] if parts else ""
    t = t.strip(" |·-–—:")
    if not t and not _ONLY.match(raw):
        t = raw
    return t if len(t) <= limit else t[:limit - 1].rstrip() + "…"


def scrub(title: str) -> str:
    """A title as is, unless it carries scraped UI words: then `clean` of it (a name with a hyphen or a bar is never touched)."""
    t = str(title or "")
    return clean(t) or t if _CUT.search(t) or _RUN.search(t) else t
