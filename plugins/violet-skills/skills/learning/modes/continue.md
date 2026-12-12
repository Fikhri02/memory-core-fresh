# Continue Learning — Skill Plugin

_Mode `continue` of the `learning` skill (formerly the `continue-learning` skill). Paths are relative to the memory root._

_Picks a topic up where you left it, in six lines, then asks what you want to do._

## Context Guard

| Context | Status |
|---------|--------|
| **User says "continue learning [topic]"** or **"study topic [topic]"** | ACTIVE |
| **User says "list learning topics"** or **"continue learning"** with no topic | ACTIVE → Step 1 |
| **"study …" in ordinary conversation** ("study this repo", "study the auth flow") | DORMANT — not a learning trigger |
| **Topic not found under `learning/`** | ACTIVE → list topics, offer `start learning {topic}` |
| **Mid-conversation (no trigger context)** | DORMANT |

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

## Protocol

### Step 1: Resolve the Topic

- [ ] If a topic is named and `learning/{slug}/` exists → use it
- [ ] Otherwise, list every folder in `learning/` (skip names starting with `_`), one line each:

  ```
  {topic}    {status}    M{n} — {current module, or "open"}    {k} weak
  ```

  Mark `paused` and `done` topics as such. Ask which to open, or offer `start learning {topic}`
  if the one named does not exist

### Step 2: Brief

- [ ] Refresh the ratings: `python3 mcp-spike/learning.py rate --topic {topic} --apply`. If it returns changes, name
      them in one line above the brief: "Ratings moved: outbox-pattern — → shaky (1 of 4)"
- [ ] Show the output of `python3 mcp-spike/learning.py brief {topic}` as it is, in a code block. Add nothing to it
- [ ] If the topic's Status is `paused` or `done`, ask whether to continue anyway

### Step 3: What Next

- [ ] Ask: "Learn, revise or practice?" and stop there
- [ ] **Learn** → read `modes/learn.md`; with no subject it takes the brief's "Next up"
- [ ] **Revise** → read `modes/revise.md`; with no concept it lists the weak ones
- [ ] **Practice** → hand off to the `practice` skill ("today's practice")

## Rules

1. Never open with a quiz, and never rate a concept from a conversation. The Quiz Player is the test
2. Never tick an objective here — that is the `save` mode's job, on the user's confirmation
3. Only `rate --apply` writes here; everything else waits for "save learning"
4. Paths are relative to the memory root

## Edge Cases

| Situation | Behavior |
|-----------|----------|
| `learning/` does not exist | Say there are no topics yet; offer `start learning {topic}` |
| Every module is closed | Say the plan is complete; offer revision, or marking the topic done via `save learning` |
| `concept-map.json is unreadable` | Show the message, show the brief once the file is fixed, and never rewrite the map yourself |
| The brief says ChatGPT was last logged a week or more ago | Offer `log chatgpt` in the same line as the question |

## Level History

- **Lv.2** — A tested six-line brief with ratings from the Quiz Player; learn, revise or practice next. Quizzes and exercises left this mode
- **Lv.1** — Base: topic list, ≤ 8-line brief, quizzes on up to 3 shaky concepts, study or exercise next
