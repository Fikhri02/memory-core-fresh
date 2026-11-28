---
name: delegate-task
description: "Use when user says 'delegate task', 'delegate-task', 'assign task to', 'give task to [name]', or wants to create a task for another agent or team member to pick up later; and when a user or agent says 'pick up task', 'pick-up-task', 'what's my task', 'check my tasks' or 'what do I need to do', or an agent wants the latest delegated task assigned to it."
---

# Delegate Task — Skill Plugin
*Hand a task to another agent or person, and pick up the newest one assigned to you.*

## Activation

When this skill activates, output:

`"_(delegate-task activates)_"`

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
| `delegate` | "delegate task", "assign task to", "give task to [name]" | `modes/delegate.md` |
| `pick-up` | "pick up task", "what's my task", "check my tasks", "what do I need to do" | `modes/pick-up.md` |

Each mode file keeps its own Context Guard, Protocol, Rules and Edge Cases.

## Rules

1. Read the mode file before acting. Never run a mode's steps from memory.
2. When a mode hands off to another mode, read that mode's file. Do not merge their steps.
3. A mode's own rules always hold; nothing here overrides them.

## Level History

- **Lv.1** — Delegate a task to a dated file under delegate-task/Timeline/
- **Lv.2** — Absorbs pick-up-task as the `pick-up` mode (2026-11-28); both protocols unchanged in `modes/`
