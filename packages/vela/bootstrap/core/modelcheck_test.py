"""Check the modelcheck standard module through the selected Vela driver."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


class ModelCheck(unittest.TestCase):
    def run_model(self, code):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "main.vel"
            source.write_text("import modelcheck\n" + code)
            result = subprocess.run([ROOT / "vela", "run", source], capture_output=True,
                                    text=True, timeout=120)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            return result.stdout.splitlines()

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
