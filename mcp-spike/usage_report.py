#!/usr/bin/env python3
"""Per-session workflow and token report from a Claude Code transcript.

For a session the user opted into (session-briefing asks, `mark` records the yes), `write` reads
`~/.claude/projects/*/<session-id>.jsonl` and its `<session-id>/subagents/`, and writes
`outputs/usage-reports/YYYY-MM-DD-<id8>.md` under the memory root (outputs/ never syncs): one section per user prompt with the
reasoning, skills, tools and subagents that followed it and the tokens each took.

Never copies raw commands, file contents or tool results: tools are named by their description,
path or name only. `status` and `write` never fail a save: problems print one `warning:` line.

Usage:
    python3 mcp-spike/usage_report.py status | mark | decline | write | stop  [--session ID] [--root DIR] [--projects DIR]

`stop` ends recording mid-session (save-memory asks): it writes the report one last time, then
removes the yes and records a no, so later saves leave that report as it is and nothing asks again.

Stdlib only. To ask at every session start even when the briefing is skipped, register
`mcp-spike/usage_recording_ask.py` as a Claude Code SessionStart hook (see its docstring).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path

# Cost weights in fresh-input-token equivalents. Source: claude-api skill pricing notes (cached
# 2026-11-03) — cache writes 1.25x (5 min) / 2x (1 h), output 5x input on current models; cache
# reads 0.05x on Opus 5.5 / Sonnet 5.5, 0.025x on Fable 5.1 / 5.2 and Mythos 5.1 / 5.2, 0.1x otherwise.
WEIGHT_FRESH, WEIGHT_WRITE_5M, WEIGHT_WRITE_1H, WEIGHT_OUTPUT = 1.0, 1.25, 2.0, 5.0
READ_WEIGHTS = (("claude-opus-5-5", 0.05), ("claude-sonnet-5-5", 0.05), ("claude-fable-5-2", 0.025),
                ("claude-fable-5-1", 0.025), ("claude-mythos-5-2", 0.025), ("claude-mythos-5-1", 0.025))
DEFAULT_READ_WEIGHT = 0.1
# Base input price per model ($/MTok, claude-api skill table cached 2026-11-03). Weighted totals are in
# Claude Opus 5.5 fresh-input equivalents, so a call is scaled by its model's base price over Opus 5.5's.
BASE_PRICES = (("claude-fable-5-2", 8.0), ("claude-mythos-5-2", 8.0), ("claude-fable-5-1", 10.0),
               ("claude-mythos-5-1", 10.0), ("claude-fable-5", 10.0), ("claude-mythos-5", 10.0),
               ("claude-opus-5-5", 4.0), ("claude-opus-5", 5.0), ("claude-opus-4", 5.0),
               ("claude-sonnet-5-5", 2.0), ("claude-sonnet-5", 2.0), ("claude-sonnet-4", 3.0),
               ("claude-haiku-5-5", 0.1), ("claude-haiku-4", 1.0))
REFERENCE_PRICE = 4.0  # Claude Opus 5.5


def price_ratio(model: str) -> float:
    for prefix, price in BASE_PRICES:
        if model.startswith(prefix):
            return price / REFERENCE_PRICE
    return 1.0


def read_weight(model: str) -> float:
    for prefix, w in READ_WEIGHTS:
        if model.startswith(prefix):
            return w
    return DEFAULT_READ_WEIGHT

# --- transcript model ------------------------------------------------------------------------


@dataclass
class Usage:
    fresh: int = 0
    write_5m: int = 0
    write_1h: int = 0
    read: int = 0
    output: int = 0
    thinking: int = 0

    def weighted(self, model: str = "") -> float:
        """Cost-weighted total in Claude Opus 5.5 fresh-input-token equivalents, at the given model's prices."""
        return price_ratio(model) * (self.fresh * WEIGHT_FRESH + self.write_5m * WEIGHT_WRITE_5M
                                     + self.write_1h * WEIGHT_WRITE_1H + self.read * read_weight(model)
                                     + self.output * WEIGHT_OUTPUT)

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(self.fresh + other.fresh, self.write_5m + other.write_5m, self.write_1h + other.write_1h,
                     self.read + other.read, self.output + other.output, self.thinking + other.thinking)


@dataclass
class ToolUse:
    id: str
    name: str
    label: str


