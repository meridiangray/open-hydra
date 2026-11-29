# Identity and scope

One record per real entity, how to tell whether it already exists, and why it shows or not.

## 1. One entity, one record

- Name it as the source does, in full ("Robert J. Kerr"). Other full names go in `alias`; short or partial ones ("Kerr", "Bobby") in `weakAlias`.
- Never add a disambiguator to a name ("(son of ...)", "#2"). Two people with one name are two records.
- An entity needs a proper name or an identifier. A description is not one.

## 2. Does it exist already?

1. `find_entities(query)` before naming any entity. Each hit has its H, keys and the facts that tell it apart.
2. Same entity only when its dates, parents or posts agree with your source. Then write its exact name in links, and pin your record with `"upstream": ["<its H>"]`.
3. Unsure: make a new record. The build asks the person whether the two are one (`open_questions`). A wrong merge is much harder to undo than a missed one.
4. Inside one source a short form ("Mr. Clark", "Tom Scott", "the Central", "Standard") refers to an entity the source itself names, and the passage is the evidence. It is the same entity when the page, or failing that the chapter, names exactly one candidate whose full name contains it. Two candidates (two Rockefellers on the page) is a question for the person, never a merge. `links_sweep` applies this rule and keeps both sentences with the merge.

## 3. Outside ids

- An id another system gave (a Wikidata QID, an LEI, an IMO number) goes in `upstream` as `namespace:key` (`wikidata:Q57340`), exactly as the source writes it. `keys()` lists the namespaces this archive accepts.
- Only an id the source or the person gives for this exact entity. Never guess one from a name or a search.
- Check it first: `fetch_source` the id's own page and compare name, dates and type.
- Records holding one key become one entity. A wrong key is a wrong merge.

## 4. Red links and stubs

`stubs()` lists names that links hold but no record has. For each: write the record if a source describes it, or leave the red link on purpose. `graduate_stub` makes a bare entity only when the person asks for one.

## 5. Scope

If the archive has seed collections (`scope()`), only what the seeds reach through relationships is listed: family, memberships, offices, ownership, boards, deals. Everything else is context, kept but not listed.

- An entity you researched that comes out as context is missing the relationship that ties it in. Record that relationship if a source states it.
- `set_scope` only with the person's agreement, as a last resort.
