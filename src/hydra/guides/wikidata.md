# Wikidata questions

How to answer the Wikidata questions a run's pass asked, when the person turned Answer questions on.

## 1. When you answer

- Only when the task's `authorized` names `wikidata_decide`. Otherwise the questions are the person's: skip the step and say they wait.
- Only the questions `wikidata_sweep` asked for the run's collections (their ids are in its `asked`).
- One question at a time: `wikidata_decide(id)` shows the candidates as Wikidata gave them (label, description, other names) and what the archive says (dates, country, posts).

## 2. Read the source first

1. Find the entity's kept sentences: `get_records` on its record, then `read_source` on the sources it cites.
2. Note what the source states: dates (born, died, founded), places, posts and roles, the people and bodies it is tied to.
3. A name is never proof. The one item named exactly so is still a question until its facts agree.

## 3. Accept, reject or leave

- **Accept** a candidate when its label, description and facts fit what the source says, and nothing the source says contradicts it. `wikidata_decide(id, verdict="accept", qid="Q…", quote="…", source="…", confirm=true)`.
- **Reject** every candidate when none fits: wrong century, wrong country, wrong kind (a ship for a person), a role the source rules out. `verdict="reject"` with the quote that rules them out. The entity is not offered for matching again.
- **Leave** it open only when the evidence is split: two candidates fit equally, or the source says too little to tell. `verdict="leave"` with `note` saying what is missing. Nothing is written; the person decides.

Do: give `quote` word for word from `read_source` and its `source` id. The answer keeps the candidates' facts beside your quote, so the person can check it on the Review page.
Done: each question is accepted, rejected or left, with counts in the step's result and the left ones by name.
Stop: the source names two people of that name, or the candidate's description is empty and the source states no date or place. Leave it.

## 4. Taking an answer back

An answer stays on the Review page with its basis. The person reopens it there, or `wikidata_purge` starts the entity over (the person's call, never yours).
