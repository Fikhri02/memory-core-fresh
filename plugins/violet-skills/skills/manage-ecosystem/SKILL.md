---
name: manage-ecosystem
description: "Use when user says 'new ecosystem', 'add to ecosystem', 'edit ecosystem', 'remove from ecosystem', or 'list ecosystems'; and when user says 'document feature [X] across [ecosystem]', 'document ecosystem feature', or 'document shared domain'. Maintains ecosystem/{slug}/map.md — which projects belong together, how they relate, which domains span several — and documents one feature across every member: reconnaissance per member, one cross-repo note under ecosystem/{slug}/features/, and repo-scoped Overviews in each member. Also suggested when a project is documented or a feature is created under a shared domain."
---

# Manage Ecosystem — Skill Plugin
*Keep the map of related projects, and document one feature across every member.*

## Activation

When this skill activates, output:

`"_(manage-ecosystem activates)_"`

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

## Modes

Pick the mode from what the user said, then **read that mode's file and follow it exactly, as if
it were written here**. The file paths are relative to this skill's base directory (the `Base
directory for this skill` line). Load only the mode you need.

| Mode | Triggers | File |
|------|----------|------|
| `map` | "new ecosystem", "add to ecosystem", "edit ecosystem", "remove from ecosystem", "list ecosystems" | `modes/map.md` |
| `feature` | "document feature [X] across [ecosystem]", "document ecosystem feature", "document shared domain" | `modes/feature.md` |

Each mode file keeps its own Context Guard, Protocol, Rules and Edge Cases.

## Rules

1. Read the mode file before acting. Never run a mode's steps from memory.
2. When a mode hands off to another mode, read that mode's file. Do not merge their steps.
3. A mode's own rules always hold; nothing here overrides them.

## Level History

- **Lv.1** — Base: new/add/edit/remove/list, documented-vs-outsider member resolution, and the cross-project check used by continue-project
- **Lv.2** — Absorbs document-ecosystem-feature as a mode (2026-11-28); protocols unchanged in `modes/`
