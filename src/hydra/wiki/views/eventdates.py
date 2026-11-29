"""views/eventdates.py — an event's own date, shown at the precision it was recorded, and events in time order.

    shown("1985-11-21") -> "21 Nov 1985"       shown("1985-11") -> "Nov 1985"       shown("1985") -> "1985"       shown("") -> ""
    chronological(items, date, at) -> items    the dated ones oldest first, then the undated in their order in the text

`date(item)` gives an item's date text (None / "" when it has none); `at(item)` its place in the text (a number; None sorts last).
The Documents page's Events pane uses it; the Trace can take it as it is."""
from __future__ import annotations

import re

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_DATE = re.compile(r"^\+?(\d{4})(?:-(\d\d)(?:-(\d\d))?)?(?![\d])")


def _parts(d) -> tuple[int, int, int] | None:
    """(year, month, day) of a recorded date, 0 for what it leaves out; None when it is not a date."""
    m = _DATE.match(str(d or "").strip())
    if not m:
        return None
    y, mo, dy = int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0)
    return (y, mo, dy) if mo <= 12 and dy <= 31 else None


def shown(d) -> str:
    """A date as a reader says it, at the precision recorded; a value that is not a date comes back as it was."""
    p = _parts(d)
    if not p:
        return str(d or "").strip()
    y, mo, dy = p
    return " ".join(x for x in (str(dy) if dy and mo else "", MONTHS[mo - 1] if mo else "", str(y)) if x)


def chronological(items, date, at=lambda x: None) -> list:
    """`items`: the dated ones oldest first (a year before its months, a month before its days), then the undated by `at`."""
    dated = [(p, i, x) for i, x in enumerate(items) if (p := _parts(date(x)))]
    rest = [x for x in items if not _parts(date(x))]
    far = float("inf")
    return [x for _, _, x in sorted(dated, key=lambda t: (t[0], t[1]))] + sorted(rest, key=lambda x: far if at(x) is None else at(x))
