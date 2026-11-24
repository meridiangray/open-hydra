"""api/errors.py — the one error every operation raises, and the mapping from today's exceptions.

    raise ApiError("not_found", "no collection 'people'", hint="pick one of: main, places")
    err = from_exception(exc)              # any exception -> ApiError
    err.as_dict()                          # {"error": code, "why": message, "do": hint}: the MCP shape
    err.status                             # the HTTP status the wiki answers with

Codes are stable (callers branch on them): `not_found`, `invalid`, `refused`, `busy`, `stale`, `needs_confirm`.
Today's exceptions are mapped by class name, so this module imports none of the modules that raise them.
`IngestError`, the error of the record and source functions moved from hydra-mcp (I2b), is defined here; hydra-mcp
re-exports it."""
from __future__ import annotations

import pydantic

CODES = ("not_found", "invalid", "refused", "busy", "stale", "needs_confirm")
STATUS = {"not_found": 404, "invalid": 422, "refused": 409, "busy": 423, "stale": 409, "needs_confirm": 409}
HINTS = {"not_found": "check the name, or list what there is", "invalid": "fix the arguments and send them again",
         "refused": "the change was not made", "busy": "try again", "stale": "preview again, then confirm",
         "needs_confirm": "show the preview to the person, then send it again with confirm"}

# today's exception classes (by name) -> code
_BY_NAME = {
    "IngestError": "invalid", "LabelError": "invalid", "GeoError": "invalid", "ValidationError": "invalid",
    "ContextError": "invalid", "Ambiguous": "invalid",
    "Refused": "refused", "TaskError": "refused", "OpError": "refused",
    "NotFound": "not_found", "FileNotFoundError": "not_found",
    "Busy": "busy",
}


class ApiError(Exception):
    """An operation that cannot be done as asked. `code` is one of CODES; `message` says why, for a person; `hint`
    what to do instead; `payload` extra data (candidates, the preview)."""

    def __init__(self, code: str, message: str, hint: str = "", payload: dict | None = None):
        if code not in CODES:
            raise ValueError(f"unknown ApiError code {code!r}; one of {', '.join(CODES)}")
        super().__init__(message)
        self.code, self.message, self.hint, self.payload = code, message, hint or HINTS[code], payload or {}

    @property
    def status(self) -> int:
        return STATUS[self.code]

    def as_dict(self) -> dict:
        out = {"error": self.code, "why": self.message, "do": self.hint}
        if self.payload:
            out.update({k: v for k, v in self.payload.items() if k not in out})
        return out

    def __repr__(self) -> str:
        return f"ApiError({self.code!r}, {self.message!r})"


class IngestError(ValueError):
    """A request the archive can't take: no archive, a bad name, a batch with errors (the plain functions of
    `records`, `sources` and `files` raise it; hydra-mcp's tools answer with it). `kind` names the original failure
    (a TaskError, a SystemExit...) so the client gets the right `do`; `from_exception` maps it by that kind."""

    def __init__(self, *args, kind: str | None = None):
        super().__init__(*args)
        self.kind = kind or type(self).__name__


def _validation_message(exc: pydantic.ValidationError) -> str:
    parts = []
    for e in exc.errors()[:8]:
        where = ".".join(str(x) for x in e.get("loc") or ()) or "input"
        parts.append(f"{where}: {e.get('msg')}")
    more = len(exc.errors()) - len(parts)
    return "; ".join(parts) + (f"; and {more} more" if more > 0 else "")


def _system_exit(exc: SystemExit) -> ApiError:
    text = exc.code if isinstance(exc.code, str) else ""
    text = text[len("hydra: "):] if text.startswith("hydra: ") else text
    if not text:
        return ApiError("refused", f"stopped (exit {exc.code})")
    if text.startswith("busy: "):
        why, _, do = text[len("busy: "):].partition(". ")
        return ApiError("busy", why, do)
    return ApiError("not_found" if text.startswith("no ") else "refused", text)


def from_exception(exc: BaseException) -> ApiError:
    """The ApiError for `exc`: an ApiError as it is; `writelock.Busy` with its why and do; pydantic's
    ValidationError as `invalid`; `SystemExit("hydra: …")` by its text (`busy: …` -> busy, `no …` -> not_found, else
    refused); today's named exceptions by class (`IngestError` by its `kind` when it names one); any other exception
    as `refused`, naming its class."""
    if isinstance(exc, ApiError):
        return exc
    if isinstance(exc, pydantic.ValidationError):
        return ApiError("invalid", _validation_message(exc))
    name = type(exc).__name__
    if name == "Busy" and isinstance(getattr(exc, "payload", None), dict):
        return ApiError("busy", exc.payload.get("why") or str(exc), exc.payload.get("do") or "")
    if name == "OpError" and hasattr(exc, "why"):
        code = exc.error if getattr(exc, "error", None) in CODES else "refused"
        return ApiError(code, exc.why, getattr(exc, "do", "") or "")
    if isinstance(exc, SystemExit):
        return _system_exit(exc)
    message = str(exc) or name
    kind = name
    if name == "IngestError" and getattr(exc, "kind", None) not in (None, name):
        kind = str(exc.kind)                                           # the original failure it wraps
        code = _BY_NAME.get(kind, "invalid")
    else:
        code = _BY_NAME.get(name)
    if code is None:
        code = "invalid" if isinstance(exc, (ValueError, TypeError)) else "refused"
        if code == "refused":
            message = f"{name}: {message}"
    if kind == "TaskError" and message.startswith("no "):                  # "no task 'T9'"
        code = "not_found"
    payload = {"candidates": exc.candidates} if getattr(exc, "candidates", None) else None
    return ApiError(code, message, payload=payload)
