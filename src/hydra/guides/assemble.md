# Assemble

How a run's entities become one graph: what code settles, what you settle, and how to read the shape.

## 1. What `assemble` does

- Works on the run's collections only.
- Merges what the source itself settles across pages: a short form the page (or the chapter) names one candidate for ("Mr. Clark" beside Horace F. Clark) is merged, both sentences kept. A name in a tie that is a short form of one entry only is pointed at it.
- Two candidates ("Mr. Rockefeller" beside John D. and William) become one Review question. A pair no passage settles waits as the build's own Review question. A name alone settles nothing.
- Reports, read only: ties whose end names no record, the groups the run's entities fall in, the entities with no tie, the graph findings and the rule check (types of each end, direction, kinship, vocabularies, positions).

## 2. The order

1. `assemble(collections=[...])` previews: rows marked apply, ask or wait, and the graph as it stands.
2. `assemble(collections=[...], confirm=true)` applies, asks, rebuilds and reports again. Its `said` lines go into the step's result as they are.
3. Parents: a body a kept sentence places inside an organisation gets one Membership, the sentence in notes.
4. `assemble` again (preview) to read the shape after the parents.

## 3. Reading the shape

- **Groups:** entities tied to each other. Several groups is not wrong: a source can tell separate stories.
- **No tie:** an entity nothing links to. Add a tie only when a kept sentence states it; never to join the graph up.
- **Open ends:** a tie whose end is a name with no record. Write the record when a source describes it (`stubs` lists them), else leave the red link.
- **Rule findings:** each names its record and what is wrong. Fix it when the kept sentence shows the right reading; ask the person when it does not.

Done: the `said` lines, what you added with its sentence, and what you asked are in the result.
Stop: a fix needs a judgement the sentences do not settle. Ask the person.

## 4. The final version

`consolidate=true` would write one record per entity into the collection (merged records folded into the survivor, ties on the survivors). It is refused until hydra can move the decisions kept under the absorbed ids. Use it only when the person asks for the final version; skip the step otherwise.

## 5. The final review

With Answer questions on (the task's `authorized` names `answer`), the questions assemble raised and the build's merge and reference questions about the run's own records are yours to answer when the kept text settles them; otherwise they wait for the person.

- Read each question's cited passages with `read_source`. Answer only when a sentence settles it, and put that sentence word for word in `quote`, with its `source`.
- Same is an answer (`confirm` for a merge, the candidate for a reference, the option's text for an `ask-` question). Different is an answer too: "Northwestern Pennsylvania" is not "Pennsylvania" when the text names them as separate places (`reject`).
- A name alone never settles it. A quote not read through `read_source` is never used. Silent or split text: leave the question open.
- Close by saying plainly how many questions still wait for the person.

## 6. The context note

Before it merges anything, the run reads the source's pages it covers (the prompt names the source and the range: every page read so far, or the range the person set), in order, with `read_source` in large spans. It keeps the source's note (`source_note`, `save_source_note`; `.hydra/notes/<source id>.md`):

- **Who is who:** `- **Name** (record id): one line. Short forms the text uses: "Mr. Rockefeller" (p. 12). Doubts: ...`
- **Story so far**, **Open threads**, **Pages covered**.

An earlier run's lines are kept and extended, so the next agent starts from them when it reaches new pages. The note is your own account, never evidence: a quote still comes from `read_source`. The final review (section 5) uses the note: most "which Rockefeller" questions are settled by the passage around the short form.
