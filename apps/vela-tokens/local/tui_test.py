"""Drive the compiled, dependency-free dashboard on an actual pseudo-terminal."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import sqlite3
import struct
import subprocess
import tempfile
import termios
import time
import unittest

from test import ROOT, APP, SECRET, claude, codex, lines, write


class Dashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / ".build").mkdir(exist_ok=True)
        cls.build = tempfile.TemporaryDirectory(dir=ROOT / ".build")
        cls.addClassCleanup(cls.build.cleanup)
        cls.app = Path(cls.build.name) / "tokens"
        subprocess.run(["sh", APP / "local/build.sh", ROOT / "vela", cls.app], check=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT / ".build")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = dict(HOME=str(self.root), PATH="", TERM="xterm-256color", TZ="UTC")
        self.log = self.root / ".codex/sessions/log.jsonl"
        write(self.log, lines(dict(type="session_meta", payload=dict(id="id", model="gpt-5.3-codex",
                              cwd="/not/shared/islands")), codex((100, 40, 20)),
                              codex((220, 100, 40), stamp="2026-04-02T18:35:10+02:00")))
        write(self.root / ".claude/projects/demo/one.jsonl",
              lines(dict(claude("claude-sonnet-4-6"), timestamp="2026-03-01T04:00:00Z")))
        self.cache = self.root / ".cache/vela-tokens"
        self.fd, self.tty = pty.openpty()
        self.addCleanup(os.close, self.tty)
        self.addCleanup(os.close, self.fd)
        self.original = termios.tcgetattr(self.tty)
        self.resize(120, 32)

    def resize(self, width, height):
        fcntl.ioctl(self.tty, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))

    def start(self, *args):
        p = subprocess.Popen([self.app, *args], env=self.env, cwd=self.root, stdin=self.tty,
                             stdout=self.tty, stderr=self.tty)
        self.p = p
        def cleanup():
            if p.poll() is None:
                p.kill()
                p.wait()
        self.addCleanup(cleanup)
        self.pending = b""

    def until(self, text):
        end = time.monotonic() + 10
        while text not in self.pending:
            if time.monotonic() >= end or not select.select([self.fd], [], [], 1)[0] and self.p.poll() is not None:
                self.fail(f"Expected {text!r}, status {self.p.poll()}, last screen {self.pending[-500:]!r}")
            if select.select([self.fd], [], [], 0)[0]:
                self.pending += os.read(self.fd, 65536)
                self.assertNotIn(SECRET.encode(), self.pending)
        head, _, self.pending = self.pending.partition(text)
        return head + text

    def frame(self, key=b""):
        if key:
            os.write(self.fd, key)
        data = self.until(b"q quit\x1b[0m")
        return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", data.decode())

    def ready(self):
        for _ in range(25):
            frame = self.frame()
            if "Ready" in frame:
                return frame
        self.fail("no ready frame")

    def finish(self, key=b"q"):
        os.write(self.fd, key)
        self.until(b"\x1b[?1049l")
        self.assertEqual(self.p.wait(5), 0)
        self.assertEqual(termios.tcgetattr(self.tty), self.original)

    def test_interactive_default_and_views(self):
        self.start()
        self.assertIn("Finding sessions", self.frame())
        overview = self.ready()
        self.assertIn("298 tokens", overview)
        self.assertIn("Models by cost", overview)
        self.assertIn("Tokens per day", overview)
        self.assertIn("Activity by local hour", overview)
        self.assertIn("Usage by client", self.frame(b"\t"))
        self.assertIn("Cache R", self.frame(b"\x1b[C"))
        self.assertIn("2026-04-02", self.frame(b"4"))
        self.assertIn("2026-04-02 16:00", self.frame(b"5"))
        self.assertIn("2026-03", self.frame(b"6"))
        self.assertIn("Sessions   ·   by date ↓", self.frame(b"7"))
        self.assertIn("islands", self.frame(b"8"))
        activity = self.frame(b"9")
        self.assertIn("Peak hour", activity)
        self.assertIn("Last 52 weeks", activity)
        self.assertIn("Today", self.frame(b"w"))
        for key in ["7 days", "30 days", "365 days", "All time"]:
            self.assertIn(key, self.frame(b"w"))
        self.assertIn("Agents   ·   by cost ↓", self.frame(b"0"))
        self.assertIn("Keyboard shortcuts", self.frame(b"?"))
        self.frame(b"\x1b")
        self.frame(b"3")
        self.assertIn("tokens ↓", self.frame(b"t"))
        self.frame(b"\x1b[B")
        self.assertIn("Total tokens    38", self.frame(b"\r"))
        self.frame(b"\x1b")
        self.assertIn("Sources", self.frame(b"s"))
        self.assertIn("[ ] codex", self.frame(b"1"))
        self.assertIn("38 tokens", self.frame(b"\x1b"))
        self.frame(b"/")
        self.assertIn("No matching usage", self.frame(b"z"))
        self.assertIn("38 tokens", self.frame(b"\x1b"))
        self.resize(40, 12)
        self.p.send_signal(signal.SIGWINCH)
        self.until(b"Resize to 46 x 17")
        self.resize(80, 24)
        self.p.send_signal(signal.SIGWINCH)
        self.assertIn("38 tokens", self.frame())
        self.finish()

    def test_refresh_and_private_summary(self):
        self.start("tui", "--home", self.root)
        self.assertIn("298 tokens", self.ready())
        self.finish()
        for path in self.cache.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(SECRET.encode(), path.read_bytes())
            self.assertNotIn(b"/not/shared", path.read_bytes())
        self.start()
        self.assertIn("2 cached", self.ready())
        write(self.log, lines(codex((300, 10, 4))))
        os.write(self.fd, b"r")
        updated = self.ready()
        self.assertIn("342 tokens", updated)
        self.assertIn("1 cached", updated)
        self.finish(b"\x03")
        for path in self.cache.iterdir():
            path.write_bytes(b"corrupt")
        self.start()
        self.assertIn("342 tokens", self.ready())
        self.finish()

    def test_duplicate_snapshot_row_is_never_partially_loaded(self):
        self.start()
        self.assertIn("298 tokens", self.ready())
        self.finish()
        path = self.cache / "codex.v1"
        raw = path.read_bytes()
        body = raw[72:] + raw[72:].splitlines(keepends=True)[0]
        path.write_bytes(raw[:40] + hashlib.sha256(body).digest() + body)
        self.start()
        ready = self.ready()
        self.assertIn("298 tokens", ready)
        self.assertIn("1 cached", ready)
        self.finish()

    def test_navigation_reuses_rows_and_filter_changes_update_them(self):
        self.resize(80, 24)
        self.start()
        self.assertIn("298 tokens", self.ready())
        self.assertIn("Last 52 weeks", self.frame(b"9"))
        self.assertIn("2026-04", self.frame(b"6"))
        self.assertIn("Token mix   2026-03", self.frame(b"j"))
        self.assertIn("Total tokens    158", self.frame(b"\r"))
        self.frame(b"\x1b")
        self.assertIn("Token mix   2026-04", self.frame(b"k"))
        self.frame(b"/")
        self.assertIn("260 tokens", self.frame(b"g"))
        self.assertIn("298 tokens", self.frame(b"\x7f"))
        self.frame(b"\x1b")
        self.assertIn("298 tokens", self.frame(b"p"))
        self.finish()

    def test_layout_at_column_breakpoints(self):
        self.start()
        self.ready()
        for w, h in [(46, 17), (64, 21), (77, 24), (78, 24), (80, 24), (85, 24),
                     (100, 25), (104, 28), (105, 28), (120, 32)]:
            self.resize(w, h)
            for key in [b"1", b"3", b"6", b"9"]:
                os.write(self.fd, key)
                raw = self.until(b"q quit\x1b[0m").decode()
                for row, body in re.findall(r"\x1b\[(\d+);1H(.*?)(?=\x1b\[\d+;1H|$)", raw, re.S):
                    plain = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", body)
                    self.assertLessEqual(int(row), h, (w, h, key))
                    self.assertLessEqual(len(plain), w, (w, h, key, plain))
        self.finish()

    def test_tty_batch_and_redirected_output(self):
        for flag, start in [("--light", b"Local token usage"), ("models", b"Local token usage"),
                            ("--json", b'{"entries"')]:
            self.start(flag)
            self.assertNotIn(b"\x1b", self.until(start))
            self.assertEqual(self.p.wait(5), 0)
        plain = subprocess.check_output([self.app], env=self.env)
        self.assertIn(b"Local token usage", plain)
        report = json.loads(subprocess.check_output([self.app,"--json"],env=self.env))
        self.assertEqual(report["totalTokens"], 298)
        self.assertFalse(self.cache.exists())

    def test_scoped_gemini_and_unknown_prices(self):
        # A home named "chats" must not pull in files outside Gemini's chats.
        home = self.root / "chats"
        folder = home / ".gemini/tmp/demo"
        row = dict(id="r1", type="gemini", content=SECRET, model="private-model",
                   tokens=dict(input=100, cached=40, output=27, thoughts=13, tool=2))
        write(folder / "unrelated.jsonl", lines(dict(row, id="ignore")))
        write(folder / "chats/session-a.jsonl", lines(row, row))
        write(folder / "chats/session-b.json", json.dumps(dict(messages=[row, dict(row, id="r2")])))
        self.start("--home", str(home) + "/", "-c", "gemini")
        overview = self.ready()
        self.assertIn("284 tokens", overview)
        self.assertIn("unpriced", overview)
        self.assertIn("demo", self.frame(b"8"))
        self.finish()
        self.assertFalse(self.cache.exists())

    def test_cancel_during_scan_and_preserve_terminal(self):
        # Repeated valid records give the event loop plenty of work. No
        # completed snapshot may be published after an early quit.
        record = lines(codex((1000000000, 0, 0))) + "\n"
        write(self.log, lines(dict(type="session_meta", payload=dict(model="gpt-5.3-codex"))) +
              "\n" + record * 50000)
        self.resize(80, 24)
        self.start("-c", "codex")
        self.assertIn("SCANNING", self.frame())
        os.write(self.fd, b"6")
        for _ in range(6):
            month = self.frame()
            if "2026-03" in month:
                break
        self.assertIn("Scanning codex", month)
        self.assertIn("Monthly   ·   by date ↓", month)
        self.assertEqual(month.count("$1,750.00"), 2, month)
        self.assertNotIn("pending", month)
        self.finish()
        self.assertFalse((self.cache / "codex.v1").exists())

    def test_partial_month_keeps_known_cost_and_names_missing_rates(self):
        self.resize(80, 24)
        write(self.log, lines(dict(type="session_meta", payload=dict(model="gpt-5.3-codex")),
                              codex((1000000000, 0, 0)),
                              dict(type="turn_context", payload=dict(model="demo-auto-review")),
                              codex((1010000000, 0, 0))))
        self.start("-c", "codex")
        self.assertIn("$1,750.00*", self.ready())
        monthly = self.frame(b"6")
        self.assertEqual(monthly.count("$1,750.00*"), 2, monthly)
        self.assertIn("* subtotal", monthly)
        self.assertIn("Token mix", monthly)
        self.assertIn("Volume", monthly)
        self.assertIn("Missing rate    codex demo-auto-review", self.frame(b"\r"))
        self.finish()

    def test_cached_client_appears_while_other_client_is_scanning(self):
        self.start("-c", "claude")
        self.assertIn("$0.000146", self.ready())
        self.finish()
        write(self.log, (lines(codex((90, 10, 4))) + "\n") * 50000)
        self.start()
        self.assertIn("Finding sessions", self.frame())
        scanning = self.frame()
        self.assertIn("Scanning codex", scanning)
        self.assertIn("claude-sonnet-4-6", scanning)
        self.assertIn("$0.000146", scanning)
        self.finish()

    def test_catalogs_during_scan_and_refresh(self):
        cache = self.root / ".config/tokscale/cache"
        row = dict(input_cost_per_token=1e-6, output_cost_per_token=2e-6, cache_read_input_token_cost=0)
        write(cache / "pricing-litellm.json", json.dumps({"data": {"other": row}}))
        write(cache / "pricing-models-dev.json", json.dumps({"data": {"another": row}}))
        price = write(cache / "pricing-openrouter.json", json.dumps({"data": {"openai/gpt-5.3-codex": row}}))
        self.start("-c", "codex")
        self.assertIn("$0.000200", self.ready())
        price.unlink()
        os.write(self.fd, b"r")
        fresh = self.ready()
        self.assertIn("1 cached", fresh)
        self.assertIn("$0.000788", fresh)
        self.finish()

    def test_opencode_month_and_recorded_price(self):
        db = self.root / ".local/share/opencode/opencode.db"
        db.parent.mkdir(parents=True)
        tokens = dict(input=100, output=50)
        row = dict(model=dict(id="demo"), tokens=tokens, content=SECRET, cost=1.23)
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE session_message(type TEXT, data TEXT, time_created INTEGER)")
            con.execute("INSERT INTO session_message VALUES ('assistant',?, 1767225600000)", (json.dumps(row),))
            con.execute("INSERT INTO session_message VALUES ('assistant',?, NULL)",
                        (json.dumps(dict(row, time=dict(created=1767229200000))),))
        con.close()
        self.start("-c", "opencode")
        self.assertIn("$2.46", self.ready())
        month = self.frame(b"6")
        self.assertIn("2026-01", month)
        self.assertEqual(month.count("$2.46"), 2, month)
        self.assertIn("2026-01-01 01:00", self.frame(b"5"))
        self.finish()

    def test_symlinks_and_cache_isolation(self):
        external = self.root / "elsewhere"
        external.mkdir()
        (self.root / ".cache").symlink_to(external, target_is_directory=True)
        self.start()
        self.assertIn("298 tokens", self.ready())
        self.finish()
        self.assertEqual(list(external.iterdir()), [])

    def test_failed_prices_restore_terminal(self):
        self.start("--prices", self.root / "absent")
        self.until(b"\x1b[?1049l")
        self.assertNotEqual(self.p.wait(5), 0)
        self.assertEqual(termios.tcgetattr(self.tty), self.original)

    def test_empty_and_disabled_cache(self):
        self.start("--no-cache", "-c", "codex")
        self.assertIn("260 tokens", self.ready())
        self.finish()
        self.assertFalse(self.cache.exists())
        self.start("-c", "gemini")
        self.assertIn("No matching usage", self.ready())
        self.finish()


if __name__ == "__main__":
    unittest.main()
