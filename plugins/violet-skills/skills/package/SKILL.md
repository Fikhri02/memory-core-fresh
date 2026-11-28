---
name: package
description: "Use when user says 'export [name]', 'package [name]', 'export project [name]', 'export ecosystem [name]', 'export my profile', 'package feature [X]', 'export feature [X]', 'package ecosystem feature', 'export ecosystem feature'; or 'import [name]', 'unpackage [name]', 'import migration', 'import feature [X]', 'unpackage feature [X]', 'unpackage ecosystem feature', drops a .pkg.md into migrations/in/, or asks 'migration log' / 'list migrations'. Export packages a project, an ecosystem, one ecosystem feature or the companion profile into one labelled file under migrations/out/ (for yourself, or shared with personal data stripped); import reads the label and places it, asking before anything is overwritten, and records both in the local migration ledger."
---

# Package — Skill Plugin
*Export a project, ecosystem, feature or profile to one labelled file — and import one safely.*

## Activation

When this skill activates, output:

`"_(package activates)_"`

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
| `export` | "export [name]", "package [name]", "export my profile", "package feature [X]" | `modes/export.md` |
| `import` | "import [name]", "unpackage [name]", "import migration", a dropped .pkg.md, "migration log" | `modes/import.md` |

Each mode file keeps its own Context Guard, Protocol, Rules and Edge Cases.

## Rules

1. Read the mode file before acting. Never run a mode's steps from memory.
2. When a mode hands off to another mode, read that mode's file. Do not merge their steps.
3. A mode's own rules always hold; nothing here overrides them.

## Level History

- **Lv.1** — Merged on 2026-11-28 from export-package and import-package (each Lv.1); protocols unchanged in `modes/`, scripts/ and kinds/ moved here from import-package
