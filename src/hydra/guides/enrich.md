# Enrich

Add facts from outside sources to one entry, in the order the wiki offers them: Match, Compare, Portrait.

## 1. The order

| Step | Offered when | Does |
|---|---|---|
| Match | The entry has no Wikidata key | Lists Wikidata candidates; the one you pick becomes the entry's key |
| Compare | The entry has a Wikidata key | One row per field: what the entry has now and Wikidata's value |
| Lead | The entry cites a Wikipedia page | Keeps the article as a source; its first paragraph becomes an imported section |
| Portrait | The entry has a key and no image | Downloads the Commons file and keeps its credit |
| Resource | An entry rests only on Wikipedia | Swaps each Wikipedia citation for the source behind it |

Match comes first. Compare, Lead and Portrait need what Match fixes.

## 2. Look, then ask, then write

1. **Do:** `suggestions(entity)`. It reads local data only and lists what applies, each with a `tip`, a `preview` and the tool that writes it.
2. **Do:** `probe(entity, enricher)` asks the outside source once and keeps the answer. `refresh=true` asks again. Match takes `query` to search other words than the entry's name.
3. **Do:** read the answer, then `apply_suggestion(entity, id, picks)`. Preview first. `picks` is `{"candidate": n}` for Match and `{"rows": [...]}` for Compare.
4. **Done:** `enrichments(entity)` lists what the apply wrote.
5. **Stop:** two candidates fit, or the only link is a name.

## 3. Match is a judgement

- A Wikidata item is the same entry only when its dates, parents, posts or country agree with a kept source. A name alone is never enough: namesakes are common.
- Name-matched candidates hit the wrong person. Read the candidate's description and compare.
- None fits: `dismiss_suggestion`. Do not pick the closest.

## 4. Compare is a diff

- Keep a row only when the entry's own sources do not contradict it. A Wikidata label is not the entry's title: do not copy it over a name a source gives.
- Rows you leave out stay out. Dismissing a suggestion keeps it from being offered again.

## 5. What was added, and taking it back

| Want | Call | Result |
|---|---|---|
| See what Enrich added | `enrichments(entity)` | Each apply: its id, source, time, what it wrote, whether it is hidden |
| Keep it, leave it off the page | `enrichment_hide(entity, id)` | Data kept; `hidden=false` shows it again |
| Remove exactly that apply | `enrichment_delete(entity, id)` | Its values, records, image and section go; one history step |
| Ask again about a dismissed suggestion | `suggestions_reset(entity)` | Dismissals and kept answers forgotten; no records change |
| Start over from Wikidata | `wikidata_purge(entity)` | Everything Wikidata added goes; the key too unless `forget_match=false` |

- Hide, delete and purge are the person's call: preview, show it, confirm only with a yes. They are not in any task's `authorized` list.
- Hide by the apply's id, not by its value: the same value can come from two sources.
- Each is a change in the archive's git history (`history_log`).

## 6. Why the H stays

The entry's H is its id. Enrich writes under it and never changes it: hiding, deleting, resetting or purging an enrichment leaves the entry and its address where they were. Publish the H (`publish`) before you store anything under it that must not move.
