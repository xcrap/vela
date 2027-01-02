"""Orders in which programs take turns, so that no place favours one of them."""


def square(labels):
    """One complete cycle of a balanced Latin square.

    Every label comes equally often in every place, and equally often right
    after every other one. An odd number of labels needs the mirrored square as
    well, and so twice as many turns as labels.
    """
    n = len(labels)
    row = [(i + 1) // 2 if i % 2 else (n - i // 2) % n for i in range(n)]
    cycle = [[labels[(i + r) % n] for i in row] for r in range(n)]
    return cycle + [turn[::-1] for turn in cycle] if n % 2 and n > 1 else cycle


def orders(labels, rounds):
    """Return exactly this many turns, which have to be complete cycles."""
    cycle = square(labels)
    if len(labels) < 2 or rounds <= 0 or rounds % len(cycle):
        raise ValueError("use complete order cycles")
    return [list(turn) for _ in range(rounds // len(cycle)) for turn in cycle]


def complete(labels, turns):
    """Return at least this many turns, filled up to complete cycles."""
    cycle = square(labels)
    return [list(turn) for _ in range(-(-turns // len(cycle))) for turn in cycle]


def schedule(labels, turns):
    """Return one order of the programs for each turn.

    Take the rows of a Latin square in turn, evenly spaced if there are more
    rows than turns. With as many turns as rows, every program runs equally
    often in every place.
    """
    cycle = square(labels)
    step = max(1, len(cycle) / turns)
    return [list(cycle[int(turn * step) % len(cycle)]) for turn in range(turns)]
