# View: Links

Every relationship between the archive's entries, drawn as a graph. Found in the Org Chart, in its Links view (the View selector at the top). For arrows that run source to target with force layout, see the Graph (`guide("views/graph")`).

## 1. What the reader sees

- A box per entry, its type small above its name.
- Lines between them: solid for an entry's main parent, lighter for a second parent, sideways for other relationships, coloured by relationship type.
- The same filter column as the Org Chart and Radial.

## 2. What it needs, in build order

1. **Every relationship as a record:** Ownership, Membership, Directorship, Employment, Occupancy, Family, Representation, Associate. A relationship only described in `notes` draws nothing.
2. **Both ends as records.** A link to a name with no record (a red link) is not drawn. Write the record, or leave the red link on purpose.
3. **The right record for an ambiguous name.** When a name matches several records, the build asks which (`open_questions(kind="references")`).

## 3. Where to find it in sources

The same sources as the facts themselves: every sentence that says two entities are related ("owned by", "a subsidiary of", "his brother", "appointed by") is one relationship record.

## 4. Make it rich

| Do | Changes on screen |
|---|---|
| Record each tie as its own type | A different colour and label per type |
| Write the record for each red link a source describes | The box and its lines appear |
| Answer reference questions (`open_questions`) | An ambiguous name stops being left out |

The general practices are in `guide("views/shaping", "1")`.

## 5. Check

- `stubs()`: names with no record.
- `view_check("links", collection)` after `universe_build`:
  - `links.bare-names` (warning): links that name no record. Write the record or answer the reference question.
  - `links.isolated` (info): entries linked to nothing. Fine if no source relates them.

## 6. Common faults

| Fault | Fix |
|---|---|
| Two people in one body recorded as Associates | Only when the source says they are associates |
| A relationship written only in `notes` | A relationship record, with the note as its quote |
| An Event used to link its participants | Participants go in `involved`; the event is not a relationship between them |
