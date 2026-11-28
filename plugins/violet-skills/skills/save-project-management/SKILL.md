---
name: save-project-management
description: "MUST use when user says 'save project' or 'save project management'. Auto-suggest after any session where project-related work was done (feature implementation, project-management file changes, commits, component/design updates, or an investigation). Appends the session record to the active project's Timeline.md, and routes durable findings into the Feature Overviews and ecosystem notes they belong in. Bare 'save' belongs to save-memory. Also use when user says 'sync git', 'update from git', 'sync development', or after a merge, pull, or new branch: the sync-git mode reads the branch's new commits, attributes them by author, appends them to the feature Log and project Timeline, and proposes — never applies — task and completion updates."
---

# Save Project Management — Skill Plugin
*Record project work in the Timeline, and sync a branch's commits into it.*

## Activation

When this skill activates, output:

`"_(save-project-management activates)_"`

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
| `save` | "save project", "save project management", auto-suggest after project work | `modes/save.md` |
| `sync-git` | "sync git", "update from git", "sync development", or after a merge, pull or new branch | `modes/sync-git.md` |

Each mode file keeps its own Context Guard, Protocol, Rules and Edge Cases.

## Rules

1. Read the mode file before acting. Never run a mode's steps from memory.
2. When a mode hands off to another mode, read that mode's file. Do not merge their steps.
3. A mode's own rules always hold; nothing here overrides them.

## Level History

- **Lv.3** — Timeline only. Durable findings stayed in the dated log and never reached the feature documentation, so a feature file could go stale while its timeline looked current
- **Lv.4** — Step 4 classifies each bullet as log or durable state; Step 5 routes the durable ones into the Feature Overviews, ecosystem notes and map, and Step 6 follows the timeline's existing order
- **Lv.5** — Current behaviour: Step 5a offers durable findings to learning topics that link this project, writing only the ones the user picks
- **Lv.6** — Absorbs sync-git as a mode (2026-11-28); protocols unchanged in `modes/`
