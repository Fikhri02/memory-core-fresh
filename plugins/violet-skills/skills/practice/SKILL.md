---
name: practice
description: "Use when user says 'today's practice', 'daily practice', 'practice exercises', 'new practice project', 'next practice project', 'practice report' or 'how is my practice going'. Writes runnable C# exercises for the practice repo ({practice-repo}): two ~25-minute interview exercises a day and a weekly 5-step project, each with starter code, visible xUnit tests, a hidden reference answer and a model-answer note in knowledge/practice/; adds a rubric question per exercise to the daily quiz; reports progress from practice/log/ and quiz/results/."
---

# Practice — Skill Plugin
*Writes the day's build exercises and their model answers, and reads how they went to decide what comes back.*

## Activation

When this skill activates, output:

`"_(practice activates)_"`

## Context Guard

| Context | Mode |
|---------|------|
| **"today's practice"**, **"daily practice"**, **"practice exercises"** | today |
| **"new practice project"**, **"next practice project"** | project |
| **"practice report"**, **"how is my practice going"** | report |
| **Mid-conversation (no trigger)** | DORMANT |

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

**The practice repo** is a separate folder. Its path is `{practice-repo}` in the user's
`context/40-personal.md`. If the file is missing, create it from `_templates/context/40-personal.md`. If
`practice-repo` is missing from it, ask for the path and record it there as a `- practice-repo: <path>`
line under `## Devices and paths` before going on. The repo holds a `practice` script with the commands
`today`, `start`, `check`, `reveal` and `verify`. When the folder or the script isn't on this machine, say
so and stop. Bash PATH may need `/opt/homebrew/bin:/usr/local/bin:/usr/local/share/dotnet`.

## Exercise shape (the script depends on it)

`exercises/interview/<YYYY-MM-DD>-<slug>/` or `exercises/projects/<YYYY>-w<WW>-<slug>/`:

- `exercise.json` — `{ id, track: "interview"|"project", title, date, timeBoxMin, note, steps }`
  (interview: `timeBoxMin` 25, `note` = id, `steps` null; project: 45, `note` = `<id>-step-{n}`, `steps` 5)
- `README.md` — brief: title · track · time box · **The task** (context from their own projects) ·
  **Requirements** (numbered; each covered by ≥1 test, tests carry `// Requirement n`) · **Constraints** ·
  **Run it** (`./practice start|check|reveal <slug>`) · **Hints** (2–3 in `<details>`) · **Interviewer follow-ups**
- `Exercise.sln`, `src/Exercise/` (starter: signatures, `NotImplementedException` bodies, compiles),
  `tests/Exercise.Tests/` (xUnit, visible), `answer/Exercise/` (reference .cs files, same layout as src),
  `.starter/` (exact copy of `src/`), `.vscode/settings.json` (copy the repo root's: `files.exclude` and
  `search.exclude` hide `answer/`, `.starter/`, `.locked/`, so opening the exercise folder alone in VS Code
  spoils nothing)
- Projects also: `steps/1.md`; `.locked/step-{n}/{brief.md, tests/…, src/…}` for n = 2..5 (new files
  only, never overwriting earlier ones — extend a type with a new partial-class file; give the step-1
  `DbContext` a `partial void OnModelCreatingPartial(ModelBuilder b)` hook so later steps can add model
  configuration in their own files); cumulative
  `answer/step-{n}/Exercise/…` (full copies after step n)
- net8.0, xUnit template versions from the local NuGet cache, no network, no Docker (SQLite in-memory
  for data steps)

## Protocol

### today

- [ ] **Step 1**: Pick two topics. While the user has a dated reading list in their context (`context/40-personal.md`), its topics (minimal API
      + validation, DI lifetimes, async/concurrency, EF Core queries and paging, a resilient HTTP call,
      a cache, LINQ transforms, fixing a bug in given code, refactoring to a pattern). After it ends: rotate,
      weighted by **misses** (Step 3 of report). A due variant (a miss 2–3 days ago) takes one slot.
      Never repeat an exercise already in `exercises/`. The slug (the id without its date) must be unique
      across `exercises/`: a variant gets its own slug (`lru-cache-2`, `retry-circuit-breaker`)
- [ ] **Step 2**: Write both exercises in the shape above. Context from the user's own non-confidential projects (the ones named in
      `context/40-personal.md`), never confidential or company content
- [ ] **Step 3**: `cd {practice-repo} && ./practice verify <id>` for each; fix until
      `starter: fails as it should` and `answer: passes`
- [ ] **Step 4**: Write `knowledge/practice/<id>.md` per exercise: frontmatter (`title`, `tags`,
      `created`, `updated`, `live: false`); the approach; why; complexity or trade-offs; edge cases and
      the tests that pin them; reference code excerpt; `> [!SENIOR]` what the interviewer listens for;
      a `> [!TIP]` **Remember it** hook when one is natural and accurate; follow-ups answered; links
- [ ] **Step 5**: Add one rubric `scenario` per exercise (and one for the current project step if it
      has none yet) to that date's `quiz/daily/<date>.json` **only if it has no results**, else to the
      next day's: id `practice-<exercise id>-01` (project: `practice-<id>-step-<n>-01`), prompt
      "Practice: <title> — after `./practice check`, tick what you did", rubric 4–6 points always
      including "All tests pass" and "Finished inside the time box", `source` = the note slug,
      `why` pointing at the note. When an `active` learning topic has a concept the exercise practises, add
      `concept` with its id (the Concept column of `learning/*/Progress.md`); otherwise leave it out. Validate with `python3 mcp-spike/quiz_check.py validate <file>` and fix the id on any concept warning
- [ ] **Step 6**: Report `./practice today --date <date>` output and the quiz link

### project

- [ ] **Step 1**: Pick the week's project unless they name one: a small service in their stack that isn't in
      `exercises/projects/` yet
- [ ] **Step 2**: Write the overview README, all 5 step briefs, tests and cumulative answers up front;
      step 1 visible, steps 2–5 staged in `.locked/`
- [ ] **Step 3**: `./practice verify <id>` until the starter fails, every unlocked step's starter builds
      and fails its new tests, and every step's answer passes
- [ ] **Step 4**: Write `knowledge/practice/<id>-step-<n>.md` for n = 1..5 (as today Step 4; link the
      concept note and the previous/next step)
- [ ] **Step 5**: Add the step-1 rubric question to today's quiz (today Step 5 rules)

### report

- [ ] **Step 1**: Read `practice/log/*.json` and the `practice-*` answers in `quiz/results/**` for the
      period (default last 7 days)
- [ ] **Step 2**: Per exercise: time vs time box, checks until green, build failures, revealed before
      passing, rubric points missed
- [ ] **Step 3**: **Misses** = rubric under 70%, or revealed before tests passed. List them with the
      topic each one brings back as a variant in 2–3 days
- [ ] **Step 4**: Project: current step, steps done this week

## Rules

1. **Never change an exercise once started** (a log exists); a variant is a new exercise with a new id
2. **Never write `practice/log/` or `quiz/results/`**; the script and the player write them
3. **Verify before reporting**: no exercise is announced until `./practice verify` passes
4. **Never confidential or company content** (anything the user marks confidential) in exercises or notes; never real secrets in starter, tests or answers
5. **No commits** in the practice repo unless the user asks
6. The quiz skill's reviews skip `practice-*` questions; this skill owns them

## Level History

- **Lv.2** — A rubric question names the learning concept it practises, so its answer counts toward that
  concept's rating
- **Lv.1** — Base: daily interview exercises and weekly 5-step projects in the practice repo, model
  answers as journal notes, rubric questions in the daily quiz, misses bring variants back
