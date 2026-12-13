# quiz/

Quiz files for the Quiz Player and the answers it saves. The player is a separate local app; its address is `quiz-url` in `context/40-personal.md`. Everything here except this file is personal, so it never goes into the framework repository.

| Folder | Holds | Written by |
|---|---|---|
| `daily/YYYY-MM-DD.json` | One set per day: new questions + reviews of misses | the `quiz` skill |
| `topics/<slug>.json` | A reusable quiz per note or topic (`stories-*` are tagged `confidential`) | the `quiz` skill |
| `imported/<id>.json` | Files dropped into the player | the player |
| `results/<quiz-id>/<started-at>.json` | Every attempt, saved after each answer; `mode` is `full`, `auto` (auto-checked questions only, listed in `questionIds`) or `replay` | the player |
| `_drafts/` | Parts of a big daily set while it is being written; merged, then deleted (the player doesn't list it) | the `quiz` skill |
| `concept-map.json` | Which learning concept each older question tests. Not a quiz file; the player ignores it | `quiz_check.py map-concepts` |

Rules:
- Schema `quiz/v1`; one JSON object per file; every question has a **global, stable id** (`solid-ocp-02`).
- A question never changes once used: an edit is a new question with a new id. A review in a later daily quiz keeps the original id, so its history stays joined up.
- A question may name the learning concept it tests (`"concept": "outbox-pattern"`). Its answers then count toward that concept's rating in `learning/`. An older question without the field is matched through `concept-map.json` and never edited.
- Story and work content only in quizzes tagged `confidential`.
- Check a file with `python3 mcp-spike/quiz_check.py validate quiz/topics/<file>.json`.
