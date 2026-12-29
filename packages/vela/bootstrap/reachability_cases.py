"""Cross-check Vela's entry-point policies and bounded call-graph traversal."""
import ctypes as c
from itertools import product
import subprocess
import sys


def check(folder, assembly):
    linux = sys.platform == "linux"
    lib = folder / "reachability.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", lib], check=True)
    name = "vx_user.vela_reachable" if linux else "vela_reachable"
    mark = getattr(c.CDLL(str(lib)), name)
    word = c.c_uint64
    mark.argtypes = [c.c_void_p, word] * 5 + [word, word]
    mark.restype = word
    invalid = 2**64 - 1

    def run(names, rows, edges, policy, on_linux, capacity, slots):
        # Poison both the scratch space and the bytes around the live mask.
        live = (c.c_uint8 * (capacity + 2))(*([71] * (capacity + 2)))
        queue = (word * (slots + 2))(*([invalid] * (slots + 2)))
        size = mark(names, len(names), (word * len(rows))(*rows), len(rows),
                    (word * len(edges))(*edges), len(edges), c.byref(live, 1),
                    capacity, c.byref(queue, 8), slots, ord(policy), on_linux)
        if live[0] != 71 or live[-1] != 71 or queue[0] != invalid or queue[-1] != invalid:
            raise ValueError("reachability wrote outside its workspace")
        return size, live[1:-1]

    def verify(names, children, policy, on_linux):
        def root(s):
            if on_linux:
                s = s.removeprefix("vx_user.")
            if policy == "W":
                return "." not in s.removeprefix("vx_user.")
            if policy == "A":
                return not s.startswith("http.")
            return s == "main" or (policy == "J" and s.startswith("json.portable"))

        n = len(names)
        expected = {i for i, s in enumerate(names) if root(s)}
        todo = list(expected)
        while todo:
            for j in children[todo.pop()]:
                if j not in expected:
                    expected.add(j)
                    todo.append(j)
        data, rows, edges = bytearray(), [0, 0], []
        for symbol, links in zip(names, children):
            data.extend(symbol.encode())
            edges.extend(links)
            rows.extend([len(data), len(edges)])
        correct = len(expected), [int(i in expected) for i in range(n)]
        actual = run(bytes(data), rows, edges, policy, on_linux, n, n)
        if actual != correct:
            raise ValueError(f"{policy} graph mismatch {correct} vs {actual}")

    count = 0
    for policy, on_linux in product("MJAW", (False, True)):
        # Include every cycle, self-edge and disconnected component on three nodes.
        names = ["main", "vx_user.http.answer", "json.portableValue"]
        for mask in range(512):
            children = [[j for j in range(3) if mask & (1 << (3*i + j))] for i in range(3)]
            verify(names, children, policy, on_linux)
            count += 1
        names = ["main0", "mai", "vx_user.pipe", "vx_user.vx_user.socket",
                 "http", "http.run", "https.go", "json.portable", "json.portabl", "é.c"]
        verify(names, [[] for _ in names], policy, on_linux)
        verify([], [], policy, on_linux)
        count += 2
    # Deep chain with duplicated edges. Recursion or marking on pop would
    # exhaust a bounded stack even though there is only one entry point.
    n = 8192
    verify(["main"] + [f"x.{i}" for i in range(1, n)],
           [[(i + 1) % n] * 3 for i in range(n)], "M", True)
    for rows, links, policy, capacity, slots in (
        ([], [], "M", 1, 1), ([0, 0, 4], [], "M", 1, 1),
        ([0, 0, 4, 0], [], "X", 1, 1), ([0, 0, 4, 0], [], "M", 0, 1),
        ([0, 0, 4, 0], [], "M", 1, 0), ([0, 0, 4, 1], [1], "M", 1, 1),
        ([0, 0, 4, 1], [invalid], "M", 1, 1), ([0, 0, 5, 0], [], "M", 1, 1),
        ([0, 0, 3, 2, 4, 1], [0], "M", 2, 2), ([0, 0, 5, 0, 4, 0], [], "M", 2, 2),
        ([0, 0, 2, 0, 4, 1], [2], "M", 2, 2),
    ):
        if run(b"main", rows, links, policy, False, capacity, slots)[0] != invalid:
            raise ValueError("accepted malformed call graph")
    print(f"Reachability matched {count+1:,} graphs and rejected 11 malformed inputs")
