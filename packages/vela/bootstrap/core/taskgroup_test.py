"""Structured worker completion, cancellation and parent cleanup."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from toolchain import EMULATE, ROOT


SOURCE = """
import net
import taskgroup

fn work(s: string) -> Result<u64> {
    if net.workerId() == 0 { fail("parent executed a worker") }
    if s == "reject" { return failure("rejected") }
    if s == "max" { return success(~0) }
    if s == "release" { writeFile(arg(2), "ready")? }
    if s == "slow" || s == "block" {
        if s == "slow" { writeFile(arg(2), text(net.workerId()))? }
        socket = net.socket()
        net.bind(mut socket, "127.0.0.1", 0)?
        net.wait(mut socket, false, net.now() + 60000)?
    }
    if s == "fast" {
        // The slow sibling must have started before this reply can win.
        while true {
            marker = readFile(arg(2))
            if marker.ok && marker.value != "" { break }
        }
    }
    return success(s.len)
}

fn checkReaped() {
    marker = readFile(arg(2))
    if !marker.ok { fail("missing worker") }
    status = files("/proc/" + marker.value)
    if status.ok { fail("loser still alive or unreaped") }
}

fn done(key: u64, reply: Result<u64>) {
    if net.workerId() != 0 { fail("worker ran completion") }
    if arg(1) == "race" { checkReaped() }
    if reply.ok { print(text(key) + "=" + text(reply.value)) }
    else { print(text(key) + "!" + reply.error) }
}

fn cleanup(key: u64, cancelled: bool) {
    if net.workerId() != 0 { fail("worker ran cleanup") }
    if arg(1) == "race" || arg(1) == "winner" { checkReaped() }
    if cancelled { print("cancel " + text(key)) }
    else { print("clean " + text(key)) }
}

fn main() {
    inputs = stringVector()
    end = net.now() + 5000
    if arg(1) == "empty" {
        print(taskgroup.all(inputs, end, work, done, cleanup)?)
        none = taskgroup.race(inputs, end, work, done, cleanup)
        print(none.error)
        return
    }
    if arg(1) == "rejection" {
        push(mut inputs, "reject")
        for i in 0..5 { push(mut inputs, "block") }
        print(taskgroup.race(inputs, end, work, done, cleanup)?)
        return
    }
    if arg(1) == "race" {
        push(mut inputs, "slow")
        push(mut inputs, "fast")
        print(taskgroup.race(inputs, end, work, done, cleanup)?)
        return
    }
    if arg(1) == "values" || arg(1) == "failedValues" || arg(1) == "expiredValues" {
        out = vector()
        push(mut out, 77)
        if arg(1) == "values" {
            push(mut inputs, "fast")
            push(mut inputs, "release")
            push(mut inputs, "max")
            push(mut inputs, "")
        } else {
            push(mut inputs, "block")
            push(mut inputs, "reject")
            if arg(1) == "expiredValues" { end = 0 }
        }
        size = taskgroup.allValues(inputs, end, work, mut out, cleanup)
        if size.ok { print(size.value) } else { print(size.error) }
        for value in out { print(value) }
        return
    }
    if arg(1) == "winner" || arg(1) == "failedWinner" {
        if arg(1) == "winner" {
            push(mut inputs, "slow")
            push(mut inputs, "fast")
        } else {
            push(mut inputs, "block")
            push(mut inputs, "reject")
        }
        result = taskgroup.raceValue(inputs, end, work, cleanup)
        if result.ok { print(result.value) } else { print(result.error) }
        return
    }
    if arg(1) == "scoped" {
        push(mut inputs, "Hi")
        label = "reply " + arg(1)
        expected = 2
        count = taskgroup.all(inputs, end, work, fn[label, expected](key, reply) {
            if !reply.ok || reply.value != expected { fail("unexpected result") }
            print(label + text(key))
        }, fn[label](key, cancelled) {
            if cancelled { fail("lost reply") }
            print(label + " done")
        })?
        print(count)
        return
    }
    if arg(1) == "timeout" {
        push(mut inputs, "slow")
        end = net.now() + 100
    } else if arg(1) == "invalid" {
        push(mut inputs, "accepted")
        s = "x"
        for i in 0..16 { s = s + s }
        push(mut inputs, s + "x")
    } else {
        push(mut inputs, "one")
        push(mut inputs, "reject")
        push(mut inputs, "")
    }
    count = taskgroup.all(inputs, end, work, done, cleanup)
    if count.ok { print(count.value) } else { print(count.error) }
}
"""


class TaskGroups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        folder = Path(work.name)
        source = folder / "test.vel"
        source.write_text(SOURCE)
        cls.executable = folder / "test"
        subprocess.run([ROOT / "vela", "build", source, "--no-foreign", "-o", cls.executable],
                       check=True, timeout=120)

    def invoke(self, case):
        runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []
        marker = self.executable.with_name(case + ".pid")
        result = subprocess.run([*runner, self.executable, case, marker],
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_all(self):
        lines = self.invoke("all")
        self.assertCountEqual(lines[:3], ["0=3", "1!rejected", "2=0"])
        self.assertEqual(lines[3:], ["clean 0", "clean 1", "clean 2", "3"])

    def test_race_reaps_before_cleanup(self):
        self.assertEqual(self.invoke("race"), ["1=4", "cancel 0", "clean 1", "1"])

    def test_failure_wins_and_cancels_running_and_queued_siblings(self):
        self.assertEqual(self.invoke("rejection"), [
            "0!rejected", "clean 0", "cancel 1", "cancel 2", "cancel 3", "cancel 4", "cancel 5", "0"])

    def test_deadline_and_partial_admission(self):
        self.assertEqual(self.invoke("timeout"), ["cancel 0", "timeout"])
        self.assertEqual(self.invoke("invalid"), ["cancel 0", "job input exceeds 65536 bytes"])

    def test_scoped_parent_callbacks(self):
        self.assertEqual(self.invoke("scoped"), ["reply scoped0", "reply scoped done", "1"])

    def test_ordered_values_append_only_after_success(self):
        self.assertEqual(self.invoke("values"), [
            "clean 0", "clean 1", "clean 2", "clean 3", "4", "77", "4", "7", str(2**64 - 1), "0"])
        self.assertEqual(self.invoke("failedValues"), ["cancel 0", "clean 1", "rejected", "77"])
        self.assertEqual(self.invoke("expiredValues"), ["cancel 0", "cancel 1", "timeout", "77"])

    def test_race_value_propagates_first_worker_result(self):
        self.assertEqual(self.invoke("winner"), ["cancel 0", "clean 1", "4"])
        self.assertEqual(self.invoke("failedWinner"), ["cancel 0", "clean 1", "rejected"])

    def test_empty(self):
        self.assertEqual(self.invoke("empty"), ["0", "empty race"])


if __name__ == "__main__":
    unittest.main()
