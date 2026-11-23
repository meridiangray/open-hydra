# What needs the person

Steps no tool does yet. Tell the person, mark the step `blocked` with the reason, and never approximate them by editing files.

## 1. No tool yet

| Needed | Ask the person to run |
|---|---|
| Import an existing FtM, CSV or GraphML file | `hydra-ctl import` |
| Add a universe layer to an archive | `hydra-ctl universe init` |
| Universe members, cross-member merge, split, caption | `hydra-ctl universe ...` |
| Change rules files other than scope and positions (keys, vocabularies, kinship, standards, groups, wiki.yaml) | edit the file, then rebuild |
| Wiki sections, edges, badges rules, theme; the static site export | `hydra-ctl wiki ...` |
| History branches, tags, squash | `hydra-ctl history ...` |
| Reset the archive | `hydra-ctl reset` |

## 2. Tools now, still the person's decision

Wikidata is done by tools: `suggestions`, `probe`, `apply_suggestion` (`guide("enrich")`). These need a yes, whatever the task authorizes:

| Call | Why |
|---|---|
| `package_install`, and any context install | Adds what the archive looks things up in |
| `wikidata_purge`, `enrichment_delete` | Removes data |
| `answer` on a merge or split | Changes who is one entity |
| `set_scope`, `publish`, `history_restore` | Changes what the archive is, shows or holds |
| `collection_merge` | Joins collections; always the person's decision, even on an authorized task |

## 3. Always the person's decision

- Merges, splits and which record an ambiguous name means.
- Scope and rules changes.
- Publishing.
- Anything a step marks "Stop if".
- Tools that write may be confirmed without asking only when the task's `authorized` names them: record writes (`save`, `amend_records`), `site`, `draw_feature`, `move_feature`, `label`, `cite`, `apply_suggestion`. Never `collection_merge`.
