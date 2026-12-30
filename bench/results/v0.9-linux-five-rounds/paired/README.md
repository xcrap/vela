# Five rounds of optimization on Linux x86-64

We compared Vela at c4b8038 with the final build at 3465dac, and separately compared the earlier 9192449 build with the same final build. Each end-to-end comparison used 120 pairs on synthetic data. The [standard three-language suites](../README.md) ran separately. These comparisons concern compiled program speed.

For fresh processes the two builds alternated order on the same logical CPU. The CPU rotated every two rounds. After two warm-ups the driver recorded CPU nanoseconds in [previous, new] order. Packets used four checked calls per sample following one warm-up, timed with the thread CPU clock. Ledger and Tokens used the process clock. Large Tokens used wait4. Every output had to match its reference. The fixtures have 300,007 ledger entries and 1,009 or 30,000 exported rows.

The tables report median milliseconds. Each group uses a 3% threshold and a two-sided paired sign test with p ≤ 0.05/4. The pilots guided development. After an inconclusive trial of 80 pairs for the final decimal change, a separate 200-pair follow-up found a significant improvement only for Large Tokens. A final diagnostic correction for invalid calls followed those two trials. Their percentage changes do not add up to the end-to-end result.

## End-to-end results

### Five rounds from c4b8038

[Raw samples](baseline.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.8229 | 1.1713 | 113/120 | 9.53e-26 | win |
| ledger | 7.5122 | 6.2440 | 90/120 | 3.773e-08 | win |
| tokens | 1.0811 | 0.8144 | 93/120 | 1.113e-09 | win |
| tokens-large | 29.3005 | 18.1825 | 118/120 | 1.093e-32 | win |

### Including the earlier allocator changes from 9192449

[Raw samples](previous.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 5.0391 | 1.2855 | 120/120 | 1.505e-36 | win |
| ledger | 20.4302 | 8.0229 | 120/120 | 1.505e-36 | win |
| tokens | 2.4602 | 0.8420 | 116/120 | 1.279e-29 | win |
| tokens-large | 81.8735 | 21.0410 | 120/120 | 1.505e-36 | win |

## Development trials

### Repeated JSON rows and checked word loads at d968ccc

[Raw samples](r1.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.8517 | 1.9078 | 12/30 | 0.3616 | inconclusive |
| ledger | 6.9930 | 6.6497 | 17/30 | 0.5847 | inconclusive |
| tokens | 1.1338 | 0.7891 | 27/30 | 8.43e-06 | win |
| tokens-large | 27.7280 | 21.7935 | 30/30 | 1.863e-09 | win |

### Bounded collection and indexed loads at a207d9d

[Raw samples](r2a.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.5775 | 1.6106 | 13/30 | 0.5847 | inconclusive |
| ledger | 7.4665 | 6.8798 | 17/30 | 0.5847 | inconclusive |
| tokens | 0.8436 | 0.8869 | 17/30 | 0.5847 | inconclusive |
| tokens-large | 20.1580 | 19.2115 | 23/30 | 0.005223 | win |

### Packed decimal digits at c2487af

[Raw samples](r2.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.5518 | 1.5602 | 25/48 | 0.8854 | inconclusive |
| ledger | 6.6803 | 6.1734 | 34/48 | 0.005515 | win |
| tokens | 0.8159 | 0.8233 | 25/48 | 0.8854 | inconclusive |
| tokens-large | 20.3035 | 19.3130 | 31/48 | 0.05946 | inconclusive |

### AVX2 fills, byte reads and memory clearing from c20d9a9 to a918fb3

[Raw samples](r4.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.5900 | 1.0029 | 46/48 | 8.363e-12 | win |
| ledger | 7.0070 | 7.3548 | 25/48 | 0.8854 | inconclusive |
| tokens | 0.8802 | 0.9599 | 24/48 | 1 | inconclusive |
| tokens-large | 20.7485 | 19.6765 | 30/48 | 0.1114 | inconclusive |

### String scanning and call arguments from a918fb3 to 85e71b1

[Raw samples](r5a.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.0357 | 1.0345 | 24/48 | 1 | inconclusive |
| ledger | 6.4261 | 6.4586 | 28/48 | 0.3123 | inconclusive |
| tokens | 0.8312 | 0.7819 | 28/48 | 0.3123 | inconclusive |
| tokens-large | 20.1685 | 16.8595 | 44/48 | 1.514e-09 | win |

### Extended decimal prefixes from 85e71b1, first trial

[Raw samples](r5.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.1202 | 1.0366 | 49/80 | 0.05666 | inconclusive |
| ledger | 6.1208 | 5.7036 | 50/80 | 0.03299 | inconclusive |
| tokens | 0.7511 | 0.7713 | 43/80 | 0.5764 | inconclusive |
| tokens-large | 18.3535 | 17.4055 | 51/80 | 0.01832 | inconclusive |

### Extended decimal prefixes from 85e71b1, longer follow-up

[Raw samples](confirm.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.0058 | 1.0018 | 108/200 | 0.2888 | inconclusive |
| ledger | 6.5954 | 6.2699 | 117/200 | 0.0194 | inconclusive |
| tokens | 0.7482 | 0.7269 | 109/200 | 0.2292 | inconclusive |
| tokens-large | 18.4255 | 17.0840 | 130/200 | 2.653e-05 | win |

## Upstream worker trials

Each sample is the original Vela worker’s elapsed reading over five internal repetitions. Both builds had to match the pinned checksum before timing, then ran in alternating order on the same CPU. The table gives medians over ten pairs, in milliseconds. These trials are descriptive.

| Comparison | Workload | Previous | New | Lower pairs |
| --- | --- | ---: | ---: | ---: |
| [d968ccc to c20d9a9](vectors.json) | vec_push | 42.3396 | 24.0504 | 10/10 |
| [d968ccc to c20d9a9](vectors.json) | vec_push_pop | 48.5909 | 25.1269 | 10/10 |

## Repeated calls

Four sessions used two long-lived processes in alternating order. Each process ran a warm-up and 24 matched input rounds. Each batch ran three checked Packets calls. The table reports median CPU milliseconds per call and median minor page faults per three-call batch. Calls within each process share allocator state. The results are descriptive. [Raw samples](long.json)

| Session | Previous ms | New ms | Previous faults | New faults |
| --- | ---: | ---: | ---: | ---: |
| 1 | 1.6663 | 1.6573 | 0 | 0 |
| 2 | 2.0522 | 1.2546 | 0 | 0 |
| 3 | 2.1405 | 1.3653 | 0 | 0 |
| 4 | 2.3224 | 1.4382 | 0 | 0 |

## Reproduce the comparisons

Use the [previous instructions](../../v0.9-linux-allocator/paired/README.md#repeat-the-end-to-end-comparison) with `OLD` at c4b8038 and `NEW` at 3465dac. For the vector comparison use the worker below from the root of the current checkout. Set `A` and `B` to the two recursive checkouts for that trial. Each worker builds from its own source tree with the same pinned upstream inputs.

```sh
set -eu
export VELA_DRIVER=self-hosted
worker="$PWD/bench/results/v0.9-linux-five-rounds/paired/worker.py"
work=$(mktemp -d)
(cd "$A" && python3 -B "$worker" build "$work/a")
(cd "$B" && python3 -B "$worker" build "$work/b")
python3 -B "$worker" "$work/a" "$work/b" vec_push vec_push_pop
```
