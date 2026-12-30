# Allocation and parsing experiments

The [standard three-language suites](../README.md) and these Vela-only experiments ran separately on the same host. The baseline uses [9192449](https://github.com/xcrap/vela/commit/9192449fbfdbf8f23d2cd27b7de859012762c7ba). The last build contains [the allocator and parser changes](https://github.com/xcrap/vela/commit/52e6579acc985a3611c5a3e365727a60715a03cd). The intermediate binaries are development experiments without separate published revisions.

## Fresh processes

Each row alternated old and new order, pinned both builds to the same CPU and rotated across five logical CPUs every two rounds. Two warm-ups preceded 30 measured pairs. The JSON files store CPU nanoseconds in [previous, new] order. The table shows medians in milliseconds. Each diagnostic group uses a 3% threshold and a two-sided paired sign test with p ≤ 0.05/4. The groups guided development. Avoid combining their percentage changes or treating one pilot as an independent replication of another.

Packets used four checked calls per sample following a checked warm-up call, timed with the thread CPU clock. Ledger and Tokens use the application process clock. Large Tokens uses wait4. Every output had to match the reference. The application fixtures contain 300,007 ledger entries and 1,009 or 30,000 exported rows. No user data enters these comparisons.

### Previous build → register returns for successful pairs, ASCII validation and fused counter parsing

[Raw samples](pilot.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 3.4240 | 1.6945 | 30/30 | 1.863e-09 | win |
| ledger | 12.7750 | 6.7464 | 30/30 | 1.863e-09 | win |
| tokens | 2.1203 | 1.1205 | 30/30 | 1.863e-09 | win |
| tokens-large | 60.0655 | 28.5350 | 29/30 | 5.774e-08 | win |

### Add reuse for dead byte mappings

[Raw samples](arena.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.7606 | 1.4729 | 27/30 | 8.43e-06 | win |
| ledger | 7.5297 | 7.3775 | 17/30 | 0.5847 | inconclusive |
| tokens | 1.1142 | 1.1924 | 15/30 | 1 | inconclusive |
| tokens-large | 32.8635 | 32.0990 | 18/30 | 0.3616 | inconclusive |

### Read regular files directly into the destination

[Raw samples](direct.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.6830 | 1.7772 | 14/30 | 0.8555 | inconclusive |
| ledger | 10.9584 | 9.6922 | 20/30 | 0.09874 | inconclusive |
| tokens | 1.5159 | 1.3599 | 20/30 | 0.09874 | inconclusive |
| tokens-large | 40.8600 | 31.0460 | 25/30 | 0.0003249 | win |

### Add failure returns, simplify word reads and extend the key cache

[Raw samples](checked.json)

| Workload | Previous | New | Faster pairs | p | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| packets | 1.5683 | 1.5915 | 19/30 | 0.2005 | inconclusive |
| ledger | 8.1203 | 6.9277 | 22/30 | 0.01612 | inconclusive |
| tokens | 1.0594 | 0.9797 | 22/30 | 0.01612 | inconclusive |
| tokens-large | 29.5280 | 26.3585 | 23/30 | 0.005223 | win |

## Repeated calls

Four sessions each used two long-lived processes for one warm-up and 24 matched input rounds. The two processes alternated execution. Each measured batch ran three checked Packets calls. The table reports median CPU milliseconds per call and median minor page faults per three-call batch. The repeated calls share allocator state, so these results are descriptive. Page faults cover the whole process. They do not measure the cost of each fault.

| Comparison | Session | Previous ms | New ms | Previous faults | New faults |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Reuse alone](resident.json) | 1 | 2.1198 | 1.9637 | 780 | 780 |
| [Reuse alone](resident.json) | 2 | 1.9604 | 1.9111 | 780 | 780 |
| [Reuse alone](resident.json) | 3 | 4.5327 | 2.1618 | 780 | 780 |
| [Reuse alone](resident.json) | 4 | 4.6942 | 3.0011 | 780 | 780 |
| [Previous to final](long.json) | 1 | 3.0864 | 1.7908 | 771 | 0 |
| [Previous to final](long.json) | 2 | 3.3996 | 2.4134 | 771 | 0 |
| [Previous to final](long.json) | 3 | 3.5472 | 1.6833 | 771 | 0 |
| [Previous to final](long.json) | 4 | 3.2786 | 1.4562 | 771 | 0 |

Reuse alone stopped helping once the small arena exceeded the threshold for an early collection. Passing failed scalar pairs back in registers eliminated the repeated allocations on this input. The final build kept the median at zero faults per batch across the four sessions.

## Repeat the end-to-end comparison

Set `OLD` and `NEW` to absolute paths of recursive checkouts at 9192449 and 52e6579. Run in a checkout with this report. Use the same [fresh-process kernel driver](../../v0.9-linux-packets/paired/pair.py), [long-lived worker driver](../../v0.9-linux-packets/paired/resident.py) and [comparison script](compare.py). The command below runs 120 pairs for the full change. The archived 30-pair experiments above measured incremental changes.

```sh
set -eu
export VELA_DRIVER=self-hosted
scripts="$PWD/bench/results/v0.9-linux-packets/paired"
work=$(mktemp -d)
build_comparison_inputs() (
    cd "$1"
    python3 -B "$scripts/pair.py" build "$2"
    mkdir "$2/tokens"
    ./vela build apps/vela-tokens/main.vel -o "$2/tokens/vela"
)
build_comparison_inputs "$OLD" "$work/old"
build_comparison_inputs "$NEW" "$work/new"
python3 -B bench/results/v0.9-linux-allocator/paired/compare.py "$work/old" "$work/new" > "$work/comparison.json"
python3 -B "$scripts/resident.py" compare "$work/old" "$work/new" > "$work/long.json"
```
