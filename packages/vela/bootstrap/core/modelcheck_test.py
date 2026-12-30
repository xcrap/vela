"""Check the modelcheck standard module through the selected Vela driver."""
from collections import deque
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from toolchain import ROOT


def reference(graph, bad, limits):
    """Use complete paths in a FIFO, independently of Vela's parent indices."""
    max_states, max_edges, max_depth = limits
    visited = set()
    edges = 0

    def result(status, reason="None", states=(), actions=()):
        return " ".join(map(str, (status, reason, len(visited), edges, *states, "/", *actions)))

    if not max_states:
        return result("Incomplete", "States")
    visited.add(0)
    if bad == 0:
        return result("Violated", states=(0,))
    frontier = deque([((0,), ())])
    while frontier:
        states, actions = frontier.popleft()
        for action, dest in enumerate(graph[states[-1]]):
            if edges == max_edges:
                return result("Incomplete", "Transitions")
            edges += 1
            if dest in visited:
                continue
            if len(actions) >= max_depth:
                return result("Incomplete", "Depth")
            if len(visited) == max_states:
                return result("Incomplete", "States")
            visited.add(dest)
            path = states + (dest,), actions + (action,)
            if dest == bad:
                return result("Violated", "None", *path)
            frontier.append(path)
    return result("Safe")


