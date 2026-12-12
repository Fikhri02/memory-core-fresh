"""Tests for the learning skill's chatgpt/digest.js, run under node with invented chats. Skipped without node."""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "plugins/violet-skills/skills/learning/chatgpt/digest.js"
FIXTURES = REPO / "tests/fixtures/chatgpt"
NODE = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if os.path.exists(p)), None)

ID = "11111111-2222-3333-4444-555555555555"
OTHER = "99999999-2222-3333-4444-555555555555"
TOKEN = "secret-token-value"

# A fake fetch that records every request. `routes` maps a path, or a path with its query, to a body or a status.
FAKE = """
const calls = [];
const fake = async (url, init) => {
  const u = new URL(url, 'https://chatgpt.com');
  calls.push({url, method: (init || {}).method, auth: ((init || {}).headers || {}).Authorization || null});
  const hit = input.routes[u.pathname + u.search] ?? input.routes[u.pathname];
  if (hit === undefined || typeof hit === 'number') {
    return {ok: false, status: hit || 404, json: async () => { throw new Error('body ' + input.token); }};
  }
  if (hit === 'boom') throw new Error('network said ' + JSON.stringify(init));
  return {ok: true, status: 200, json: async () => hit};
};
"""


def message(role, text, at, i):
    return {"id": f"n{i}", "parent": f"n{i - 1}" if i else None, "children": [f"n{i + 1}"],
            "message": {"author": {"role": role}, "create_time": at, "recipient": "all",
                        "content": {"content_type": "text", "parts": [text]}, "metadata": {}}}


def conversation(*turns, id=ID, title="T"):
    nodes = [message(role, text, 1799143200 + i * 60, i) for i, (role, text) in enumerate(turns)]
    return {"conversation_id": id, "title": title, "create_time": 1799143200, "current_node": f"n{len(nodes) - 1}",
            "mapping": {n["id"]: n for n in nodes}}