@dataclass
class Call:
    msg_id: str
    ts: str
    usage: Usage
    tools: list[ToolUse] = field(default_factory=list)
    thinking_text: str = ""
    skill: str | None = None
    model: str = ""


@dataclass
class Prompt:
    index: int
    ts: str
    text: str
    calls: list[Call] = field(default_factory=list)


SYSTEM_PREFIXES = ("<task-notification>", "<system-reminder>", "<command-", "Base directory for this skill:")
# Text blocks the client injects next to a typed prompt; dropped from the prompt text.
INJECTED_PREFIXES = SYSTEM_PREFIXES + ("<browser_instruction>", "<ide_selection>", "<ide_opened_file>", "<ide_diagnostics>")
PATH_TOOLS = {"Read", "Edit", "Write", "NotebookEdit"}


def find_transcript(session_id: str, projects_dir: Path) -> Path | None:
    """The transcript for a session id, searched across every Claude Code project folder."""
    if not session_id or not projects_dir.is_dir():
        return None
    for d in sorted(projects_dir.iterdir()):
        p = d / f"{session_id}.jsonl"
        if p.is_file():
            return p
    return None


def read_records(path: Path) -> tuple[list[dict], int]:
    """Parse a JSONL transcript line by line; returns (records, unparseable line count)."""
    records: list[dict] = []
    bad = 0
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            if isinstance(r, dict):
                records.append(r)
            else:
                bad += 1
    return records, bad


