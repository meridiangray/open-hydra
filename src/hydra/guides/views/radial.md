# View: Radial

The archive's placement tree and its other relationships, drawn on a circle. For families, houses and networks. The grouped layout needs the live wiki; the static site draws the chord and the rings.

## 1. What the reader sees

- **Whole archive.** A chord diagram: every linked entry on one circle, tree by tree, each relationship a curve inside it. Three buttons switch the layout: Chord, Tree (rings: each tree out from its root, rings by distance, the other links as chords) and Groups.
- **Groups.** Arcs, not entries, round the circle. An entry is in the first arc that fits: its group (a house or branch from groups), the organization it is a member of, the arc most of its neighbours are in, its country, its type. An arc of one entry joins "Other". A ribbon between two arcs is as wide as the number of links between them. Links inside one arc start off (the Within groups chip), and so do links whose type is named nationality or citizenship (the Nationality chip; it appears only when the archive has such a link type). Clicking an arc lists its members in the column.
- **Chips over the chart**, one per family of link: Family (Family, Associate), Work and posts, Ownership and money, Places, Other. Family starts off when it is more than half the links in view, in the whole archive only.
- **Centred on one entry** (Centre on…, or the crosshair on a card): its relationships ring out from it, two steps deep by default and one to three by Depth. An entry with more links than the hub limit (12 by default) is drawn but not walked through, so one busy entry does not fill the screen.
- An entry in no tree appears only when the reader centres on it.
- Clicking a node opens its card in the column at the right: what it is placed under and over it, its links grouped by word, its archetypes, and icons to open its page or centre on it. Hovering lights its curves.
- The column's Filter hides entry types and link types; `wiki.yaml` `radial:` sets what starts hidden (`hide`, `hide_links`, `hub`, `depth`).

## 2. What it needs, in build order

1. **A tree.** The rings follow each entry's place in the tree: a body under its parent body, a holder under the body of their office, a child under a parent (Family words the archive's kinship rules know, such as father and mother).
2. **The other relationships as records.** Ownership, Directorship, Representation, Associate: each becomes a chord (`guide("views/shaping", "1")`).
3. **Groups** where the sources name houses, branches or parties (`guide("views/shaping", "9")`).
4. **Portraits and logos** (optional): linked by the person through `workflow/media`.

## 3. Where to find it in sources

- Genealogies and family histories: parent and child, spouses, with dates.
- Biographies: offices, memberships, business ties.
- Company records: owners and directors.

## 4. Make it rich

| Do | Changes on screen |
|---|---|
| Record Membership of a body for the people it holds | The Groups layout makes an arc of the body |
| Assign groups to houses and branches | Arcs named for them, first in the order |
| Record Ownership, Directorship and Associate ties next to Family | Ribbons between groups that are not only family |
| Give a dynasty's links their words (`relationship`) | Cards that group links as "father", "wife" |
| Add portraits for the people who matter | A face in the card |
| Keep `hide_links` to the types that really bury the rest | Fewer chips for the reader to flip |

## 5. Check

- `tree()`: who sits under whom.
- `view_check("radial", collection)` after `universe_build`:
  - `radial.unplaced` (info): entries in no tree. Record the relationship that places them, if a source states it.
  - `radial.hubs` (info): entries with more links than the hub limit.
  - `radial.hidden-links` (info): link types the view hides by default (`view_config`).
  - `radial.dominant-ribbon` (info): one ribbon in the grouped layout carries over half of the links between groups. Give its entries finer groups and record the other ties.
- Open `/radial` in each layout: the arcs are what the sources would call them, no ribbon swallows the rest.

## 6. Common faults

| Fault | Fix |
|---|---|
| A Family word the archive does not know | Use a word from the kinship rules; `view_check("panel")` lists unknown ones |
| Family direction reversed | The word describes the relative from the person's side |
| A relationship invented to pull an entry into the ring | Leave it unplaced |
| Everyone in one arc | Record the groups or memberships the sources state |
