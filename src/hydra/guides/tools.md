# Tools by stage

Which tool to reach for at each stage. Every tool's own description says how to call it. A list of every registered tool follows this guide when you load it whole.

Every write tool previews until `confirm=true`, makes one history step, adds a line to the checked-out task's log, and answers a failure as `{error, why, do}`: do what `do` says.

## 1. Orient

- `guide`, `workflows`: what to read and which workflow fits. `create_archive`: a new, empty archive, when the person asks.
- `details`: the archive in one call. `check`: problems in the archive's files. `labelling_guidelines`: how records are written here.
- `describe_schema`, `properties` (a type's fields by theme with Wikidata codes; `query` searches, `code` looks one up), `vocabularies`, `keys`, `scope`, `collections`, `view_config`.
- `archive_settings(set, confirm)`: name, title, sub, about, description, theme, view, rail shape and title style. Without `set` it reads them; with `set` (only what changes) it previews each as from/to.

## 2. Task

- `tasks` (each task's `holder`, `idle`, `stale`), `task_new`, `task_checkout`, `task`, `task_step`, `task_add`, `task_verify`, `task_release`, `task_close`, `save_changes`.
- `contexts(task, words)`: the contexts, ranked for a task; `context_checkout(id, name, reason, confirm)` (previewed): set a task's context. `guide("context/<name>")` is its brief.
- `task_checkout` says why it refused, and takes a lock idle past `tasks.stale_after` (2 hours by default); `force` only when the lock was yours, with a `reason`.

## 3. Sources

- `fetch_source` (a web page), `read_file` (a local file: a long one gives its parts first, then `part=n`), `source_profile` (a file measured: pages, OCR noise, redactions, front and back matter, parts), `source_outline` (a document's parts and pages, from its bookmarks, styles or heading lines), `source_names` (the names in a page range, to check none was missed), `read_source` (a kept source; `find` for sentences), `source_note` / `save_source_note` (what an earlier run wrote about a source for the next: who is who, the story, open threads; the save keeps its lines and previews unless `confirm`), `sources` (every kept source and who cites it), `drop_source` (a source kept by mistake, if no record cites it).
- `source_report`, `wikipedia_footnotes`, `swap_source`, `cite`: re-sourcing and page citations.
- `recipe` (read-only helpers by name; no `name` lists them): a document's hash and text layer, its parts with pages, the names in a page range to look up, the pages a quote is on, a PDF table as records to check, and fix lists over the archive. What it finds are leads: quotes still come from `read_file` or `read_source`.
- `article_sections`, `set_article_section` (previewed): an entry's prose sections. `remove_article_section`, `move_article_section` (previewed): take one out, or put it at a position.

## 4. Records

- `find_entities`, `explain_entity`, `get_records`.
- `check_records` (always before saving), `preview`, `save`, `amend_records`.
- `extra_fields`, `field_assign` (previewed): fields FtM lacks are kept in the record, never dropped. `extra_fields` lists them with Wikidata matches; `field_assign` moves them to a field, to a new property of the archive, or drops them.
- `stubs`, `graduate_stub`, `pin_upstream`.
- `save` makes a new collection. To add records to a collection that exists, use `save(..., collection=name, mode="add")`; the new records join it, nothing is replaced. Never use `replace` on a collection that has records.
- `amend_records(collection, records)`: correct records already saved. `collection` is the one that holds them and `records` are the whole records, each with its `id` (take them from `get_records`); a record you send replaces the saved one, so change a field and send the rest unchanged. Without `confirm` it previews each change from/to; call again with `confirm=true` once the person agrees. `remove` lists ids to delete.
- `ask_person(question, records, quote, source, page)`: a question you cannot settle from the source (a record you cannot fix, two names you cannot tell apart) becomes a card on the person's Review page. Give the records it concerns, the sentence word for word with its source and page, and `options` when there are a few answers. Preview first; confirm when the person or the task's `authorized` list allows it. Never answer it yourself.
- `collection_create`, `collection_rename`, `collection_merge`, `collection_delete`, `move_records`: shape the collections that hold records. `collection_delete` removes only an empty one. `collection_merge` is always the person's decision.
- `set_collection_group`: a named list of collections the views open together: `set_collection_group(group, collections, title)`.

## 5. Build and review

- `universe_build`, then `open_questions`, `answer`, `decisions`.
- `wiki_readiness`, `view_check`, `tree`, `positions`, `badges`, `check`, `open_ends`.
- `read_page`, `wiki_serve`, `wiki_stop`, `publish`.
- `neighbors(entity, depth, edges, as_of)`: who is within so many steps. `paths(a, b, max_hops, edges)`: how two entries connect. `tags(entity)`: the tags that fit an entry and why. Read-only; `neighbors` returns at most 200 entries and `paths` at most 20 chains.
- Second look (the `checks` set, `toolset_enable("checks")`): `check_values` and `check_rules` on saved records, `check_graph` on the archive's ties; read-only, they never build. `source_page_image(source, page)` shows one page of a kept PDF to settle an unclear case; the image is never a quote (quotes come only from `read_source`). Ask for it only when a finding from the text cannot be settled.

## 6. Enrich

- `suggestions`: what could be done for one entry. `cast`: candidates for one value.
- `enrichers`, `probe`: ask one outside source once. Writes nothing.
- `apply_suggestion`, `dismiss_suggestion`: write or refuse one suggestion.
- `links_sweep`: every Merge, Resolve and cast of the named collections: applies what a passage or kept sentence settles, asks the rest.
- `assemble`: a run's collections as one graph: applies what a passage settles, asks two-candidate cases, then lists open ends, groups, untied entities and graph and rule findings.
- `run_check(collections, kind)`: the Timeline (`dates`) or Finance (`amounts`) count: findings not yet fixed or asked, plus what is only listed.
- `enrichments`: what Enrich added to an entry. `enrichment_hide`, `enrichment_delete`.
- `suggestions_reset`, `wikidata_purge`: start an entry over.
- `wikidata_questions`: the archive's entries with no Wikidata key, each with what the archive says and Wikidata's candidates. Put each to the person. `wikidata_answer(entity, qid)`: their pick pins the key and brings the item's picture with its licence; `none` stops asking. `wikidata_status`: how far it has got.
- `wikidata_sweep`: match a run's people, companies and places on Wikidata; each becomes one Review question. `wikidata_decide(id, verdict)`: accept, reject or leave one, with the quote, only when the task authorizes it.

`guide("enrich")` says in what order.

## 7. Label

- `label`: attach labels by tokens, previewed with each label's Wikidata code. `guide("labelling")` lists the tokens.

## 8. Places

- `geo_report`, `geo_aspects`, `geo_resolve`, `site`, `geo_locate`, `geo_query`, `geo_measure`.
- `set_primary`, `edit_geolink`, `transform_geometry`, `geo_enable`.
- `draw_feature`: a new shape. `move_feature(entity or feature, geometry or delta_m)`: an entry's own drawn shape is redrawn in place; a source's point or shape gets a copy of its own at the new spot. `delete_feature(feature)`: removes a drawn shape and its geolinks.
- `geo_contexts`: the reference layers this archive can place against. `geo_register_status`: what the place register holds.
- `layer_list`, `layer_add`, `layer_remove` (previewed): map layers, GeoJSON drawn on the Atlas that is not entities.
- `geo_summarize(by, schema, tag, as_of)`: counts by country, region or context. `geo_query` also takes an ad-hoc shape in `within`: `{"geometry": GeoJSON}`.

`guide("geo-drawing")` says which of these to use for a shape.

## 9. Views

- `set_collection_views` (alias `set_collection`): name a collection and say which views it is prepared for.
- `view_check`, `view_config`, `positions`, `tree`.

## 10. Settings

- `set_scope`, `set_positions`, `set_symbology`, `symbology`.
- `link_image`, `link_images`: images and icons, as rules. One entry's picture: `entity` and the kind it is to it (a company's `logo`, a person's `portrait`). A portrait's `credit` is `{author, licence, url}` (and `licence_url` if there is one).
- `export(format, out, folder)`: the archive in another format (ftm, hydra-ftm, csv, graphml). `pack(out, folder)`: one `.hydra` file to hand on. `folder` is the folder the person named; `out` stays inside it.

## 11. Packages

- `packages`, `package_install`. `guide("packages")` says what needs the person.

## 12. Undo

- `history_log`, `history_diff`, `history_restore`. `upgrade` (previewed): an older format, records under an old schema name, or record ids that are not minted (they get minted ids; the old ones stay findable), or data kept under an entry whose H the last build only computed (that H is published, so it keeps its id).

## 13. archive_settings

The tool's full description, kept here so the tool list stays short.

The archive's text settings, as the Archive page holds them: name, title and sub (the rail's heading and line under it), about (one line), description (a few paragraphs on the front page), theme, view (the page the wiki opens at: wiki, geo, radial, org, messaging, agentic, blank) rail_shape (square or circle) and title_style (the rail title's type, a mapping of font: georgia|serif|sans|mono|palatino|garamond|optima|futura|theme, size 1.0-2.2 rem, weight 300|400|600|700, tracking -0.02 to 0.2 em, case normal|upper|smallcaps, align left|center; keys left out keep what is set). With no `set` it returns them. With `set` ({"about": "..."}: only what changes) it previews each change as from/to; call again with confirm=true once the person agrees. A name or title change rebuilds the wiki. One history step. The rail image and the front-page card are pictures: the person sets them on the Archive page. Errors come back as {error, why, do}.

## 14. Toolsets

Every tool is in one set; `core` is always on, and the rest start off. If a tool you need is missing, call `toolsets()` for the sets and their tools, then `toolset_enable(name)` (`all` for everything). `task_checkout` switches on what the task's route needs. `toolset_disable(name)`, `tool_on(name)` and `tool_off(name)` switch a set off or one tool on or off; the person's `mcp.yaml` (or `hydra-mcp config` in a shell) keeps the same choices, and what it lists as `locked` you cannot switch on. The tables below say each tool's set.

- **`core`**: Always on: guide, tasks, records, sources, schema, recipes. `guide`, `workflows`, `details`, `tasks`, `task`, `task_new`, `task_checkout`, `task_step`, `task_add`, `task_verify`, `task_release`, `task_close`, `contexts`, `context_checkout`, `create_archive`, `describe_schema`, `properties`, `check`, `check_records`, `save`, `preview`, `get_records`, `amend_records`, `ask_person`, `find_entities`, `explain_entity`, `read_file`, `source_profile`, `source_outline`, `source_names`, `read_source`, `source_note`, `save_source_note`, `sources`, `cite`, `labelling_guidelines`, `vocabularies`, `keys`, `collections`, `collection_create`, `recipe`, `paths`, `toolsets`, `toolset_enable`, `toolset_disable`, `tool_on`, `tool_off`, `extra_fields`, `field_assign`.
- **`enrich`**: Sources fetched and swapped, suggestions, images, stubs, open questions. `fetch_source`, `drop_source`, `swap_source`, `source_report`, `wikipedia_footnotes`, `read_page`, `probe`, `suggestions`, `apply_suggestion`, `links_sweep`, `assemble`, `run_check`, `dismiss_suggestion`, `suggestions_reset`, `enrichers`, `enrichments`, `enrichment_delete`, `enrichment_hide`, `wikidata_purge`, `link_image`, `link_images`, `stubs`, `graduate_stub`, `pin_upstream`, `open_questions`, `answer`, `decisions`, `open_ends`, `neighbors`, `cast`.
- **`checks`**: Read-only reviewers for a second look at saved records; they never build or write. `check_values`, `check_rules`, `check_graph`, `source_page_image`.
- **`wikidata`**: Link entries to Wikidata as questions for the person; a confirmed match brings its picture. `wikidata_questions`, `wikidata_answer`, `wikidata_status`, `wikidata_sweep`, `wikidata_decide`.
- **`geo`**: Places, features, GeoLinks, layers. `geo_aspects`, `geo_contexts`, `geo_enable`, `geo_locate`, `geo_measure`, `geo_query`, `geo_register_status`, `geo_report`, `geo_resolve`, `geo_summarize`, `draw_feature`, `move_feature`, `delete_feature`, `transform_geometry`, `edit_geolink`, `layer_add`, `layer_list`, `layer_remove`, `set_primary`.
- **`shape`**: Labels, collections, views, article sections, the wiki. `label`, `tags`, `badges`, `positions`, `set_positions`, `tree`, `set_collection`, `set_collection_views`, `set_collection_group`, `collection_merge`, `collection_rename`, `collection_delete`, `move_records`, `view_check`, `view_config`, `symbology`, `set_symbology`, `article_sections`, `set_article_section`, `remove_article_section`, `move_article_section`, `site`, `wiki_serve`, `wiki_stop`, `publish`, `wiki_readiness`.
- **`admin`**: Settings, scope, packages, export, history, build. `archive_settings`, `scope`, `set_scope`, `packages`, `package_install`, `pack`, `upgrade`, `export`, `history_log`, `history_diff`, `history_restore`, `universe_build`, `save_changes`.
