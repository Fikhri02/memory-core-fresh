---
name: learning
description: "Use when user says 'start learning [topic]', 'new learning topic [topic]', 'continue learning [topic]', 'study topic [topic]', 'list learning topics', 'learn [subject]' or 'learn' as a command, 'revise [concept]', 'quick-fire [concept]' or 'revise' alone, 'log chatgpt', 'save learning', or 'add off-plan [concept] to [topic]'. One topic carried over many sessions under learning/: start creates it (a drafted plan, a mirrored course, or an open topic with no plan); continue gives a six-line brief; learn teaches one subject in depth in the user's style; revise brings a concept back with the example they first learned; log chatgpt files what they learned in ChatGPT; save records the session. Not for 'revise this doc', 'revise the plan', 'revise my CV' or any request to edit something, and not for ordinary talk such as 'I want to learn why this fails' or 'what did we learn'. Bare 'save' belongs to save-memory. After ordinary work in which Claude taught the user a concept, offer once, in one line, to file it as off-plan in a topic."
---

# Learning — Skill Plugin
*One topic, many sessions: know where you are, learn in your style, revise with the examples you already know.*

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
| `learn` | "learn [subject]", "learn" | `modes/learn.md` |
| `revise` | "revise [concept]", "quick-fire [concept]", "revise" | `modes/revise.md` |
| `log-chatgpt` | "log chatgpt" | `modes/log-chatgpt.md` |
| `save` | "save learning", "add off-plan [concept] to [topic]" | `modes/save.md` |

Each mode file keeps its own Context Guard, Protocol, Rules and Edge Cases.

**"learn", "revise" and "quick-fire" count only as commands:** they open the message, and what follows is a
subject or a concept. "Revise this doc", "revise the plan" and "revise my CV" ask for an edit. "I want to
learn why this fails" and "what did we learn" are ordinary talk. Stay out of all of those.

## Rules

1. Read the mode file before acting. Never run a mode's steps from memory.
2. When a mode hands off to another mode, read that mode's file. Do not merge their steps.
3. A mode's own rules always hold; nothing here overrides them.
4. The topic's brief is shown once per session, on the first learning action, whichever mode that is.
5. Ratings come only from Quiz Player results, through `learning.py rate`. Never set one by hand.
6. The first anchor wins. An example is replaced only when the user says they prefer the new one.
7. Nothing from the memory root goes to ChatGPT. Learning flows one way, from there to here.

## Level History

- **Lv.2** — One topic over many sessions: a six-line brief, deep dives and quick-fire revision in one teaching
  style checked by the `learning-style` agent, shared anchors where the first one wins, ChatGPT chats filed into
  the same topics, off-plan learning, open topics, and ratings from the Quiz Player. Quizzes and exercises left
  this skill: the Quiz Player and `practice` own them
- **Lv.1** — Merged on 2026-11-28 from start-learning, continue-learning and save-learning (each Lv.1)
