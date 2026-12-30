# Vela 0.9 development on Linux x86-64

The nine suites ran serially on a shared AMD EPYC 9V74 with Rust 1.101.0 and Blood 0.0.24. The [measured checkout at 9dfa693](https://github.com/xcrap/vela/commit/9dfa69314f2e1947a3aaade804a6dcf6869e080b) used the [self-hosted compiler at e6d10ee](https://github.com/xcrap/vela/commit/e6d10ee646b0beef2f73245633970fad5586cde1). Only the CI workflow changed between those commits.

## Results

The strict performance gate failed. Across 27 CPU workloads Vela recorded 11 wins, 10 inconclusive and 6 losses against Rust and 9 wins, 11 inconclusive and 7 losses against Blood. It beat both on 8 workloads (`fib`, `lcg`, `strings`, `modules`, `counts`, `vec_index_write`, `tcp`, `fanout`).

The separate 41-workload comparison recorded 15 lower, 0 equal and 26 higher medians against Rust and 6 lower, 0 equal and 35 higher medians against Blood. Vela had lower elapsed medians than both on 6 workloads (`vec_sum_i64`, `bytes_eq`, `blake3_16mb`, `map_u64_lookup`, `vec_index_write`, `sha256_16mb`). These descriptive medians carry no strict verdict.

The first eight rows count CPU wins / inconclusive comparisons / losses. The last row counts lower / equal / higher elapsed medians. A lead over both requires the two comparisons to favor Vela on the same workload.

| Suite | vs Rust | vs Blood | Ahead of both |
| --- | ---: | ---: | ---: |
| [Kernels](kernels.json) | 6 / 5 / 2 | 5 / 6 / 2 | 5/13 |
| [Upstream CPU](upstream.json) | 2 / 1 / 0 | 2 / 0 / 1 | 1/3 |
| [Applications](apps.json) | 1 / 3 / 2 | 0 / 4 / 2 | 0/6 |
| [Large Tokens](tokens-large.json) | 0 / 1 / 0 | 0 / 1 / 0 | 0/1 |
| [TCP](tcp.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [TCP fanout](fanout.json) | 1 / 0 / 0 | 1 / 0 / 0 | 1/1 |
| [HTTP GET](http.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [HTTP PATCH](structured.json) | 0 / 0 / 1 | 0 / 0 / 1 | 0/1 |
| [Upstream elapsed](full.json) | 15 / 0 / 26 | 6 / 0 / 35 | 6/41 |

## Changes on the same machine

The [paired trials](paired/README.md) compare the starting compiler with the final compiler on the same AMD host. The driver alternates which version runs first. Both versions use the full inputs and check the result on each invocation. The table shows median process CPU time in milliseconds, including startup. Negative changes mean the final build used less CPU. The last column counts individual pairs where it used less CPU. These short trials are separate from the strict three-language comparisons.

| Workload | Starting Vela | Final Vela | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| nbody | 1680.230 | 869.381 | -48.3% | 12/12 |
| alloc_churn_mixed | 355.213 | 224.208 | -36.9% | 10/12 |
| arena_alloc_20k | 18.855 | 21.305 | +13.0% | 5/12 |
| particles | 309.003 | 262.246 | -15.1% | 8/12 |
| vec_push | 101.700 | 85.470 | -16.0% | 8/12 |
| bytes_push | 17.850 | 16.596 | -7.0% | 6/12 |
| nested_map_vec_mut | 111.234 | 66.570 | -40.2% | 12/12 |
| map_insert_u64 | 190.255 | 100.496 | -47.2% | 10/12 |

A separate 40-pair repeat used the same two builds for three short workloads. The arena result reversed direction. Word pushes had a lower median both times. Byte pushes were close to an even split at 6 of 12 and 21 of 40 pairs. Startup costs and host load can affect short workloads, so the two sets of samples remain separate.

| Repeat | Starting Vela | Final Vela | Change in median | Lower after |
| --- | ---: | ---: | ---: | ---: |
| arena_alloc_20k | 18.735 | 14.872 | -20.6% | 25/40 |
| vec_push | 62.209 | 49.951 | -19.7% | 27/40 |
| bytes_push | 8.518 | 8.214 | -3.6% | 21/40 |

The [arena workload](../../upstream/full/vela/vectors.vel) fills one array with 20,000 four-word records and checksums the result. The [mixed allocation workload](../../upstream/full/vela/churn.vel) replaces word and byte vectors over 200,000 steps.

The final executable in the paired trials has the same SHA-256 hash as the Vela worker in the 41-row elapsed suite. In that suite, Rust and Blood both finished N-body and mixed allocations faster than Vela.

## Five rounds of optimization

1. The allocator can reuse an exact-size free block for a managed vector and clears the bin bit when removing the final block. The linker addresses more word loads and stores through their base register and keeps longer floating-point expressions in registers.

2. The allocator can split a large free block when the remainder stays in the same size class. Checked updates reuse the destination address across a stack push and reload the length and element in case of aliasing. Floating-point operations can read their left operand directly from an XMM register.

3. Word-vector appends can compute two wrapping products at a time for a seed XOR an index times a constant. A bounds check saves flags only on the failure path if success replaces them before use. The floating-point emitter omits register copies only when it can prove that later instructions replace them without reading them.

4. A masked byte sequence that repeats every 16 bytes can use a packed store. Word reads can share one range and wrap check across two to eight successive offsets. A failed check replays the original sequence so earlier reads still take effect. Repeated frame loads and square roots share the original operand without changing rounding order.

5. Managed word and byte vector constructors can finish successful allocations directly. Checked writes compute the indexed address in the destination register. Floating-point results can go directly to a frame slot or local register when the next instruction independently replaces the temporary.

Word and byte batches keep the scalar final push and the ordinary growth path. The allocator falls back on a failed reservation or incompatible layout. Checked division retains both signed-zero failure paths. These optimizations preserve ordinary execution when the linker cannot prove their conditions.

## Comparing snapshots

The [previous snapshot](../v0.9-linux-scopes/README.md) ran on an Intel Xeon Platinum 8573C. It recorded 10 strict CPU wins against both rivals and 5 elapsed leads against both. The tables below include all 68 historical Vela medians for context. Hardware, native code generation and system load differ between snapshots. Use the paired trials above to assess changes on one host. The Rust and Blood times and both verdict columns refer to the current AMD run.

Two workloads benefit from earlier optimizations that eliminate work. For `modules`, the [period planner](../../../packages/vela/native/x86period.vel) proves a period of 32,768 iterations for a term that depends on `(seed + i * 7919) & 32767`. It evaluates a period once, multiplies the sum by the complete cycle count using wrapping arithmetic, and executes the tail. A count of 2,000,000 requires 32,768 + 1,152 loop iterations. Timed counts vary by up to 63.

In `vec_index_write`, four million requested writes target 4,096 words. The compiler proves that only the final 4,096 writes are observable. It retains the full loop if the index or side effects prevent that proof.

The programs, inputs, output checks and thresholds are unchanged. The `blake3_16mb` row uses a stock C provider. The `sha256_16mb` row uses OpenSSL. For `u64_to_str`, Rust uses `to_string` in the strict CPU suite and a stack `itoa` buffer in the elapsed suite. The Vela loop is the same in both.

## Method

The [native Linux commands](../../README.md#native-linux-x86-64) used `VELA_DRIVER=self-hosted`. The kernel suite checked 819 edge cases before measuring 24 rounds of thread CPU per row. The three upstream CPU rows used 48 checks, all 24 permutations of Vela, Blood, Rust and C, and the original checksums. The full suite checked all 41 results and used the six language orders with five samples per worker.

The first elapsed-suite attempt stopped on the first row when the cached Rust worker hit an illegal instruction. A clean rebuild using the same `-C target-cpu=native` setting completed all 41 workloads. Only that complete run supplies the elapsed samples.

Application and network comparisons included process startup and 30 rounds. Every order appeared five times. The six apps used `--process-clock` for every language and retained the `wait4` readings. Large Tokens used a separate 30,000-entry export. Large Tokens and network suites used `wait4`. HTTP used a shared Vela client transport with different response counters. TCP and fanout used independent applications. The separate Web server suite requires macOS and llhttp.

A strict win requires at least 3% lower median CPU time and a significant two-sided paired sign test with the suite’s family correction. This snapshot covers one run. Compiler build times are separate from program timings.

## Compiler fingerprints

All nine raw reports recorded the same five SHA-256 hashes.

| Vela tool | SHA-256 |
| --- | --- |
| `vela-core` | `7f118e58200f2a9a0b7ba88d4c2dfbba19891444868e203b3550886b9333b829` |
| `vela-core-link` | `0554c8a4d5049ff4643118965b15bad834c0da686530a851b07c86d24c84a4bb` |
| `vela-optimize` | `390d8251f98f38514f9cb9bebcd2be5df2865bf4d70ac150659a17aa8b9efb63` |
| `vela-bundle` | `a7054aa250e410bb060873a45211373755d3bc55748be73563046711462ec926` |
| `vela-manifest` | `62a8a0e8c69f09cb61fb6679b6493eb7e1f966d8ddc6e9cc88d6deecc76a8102` |

## Replay

```sh
for report in bench/results/v0.9-linux-native-arithmetic/*.json; do
    python3 -B bench/replay_native.py "$report" || exit 1
done
```

## Kernels

Median CPU times in milliseconds. [Raw samples](kernels.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| fib | 0.5759 | 0.9480 | 3.4678 | 3.6505 | win | win |
| lcg | 0.1919 | 0.3097 | 0.8496 | 0.8332 | win | win |
| remainder | 8.3708 | 6.3680 | 8.2012 | 7.4347 | win | inconclusive |
| hailstone | 2.4658 | 3.7476 | 2.7239 | 2.9474 | inconclusive | loss |
| strings | 0.8574 | 1.0091 | 5.1775 | 3.2168 | win | win |
| structs | 4.6097 | 6.1467 | 7.4567 | 7.0042 | inconclusive | inconclusive |
| heap | 3.2829 | 4.4886 | 3.7546 | 3.7895 | loss | inconclusive |
| modules | 0.0712 | 0.0941 | 0.8106 | 0.7909 | win | win |
| signed | 2.7528 | 3.4940 | 3.2858 | 2.8602 | inconclusive | inconclusive |
| smooth | 3.5743 | 5.1607 | 3.9998 | 4.0048 | inconclusive | inconclusive |
| window | 4.2680 | 5.0273 | 3.5278 | 3.6654 | loss | loss |
| counts | 1.9612 | 2.9828 | 4.2602 | 5.0800 | win | win |
| packets | 1.8473 | 3.3807 | 2.0770 | 2.0536 | inconclusive | inconclusive |

## Upstream CPU

Median CPU times in milliseconds. [Raw samples](upstream.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.5999 | 2.2902 | 2.5272 | 2.8833 | inconclusive | win |
| u64_to_str | 65.5835 | 98.9171 | 154.6605 | 70.9092 | win | loss |
| vec_index_write | 0.0160 | 0.0371 | 1.8114 | 4.0893 | win | win |

## Applications

Median CPU times in milliseconds. [Raw samples](apps.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| textstat | 35.9775 | 104.0662 | 13.2236 | 16.0314 | loss | loss |
| ledger | 5.3657 | 9.2561 | 8.7845 | 8.0868 | inconclusive | inconclusive |
| manifest | 16.2040 | 38.3321 | 5.9266 | 5.9844 | loss | loss |
| balance | 20.5178 | 30.8861 | 32.3788 | 31.8232 | inconclusive | inconclusive |
| tokens | 0.8127 | 1.9426 | 3.5861 | 2.8220 | win | inconclusive |
| expenses | 25.6966 | 25.7244 | 22.6636 | 23.2043 | inconclusive | inconclusive |

## Large Tokens

Median CPU times in milliseconds. [Raw samples](tokens-large.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| tokens-large | 16.6040 | 40.1390 | 34.6225 | 28.3260 | inconclusive | inconclusive |

## TCP

Median CPU times in milliseconds. [Raw samples](tcp.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| tcp | 1.0575 | 1.7360 | 4.0150 | 4.1875 | win | win |

## TCP fanout

Median CPU times in milliseconds. [Raw samples](fanout.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| fanout | 9.2375 | 13.1115 | 21.6475 | 23.7825 | win | win |

## HTTP GET

Median CPU times in milliseconds. [Raw samples](http.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| http | 22.6940 | 69.2350 | 36.7835 | 36.5910 | loss | loss |

## HTTP PATCH

Median CPU times in milliseconds. [Raw samples](structured.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| http-patch | 32.3360 | 61.1575 | 45.4560 | 46.5225 | loss | loss |

## Upstream elapsed

Median elapsed times in milliseconds. [Raw samples](full.json)

| Workload | Prior Vela (Intel) | Vela (AMD) | Rust (AMD) | Blood (AMD) | vs Rust | vs Blood |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| vec_sum_i64 | 1.7412 | 1.9668 | 3.0952 | 3.1198 | lead | lead |
| bytes_eq | 1.2151 | 0.7127 | 0.9389 | 1.0230 | lead | lead |
| str_split_lines | 1.4887 | 1.7184 | 1.8940 | 1.6929 | lead | behind |
| u64_to_str | 73.2232 | 108.6928 | 76.5072 | 78.0851 | behind | behind |
| str_to_u64 | 5.8835 | 6.6950 | 5.6387 | 3.2239 | behind | behind |
| hex_encode | 2.9592 | 3.0721 | 0.2701 | 0.1990 | behind | behind |
| hex_decode | 1.6608 | 1.3808 | 0.5272 | 0.4273 | behind | behind |
| json_parse | 15.4065 | 23.4013 | 51.0431 | 9.1797 | lead | behind |
| blake3_16mb | 3.8600 | 5.3310 | 6.4457 | 8.6469 | lead | lead |
| arena_alloc_20k | 1.3547 | 1.8865 | 0.6204 | 0.8741 | behind | behind |
| interner_100k | 6.8570 | 19.3009 | 51.7783 | 4.9273 | lead | behind |
| bitset_and | 1.5693 | 2.1919 | 0.1183 | 0.1139 | behind | behind |
| map_u64_lookup | 0.7100 | 1.0499 | 3.8363 | 1.5763 | lead | lead |
| map_str_insert | 13.7705 | 31.1957 | 34.4844 | 8.9430 | lead | behind |
| diff_10k | 12.6805 | 20.1825 | 10.8747 | 8.3457 | behind | behind |
| str_push | 7.3917 | 17.0946 | 0.8154 | 1.0273 | behind | behind |
| map_count_words | 28.6109 | 51.0350 | 20.9003 | 24.0097 | behind | behind |
| vec_sort_str | 13.2471 | 25.0838 | 6.9383 | 4.6719 | behind | behind |
| str_join | 108.6187 | 147.4714 | 25.9148 | 31.5253 | behind | behind |
| vec_sort_u64 | 16.1274 | 16.3977 | 4.6744 | 2.1045 | behind | behind |
| bytes_push | 4.1379 | 3.6739 | 3.8120 | 2.5824 | lead | behind |
| map_insert_u64 | 61.2938 | 78.8223 | 179.6156 | 59.6310 | lead | behind |
| vec_index_write | 0.0193 | 0.0499 | 1.8120 | 1.8506 | lead | lead |
| vec_push_pop | 29.5777 | 26.0938 | 30.9517 | 6.4726 | lead | behind |
| vec_push | 23.3552 | 26.5654 | 22.7251 | 5.1770 | behind | behind |
| heapsort | 388.9014 | 729.7576 | 525.2225 | 342.8923 | behind | behind |
| nbody | 755.5207 | 761.2002 | 152.9014 | 134.0074 | behind | behind |
| particles | 146.7024 | 186.8114 | 779.0862 | 169.2680 | lead | behind |
| hashmap | 40.9508 | 97.6577 | 42.3087 | 39.9987 | behind | behind |
| ast_enum_fold | 11.2372 | 16.7696 | 5.8302 | 6.9239 | behind | behind |
| closure_hof_chain | 3.5638 | 8.2990 | 1.9299 | 2.4510 | behind | behind |
| fails_propagate | 14.0022 | 22.7268 | 8.9177 | 7.7520 | behind | behind |
| service_dispatch | 16.7261 | 26.7395 | 13.8011 | 10.7829 | behind | behind |
| alloc_churn_mixed | 136.2308 | 210.3914 | 35.6567 | 48.7812 | behind | behind |
| nested_map_vec_mut | 34.8223 | 66.3911 | 21.4313 | 17.7687 | behind | behind |
| bytes_find_any | 24.3822 | 29.8272 | 25.2434 | 22.8747 | behind | behind |
| utf8_validate_16mb | 1.6716 | 1.3117 | 1.3661 | 1.1510 | lead | behind |
| f64_parse_and_fmt | 8.8899 | 13.1780 | 12.1192 | 9.0498 | behind | behind |
| wire_varint_codec | 133.3100 | 214.4204 | 19.7666 | 17.4153 | behind | behind |
| zstd_decompress | 9.8491 | 16.1076 | 9.0309 | 11.8848 | behind | behind |
| sha256_16mb | 13.6928 | 16.9360 | 17.3389 | 17.2280 | lead | lead |
