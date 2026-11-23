# Views

The wiki draws the archive in several views. Each needs particular records; this says which view suits which material. `views/shaping` says what to record so each view is rich, and what each practice changes on screen.

## 1. The views

| View | Shows | Needs most | Guide |
|---|---|---|---|
| Org Chart | bodies under bodies, each with its offices and their holders | bodies placed under parents; offices with their body; dated holders | `views/org` |
| Links | every relationship between entries, as a graph | relationships as records, every end a record | `views/links` |
| Radial | the placement tree as rings, chords or grouped arcs, other relationships as chords | entries placed in a tree; groups | `views/radial` |
| Graph | every relationship as an arrow, laid out by force | relationships as records, with the word on each | `views/graph` |
| Atlas | where entries are, over a map | geolinks at register places or stated coordinates | `views/map` |
| Timeline | lives, terms, stakes and events as bars on lanes, by year | dates on people and on their terms; open ends answered | `views/timeline` |
| Entry panel | each entry's own page: Family, Offices, Assets, Deals... | the right record type for each fact | `views/panel` |

## 2. Choosing a collection's views

`set_collection_views(collection, {"org": true, ...})` says which views a collection is prepared for (org, links, radial, map, timeline, graph). A view may be a handle instead of true: `{"graph": {"focus": "<entry id>", "depth": 2, "title": "Pollard"}}`; the spec's keys are focus, depth, edges, from, to, within and title, and nothing else. `title="..."` names the collection as readers see it, from its source's own title. Each handle is an icon on the Collections page. The entry panel applies to every entry and has no switch, but a task can add its steps with `views=["panel"]`.

- Offices, ministries, a company's officers: **org** (and **timeline** when the sources date the terms).
- Families and networks: **radial**, **graph** and **links**.
- Places, addresses, events at locations: **map**.
- Lives and careers with dates: **timeline**.

Only switch on a view the sources can feed. A view with no data to draw is noise.

**Which collection.** `collections()` gives each collection's title, description and views. Read them to find the one a job is about. When several fit and the person named none, ask which (`blocked`). A task adds the steps of every view the collection has switched on; pass `views=` to `task_new` (for example `views=["map"]`) to take only the blocks the job needs.

## 3. Checking a view

`view_check(view, collection)` after `universe_build` (views: org, links, radial, map, timeline, graph, panel). Each finding has a `code`, a `count`, examples and a `do`. `warning` findings fail the check; `info` findings are worth reading but pass. `view_config(collection)` shows what each view starts with hidden. Each finding's `do` points to the numbered practice in `guide("views/shaping")`.

## 4. Making a view rich

A view that passes its check can still be thin. Each view guide has a "Make it rich" section, and `views/shaping` has the practices behind them: relationships with both ends and their words, exact and marked dates, answered open ends, names in parts, ownership with shares and deals, one place per aspect with a primary, Features with archetypes, groups, portraits, and a handle per view.

## 5. link_image

The tool's full description, kept here so the tool list stays short.

Give entities an image or icon through a rule in hints.yaml (records never carry images). `image`: a local file (full path) or one already in .hydra/resources/. `kind`: "portrait", "thumb" (an icon) or "logo". Say which entities with `schema` (a type and its subtypes), `position`, `titled` (a title contains this regular expression) and/or `name`, all of which must hold; or `entity` (an H, a record id, or a title only one entry has; a shared title is refused with its Hs) for that one entry, which pins the rule to its records: a namesake never gets it and a rename keeps it. For one entry's picture, use `entity` and the kind it is to the entry: a company's logo is `logo`, not `portrait`. `credit` {author, licence, url} (and optionally licence_url) is written beside the image as its credit, shown under the picture on the page: give it for any image that is not the archive's own. Without `confirm` it only previews (and shows the credit as it will be written); call again with confirm=true once the person approves. One history step.
