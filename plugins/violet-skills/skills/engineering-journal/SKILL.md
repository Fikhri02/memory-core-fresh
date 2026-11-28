---
name: engineering-journal
description: "Use when user says 'journal this session', 'engineering journal', 'write an engineering note', 'engineering note on this session' or 'journal the {work}'. Writes one objective engineering journal entry per piece of work from the session — goal, context, what was tried including dead ends, the decision and its trade-off, the code that matters, outcome, lesson, open threads — under journal/engineering/. Suggested, never run, at the end of a session that had a real decision or a multi-step debugging hunt. Bare 'journal this' belongs to publish-page's daily note."
---

# Engineering Journal — Skill Plugin
*The design journal's sibling for engineering: what was built, why, and what was learned.*

## Activation

When this skill activates, output:

`"_(engineering-journal activates)_"`

## Context Guard

| Context | Status |
|---------|--------|
| **User says "journal this session" / "engineering journal" / "write an engineering note"** | ACTIVE |
| **User says "journal the {work}"** (names one piece of work) | ACTIVE — that piece only |
| **User says bare "journal this" / "add to today's note"** | DORMANT — publish-page's daily note |
| **Session ends after a real decision with a trade-off, or a debugging hunt of several steps** | SUGGEST — offer once, never write unasked |
| **Mid-conversation (no trigger context)** | DORMANT |

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

## Protocol

- [ ] **Step 1: Pick the work.** List the pieces of work this session did. More than one: ask
      which to journal (default: one entry each). One: say which and carry on
- [ ] **Step 2: Write the brief** to a scratch file (never inside the memory root). Facts only, in
      plain words, from this conversation:
  - **Goal** — what the work set out to do, and the user's own words for why when he gave them
  - **What happened, in order** — including every dead end and what it showed
  - **Decision** — the options weighed, what was picked, by whom, and the reason given
  - **Outcome** — tests with counts, measurements, what shipped, what is pending
  - **Open threads** and **Related** links (Timeline entry, debugging log, notes, PRs, artifacts)
- [ ] **Step 3: Gather evidence** into scratch files: for each repo touched, `git log --oneline`
      for the session's commits, and `git show --stat` plus the diff of the files that carry the idea
      (cap each diff file at about 60 KB; trim generated files). Add the project's Timeline entry for
      today and any debugging log. Uncommitted work: `git diff` of those files instead
- [ ] **Step 4: Confidential?** Yes if the project or ecosystem matches `journal/confidential.yaml`
      (when it exists) or is a work project. When unsure, yes
- [ ] **Step 5: Write the entry.** If the `engineering-journal` agent is available, dispatch it with
      `Brief`, `Evidence`, `Project`, `Date` and `Confidential`. Without the agent (Codex, ChatGPT),
      write the entry yourself in the agent's exact format and voice — read
      `plugins/violet-skills/agents/engineering-journal.md` for it
- [ ] **Step 6: Check before saving.** Walk the Trace: every claim, number and code line must match
      the brief or evidence; fix or cut what doesn't, and resolve every `CONFLICT:` with the user.
      Confirm no secret survived and `live: false`
- [ ] **Step 7: Save.** Write Part 1 to `journal/engineering/{YYYY}/{YYYY-MM-DD}-{slug}.md` (slug from
      the title; a taken slug gets `-2`). Never overwrite or rewrite an existing entry. If
      `journal/daily/{YYYY}/{YYYY-MM-DD}.md` exists, append the Daily line under `## Did` as
      `- {line} → [[{YYYY-MM-DD}-{slug}]]`
- [ ] **Step 8: Report** the path and the entry's Lesson line, in a plain sentence

## Rules

1. **Never write unasked.** At the end of a session the skill may suggest itself once; the user decides
2. **Append only.** An entry is never rewritten. A correction is a new entry that links the old one
3. **Facts from this session only.** The brief holds what happened here; the agent adds nothing
4. **Objective voice.** Third person or impersonal, past tense; decisions name roles, not people
5. **Confidential work stays private.** `live: false` always; confidential entries carry the
   `confidential` tag and are never offered for publishing
6. **Don't duplicate.** The Timeline says what changed and a debugging log holds the step-by-step
   hunt; the entry links them and keeps the reasoning and the lesson

## Level History

- **Lv.1** — Current behaviour: one objective entry per piece of work, written from a session brief
  and evidence by the engineering-journal agent (or inline without it), checked against a trace, saved
  append-only under journal/engineering/ with a pointer in the day's note