@unittest.skipUnless(NODE, "node is not installed")
class Digest(unittest.TestCase):
    def js(self, body, **data):
        code = (f"const lc = require({json.dumps(str(SCRIPT))});\n"
                "const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n"
                + FAKE + "(async () => {\n" + body + "\n})().then(v => console.log(JSON.stringify(v)), e => { console.error(e); process.exit(1); });")
        run = subprocess.run([NODE, "-e", code], input=json.dumps({"routes": {}, "token": TOKEN, **data}),
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(0, run.returncode, run.stderr)
        return json.loads(run.stdout)

    def digest(self, conv, after=None):
        return self.js("return lc.digest(input.conv, input.after);", conv=conv, after=after)

    def strip(self, text):
        return self.js("return lc.strip(input.text);", text=text)

    def routes(self, *items, **more):
        return {"/api/auth/session": {"accessToken": TOKEN, "user": {"email": "x"}},
                "/backend-api/conversations": {"items": list(items), "total": len(items)},
                f"/backend-api/conversation/{ID}": json.loads((FIXTURES / "branching.json").read_text()), **more}

    def listing(self, routes, since="2027-01-01T00:00:00Z", marks=None, paths=None):
        return self.js("const c = lc.client(fake, input.paths || undefined); return {out: await c.list({since: input.since, marks: input.marks}), calls};",
                       routes=routes, since=since, marks=marks or {}, paths=paths)

    # ── one chat ──

    def branching(self):
        return json.loads((FIXTURES / "branching.json").read_text())

    def test_only_the_live_branch(self):
        d = self.digest(self.branching())
        for gone in ("brokerz", "Abandoned", "Regenerated", "search(", "You are a helper"):
            self.assertNotIn(gone, d["text"])
        for kept in ("tell me about brokers", "**A broker** passes", "Think of a post office", "Just one line. What is a partition?"):
            self.assertIn(kept, d["text"])
        self.assertEqual((ID, "Brokers explained", 6, False), (d["id"], d["title"], d["newMessages"], d["cut"]))

    def test_only_messages_after_the_mark(self):
        d = self.digest(self.branching(), "2027-01-05T10:02:10Z")       # the fourth message, to the second
        self.assertEqual(2, d["newMessages"])
        self.assertNotIn("A topic", d["text"])
        self.assertEqual("2027-01-05T10:04:00Z", d["last"])             # the last answer carries no time of its own

    def test_nothing_new(self):
        d = self.digest(self.branching(), "2027-01-05T10:04:00Z")
        self.assertEqual((0, "", "2027-01-05T10:04:00Z"), (d["newMessages"], d["text"], d["last"]))

    def test_broken_chain_and_empty_chat(self):
        conv = self.branching()
        conv["mapping"]["p2"]["parent"] = "a4"                          # a loop
        self.assertEqual(4, self.digest(conv)["newMessages"])
        self.assertEqual(0, self.digest({"mapping": {}, "current_node": None})["newMessages"])

    def test_markup(self):
        out = self.strip('Intro\n\n<box border padding={3}>\n  <grid columns={2} gap={3}>\n    <grid-item>\n      Server\n    </grid-item>\n'
                         '    <grid-item>**Holds** a | pipe</grid-item>\n  </grid>\n</box>\n\n<svg viewBox="0 0 1 1">\n  <text>hidden</text>\n</svg>\n\n'
                         '```csharp\nvar s = "<box>"; List<int> x;\n```\n\nUse `<box>` or Task<int>, done.')
        self.assertIn("| Server | **Holds** a / pipe |", out)
        self.assertIn("[diagram]", out)
        self.assertNotIn("hidden", out)
        self.assertNotIn("<grid", out)
        self.assertIn('var s = "<box>"; List<int> x;', out)
        self.assertIn("Use `<box>` or Task<int>, done.", out)

    def test_box_becomes_a_quote(self):
        self.assertEqual("> one\n> two", self.strip("<box>\none\ntwo\n</box>"))

    def test_citation_markers_are_dropped(self):
        self.assertEqual("Brokers sort mail.", self.strip("Brokers sort mail\ue200cite\ue202turn0search1\ue201."))

    def long(self, answers=30):
        turns = []
        for i in range(answers):
            turns += [("user", f"question {i} " + "why " * 20),
                      ("assistant", f"## Heading {i}\n\n**Term{i}** is a thing.\n\n" + "filler text. " * 60
                       + f"\n\nImagine shop {i}.\n\n```csharp\n" + "var a = 1;\n" * 200 + "```")]
        return conversation(*turns)

    def test_long_chat_is_cut_and_says_so(self):
        d = self.digest(self.long())
        self.assertLessEqual(len(d["text"]), 8000)
        self.assertTrue(d["cut"])
        self.assertRegex(d["text"], r"\[cut: \d+ more sections\]$")
        for i in range(30):
            self.assertIn(f"## Heading {i}\n", d["text"])
            self.assertIn(f"question {i} " + ("why " * 20).strip(), d["text"])

    def test_definitions_and_analogies_come_before_filler(self):
        d = self.digest(self.long(12))
        for i in range(12):
            self.assertIn(f"**Term{i}** is a thing.", d["text"])
            self.assertIn(f"Imagine shop {i}.", d["text"])

    def test_code_is_capped_per_answer(self):
        d = self.digest(conversation(("user", "show me"), ("assistant", "```csharp\n" + "x" * 3000 + "\n```")))
        self.assertTrue(d["cut"])
        self.assertLessEqual(d["text"].count("x"), 1200)

    def test_a_very_long_prompt_is_kept_whole(self):
        prompt = "p" * 9000
        self.assertIn(prompt, self.digest(conversation(("user", prompt), ("assistant", "ok")))["text"])

    # ── the list ──

    def test_lists_only_newer_chats(self):
        r = self.listing(self.routes({"id": ID, "title": "New", "update_time": "2027-01-05T10:09:00.123456Z"},
                                     {"id": OTHER, "title": "Old", "update_time": "2026-12-31T10:00:00Z"}))
        self.assertEqual([{"id": ID, "title": "New", "update_time": "2027-01-05T10:09:00Z", "project": None}], r["out"]["chats"])
        self.assertRegex(r["out"]["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_pages_until_the_first_older_chat(self):
        def page(first, n):
            return {"items": [{"id": f"{i:08d}-2222-3333-4444-555555555555", "title": "t", "update_time": "2027-01-05T10:00:00Z"} for i in range(first, first + n)]}
        base = "/backend-api/conversations?offset={}&limit=100&order=updated"
        r = self.listing({"/api/auth/session": {"accessToken": TOKEN}, base.format(0): page(0, 100), base.format(100): page(100, 3)})
        self.assertEqual((103, 3), (len(r["out"]["chats"]), len(r["calls"])))

    def test_moved_update_time_without_new_messages(self):
        item = {"id": ID, "title": "Renamed", "update_time": "2027-01-06T00:00:00Z"}
        self.assertEqual([], self.listing(self.routes(item), marks={ID: "2027-01-05T10:04:00Z"})["out"]["chats"])
        got = self.listing(self.routes(item), marks={ID: "2027-01-05T10:02:10Z"})["out"]["chats"]
        self.assertEqual([2], [c["newMessages"] for c in got])

    def test_one_unreadable_chat_does_not_stop_the_list(self):
        r = self.listing(self.routes({"id": OTHER, "title": "Broken", "update_time": "2027-01-06T00:00:00Z"},
                                     {"id": ID, "title": "Fine", "update_time": "2027-01-05T10:09:00Z"},
                                     **{f"/backend-api/conversation/{OTHER}": 500}), marks={OTHER: "2027-01-02T00:00:00Z"})
        self.assertEqual([("Broken", True), ("Fine", False)], [(c["title"], "error" in c) for c in r["out"]["chats"]])

    def test_project_chats_are_listed(self):
        paths = {"projects": "/backend-api/fake/projects", "chats": "/backend-api/fake/{id}/chats"}
        extra = {"/backend-api/fake/projects": {"items": [{"gizmo": {"gizmo": {"id": "g-p-abc123", "display": {"name": "Login study"}}}}]},
                 "/backend-api/fake/g-p-abc123/chats": {"items": [{"id": OTHER, "title": "Realms", "update_time": "2027-01-04T00:00:00Z"},
                                                                  {"id": ID, "title": "New", "update_time": "2027-01-05T10:09:00Z"}]}}
        main = {"id": ID, "title": "New", "update_time": "2027-01-05T10:09:00Z"}
        r = self.listing(self.routes(main, **extra), paths=paths)
        self.assertEqual("listed", r["out"]["projects"])
        self.assertEqual({ID: "Login study", OTHER: "Login study"}, {c["id"]: c["project"] for c in r["out"]["chats"]})
        self.assertEqual("unknown", self.listing(self.routes(main), paths={"projects": "", "chats": ""})["out"]["projects"])
        self.assertEqual("unknown", self.listing(self.routes(main), paths=paths)["out"]["projects"])     # the listing failed

    def test_needs_a_start_date(self):
        r = self.js("try { await lc.client(fake).list({since: null, marks: {}}); return 'ran'; } catch (e) { return [e.message, calls.length]; }")
        self.assertEqual(["list needs a since date", 0], r)

    # ── what it may touch ──

    def test_allowlist(self):
        good = ["/api/auth/session", "/backend-api/conversations?offset=0&limit=100&order=updated", f"/backend-api/conversation/{ID}"]
        bad = ["/backend-api/memories", "/backend-api/me", "/backend-api/conversation/init", f"/backend-api/conversation/{ID}/share",
               f"https://evil.example/backend-api/conversation/{ID}", "//evil.example/api/auth/session", "/backend-api/conversations/../memories",
               "http://chatgpt.com/api/auth/session"]
        ask = "return input.urls.map(u => lc.allowed(u, input.method));"
        self.assertEqual([True] * 3, self.js(ask, urls=good, method="GET"))
        self.assertEqual([False] * len(bad), self.js(ask, urls=bad, method="GET"))
        for method in ("POST", "PATCH", "DELETE", None):
            self.assertEqual([False] * 3, self.js(ask, urls=good, method=method))

    def test_fake_fetch_sees_only_allowed_urls(self):
        routes = self.routes({"id": ID, "title": "New", "update_time": "2027-01-05T10:09:00Z"})
        r = self.js("const c = lc.client(fake); await c.list({since: '2027-01-01T00:00:00Z', marks: {[input.id]: '2027-01-02T00:00:00Z'}});"
                    "await c.digest(input.id, null); return calls.map(x => ({...x, ok: lc.allowed(x.url, x.method)}));", routes=routes, id=ID)
        self.assertEqual(4, len(r))                                     # session once, list, two reads
        self.assertTrue(all(c["ok"] and c["method"] == "GET" for c in r), r)
        self.assertEqual([None] + [f"Bearer {TOKEN}"] * 3, [c["auth"] for c in r])

    def test_bad_id_never_reaches_fetch(self):
        r = self.js("const out = await lc.client(fake).digest('../memories', null); return {out, calls};", routes=self.routes())
        self.assertIn("error", r["out"])
        self.assertFalse([c for c in r["calls"] if "memories" in c["url"]])

    def test_token_never_returned(self):
        routes = self.routes({"id": ID, "title": "New", "update_time": "2027-01-05T10:09:00Z"}, **{f"/backend-api/conversation/{OTHER}": "boom"})
        r = self.js("const c = lc.client(fake); const out = [await c.list({since: '2027-01-01T00:00:00Z', marks: {}}), await c.digest(input.id, null),"
                    "await c.digest(input.other, null), Object.keys(c), JSON.stringify(globalThis.learnChat || null)];"
                    "try { await lc.client(async (u, i) => { if (u.includes('session')) return fake(u, i); throw new Error(JSON.stringify(i)); })"
                    ".list({since: '2027-01-01T00:00:00Z', marks: {}}); } catch (e) { out.push(String(e.stack)); } return out;", routes=routes, id=ID, other=OTHER)
        self.assertEqual(6, len(r))
        self.assertNotIn(TOKEN, json.dumps(r))
        self.assertIn("error", r[2])

    def test_signed_out_is_said_plainly(self):
        r = self.js("try { await lc.client(fake).list({since: '2027-01-01T00:00:00Z', marks: {}}); } catch (e) { return e.message; }",
                    routes={"/api/auth/session": {}})
        self.assertEqual("not signed in to ChatGPT in this browser", r)


if __name__ == "__main__":
    unittest.main()
