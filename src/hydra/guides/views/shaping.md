# Shaping records for the views

What to record so the views are rich, and what each practice changes on screen. Every practice here is a record a kept source supports; none is decoration. `view_check` points at these numbered sections.

## 1. Relationships as records, with both ends

| Record | Changes on screen |
|---|---|
| A relationship record (Ownership, Membership, Directorship, Employment, Occupancy, Family, Associate, Representation) with both ends as records | An arrow in the Graph, a chord in the Radial, a card line in the Org Chart, a row in the entry panel |
| A name with no record | Nothing is drawn. Write the record (`stubs`) or leave it a red link on purpose |
| The word the source uses, in `relationship` on Family and Associate ("father", "wife", "handler") | The Graph labels the arrow with it, and the Selected card groups links by it. With none, the arrow carries the field's generic label |
| The specific record type when the source says what the tie is | A different colour per type in the Graph and Radial, and its own filter chip |

An Associate is the catch-all. Use it only for a tie the source states without saying more, and give it its word.

## 2. Dates: exact, and marked when approximate

- Write the date at the precision the source gives: `2019` for "in 2019", `2019-03` for "March 2019". Never `2019-01-01` for a bare year.
- When the source says circa, a decade, before, after or uncertain, write it that way through `save` or `amend_records` (`c. 1748`, `1950s`, `before 1800`, `after 1900`, `1748?`). The record keeps the date and its mark; a page says "c. 1748" and the Timeline draws a soft edge on that end.
- A start is never after its end. Dates that come from nowhere are never filled in.

On screen: the Timeline places a fact only by a date it can read. A date padded to a day claims a precision the source did not give. `timeline.approx-unmarked` lists starts on 1 January and ends on 31 December with no mark.

## 3. Open ends

A post, job or membership (Occupancy, Employment, Membership) with a start and no end is drawn fading three years past its start (when the start is within the last hundred years), with a `?` cap. The cap opens the cut-off question on the Review page.

- When a kept source dates the end, record `endDate`.
- When none does, the question is the person's: `open_ends` lists each with its candidate ends (the holder's death, the next holder's start in the same post, a dated event, another post that ended, a later date in the source text), and `answer` records the person's pick. A pick is kept as a judgement and drawn as an inferred end, never as the record's own `endDate`.
- "Still holds" runs the bar to today. "Unknown" keeps it fading, labelled end unknown.

Never choose an end for the person. `timeline.open-ends` counts the unanswered ones.

## 4. Names in parts

A Person with `firstName`, `middleName` and `lastName` gets its lead written from them ("Yitzhak Shamir"), while the page title stays the archive's own name. A first name alone is not a name: for a one-word title the title is taken as the surname. Add the parts the source states, as the source states them.

The lead also reads `birthDate`, `deathDate`, `birthPlace` (only while living), `nationality` (as "Israeli") and up to three offices by rank. A person with none of these gets a bare lead. Dates are section 2.

## 5. Ownership with its share and its deal

- Every Ownership takes `percentage` as a number when a source states it ("51"), plus `startDate`, `endDate` and `status` as the source gives them. The Owners table shows a share bar and the recorded shares total.
- A share nobody states stays empty. The table then says "not recorded". Do not split a total evenly.
- A deal is an Event with `date`, `amount`, `currency` and a `description`. Put the Event's id in `transaction` on each Ownership and Representation of the deal. The Deals button and the deal's own page then list who owns what and who acted for whom.
- `involved` on the Event takes the participants of an event that is not a deal. Participants are not owners.
- `asset` is a Company, RealEstate, Vessel, Airplane or Asset, never a person or organization.

`panel.ownership-no-share` and `panel.deal-no-parties` list what is missing.

## 6. Places: one place for each aspect, and a primary