def _text_of(content) -> str | None:
    """The text of a user message, or None when it carries no text (tool results only)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
        typed = [t for t in parts if not t.lstrip().startswith(INJECTED_PREFIXES)]
        if parts and not typed:
            return parts[0]  # only injected text: is_prompt rejects it by prefix
        return "\n".join(typed) if typed else None
    return None


SHELL_OUTPUT_PREFIXES = ("<bash-stdout>", "<bash-stderr>", "<local-command-stdout>", "<local-command-stderr>")
QUEUED_SYSTEM_PREFIXES = ("<agent-message", "<task-notification>")
_TAG = re.compile(r"<(command-name|command-args)>(.*?)</\1>", re.S)


_PASTE = re.compile(r"<pasted_content[^>]*>(.*?)</pasted_content>", re.S)


def _summarise_pastes(text: str) -> str:
    """Replace pasted blocks with '(pasted N lines)' so raw pastes never reach a heading."""
    if "<pasted_content" not in text:
        return text
    out = _PASTE.sub(lambda m: f" (pasted {len(m.group(1).strip(chr(10)).splitlines()) or 1} lines) ", text)
    return " ".join(out.split())


def _slash_label(text: str) -> str | None:
    """'/name args' for a typed slash command record, else None."""
    found = dict(_TAG.findall(text))
    name = found.get("command-name", "").strip()
    if not name:
        return None
    args = " ".join(found.get("command-args", "").split())
    return f"{name} {args}".strip()


def prompt_text(r: dict) -> str | None:
    """The display text of something the person typed, or None for tool results and system text.

    Covers typed user records, slash commands (shown as '/name args'), shell commands typed with '!'
    (shown as '(shell command)', never the command), and prompts typed while Claude was working,
    which arrive as queued_command attachments. Shell output is never prompt text."""
    if r.get("type") == "attachment":
        a = r.get("attachment") or {}
        if (a.get("type") != "queued_command" or a.get("commandMode") != "prompt"
                or (a.get("origin") or {}).get("kind") != "human"):
            return None
        text = _text_of(a.get("prompt"))
        stripped = (text or "").strip()
        if not stripped or stripped.startswith(QUEUED_SYSTEM_PREFIXES + INJECTED_PREFIXES + SHELL_OUTPUT_PREFIXES):
            return None
        return _summarise_pastes(stripped)
    if r.get("type") != "user" or r.get("isMeta") or r.get("isCompactSummary") or r.get("sourceToolUseID"):
        return None
    text = _text_of((r.get("message") or {}).get("content"))
    stripped = (text or "").strip()
    if not stripped:
        return None
    if stripped.startswith(("<command-message>", "<command-name>")):
        return _slash_label(stripped)
    if stripped.startswith("<bash-input>"):
        return "(shell command)"
    if stripped.startswith(INJECTED_PREFIXES + SHELL_OUTPUT_PREFIXES):
        return None
    return _summarise_pastes(stripped)


def is_prompt(r: dict) -> bool:
    """True for a record that is something the person typed, not a tool result or system text."""
    return prompt_text(r) is not None


def tool_label(name: str, inp: dict) -> str:
    """A safe label: description, path or name — never a command, content or result."""
    inp = inp if isinstance(inp, dict) else {}
    if name == "Bash":
        return str(inp.get("description") or "(no description)")
    if name in PATH_TOOLS:
        return str(inp.get("file_path") or inp.get("notebook_path") or name)
    if name == "Agent":
        return str(inp.get("description") or "(no description)")
    if name == "Skill":
        return str(inp.get("skill") or "(unnamed skill)")
    return name


def _usage(raw: dict) -> Usage:
    cache = raw.get("cache_creation") or {}
    write_total = raw.get("cache_creation_input_tokens") or 0
    if cache:
        w5, w1 = cache.get("ephemeral_5m_input_tokens") or 0, cache.get("ephemeral_1h_input_tokens") or 0
    else:
        w5, w1 = write_total, 0
    details = raw.get("output_tokens_details") or {}
    return Usage(fresh=raw.get("input_tokens") or 0, write_5m=w5, write_1h=w1,
                 read=raw.get("cache_read_input_tokens") or 0, output=raw.get("output_tokens") or 0,
                 thinking=details.get("thinking_tokens") or 0)


def _assistant_call(r: dict) -> tuple[str, dict] | None:
    m = r.get("message") if r.get("type") == "assistant" else None
    if not isinstance(m, dict) or not m.get("usage") or m.get("model") == "<synthetic>":
        return None
    return str(m.get("id") or r.get("requestId") or id(r)), m


def _add_content(call: Call, content) -> None:
    for b in content or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "tool_use":
            name = str(b.get("name") or "?")
            call.tools.append(ToolUse(str(b.get("id") or ""), name, tool_label(name, b.get("input") or {})))
        elif b.get("type") == "thinking" and (b.get("thinking") or "").strip():
            call.thinking_text = (call.thinking_text + " " + b["thinking"].strip()).strip()


def calls_from(records: list[dict]) -> list[Call]:
    """One Call per API message: records sharing a message id are merged, usage counted once."""
    by_id: dict[str, Call] = {}
    order: list[Call] = []
    for r in records:
        got = _assistant_call(r)
        if not got:
            continue
        mid, m = got
        call = by_id.get(mid)
        if call is None:
            call = Call(mid, str(r.get("timestamp") or ""), _usage(m["usage"]), model=str(m.get("model") or ""))
            by_id[mid] = call
            order.append(call)
        if call.skill is None and r.get("attributionSkill"):
            call.skill = str(r["attributionSkill"])
        _add_content(call, m.get("content"))
    return order


def group_prompts(records: list[dict]) -> list[Prompt]:
    """Prompts in order, each holding the calls made after it; calls before any prompt go to prompt 0."""
    prompts: list[Prompt] = []
    current: Prompt | None = None
    seen: dict[str, Call] = {}
    last_queued = False
    for r in records:
        text = prompt_text(r)
        if text is not None:
            queued = r.get("type") == "attachment"
            if current is not None and not queued and last_queued and current.text == text and not current.calls:
                continue  # the same typed prompt recorded twice: once queued, once as a user record
            current = Prompt(len(prompts) + (0 if prompts and prompts[0].index == 0 else 1), str(r.get("timestamp") or ""),
                             text)
            prompts.append(current)
            last_queued = queued
            continue
        got = _assistant_call(r)
        if not got:
            continue
        mid, _ = got
        if mid in seen:
            for c in calls_from([r]):
                existing = seen[mid]
                existing.tools.extend(c.tools)
                if c.thinking_text:
                    existing.thinking_text = (existing.thinking_text + " " + c.thinking_text).strip()
                if existing.skill is None:
                    existing.skill = c.skill
            continue
        call = calls_from([r])[0]
        seen[mid] = call
        if current is None:
            current = Prompt(0, call.ts, "(session start)")
            prompts.append(current)
        current.calls.append(call)
    return prompts


# --- attribution -----------------------------------------------------------------------------


@dataclass
class Subagent:
    tool_use_id: str
    description: str
    model: str
    finished: bool
    calls: list[Call] = field(default_factory=list)
    agent_id: str = ""
    parent_agent_id: str = ""
    depth: int = 1


USAGE_FIELDS = ("fresh", "write_5m", "write_1h", "read", "output", "thinking")


def tool_shares(call: Call) -> list[tuple[ToolUse | None, Usage]]:
    """A call's usage split evenly across its tools (remainder to the first); None means the reply."""
    if not call.tools:
        return [(None, call.usage)]
    n = len(call.tools)
    shares = [Usage() for _ in range(n)]
    for f in USAGE_FIELDS:
        total = getattr(call.usage, f)
        base, rem = divmod(total, n)
        for i, s in enumerate(shares):
            setattr(s, f, base + (rem if i == 0 else 0))
    return list(zip(call.tools, shares))


