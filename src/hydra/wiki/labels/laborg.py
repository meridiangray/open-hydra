"""laborg.py — the Labels Organization tab's data (LV5-O, docs/plans/labels-v5.md): GET /labelling/org/<body>.json.

For one entry: the links it is an end of (with the record id and the `drop:rec@` token that removes each), the entries
it is linked to, which verbs it may take on its side, and, for an organization (or a position), its positions with their
holders and years. The page asks for the chosen organization's too, to list its positions and who holds them."""
from __future__ import annotations

from hydra.enrich import labels
from hydra.schema import loader as schema
from hydra.wiki.labels import labelling     # labelling imports this module too: each uses the other only when called

# (record schema, property) -> the sentence's verb; ME is the end that does the verb, THEM the organization's end
ME = {("Occupancy", "holder"): "holds", ("Employment", "employee"): "works", ("Membership", "member"): "member",
      ("Directorship", "director"): "director", ("Representation", "agent"): "represents"}
THEM = {("Occupancy", "post"): "holds", ("Employment", "employer"): "works", ("Membership", "organization"): "member",
        ("Directorship", "organization"): "director", ("Representation", "client"): "represents"}
OWNER, ASSET = ("Ownership", "owner"), ("Ownership", "asset")        # owns: not in ME / THEM (the Holdings tab lists those records), but the Organization tab stages it
KIND = {"holds": "Occupancy", "works": "Employment", "member": "Membership", "director": "Directorship", "represents": "Representation"}


def _range(kind: str, prop: str) -> str:
    return schema.resolve(kind)["props"][prop]["range"]


def _can(sch: str, side: dict) -> list[str]:
    return [verb for (kind, prop), verb in side.items() if schema.is_a(sch, _range(kind, prop))]


def data(wiki, L, body: str) -> dict:
    root = wiki.root
    pages = labels._pages(root)
    page = pages.get(body)
    if not page:
        raise labels.LabelError("no such entry")
    ctx = labels._Ctx(root, pages, [page], None)
    to = labels._resolver(ctx)
    sch = page["schema"]

    def ref(b: str) -> dict:
        return {"b": b, "name": wiki.title(b) if b in wiki.pages else pages[b]["title"], "h": pages[b].get("h") or b}

    def post_ref(b: str) -> dict:                    # a position, with where it is held
        return {**ref(b), "place": labelling.post_place(wiki, b)}

    # every Occupancy: the position's holders
    holders: dict[str, list[dict]] = {}
    for rid, (_f, r) in ctx.recs.items():
        if r.get("schema") != "Occupancy":
            continue
        pr = r.get("properties") or {}
        for post in (to(v) for v in pr.get("post") or ()):
            for who in (to(v) for v in pr.get("holder") or ()):
                if post and who in pages:
                    holders.setdefault(post, []).append({**ref(who), "id": rid, "token": f"drop:rec@{rid}",
                                                         "start": (pr.get("startDate") or [""])[0], "end": (pr.get("endDate") or [""])[0]})

    is_pos = schema.is_a(sch, "Position")
    is_org = schema.is_a(sch, "Organization")
    mode = "org" if is_org or is_pos else "person" if _can(sch, ME) else ""
    out = {"body": body, "h": page.get("h") or body, "mode": mode, "position": is_pos, "verbs": _can(sch, THEM if mode == "org" else ME) if mode else []}
    if mode == "org":                                # an organization has positions; the ones it holds are the Occupancy's other end
        out["verbs"] = (["holds"] if is_org else []) + [v for v in out["verbs"] if v != "holds"]
    if mode == "org" and not is_pos:                 # the organization as the one that belongs (member, part of, directs...)
        out["out_verbs"] = [v for v in _can(sch, ME) if v not in ("holds", "works")] + ["part"]
    if is_pos:                                       # a position can take only its holders
        out["verbs"] = ["holds"]
    kinds = {p["schema"] for p in pages.values()}
    out["who"] = {verb: sorted(k for k in kinds if schema.is_a(k, _range(kind, prop))) for (kind, prop), verb in ME.items()}
    # the types the other end may be, when this entry does the verb ("with") or when the other end does it ("who")
    out["with"] = {verb: sorted(k for k in kinds if schema.is_a(k, _range(kind, prop))) for (kind, prop), verb in THEM.items()}
    out["with"]["part"] = sorted(k for k in kinds if schema.is_a(k, "Organization"))
    out["with"]["owns"], out["who"]["owns"] = (sorted(k for k in kinds if schema.is_a(k, _range(*end))) for end in (ASSET, OWNER))
    if not is_pos:                                   # an owner may own, an asset (a company) may be owned
        if mode == "person" and schema.is_a(sch, _range(*OWNER)):
            out["verbs"].append("owns")
        if mode == "org" and schema.is_a(sch, _range(*ASSET)):
            out["verbs"].append("owns")
        if "out_verbs" in out and schema.is_a(sch, _range(*OWNER)):
            out["out_verbs"].insert(-1, "owns")

    mine, incoming, linked = [], [], []
    for rid, _f, r, ends in labels.links_to(ctx, page):
        pr = r.get("properties") or {}
        as_ = next((p for p, vals in pr.items() if any(to(v) == body for v in vals) and (r["schema"], p) in {**ME, **THEM}), "")
        key = (r["schema"], as_)
        if key not in ME and key not in THEM:
            continue
        row = {"id": rid, "link": (ME | THEM)[key], "role": next((str(pr[k][0]) for k in ("role",) if pr.get(k)), ""),
               "start": (pr.get("startDate") or [""])[0], "end": (pr.get("endDate") or [""])[0], "token": f"drop:rec@{rid}"}
        other = next(prop for (kind, prop) in ({**THEM} if key in ME else {**ME}) if kind == r["schema"])
        ends = [b for b in dict.fromkeys(to(v) for v in pr.get(other) or ()) if b in pages and b != body]      # the other end, not a deal it went through
        if key in ME:                                # this entry does the verb: the other end is the organization (or the position)
            for b in ends:
                row_ = {**row, "other": ref(b)}
                if row["link"] == "holds":
                    org = labels._org_of_position(ctx, pages[b])
                    row_["org"] = ref(org) if org in pages else None
                    row_["role"] = pages[b]["title"]
                    row_["pos"] = post_ref(b)
                else:
                    row_["org"] = ref(b)
                mine.append(row_)
                linked.append(b if row["link"] != "holds" else (row_["org"] or {}).get("b", b))
        else:
            for b in ends:
                incoming.append({**row, "other": ref(b)})
                linked.append(b)
    out["links"] = mine
    out["incoming"] = incoming
    out["linked"] = list(dict.fromkeys(b for b in linked if b))

    if mode == "org":
        posts = [page] if is_pos else labels.posts_of(ctx, page)
        out["positions"] = [{**post_ref(p["body"]), "holders": sorted(holders.get(p["body"], []), key=lambda h: (h["start"] or "", h["end"] or "9999"))}
                            for p in sorted(posts, key=lambda p: p["title"].casefold())]
        if is_pos:
            org = labels._org_of_position(ctx, page)
            out["at"] = ref(org) if org in pages else None
        for pos in out["positions"]:                 # the people linked through a position are linked to the organization too
            out["linked"] += [h["b"] for h in pos["holders"] if h["b"] not in out["linked"]]
        from collections import Counter
        used = {verb: Counter() for verb in KIND}
        for row in incoming:
            if row["role"]:
                used[row["link"]][row["role"]] += 1
        out["roles"] = {verb: [r for r, _ in n.most_common(20)] for verb, n in used.items() if n}
    return out
