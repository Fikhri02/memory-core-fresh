# Revise — quick-fire

_Mode `revise` of the `learning` skill. Paths are relative to the memory root._

_Brings back something already learned, fast, with the same picture and the same words as the first time._

## Context Guard

| Context | Status |
|---------|--------|
| **The message opens with "revise {concept}" or "quick-fire {concept}"** as a command ("revise liskov", "quick-fire DI") | ACTIVE |
| **"revise"** or **"quick-fire"** on its own | ACTIVE → the weak list |
| **A bare term while revising** ("outbox", "why mediatr") | ACTIVE → the next answer |
| **"revise" whose object is a thing in front of you** ("revise this doc", "revise the plan", "revise my CV", "revise the email") | DORMANT — that means edit it |
| **Mid-conversation (no trigger context)** | DORMANT |

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

## Protocol

### Step 1: Once per session

- [ ] Find the topic: the one open this session, else the one whose `Progress.md` has the concept. If several fit,
      use the one worked on most recently and say which. A term in no topic is fine: it's filed as off-plan at save.
      With no term and no topic open, use the most recently worked-on topic and say which
- [ ] If this session hasn't shown the topic's brief yet, run these and show the brief. Name any rating that
      changed in one extra line:

  ```bash
  python3 mcp-spike/learning.py rate --topic {topic} --apply
  python3 mcp-spike/learning.py brief {topic}
  ```

- [ ] Read the Quick-fire and Always parts of `style.md` in this skill's folder
- [ ] No term given → list the brief's weak concepts, then the ones not tested yet, as a short menu, and wait. End the menu with "or name any
      other". "You pick" means the brief's weakest, else the one reviewed longest ago

### Step 2: Each term

- [ ] Run `python3 mcp-spike/learning.py anchor get '{term}'`. Its `source` says what to do:

| `source` | What to do |
|---|---|
| `anchors`, `knowledge` | Use it word for word. When `match` is `partial`, first check that it plainly covers the term; if not, treat it as `none` |
| several `candidates` | For an "X vs Y" term use both. Otherwise ask which one, in one line |
| `near` | Use a candidate that plainly covers the term, such as a question about one lifetime under a hook for all of them. If none does, treat it as `none` |
| `section` | Teach from that section's own example. Use the hook of the whole note if one line of it covers the term |
| `none` | Teach it normally, mark it `(no anchor yet)`, and write the example in the trace so `save learning` can keep it |

- [ ] If the Example points to a note section, read that section for the code. If the anchor has no code, write
      minimal code that stays inside the hook's picture
- [ ] Answer in the Quick-fire shape, straight away
- [ ] Add one line to the session trace, `learning-trace.md` in the session's scratch folder (never the memory root):
      `revise · {concept} · {anchor used, or none} · {example used}`

### Step 3: When the user is done

- [ ] Offer `save learning` in one line, once

## Rules

1. Never a fresh example for a concept that has an anchor. This is the point of revision
2. No agent per answer: it would cost half a minute each. Drift is checked once, at save
3. No quiz and no question back. The Quiz Player is the test
4. The user's word on length beats the style guide: "just one line" is one line
5. Nothing is written to the memory root here, apart from the ratings in Step 1

## Edge Cases

| Situation | Behavior |
|-----------|----------|
| The anchor's note or section is gone | Use the Hook and Wording alone, and say the note has moved |
| The user prefers a new example | Use it from then on, and note it in the trace as `replace` so save records it |
| Several terms in one message | One answer each, in order, with the term as its heading |
| The term was never learned | Give the quick-fire answer marked `(no anchor yet)`, and offer `learn {term}` in one line |
