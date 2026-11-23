# Packages

Themes, map styles, icon sets, symbology, archetypes and reference layers come as packages. Installs are per archive.

## 1. What is where

| Word | Means |
|---|---|
| `lock` | What this archive uses. Only locked packages take part in its lookups |
| `in_store` | What the machine's shared store holds, fetched once for every archive that locks it |
| `available` | What the registries offer, marked `installed` when this archive's lock names it |

`packages()` shows all three.

## 2. Install one

1. **Do:** `package_install(name)` with `owner/name`, no `confirm`. The preview shows the licence, what the package provides, what it replaces, and where its bytes and lock line go.
2. **Do:** show the person the preview. Call again with `confirm=true` only after they agree.
3. **Done:** `packages()` lists it under `lock`. No record in the archive changed.
4. **Stop:** the licence does not allow the use, or it replaces something the archive already uses.

## 3. Contexts

A reference layer used as a context (`geo_contexts`) is a package. Installing one adds places to search and to place against; it places no entry.

## 4. What needs the person

| Needs the person | Why |
|---|---|
| Every install | It adds to what the archive looks things up in |
| Taking a package out | `hydra-ctl package remove` deletes its lock line only |
| Clearing the store | `hydra-ctl package prune` clears folders no archive uses |

Package and context installs are never in a task's `authorized` list.
