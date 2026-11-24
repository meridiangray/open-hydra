"""text.py — small helpers for generated sentences, and the name normalizer matching uses."""
import re
import unicodedata
from functools import lru_cache


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE = re.compile(r"\s+")


@lru_cache(maxsize=1 << 18)
def norm_text(v: str) -> str:
    """casefold, strip accents/punctuation, collapse whitespace — for `name`.
    Cached: a build normalizes the same few thousand names millions of times."""
    v = _strip_accents(str(v)).casefold()
    v = _PUNCT.sub(" ", v)
    return _SPACE.sub(" ", v).strip()

# vowel-initial words that start with a consonant sound
_A = re.compile(r"^(?:uni|use|usu|uti|ubiq|uk\b|us\b|usa\b|uae\b|un\b|eu|one\b|one-|once\b|ewe|ur[aeiou]|utop|ufo\b)", re.I)
# consonant-initial words that start with a vowel sound
_AN = re.compile(r"^(?:hour|honest|honou?r|heir|mp\b|fbi\b|fda\b|nba\b|nfl\b|nhs\b|sql\b|mba\b|mri\b|html\b|xml\b|x-)", re.I)


def a(word: str) -> str:
    """The word with its article: a("embassy") -> "an embassy", a("university") -> "a university"."""
    w = str(word or "").strip()
    if not w:
        return "a"
    an = bool(_AN.match(w)) or (w[0].lower() in "aeiou" and not _A.match(w))
    return f"an {w}" if an else f"a {w}"


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def words(name: str) -> str:
    """A field or key written as code, for a reader: `birthPlace` -> `Birth Place`, `incorporation_date` ->
    `Incorporation Date`, `dateOfBirth` -> `Date of Birth`, `sourceUrl` -> `Source URL`. Each word capitalised but
    the small ones (of, and, the); acronyms in capitals."""
    parts = [p for p in re.split(r"[_\s-]+", _CAMEL.sub(" ", str(name or "").strip())) if p]

    def one(i, p):
        if p.isupper() and len(p) > 1:
            return p
        if p.lower() in _ACRONYMS:
            return p.upper()
        if i and p.lower() in _SMALL:
            return p.lower()
        return p[:1].upper() + p[1:]
    return " ".join(one(i, p) for i, p in enumerate(parts))


_SMALL = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to"}
_ACRONYMS = {"id", "url", "uri", "iso", "lei", "imo", "mmsi", "isin", "vat", "osm", "wd"}
