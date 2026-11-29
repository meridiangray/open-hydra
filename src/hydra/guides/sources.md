# Sources and quotes

How to get a source's text, what to quote, and what to do when sources disagree.

## 1. Get the text

| The source | Do |
|---|---|
| A web page | `fetch_source(url)` keeps it in the archive and returns its id (`doc-...`). Then `read_source(source)` to the end, or `read_source(source, find=[words])` for the sentences holding them. |
| A local file | `read_file(path)`. A short file comes back whole. A long one comes back as its profile and parts, no text: take the parts to the person, then `read_file(path, part=n)` for each part in scope, one at a time. `save` with `source={"file": path}` keeps it. |
| Already in the archive | `sources()` lists the kept sources; `read_source(source)`. |

- Read to the end. A later paragraph can qualify or contradict an earlier one.
- A page that refuses, or is paywalled, stays out. Never work around a block. Ask the person for a saved copy if it matters.
- A search result is a lead, not a source. Open the page.

## 2. Describe what you keep

- **Do:** when you keep a source, say what it is: `title`, `author`, `publisher`, `published` (a date) and `summary` (your own two sentences on what it is, never a quote). `fetch_source` takes them; for a kept file, `cite(sources=[{source, ...}])`.
- **Done:** a reader of the wiki sees the source as a citation: who wrote it, where, when.
- **Stop:** leave out what the source does not state. Do not guess an author or a date.

## 3. Quote and cite

- Records saved with a batch `source` (a file, pasted text or a kept id) need no `sources`; the evidence is added for you. A batch drawn from several fetched pages gives no `source`, and each record lists the kept sources it rests on: `"sources": ["doc-..."]`.
- Its `notes` hold the exact sentences that state its facts.
- When the source's text has OCR errors ("rn" for "m", "1" for "l", a `~` for a lost letter, a word broken at a line), keep `notes` exactly as the text reads and give the corrected sentence as `_meta.reading: {"notes": "..."}` on the same record (`save`, `amend_records`). `check_records` refuses a reading that changes anything but that damage and the spacing. A misspelt name goes in `name` corrected, with the OCR form as a `weakAlias`.
- A printed source with pages: `cite([{record, source, pages, pdfPages, quote}])` adds the page to the footnote: `pages` as printed, `pdfPages` as the PDF counts it.

## 4. Rank sources

Cite the best one you read:

1. Registries, filings, official records, court records (a judgment, an indictment, a transcript).
2. Agency reports and official inquiries: the agency's own findings, written at the time.
3. Major news outlets and trade press.
4. First-person accounts (a memoir, testimony, an interview, letters): the narrator's word on what they saw; what
   they were only told is hearsay.
5. Books and other secondary narratives: cite the record they cite when you can read it.
6. Encyclopedias. Wikipedia is a lead: cite what it cites (`workflow/resource`).
7. Aggregators: leads only.

A higher kind does not make a claim true. An indictment states what is alleged, a memoir what is remembered and an
agency report what it assessed: keep the source's own word for that in the quote, and the record's basis to match
(`fields`, "How a value is known").

## 5. Source quality

- **Prefer the primary source** (a registry, an official page, the person's or body's own site) or a reputable non-Wikipedia one, when you can read it. A claim that rests only on a Wikipedia page stays flagged as such.
- **Read before you keep.** `fetch_source` keeps whatever page it fetches. Never keep a homepage, a navigation-only page, a search page or one that does not state your fact. Read it with `read_source` first; if a kept source turns out useless, remove it with `drop_source`.
- **When sources disagree** on a spelling or a date, keep both and raise it with the person (`blocked`). Never choose one.

## 6. When it is uncertain

- **The source hedges** ("reported", "alleged", "according to"): use the vocabulary's caveat word in `status` (see `vocabularies`), and quote the hedging sentence.
- **Two sources disagree:** quote both, one record per source. Never pick one, average them, or explain the dispute in `description`.
- **Approximate numbers** ("about 15%", "an estimated $3m", an asking price): never in `percentage` or `amount`. Quote them in `notes`.
- **Vague dates** stay vague: `c. 1748`, `before 1800`, `1950s`.

## 7. Write an entry's prose

- **Do:** `article_sections(entity)` first. Then `set_article_section(entity, heading, text)` to add or replace one section; cite a kept source in the text as `[^doc-... p.23]`. Pass `from_` only for text copied from Wikipedia, as `enwiki:Title@revision`.
- **Done:** the section shows on the entry between its opening and its facts, and the footnote appears under References.
- **Stop:** write only what a kept source states. Never replace a section a person wrote or forked with an import, and never remove a licence notice.

## 8. cite

The tool's full description, kept here so the tool list stays short.

Say where in a kept source a saved record's facts are: a list of {record, source, pages?, pdfPages?, locator?, quote?}. `record` is a record id (as `get_records` shows it), relationships included; `source` the source document's id (from `read_file`/`fetch_source`, or `source_report`); `pages` the page number printed on the document ("14", "14-15", "I-16"); `pdfPages` the page of the file, counted from its first page ("20", "20-21"): in a scanned report they differ (PDF page 20 prints "1", PDF page 126 prints "I-16"), so give either or both; `locator` anything else that finds it: a call number, folio, box, paragraph or timestamp; `quote` the words, exactly as the source has them; a row with a `quote` and no `pdfPages` gets its PDF page from where the quote stands in a kept PDF (a quote not found is reported, never guessed), and the printed page too when that page's printed number can be read and is confirmed by the pages around it (`page_notes` says what was filled); otherwise `pages` stays blank, and so does `pdfPages` when only a printed page is given and cannot be located. A call number for the whole document belongs on the source itself (`accessNumber`). A row with only record and source removes that pair's citation. `sources` says what a kept source is, for the pages that cite it: a list of {source, title?, author?, publisher?, published?, url?, summary?, language?, keywords?, duration?, pictured?, call_number?}; `summary` is yours, one short account, never a quote; a blank value removes the field. Without `confirm` it shows the rows resolved and any problem; call again with confirm=true to write them.

## 9. fetch_source

The tool's full description, kept here so the tool list stays short.

Fetch a web page and keep its text in the archive as a source of its own (an Article), so records can cite it: `"sources": ["<source_id>"]`, with their `notes` quoting it word for word. Wikipedia pages are read from their raw text (redirects followed; the infobox kept as `field: value` lines); other pages as the text of their body. Nothing is summarized. `url` in the result is the one to cite. Returns the first part of the text; `read_source` gives the rest, or the sentences with given words. A page that refuses the fetch stays out: ask the person to save it and use `read_file`. What a reader of the wiki sees about the source: `title`, `author`, `publisher`, `published` (YYYY, YYYY-MM or YYYY-MM-DD), `language`, `keywords`, and `summary`: your own short account of what the source is, never a quote. Fill what the page states; leave out what it does not. A page that looks useless (a front page, hardly any text, mostly menus) comes back with `quality: "thin"` and the `reason`, and is NOT kept unless you pass `keep=true`: look for the article's own address instead. A page kept by mistake: `drop_source`.
