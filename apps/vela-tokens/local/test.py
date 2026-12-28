"""Integration tests for the standalone Vela reporter. Only generated session data."""
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
SECRET = "prompt-canary-should-never-appear"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    path.write_text(data, encoding="utf-8")
    return path


def lines(*records):
    return "\r\n".join(json.dumps(r) for r in records)


def codex(total=None, last=None, stamp="2026-03-01T10:12:34Z"):
    def counts(values):
        if values is None:
            return None
        raw, cached, output = values
        return dict(input_tokens=raw, cached_input_tokens=cached, output_tokens=output,
                    reasoning_output_tokens=1, total_tokens=raw + output)
    return dict(timestamp=stamp, type="event_msg", payload=dict(type="token_count",
                info=dict(total_token_usage=counts(total), last_token_usage=counts(last))))


def claude(name="test-sonnet", output=7):
    return dict(type="assistant", requestId="req", message=dict(id="reply", model=name,
                content=[dict(type="text", text=SECRET)], usage=dict(input_tokens=8,
                output_tokens=output, cache_read_input_tokens=20, cache_creation_input_tokens=3)))


class LocalReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / ".build").mkdir(exist_ok=True)
        cls.build = tempfile.TemporaryDirectory(dir=ROOT / ".build")
        cls.addClassCleanup(cls.build.cleanup)
        cls.binary = Path(cls.build.name) / "report"
        subprocess.run([ROOT / "vela", "build", APP / "report.vel", "-o", cls.binary], check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT / ".build")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "isolated home"
        self.home.mkdir()
        self.active = self.home / ".codex/sessions/2026/03/01/session.jsonl"
        self.project = self.home / ".claude/projects/example/agent.jsonl"
        self.opencode = self.home / ".local/share/opencode/opencode.db"

    def run_report(self, *args, ok=True, home=None):
        env = dict(HOME=str(home or self.home), PATH="", CODEX_HOME=str(self.root / "outside"))
        result = subprocess.run([self.binary, *args], env=env, cwd=self.root,
                                text=True, capture_output=True, timeout=30)
        self.assertNotIn(SECRET, result.stdout + result.stderr)
        self.assertEqual(result.returncode == 0, ok, result.stderr or result.stdout)
        return result.stdout if ok else result.stderr

    def report(self, *args, **kw):
        return json.loads(self.run_report("--json", *args, **kw))

    def test_auto_discovery(self):
        stream = lines(dict(type="session_meta", payload=dict(id="session")),
                       dict(type="turn_context", payload=dict(model="test-code")),
                       codex((100, 40, 12)), codex((100, 40, 12)),
                       codex((140, 50, 20), (40, 10, 8)))
        write(self.active, stream)
        write(self.home / ".codex/archived_sessions/duplicate.jsonl", stream)
        write(self.project, lines(claude(output=1), claude(), claude()) + '\n{"message":')
        report = self.report("models", "--offline")
        self.assertEqual((report["totalTokens"], report["messageCount"]), (198, 3))
        self.assertEqual(report["unpriced"], 2)
        self.assertIsNone(report["cost"])
        code, sonnet = report["entries"]
        self.assertEqual((code["client"], code["model"], code["input"], code["cacheRead"],
                          code["output"]), ("codex", "test-code", 90, 50, 20))
        self.assertEqual((sonnet["client"], sonnet["model"], sonnet["cacheWrite"]),
                         ("claude", "test-sonnet", 3))
        self.assertIn("unpriced", self.run_report().lower())

    def test_counter_offsets_require_complete_unsigned_integers(self):
        def row(raw):
            return ('{"type":"assistant","message":{"model":"demo","usage":{"input_tokens":' +
                    raw + ',"output_tokens":1}}}')

        valid = [row("999999999999999999"), row("null"), row("0")]
        invalid = [row(value) for value in ("1000000000000000000", "9999999999999999999999",
                                            "-0", "2.0", "4e2", "3E-2", "true", '"7"', "[]", "{}")]
        write(self.project, "\r\n".join(valid + invalid))
        entry, = self.report()["entries"]
        self.assertEqual((entry["input"], entry["output"], entry["messageCount"]),
                         (999999999999999999, 3, 3))

    def test_reused_projection_clears_missing_fields_and_rejects_junk(self):
        start = lines(dict(type="session_meta", payload=dict(model="alpha")),
                      codex((10, 4, 2)))
        stale = '{"type":"event_msg","unrelated":"token_count"}'
        malformed = lines(codex((900, 0, 3))) + " extra"
        next_event = lines(codex((20, 8, 4)))
        write(self.active, "\n".join([start, stale, malformed, next_event]))
        record = ('{"type":"assistant","message":{"model":"ignored","model":"beta",'
                  '"content":"' + SECRET * 1024 + '","usage":{"input_tokens":150,'
                  '"input\\u005ftokens":3,"output_tokens":2}}}')
        write(self.project, record + '\n{"type":"assistant","other":"usage"}')
        report = self.report()
        self.assertEqual((report["messageCount"], report["totalTokens"]), (3, 29))
        self.assertEqual([(row["model"], row["input"]) for row in report["entries"]],
                         [("alpha", 12), ("beta", 3)])

    def test_stable_group_order(self):
        messages = []
        for i in range(103):
            item = claude(name=f"family-{i}", output=i % 11)
            item["message"]["id"] = f"reply-{i}"
            item["requestId"] = f"request-{i}"
            messages.append(item)
        write(self.project, lines(*messages))
        rows = self.report("models", "--offline")["entries"]
        expected = [f"family-{i}" for i in sorted(range(103), key=lambda i: -(i % 11))]
        self.assertEqual([row["model"] for row in rows], expected)
        table = self.run_report()
        self.assertEqual(sum("family-" in line for line in table.splitlines()), len(expected))

    def test_empty_and_scoped_home(self):
        write(self.active, lines(codex(last=(400, 40, 20))))
        empty = self.root / "empty"
        empty.mkdir()
        (empty / ".codex").symlink_to(self.home / ".codex", target_is_directory=True)
        self.assertEqual(self.report("--home", empty)["entries"], [])
        self.assertEqual(self.report("--home", self.home, home=empty)["totalTokens"], 420)
        self.assertEqual(self.report("--client", "claude")["totalTokens"], 0)

    def test_repeated_and_comma_clients(self):
        write(self.active, lines(codex(last=(100, 40, 20))))
        write(self.project, lines(claude()))
        write(self.home / ".gemini/tmp/demo/chats/session-a.jsonl",
              lines(dict(type="gemini", id="a", model="demo", tokens=dict(input=3))))
        self.assertEqual(self.report()["totalTokens"], 161)
        expected = self.report("-c", "codex,claude")
        self.assertEqual((expected["totalTokens"], expected["messageCount"]), (158, 2))
        self.assertEqual(self.report("models", "--light", "-c", "claude", "--client", "codex,claude",
                                     "--no-spinner", "--offline"), expected)
        self.assertEqual(self.run_report("--light", "--no-spinner"), self.run_report())
        self.assertEqual(self.report("-c", "opencode", "-c", "gemini")["totalTokens"], 3)
        for value in ["codex,", ",claude", "codex,,claude", "codex,bad"]:
            self.run_report("-c", value, ok=False)
        self.run_report("-c", ok=False)

    def test_only_session_trees_are_walked(self):
        for name in (".codex", ".claude", ".gemini"):
            unrelated = self.home / name / "unrelated"
            unrelated.mkdir(parents=True)
            unrelated.chmod(0)
            self.addCleanup(unrelated.chmod, 0o700)
        meta = dict(type="session_meta", payload=dict(id="same", model="demo"))
        archive = self.home / ".codex/archived_sessions/a.jsonl"
        write(archive, lines(meta, codex((10, 4, 2))))
        write(self.active, lines(meta, codex((10, 4, 2)), codex((20, 6, 4))))
        write(self.project, lines(claude()))
        write(self.home / ".gemini/tmp/demo/chats/session-a.jsonl",
              lines(dict(type="gemini", id="a", model="demo", tokens=dict(input=3))))
        report = self.report("--home", str(self.home) + "/")
        self.assertEqual((report["totalTokens"], report["messageCount"]), (65, 4))
        self.assertEqual(report["unreadableFiles"], 0)

    def test_session_root_links_are_ignored_independently(self):
        write(self.active, lines(codex(last=(10, 4, 2))))
        outside = write(self.root / "other/log.jsonl", lines(codex(last=(999, 0, 0))))
        archive = self.home / ".codex/archived_sessions"
        archive.symlink_to(outside.parent, target_is_directory=True)
        self.assertEqual(self.report("-c", "codex")["totalTokens"], 12)
        archive.unlink()
        write(archive / "only.jsonl", lines(codex(last=(15, 5, 1))))
        sessions = self.home / ".codex/sessions"
        sessions.rename(self.root / "moved")
        sessions.symlink_to(outside.parent, target_is_directory=True)
        self.assertEqual(self.report("-c", "codex")["totalTokens"], 16)

    def test_scoped_cache_and_model_change(self):
        write(self.active, lines(dict(type="turn_context", payload=dict(model="alpha")),
                                codex((100, 80, 10)),
                                dict(type="turn_context", payload=dict(model="beta")),
                                codex((130, 90, 12)), codex((120, 110, -8))))
        data = {"data": {"openai/alpha": {"input_cost_per_token": 2.5e-6,
                "output_cost_per_token": 10e-6, "cache_read_input_token_cost": 1.75e-7},
                "openai/beta-2026": {"input_cost_per_token": 1e-6}}}
        cache = write(self.home / ".config/tokscale/cache/pricing-models-dev.json", json.dumps(data))
        result = self.report()
        self.assertEqual(result["entries"][0]["cost"], 0.000164)
        self.assertEqual(result["entries"][1]["totalTokens"], 32)
        self.assertEqual(result["pricedCost"], 0.000164)
        self.assertEqual(result["unpriced"], 1)
        self.assertIsNone(result["cost"])
        explicit = write(self.root / "rates.json", "{}")
        self.assertEqual(self.report("--prices", explicit)["unpriced"], 2)
        outside = cache.rename(self.root / "external.json")
        cache.symlink_to(outside)
        self.assertEqual(self.report()["unpriced"], 2)

    def test_directory_links_are_not_session_or_price_sources(self):
        write(self.project, lines(claude()))
        elsewhere = self.root / "other"
        outside = write(elsewhere / "entries/linked.jsonl", lines(claude(name="outside")))
        (self.project.parent / "other").symlink_to(outside.parent, target_is_directory=True)
        cache = {"data": {"test-sonnet": {"input_cost_per_token": 1e-6,
                 "output_cost_per_token": 2e-6, "cache_read_input_token_cost": 0,
                 "cache_creation_input_token_cost": 0}}}
        write(elsewhere / "tokscale/cache/pricing-litellm.json", json.dumps(cache))
        (self.home / ".config").symlink_to(elsewhere, target_is_directory=True)
        result = self.report()
        self.assertEqual(result["unpriced"], 1)
        self.assertEqual(result["totalTokens"], 38)

    def test_last_only_and_bad_records(self):
        event = codex(last=(100, 50, 2))
        write(self.active, lines(dict(type="event_msg", payload=dict(type="token_count", info=None)),
                                event, event, codex(last=(100, 50, 2), stamp="2026-03-02"),
                                codex(last=(1, 2, 0)), codex(last=(1, 0, -4)),
                                dict(type="event_msg", payload=dict(type="agent_message", text=SECRET))))
        write(self.project, lines(claude(name="bad\x1b " + SECRET), claude(output=-1)))
        write(self.project.parent / "broken.jsonl", "not utf8").write_bytes(b"\xff")
        write(self.project.parent / "noise.json", lines(claude()))
        result = self.report()
        self.assertEqual(result["totalTokens"], 242)
        self.assertEqual(result["messageCount"], 3)
        self.assertEqual(result["unreadableFiles"], 1)
        self.assertTrue(all(row["model"] == "unknown" for row in result["entries"]))
        self.assertIn("Unreadable", self.run_report())

    def test_dated_rates_and_cache_priority(self):
        write(self.active, lines(dict(type="session_meta", payload=dict(model="gpt-5.3-codex")),
                                codex((100, 80, 10))))
        event = claude("claude-sonnet-4-6")
        event["message"]["usage"]["cache_creation"] = dict(ephemeral_1h_input_tokens=2,
                                                           ephemeral_5m_input_tokens=1)
        write(self.project, lines(event))
        result = self.report()
        self.assertIn("2026-12-27", result["pricing"])
        self.assertEqual(result["entries"][0]["cost"], 0.000189)
        self.assertEqual(result["entries"][1]["cost"], 0.000151)
        self.assertEqual(result["cost"], 0.00034)
        cache = {"data": {"gpt-5.3-codex": {"input_cost_per_token": 1e-6,
                 "output_cost_per_token": 2e-6, "cache_read_input_token_cost": 0}}}
        write(self.home / ".config/tokscale/cache/pricing-litellm.json", json.dumps(cache))
        result = self.report()
        self.assertEqual(result["cost"], 0.000191)
        self.assertIn("local cache", result["pricing"])

    def test_gemini_sessions(self):
        folder = self.home / ".gemini/tmp/project/chats"
        row = dict(id="r1", type="gemini", content=SECRET, model="gemini-2.5-flash-lite",
                   tokens=dict(input=100, cached=40, output=27, thoughts=13, tool=2, total=142))
        write(folder / "session-old.json", json.dumps(dict(messages=[row, dict(type="user", content=SECRET)])))
        write(folder / "session-new.jsonl", lines(dict(sessionId="example"), row,
              dict(row, id="r2"), dict(row, id="r2")) + '\n{"truncated"')
        result = self.report("--client", "gemini")
        self.assertEqual(result["messageCount"], 2)
        self.assertEqual(result["totalTokens"], 284)
        self.assertEqual(result["cost"], 0.000045)
        self.assertEqual(result["entries"][0]["input"], 124)
        self.assertEqual(result["entries"][0]["output"], 80)
        self.assertEqual(result["entries"][0]["cacheRead"], 80)

    def test_opencode_legacy_and_invalid_records(self):
        self.opencode.parent.mkdir(parents=True)
        tokens = dict(input=10, output=7, cache=dict(read=4, write=3), reasoning=2, total=24)
        row = dict(modelID="example", role="assistant", tokens=tokens, content=SECRET, cost=99)
        records = [row, dict(row, tokens=dict(tokens, total=26)), dict(row, role="user"),
                   dict(row, tokens=dict(tokens, input=-1)), dict(row, tokens=dict(tokens, output=True)),
                   dict(row, tokens={}), dict(row, tokens=dict(tokens, reasoning="bad"))]
        with sqlite3.connect(self.opencode) as con:
            con.execute("CREATE TABLE message(id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            con.executemany("INSERT INTO message VALUES (?,?)",
                            [(str(i), json.dumps(r)) for i, r in enumerate(records)] + [("bad", "{")])
            con.execute("CREATE TABLE session_message(id TEXT PRIMARY KEY, type TEXT, data TEXT)")
        con.close()
        before = self.opencode.read_bytes()
        result = self.report("--client", "opencode", "--home", str(self.home) + "/")
        self.assertEqual((result["totalTokens"], result["messageCount"]), (50, 2))
        record, = result["entries"]
        self.assertEqual((record["client"], record["model"], record["output"]), ("opencode", "example", 16))
        self.assertEqual((record["cacheRead"], record["cacheWrite"]), (8, 6))
        self.assertEqual(record["cost"], 198.0)
        self.assertEqual(result["pricing"], "recorded USD")
        # An explicit catalog disables automatic rate and recorded cost fallbacks.
        empty = write(self.root / "no-prices.json", "{}")
        self.assertIsNone(self.report("--prices", empty)["cost"])
        self.assertEqual(self.report("--client", "codex")["messageCount"], 0)
        self.assertEqual(before, self.opencode.read_bytes())
        with sqlite3.connect(self.opencode) as con:
            con.execute("INSERT INTO message VALUES ('missing',?)", (json.dumps(dict(row, cost=0)),))
        con.close()
        self.assertIsNone(self.report()["cost"])

    def test_opencode_current_and_migration(self):
        self.opencode.parent.mkdir(parents=True)
        tokens = dict(input=10, output=7, reasoning=2, cache=dict(read=4, write=3))
        row = dict(model=dict(id="demo", providerID="example"), tokens=tokens,
                   content=SECRET, credentialID=SECRET)
        with sqlite3.connect(self.opencode) as con:
            con.execute("CREATE TABLE message(id TEXT PRIMARY KEY, data TEXT)")
            con.execute("INSERT INTO message VALUES ('legacy', ?)",
                        (json.dumps(dict(role="assistant", tokens=tokens, modelID="legacy")),))
            con.execute("CREATE TABLE session_message(id TEXT PRIMARY KEY, type TEXT, data TEXT)")
            con.executemany("INSERT INTO session_message VALUES (?,?,?)", [
                ("msg_a", "assistant", json.dumps(row)), ("msg_u", "user", json.dumps(row)),
                ("msg_c", "compaction", json.dumps(dict(row, tokens=dict(input=1, output=1)))),
                ("msg_z", "assistant", json.dumps(dict(row, model=dict(id="bad\x1b " + SECRET),
                                                        tokens=dict(input=2))))])
        con.close()
        prices = write(self.root / "prices.json", json.dumps({
            "demo": dict(input=1, output=2, cacheRead=0.5, cacheWrite=4)}))
        result = self.report("--prices", prices)
        self.assertEqual((result["totalTokens"], result["messageCount"]), (30, 3))
        item, unknown = result["entries"]
        self.assertEqual((item["model"], item["output"], item["cost"]), ("demo", 10, 0.000045))
        self.assertEqual(unknown["model"], "unknown")
        self.assertEqual(result["unpriced"], 1)

    def test_opencode_rejects_linked_or_invalid_databases(self):
        self.assertEqual(self.report("--client", "opencode")["entries"], [])
        self.assertFalse(self.opencode.exists())
        write(self.opencode, SECRET)
        self.assertEqual(self.report("--client", "opencode")["unreadableFiles"], 1)
        other = self.root / "isolated"
        other.mkdir()
        (other / ".local").symlink_to(self.home / ".local", target_is_directory=True)
        self.assertEqual(self.report("--home", other, "--client", "opencode")["unreadableFiles"], 0)
        real = self.opencode.rename(self.root / "outside.db")
        self.opencode.symlink_to(real)
        self.assertEqual(self.report("--client", "opencode")["unreadableFiles"], 0)

    def test_bad_arguments_and_prices(self):
        for args in [("--client", "bad"), ("--prices",), ("--home",), ("--unexpected",)]:
            self.run_report(*args, ok=False)
        write(self.project, lines(claude()))
        for value in [-1, "bad", 1_000_001]:
            path = write(self.root / "invalid.json", json.dumps({"test-sonnet": {"input": value}}))
            self.run_report("--prices", path, ok=False)

    def test_cost_rounds_once_per_row(self):
        write(self.active, lines(dict(type="turn_context", payload=dict(model="split")),
                                codex((4, 2, 1))))
        prices = write(self.root / "prices.json", json.dumps({
            "split": dict(input=0.1, output=0.1, cacheRead=0.1)}))
        self.assertEqual(self.report("--prices", prices)["cost"], 0.000001)
        write(self.active, lines(dict(type="turn_context", payload=dict(model="big")),
                                codex((100_000_000_000_000, 0, 0))))
        write(prices, '{"big":{"input":10}}')
        self.assertEqual(self.report("--prices", prices)["cost"], 1_000_000_000)

    def test_explicit_prices(self):
        write(self.project, lines(claude()))
        prices = write(self.root / "prices.json", json.dumps({
            "test-sonnet": dict(input=3, output=15, cacheRead=0.3, cacheWrite=3.75)}))
        report = self.report("--prices", prices)
        self.assertEqual(report["cost"], 0.000146)
        self.assertEqual(report["unpriced"], 0)
        self.assertEqual(report["entries"][0]["cost"], report["cost"])
        self.assertIn("0.000146", self.run_report("--prices", prices))
        write(prices, '{"test-sonnet":{"input":3}}')
        self.assertIsNone(self.report("--prices", prices)["cost"])
        write(prices, "{")
        self.run_report("--prices", prices, ok=False)


if __name__ == "__main__":
    unittest.main()
