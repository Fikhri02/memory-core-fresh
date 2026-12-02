---
name: save-memory
description: "MUST use when user says 'save', 'save memory', 'save progress', 'update memory', or when important information needs to be preserved to memory files."
---

# Save Memory — Skill Plugin
*MUST use when user says 'save', 'save memory', 'save progress', 'update memory',...*

## Activation

When this skill activates, output:

`"Saving memory..."`

## Context Guard

| Context | Status |
|---------|--------|
| **User says "save"** | ACTIVE |
| **User says "save memory"** | ACTIVE |
| **User says "save progress"** | ACTIVE |
| **User says "update memory"** | ACTIVE |
| **Mid-conversation (no trigger context)** | DORMANT |

## Memory Root & Context Load

**Paths in this skill are relative to the memory root, not your working directory.** Derive the
root by stripping `/plugins/violet-skills/skills/<skill-name>` from the `Base directory for this
skill` line above — see `session-briefing` Step 0a for the full rule and its fallback.

Then ensure the always-on `context/` modules are loaded this session — call the `context_load`
tool if available, otherwise use the folder-scan fallback in `session-briefing` Step 0b. Skip if
already loaded.

## Fewer calls

Every tool call re-reads the whole conversation, so in a long session each one costs about 5% of the
conversation's size before it does anything. A save is two calls when nothing needs asking: one read,
then one response holding the RAM write, the usage report and the upload. Never `cat` the whole RAM
file, and never hand-write a script to edit it — `ram.py show` and `ram.py save` do both jobs.

## Protocol

- [ ] **Step 1**: Review conversation for new preferences, decisions, or context worth preserving
- [ ] **Step 2 — read, one call**: `python3 mcp-spike/ram.py show; python3 mcp-spike/usage_report.py status`.
      `show` creates own RAM if missing (`session-briefing` Step 0a) and prints only its header, the
      Status section and the newest session block. `status` decides Step 4u
- [ ] **Step 3**: Update if the user's profile or the companion's preferences evolved — `main/main-memory.md` *(condition: if_profile_evolved)*
- [ ] **Step 4 — write own RAM, one command**: the new session block (session recap, active project,
      what was done) goes on stdin; the Status is rebuilt from the flags:

      ```bash
      python3 mcp-spike/ram.py save --summary "<one-line summary of this session>" \
        --focus "<one line: what the next session most likely picks up>" \
        --repo "~/path/to/repo · branch-name" --loop "<waiting on the user or a date>" \
        --block-file - <<'EOF'
      ### YYYY-MM-DD — <title>
      - <what was done>
      EOF
      ```

      It **rewrites** — never appends to — `## Session RAM Status` with exactly Focus, Repos and Open
      loops; puts the block **above** the older ones (a block with the same heading is replaced, so a
      second save in one session updates it); stamps the header; trims to the **3 most recent** blocks,
      moving the rest unchanged and device-tagged (`### YYYY-MM-DD · {device} — …`) to the top of
      `main/session-archive.md`, along with any other Status key or loose recap paragraph; then runs the
      shape check. It prints JSON: `{"path", "archived", "check"}`. If `check.ok` is false, fix by hand
      before uploading. `{"error": …}` with exit 2 means a bad flag and nothing was written — fix it and rerun.

      Repeat `--repo` and `--loop` as needed, at most 5 each. Repos are **path and branch only** —
      never clean, dirty, committed, merged or a HEAD hash (Rule 5). Per-project detail (worktrees, plan
      numbers, test counts, decisions) belongs in that project's Timeline through `save project`, not here.
      Fallback without Python: edit the file by hand to the same shape
