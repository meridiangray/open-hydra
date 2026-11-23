# Rules

The rules every workflow follows, and when to stop and ask the person.

## 1. Never broken

1. **Quote exactly.** `notes` holds sentences copied word for word from a source you read with `read_source` or `read_file`. Never your own words; never a search snippet or a browsing tool's summary. `check_records` refuses a note that is not in the record's sources.
2. **Only what the source states.** No guessed dates, no worked-out percentages, no entity made from a description ("his yacht", "the consortium"), no place from a name or a nationality.
3. **A name is not proof.** Two records with one name stay two until a key, an `upstream` pin or the person's answer makes them one.
4. **Preview, then confirm.** Every tool with `confirm` previews first. Show the person the preview and confirm only after they agree. The exception: tools listed in your task's `authorized`, which the person agreed to when the task was made. Even then, read every preview's warnings first.
5. **One archive.** Only the folder the person gave you, as `archive` on every call.
6. **No hand edits.** Change the archive only through the tools.
7. **One writer at a time.** Another session may hold the archive. A write that answers "busy" waits for it: call once more, then tell the person.
8. **Facts about an entity carry their Wikidata code.** A label records `_meta.wd` with each claim; never write one by hand (`guide("labelling")`).

## 2. Stop and ask the person when

- Two candidates fit (two entities for a name, two places for a place name) and the source does not say which.
- A fact rests on one source that is anonymous, unsourced or an aggregator.
- You would record a legal claim: fraud, sanctions, coercion, hidden ownership.
- A merge, split, scope change or rules change would affect entries already in the archive.
- A key you are adding already belongs to another entity (`check_records` warns `keyed`).
- The build reports errors, or the archive is not where it was.

Mark the step `blocked` with the question as its `reason`, and tell the person.

## 2b. Open ends

An open end is a post, job or membership with a start and no end. Whether it still holds, or ended on a date, is the person's call.

- **The request delegates it** explicitly ("deal with the open ends"): answer "still holds", or give an end date, only when a source you read states it, with the sentence quoted in the answer. Preview each `answer` and say what you picked and why.
- **Otherwise:** propose the answer with the quoted sentence, mark the step `blocked`, and wait for the person.
- No source statement: leave it open, whoever asks.

## 3. How to report

- A step's `result` is what you found, short and countable: "12 records saved to governors", "3 stubs left on purpose: X, Y, Z".
- Put ids in `evidence`: source ids (`doc-...`), record ids, Hs.
- Never report a step done that you did not do. Skip it with a reason instead.
