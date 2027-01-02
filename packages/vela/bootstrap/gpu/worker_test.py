"""Run flagged programs with worker processes and compare them with the CPU.

    python3 -B packages/vela/bootstrap/gpu/worker_test.py

Only the process that started the program uses the device. Its arrays keep
their buffers while workers come and go. A worker runs its loops on the CPU.
"""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import unittest

from flag_test import Case
from metal import CACHE, caches, empty_cache, mac, settings, uses_device

LOOPS = """
fn step(mut a: u32[], k: u32) {
    for i in 0..a.len { a[i] = (a[i] ^ k) * u32(2654435761) + u32(i) }
}

// Each element depends on the one before, so this stays on the CPU and
// writes to the same pages.
fn chain(mut a: u32[]) -> u64 {
    last = u32(1)
    t = 0
    for i in 0..a.len {
        last = a[i] * u32(3) + last
        a[i] = last
        t = t * 31 + u64(last)
    }
    return t
}

fn work(name: string) -> Result<u64> {
    if name == "bad" { fail("worker failure") }
    a = u32s(300000)
    for r in 0..3 { step(mut a, u32(name.len + r)) }
    return success(chain(mut a))
}
"""

SPAWN = "import net\n" + LOOPS + """
fn handle(mut channel: Socket) {
    buf = bytes(1)
    first = work("first")
    if !first.ok { fail(first.error) }
    ready = net.wait(mut channel, false, net.now() + 60000)
    if !ready.ok { fail(ready.error) }
    request = net.read(mut channel, mut buf, 0, 1)
    if !request.ok || request.value != 1 { fail("missing request") }
    buf[0] = (first.value + buf[0]) & 127
    sent = net.write(mut channel, buf, 0, 1)
    if !sent.ok || sent.value != 1 { fail("missing reply") }
}

fn main() {
    large = u32s(1000000)
    small = u32s(3000)
    for round in 0..3 {
        // Without this the first device call happens with a worker alive.
        if arg(1) != "late" {
            step(mut large, u32(round))
            step(mut small, u32(round))
        }
        print(chain(mut large))
        task = net.socket()
        net.spawn(mut task, handle)?
        for r in 0..3 {
            step(mut large, u32(100 + r))
            step(mut small, u32(100 + r))
            print(chain(mut large))
            print(chain(mut small))
            step(mut large, u32(200 + r))
        }
        message = [1]
        net.write(mut task, message, 0, 1)?
        step(mut large, u32(300))
        net.wait(mut task, false, net.now() + 60000)?
        if net.read(mut task, mut message, 0, 1)? != 1 { fail("worker closed") }
        print(message[0])
        step(mut large, u32(400))
        print(net.join(mut task, net.now() + 60000)?)
        step(mut large, u32(500))
        print(chain(mut large))
    }
}
"""

# In the default mode the first loop only starts the device setup on another
# thread. The worker then starts in the middle of it, as long as setup takes
# longer than that loop on the CPU. With shaders to compile it clearly does.
EARLY = "import net\n" + LOOPS + """
fn handle(mut channel: Socket) {
    buf = bytes(1)
    done = work("early")
    if !done.ok { fail(done.error) }
    buf[0] = done.value & 127
    sent = net.write(mut channel, buf, 0, 1)
    if !sent.ok || sent.value != 1 { fail("missing reply") }
}

fn worker() -> Result<u64> {
    task = net.socket()
    net.spawn(mut task, handle)?
    message = [1]
    net.wait(mut task, false, net.now() + 60000)?
    if net.read(mut task, mut message, 0, 1)? != 1 { fail("worker closed") }
    print(message[0])
    return net.join(mut task, net.now() + 60000)
}

fn main() {
    large = u32s(1200000)
    step(mut large, u32(1))
    print(worker()?)
    for r in 0..40 { step(mut large, u32(r)) }
    print(worker()?)
    print(chain(mut large))
}
"""

