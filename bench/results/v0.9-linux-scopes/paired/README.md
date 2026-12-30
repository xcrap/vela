# Linux x86-64 paired checks

The same Vela worker runs on both sides. Each pair uses one CPU and alternates which executable runs first. The next two pairs move to another CPU. The measurement is process CPU time from wait4, including startup, for one complete invocation in checksum mode. The driver requires the upstream answer on every invocation. Each JSON file records the original samples in nanoseconds, binary hashes and the checksum-file hash.

The development trials use very few pairs to detect major changes. Host variation was large enough to reverse the direction of some comparisons. The longer comparison uses ten pairs per workload. These diagnostics do not enter the strict competition with Rust and Blood. See the [full results](../README.md) for all nine suites.

Use two separate checkouts with the full benchmark prerequisites. Set `OLD` to the absolute path of the checkout at `675c416` and `NEW` to the one at `a175d03`. Run these commands from the repository root containing this report. Each worker builds in a fresh directory.

```sh
set -eu
export VELA_DRIVER=self-hosted
scripts="$PWD/bench/results/v0.9-linux-scopes/paired"
work=$(mktemp -d)
(cd "$OLD" && python3 -B "$scripts/worker.py" build "$work/old")
(cd "$NEW" && python3 -B "$scripts/worker.py" build "$work/new")
python3 -B "$scripts/trial.py" "$work/old" "$work/new" 10 \
    nbody alloc_churn_mixed arena_alloc_20k map_u64_lookup map_str_insert \
    map_insert_u64 map_count_words interner_100k nested_map_vec_mut bytes_push
```

## 675c416 to a175d03

[Raw data](base-final.json)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 10 | 994.688 | 764.775 | -23.1% | 10 |
| alloc_churn_mixed | 10 | 273.369 | 151.177 | -44.7% | 10 |
| arena_alloc_20k | 10 | 5.713 | 5.458 | -4.5% | 6 |
| map_u64_lookup | 10 | 9.519 | 7.838 | -17.7% | 8 |
| map_str_insert | 10 | 46.612 | 32.444 | -30.4% | 9 |
| map_insert_u64 | 10 | 118.327 | 72.169 | -39.0% | 10 |
| map_count_words | 10 | 35.946 | 33.429 | -7.0% | 6 |
| interner_100k | 10 | 46.825 | 30.021 | -35.9% | 10 |
| nested_map_vec_mut | 10 | 63.801 | 41.254 | -35.3% | 9 |
| bytes_push | 10 | 18.427 | 8.174 | -55.6% | 10 |

## 675c416 to 1a1d79d

[Raw data](base-r1.json)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 2 | 1052.438 | 848.557 | -19.4% | 2 |
| alloc_churn_mixed | 2 | 306.952 | 176.922 | -42.4% | 2 |
| map_str_insert | 2 | 40.480 | 35.849 | -11.4% | 2 |
| nested_map_vec_mut | 2 | 40.294 | 40.525 | +0.6% | 1 |

## 1a1d79d to bac7872

[Raw data](r1-r2b.json)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 2 | 1105.754 | 1191.035 | +7.7% | 0 |
| alloc_churn_mixed | 2 | 252.669 | 339.087 | +34.2% | 1 |
| map_u64_lookup | 2 | 9.315 | 8.239 | -11.6% | 2 |
| map_insert_u64 | 2 | 101.545 | 80.427 | -20.8% | 2 |
| nested_map_vec_mut | 2 | 40.322 | 40.521 | +0.5% | 1 |

## 1a1d79d to bac7872 repeat

[Raw data](r1-r2b-repeat.json)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| alloc_churn_mixed | 6 | 280.525 | 218.546 | -22.1% | 6 |
| nbody | 6 | 931.657 | 905.340 | -2.8% | 6 |

## bac7872 to a3ea292

[Raw data](r2b-r3.json)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 2 | 892.639 | 784.433 | -12.1% | 2 |
| alloc_churn_mixed | 2 | 185.030 | 177.746 | -3.9% | 1 |
| map_str_insert | 2 | 29.402 | 31.014 | +5.5% | 1 |
| interner_100k | 2 | 26.860 | 24.788 | -7.7% | 2 |
| map_count_words | 2 | 34.045 | 32.457 | -4.7% | 2 |

## a3ea292 to 83f16c4

[Raw data](r3-r4b.json)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 2 | 866.592 | 859.429 | -0.8% | 1 |
| alloc_churn_mixed | 2 | 172.338 | 145.286 | -15.7% | 1 |
| bytes_push | 2 | 16.320 | 18.218 | +11.6% | 1 |
| map_count_words | 2 | 36.060 | 28.405 | -21.2% | 2 |
| nested_map_vec_mut | 2 | 34.462 | 37.370 | +8.4% | 1 |

## 83f16c4 to 4275006

[Raw data](r4b-r5.json)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 2 | 831.299 | 797.054 | -4.1% | 1 |
| alloc_churn_mixed | 2 | 192.816 | 225.481 | +16.9% | 0 |
| bytes_push | 2 | 17.477 | 8.315 | -52.4% | 2 |
| map_count_words | 2 | 35.268 | 29.989 | -15.0% | 2 |
| map_str_insert | 2 | 29.271 | 28.951 | -1.1% | 2 |
