# View: Atlas

Where the archive's entries are, drawn over a map kept on this machine. Only in the live wiki and the desktop app; the static site has no Atlas.

## 1. What the reader sees

- An entry with a place of its own: drawn there, as a point (a ring), a line or an area filled lightly. Its primary place is drawn stronger and its other places lighter. An approximate place is drawn as the circle it stands for, dashed.
- An entry known only by its country: a national body (a ministry, a state fund) is drawn at its country's outline, shaded by how many entries it holds. Other entries known only by a country start hidden: the column's "Known only by a country" has National bodies on and Others off.
- Offices (Positions) start hidden: an office's `country` says whose office it is, not where it is. Entry types that `wiki.yaml` `map: hide:` lists start hidden too.
- A person has no primary place by default. Their places (born, residence) are kept and shown on their card; they are drawn when someone chooses one with `set_primary`.
- Towns are drawn as circles, regions and districts as their outlines. A geographic context from a package (district boundaries) is drawn quietly under the entries.
- Click an entry: its card in the column lists its places as chips by aspect (home, posting, seat, jurisdiction, born...). A chip flies the map there. A star on a place makes it the main one. A place can be added from the register or by clicking the map, previewed before it is written.
- On the card, Move shifts an entry's own point or shape; Edit shape redraws a line or area. Alt+drag, or a long press on a selected point, is the same Move. The + Feature chip draws a new place of an archetype.
- The column has Features (the entries on the map, each with its place and role), Filter (types, archetypes, collections, groups, and the basemap's layers) and Selected.

## 2. What it needs, in build order

1. **A stated place.** A kept source says where the entry is: an address, a town, a region, or coordinates.
2. **The place, from the register.** A town, city, region or district is a shared Place: `geo_resolve(name, scope)` gives its key. A city and the region of the same name are two places.
3. **A geo link.** `site([{entity, location: {"register": key}, role, sources, notes}])`. Coordinates only when the source states them: `{"point": [lon, lat], "precision": "approximate"}` (longitude first).
4. **The role:** seat (headquarters), location, residence, born, died, buried, base (a vessel's port), event, jurisdiction (the area an office governs), and the others in the archive's geo rules. With dates when stated.
5. **A primary** where the entry has several places and none is the type's first role (`guide("views/shaping", "6")`).

## 3. Where to find it in sources

- "Headquartered in", "based in", "registered in", an address on an official site.
- Birth and death places in biographies.
- An encyclopedia's or Wikidata's coordinates, quoted with the source.

## 4. Make it rich

| Do | Changes on screen |
|---|---|
| One geo link per aspect (seat, jurisdiction, born) with `geo_aspects` to see which are filled | Chips on the card, and the right place for each use |
| `set_primary` for an entry whose type has no default place, when a source makes it clear | The entry is drawn at all (a person, an entry with only a residence) |
| `draw_feature` with an `archetype` for a base, port, road or building | A shape with its icon and colour, not a bare point |
| Move (`move_feature`) a point or shape that is in the wrong place | The entry gets its own point or shape at the right spot; a register place it was linked to stays a place |
| A package with a geographic context, where the person adds one | Boundaries drawn under the entries, and each place named by what it lies in |
| A handle with `focus` | The Atlas opens on that entry |

## 5. Check

- `geo_report(include_entities=true)`: placed, known only by a country, unplaced, and `place_reference_items` (birth places and addresses written as text, not yet linked).
- `view_check("map", collection)` after `universe_build`:
  - `map.place-references` (warning): a place written as text and not linked. Link it with `site`.
  - `map.no-place` (warning): an entry of a type that should have a place, with none.
  - `map.geo-findings` (warning): a geo link the geo rules reject (wrong shape for its role, a bad geometry).
  - `map.no-primary` (info): entries with places of their own and no primary, so they are drawn nowhere.
  - `map.feature-no-archetype` (info): drawn shapes that fit no archetype.
  - `map.context-available` (info): context layers in installed packages that this archive does not use. Installing is the person's call.
  - `map.country-only-hidden`, `map.hidden-by-default`, `map.no-geo` (info).
- `geo_locate(entity)` on a few: the right country, the right town.

## 6. Common faults

| Fault | Fix |
|---|---|
| Coordinates or an OSM id written on the entity's record | Use `site` |
| Latitude and longitude swapped | `[longitude, latitude]`; `geo_locate` shows the wrong country |
| A city linked to its region | The settlement-level place, unless the source says region |
| An entry placed by its name or its owner's nationality | Only what a source states |
| A new place drawn as a box | A point; the person chooses outlines later |
| A person's birth place made their primary to get them on the map | Leave it a place; `set_primary` only when a source makes it the place they are at |