def load_subagents(session_dir: Path, main_ids: frozenset[str] | set[str] = frozenset()) -> list[Subagent]:
    """Every subagent transcript of a session, with its meta (description, model, launching tool id).

    Calls whose message id is already in the main thread (a fork copies the parent's context) are
    dropped so they are not counted twice. A subagent file that can't be read is skipped."""
    folder = session_dir / "subagents"
    if not folder.is_dir():
        return []
    subs: list[Subagent] = []
    for jl in sorted(folder.glob("agent-*.jsonl")):
        try:
            meta_path = jl.with_name(jl.name[: -len(".jsonl")] + ".meta.json")
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
            except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                meta = {}
            if not isinstance(meta, dict):
                meta = {}
            records, _ = read_records(jl)
            calls = [c for c in calls_from(records) if c.msg_id not in main_ids]
            model = str(meta.get("pickedEffortModel") or next((c.model for c in calls if c.model), "")
                        or meta.get("model") or "")
            depth = meta.get("spawnDepth") if isinstance(meta.get("spawnDepth"), int) else 1
            subs.append(Subagent(str(meta.get("toolUseId") or ""), str(meta.get("description") or jl.stem),
                                 model, meta.get("finished") is True, calls,
                                 agent_id=jl.stem[len("agent-"):], parent_agent_id=str(meta.get("parentAgentId") or ""),
                                 depth=depth))
        except Exception:  # one unreadable subagent never drops the report
            continue
    return subs


def link_subagents(prompts: list[Prompt], subs: list[Subagent]) -> tuple[dict[int, list[Subagent]], list[Subagent]]:
    """Subagents grouped under the prompt whose Agent call launched them; the rest are unlinked."""
    owner: dict[str, int] = {}
    for p in prompts:
        for c in p.calls:
            for t in c.tools:
                if t.id:
                    owner[t.id] = p.index
    linked: dict[int, list[Subagent]] = {}
    prompt_of: dict[str, int] = {}
    pending: list[Subagent] = []
    for s in subs:
        if s.tool_use_id and s.tool_use_id in owner and not s.parent_agent_id:
            linked.setdefault(owner[s.tool_use_id], []).append(s)
            prompt_of[s.agent_id] = owner[s.tool_use_id]
        else:
            pending.append(s)
    # Agents launched by other agents follow their parent's prompt, however deep.
    progress = True
    while pending and progress:
        progress = False
        for s in list(pending):
            if s.parent_agent_id in prompt_of:
                idx = prompt_of[s.parent_agent_id]
                group = linked[idx]
                parent_pos = max(i for i, x in enumerate(group) if x.agent_id == s.parent_agent_id
                                 or x.parent_agent_id == s.parent_agent_id)
                group.insert(parent_pos + 1, s)
                prompt_of[s.agent_id] = idx
                pending.remove(s)
                progress = True
    unlinked = [s for s in pending]
    return linked, unlinked


# --- report ----------------------------------------------------------------------------------

REPORT_DIR = Path("outputs") / "usage-reports"
MARKER_DIR = Path("device") / "usage-recording"
MAX_LABELS = 5


def marker_path(root: Path, sid: str) -> Path:
    return root / MARKER_DIR / sid