- Each aspect of an entry is its own GeoLink: a person's born, residence and died; a company's seat; an office's home and jurisdiction. `geo_aspects(entity)` lists the aspects with what fills them.
- A place is a register place (`{"register": key}` from `geo_resolve`), or a point the source states (`{"point": [lon, lat]}`, longitude first). Not a box.
- The primary is the place the entry is drawn by. Each type has its own order of aspects: a company's or public body's seat, a position's posting, a vessel's base, an event's place, a Feature's own shape. A person has no primary by default: their born place is kept and shown in the card, and the person may choose one with `set_primary`. Never choose a primary from a name.
- An entry known only by a country is drawn at the country's outline when it is a national body, and starts hidden when it is any other type.

On screen: the primary is where the dot or shape is drawn, and the others are lighter, in the entry's chips by aspect. `map.no-primary` lists entries that have places and no primary.

## 7. Features and their archetype

A Feature is a drawn shape: a point, a line or an area. `draw_feature` draws one at an aspect of an entry (or makes a new entry), marked `precision: drawn`. Pass an `archetype` that carries a geometry (airfield, port, embassy, road) so the shape comes out as the right kind. A plain point is the default for a new place.

- An archetype gives the Feature its icon and colour on the Atlas, the Graph and the Filter column. A Feature that fits none is drawn plain.
- `tags(entry)` shows which archetypes an entry fits and why. A person confirms or rejects a fit on the Review page. Never invent an archetype to colour a shape.
- To change a place, move it (`move_feature`), or redraw it only when its shape was wrong.

`map.feature-no-archetype` lists them.

## 8. Contexts

A context is a layer of boundaries (districts, a province map) from a package the archive carries. It is drawn quietly under the entries and a card names the place it lies in. Packages are installed per archive, and installing one is the person's decision: say which layer would help and stop. `map.context-available` lists the layers of installed packages that this archive does not use.

## 9. Groups, hubs and what drowns the rest

- A group (a house, a branch) in groups gives the Radial's grouped mode an arc for it. Without one, entries fall into an arc by their organization, then their neighbours, then their country, then their type.
- A hub with more than about 25 links makes the Graph a hairball around it. Give the collection a handle that focuses on a neighbourhood (section 11) and record the specific link types, so the chips can separate them.
- One ribbon in the grouped Radial that carries over half of the links between groups hides the rest. The usual cause is one group holding most entries, or one link type that is most links. Give those entries a finer group, and record the other relationships the sources state.

`graph.hairball` and `radial.dominant-ribbon` list them.

## 10. Portraits, logos and Wikidata codes

- `link_image` gives a portrait, an icon or a logo through a rule; a person's portrait shows in the Radial, the Graph's Selected card and the entry page. Give a `credit` for any image that is not the archive's own.
- `label` writes each claim with its Wikidata code (`_meta.wd`); never write one by hand. A coded claim is what lets a view and Compare read the same fact.
- Icons and colours of types and links come from `symbology` and `set_symbology`, not from the records.

## 11. Collection view handles: a recipe per view

`set_collection_views(collection, {view: spec})` gives a collection a handle for each view; a spec has `focus` (an entry id), `depth`, `edges` (a list of relationship types), `from`, `to`, `within` and `title`, and nothing else. A view may take a list of specs, one handle each. Each handle is an icon on the Collections page.

| View | A good handle | What it honours |
|---|---|---|
| Graph | `focus` on the collection's best-connected entry, `depth: 2`; `edges` when one type is most of the links | focus, depth (to 3), edges |
| Timeline | `focus` on a person or body, `edges: [life, Occupancy]`, `from`/`to` for the era | focus, depth (to 2), edges (fact kinds: life, Event, and the link types), from, to |
| Radial | `focus` on the head of the tree, `depth: 2` | focus, depth (to 3), edges |
| Atlas | `focus` on the entry to open on | focus |
| Org chart | `focus` on a body, to open the tree that holds it | focus |

Find the focus with `find_entities` and use the collection's own title (`title`), taken from its source. A focus that names no entry is reported by `view_check` as `view-spec`.
