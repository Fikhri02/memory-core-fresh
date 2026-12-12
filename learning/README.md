# Learning

One folder per topic you're learning, carried over as many sessions as it takes. Everything goes through the
`learning` skill.

| Say | What happens |
|---|---|
| **"start learning [topic]"** | Creates a topic: a drafted plan, a mirrored course, or an open topic with no plan |
| **"continue learning [topic]"** | A six-line brief on where you are, then learn, revise or practice |
| **"learn [subject]"** | A deep dive in your teaching style |
| **"revise [concept]"** | A quick answer with the example you first learned it by |
| **"log chatgpt"** | Files what you learned in ChatGPT into the same topics |
| **"save learning"** | Records the session |
| **"add off-plan [concept] to [topic]"** | Files one thing you learned along the way |

```
learning/
  _template/           scaffold every topic is built from (structure.yaml + file templates)
  anchors.md           one entry per concept: the hook, wording and example you first learned it by
  chatgpt-log.md       which ChatGPT chats were filed, and how far into each
  {topic}/
    General.md         goal, why, level, source, pace, resources, and the topic's Status
    Study-Plan.md      modules in order with objectives M1.1…, then On the job and Off-plan (or Covered)
    Progress.md        one row per concept, then a log with one bullet per session
    Projects.md        projects that exercise the topic, by project-management/ name
    Notes/             one file per concept
```

`anchors.md`, `chatgpt-log.md` and the topics are yours. They are created on first use and never belong in the
framework repository.

## Kinds of topic

- **Drafted**: modules researched for you, every source cited.
- **Course**: modules that mirror a named course, book or plan.
- **Open**: no modules. It suits a long-running area, and collects what you learn under `## Covered`.

## Ratings

`—` not yet tested · `shaky` · `okay` · `solid`. A concept starts at `—`, and only Quiz Player results move it.
`python3 mcp-spike/learning.py rate --topic {topic} --apply` looks at its last 6 graded answers:

- **solid**: at least 4 answers over at least 2 days, 85% or more right, no confident miss in the last 3
- **shaky**: under 60% right, or a confident miss in the last 2
- **okay**: anything else

A right answer in a replay has half the weight of a normal one. The same concept in two topics has one rating.
The session brief flags an active topic once a shaky concept goes 7 days without a new answer.

## Anchors

The first example you learn a concept by is the one revision uses, word for word. Before looking here, nothing
needs setting up: the `## Memory hooks` and `> **Remember it: …**` lines in your `knowledge/` notes already count.
A later, different example is noted under "Seen elsewhere", and replaces the first only when you say you prefer it.

## Status

`General.md` carries `**Status**: active | paused | done`. This is the one place memory-core uses
a field instead of a folder for status, because projects and the brief link to topic paths, so
topic folders never move.

## Exercises

Building things belongs to the `practice` skill. Its questions carry the concept they test, so they count
towards the rating like any other answer.

## Projects

`Projects.md` links projects by name: ``- `acme-auth` — realms, SPIs, brute-force``. Their
content stays in `project-management/`. When you `save project` on a linked project,
save-project-management offers to turn durable findings into notes here. It never copies
them on its own, and never changes a rating.

## Health

`health_check` reports `learning_note_missing` (a rated concept whose note doesn't exist) and
`learning_project_missing` (a link to a project that isn't under `project-management/`).