class ModelCheck(unittest.TestCase):
    def run_model(self, code):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "main.vel"
            source.write_text("import modelcheck\n" + code)
            result = subprocess.run([ROOT / "vela", "run", source], capture_output=True,
                                    text=True, timeout=120)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            return result.stdout.splitlines()

    def test_generated_graphs(self):
        # Independent rows encode one edge per action. Include empty
        # action sets, unreachable bad states, cycles and equal-depth ties.
        rng = random.Random(733)
        cases = []
        calls = []
        for n in range(1, 13):
            for width in range(5):
                graph = [[rng.randrange(n) for _ in range(width)] for _ in range(n)]
                data = "".join(chr(65 + v) for row in graph for v in row)
                for bad, limits in (
                    (n, (n, n * width, n)),
                    (rng.randrange(n), (n, n * width, n)),
                    (rng.randrange(n + 1), (rng.randrange(n), n * width, n)),
                    (rng.randrange(n + 1), (n, rng.randrange(n * width + 1), n)),
                    (rng.randrange(n + 1), (n, n * width, rng.randrange(n))),
                ):
                    cases.append((graph, bad, limits))
                    calls.append(f'    probe("{data}", {width}, {bad}, {limits[0]}, {limits[1]}, {limits[2]})')
        output = self.run_model("""
fn probe(data: string, width: u64, bad: u64, count: u64, edges: u64, depth: u64) {
    states = vector()
    actions = vector()
    limits = modelcheck.Limits(count, edges, depth)
    r = modelcheck.bounded(0, width, limits, fn[data, width](s, a) {
        return data[s * width + a] - 'A'
    }, fn[bad](s) { return s != bad }, mut states, mut actions)
    status = "Incomplete"
    if r.status == modelcheck.Status.Safe { status = "Safe" }
    if r.status == modelcheck.Status.Violated { status = "Violated" }
    reason = "None"
    if r.cutoff == modelcheck.Cutoff.States { reason = "States" }
    if r.cutoff == modelcheck.Cutoff.Transitions { reason = "Transitions" }
    if r.cutoff == modelcheck.Cutoff.Depth { reason = "Depth" }
    line = status + " " + reason + " " + text(r.visited) + " " + text(r.transitions)
    for s in states { line = line + " " + text(s) }
    line = line + " /"
    for a in actions { line = line + " " + text(a) }
    print(line)
}
fn main() {
""" + "\n".join(calls) + "\n}\n")
        self.assertEqual(len(output), len(cases))
        for case, got in zip(cases, output):
            with self.subTest(case=case):
                self.assertEqual(got, reference(*case))

    def test_shortest_witness_and_action_order(self):
        # The first branch is longer. Two later branches reach the same
        # violation at equal depth, so the smaller action wins the tie.
        output = self.run_model("""
fn advance(state: u64, action: u64) -> u64 {
    if state == 0 { return action + 1 }
    if state == 1 { return 4 }
    if action == 1 { return 5 }
    return state
}
fn holds(state: u64) -> bool { return state != 5 }
fn main() {
    states = vector()
    actions = vector()
    report = modelcheck.check(0, 3, 6, advance, holds, mut states, mut actions)
    print(report.status == modelcheck.Status.Violated)
    print(report.visited)
    print(report.transitions)
    for state in states { print(state) }
    for action in actions { print(action) }
}
""")
        self.assertEqual(output, ["true", "6", "8", "0", "2", "5", "1", "1"])

    def test_budget_and_reuse(self):
        output = self.run_model("""
fn main() {
    states = vector()
    actions = vector()
    mask = ~0
    for limit in 0..3 {
        push(mut states, 99)
        push(mut actions, 99)
        report = modelcheck.check(mask, 2, limit, fn[mask](state, action) {
            if action == 0 { return state }
            return state ^ mask
        }, fn[](state) { return true }, mut states, mut actions)
        print(report.status == modelcheck.Status.Safe)
        print(report.status == modelcheck.Status.Incomplete)
        print(report.visited)
        print(report.transitions)
        print(states.len)
        print(actions.len)
    }
}
""")
        self.assertEqual(output, ["false", "true", "0", "0", "0", "0",
                                  "false", "true", "1", "2", "0", "0",
                                  "true", "false", "2", "4", "0", "0"])

    def test_exact_limits_and_cycles_at_last_depth(self):
        # The reachable graph is 0 -> {1, 2} -> 3, with self-loops at 3.
        # All eight edges must be explored, including those at depth two.
        output = self.run_model("""
fn advance(s: u64, a: u64) -> u64 {
    if s == 0 { return a + 1 }
    return 3
}
fn holds(s: u64) -> bool { return true }
fn run(limits: modelcheck.Limits, reason: modelcheck.Cutoff) {
    states = vector()
    actions = vector()
    r = modelcheck.bounded(0, 2, limits, advance, holds, mut states, mut actions)
    if r.cutoff != reason { fail("unexpected cutoff") }
    if reason == modelcheck.Cutoff.None {
        if r.status != modelcheck.Status.Safe { fail("closed graph") }
    } else {
        if r.status != modelcheck.Status.Incomplete { fail("premature proof") }
    }
    if states.len != 0 || actions.len != 0 { fail("unexpected trace") }
    print(r.visited)
    print(r.transitions)
}
fn main() {
    run(modelcheck.Limits(4, 8, 2), modelcheck.Cutoff.None)
    run(modelcheck.Limits(4, 7, 2), modelcheck.Cutoff.Transitions)
    run(modelcheck.Limits(4, 8, 1), modelcheck.Cutoff.Depth)
    run(modelcheck.Limits(3, 8, 2), modelcheck.Cutoff.States)
    run(modelcheck.Limits(3, 8, 1), modelcheck.Cutoff.Depth)
}
""")
        self.assertEqual(output, ["4", "8", "4", "7", "3", "3", "3", "3", "3", "3"])

    def test_zero_and_maximum_limits(self):
        output = self.run_model("""
fn stay(s: u64, a: u64) -> u64 {
    if a >= 7 { fail("transition over budget") }
    return s
}
fn holds(s: u64) -> bool { return true }
fn main() {
    states = vector()
    actions = vector()
    empty = modelcheck.bounded(0, 1, modelcheck.Limits(0, 0, 0),
        stay, holds, mut states, mut actions)
    print(empty.cutoff == modelcheck.Cutoff.States)
    none = modelcheck.bounded(0, 0, modelcheck.Limits(1, 0, 0),
        stay, holds, mut states, mut actions)
    print(none.status == modelcheck.Status.Safe)
    blocked = modelcheck.bounded(0, 1, modelcheck.Limits(1, 0, 0),
        stay, holds, mut states, mut actions)
    print(blocked.cutoff == modelcheck.Cutoff.Transitions)
    loop = modelcheck.bounded(0, 1, modelcheck.Limits(1, 1, 0),
        stay, holds, mut states, mut actions)
    print(loop.status == modelcheck.Status.Safe)
    wide = modelcheck.bounded(0, ~0, modelcheck.Limits(~0, 7, ~0),
        stay, holds, mut states, mut actions)
    print(wide.cutoff == modelcheck.Cutoff.Transitions)
    print(wide.visited)
    print(wide.transitions)
}
""")
        self.assertEqual(output, ["true"] * 5 + ["1", "7"])

    def test_violation_on_last_permitted_transition(self):
        output = self.run_model("""
fn main() {
    states = vector()
    actions = vector()
    for depth in 1..3 {
        limits = modelcheck.Limits(3, 2, depth)
        r = modelcheck.bounded(0, 1, limits, fn[](s, a) { return s + 1 },
            fn[](s) { return s < 2 }, mut states, mut actions)
        print(r.status == modelcheck.Status.Violated)
        print(r.cutoff == modelcheck.Cutoff.Depth)
        print(states.len)
        print(actions.len)
    }
}
""")
        self.assertEqual(output, ["false", "true", "0", "0", "true", "false", "3", "2"])

    def test_replay_tampering_and_labels(self):
        output = self.run_model("""
fn advance(s: u64, a: u64) -> u64 {
    if a >= 2 { fail("bad action reached the model") }
    return s + a + 1
}
fn holds(s: u64) -> bool { return s < 3 }
fn actionName(a: u64) -> string {
    if a == 0 { return "歩く" }
    return "跳ぶ"
}
fn main() {
    states = vector()
    actions = vector()
    report = modelcheck.check(0, 2, 8, advance, holds, mut states, mut actions)
    print(report.status == modelcheck.Status.Violated)
    print(modelcheck.replay(0, 2, advance, holds, states, actions))
    print(modelcheck.formatTrace(states, actions)?)
    prefix = "étape "
    print(modelcheck.formatLabeledTrace(states, actions,
        fn[prefix](s) { return prefix + text(s) }, actionName)?)
    print(modelcheck.replay(7, 2, advance, holds, states, actions))
    actions[0] = ~0
    print(modelcheck.replay(0, 2, advance, holds, states, actions))
    actions[0] = 1
    print(modelcheck.replay(0, 2, advance, holds, states, actions))
    actions[0] = 0
    states[1] = 2
    print(modelcheck.replay(0, 2, advance, holds, states, actions))
    states[1] = 1
    states[2] = 4
    print(modelcheck.replay(0, 2, advance, holds, states, actions))
    states[2] = 3
    print(modelcheck.replay(0, 2, advance, fn[](s) { return s < 4 }, states, actions))
    print(modelcheck.replay(0, 2, advance, fn[](s) { return s < 1 }, states, actions))
    print(modelcheck.replay(0, 2, advance, holds, states, actions))
}
""")
        self.assertEqual(output, ["true", "true", "0 --[0]--> 1 --[1]--> 3",
                                  "étape 0 --[歩く]--> étape 1 --[跳ぶ]--> étape 3"]
                         + ["false"] * 7 + ["true"])

    def test_trace_shape_and_single_state(self):
        output = self.run_model("""
fn forbidden(s: u64, a: u64) -> u64 {
    fail("invalid trace called the model")
    return s
}
fn rejects(s: u64) -> bool { return false }
fn main() {
    states = vector()
    actions = vector()
    empty = modelcheck.formatTrace(states, actions)
    print(empty.ok)
    print(modelcheck.replay(~0, 0, forbidden, rejects, states, actions))
    push(mut states, ~0)
    print(modelcheck.replay(~0, 0, forbidden, rejects, states, actions))
    print(modelcheck.formatTrace(states, actions)?)
    push(mut states, 0)
    extra = modelcheck.formatTrace(states, actions)
    print(extra.ok)
    print(modelcheck.replay(~0, 0, forbidden, rejects, states, actions))
    push(mut actions, 0)
    push(mut actions, 1)
    short = modelcheck.formatTrace(states, actions)
    print(short.ok)
    print(modelcheck.replay(~0, 0, forbidden, rejects, states, actions))
}
""")
        self.assertEqual(output, ["false", "false", "true", str(2**64 - 1)] + ["false"] * 4)

    def test_initial_state(self):
        output = self.run_model("""
fn main() {
    states = vector()
    actions = vector()
    report = modelcheck.check(42, 0, 1, fn[](s, a) { return s },
                              fn[](s) { return s < 42 }, mut states, mut actions)
    print(report.status == modelcheck.Status.Violated)
    print(report.visited)
    print(report.transitions)
    print(states[0])
    print(actions.len)
}
""")
        self.assertEqual(output, ["true", "1", "0", "42", "0"])


if __name__ == "__main__":
    unittest.main()
