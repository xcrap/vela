# Diagnosing the BLAKE3 workload

This diagnostic used the baseline Vela compiler at `37cbd0e` before the dictionary and decoder changes.

The [standalone C driver](blake3_control.c) uses the four unmodified BLAKE3 1.8.9 object files linked into the Vela worker. It prepares the same 16 MiB buffer before timing and uses the same standard provider API and digest fold. Each invocation checks all five returned checksums against one another. The [runner](blake3_control.py) verifies the result of every launch against the pinned answer.

| Worker | Median per call, ms | Whole-process CPU, ms | Whole-process wall, ms | Instructions, millions | Cycles, millions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Vela | 7.400 | 50.55 | 52.61 | 729 | 196 |
| Rust | 7.583 | 46.47 | 48.35 | 544 | 179 |
| Blood | 5.028 | 37.48 | 39.36 | 727 | 146 |
| C +0 | 7.427 | 44.06 | 46.14 | 498 | 170 |
| C +8 | 7.521 | 44.46 | 46.45 | 497 | 174 |
| C +16 | 7.377 | 43.55 | 45.40 | 498 | 170 |
| C +64 | 7.431 | 43.91 | 45.94 | 498 | 170 |
| C +128 | 7.440 | 44.08 | 46.08 | 498 | 170 |

C offsets are bytes from a 16 KiB page boundary. Their medians differ from Vela by less than 2%. The results give little support to input alignment or Vela call overhead as explanations for the gap to Blood. They leave the source of that gap open.

Each of 16 randomized blocks ran every worker in two separate phases. In each phase every worker occupied each launch position twice. The clock phase supplied the first three measurements. Per-call time is the median of 16 process medians, five calls per process. Whole-process CPU uses wait4 and includes startup, input preparation, all five calls and shutdown. Process wall time includes launching the child. A separate phase measured retired instructions and cycles with Darwin's `/usr/bin/time -lp`. These counters include input generation, which compilers can optimize differently. No strict CPU comparisons or language rankings use this diagnostic.

## Reproduce

From the repository root, prepare an empty pilot directory, build the full workers and then run the probe. Keep other timing jobs idle.

```sh
probe=bench/blake3-control
mkdir -p .build
pilot=$(mktemp -d .build/blake3.XXXXXXXX)
python3 -B -c 'import sys; from pathlib import Path; sys.path.insert(0,"bench/upstream/full"); import build; build.setup(); build.build(Path(sys.argv[1]).resolve())' "$pilot"
python3 -B "$probe/blake3_control.py" --pilot "$pilot" --json "$pilot/diagnostic.json"
python3 -B "$probe/replay_blake3.py" "$pilot/diagnostic.json"
```

[Raw samples and toolchain details](blake3-control.json)
