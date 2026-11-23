# View: Org Chart

Bodies drawn under the bodies they belong to, each card listing its offices and who held them. For governments, ministries, companies and their officers.

## 1. What the reader sees

- A tree of cards, top down. A card is a body (a ministry, a department, a company, a unit), or a person with entries placed under them.
- On each card: its offices, each with a rank icon, the number of holders, and the latest three holders with their years. A current holder is marked.
- A View selector at the top switches Bodies to Links, which draws every relationship instead (`guide("views/links")`); a Tree selector picks which tree to show, with Expand all, Collapse and Find. A click on a card shows it in the column.
- The column on the right filters by type, link type, collection and group, and shows the selected entry.

## 2. What it needs, in build order

1. **Bodies.** One record per body the sources name, of the most specific type (PublicBody, Company, Organization).
2. **Where each body sits.** A Membership: `member` = the smaller body, `organization` = the larger, `role` in the source's words (unit, branch, affiliate) or none. Never a person's rank.
3. **Offices.** One Position per named office ("Minister of Finance"), with `organization` = its body.
4. **Holders.** One Occupancy per person per office: `holder`, `post`, `startDate`, `endDate` as stated. A job with an employer and no named office is an Employment.
5. **Ranks.** The archive's rank ladder places titles (`positions()`), and role rules give the icons (`badges()`). Never change a title to fit; propose `set_positions` to the person.

## 3. Where to find it in sources

- Official sites: "about", "structure", "leadership", "our board" pages.
- Government gazettes and decrees: appointments with dates.
- Annual reports and filings: directors and officers, subsidiaries.
- Encyclopedia lists of office holders: a lead to the sources they cite.

## 4. Make it rich

| Do | Changes on screen |
|---|---|
| A Membership for each body under its parent | The body sits under its parent, not as its own tree |
| One Position per office with `organization` | A row on the body's card, with a rank icon |
| An Occupancy per holder with `startDate` and `endDate` | The latest three holders with years, and the current one marked |
| A portrait for holders (`link_image`) | The holder's avatar shows the face |
| A handle with `focus` on a body | The chart opens on the tree that holds it |

## 5. Check

- `tree(kind="PublicBody")` (or the body's type): each body under the right parent.
- `view_check("org", collection)` after `universe_build`:
  - `org.post-no-org` (warning): an office with no body. Add `organization`.
  - `org.undated-tenure` (warning): a holder with no dates. Add them if a source gives them; otherwise accept it with a reason.
  - `org.body-no-parent` (info): a body at the top. Fine if no source names its parent.
  - `org.unranked-roles`, `org.post-no-badge` (info): titles with no rank or icon. Report them.

## 6. Common faults

| Fault | Fix |
|---|---|
| A unit given a person's rank ("member") | Membership role unit, branch or affiliate |
| One Position for several offices | One per office, named as the source names it |
| A holder linked straight to the body, with the title only in `role` | Position + Occupancy, when the source names an office |
| Holders of one office as one record | One Occupancy per holder |
