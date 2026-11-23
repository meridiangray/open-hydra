# Drawing places

When a source describes a shape, not a town: an airfield, an embassy, a pipeline's route.

## 1. Which tool

| The source gives | Do |
|---|---|
| A town, region or country by name | `site` with `{"register": key}` from `geo_resolve` (`guide("workflow/places")`) |
| One point (an embassy, a gate) | `draw_feature` with an archetype that is a point |
| An outline or a route | `draw_feature` with an archetype that is an area or a line |
| A shape that is wrong | Move it (section 4), or delete and redraw it |
| A shape that is too detailed | `transform_geometry(feature, "simplify", {"metres": n})` |

## 2. Archetypes

An archetype says what a drawn place is: airfield, military-base, campus, embassy, palace, port, prison, border-crossing, pipeline, road. Each carries a geometry kind (point, line or area) and the type of entry it makes.

- **Do:** pass `archetype`. Without one, pass `kind`: `point`, `line` or `area`.
- **Stop:** the archetype does not allow your geometry. A new location is a point unless the archetype is an area or a line. Never box a point.

## 3. Draw

1. **Do:** `draw_feature(geometry, archetype, entity | new, name, aspect)`. Points are `[longitude, latitude]`. `entity` sites it at an existing entry; `new` makes one of the archetype's type.
2. **Done:** the preview shows the lines it would write, any warnings and the OSM tag. Show it to the person, or confirm when `draw_feature` is in the task's `authorized`.
3. **Do:** `confirm=true`. The feature is saved with `precision: drawn`: its shape is a reading of the source, not a survey.
4. **Stop:** you would draw from a name or a picture, not from a stated place or coordinates.

## 4. Move or redraw

| Case | Do |
|---|---|
| The shape is right, the place is off by a known distance | `move_feature(entity or feature, delta_m=[east_m, north_m])` |
| A source gives the correct position | `move_feature(entity or feature, geometry)` |
| The shape itself is wrong | `delete_feature(feature)`, then draw again |

Moving an entry's own drawn shape redraws it in place: same feature, same geolinks. A point or shape read from a source is never touched: the entry gets its own point at the new spot, that becomes its place, and the old one stays in history (the geo link record is not kept). Register countries and regions are not moved. `delete_feature` removes a drawn shape and the geolinks that use it, and only drawn ones. All three preview, and are the person's to agree unless the task's `authorized` names them.

## 5. Contexts

`geo_contexts()` lists the reference layers (countries, regions, districts, bases) the archive can place against. `geo_resolve(point=...)` says which places hold a point. A drawn place is an entry's own place, not a context.

## 6. Check

`geo_locate(entity)` shows the place and how it was chosen. After `universe_build`, `view_check("map")`.

## 7. site

The tool's full description, kept here so the tool list stays short.

Say where an entity is: [{entity, location, role?, startDate?, endDate?, primary?, precision?, radius?, sources?, notes?, pages?, locator?, name?}]. `location`, the simplest true form: {"place": …}, {"feature": …}, {"entity": …} or {"address": …} (an existing entity, by H, key, record id or title); {"osm": "way/123"} (the geometry holding that key; with a "geometry" too, a new one holding it); {"point": [lon, lat], "precision"?: "exact"|"approximate"|"area", "radius"?: metres}; {"bbox": [west, south, east, north]}; {"geometry": GeoJSON}; {"register": key from geo_resolve} or {"register": {"point": [lon, lat], "level": "adm1"|"adm2"| "settlement"}} (the region, district or town holding the point) or {"register": {"name": …, "scope": key, "level"?: …}} (only when one place fits): the archive's Place with that key, made when missing (name, kind, keys, country, the Place holding it); its outline comes from the register. `precision` ("exact"|"approximate"|"area") and `radius` (metres) may sit inside `location` or at top level of the item. `startDate`/`endDate` are checked as valid dates; `sources` (kept source IDs) resolves URLs onto `GeoLink.sourceUrl` and writes `citations.jsonl` rows on confirm, and `notes` are checked verbatim against those sources' text. Points are [longitude, latitude]. `role` from geo.yaml (footprint, boundary, building, grounds, entrance, access, location, seat, jurisdiction, base, route, residence, born, died, buried, event, label); left out, the first its type is drawn by. `primary: true` makes it one of the places the entity is drawn by first. Never put an OSM id or a geometry on the entity itself: this writes a Feature and a GeoLink. Preview shows the records, the checks and the primary place before; call again with confirm=true once the person agrees. Linking the same thing again replaces it.

## 8. draw_feature

The tool's full description, kept here so the tool list stays short.

Draw a place the way the Atlas's + Feature does: a Feature (`geometry`, GeoJSON [lon, lat]; precision `drawn`; the archetype's OSM tag) and a GeoLink at `aspect`. Say what it is with an `archetype` id of the archive's archetypes.yaml that carries a geometry (airfield, military-base, campus, embassy, palace, port, prison, border-crossing, pipeline, road: Point, LineString or Polygon as it says; Multi* only where it allows), or `kind` point | line | area for a plain one. Site it at an existing entry (`entity`: H, key, record id or title) or make a new one of the archetype's schema (`new`: {"name": …, "schema"?: …}). `name` names the Feature (the entry's title when left out); `aspect` is a role of geo.yaml (the archetype's, else the type's first). A new location is a point unless the archetype is an area or line: never box a point. Preview shows the lines, warnings and the OSM tag; call again with confirm=true once the person agrees.
