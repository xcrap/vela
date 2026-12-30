# Paired checks on Linux x86-64

These trials compare two builds of the same upstream Vela program. Each process runs one workload on its full input in checksum mode. The driver checks every answer against [the pinned checksums](../../../upstream/full/sums.tsv). Each pair uses one logical CPU. The driver reverses the order on alternate pairs and changes CPUs every two pairs.

The tables show median process CPU time in milliseconds, including startup, from `wait4`. Change is the percentage difference between the two medians. A negative change means the newer build used less CPU. The final column counts pairs in which the newer build used less CPU. Short trials on a shared machine can vary substantially. The [nine-suite comparison](../README.md) reports strict CPU verdicts and elapsed times separately.

The first table compares the starting revision [6e29b3f](https://github.com/xcrap/vela/commit/6e29b3f4bac1be8610123552b0ce19b003caaf6b) with the final compiler [e6d10ee](https://github.com/xcrap/vela/commit/e6d10ee646b0beef2f73245633970fad5586cde1). The second table repeats three of these rows using the same two binaries. The remaining tables compare successive checkpoints. The first two checkpoints combine two rounds each. The final comparison adds two map workloads to the six used for the shorter checks. Each JSON file records the available CPU list, worker and checksum hashes, and the original observations in nanoseconds.

The [arena workload](../../../upstream/full/vela/vectors.vel) fills a single 80,000-word array with 20,000 four-word records and folds their contents into a checksum. The [mixed allocation workload](../../../upstream/full/vela/churn.vel) replaces word and byte vectors in a ring over 200,000 steps. They exercise different paths.

## 6e29b3f to e6d10ee

[Raw data](base-final.json) from [6e29b3f](https://github.com/xcrap/vela/commit/6e29b3f4bac1be8610123552b0ce19b003caaf6b) and [e6d10ee](https://github.com/xcrap/vela/commit/e6d10ee646b0beef2f73245633970fad5586cde1)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 12 | 1680.230 | 869.381 | -48.3% | 12 |
| alloc_churn_mixed | 12 | 355.213 | 224.208 | -36.9% | 10 |
| arena_alloc_20k | 12 | 18.855 | 21.305 | +13.0% | 5 |
| particles | 12 | 309.003 | 262.246 | -15.1% | 8 |
| vec_push | 12 | 101.700 | 85.470 | -16.0% | 8 |
| bytes_push | 12 | 17.850 | 16.596 | -7.0% | 6 |
| nested_map_vec_mut | 12 | 111.234 | 66.570 | -40.2% | 12 |
| map_insert_u64 | 12 | 190.255 | 100.496 | -47.2% | 10 |

## 6e29b3f to e6d10ee repeat

[Raw data](confirm.json) from [6e29b3f](https://github.com/xcrap/vela/commit/6e29b3f4bac1be8610123552b0ce19b003caaf6b) and [e6d10ee](https://github.com/xcrap/vela/commit/e6d10ee646b0beef2f73245633970fad5586cde1)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| arena_alloc_20k | 40 | 18.735 | 14.872 | -20.6% | 25 |
| vec_push | 40 | 62.209 | 49.951 | -19.7% | 27 |
| bytes_push | 40 | 8.518 | 8.214 | -3.6% | 21 |

The initial run used 12 pairs per workload. The repeat used 40 pairs for the three short workloads with mixed results. The median comparison changed direction for `arena_alloc_20k`. The runs remain separate. Process startup and host load can affect short measurements, and the counts in the last column show how consistently the result held across pairs.

## 6e29b3f to e515343

[Raw data](base-r2.json) from [6e29b3f](https://github.com/xcrap/vela/commit/6e29b3f4bac1be8610123552b0ce19b003caaf6b) and [e515343](https://github.com/xcrap/vela/commit/e5153438077464f130f8103ee6cf87a241df652d)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 5 | 1568.789 | 1395.929 | -11.0% | 3 |
| alloc_churn_mixed | 5 | 273.831 | 179.958 | -34.3% | 4 |
| arena_alloc_20k | 5 | 8.153 | 7.145 | -12.4% | 4 |
| particles | 5 | 155.718 | 131.880 | -15.3% | 4 |
| vec_push | 5 | 56.295 | 42.403 | -24.7% | 3 |
| bytes_push | 5 | 12.429 | 11.610 | -6.6% | 4 |

## e515343 to 3a81e5a

[Raw data](r2-r4.json) from [e515343](https://github.com/xcrap/vela/commit/e5153438077464f130f8103ee6cf87a241df652d) and [3a81e5a](https://github.com/xcrap/vela/commit/3a81e5af98583e57b3f17e17f183f95fefed3002)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 5 | 1638.893 | 1139.560 | -30.5% | 5 |
| alloc_churn_mixed | 5 | 291.336 | 245.403 | -15.8% | 4 |
| arena_alloc_20k | 5 | 7.921 | 8.430 | +6.4% | 2 |
| particles | 5 | 251.031 | 122.385 | -51.2% | 4 |
| vec_push | 5 | 48.484 | 47.428 | -2.2% | 2 |
| bytes_push | 5 | 13.900 | 12.673 | -8.8% | 3 |

## 3a81e5a to e6d10ee

[Raw data](r4-final.json) from [3a81e5a](https://github.com/xcrap/vela/commit/3a81e5af98583e57b3f17e17f183f95fefed3002) and [e6d10ee](https://github.com/xcrap/vela/commit/e6d10ee646b0beef2f73245633970fad5586cde1)

| Workload | Pairs | Before ms | After ms | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: | ---: |
| nbody | 5 | 1101.839 | 923.656 | -16.2% | 5 |
| alloc_churn_mixed | 5 | 420.924 | 267.276 | -36.5% | 4 |
| arena_alloc_20k | 5 | 13.461 | 14.579 | +8.3% | 2 |
| particles | 5 | 141.290 | 153.236 | +8.5% | 1 |
| vec_push | 5 | 61.694 | 109.908 | +78.2% | 1 |
| bytes_push | 5 | 32.223 | 16.068 | -50.1% | 3 |

## Reproduction

Copy [worker.py](worker.py) and [trial.py](trial.py) to the same directory. From each revision’s checkout root, with the [native Linux prerequisites](../../../README.md#native-linux-x86-64), build a worker in its own fresh directory. Set `SCRIPTS` to the absolute path of the copied scripts. Run the trial from either checkout, using the pair count in the corresponding table.

```sh
export VELA_DRIVER=self-hosted
# Run from the old checkout
python3 -B "$SCRIPTS/worker.py" build /tmp/old
# Run from the new checkout
python3 -B "$SCRIPTS/worker.py" build /tmp/new
# Compare the starting and final revisions
python3 -B "$SCRIPTS/trial.py" /tmp/old /tmp/new 12 nbody alloc_churn_mixed arena_alloc_20k particles vec_push bytes_push nested_map_vec_mut map_insert_u64
# Repeat the shorter workloads
python3 -B "$SCRIPTS/trial.py" /tmp/old /tmp/new 40 arena_alloc_20k vec_push bytes_push
```
