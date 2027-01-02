"""How thresholds.py turns times into thresholds, fixed before it measures.

A threshold can only take the values of its ladder, each twice the one before.
Two neighbours treat just the loops between them differently. So for each gap
of a ladder thresholds.py measures loops in the middle of it, on both sides of
the choice. One step along the ladder needs all of this:

- In enough rounds the loops of the gap would get faster by the gain of the
  ladder, as the geometric mean over all kinds. Enough means that a sign test
  has p <= 0.05, which is 10 of 12 rounds.
- No kind of loop would take more than WORST times as long, by its median.
- There are at least ROUNDS rounds.

Otherwise the value stays as it is. A second step in the same direction needs
the same of the next gap. If steps in both directions pass, the measurement
contradicts itself and the value stays. No round is left out afterwards.
"""
import math
import statistics

ROUNDS = 10
WORST = 1.5


def needed(rounds):
    """The fewest successes that a sign test does not take for chance."""
    for wins in range(rounds // 2 + 1, rounds + 1):
        if 2 * sum(math.comb(rounds, k) for k in range(wins, rounds + 1)) <= 0.05 * 2**rounds:
            return wins
    return rounds + 1


def step(rows, gain, worst=WORST):
    """Judge one step. rows maps each kind of loop to its times after the step
    over its times now, one ratio for each round."""
    counts = {len(ratios) for ratios in rows.values()}
    if len(counts) != 1:
        raise ValueError("every kind needs the same rounds")
    rounds, = counts
    means = [math.exp(statistics.fmean(math.log(ratios[r]) for ratios in rows.values())) for r in range(rounds)]
    wins = sum(mean <= 1 - gain for mean in means)
    kind = max(rows, key=lambda name: statistics.median(rows[name]))
    slowest = statistics.median(rows[kind])
    passes = rounds >= ROUNDS and wins >= needed(rounds) and slowest <= worst
    return {"passes": passes, "ratio": statistics.median(means), "wins": wins, "rounds": rounds,
            "needed": needed(rounds), "slowest": (kind, slowest)}


def walk(values, now, down, up):
    """The new value of a ladder. down and up hold the judged steps away from
    values[now], the nearest first."""
    def far(steps):
        count = 0
        while count < len(steps) and steps[count]["passes"]:
            count += 1
        return count
    lower, higher = far(down), far(up)
    return values[now] if lower and higher else values[now - lower + higher]


def waited(rate, work, setup, cpu, device):
    """The time of a loop that waits rate * work for its shader and then runs
    on the device, or on the CPU if the shader is still not ready."""
    patience = rate * work
    return setup + device if setup <= patience else patience + cpu
