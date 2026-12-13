# Start Learning — Skill Plugin

_Mode `start` of the `learning` skill (formerly the `start-learning` skill). Paths are relative to the memory root._

_Creates a learning topic: goal, study plan, the concepts to track, and the projects that exercise it._

## Context Guard

| Context | Status |
|---------|--------|
| **User says "start learning [topic]"** | ACTIVE |
| **User says "new learning topic [topic]"** | ACTIVE |
| **User says "learn …" or "new topic …" in ordinary conversation** | DORMANT — only the explicit phrases above start a topic |
| **The topic already exists under `learning/`** | DORMANT — offer `continue learning {topic}` instead |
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

- [ ] Use the topic given, else ask: "What do you want to learn?"
- [ ] Slugify it: `Keycloak` → `keycloak`, `Rust async` → `rust-async`
- [ ] If `learning/{slug}/` exists → say so and offer `continue learning {slug}`. **Never overwrite**

### Step 2: Goal and Level

Ask one question per message. When the subject sounds like a long-running area (".NET and backend", "system
design"), ask Step 3's question first: that's usually an open topic, and an open topic needs only the first two:

- [ ] "What do you want to be able to do when you're done?" → **Goal**
- [ ] "Why now?" → **Why** (one line)
- [ ] "Where are you starting from?" → current level
- [ ] "Where do you want to get to?" → target level

### Step 3: Choose the Source

- [ ] Ask: "Should I draft a study plan, are you following a course, book or docs, or is this an open topic
      with no plan?"
- [ ] **Open** → no modules and no research. The topic collects what's learned over time, under `## Covered`.
      Skip to Step 4
- [ ] **Drafted** → research the topic with web search, and the `deep-research` skill when it is
      available: official docs first, then a recognised course outline, then one or two
      practitioner sources. Propose 4–8 modules in a sensible order. Each module has 2–4 objectives
      phrased as abilities ("Explain …", "Configure …") and the concepts it introduces, as
      kebab-case ids. Record every source with its URL and today's date for **Resources**
- [ ] **Course** → ask for the course, book or docs and its chapter list, or read the table of
      contents if a URL is given. One module per chapter or section; objectives come from the
      material's own stated outcomes. **Invent nothing beyond it.** Where the material states no
      outcome, the single objective is "Complete {chapter}". Goals to reach at work, if the material has any,
      go in a separate `## On the job` checklist with ids `J1`, `J2`, … They never count as modules
- [ ] For a drafted or course topic, ask for the pace: "How many weeks, from which date, and how many hours a
      week?" No pace is fine. With an On the job list, also ask when the job starts, or leave that out

### Step 4: Present the Draft

- [ ] Show:

  ```
  Topic:     {Topic} ({slug})
  Goal:      {goal}
  Level:     {current} → {target}                  (left out for an open topic)
  Source:    drafted | course — {name} | open
  Pace:      {n} weeks from {date}, {h} h/week      (left out when there is none)
  Modules:                                          (left out for an open topic)
    M1 — {name}: {n} objectives · concepts: {a}, {b}
    M2 — …
  Resources: {n} cited                              (left out for an open topic)

  Confirm, or tell me what to change.
  ```

- [ ] **Wait.** No file is written before the user confirms

### Step 5: Scaffold

- [ ] Read `learning/_template/structure.yaml`. **Never hardcode the folder or file list**
- [ ] Create every folder under `folders:` and every file under `files:` from its template
- [ ] Fill `General.md`: Status `active`, Source, Started (today), Goal, Why, Level, and the Resources table.
      Add `**Pace**: {n} weeks from {YYYY-MM-DD}, {h} h/week` and `**On the job from**: {YYYY-MM-DD}` under
      Started when they were given, exactly in that form: the brief reads them. For an open topic, delete the Level section and leave the Resources
      table empty
- [ ] Fill `Study-Plan.md`: one `## M{n} — {name}` heading per module, objectives as `- [ ] M{n}.{k} {objective}`,
      then `Concepts: a, b`. After the modules: `## On the job` if there is one, then an empty `## Off-plan`. An
      open topic has only an empty `## Covered`
- [ ] Fill `Progress.md`: one row per concept, `| {concept} | M{n} | — | — | Notes/{concept}.md |`. Leave the Log empty.
      The examples in HTML comments stay where they are; nothing reads them

### Step 5a: Anchors for the Planned Concepts

_Skipped for an open topic._

- [ ] Look every concept up in one call: `python3 mcp-spike/learning.py anchor get '{concept}' '{concept}' …`
- [ ] `knowledge` with a hook that plainly fits → nothing to do; it's found again when it's needed
- [ ] `near`, or several `candidates` → list them once and ask which are the same concept. For each yes, run
      `python3 mcp-spike/learning.py anchor freeze {concept} '{concept}' --ref '{the candidate's label}'`, then
      `anchor alias {concept} '{the candidate's label}'` so the label finds it too
- [ ] A concept that another topic has under a different name → keep one id:
      `python3 mcp-spike/learning.py anchor alias {id} '{other name}'`

### Step 6: Link Projects

- [ ] List the folders in `project-management/`, skipping names that start with `_`. Ask:
      "Do any of these exercise {topic}? (names, or none)"
- [ ] For each one picked, write a line to `Projects.md`: ``- `{project}` — {what it exercises, in the user's words}``.
      Never copy project content

### Step 7: Report

- [ ] "Started **{topic}** — {m} modules, {c} concepts, {p} linked project(s). Say `learn` to begin M1." For an open topic: "Started **{topic}** as an open topic. Say
      `learn {subject}` or `revise {concept}`."

## Rules

1. Nothing is written before the draft is confirmed
2. A course-sourced plan mirrors the material — never add modules or objectives it does not contain
3. A drafted plan cites every source with its URL and the date accessed
4. Every concept starts at `—`, not yet tested. Only Quiz Player results change that
5. Projects are linked by name only; `project-management/` is never written from here
6. Paths are relative to the memory root — never scaffold `learning/` in the repo that happens to be open

## Edge Cases

| Situation | Behavior |
|-----------|----------|
| `learning/_template/` is missing | Say the install is incomplete and stop |
| The slug matches an existing topic | Offer `continue learning {slug}`, or ask for a different name |
| No projects under `project-management/` | Skip Step 6; leave `Projects.md` as its template |
| Research finds nothing authoritative | Say so; propose a smaller plan from what was found, and note "thin sources" under Resources |

## Level History

- **Lv.2** — Open topics with no plan, objective ids, pace, an On the job list, and anchors looked up for the planned concepts
- **Lv.1** — Base: topic scaffold from `learning/_template/`, a drafted (researched, cited) or course-mirrored study plan, a concept table at `—`, and projects linked by name