def _local(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    except (ValueError, AttributeError):
        return None


def report_path(root: Path, sid: str, first_ts: str) -> Path:
    when = _local(first_ts) or datetime.now().astimezone()
    return root / REPORT_DIR / f"{when:%Y-%m-%d}-{sid[:8]}.md"


def fmt(n: float) -> str:
    if n >= 1e6:
        return f"{n / 1e6:.2f}M"
    if n >= 1e3:
        return f"{n / 1e3:.1f}k"
    return f"{n:.0f}"


def _calls_weight(calls: list[Call]) -> float:
    return sum(c.usage.weighted(c.model) for c in calls)


def _calls_usage(calls: list[Call]) -> Usage:
    total = Usage()
    for c in calls:
        total = total + c.usage
    return total


def _short(text: str, n: int) -> str:
    one = " ".join(text.split())
    return one if len(one) <= n else one[: n - 1] + "…"


MASK = "•••"
_SECRET_KV = re.compile(
    r"(?i)\b([\w.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key"
    r"|connection[_-]?string)[\w.-]*)(['\"]?\s*[:=]\s*)(['\"]?)([^\s'\",;]+)")
# "ApiKey is Zx9…" in prose: only a long value with a digit counts, so "the API key is committed" stays readable
_SECRET_PROSE = re.compile(r"(?i)\b((?:api[_-]?key|secret|token|password)\s+(?:is|was)\s+)([A-Za-z0-9+/_-]{12,})")
_SECRET_PATTERNS = (
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), MASK),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), MASK),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]{20,}=*"), "Bearer " + MASK),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), MASK),
)
_BASE64_RUN = re.compile(r"[A-Za-z0-9+]{40,}={0,2}")


def mask_secrets(text: str) -> str:
    """Hide secret-shaped strings: key=value pairs for password/secret/token/key names, AWS key ids,
    sk- keys, bearer tokens, long hex runs and long base64 runs (with a digit, without '/', so paths stay)."""
    text = _SECRET_KV.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{MASK}", text)
    text = _SECRET_PROSE.sub(lambda m: m.group(1) + MASK if any(ch.isdigit() for ch in m.group(2)) else m.group(0), text)
    for pattern, repl in _SECRET_PATTERNS:
        text = pattern.sub(repl, text)
    return _BASE64_RUN.sub(lambda m: MASK if any(ch.isdigit() for ch in m.group(0)) else m.group(0), text)


def short_label(label: str, n: int = 70) -> str:
    """A label for display: paths show ~ for home and keep their tail (the file name); text is cut at the end."""
    if label.startswith("/"):
        home = str(Path.home())
        if label.startswith(home + "/"):
            label = "~" + label[len(home):]
        return label if len(label) <= n else "…" + label[-(n - 1):]
    return _short(label, n)


def _quote(text: str) -> str:
    return text.replace('"', "'")


def _subagent_line(s: Subagent) -> str:
    use = _calls_usage(s.calls)
    model = f" ({s.model})" if s.model else ""
    running = "" if s.finished else " (still running)"
    lead = "  " * max(s.depth - 1, 0) + ("- ↳ " if s.parent_agent_id else "- ")
    return (f'{lead}Agent "{_quote(s.description)}"{model} · {len(s.calls)} calls · weighted {fmt(_calls_weight(s.calls))}'
            f" · out {fmt(use.output)}{running}")


def _prompt_section(p: Prompt, subs: list[Subagent]) -> list[str]:
    use = _calls_usage(p.calls)
    when = _local(p.ts)
    clock = f" · {when:%H:%M}" if when else ""
    lines = [f'## Prompt {p.index}{clock} · "{_quote(_short(mask_secrets(p.text), 80))}"   '
             f"{len(p.calls)} calls · weighted {fmt(_calls_weight(p.calls))} · out {fmt(use.output)}", ""]
    if use.thinking:
        excerpt = " ".join(c.thinking_text for c in p.calls if c.thinking_text)
        tail = f' — "{_quote(_short(mask_secrets(excerpt), 200))}"' if excerpt else ""
        lines.append(f"- Reasoning {fmt(use.thinking)} tokens{tail}")
    tools: dict[str, dict] = {}
    reply = 0.0
    written = 0.0
    for c in p.calls:
        writes = Usage(write_5m=c.usage.write_5m, write_1h=c.usage.write_1h)
        written += writes.weighted(c.model)
        rest = Call(c.msg_id, c.ts, Usage(fresh=c.usage.fresh, read=c.usage.read, output=c.usage.output,
                                          thinking=c.usage.thinking), c.tools, c.thinking_text, c.skill, c.model)
        for t, share in tool_shares(rest):
            w = share.weighted(c.model)
            if t is None:
                reply += w
                continue
            g = tools.setdefault(t.name, {"count": 0, "weight": 0.0, "labels": []})
            g["count"] += 1
            g["weight"] += w
            if t.label != t.name and t.label not in g["labels"]:
                g["labels"].append(t.label)
    for name, g in sorted(tools.items(), key=lambda kv: -kv[1]["weight"]):
        labels = g["labels"]
        shown = ", ".join(f'"{_quote(short_label(lb))}"' for lb in labels[:MAX_LABELS])
        more = f", +{len(labels) - MAX_LABELS} more" if len(labels) > MAX_LABELS else ""
        detail = f" — {shown}{more}" if shown else ""
        lines.append(f"- {name} ×{g['count']} · weighted {fmt(g['weight'])}{detail}")
    loaded: dict[str, float] = {}
    for c in p.calls:
        if c.skill:
            loaded[c.skill] = loaded.get(c.skill, 0.0) + c.usage.weighted(c.model)
    for skill, w in sorted(loaded.items(), key=lambda kv: -kv[1]):
        lines.append(f"- while {skill} loaded · weighted {fmt(w)}")
    if reply:
        lines.append(f"- Reply · weighted {fmt(reply)}")
    if written:
        lines.append(f"- Context written to cache · weighted {fmt(written)}")
    lines.extend(_subagent_line(s) for s in subs)
    lines.append("")
    return lines


