---
name: quiz
description: "Use when user says 'quiz on [note or topic]', 'make a quiz', 'today's quiz', 'daily quiz', 'quiz my stories', 'how did I do', or 'quiz report'. Writes quiz/v1 files for the Quiz Player (quiz/topics/, quiz/daily/) from the knowledge notes, mixing the 12 question formats per question, builds daily sets that bring missed and confidently-wrong questions back, and reports results from quiz/results/. Never edits a used question and never writes results."
---

# Quiz — Skill Plugin
*Writes the quizzes the Quiz Player plays, and reads what the player saved to decide what comes back.*

## Activation

When this skill activates, output:

`"_(quiz activates)_"`

## Context Guard

| Context | Mode |
|---------|------|
| **"quiz on {note or topic}"**, **"make a quiz"** | topic |
| **"today's quiz"**, **"daily quiz"** | daily |
| **"quiz my stories"** | stories |
| **"how did I do"**, **"quiz report"** | report |
| **Mid-conversation (no trigger)** | DORMANT |

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

The file format is `quiz/v1` (folder rules: `quiz/README.md`; `mcp-spike/quiz_check.py` is the exact
definition). The Quiz Player is a separate local app. Its address is `{quiz-url}` in the user's
`context/40-personal.md`. If the file is missing, create it from `_templates/context/40-personal.md`. If
`quiz-url` is missing from it, ask for the address and record it there as a `- quiz-url: <address>` line
under `## Devices and paths` before you report a link. If they have no player, record `- quiz-url: none` and, from then on, report the
file's path wherever a step below says to report a link.

## Choosing a format per question

Pick the format that fits what the question tests (the user prefers a mix, matched per question):

| The question is about… | Format |
|---|---|
| A definition, a fact, picking the right option | `mcq` (add `"confidence": true` on facts they should be sure of), `multi` for "which of these" |
| Matching names to meanings (SOLID letters, patterns to intents) | `pairs` |
| A command, keyword, API name they must produce | `cloze` (typed) or `wordbank` (easier) |
| Something with an order (pipeline stages, migration steps, commands) | `parsons` |
| Sorting things into kinds (patterns, lifetimes, levels) | `categorise` |
| What code does (async order, LINQ, exceptions) | `predict` |
| A defect (captive dependency, race, N+1, missing check) | `bug` |
| Explaining a concept in their own words | `recall` (self-graded) |
| An interview-style "walk me through" | `scenario` with a rubric |

Every question: a global id `<note-slug>-<topic>-NN` never used before (check `quiz/**`), a `prompt`, a
`why` that teaches (shown after answering, right or wrong), and `source` = the note slug. MCQ wrong
options are plausible and **the same length as the right one**. Examples come from their own projects
first (the notes rule); generic only when none exists.

**Concept ids**: a new question that tests a learning concept also carries `"concept": "{id}"`. That field is how
an answer reaches the concept's rating in `learning/`. Get the id from
`python3 mcp-spike/learning.py anchor get "{concept}"` when the match is `exact`, or from the Concept column of a
`learning/*/Progress.md`. One question tests one concept; when none fits, leave the field out and never invent an id.

## Protocol

### topic

- [ ] **Step 1**: Read the note(s). 8–15 questions covering its main ideas, a mix of recognise
      (mcq, multi, pairs), recall (cloze, wordbank, recall), apply (parsons, categorise, predict, bug)
      and one `scenario`. From the learning skill's save ("questions on today's concepts"): 3 to 5 questions
      on those concepts only, from their `learning/{topic}/Notes/`, with the examples in
      `learning/anchors.md`, and no scenario needed. Each question's `source`, and the start of its id, is the concept's note slug
- [ ] **Step 1b**: Stamp every question that tests a learning concept (**Concept ids** above)
- [ ] **Step 2**: Write `quiz/topics/<slug>.json` (the note's slug, or `learning-<topic>` from a learning save; `id` = `<slug>`, `title`, `description`,
      `created`, `tags`). If the file exists, add a new file `<slug>-2.json` with `id` = `<slug>-2` and
      new question ids instead of editing used questions (quiz ids are unique: results are filed by them)
- [ ] **Step 3**: Run `python3 mcp-spike/quiz_check.py validate quiz/topics/<slug>.json`; fix every
      error, and every warning too: an unknown concept never reaches a rating, so correct the id or drop the
      field; repeat until clean
