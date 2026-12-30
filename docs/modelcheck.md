# Model checking in Vela

Use `import modelcheck` to ask whether a safety rule holds in every state reachable from a starting state. The checker explores the model breadth-first. If the rule fails, it returns a shortest sequence of actions that reproduces the failure.

## Find a double booking

Run the [double-booking example](../examples/double_booking.vel) from the repository root.

```sh
./vela run examples/double_booking.vel
```

Two people can each see a free seat before either books it. The first line shows a shortest counterexample.

`0 --[A checks]--> 1 --[B checks]--> 3 --[A books]--> 7 --[B books]--> 15`

Bits 0 and 1 record who saw the free seat. Bits 2 and 3 record who booked it. State 15 has both booking bits set. The example then checks availability again in the same transition that books the seat. The second run reports `One booking at most across 8 reachable states.`

## Define a model

Encode each distinct state as a unique `u64`. Include every fact that affects the next state or the safety rule. Represent alternative choices as separate actions numbered from zero through `actionCount - 1`.

- `step: scoped fn(u64, u64) -> u64` receives the state and action and returns the successor. Return the current state for a disabled action.
- `invariant: scoped fn(u64) -> bool` returns true when the rule holds. The checker tests the initial state and each newly discovered state.

Both callbacks must give the same answer for the same inputs. Use named functions or [scoped closures](callbacks.md) with fixed captured values. A safety result covers only the encoded states, actions and rule. It cannot establish that an implementation matches the model or that a waiting task eventually runs.

## Search and read the report

With the example's `reserve` and `oneSeat` functions, start at state 0, try four actions per state and allow 16 distinct states.

```vela
states = vector()
actions = vector()
report = modelcheck.check(0, 4, 16, reserve, oneSeat, mut states, mut actions)
```

Each search clears both caller-owned vectors. The returned `modelcheck.Report` counts distinct admitted states in `visited` and calls to `step` in `transitions`, including self-loops and repeated successors. Read `report.status` before using the trace.

- `modelcheck.Status.Safe` means the reachable graph was exhausted and every state passed.
- `modelcheck.Status.Violated` means the vectors contain a shortest counterexample. Actions are tried in ascending order to break ties. If the initial state fails, the trace has one state and no actions.
- `modelcheck.Status.Incomplete` means a limit prevented a conclusion. Inspect `report.cutoff` before increasing a budget.

## Bound the search

Use `bounded` to replace the state budget with `modelcheck.Limits(maxStates, maxTransitions, maxDepth)`. All three limits are inclusive. `check` uses `~0`, the largest `u64`, for the transition and depth limits.

```vela
limits = modelcheck.Limits(16, 64, 4)
report = modelcheck.bounded(0, 4, limits, reserve, oneSeat, mut states, mut actions)
```

- `modelcheck.Cutoff.States` means another distinct state would exceed the budget. Zero skips the initial state.
- `modelcheck.Cutoff.Transitions` means another action would exceed the budget. With zero actions, the initial state alone can establish safety.
- `modelcheck.Cutoff.Depth` means a new state lies beyond the permitted number of actions from the initial state. This takes precedence over a simultaneous state cutoff.
- `modelcheck.Cutoff.None` accompanies both completed outcomes.

At the last depth the checker still tries outgoing actions, subject to the transition budget. If every edge leads to a known state, the graph can close exactly at the limit. The checker caps the state budget at 4,194,304 to respect standalone collection growth limits. Memory can run out sooner. Choose a smaller budget to leave room for the queue, predecessor records, trace and other application data.

## Replay and display a counterexample

After a violation, `actions[i]` takes `states[i]` to `states[i + 1]`. Replay checks the starting state, action range, every transition and the first invariant failure at the final state. It follows just the supplied path. The original breadth-first search establishes shortestness.

```vela
if report.status == modelcheck.Status.Violated {
    if !modelcheck.replay(0, 4, reserve, oneSeat, states, actions) {
        fail("invalid counterexample")
    }
    print(modelcheck.formatTrace(states, actions)?)
    print(modelcheck.formatLabeledTrace(states, actions, describe, label)?)
}
```

`formatTrace` uses unsigned decimal labels. `formatLabeledTrace` takes a state labeler followed by an action labeler, both `scoped fn(u64) -> string`. Both return `Result` and require exactly one more state than action. Use `replay` to verify the contents before displaying a trace from another source.