def render(sid: str, prompts: list[Prompt], linked: dict[int, list[Subagent]], unlinked: list[Subagent]) -> str:
    main_calls = [c for p in prompts for c in p.calls]
    sub_all = [s for subs in linked.values() for s in subs] + unlinked
    sub_calls = [c for s in sub_all for c in s.calls]
    stamps = [t for t in (_local(c.ts) for c in main_calls) if t] + [t for t in (_local(p.ts) for p in prompts) if t]
    start = min(stamps).strftime("%Y-%m-%d %H:%M") if stamps else "?"
    end = max(stamps).strftime("%Y-%m-%d %H:%M") if stamps else "?"
    models = sorted({c.model for c in main_calls + sub_calls if c.model})
    typed = [p for p in prompts if p.index > 0]
    out = [f"# Session {sid[:8]} — {start[:10]}", "",
           f"- **Session**: `{sid}`", f"- **Time**: {start} → {end}", f"- **Models**: {', '.join(models) or '?'}",
           f"- **Prompts**: {len(typed)} · **Main-thread calls**: {len(main_calls)} · **Subagents**: {len(sub_all)}", "",
           "Weighted = Claude Opus 5.5 fresh-input-token equivalents: each call at its own model's prices, with cache "
           "reads, cache writes and output at their price ratios.",
           "A tool line counts the calls that issued that tool, with each call's reads and output split evenly across "
           "its tools. Cache writes (new context, including large tool results and rebuilds after an idle gap) are "
           "shown on their own \"Context written to cache\" line. Thinking tokens are part of output.", "",
           "| | Calls | Fresh | Cache write | Cache read | Output | Thinking | Weighted |",
           "|---|---|---|---|---|---|---|---|"]
    for name, calls in (("Main thread", main_calls), ("Subagents", sub_calls)):
        use = _calls_usage(calls)
        out.append(f"| {name} | {len(calls)} | {fmt(use.fresh)} | {fmt(use.write_5m + use.write_1h)} | {fmt(use.read)} "
                   f"| {fmt(use.output)} | {fmt(use.thinking)} | {fmt(_calls_weight(calls))} |")
    total_of = {p.index: _calls_weight(p.calls) + sum(_calls_weight(s.calls) for s in linked.get(p.index, []))
                for p in prompts}
    out += ["", "## Top prompts (including their subagents)", ""]
    for p in sorted(prompts, key=lambda q: -total_of[q.index])[:5]:
        out.append(f'- Prompt {p.index} "{_quote(_short(mask_secrets(p.text), 60))}" · weighted {fmt(total_of[p.index])}')
    skill_weight: dict[str, float] = {}
    for c in main_calls:
        if c.skill:
            skill_weight[c.skill] = skill_weight.get(c.skill, 0.0) + c.usage.weighted(c.model)
    if skill_weight:
        out += ["", "## Top skills (calls made while the skill was loaded)", ""]
        for skill, w in sorted(skill_weight.items(), key=lambda kv: -kv[1])[:5]:
            out.append(f"- {skill} · weighted {fmt(w)}")
    if sub_all:
        out += ["", "## Top subagents", ""]
        for s in sorted(sub_all, key=lambda x: -_calls_weight(x.calls))[:5]:
            out.append("- " + _subagent_line(s).lstrip(" -↳"))
    out.append("")
    for p in prompts:
        out += _prompt_section(p, linked.get(p.index, []))
    if unlinked:
        out += ["## Unlinked subagents", ""]
        out += [_subagent_line(s) for s in unlinked]
        out.append("")
    return "\n".join(out)


