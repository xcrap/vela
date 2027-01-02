"""Ordered parallel batches: results, crashes, limits, leaks and misuse."""
import os
from pathlib import Path
import platform
import resource
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
APPLE = platform.system() == "Darwin" and platform.machine() == "arm64"
LOST = "error worker ended without a reply"
# 0 sends results over channels. 1 uses shared memory where a kernel has it.
PATHS = ("0", "1") if APPLE else ("0",)


def setUpModule():
    global FOLDER, WORK, PROGRAM
    FOLDER = tempfile.TemporaryDirectory()
    WORK = Path(FOLDER.name).resolve()
    PROGRAM = WORK / f"io-batch-{os.getpid()}"
    done = subprocess.run([ROOT / "vela", "build", HERE / "io_batch.vel", "-o", PROGRAM], capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(done.stdout + done.stderr)


def tearDownModule():
    FOLDER.cleanup()


def processes():
    """Processes of this test's private executable, as {pid: parent}."""
    rows = subprocess.run(["ps", "-axo", "pid=,ppid=,stat=,command="], capture_output=True, text=True).stdout.splitlines()
    return {int(r.split()[0]): int(r.split()[1]) for r in rows if str(PROGRAM) in r and "Z" not in r.split()[2]}


def expected(item, text=False):
    kind, value = item[0], item[2:]
    if kind == "e":
        return "error " + (value or "operation failed")
    if kind in "fx":
        return LOST
    if text:
        return "text " + (value if kind == "t" else f"binary {value if kind == 'b' else 0}")
    if kind == "t" and value:
        return f"other {len(value.encode())}"
    return f"ok {value if kind == 'b' else 0}"


class Batch(unittest.TestCase):
    def setUp(self):
        self.count = 0

    def tearDown(self):
        self.assertEqual(self.remaining(), {}, "a process outlived its batch")

    def remaining(self, seconds=0):
        end = time.time() + seconds
        while (left := processes()) and time.time() < end:
            time.sleep(0.02)
        return left

    def command(self, mode, path, workers, items, *rest):
        self.count += 1
        file = WORK / f"{self.id()}.{self.count}"
        file.write_text("".join(f"{i}\n" for i in items))
        return [PROGRAM, mode, path, str(workers), file, *map(str, rest)]

    def drive(self, mode, path, workers, items, *rest, status=0, **options):
        done = subprocess.run(self.command(mode, path, workers, items, *rest), capture_output=True, text=True, timeout=120, **options)
        self.assertEqual(done.returncode, status, (mode, path, workers, done.stdout[-400:], done.stderr[-400:]))
        return done

    def check(self, items, path, workers, text=False):
        rows = self.drive("texts" if text else "blobs", path, workers, items).stdout.splitlines()
        want = [f"{i} {expected(item, text)}" for i, item in enumerate(items)]
        failed = sum(" error " in row for row in want)
        self.assertEqual(rows[:-1], want)
        self.assertEqual(rows[-1], f"failed {failed}")

    def test_counts_and_workers(self):
        mixed = ["b:0", "b:1", "e:refused", "b:4087", "t:", "b:4088", "b:4089", "b:4097", "b:70000", "e:"]
        for path in PATHS:
            for workers in (0, 1, 2, 3, 16):
                with self.subTest(path=path, workers=workers):
                    for count in (0, 1, 2, 10):
                        self.check(mixed[:count], path, workers)
                    self.check(mixed * 40, path, workers)

    def test_automatic_schedule(self):
        def schedule(cursors, width=12, count=5000, auto=True):
            result = self.drive("samples", str(int(auto)), width, cursors, count)
            return list(map(int, result.stdout.split()))

        # One sample every 4 ms. Fast claims keep a small pool. A single
        # slow interval should not make more processes permanent.
        self.assertEqual(schedule([480, 600, 1080]), [4, 4, 4, 4])
        self.assertEqual(schedule([0]), [4, 12])
        self.assertEqual(schedule([480, 488], width=16), [4, 4, 16])
        # Grow while claims per second improve, then hold steady.
        self.assertEqual(schedule([128, 256, 448, 640]), [4, 4, 6, 9, 9])
        self.assertEqual(schedule([128, 256, 448, 704]), [4, 4, 6, 9, 12])
        self.assertEqual(schedule([], count=24), [12])
        self.assertEqual(schedule([], width=3), [3])
        self.assertEqual(schedule([480, 960], auto=False), [12, 12, 12])

    def test_slow_workers_expand_and_recover(self):
        cores = int(self.drive("cores", "1", 0, []).stdout)
        for path in PATHS:
            # Even without a first reply, work taking several milliseconds
            # per item should use all available slots.
            items = ["w:25"] * 64
            rows = self.drive("texts", path, 0, items).stdout.splitlines()
            self.assertEqual(rows[-1], "failed 0")
            self.assertEqual(len(rows), len(items) + 1)
            pids = {int(row.split()[-1]) for row in rows[:-1]}
            self.assertEqual(len(pids), min(16, cores))
            if cores > 1:
                self.check(["p:10"] * 32 + ["f", "b:2", "x", "e:bad", "b:1"] * 10, path, 0)
                self.drive("stop", path, 0, ["p:10"] * 64, 12, status=1)
                self.assertEqual(self.remaining(), {})

    def test_ten_thousand_items(self):
        items = ["b:%d" % (i * i % 3000) if i % 13 else "e:item %d" % i for i in range(10_000)]
        for path in PATHS:
            for workers in (0, 2):
                self.check(items, path, workers)

    def test_text(self):
        items = ["t:maçã", "t:" + "é" * 3000, "e:não", "b:5", "t:", "t:" + "x" * 65519, "b:0"] * 30
        for path in PATHS:
            for workers in (1, 4):
                self.check(items, path, workers, text=True)

    def test_large_results(self):
        # Around the channel buffer, then the undelivered budget, half a
        # queue and a whole queue, with smaller results on either side.
        sizes = [0, 1_048_567, 1_048_568, 1_048_569, 3, 50_000_000, 0, 9]
        for path in PATHS:
            self.check([f"b:{n}" for n in sizes], path, 3)
        if APPLE:
            half = 33_554_432
            sizes = (70_000, 8_388_592, 8_388_593, 16_777_200, 16_777_217, half - 16, half - 15, 70_000_000, 1)
            self.check([f"b:{n}" for n in sizes], "1", 2)

    def test_many_results_wrap_their_queues(self):
        # Channels refill a 1 MiB buffer, shared queues lap after 16 MiB.
        for path, count in zip(PATHS, (40, 260)):
            self.check([f"b:{900_000 + i * 1017}" for i in range(count)], path, 2)

    def test_results_that_start_on_a_page(self):
        # From 1 MiB on the caller takes over pages instead of copying them.
        sizes = [(1_048_575, 1_048_576, 7, 1_048_577, 1_064_960, 40_000, 1_081_343, 2_500_000)[i % 8] for i in range(96)]
        for path in PATHS:
            self.check([f"b:{n}" for n in sizes], path, 3)
            self.check([f"t:{'é' * 524_289}", "b:1", "t:x"] * 5, path, 2, text=True)
            # While the caller waits for a pause, the other worker starts a
            # lap on its empty queue and fills it up to a page boundary.
            self.check(["b:1048577", "b:1048577", "p:30", "b:1048575", "b:1064960"] * 15, path, 2)

    def test_delivered_results_never_change(self):
        # Two workers keep overwriting the shared queues meanwhile.
        for path in PATHS:
            rows = self.drive("steady", path, 3, ["b:2000000"] * 4 + ["o:400", "o:400"] + ["b:2000000"] * 30).stdout.split()
            self.assertEqual(rows[0], "whole")
            self.assertGreaterEqual(int(rows[1]), 4)

    def test_crashes_only_lose_their_item(self):
        for path in PATHS:
            self.check([("f", "x", "b:10", "t:ok")[i % 4] for i in range(60)], path, 4)
            # More in a row than the number of workers that may die idle.
            self.check(["f"] * 150, path, 2)
            self.check(["b:10"] * 50 + ["x"] + ["b:200000"] * 50, path, 5)

    def test_hostile_workers(self):
        # A worker that overwrites the bookkeeping can spoil results, but
        # every item still gets one reply and the caller survives.
        for path in PATHS:
            for seed in range(60):
                items = (["b:200"] * 3 + [f"h:{seed}"] + ["b:30000"] * 20) * 4
                rows = self.drive("blobs", path, 4, items).stdout.splitlines()
                self.assertEqual([row.split()[0] for row in rows], [str(i) for i in range(len(items))] + ["failed"], seed)

    def test_killed_workers(self):
        items = ["p:15"] * 500
        for path in PATHS:
            child = subprocess.Popen(self.command("blobs", path, 4, items), stdout=subprocess.PIPE, text=True)
            killed = 0
            while killed < 12 and child.poll() is None:
                for pid, parent in list(processes().items()):
                    if parent == child.pid and killed < 12:
                        try:
                            os.kill(pid, signal.SIGKILL)
                            killed += 1
                        except ProcessLookupError:
                            pass
                time.sleep(0.03)
            rows = child.communicate(timeout=60)[0].splitlines()
            self.assertEqual(child.returncode, 0)
            self.assertEqual([r.split()[0] for r in rows[:-1]], [str(i) for i in range(len(items))])
            lost = [r for r in rows[:-1] if r.split(" ", 1)[1] != "ok 0"]
            self.assertTrue(all(r.endswith(LOST) for r in lost), lost)
            self.assertLessEqual(len(lost), killed)
            self.assertEqual(rows[-1], f"failed {len(lost)}")
            # A busy machine may finish before all twelve are found.
            self.assertGreaterEqual(killed, 3)

    def test_parent_death(self):
        # Workers that wait, run and hold undelivered results all stop.
        for path in PATHS:
            for items in (["p:30"] * 200, ["b:3000000"] * 60):
                child = subprocess.Popen(self.command("slow", path, 4, items, 300), stdout=subprocess.DEVNULL)
                end = time.time() + 20
                while sum(p == child.pid for p in processes().values()) < 4 and time.time() < end:
                    time.sleep(0.01)
                child.kill()
                child.wait()
                self.assertEqual(self.remaining(10), {})

    def test_consumer_failures_leave_no_worker(self):
        for path in PATHS:
            for mode, status in (("stop", 1), ("trap", 70)):
                done = self.drive(mode, path, 6, ["p:1", "b:100000"] * 300, 25, status=status)
                self.assertEqual(len(done.stdout.splitlines()), 25)
                self.assertEqual(self.remaining(), {})

    def test_slow_consumer_bounds_memory(self):
        # The collector lets about 150 MB of delivered results pile up. Six
        # workers may add 16 MB each in shared queues and 1 MB in channels.
        for path, count, limit in zip(PATHS, (100, 250), (195_000_000, 290_000_000)):
            self.assertLess(limit, count * 2_000_000)
            command = [str(a) for a in self.command("slow", path, 6, ["b:2000000"] * count, 3)]
            pid = os.posix_spawn(command[0], command, os.environ,
                                 file_actions=[(os.POSIX_SPAWN_OPEN, 1, "/dev/null", os.O_WRONLY, 0)])
            _, status, usage = os.wait4(pid, 0)
            self.assertEqual(status, 0)
            self.assertLess(usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024), limit)

    def test_repeated_calls_leak_nothing(self):
        for path in PATHS:
            command = self.command("repeat", path, 3, ["t:a", "e:b", "b:70000", "t:c"], 300)
            child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            line = child.stdout.readline()
            # Only the program itself is left while it waits for input to end.
            left = list(processes())
            child.communicate(timeout=60)
            self.assertEqual(left, [child.pid])
            self.assertEqual(line, "0 1\n" if APPLE else "0 0\n")

    def test_system_limits_fall_back(self):
        items = ["b:10", "e:no", "t:abc"] * 20
        want = [f"{i} {expected(item)}" for i, item in enumerate(items)] + ["failed 20"]
        for path in PATHS:
            for which, value in ((resource.RLIMIT_NOFILE, 5), (resource.RLIMIT_NOFILE, 8), (resource.RLIMIT_NPROC, 1)):
                done = self.drive("blobs", path, 4, items, preexec_fn=lambda: resource.setrlimit(which, (value, value)))
                self.assertEqual(done.stdout.splitlines(), want)

    def test_public_calls(self):
        items = ["b:3", "e:no", "t:abc"]
        errors = ["item 0 ", "item 1 no", "item 2 "]
        for workers in (0, 1, 2):
            # The echo does not match the byte pattern, so leave it out of fold.
            rows = self.drive("public", "1", workers, items[:2]).stdout.splitlines()
            self.assertEqual(rows, errors[:2] + ["1"] + errors[:2] + ["1", "0 ok 3", "1 error no", "1", "0 text binary 3",
                                                                       "1 error no", "1", "true"])
        for path in PATHS:
            done = self.drive("blobs", path, 17, items, status=1)
            self.assertIn("expected 0..16 workers", done.stderr)

    def test_nested(self):
        rows = self.drive("nested", "1", 3, ["x1", "x2", "x3"]).stdout.splitlines()
        want = []
        for i, item in enumerate(("x1", "x2", "x3")):
            want += [f"{j} ok {i * 10 + j}" for j in range(5)] + [f"outer {i} {item}0 0"]
        self.assertEqual(rows, want + ["0"])

    def test_windows_split_and_detach(self):
        self.assertEqual(self.drive("split", "1", 0, []).stdout, "20\n" if APPLE else "0\n")

    def test_hostile_arguments(self):
        done = self.drive("hostile", "1", 0, [])
        self.assertEqual(done.stdout, "1\n" if APPLE else "0\n")
        for which in range(1, 60):
            done = self.drive("hostile", "1", which, [], status=1)
            self.assertEqual(done.stderr, "invalid shared window\n", which)


if __name__ == "__main__":
    unittest.main()
