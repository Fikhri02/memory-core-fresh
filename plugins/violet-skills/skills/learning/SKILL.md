---
name: learning
description: "Use when user says 'start learning [topic]', 'new learning topic [topic]', 'continue learning [topic]', 'study topic [topic]', 'list learning topics', 'continue learning' with no topic, or 'save learning'. Learning topics under learning/: start creates a topic (goal, level, a study plan drafted from research or mirrored from a named course, a concept table, project links); continue briefs where you are, quizzes shaky concepts first and picks the next objective or exercise; save records the session (ticks the objectives you confirm, writes concept notes, appends the log). Bare 'save' belongs to save-memory."
---

# Learning — Skill Plugin
*Start, continue and save a learning topic under learning/ — one skill, three modes.*

## Activation

When this skill activates, output:

`"_(learning activates)_"`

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
| `start` | "start learning [topic]", "new learning topic [topic]" | `modes/start.md` |
| `continue` | "continue learning [topic]", "study topic [topic]", "list learning topics", "continue learning" | `modes/continue.md` |
| `save` | "save learning" | `modes/save.md` |

Each mode file keeps its own Context Guard, Protocol, Rules and Edge Cases.

## Rules

1. Read the mode file before acting. Never run a mode's steps from memory.
2. When a mode hands off to another mode, read that mode's file. Do not merge their steps.
3. A mode's own rules always hold; nothing here overrides them.

## Level History

- **Lv.1** — Merged on 2026-11-28 from start-learning, continue-learning and save-learning (each Lv.1); their protocols are unchanged in `modes/`
