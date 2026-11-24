"""api/http.py — the wiki's routes from the registry: method + path -> operation, JSON in, JSON out.

    table = routes()                                         # {("POST", "/records/amend"): Operation, ...}
    status, body = handle("POST", "/records/amend", body_bytes_or_dict, ctx)

The arguments are the JSON body (a GET's query values, parsed by the caller, as a dict), validated by the operation's
input model; a write previews unless the body has `"confirm": true` (a real JSON boolean). Errors answer with their
code's status (404 not_found, 422 invalid, 409 refused / stale / needs_confirm, 423 busy) and
`{"error": {code, message, hint, ...payload}}`; an unknown route is 404, a known path with another method 405."""
from __future__ import annotations

import json

from hydra.api import registry as _registry
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError


def routes(registry=None) -> dict[tuple[str, str], object]:
    reg = registry or _registry.REGISTRY
    return {op.route: op for op in reg.all() if op.route}


def _error(e: ApiError) -> tuple[int, dict]:
    return e.status, {"error": {"code": e.code, "message": e.message, "hint": e.hint, **e.payload}}


def handle(method: str, path: str, body, ctx: Ctx, registry=None) -> tuple[int, dict]:
    """(HTTP status, JSON body) for one request."""
    table = routes(registry)
    op = table.get((method.upper(), path))
    if op is None:
        if any(p == path for _, p in table):
            return 405, {"error": {"code": "invalid", "message": f"{method.upper()} is not allowed on {path}",
                                   "hint": "use " + ", ".join(m for m, p in table if p == path)}}
        return _error(ApiError("not_found", f"no route {method.upper()} {path}"))
    try:
        if isinstance(body, (bytes, bytearray, str)):
            try:
                body = json.loads(body or "{}")
            except ValueError as e:
                raise ApiError("invalid", f"the body is not JSON ({e})") from None
        if body is not None and not isinstance(body, dict):
            raise ApiError("invalid", "the body is a JSON object of named values")
        return 200, op(ctx, body or {})
    except ApiError as e:
        return _error(e)
