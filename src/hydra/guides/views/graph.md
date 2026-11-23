# View: Graph

The archive's relationships as arrows, laid out by force: connected entries pull together. For networks of people, bodies and assets. Only in the live wiki and the desktop app; the static site has no Graph.

## 1. What the reader sees

- A circle per entry, with its type's icon inside, sized by how many links it has. Its colour is its best-fitting archetype's; an entry that fits none takes a tint for people, organizations or other things.
- An arrow per relationship, running from the entry that holds the record to the other end (a member to the organization, an employee to the employer, an owner to the asset, a person to a relative), coloured by its link type. Its label, the word that end's page uses ("father", "Position occupied"), shows when the arrow is lit by hovering an end, and in its tooltip.
- Several links between the same two entries bow apart. A former entry (one with an end or death date) is drawn faded.
- Labels show for the busiest entries first and only where they do not land on another; the entry under the pointer, and its neighbours, always show.
- Hover lights an entry, its links and their labels, and dims the rest. A click selects it in the column at the right, where the card groups its links by direction and word. Ctrl or middle click opens its page. Dragging pins an entry (its circle turns dashed); a double click lets it go.
- A bar of chips, one per link type in the set, switches a type on or off. A type that is more than half of all the links (Family in a dynasty) starts off when the whole archive is drawn; with one entry in focus every type starts on.
- The whole archive: the largest connected group, its first 300 entries counted out from the busiest. With a focus (Focus on…, or the crosshair on a card): that entry and what it links to, one to three links deep.
- The column has Filter (types, archetypes, collections, groups, link kinds), Features and Selected.

## 2. What it needs, in build order

1. **Relationships as records with both ends as records.** An arrow exists only for a record that links two entries (`guide("views/shaping", "1")`). A name with no record, or a link only in `notes`, draws nothing.
2. **The word on the arrow.** Family and Associate take `relationship` ("father", "handler"). Without it the arrow carries the field's generic label.
3. **Entries that are connected.** An entry with no link is not in the Graph at all.
4. **Archetypes and symbology** (optional): they give the circles their colour and icon (`guide("views/shaping", "7")`).

## 3. Where to find it in sources

The same sentences as the facts: "owned by", "a subsidiary of", "his brother", "appointed by", "handled by". One record per sentence, written as the source words it.

## 4. Make it rich

| Do | Changes on screen |
|---|---|
| Record every tie a source states as its own type, not all as Associate | Colours and chips that separate ownership from membership from family |
| Give Family and Associate their `relationship` word | Arrows that read "father" and "handler", not a field label |
| Give a hub a neighbourhood handle (`set_collection_views`: `focus`, `depth`) | The collection opens on a readable neighbourhood, not on the hairball |
| Group the collection by `groups` and keep archetypes accurate | Circles coloured by kind, so clusters read at a glance |
| Add portraits to the people who matter (`link_image`) | The Selected card shows a face |

`neighbors(entry, depth)` shows what the Graph would draw around an entry.

## 5. Check

- `view_check("graph", collection)` after `universe_build`:
  - `graph.hairball` (info): the first view is a hairball: a connected group of over 300 entries (only 300 are drawn), or entries with over 25 links. Open on a neighbourhood instead.
  - `graph.untyped-links` (info): Family or Associate links with no `relationship` word.
- Open `/graph` and a handle: the arrows run the right way, the labels read as words, no entry hangs apart that a source links.

## 6. Common faults

| Fault | Fix |
|---|---|
| Everything an Associate | The specific record type the source states |
| An arrow the wrong way round | Family words describe the relative from the person's side; an owner is `owner`, the thing owned is `asset` |
| A family that drowns the other links | It starts off when over half; record the other ties, and use `edges` in a handle |
| An entry missing from the whole-archive view | Only the largest group's first 300 are drawn; focus on it |
