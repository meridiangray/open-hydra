# View: Entry panel

Each entry's page groups its sections under buttons below the lead. Every entry has one; it shows what that entry's records support.

## 1. What the reader sees

- **The lead.** A sentence the wiki writes from the records, then the entry's `description`. For a person: the name (from `firstName`, `middleName`, `lastName` when held), the life in brackets from `birthDate` and `deathDate` (the birth place only while living), "is an Israeli national" from `nationality`, the offices they held (up to three, by rank, with years and a "N offices in all" link), and "son of" the parents the Family records give. For an office: its body and who held it, since when and last. For a body: what kind it is, its country and how many positions it has.
- **The infobox**, beside it.
- **A row of buttons**, each shown only when it has something, with a count: Family, Offices, Assets (Owners on an asset), Deals, Organizations, Timeline, Connections, As recorded. The choice is remembered from page to page. A section anchor such as `#owners` opens its button.
- **Owners.** On an asset, a table of owners with a share bar and percentage, status, period and the deal; recorded shares are totalled when there are several. A share nobody recorded reads "not recorded".
- **Deals.** An owner's or asset's deals with date and price; a deal's own page says who acted for whom, in what capacity, and who owns what in it.
- **References**, always below: every footnote with its source, page and quote, then external links and categories.

## 2. What it needs

| Button | Fed by |
|---|---|
| Family | Family records with words the archive's kinship rules know |
| Offices | Position + Occupancy, with dates |
| Assets / Owners | Ownership whose `asset` is a Company, RealEstate, Vessel, Airplane or Asset; `percentage` for the share |
| Deals | Events linked from Ownership or Representation `transaction`; text in `description` |
| Organizations | Membership, Directorship, Employment |
| Timeline | dates (`guide("views/timeline")`): a life bar from birth to death with the person's terms, and a dated list |
| Connections | other relationships, and pages that mention the entry |
| As recorded | the records' `notes`, verbatim |

`guide("fields")` has the full fact-to-record table.

## 3. Where to find it in sources

Biographies for names, lives and offices; filings and press for stakes and deals with their shares and prices; the source's own sentences for every footnote quote.

## 4. Make it rich

| Do | Changes on screen |
|---|---|
| Name parts on every Person (`firstName`, `lastName`) | The lead's name and "son of" read as a sentence |
| `birthDate`, `deathDate` and `nationality` | Lifespan and "is an Israeli national" in the lead |
| One Position and one Occupancy per office, with dates | "served as ..." in the lead, and the Offices button |
| `percentage` and `transaction` on each Ownership (`guide("views/shaping", "5")`) | A share bar and the deal's link in Owners; a deal page that lists its parties |
| Each deal as an Event with `date`, `amount`, `currency` | The Deals button and the price row |
| A `cite` for each record with the quote and page | A footnote that shows the source's words |
| A portrait or logo (`link_image`) | An image for the entry on its page |

## 5. Check

- `view_check("panel", collection)` after `universe_build`:
  - `panel.family-unknown-word` (warning): a Family word the archive does not read. Use a known one.
  - `panel.ownership-non-asset` (warning): an Ownership whose asset is a person or organization. An asset type, or another relationship.
  - `panel.event-summary` (warning): event text in `summary`. Move it to `description`.
  - `panel.ownership-no-share` (info): Ownership with no `percentage`. Add it when a source gives it.
  - `panel.deal-no-parties` (info): a priced Event that no Ownership or Representation names in `transaction`.
- `read_page(entity)`: the lead says what it is, each fact is under its button, each footnote quotes the source.

## 6. Common faults

| Fault | Fix |
|---|---|
| Sourcing talk or caveats in `description` | Plain description; quotes in `notes`, caveats in `status` |
| A fact only in `notes` | A field or a relationship record, with the note as its quote |
| A share split evenly among owners | Leave it empty; the table says "not recorded" |
| Negotiators recorded as owners | A Representation on the deal; `involved` for the rest |
