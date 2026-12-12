# Learn — deep dive

_Mode `learn` of the `learning` skill. Paths are relative to the memory root._

_Teaches one new subject in depth, in the user's style, on top of the examples they already know._

## Context Guard

| Context | Status |
|---------|--------|
| **The message opens with "learn {subject}"** as a command ("learn outbox", "learn React 19 actions") | ACTIVE |
| **"learn"** on its own | ACTIVE → the next objective of the topic |
| **"start learning …"**, **"continue learning …"**, **"save learning"** | Those modes, not this one |
| **"learn" inside ordinary talk** ("I want to learn why this fails", "what did we learn", "learn from this bug") | DORMANT — answer it as a normal question |
| **Mid-conversation (no trigger context)** | DORMANT |

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

## Protocol

### Step 1: The topic and the brief

- [ ] Find the topic: the one open this session, else the one whose plan or `Progress.md` has the subject. If
      several fit or none does, ask which topic it belongs to. A subject outside the plan is fine: it's filed
      as off-plan at save
- [ ] If this session hasn't shown the topic's brief yet, run these and show the brief. Name any rating that
      changed in one extra line:

  ```bash
  python3 mcp-spike/learning.py rate --topic {topic} --apply
  python3 mcp-spike/learning.py brief {topic}
  ```

- [ ] "learn" with no subject → the brief's "Next up" objective. In an open topic, ask for the subject

### Step 2: Gather

- [ ] Read `style.md` in this skill's folder
- [ ] List the concepts in scope and look them all up in one call, saving the output to the session's scratch folder:
      `python3 mcp-spike/learning.py anchor get "{concept}" "{concept}" …`. Each line's `source` says what to do:

| `source` | What to do |
|---|---|
| `anchors`, `knowledge` | Use it word for word. When `match` is `partial`, first check that it plainly covers the term; if not, treat it as `none` |
| several `candidates` | For an "X vs Y" term use both. Otherwise ask which one, in one line |
| `near` | Use a candidate that plainly covers the term, such as a question about one lifetime under a hook for all of them. If none does, treat it as `none` |
| `section` | Teach from that section's own example. Use the hook of the whole note if one line of it covers the term |
| `none` | Teach it normally, mark it `(no anchor yet)`, and write the example in the trace so `save learning` can keep it |

- [ ] Read the topic's `Projects.md`, the concepts' `Notes/`, and the matching note in `knowledge/` if there is one

### Step 3: Plan the lesson, then check it

- [ ] Write a lesson plan in the scratch folder, **never in the memory root**: the numbered outline, the opening
      problem and the project it uses, the example for each section, the anchors to quote word for word, and the
      target length
- [ ] If the `learning-style` agent is available, dispatch it with `Mode: plan`, `Draft` (the plan), `Style`
      (`style.md`), `Anchors` (the saved lookup) and `Topic` (the topic's folder), all as absolute paths. Without
      the agent (Codex, ChatGPT), read `plugins/violet-skills/agents/learning-style.md` and make its checks yourself
- [ ] Apply its fixes. **One round only**: never send the plan back

### Step 4: Teach

- [ ] Write the lesson in the chat, in the Deep dive shape
- [ ] Answer follow-up questions in the same style, straight away and without the agent
- [ ] Add one line per concept taught to the session trace, `learning-trace.md` in the session's scratch folder:
      `learn · {concept} · {anchor used, or none} · {example used}`
- [ ] When the user seems done, offer `save learning` in one line, once

## Rules

1. The lesson is written in the chat. Nothing is written to the memory root here, apart from the ratings in Step 1
2. A concept with an anchor is taught with that anchor and no other example
3. No quiz, at the start or at the end. The Quiz Player is the test
4. The user's word on length beats the style guide
5. Never tick an objective here; that's the `save` mode's job, on the user's confirmation

## Edge Cases

| Situation | Behavior |
|-----------|----------|
| No topic exists yet | Teach it, then offer `start learning` (an open topic is enough) so it can be saved |
| The subject is the size of a whole course | Teach the first objective's worth, and say what's left |
| The agent fails or takes over a minute | Teach from the plan, and say in one line that it wasn't checked |