def decline_path(root: Path, sid: str) -> Path:
    return root / MARKER_DIR / f"{sid}.no"


def _status(root: Path, sid: str, projects: Path) -> str:
    if not sid or find_transcript(sid, projects) is None:
        return "unavailable"
    if marker_path(root, sid).is_file():
        return "recording"
    return "declined" if decline_path(root, sid).is_file() else "not-recording"


def _write(root: Path, sid: str, projects: Path) -> str:
    if not sid:
        return "warning: no session id (CLAUDE_CODE_SESSION_ID unset)"
    if not marker_path(root, sid).is_file():
        return "not-recording"
    transcript = find_transcript(sid, projects)
    if transcript is None:
        return f"warning: no transcript found for session {sid[:8]}"
    records, bad = read_records(transcript)
    prompts = group_prompts(records)
    main_ids = {c.msg_id for p in prompts for c in p.calls}
    linked, unlinked = link_subagents(prompts, load_subagents(transcript.with_suffix(""), main_ids))
    first_ts = next((str(r.get("timestamp")) for r in records if r.get("timestamp")), "")
    path = report_path(root, sid, first_ts)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = render(sid, prompts, linked, unlinked)
    if bad:
        text += f"\n_{bad} transcript line(s) could not be read._\n"
    path.write_text(text, encoding="utf-8")
    return str(path.relative_to(root))


def _stop(root: Path, sid: str, projects: Path) -> str:
    """Write the report one last time, then turn recording off for this session."""
    if not sid:
        return "warning: no session id (CLAUDE_CODE_SESSION_ID unset)"
    if not marker_path(root, sid).is_file():
        return "not-recording"
    written = _write(root, sid, projects)
    marker_path(root, sid).unlink(missing_ok=True)
    d = decline_path(root, sid)
    d.parent.mkdir(parents=True, exist_ok=True)
    d.write_text(datetime.now().astimezone().isoformat(timespec="seconds") + "\n", encoding="utf-8")
    return f"stopped {sid[:8]} · {written}"


def _env_session() -> str:
    """The session id from the environment, only inside Claude Code itself — a Codex process started from a
    Claude Code shell inherits CLAUDE_CODE_SESSION_ID but must not record that session."""
    if os.environ.get("CLAUDECODE") != "1" or any(k.startswith("CODEX_") for k in os.environ):
        return ""
    return os.environ.get("CLAUDE_CODE_SESSION_ID", "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="usage_report.py", description="Per-session workflow and token report")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--session", default=None, help="session id (default: $CLAUDE_CODE_SESSION_ID)")
    ap.add_argument("--projects", default=str(Path.home() / ".claude" / "projects"))
    ap.add_argument("cmd", choices=("status", "mark", "decline", "write", "stop"))
    a = ap.parse_args(argv)
    root, projects = Path(a.root), Path(a.projects)
    sid = a.session or _env_session()
    try:
        if a.cmd == "status":
            print(_status(root, sid, projects))
        elif a.cmd == "mark":
            if not sid:
                print("warning: no session id (CLAUDE_CODE_SESSION_ID unset)")
            else:
                m = marker_path(root, sid)
                m.parent.mkdir(parents=True, exist_ok=True)
                m.write_text(datetime.now().astimezone().isoformat(timespec="seconds") + "\n", encoding="utf-8")
                decline_path(root, sid).unlink(missing_ok=True)
                print(f"marked {sid[:8]}")
        elif a.cmd == "decline":
            if not sid:
                print("warning: no session id (CLAUDE_CODE_SESSION_ID unset)")
            else:
                d = decline_path(root, sid)
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_text(datetime.now().astimezone().isoformat(timespec="seconds") + "\n", encoding="utf-8")
                print(f"declined {sid[:8]}")
        elif a.cmd == "stop":
            print(_stop(root, sid, projects))
        else:
            print(_write(root, sid, projects))
    except Exception as exc:  # never fail a save
        print(f"warning: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