- [ ] **Step 4u**: **Usage report.** Use the `usage_report.py status` from Step 2. When it printed
      `recording`, ask once with the question tool: "Keep recording this session's workflow and token
      use?" (options: "Keep recording" / "Stop recording"). On keep, run `python3 mcp-spike/usage_report.py
      write`; on stop, run `python3 mcp-spike/usage_report.py stop` instead, which writes the report one
      last time and turns recording off, so later saves leave it as it is. On any other status, run
      `write` without asking. If the output holds a path, add "Usage report: `<path>`" to the final
      report line, plus "(recording stopped)" after a stop. If it prints `not-recording`, say nothing.
      If it prints `warning: …`, show that one line and continue — it never blocks the save.
      When recording, ask the question **in the same response** as Step 4's write, so the answer
      arrives with nothing left to read; then run `write` or `stop` together with the upload
- [ ] **Step 5**: If project work happened this session, suggest — but do not run — `save project` so the project Timeline gets its own entry. If study on a learning topic happened, likewise suggest `save learning`. If job-search work happened — a search run, a tailored CV, a status change — likewise suggest `save career`. If the session made a real engineering decision with a trade-off, or ran a debugging hunt of several steps, likewise suggest `journal this session` (engineering-journal) — once, never run it
- [ ] **Sync upload**: if `device/sync.md` exists, run `python3 mcp-spike/sync_git.py save "save memory"`
      in the **same response** as the Step 4 write (or as the Step 4u `write`/`stop` when you asked).
      When `save project` ran just before in the same request and skipped its upload, label it
      `"save project {name} + memory"`; one upload carries both.
      - `pushed` → say nothing. `offline` → one line: *"offline — working locally, will upload next save"*
      - anything else (`rejected`, `needs-answers`, `blocked`) → now read `session-briefing` Step 0s and
        follow it exactly; never work around a `blocked`
      - A `blocked` result naming a `main/ram/` file means another laptop's RAM was edited. Show the reason
        and stop. Its `Undo with: git restore …` command is the way out: offer it, and run it only after the
        user confirms that any text worth keeping has been copied into their own RAM first
- [ ] **Step 6**: Report: 'Memory saved.' — plus 'Usage report: `<path>`' when Step 4u wrote one

## Rules

1. Only update main-memory.md when genuine new knowledge about the user or the companion has emerged
2. Own RAM is always updated on save. Another laptop's RAM file is never edited. If one needs
   changing, stop and tell the user
3. RAM is RAM, not a log: at most 3 session blocks. Older blocks move to `main/session-archive.md`
   unchanged, device-tagged. Never summarise or delete them on the way out
4. Bare `"save"` belongs to this skill. It never writes project or learning files — it suggests `save project` or `save learning` and lets the user decide
5. **RAM never records git state.** "Uncommitted", "clean", "merged as abc123" are stale the moment
   work happens on another laptop or in another session. RAM names the repo and branch; the brief
   reads the state from git
6. The Status section is rewritten each save, not appended to. A paragraph labelled "superseded"
   is a sign it should have been replaced

## Level History

- **Lv.2** — Session RAM with a 3-session cap and verbatim archive; suggests `save project`
- **Lv.3** — Also suggests `save learning` after a study session
- **Lv.4** — A fixed Status shape (Focus, Repos, Open loops), rewritten each
  save; `trim` moves anything else out verbatim and `check` lints the result; no git state in RAM
- **Lv.5** — Also suggests `journal this session` after a session with a real
  engineering decision or a multi-step debugging hunt
- **Lv.6** — Step 4u writes the per-prompt workflow and token report
  (`outputs/usage-reports/`) for a session that session-briefing marked as recorded
- **Lv.7** — On a recorded session Step 4u first asks whether to keep
  recording; "Stop recording" runs `usage_report.py stop` (last report, then recording off)
- **Lv.8** — Current behaviour (2026-11-30): two calls when nothing needs asking. `ram.py show`
  reads only the header, Status and newest block; `ram.py save` rewrites Status, adds the block,
  stamps, trims and checks in one command; the upload command is written here and runs in the same
  response, with Step 0s read only on a non-`pushed` result; after `save project` in the same request,
  one upload carries both. A 29 Nov save took 6 calls (about 80k weighted tokens) for this
