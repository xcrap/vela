# Worker process reuse

Run this optional Vela comparison by itself from the repository root. Choose a new JSON path for each report.

```sh
mkdir -p .build
python3 bench/jobs/bench.py --json .build/jobs.json
```

The runner builds [one program](pilot.vel) once. Each of 25 pairs launches a fresh process in each mode in seeded random order. Both submit 128 short text transformations, with up to four workers at a time. The `once` mode starts a new worker per job. The `pool` mode reuses up to four workers for the same provider. Each completion checks the text and emits its key. The parent checks that every key arrived exactly once.

The wall clock covers startup, scheduling, all worker processes, communication, output and shutdown. It excludes compilation and the runner's output check. The report retains cold runs and every pair. These short jobs highlight process overhead. Measure longer or blocking providers separately. This comparison measures Vela's two scheduling policies and is separate from the cross-language CPU benchmarks.