- [ ] **Step 4**: Report the link `{quiz-url}/play/quiz/topics/<slug>.json`

### daily

- [ ] **Step 1**: Today's topics: the dated reading list in the user's `context/40-personal.md` while it runs (its schedule and
      note path are given there); afterwards, in this order: what the user names; the weak concepts of the
      `active` learning topics, which are the `shaky` ones in `python3 mcp-spike/quiz_check.py concepts`;
      the notes they read or edited most recently
- [ ] **Step 2**: Reviews from `quiz/results/**` (finished and unfinished attempts). Skip question ids
      starting `practice-`: the `practice` skill handles those (a miss brings back a new exercise, not the
      same rubric). A question is due:
  - wrong, or wrong with confidence `sure`/`fair` → the next day
  - self-graded `again` or `hard`, or scenario under 70% of the rubric → the next day
  - `good` → 3 days after; `easy` → 7 days; right twice in a row → 14 days
  - a correct answer in a `replay` attempt counts as `good`
  - an `auto` attempt (they chose "Auto-checked only") holds no recall or scenario answers: a
    self-graded question it left out is **not** a miss; it stays due on its existing schedule
- [ ] **Step 3**: About **60 questions** (~70 minutes; fewer when the user asks):
      reviews first (keep their **original ids and text**, copied unchanged), then new questions for
      today's topics, stamped as in **Concept ids** above. A review never gains, loses or changes a `concept`:
      the checker refuses an id reused with any change. About three quarters **auto-checked** (mcq, multi, pairs, cloze, wordbank,
      parsons, categorise, predict, bug) and a quarter self-graded (recall, scenario), so the player's
      "Auto-checked only" choice still leaves a full set. For a batch this size, write it in parallel
      parts (one agent per group of notes, each to `quiz/_drafts/<part>.json`, disjoint id ranges),
      then merge into the daily file, validate it, and delete the drafts
- [ ] **Step 4**: Write `quiz/daily/<YYYY-MM-DD>.json` (`id` = `daily-<date>`, title naming the day and
      topics); validate with the checker until ok, acting on each warning as in topic Step 3 (on a
      review, add the old id with `learning.py anchor alias` instead; its text never changes). A review copied word for word passes; an id reused
      with any change is an error (make a new question instead)
- [ ] **Step 5**: Report the link `{quiz-url}/play/quiz/daily/<date>.json` and what is in it
      (new topics, how many reviews and why)

### stories

- [ ] **Step 1**: Read the story bank: `knowledge/interview-prep/*.md` always, and
      the job file under `career/jobs/` for the current application, when there is one
- [ ] **Step 2**: One `recall` and one `scenario` per story: the rubric is the STAR points plus the
      concrete detail the story needs (a number, a decision, a trade-off)
- [ ] **Step 3**: Write `quiz/topics/stories-<context>.json` with `"tags": ["confidential", …]`; validate;
      report the link. Never put story content in an untagged quiz

### report

- [ ] **Step 1**: Read attempts in `quiz/results/**` for the period asked (default: the last 7 days)
- [ ] **Step 2**: Report by topic (question `source`) and by format: correct / total, confident
      mistakes, questions missed twice or more, self-grades of `again`/`hard`
- [ ] **Step 3**: Name the notes to reread and offer a topic quiz on the weakest one

## Rules

1. **Never edit a used question.** Changes are new questions with new ids
2. **Never write `quiz/results/`.** Only the player writes results
3. **Story or work content only in quizzes tagged `confidential`**; knowledge quizzes never name a
   confidential project (the checker enforces both)
4. **Validate every file** with `python3 mcp-spike/quiz_check.py validate` before reporting it
5. Paths are relative to the memory root, never the working repo

## Level History

- **Lv.3** — New questions carry the learning concept they test, so answers move its rating; the daily set
  puts weak concepts from active topics ahead of recent notes; a learning save can ask for 3 to 5 questions
- **Lv.2** — Daily sets of about 60, three quarters auto-checked; `auto` attempts (the player's
  "Auto-checked only" start choice) never count left-out self-graded questions as misses
- **Lv.1** — Base: topic, daily (with spaced reviews from results), story and report modes for the
  Quiz Player; per-question format choice; global stable question ids; checker before every report
