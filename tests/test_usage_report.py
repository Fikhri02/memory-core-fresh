"""Tests for mcp-spike/usage_report.py — per-session workflow and token report. Stdlib only."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import usage_report as u  # noqa: E402


def usage(fresh=0, write=0, read=0, out=0, w5=None, w1=None, thinking=None):
    d = {"input_tokens": fresh, "cache_creation_input_tokens": write,
         "cache_read_input_tokens": read, "output_tokens": out}
    if w5 is not None or w1 is not None:
        d["cache_creation"] = {"ephemeral_5m_input_tokens": w5 or 0, "ephemeral_1h_input_tokens": w1 or 0}
    if thinking is not None:
        d["output_tokens_details"] = {"thinking_tokens": thinking}
    return d


def asst(mid, content, use=None, ts="2026-11-29T10:00:00Z", skill=None, model="claude-opus-5-5"):
    r = {"type": "assistant", "timestamp": ts,
         "message": {"id": mid, "model": model, "content": content, "usage": use or usage()}}
    if skill:
        r["attributionSkill"] = skill
    return r


def user(text, ts="2026-11-29T10:00:00Z", **extra):
    r = {"type": "user", "timestamp": ts, "message": {"role": "user", "content": text}}
    r.update(extra)
    return r


def bash(tid, command, description=None):
    inp = {"command": command}
    if description is not None:
        inp["description"] = description
    return {"type": "tool_use", "id": tid, "name": "Bash", "input": inp}


def tool(tid, name, **inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def tool_result(tid, text):
    return {"type": "user", "timestamp": "2026-11-29T10:00:01Z",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}


def write_jsonl(path: Path, records, bad_lines=0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")
        for _ in range(bad_lines):
            f.write("{not json\n")
    return path


class Tmp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)


class Reader(Tmp):
    def test_duplicate_message_ids_merge_content_and_count_once(self):
        use = usage(fresh=2, read=100, out=10)
        recs = [asst("m1", [{"type": "thinking", "thinking": "plan it", "signature": "s"}], use),
                asst("m1", [{"type": "text", "text": "ok"}], use),
                asst("m1", [bash("t1", "ls -la", "List files")], use)]
        calls = u.calls_from(recs)
        self.assertEqual(len(calls), 1)
        c = calls[0]
        self.assertEqual(c.usage.read, 100)
        self.assertEqual(c.usage.output, 10)
        self.assertEqual(c.usage.fresh, 2)
        self.assertEqual(len(c.tools), 1)
        self.assertEqual(c.tools[0].label, "List files")
        self.assertEqual(c.thinking_text, "plan it")

    def test_cache_write_split_by_ttl(self):
        c = u.calls_from([asst("m1", [], usage(write=100, w5=30, w1=70))])[0]
        self.assertEqual((c.usage.write_5m, c.usage.write_1h), (30, 70))
        c = u.calls_from([asst("m2", [], usage(write=40))])[0]
        self.assertEqual((c.usage.write_5m, c.usage.write_1h), (40, 0))

    def test_thinking_tokens_from_details(self):
        c = u.calls_from([asst("m1", [], usage(out=50, thinking=40))])[0]
        self.assertEqual(c.usage.thinking, 40)

    def test_skill_attribution_kept(self):
        c = u.calls_from([asst("m1", [], skill="violet-skills:save-memory"), asst("m1", [])])[0]
        self.assertEqual(c.skill, "violet-skills:save-memory")

    def test_prompt_detection(self):
        self.assertTrue(u.is_prompt(user("commit")))
        self.assertTrue(u.is_prompt(user([{"type": "text", "text": "proceed"}])))
        self.assertFalse(u.is_prompt(tool_result("t1", "output")))
        self.assertFalse(u.is_prompt(user("hidden", isMeta=True)))
        self.assertFalse(u.is_prompt(user("<task-notification>\n<task-id>x</task-id>")))
        self.assertFalse(u.is_prompt(user("<system-reminder>note</system-reminder>")))
        self.assertFalse(u.is_prompt(user("Base directory for this skill: /x", sourceToolUseID="toolu_1")))
        self.assertFalse(u.is_prompt(user("Base directory for this skill: /x")))
        self.assertFalse(u.is_prompt(asst("m1", [{"type": "text", "text": "hi"}])))

    def test_injected_blocks_are_dropped_from_prompt_text(self):
        r = user([{"type": "text", "text": "<browser_instruction># Claude in Chrome…</browser_instruction>"},
                  {"type": "text", "text": "<ide_selection>x</ide_selection>"},
                  {"type": "text", "text": "proceed"}])
        self.assertTrue(u.is_prompt(r))
        self.assertEqual(u.group_prompts([r])[0].text, "proceed")
        only_injected = user([{"type": "text", "text": "<browser_instruction>…</browser_instruction>"}])
        self.assertFalse(u.is_prompt(only_injected))

    def test_compact_summary_is_not_a_prompt(self):
        self.assertFalse(u.is_prompt(user("This session is being continued…", isCompactSummary=True)))

    def test_group_prompts_assigns_calls_to_latest_prompt(self):
        recs = [user("a"), asst("m1", []), user("b"), asst("m2", []), tool_result("t", "x"), asst("m3", [])]
        prompts = u.group_prompts(recs)
        self.assertEqual([p.text for p in prompts], ["a", "b"])
        self.assertEqual([[c.msg_id for c in p.calls] for p in prompts], [["m1"], ["m2", "m3"]])
        self.assertEqual([p.index for p in prompts], [1, 2])

    def test_calls_before_first_prompt_go_to_session_start(self):
        prompts = u.group_prompts([asst("m0", []), user("a"), asst("m1", [])])
        self.assertEqual(prompts[0].index, 0)
        self.assertEqual(prompts[0].text, "(session start)")
        self.assertEqual([c.msg_id for c in prompts[0].calls], ["m0"])
        self.assertEqual(prompts[1].index, 1)

    def test_find_transcript_searches_all_project_dirs(self):
        projects = self.tmp / "projects"
        p = write_jsonl(projects / "-x-y" / "abc.jsonl", [user("a")])
        (projects / "-other").mkdir()
        self.assertEqual(u.find_transcript("abc", projects), p)
        self.assertIsNone(u.find_transcript("zzz", projects))
        self.assertIsNone(u.find_transcript("abc", self.tmp / "missing"))

    def test_unparseable_line_counted(self):
        p = write_jsonl(self.tmp / "s.jsonl", [user("a"), asst("m1", [])], bad_lines=1)
        recs, bad = u.read_records(p)
        self.assertEqual(bad, 1)
        self.assertEqual(len(recs), 2)

    def test_tool_labels(self):
        self.assertEqual(u.tool_label("Bash", {"command": "rm -rf x", "description": "Clean"}), "Clean")
        self.assertEqual(u.tool_label("Bash", {"command": "echo SECRET"}), "(no description)")
        self.assertEqual(u.tool_label("Read", {"file_path": "/x/a.md"}), "/x/a.md")
        self.assertEqual(u.tool_label("Edit", {"file_path": "/x/b.cs", "old_string": "SECRET"}), "/x/b.cs")
        self.assertEqual(u.tool_label("Write", {"file_path": "/x/c.py", "content": "SECRET"}), "/x/c.py")
        self.assertEqual(u.tool_label("Agent", {"description": "Write tests", "prompt": "SECRET"}), "Write tests")
        self.assertEqual(u.tool_label("Skill", {"skill": "violet-skills:save-memory", "args": "SECRET"}), "violet-skills:save-memory")
        self.assertEqual(u.tool_label("WebSearch", {"query": "SECRET"}), "WebSearch")


def subagent(session_dir: Path, agent_id: str, records, **meta) -> None:
    write_jsonl(session_dir / "subagents" / f"agent-{agent_id}.jsonl", records)
    (session_dir / "subagents" / f"agent-{agent_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


class Attribution(Tmp):
    def test_tool_split_even(self):
        call = u.Call("m1", "", u.Usage(output=10, read=100),
                      [u.ToolUse("a", "Bash", "x"), u.ToolUse("b", "Read", "y")])
        shares = u.tool_shares(call)
        self.assertEqual([(t.id, s.output, s.read) for t, s in shares], [("a", 5, 50), ("b", 5, 50)])
        call.usage = u.Usage(output=11, read=101)
        shares = u.tool_shares(call)
        self.assertEqual([(s.output, s.read) for _, s in shares], [(6, 51), (5, 50)])

    def test_reply_when_no_tools(self):
        call = u.Call("m1", "", u.Usage(output=7))
        self.assertEqual(u.tool_shares(call), [(None, u.Usage(output=7))])

    def test_subagent_linked_by_tool_use_id(self):
        prompts = u.group_prompts([user("go"), asst("m1", [tool("toolu_A", "Agent", description="Write tests")])])
        sd = self.tmp / "sess"
        subagent(sd, "a1", [asst("s1", [], usage(read=500, out=20))],
                 description="Write tests", model="opus", toolUseId="toolu_A", finished=True)
        subs = u.load_subagents(sd)
        linked, unlinked = u.link_subagents(prompts, subs)
        self.assertEqual(list(linked), [1])
        self.assertEqual(linked[1][0].description, "Write tests")
        self.assertEqual(linked[1][0].model, "claude-opus-5-5")  # the call's model beats the meta alias
        self.assertTrue(linked[1][0].finished)
        self.assertEqual(unlinked, [])

    def test_unlinked_subagent_is_kept(self):
        prompts = u.group_prompts([user("go"), asst("m1", [])])
        sd = self.tmp / "sess"
        subagent(sd, "a1", [asst("s1", [])], description="Fork", model="opus", toolUseId="toolu_ZZ", finished=True)
        linked, unlinked = u.link_subagents(prompts, u.load_subagents(sd))
        self.assertEqual(linked, {})
        self.assertEqual([s.description for s in unlinked], ["Fork"])

    def test_running_subagent_marked(self):
        sd = self.tmp / "sess"
        subagent(sd, "a1", [asst("s1", [])], description="A", toolUseId="t1")
        subagent(sd, "a2", [asst("s2", [])], description="B", toolUseId="t2", finished=False)
        self.assertEqual(sorted((s.description, s.finished) for s in u.load_subagents(sd)), [("A", False), ("B", False)])

    def test_subagent_calls_deduped(self):
        sd = self.tmp / "sess"
        subagent(sd, "a1", [asst("s1", [], usage(read=300)), asst("s1", [], usage(read=300))],
                 description="A", toolUseId="t1", finished=True)
        s = u.load_subagents(sd)[0]
        self.assertEqual(len(s.calls), 1)
        self.assertEqual(s.calls[0].usage.read, 300)

    def test_no_subagents_folder(self):
        self.assertEqual(u.load_subagents(self.tmp / "nothing"), [])


def run(argv, env_session=None):
    out = io.StringIO()
    old = u.os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    old_cc = u.os.environ.get("CLAUDECODE")
    if env_session:
        u.os.environ["CLAUDE_CODE_SESSION_ID"] = env_session
        u.os.environ["CLAUDECODE"] = "1"
    try:
        with redirect_stdout(out):
            code = u.main(argv)
    finally:
        u.os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        if old is not None:
            u.os.environ["CLAUDE_CODE_SESSION_ID"] = old
        if old_cc is None:
            u.os.environ.pop("CLAUDECODE", None)
        else:
            u.os.environ["CLAUDECODE"] = old_cc
    return code, out.getvalue().strip()


class ReportAndCli(Tmp):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "root"
        self.root.mkdir()
        self.projects = self.tmp / "projects"
        recs = [user("how about voucher?", ts="2026-11-29T09:15:00Z"),
                asst("m1", [{"type": "thinking", "thinking": "staging differs only in one line", "signature": "s"}],
                     usage(read=1000, out=40, thinking=30), ts="2026-11-29T09:15:05Z"),
                asst("m1", [bash("t1", "echo SECRETVALUE")], usage(read=1000, out=40, thinking=30)),
                asst("m1", [tool("t2", "Read", file_path="/x/a.md")], usage(read=1000, out=40, thinking=30)),
                tool_result("t1", "TOPSECRET output"),
                asst("m2", [tool("toolu_A", "Agent", description="Write voucher tests", prompt="SECRETPROMPT")],
                     usage(read=2000, out=10)),
                asst("m3", [{"type": "text", "text": "done"}], usage(read=500, out=5), ts="2026-11-29T09:20:00Z")]
        self.transcript = write_jsonl(self.projects / "-proj" / "s1.jsonl", recs)
        subagent(self.projects / "-proj" / "s1", "a1", [asst("x1", [], usage(read=400, out=100))],
                 description="Write voucher tests", model="opus", toolUseId="toolu_A", finished=True)

    def args(self, *cmd, session="s1"):
        return ["--root", str(self.root), "--projects", str(self.projects), "--session", session, *cmd]

    def test_weighted_total(self):
        use = u.Usage(fresh=10, write_5m=100, write_1h=100, read=1000, output=20)
        self.assertEqual(use.weighted(), 10 + 125 + 200 + 100 + 100)
        self.assertEqual(use.weighted("claude-opus-5-5"), 10 + 125 + 200 + 50 + 100)
        self.assertEqual(use.weighted("claude-fable-5-2"), 2 * (10 + 125 + 200 + 25 + 100))  # $8 base = 2× Opus 5.5

    def test_status_values(self):
        self.assertEqual(run(["--root", str(self.root), "--projects", str(self.projects), "status"])[1], "unavailable")
        self.assertEqual(run(self.args("status"))[1], "not-recording")
        self.assertEqual(run(self.args("status", session="nope"))[1], "unavailable")
        run(self.args("mark"))
        self.assertEqual(run(self.args("status"))[1], "recording")

    def test_session_from_environment(self):
        argv = ["--root", str(self.root), "--projects", str(self.projects), "status"]
        self.assertEqual(run(argv, env_session="s1")[1], "not-recording")

    def test_write_unmarked_writes_nothing(self):
        code, out = run(self.args("write"))
        self.assertEqual((code, out), (0, "not-recording"))
        self.assertFalse((self.root / "usage").exists())

    def test_mark_then_write_creates_report(self):
        self.assertEqual(run(self.args("mark")), (0, "marked s1"))
        self.assertTrue((self.root / "device" / "usage-recording" / "s1").is_file())
        code, out = run(self.args("write"))
        self.assertEqual(code, 0)
        self.assertEqual(out, "outputs/usage-reports/2026-11-29-s1.md")
        report = (self.root / out).read_text(encoding="utf-8")
        self.assertIn("## Prompt 1", report)
        self.assertIn("how about voucher?", report)
        self.assertIn("staging differs only in one line", report)
        self.assertIn('Agent "Write voucher tests"', report)
        self.assertIn("/x/a.md", report)
        first = len(report)
        run(self.args("write"))
        self.assertEqual(len((self.root / out).read_text(encoding="utf-8")), first)

    def test_no_raw_command_in_report(self):
        run(self.args("mark"))
        _, out = run(self.args("write"))
        report = (self.root / out).read_text(encoding="utf-8")
        self.assertIn("(no description)", report)
        for secret in ("SECRETVALUE", "TOPSECRET", "SECRETPROMPT", "echo "):
            self.assertNotIn(secret, report)

    def test_long_paths_keep_the_file_name(self):
        long = str(Path.home() / "projects" / ("deep-folder-" * 8) / "2026-11-28-voucher-redemption-design.md")
        shown = u.short_label(long)
        self.assertTrue(shown.startswith("~/") or shown.startswith("…"), shown)
        self.assertTrue(shown.endswith("2026-11-28-voucher-redemption-design.md"), shown)
        self.assertLessEqual(len(shown), 70)
        self.assertEqual(u.short_label("Compare voucher code"), "Compare voucher code")

    def test_missing_transcript_is_warning_exit0(self):
        run(self.args("mark", session="nope"))
        code, out = run(self.args("write", session="nope"))
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("warning:"), out)

    def test_unlinked_and_running_subagents_rendered(self):
        subagent(self.projects / "-proj" / "s1", "a2", [asst("y1", [], usage(read=10))],
                 description="Fork job", model="opus", toolUseId="toolu_none")
        run(self.args("mark"))
        _, out = run(self.args("write"))
        report = (self.root / out).read_text(encoding="utf-8")
        self.assertIn("Unlinked subagents", report)
        self.assertIn("Fork job", report)
        self.assertIn("(still running)", report)


def queued(text, kind="human", ts="2026-11-29T10:05:00Z"):
    return {"type": "attachment", "timestamp": ts,
            "attachment": {"type": "queued_command", "commandMode": "prompt", "origin": {"kind": kind},
                           "prompt": [{"type": "text", "text": text}]}}


class ReviewFixes(Tmp):
    def test_queued_human_prompt_starts_a_new_prompt(self):
        recs = [user("proceed"), asst("m1", []), tool_result("t", "x"),
                queued("can you do ddd for sales next?"), asst("m2", []),
                queued("<agent-message from=\"a1\">report</agent-message>", kind="peer"), asst("m3", [])]
        prompts = u.group_prompts(recs)
        self.assertEqual([p.text for p in prompts], ["proceed", "can you do ddd for sales next?"])
        self.assertEqual([[c.msg_id for c in p.calls] for p in prompts], [["m1"], ["m2", "m3"]])

    def test_slash_command_is_a_prompt(self):
        r = user("<command-message>violet-skills:save-memory</command-message>\n"
                 "<command-name>/violet-skills:save-memory</command-name>\n<command-args>now</command-args>",
                 origin={"kind": "human"})
        self.assertTrue(u.is_prompt(r))
        self.assertEqual(u.group_prompts([r])[0].text, "/violet-skills:save-memory now")

    def test_shell_output_is_never_prompt_text(self):
        for tag in ("bash-stdout", "bash-stderr", "local-command-stdout", "local-command-stderr"):
            self.assertFalse(u.is_prompt(user(f"<{tag}>aws_secret_access_key=ABC</{tag}>")), tag)
        r = user("<bash-input>cat .env</bash-input>")
        self.assertTrue(u.is_prompt(r))
        self.assertEqual(u.group_prompts([r])[0].text, "(shell command)")

    def test_cache_writes_get_their_own_line(self):
        call = u.Call("m1", "", u.Usage(write_1h=100_000, read=1000, output=10),
                      [u.ToolUse("a", "Bash", "List files")], model="claude-opus-5-5")
        section = "\n".join(u._prompt_section(u.Prompt(1, "", "go", [call]), []))
        self.assertIn("- Context written to cache · weighted 200.0k", section)
        bash_line = next(l for l in section.splitlines() if l.startswith("- Bash"))
        self.assertIn("weighted 100", bash_line)  # 1000 reads × 0.05 + 10 out × 5 = 100

    def test_secret_shaped_strings_are_masked(self):
        cases = {
            "the password=hunter2 in appsettings": "hunter2",
            "Secret: s3cr3tValue! leaked": "s3cr3tValue!",
            "api_key = 'abcDEF123456' found": "abcDEF123456",
            "aws id AKIAIOSFODNN7EXAMPLE here": "AKIAIOSFODNN7EXAMPLE",
            "key sk-ant-api03-abcdefghijklmnopqrstuv used": "sk-ant-api03-abcdefghijklmnopqrstuv",
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig": "eyJhbGciOiJIUzI1NiJ9.payload.sig",
            "hash 3f786850e387550fdab836ed7e6dc881de23001b4f2c1a7a in log": "3f786850e387550fdab836ed7e6dc881de23001b4f2c1a7a",
            "blob dGhpcyBpcyBhIHZlcnkgbG9uZyBiYXNlNjQgc3RyaW5nIHRoYXQgaXM= end": "dGhpcyBpcyBhIHZlcnkgbG9uZyBiYXNlNjQgc3RyaW5nIHRoYXQgaXM=",
        }
        for text, secret in cases.items():
            masked = u.mask_secrets(text)
            self.assertNotIn(secret, masked, text)
            self.assertIn("•••", masked, text)
        plain = "Staging differs only in the trade-in line; reading PosVoucherService next"
        self.assertEqual(u.mask_secrets(plain), plain)

    def test_bearer_prose_is_not_masked(self):
        for prose in ("JWT bearer registered with no authority", "AddJwtBearer() with no options",
                      "the Bearer scheme is configured"):
            self.assertEqual(u.mask_secrets(prose), prose)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz0123", u.mask_secrets("Bearer abcdefghijklmnopqrstuvwxyz0123"))

    def test_excerpts_and_headings_are_masked_in_the_report(self):
        call = u.Call("m1", "", u.Usage(output=50, thinking=40), thinking_text="I saw password=hunter2 in the config")
        section = "\n".join(u._prompt_section(u.Prompt(1, "", "token=abc123secret please fix", [call]), []))
        self.assertNotIn("hunter2", section)
        self.assertNotIn("abc123secret", section)

    def test_decline_is_remembered(self):
        root, projects = self.tmp / "root", self.tmp / "projects"
        write_jsonl(projects / "-p" / "s1.jsonl", [user("a")])
        argv = ["--root", str(root), "--projects", str(projects), "--session", "s1"]
        self.assertEqual(run(argv + ["decline"]), (0, "declined s1"))
        self.assertEqual(run(argv + ["status"])[1], "declined")
        self.assertEqual(run(argv + ["write"])[1], "not-recording")
        run(argv + ["mark"])
        self.assertEqual(run(argv + ["status"])[1], "recording")

    def test_stop_writes_a_last_report_then_stops_recording(self):
        root, projects = self.tmp / "root", self.tmp / "projects"
        write_jsonl(projects / "-p" / "s1.jsonl", [user("a")])
        argv = ["--root", str(root), "--projects", str(projects), "--session", "s1"]
        run(argv + ["mark"])
        code, out = run(argv + ["stop"])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("stopped s1 · outputs/usage-reports/"), out)
        report = root / out.split(" · ", 1)[1]
        self.assertTrue(report.is_file())
        self.assertEqual(run(argv + ["status"])[1], "declined")
        before = report.read_text()
        write_jsonl(projects / "-p" / "s1.jsonl", [user("a"), user("b")])
        self.assertEqual(run(argv + ["write"])[1], "not-recording")
        self.assertEqual(report.read_text(), before)

    def test_stop_on_an_unrecorded_session_does_nothing(self):
        root, projects = self.tmp / "root", self.tmp / "projects"
        write_jsonl(projects / "-p" / "s1.jsonl", [user("a")])
        argv = ["--root", str(root), "--projects", str(projects), "--session", "s1"]
        self.assertEqual(run(argv + ["stop"]), (0, "not-recording"))
        self.assertEqual(run(argv + ["status"])[1], "not-recording")
        self.assertFalse((root / "usage").exists())

    def test_mark_after_stop_resumes_recording(self):
        root, projects = self.tmp / "root", self.tmp / "projects"
        write_jsonl(projects / "-p" / "s1.jsonl", [user("a")])
        argv = ["--root", str(root), "--projects", str(projects), "--session", "s1"]
        run(argv + ["mark"]); run(argv + ["stop"]); run(argv + ["mark"])
        self.assertEqual(run(argv + ["status"])[1], "recording")


class MinorFixes(Tmp):
    def test_pasted_content_is_summarised(self):
        r = user('<pasted_content id="f1">[Service]\nWorkingDirectory=/var/www\nUser=web</pasted_content>\n\nplease review')
        self.assertEqual(u.group_prompts([r])[0].text, "(pasted 3 lines) please review")
        only = user('<pasted_content id="f2">a\nb</pasted_content>')
        self.assertEqual(u.group_prompts([only])[0].text, "(pasted 2 lines)")

    def test_nested_subagent_links_to_parent_prompt(self):
        prompts = u.group_prompts([user("go"), asst("m1", [tool("toolu_A", "Agent", description="Parent")])])
        sd = self.tmp / "sess"
        subagent(sd, "p1", [asst("s1", [])], description="Parent", toolUseId="toolu_A", finished=True, spawnDepth=1)
        subagent(sd, "c1", [asst("s2", [])], description="Child", toolUseId="toolu_X", finished=True,
                 spawnDepth=2, parentAgentId="p1")
        linked, unlinked = u.link_subagents(prompts, u.load_subagents(sd))
        self.assertEqual([s.description for s in linked[1]], ["Parent", "Child"])
        self.assertEqual(unlinked, [])
        section = "\n".join(u._prompt_section(prompts[0], linked[1]))
        self.assertIn('  - ↳ Agent "Child"', section)

    def test_fork_calls_shared_with_main_not_counted_twice(self):
        recs = [user("go"), asst("m1", [tool("toolu_F", "Agent", description="Fork it")], usage(read=100))]
        prompts = u.group_prompts(recs)
        sd = self.tmp / "sess"
        subagent(sd, "f1", [asst("m1", [], usage(read=100)), asst("x1", [], usage(read=50))],
                 description="Fork it", toolUseId="toolu_F", finished=True, isFork=True)
        subs = u.load_subagents(sd, main_ids={c.msg_id for p in prompts for c in p.calls})
        self.assertEqual([c.msg_id for c in subs[0].calls], ["x1"])

    def test_model_label_prefers_picked_model(self):
        sd = self.tmp / "sess"
        subagent(sd, "a1", [asst("s1", [], model="claude-opus-5-5")], description="A", toolUseId="t1",
                 model="opus", pickedEffortModel="claude-opus-5-5", finished=True)
        subagent(sd, "a2", [asst("s2", [], model="claude-haiku-5-5")], description="B", toolUseId="t2", finished=True)
        self.assertEqual(sorted((s.description, s.model) for s in u.load_subagents(sd)),
                         [("A", "claude-opus-5-5"), ("B", "claude-haiku-5-5")])

    def test_synthetic_records_are_not_calls(self):
        calls = u.calls_from([asst("m1", [], model="<synthetic>"), asst("m2", [])])
        self.assertEqual([c.msg_id for c in calls], ["m2"])
        prompts = u.group_prompts([user("a"), asst("m1", [], model="<synthetic>"), asst("m2", [])])
        self.assertEqual([c.msg_id for c in prompts[0].calls], ["m2"])

    def test_bad_subagent_files_are_skipped(self):
        sd = self.tmp / "sess"
        subagent(sd, "ok", [asst("s1", [])], description="Good", toolUseId="t1", finished=True)
        write_jsonl(sd / "subagents" / "agent-badmeta.jsonl", [asst("s2", [])])
        (sd / "subagents" / "agent-badmeta.meta.json").write_text("[1, 2]", encoding="utf-8")
        (sd / "subagents" / "agent-dir.jsonl").mkdir()
        descs = sorted(s.description for s in u.load_subagents(sd))
        self.assertIn("Good", descs)
        self.assertNotIn("agent-dir", descs)

    def test_weighted_is_in_opus_price_units(self):
        self.assertEqual(u.Usage(fresh=100).weighted("claude-opus-5-5"), 100)
        self.assertEqual(u.Usage(fresh=100).weighted("claude-sonnet-5-5"), 50)
        self.assertAlmostEqual(u.Usage(fresh=100).weighted("claude-haiku-5-5"), 2.5)
        self.assertEqual(u.Usage(fresh=100).weighted("claude-fable-5-2"), 200)

    def test_env_session_ignored_outside_claude_code(self):
        root, projects = self.tmp / "root", self.tmp / "projects"
        write_jsonl(projects / "-p" / "s1.jsonl", [user("a")])
        argv = ["--root", str(root), "--projects", str(projects), "status"]
        self.assertEqual(run(argv, env_session="s1")[1], "not-recording")
        u.os.environ["CODEX_HOME"] = "/tmp/codex"
        try:
            self.assertEqual(run(argv, env_session="s1")[1], "unavailable")
        finally:
            u.os.environ.pop("CODEX_HOME", None)

    def test_record_straddling_a_prompt_stays_with_its_first_prompt(self):
        recs = [user("a"), asst("m1", [bash("t1", "x", "First")]), user("b"), asst("m1", [bash("t2", "y", "Second")])]
        prompts = u.group_prompts(recs)
        self.assertEqual([t.label for t in prompts[0].calls[0].tools], ["First", "Second"])
        self.assertEqual(prompts[1].calls, [])


if __name__ == "__main__":
    unittest.main()
