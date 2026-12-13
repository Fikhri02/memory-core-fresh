# Save Learning — Skill Plugin

_Mode `save` of the `learning` skill (formerly the `save-learning` skill). Paths are relative to the memory root._

_Records the session: what was covered, objectives met, the examples it was learned with, and anything off the plan._

## Context Guard

| Context | Status |
|---------|--------|
| **User says "save learning"** | ACTIVE |
| **User says "add off-plan [concept] to [topic]"**, from any session | ACTIVE → Small Path |
| **User says "save" (bare)** | DORMANT — belongs to save-memory, which suggests this skill |
| **No study happened this session** | DORMANT — say there is nothing to record |
| **Mid-conversation (no trigger context)** | DORMANT |

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

## Protocol

`learning.py` below is `python3 mcp-spike/learning.py`. Put every value in single quotes, with any `'` inside it written as
`'\''`: inside double quotes the shell would run backticks and `$`.

### Step 1: Gather the Session

- [ ] List every topic worked on this session; there may be more than one. Ask only when it isn't clear
- [ ] Take the concepts from the session trace (`learning-trace.md` in the session's scratch folder, written by the learn and revise modes), or from the
      conversation when there is none
- [ ] Give each concept one id. Run `learning.py anchor get '{concept}' …` and reuse the id it returns for an
      `exact` match, or an existing `Progress.md` row for the same thing, before making a new kebab-case id
- [ ] Decide which topic each concept belongs to: the planned topic when it is in that plan or ticks one of its
      objectives, otherwise the open topic that fits. When nothing fits, propose a new open topic, never a catch-all

### Step 2: Show It Once

- [ ] Show, per topic, what will be written: concepts covered; objectives and On the job items that look met, each
      with its evidence (an explanation given back, an exercise passed); off-plan concepts; new anchors
- [ ] Ask: "Save this? Tick these?" Tick **only** the objectives the user confirms

### Step 3: Write

For each topic:

- [ ] **Log** — one bullet per session under today's `### YYYY-MM-DD` in `Progress.md` (create the heading if absent):

  ```
  - [here] learn — covered: {concept}, {concept} · ticked: M2.1 · off-plan: {concept}
  - [here] revise — {concept}, {concept} · off-plan: {concept}
  ```

  Leave out the parts that are empty. A session with both kinds gets one bullet for each
- [ ] **Ticks** — in `Study-Plan.md`, objectives and `J` items alike
- [ ] **Notes** — for each concept **learned**, and for one only revised that has no note yet (keep that one short),
      write or update `Notes/{concept}.md` from
      `learning/_template/note.md`. Additive: never delete what a note already says. The `## Anchor` section
      links to the entry and never copies it
- [ ] **Rows** — a concept with no `Progress.md` row gets `| {concept} | {M{n} or off-plan} | — | — | Notes/{concept}.md |`
- [ ] **Off-plan** — a concept that isn't in the plan gets a line under `## Off-plan` (`## Covered` in an open topic),
      once per concept: `- {YYYY-MM-DD} · here · {concept} — {where it came up}`. Its row's Module is `off-plan`. It
      moves into a module only when the user says so. In an open topic nothing is off a plan, so say "covered" to the
      user there, never "off-plan"

### Step 4: Anchors

- [ ] **First**, if the session revised a concept that already had an anchor, dispatch the `learning-style` agent once with `Mode: drift`, `Draft` (the
      trace), `Style` (`style.md` in this skill's folder), `Anchors` (a scratch file with those concepts'
      `anchor get` lines, taken before the steps below change anything) and
      `Topic` (the topic's folder), as absolute paths. Without the agent, read
      `plugins/violet-skills/agents/learning-style.md` and make its checks yourself. Show any drift. Rewrite nothing

For each concept in the trace:

| The trace says | Do |
|---|---|
| a knowledge hook was used | `learning.py anchor freeze {id} '{term typed}' --wording '{the one-line definition}'` |
| a `near` candidate, or one picked from several, was used | the `anchor freeze` line with `--ref '{the candidate's label}'` |
| no anchor, and an example was taught | `learning.py anchor add {id} --hook '…' --wording '…' --example '…' --from 'here · {date}'` |
| an anchor, and a different example also came up | `learning.py anchor seen {id} '{date} here used {example}, not adopted'` |
| the user said they prefer the new example | the `anchor add` line with `--replace` |
| the user typed another name for it | `learning.py anchor alias {id} '{term typed}'` |

- [ ] A hook is one memorable picture in the words used this session. When nothing memorable came up, ask for
      nothing and add nothing
- [ ] `anchor add` refuses when the concept already has an anchor. Read the message: if it really is the same concept, use
      `seen`. If its name only looks alike, repeat with `--distinct`

### Step 5: Ratings and Quiz

- [ ] `learning.py rate --topic {topic} --apply`, and name any change
- [ ] If new concept ids or aliases were added and `quiz/` has questions, offer once to match older questions to them:
      `python3 mcp-spike/quiz_check.py map-concepts --propose`. Show the near misses first and add the aliases
      the user accepts, propose again, then show the result grouped by concept. On a yes, run
      `python3 mcp-spike/quiz_check.py map-concepts --confirm`, with `--skip {concept or question id}` for each one refused
- [ ] Offer in one line: "Want 3 to 5 quiz questions on today's concepts?" On a yes, hand off to the `quiz` skill's
      topic mode

### Step 6: Closing Modules and the Topic

_An open topic has no modules: go straight to the sync upload._

- [ ] If every objective of the current module is ticked, ask: "Close M{n}?" On a yes, add ` ✓`
      to its heading
- [ ] If every module is closed, ask: "Mark {topic} done?" On a yes, set `**Status**: done` in
      `General.md`
- [ ] **Sync upload**: if `device/sync.md` exists, run the **Upload** in `session-briefing` Step 0s with the label `save learning {topic}`

### Step 7: Report

- [ ] "Saved **{topic}** — {o} objective(s) ticked, {c} concept note(s), {f} off-plan ("covered" in an open topic), {a} anchor(s)."
      Then list every file touched and what went into each

## Small Path: "add off-plan {concept} to {topic}"

- [ ] Resolve the concept's id as in Step 1. If the topic already has a row for it, say so and stop
- [ ] Write the Off-plan (or Covered) line with where it came up, the row at `—`, and a short note. Report the three
      files. No log bullet, no other step

## After Other Work

When Claude taught the user something during ordinary work, with no learning mode active, offer once at the end,
in one line: "File {concept} as off-plan in {topic}?" A yes runs the Small Path.

## Rules

1. Objectives and On the job items are ticked only on the user's confirmation
2. New concepts enter at `—`. No rating is ever set or changed here except by `rate --apply`
3. A `Progress.md` row is added only together with its note
4. Notes are additive; the log is append-only
5. The first anchor wins; `--replace` only when the user says they prefer the new example
6. Closing a module or finishing a topic is always asked, never assumed
7. Bare "save" belongs to save-memory — this mode runs only on its own phrases
8. Paths are relative to the memory root

## Edge Cases

| Situation | Behavior |
|-----------|----------|
| No study happened | Say "Nothing to record for learning this session" and stop |
| "save learning" twice in one session | Extend today's bullet instead of adding a second one for the same session |
| A concept is in two topics | Log it where it was worked on; the rating reaches both rows by itself |
| The topic is `paused` | Record the session and ask whether to set it back to `active` |

## Level History

- **Lv.2** — One log bullet per session, off-plan concepts, anchors with a drift check, ratings from the Quiz Player, and a small path for filing one off-plan concept
- **Lv.1** — Base: confirmed objective ticks, additive concept notes, append-only log, asked module and topic closure
