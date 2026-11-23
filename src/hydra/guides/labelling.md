# Labelling

Attach facts and judgements to entries with `label`, the way the wiki's Labelling page does.

## 1. The call

1. **Do:** `label(entities, tokens)` with no `confirm`. `entities` are Hs, keys, record ids or titles. `tokens` is one command line of `kind:value` words.
2. **Done:** the preview lists every label of every entry, each with its Wikidata property code (`wd`) or `no_standard_code`, and says whether it is ok.
3. **Do:** call again with `confirm=true` once the person agrees, or the task's `authorized` names `label`.
4. **Stop:** any label is not ok. Nothing is written until every label of every entry is.

## 2. Tokens

| Token | Means |
|---|---|
| `place:seat@geonames:105343` | A register place for an aspect (seat, jurisdiction, born...) |
| `place:seat@<H>` | An archive place, by its H |
| `place:seat@40.7,-73.9` | A point |
| `place:jurisdiction@auto` | The register's candidate for each entry's title |
| `place:country@iso3166:SA` | A country, as a place |
| `org:<H>` | The parent body |
| `org:Member@<H>` | A membership with that role; use a role the archive already uses |
| `org:employer@<H>` | An employer |
| `post:Governor` | The post's title; `post:above@Governor`, `post:below@Governor` set the rank ladder |
| `post:hold@<H>`, `post:2017..2020@<H>` | A person holds that Position, with dates |
| `tag:diplomatic-mission` | A tag; `tag:no@id` refuses one, `tag:clear@id` takes one back |
| `own:"share=85;from=2021-10-07;via=<event H>"@<asset H>` | The entry owns that asset or company (an Ownership); `dir=by` the entry is owned by it; optional `to=`, `count=`, `currency=`, `type=beneficial` |
| `evt:"role=involved"@<event H>` | The entry takes part in that event (`involved`, `organizer`); `buyer` or `seller` on a deal write the Ownership through it |
| `evt:"name=Summit;date=2022-05;place=iso3166:GB"@new` | A new event with the entry in it |
| `kin:mother@<H>` | That person is the entry's mother: the word from the entry's side, any word of the kinship rules; `kin:"wife;from=1990"@<H>` with dates |
| `drop:rec@<record id>` | Remove a relationship record the entry is an end of |
| `drop:evt@<event record id>` | Take the entry out of an event |
| `drop:<property>@<value>` | Remove one value |

## 3. One value per aspect

An aspect holds one place: seat, jurisdiction, born. A second label for it replaces the first; read what is replaced in the preview. Choose the entry's main place with `set_primary`.

## 4. The source rule

- A fact (a parent body, a country, a post held, `own`, `evt`, `kin`) needs `source`: the id of any kept source of the archive. The preview lists them, the ones the entry's own records cite first; `sources(query)` lists them too.
- A source not kept yet: `fetch_source(url)` first, then name it.
- A judgement (a tag, a rank, a drop) needs none.
- Never name a source that does not state the fact.

## 5. What is written

Every claim a label writes carries `_meta.wd`: the Wikidata property code its statement maps to. `no_standard_code` means the statement has no standard code and is kept as it is. Do not invent a code.

## 6. Done

`read_page(entity)`, and find each label in its section. A label that does not show was refused in the preview; read it again.

## 7. label

The tool's full description, kept here so the tool list stays short.

Attach labels to entries (by H, key, record id or title), the way the wiki's Labelling page does. `tokens` is a command line of `kind:value`: place:seat@geonames:105343 (a register place, or an archive place by its H, for an aspect; place:seat@40.7,-73.9 a point; place:jurisdiction@auto the register's candidate for each title), place:country@iso3166:SA (a country as a Place: nationality or country field), org:<H> (parent), org:Member@<H> (a membership with that role; use a role the archive already uses), org:employer@<H>, post:Governor / post:above@Governor / post:below@Governor (the rank ladder), post:hold@<H> and post:2017..2020@<H> (a person holds that Position, with dates), tag:diplomatic-mission (tag:no@id, tag:clear@id; `arch:` still reads), own:"share=85;from=2021-10-07;via=<event H>"@<asset H> (the entry owns it; `dir=by` the entry is owned by it; also count=, currency=, type=beneficial), evt:"role=involved"@<event H> (role organizer too; buyer or seller on a deal write the Ownership through it; evt:"name=..;date=..;place=..; amount=..;currency=.."@new makes an Event with the entry in it), kin:mother@<H> (the person is the entry's mother: any word of the archive's kinship rules; kin:"wife;from=1990"@<H> with dates), drop:rec@<record id> (remove a relationship record the entry is an end of), drop:evt@<event record id> (take the entry out of an event) and drop:<property>@<value>. Previews each entry's labels first, each with its Wikidata property code (`wd`) or `no_standard_code`. A fact (org, country, a post held, own, evt, kin) needs `source`, the id of any kept source of the archive (`sources` lists them, those the entry's records cite first); judgements need none. Every claim written carries `_meta.wd`. Writes only with confirm=true, and only when every label of every entry is ok; confirm only with the person's agreement.
