# From fact to record

Which record and field holds each kind of fact, and where it shows on the wiki. `labelling_guidelines` gives the record format and this archive's own relationship table; read it first.

## 1. The table

| Fact | Record and fields | Shows as | Rules |
|---|---|---|---|
| What the thing is | `description` | the lead paragraph | One or two plain sentences. No sourcing talk, caveats or disputes |
| The source's words | `notes` | quoted under References | Exact sentences only |
| Who owns it | `Ownership`: `owner`, `asset`, `percentage`, `startDate`, `endDate`, `status` | Owners and Holdings tables, the infobox | `asset` is a Company, RealEstate, Vessel, Airplane or Asset, never a Person or Organization |
| A deal | `Event`: `name`, `date`, `amount`, `currency`, `description`, `involved`; its id in `transaction` on each Ownership of the deal | the Deals table and the deal's page | `involved` takes people and organizations, never assets. Text in `description`, never `summary` |
| Acting for someone | `Representation`: `agent`, `client`, `capacity`, `role` | "Acted for" | `capacity` from `vocabularies` |
| Runs or works for | `Directorship`, `Employment`: `role`, dates | tables on both pages | `role` in the source's words |
| A named office | `Position` (`name`, `organization`) and an `Occupancy` (`holder`, `post`, dates) per holder | Offices held, the post's holders, the Org Chart | One Position per office |
| A body inside a body | `Membership`: `member` (the smaller), `organization` (the larger), `role` unit, branch or affiliate | the Org Chart and Radial trees | Never a person's rank (member, deputy) |
| Family | `Family`: `person`, `relative`, `relationship` | parents, siblings, children | The word describes the relative from the person's side ("father") |
| An outside id | `upstream: ["namespace:key"]` | the Identifiers row | Only an id the source gives (`guide("identity")`) |
| Country, nationality, language | `country`, `nationality`, `jurisdiction`, `flag`, `language` | the infobox and lead | ISO codes: `sa`, `gb`; `SAR`; `ara` |
| A life | `birthDate`, `deathDate`, `birthPlace`, `gender` | the lead, lifespan, Timeline | Dates as given |
| Where it is | a GeoLink made with `site`, never a field | the Atlas | `guide("views/map")` |

## 2. Marks the tools write

| Mark | Where | Means |
|---|---|---|
| `_meta.wd` | On each claim `label` writes | The Wikidata property code the claim maps to, or `no_standard_code`. Never write it by hand |
| `precision: drawn` | On a Feature from `draw_feature` | The shape is a reading of a source, not a survey |
| The enrichment ledger | One list per entry | What each Enrich apply wrote, so it can be hidden or removed. `enrichments(entity)` shows it; the records do not carry it |
| Wikidata values | The archive's `wikidata` collection | What Compare imported, each with its source; `wikidata_purge` removes them |

## 3. How a value is known

A value the source states flatly needs nothing. A value known in another way carries a state, kept with the record and never shown on the page.

Do:
- Add `"basis": {"property": "state"}` to the record, for example `"basis": {"birthDate": "recalled"}`.
- Name only a property the record gives, and one of the states: `assumed`, `inferred`, `reported`, `recalled`, `estimated`, `disputed`.
- Use it in `save`, `check_records`, `preview` and `amend_records`; the app's New entity form writes the same thing as `_meta.basis`.

Done: `check_records` lists no error for the basis, and the record keeps it after `save`.

Stop: an unknown state or a property the record lacks is an error and nothing is saved. Do not use a state to say a fact is false; leave the fact out.

## 4. A field FtM does not have

A property the type lacks is kept, not refused.

Do:
- Look first: `properties(schema="Person")` lists the type's fields by theme, each with its Wikidata code. `properties(query="birth date")` searches every type.
- Write what you must under its own name, or under a Wikidata code (`"P569": "1950"`). `check_records` answers with an `extra field` warning, the nearest FtM field and the closest Wikidata properties.
- A code the archive maps to a field of the type (P569 on a Person) moves the value into that field.
- Any other value stays in the record's `_meta.extra`, marked with its code or unassigned.
- Later, `extra_fields` lists them all. `field_assign(field, schema, to)` moves them to `Schema.prop`, to a new property of this archive (`to="new:name"`, with `wd`), or drops them.

Done: `check_records` lists the field as a warning and no error, and `extra_fields` shows it after `save`.

Stop: `field_assign` refuses a value that does not fit the target's type. Without a Wikidata catalogue on this machine the matches say so; the person fetches it with `hydra-ctl wikidata properties --fetch`. Never fetch it yourself.

## 5. Dates

`YYYY`, `YYYY-MM` or `YYYY-MM-DD`, at the precision the source gives ("in 2019" is `2019`). Vague dates keep their qualifier: `c. 1748`, `before 1800`, `after 1900`, `1950s`. A start is never after its end.

## 6. Check

A field no section reads is stored but tells the reader nothing. After `universe_build`, `read_page` the entry and find each fact in the section this table names.

## 7. save

The tool's full description, kept here so the tool list stays short.

Check and save records as a new collection, with their evidence, then rebuild. `records`: [{"schema": "Person", "properties": {"name": ["..."]}}, ...] (an "id" is optional). `source`: {"file": its full path} for a file, which is kept as the evidence; or {"text": "..."} for pasted text; or {"id": "..."} for more records from evidence already saved. Add "title", "url", "publisher", "author", "published" (a date) when known. Every entity cites the evidence. A batch drawn from several sources leaves `source` out and cites, on each record, the kept sources it rests on (`"sources": ["doc-..."]`, from `fetch_source`); every note is checked against those sources' text. A link written as a name that names exactly one record is saved as its id; one that names several is kept and listed in `ambiguous_links`. A record with `"upstream": [an h from find_entities]` is that entity (and the H is published). If anything breaks the modelling rules, nothing is saved and `errors` says what to fix. The result names its history snapshot and how to undo it. `mode="add"` appends the records to the existing `collection` (it refuses an id the collection already holds, and `replace`); `mode="new"` (the default) makes a new collection, or with `replace=true` replaces one.

## 8. Narrators, hearsay and claims

A source told by someone (a memoir, testimony, an interview) or one that reports what people said needs care about
whose word each fact is.

Do:
- The narrator is a Person record. Their "I" and "we" resolve to them, and to their unit or group only as far as the
  text says.
- Keep relative dates ("three weeks later") as written unless the text itself fixes them; never compute a date.
- A person named only by first name, nickname, rank or pseudonym is a record of their own. Add `alias` only when the
  text itself joins the names.
- A claim is not a fact. "He told them he worked for the agency" records that he said so, not that he did: no
  Employment, unless the source states the employment itself. When the claim matters, record it as an Event (the
  claim) with basis `reported`.
- Give a basis only when the sentence's own words call for it: `estimated` for about, some or a range; `inferred` for
  the source's own judgement (assessed, believed, probably); `reported` for what it attributes to someone (said,
  claimed, told, according to). A fact the source simply states has no basis.

Done: every record says whose word it rests on, by its quote and, where the words call for it, its basis.

Stop: two accounts that disagree. Keep both, each with its own quote; never pick one or average them.

