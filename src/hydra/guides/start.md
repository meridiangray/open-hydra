# Start here

Every session runs the same seven steps, in order. Read this first, then only the guides your task lists.

## 1. The session

1. **Archive.** Use only the folder the person gave you, passed as `archive` on every call. None given: ask, or offer `create_archive`.
2. **Task.** Call `tasks()`.
   - `current_task` is set: continue it.
   - The person named a task, or an `open` one fits the job: `task_checkout(id)`.
   - None fits: choose a workflow (section 2), a collection (section 3) and a context (`contexts()` lists them with `use_when`; `general` is the cautious default), call `task_new(title, workflow, collection, subjects, context)`, show the person the preview, and call it again with `confirm=true` once they agree. Then `task_checkout(id)` with the id the confirmed call returns (a preview's id is not the task's).
   - Someone else holds the task: `tasks()` shows each lock's `holder`, `idle` and `stale`. `task_checkout` takes a stale lock itself; any other lock is the holder's until they release it. The person sees every lock with `hydra-ctl task status`: point them there.
3. **Context.** After `task_checkout`, read the brief: `brief` in the reply, or `guide("context/<name>")` when it only points there. It says what to keep and what to drop.
   - The reply has `needs_context`: the task has none. Call `contexts(task)`, preview your pick with `context_checkout(id, name, reason)`, show the person, and confirm once they agree. Working unattended, take `general`.
   - Never tick a step on a task without a context. The context is fixed after the task's first write; another needs a new task.
4. **Guides.** Read each guide in `guides_to_load` once. Later, `guide(topic, section)` loads one part again when you need it.
5. **Steps.** Do `next_step`: call its `tool`, follow `do`, and stop where `stop` says. Then call `task_step(step, result=...)` at once, before starting the next step. Each call returns the new `next_step`.
6. **Blocked.** `task_step(step, status="blocked", reason=...)`, tell the person what they must decide, and go on with a step that does not depend on it. Nothing left you can do: `task_release`.
7. **Finish.** `task_verify()`, then `task_close(summary=...)`. Tell the person the task id and what changed.

A tool you need is missing from your list: call `toolsets()`, then `toolset_enable(name)`.

## 2. Which workflow

| The job | Workflow |
|---|---|
| Add facts about people, bodies, companies or assets from sources | `enrich` |
| Get a collection ready for its views (Org Chart, Atlas, Timeline...) | `view-prep` |
| Put entries on the Atlas from what their sources say | `places` |
| Add facts about an entity and place it, as one job | `enrich-place` |
| Settle open questions (same names, ambiguous links, placements) | `review` |
| Replace Wikipedia citations with the sources behind them | `resource` |
| Check country values against their sources | `country-audit` |
| Link images and icons the person supplied | `media` |
| Attach parents, places, posts and tags to entries | `label` |
| Reshape collections: names, groups, what sits where | `collection-shape` |
| Answer where-questions: how many in a country, what connects two | `geo-analysis` |
| Improve one entry's page: prose, picture, logo | `entry-page` |
| Check, save, publish or copy out what a session changed | `close-out` |
| Turn red links into entries where a source supports it | `stubs` |
| Add a map layer (GeoJSON that is not entities) | `map-layer` |
| Bring the archive up to date (upgrade, packages, rebuild) | `upkeep` |

`guide("workflow/<name>")` shows every step of one. Other topics: `enrich` (Match, Compare, Portrait and how to take them back), `labelling` (the `label` tokens), `geo-drawing` (shapes), `packages`.

## 3. Collection and views

**Choosing the collection.** Call `collections()` and read each one's title and description. Pick the one whose title and description fit the job. When several fit and the person named none, ask which (mark the step `blocked`); never guess from the ids.

A collection says which views it is prepared for: `org`, `links`, `radial`, `map`, `timeline`. A task on that collection adds one block of steps per view, and that view's guide, so a switched-on view the job does not need adds steps you must skip with a reason. Limit them with `task_new(..., views=["map"])`; `views=[]` adds none. `guide("views")` explains how to choose them.

## 4. Never

- Never quote text you did not read through `read_source` or `read_file`.
- Never record what the source does not state.
- Never treat a shared name as proof that two records are one entity.
- Never confirm a write the person has not agreed to, unless the task's `authorized` list names that tool.
- Never retry a write in a loop. A write that fails with "busy" means another session is writing: wait, call once more, then tell the person.
- Never edit the archive's files by hand. When a step needs something no tool does, tell the person (`guide("limits")`).
