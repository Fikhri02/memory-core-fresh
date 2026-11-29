#!/usr/bin/env python3
"""Claude Code SessionStart hook: ask once per session whether to record its workflow and token use.

session-briefing Step 0u asks the same question, but the briefing can be skipped. Registered as a
SessionStart hook, this asks every session, briefing or not. It only tells Claude to ask: nothing is
recorded until the user says yes and Claude runs `usage_report.py mark`. Silent when the session is
already marked or declined, and after a compaction.

Register it in ~/.claude/settings.json, with the path to your own memory root:

    "hooks": {"SessionStart": [{"hooks": [{"type": "command", "timeout": 10,
        "command": "python3 /path/to/memory-root/mcp-spike/usage_recording_ask.py"}]}]}
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "mcp-spike" / "usage_report.py"
MARKERS = ROOT / "device" / "usage-recording"


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    sid = str(data.get("session_id") or "")
    if not sid or data.get("source") == "compact" or not SCRIPT.is_file():
        return 0
    if (MARKERS / sid).is_file() or (MARKERS / f"{sid}.no").is_file():
        return 0
    run = f"python3 {SCRIPT} --session {sid}"
    context = (
        "Usage recording: this session has not been asked yet. Before you answer the user's first "
        "message, ask once with the AskUserQuestion tool: \"Record this session's workflow and token "
        "use?\" with the options \"Yes, record it\" and \"No\". On yes run `" + run + " mark`; on no "
        "run `" + run + " decline`. Then carry on with their message. Ask this even though the session "
        "briefing is skipped, and never record without a yes."
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
