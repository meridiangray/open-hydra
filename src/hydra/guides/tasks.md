# Tasks

A task is a checklist kept in the archive: its steps, the sources it read, what was claimed, and a log of every write. Anyone can pick it up where it stopped.

## 1. The life of a task

| Call | When | What happens |
|---|---|---|
| `task_new(...)` | No task fits the job | Previews; `confirm=true` after the person agrees writes it |
| `task_checkout(id)` | Before any work on it | It is yours; returns `next_step`, `guides_to_load`, `authorized`, `brief` |
| `context_checkout(id, name, reason)` | The task has no context (`needs_context`) | Previews; `confirm=true` sets it |
| `task_step(step, ...)` | Right after each step | Ticks it; returns the next step |
| `task_add(subject=...)` | Another subject to research | Adds its block of steps |
| `task_verify()` | Before closing | Open steps, sources kept and cited, view checks |
| `task_close(summary=...)` | Every step ticked, blocked or skipped | Snapshots and tags the archive |
| `task_release()` | You stop before the end | Gives it back, with its steps and log |

## 2. Context and route

- A task works in one context, which says what to keep and what to drop. Choose it in `task_new(..., context=...)`, or with `context_checkout` when the checkout returns `needs_context`. `contexts(task)` ranks them.
- A task without a context gives no `next_step`, and `task_step` refuses it.
- The context is fixed after the task's first write (a step ticked, a source kept, a claim, a logged write). For another context, start a new task.
- `workflow` in `task_new` may be a list: a route, the workflows in order. Step codes then start with the workflow's position (`2.A1`). Left out, the route is the context's.
- `task_checkout(id, model=..., client=...)` keeps your model and client names on the task.

## 3. Ticking a step

| Status | Give | Means |
|---|---|---|
| `done` | `result`: what you found (counts, names, ids) | The step's "done when" holds |
| `skipped` | `reason` | The step does not apply ("small batch", "none given") |
| `blocked` | `reason`: the question for the person | You cannot go on without them |
| `open` | | Undo a tick |

- `evidence=[...]` adds ids that back the result. Each must exist in the archive.
- `task_add` adds only a workflow's repeating subject block. A job that needs facts and places is one task from `enrich-place`, not two.
- `exit="<kind>:<value>"` records how the step ended: `skip:no-key`, `resume:B2`, `goto:C1`, `fail:B3` or `use:stubs`. It is kept with the step and in the log; nothing acts on it yet.
- When several subjects have the step, name it with the subject: `task_step("Asir/B4", ...)`.

## 4. Steps with a check

The last step of each view block (and some others) runs a check when you tick it `done`. If the check still finds warnings, the step stays open and the reply lists them. Fix them, or call again with `reason` saying why each one is expected ("org.undated-tenure: the source gives no dates for these 3 posts"). The check's outcome is saved with the step.

## 5. What is recorded for you

Once checked out, every tool call you make is logged on the task, with its arguments summarised (never source text) and whether it succeeded. Every write tool (`save`, `amend_records`, `site`, `cite`, `answer`, `publish`...) adds a line to the task's log. `fetch_source`, `save` and `site` add the sources they keep to the task's sources. `task()` shows `uncited_sources`: sources kept for the task that no record cites yet.

## 6. Authorized tools

`authorized` lists the tools the person lets you confirm without asking each time, agreed when the task was made (for example `site` and `save` in a `places` task). Every other `confirm=true` needs the person's yes. Read every preview either way.

## 7. Another session's task

Your holder name is made for you: your client's name and four hex digits that stay the same for the whole session (for example `claude-code·7f3a`). `tasks()` shows each checked-out task's `holder`, how long it has been `idle`, and whether it is `stale`.

- A task idle past `tasks.stale_after` (2 h unless the archive says otherwise) is `stale`: `task_checkout` takes it over, and the log records it. Leave it only if the person said to.
- A live task refuses you, naming the holder and the idle time. Pick another task or ask the person. Use `force=true` with a `reason` only when it was yours in an earlier session or the person says so.

Every step, `task_add` and logged write counts as activity, so a working session never goes stale.

## 8. One writer at a time

While one session, the wiki or a command writes to the archive, others wait a few seconds. If a write answers `{error: "busy", why, do}`, wait and call it again; do not look for a way around it.
