# View: Timeline

The archive's dated facts as bars on lanes, by year: lives, terms of office, jobs, memberships, stakes and events. Only in the live wiki and the desktop app; the static site has no Timeline. Each entry's page has its own Timeline button too (`guide("views/panel")`).

## 1. What the reader sees

- **Lanes.** One lane per entry by default; buttons switch a lane to mean an entry type, a collection, or a post (an office, with its holders in turn, nested under its body). The busiest 48 lanes are kept, and with a focus its neighbourhood comes first.
- **Bars.** A life runs from birth to death. A person born within the last hundred years with no death date runs on to today; one born earlier with no death is a point. A term, job, membership or stake runs from `startDate` to `endDate`, or over the period its `date` names. Family and Associate carry no period and are not drawn. A bar is coloured by its kind and labelled with the post, employer or entry.
- **Soft edges.** A date a record marks approximate (circa, a decade, before, after, uncertain) keeps a soft edge on that end.
- **Open ends.** A post, job or membership with a start and no end is drawn fading three years past its start, ending in a `?`. The `?` opens the cut-off question on the Review page. When the person has answered, an inferred end is drawn to that date with its basis in the tooltip, "still holds" runs to today, and "unknown" stays faded and says end unknown.
- **Events lane.** Along the top: every dated Event, and every single-date fact (an arrest, a signing) as a dot, up to 200. Click a dot and it is pinned: a line runs across every lane with its label. Pins are kept in the address and in the browser.
- **Chips.** Lives, Events, and one per link type with dated records. A chip switches a kind on or off.
- **Moving about.** The wheel scrolls the lanes, Ctrl and the wheel zooms, a drag pans; +, − and Fit. The window is kept in the address as `from` and `to` years. Focus on… keeps one entry and what it links to. Clicking a bar selects its entry in the column at the right; Ctrl or middle click opens its page.

## 2. What it needs, in build order

1. **People's dates:** `birthDate`, `deathDate`.
2. **Terms:** `startDate`, `endDate` on Occupancy (offices), Employment, Directorship, Membership, and on Ownership (stakes), GeoLink.
3. **Bodies' dates:** `incorporationDate`, `dissolutionDate` (also `foundingDate`, `buildDate`) where the source gives them.
4. **Events:** `date`, or `startDate` and `endDate`.
5. **Approximate marks** where the source is vague (`guide("views/shaping", "2")`).

All exactly as the source gives them: `2019`, `2019-03`, `2019-03-14`, `c. 1748`, `before 1800`, `1950s`, written through `save` or `amend_records`, which keep the date and its mark. Never filled in.

## 2b. Answering open ends

`open_ends` lists each open end with its candidates. You may answer one only when the person's request delegates it explicitly ("deal with the open ends"), and then only with a sentence you read in a source: "still holds" when it states the holder is in post now, or an end date when it states one. Quote the sentence, and preview each `answer`. Without that delegation, propose the answer and its quote, mark the step `blocked`, and let the person choose. A candidate list is not a source: never answer from it alone. `guide("rules")` section 2b has the rule.

## 3. Where to find it in sources

- Biographies and obituaries: births, deaths, appointments.
- Gazettes and press releases: appointment and resignation dates.
- Company filings: appointment and resignation of directors, incorporation and dissolution.
- Deal reports: the date of each deal, as an Event.

## 4. Make it rich

| Do | Changes on screen |
|---|---|
| Date both ends of every term the source dates | A bar with a start and an end, not a fading `?` |
| Leave an undated end empty, and let the person answer the cut-off question (`open_ends`, `answer`) | The `?` becomes an inferred end, or "still holds" runs to today |
| Mark circa, decade, before and after dates | A soft edge, and "c. 1748" on pages |
| Record each deal as an Event with a date | A dot on the Events lane that can be pinned across the lanes |
| Record `deathDate` and `dissolutionDate` | A life ends at death and a body at dissolution, not at today |
| Give each collection a handle (`focus`, `edges`, `from`, `to`) | It opens on one era or one person, not the whole span |

## 5. Check

`view_check("timeline", collection)` after `universe_build`:

- `timeline.unparsed-dates` (warning): a date the wiki cannot read. Write it in one of the forms above.
- `timeline.open-ends` (info): terms with a start and no end, not yet answered. Add the end if a source dates it; otherwise it is the person's call.
- `timeline.approx-unmarked` (info): a start on 1 January or an end on 31 December with no approximate mark. Write the bare year, or mark it approximate.
- `timeline.people-undated` (info): people with no year at all.
- `timeline.end-without-start` (info): a term with an end and no start. Fine when the source gives only the end.

Then open `/timeline`: the lanes you expect, bars where the sources say, a `?` only where a source is silent.

## 6. Common faults

| Fault | Fix |
|---|---|
| "In 2019" written as `2019-01-01` | `2019` |
| A guessed start date | Leave it out |
| A start after the end | Recheck the source; a start is never after its end |
| An office held "to date" given an invented end | No end; the cut-off question is the person's |
| An event's date written in `notes` only | `date` on an Event |