POOL = "import net\n" + LOOPS + """
fn job(name: string) -> Result {
    found = work(name)?
    return success(text(found))
}

fn finish(mut q: Reactor, key: u64, reply: Result) {
    if !reply.ok { fail(reply.error) }
    print(text(key) + " " + reply.value)
}

fn main() {
    print(work("parent")?)
    q = net.reactor()
    net.pool(mut q, 3)?
    end = net.now() + 60000
    for k in 0..6 {
        name = "job"
        for i in 0..k { name = name + "x" }
        net.submit(mut q, k, name, end, job, finish)?
    }
    print(work("between")?)
    while net.pending(q) > 0 { net.step(mut q, end)? }
    print(work("after")?)
}
"""

GROUP = "import net\nimport taskgroup\n" + LOOPS + """
fn cleanup(key: u64, cancelled: bool) { print("done " + text(key)) }

fn main() {
    print(work("parent")?)
    names = stringVector()
    push(mut names, "Pico")
    push(mut names, "Terceira")
    push(mut names, "Faial")
    found = vector()
    taskgroup.allValues(names, net.now() + 60000, work, mut found, cleanup)?
    for i in 0..found.len { print(found[i]) }
    print(work("after")?)
    push(mut names, "bad")
    failed = taskgroup.allValues(names, net.now() + 60000, work, mut found, cleanup)
    print(failed.ok)
    print(work("last")?)
}
"""


@uses_device
class Workers(Case):
    def compare(self, text, *args, workers, compiling=0):
        file = self.write("workers.vel", text)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda flags: self.vela("build", file, *flags), (["-o", "cpu"], ["--with-gpu", "-o", "gpu"])))

        def run(name, **env):
            return subprocess.run([self.work / name, *args], env={"HOME": os.environ["HOME"], **settings(), **env},
                                  capture_output=True, text=True, timeout=300)

        # Jobs finish in any order. Everything else is deterministic.
        cpu = run("cpu")
        self.assertEqual(cpu.returncode, 0, cpu.stderr)
        gpu, skipped = self.work / "gpu", mac().reason
        starts = [(mode, {}) for mode in ("off", "force", "force", "")] + [("", empty_cache()) for _ in range(compiling)]
        for mode, cache in starts:
            # On an M4 Pro, setup takes 8 ms with known shaders and 55 with new ones.
            # bridge_test.py checks that they do go to this folder.
            self.assertFalse(cache and (caches() / cache[CACHE]).exists(), "the shaders may be known already")
            done = run("gpu", VELA_GPU_TRACE="1", VELA_GPU=mode, **cache)
            self.assertEqual((done.returncode, sorted(done.stdout.split("\n"))), (0, sorted(cpu.stdout.split("\n"))),
                             f"{mode}\n{done.stderr}")
            lines = [line for line in done.stderr.split("\n") if "vela-gpu: " in line]
            reasons = [line.split("reason=")[1].split()[0] for line in lines if "reason=" in line]
            if mode == "force" and not skipped:
                # Each worker says once for each kernel that it used the CPU.
                self.assertIn(len(reasons), workers, done.stderr)
                self.assertEqual(set(reasons), {"fork"}, done.stderr)
                self.assertTrue(any("vela-gpu: dispatch " in line for line in lines), done.stderr)
            if cache and not skipped:
                # Setup still ran at the first loop, and the worker starts right after that.
                self.assertEqual(reasons[:1], ["compiling"], done.stderr)
        if skipped:
            self.skipTest("compared on the CPU only, " + skipped)
        # A worker cannot give what require promises.
        done = run("gpu", VELA_GPU="require")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("did not complete on the device: fork", done.stderr)

    def test_spawn(self):
        self.compare(SPAWN, workers=[3])

    def test_first_dispatch_beside_a_worker(self):
        self.compare(SPAWN, "late", workers=[3])

    def test_worker_during_setup(self):
        self.compare(EARLY, workers=[2], compiling=11)

    def test_pool(self):
        self.compare(POOL, workers=[3])

    def test_group(self):
        # The failing job cancels the three beside it, and a worker stopped
        # before its first loop has nothing to report.
        self.compare(GROUP, workers=range(3, 7))


if __name__ == "__main__":
    unittest.main()
