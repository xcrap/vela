# Apple Silicon benchmarks with native SQLite

[GitHub Actions run 52780359167](https://github.com/xcrap/vela/actions/runs/52780359167) measured [8c3db36](https://github.com/xcrap/vela/commit/8c3db36eccb08a753579a9d674884af858d9d11b) on a virtual Apple M1 running macOS 26.7.3. The run used Vela 0.9.0-dev, Blood 0.0.24 and Rust 1.100.1. All seven JSON files are unchanged from the `apple-reports` artifact. The CPU verdicts below were replayed from the raw samples. Repeat close comparisons on a quiet machine.

## Standalone Vela

All six [apps](apps.json) ran, including Balance and Expenses with the native Apple Silicon SQLite adapter. Balance beat Rust. Its comparison with Blood and both Expenses comparisons were inconclusive. The [previous run](../v0.9-mac-native-arithmetic/) skipped both SQLite apps.

Vela beat both rivals on 4 of 13 [kernels](kernels.json), 1 of 3 [upstream rows](upstream_rows.json) and 0 of 6 apps. Each suite requires wins over both rivals on every workload to pass its strict gate. All three missed that gate.

Each cell gives Vela’s verdict and median CPU time divided by the rival’s. Lower ratios are faster. Wins and losses require a 3% margin and the suite’s paired sign test. Kernels and upstream rows use 24 rounds of thread CPU time. Apps use 30 rounds of child process CPU time, including startup.

| Workload | vs Blood | vs Rust |
| --- | --- | --- |
| `fib` | win (0.0925×) | win (0.0850×) |
| `lcg` | win (0.0166×) | win (0.0159×) |
| `remainder` | loss (1.0703×) | loss (1.1194×) |
| `hailstone` | loss (1.5394×) | loss (1.4643×) |
| `strings` | win (0.6385×) | win (0.2289×) |
| `structs` | win (0.8468×) | win (0.8450×) |
| `heap` | loss (2.2043×) | loss (2.2508×) |
| `modules` | loss (1.7406×) | loss (1.5355×) |
| `signed` | loss (3.2742×) | loss (3.2309×) |
| `smooth` | loss (4.0669×) | loss (4.0495×) |
| `window` | loss (2.2986×) | loss (2.2441×) |
| `counts` | inconclusive (0.9962×) | win (0.5925×) |
| `packets` | loss (2.8189×) | loss (2.6721×) |
| `vec_sum_i64` | loss (1.4255×) | loss (1.5350×) |
| `u64_to_str` | loss (3.1352×) | win (0.7890×) |
| `vec_index_write` | win (0.0038×) | win (0.0034×) |
| `textstat` | loss (4.1093×) | loss (2.6487×) |
| `ledger` | loss (1.5612×) | loss (1.5095×) |
| `manifest` | loss (2.1551×) | loss (2.0382×) |
| `balance` | inconclusive (0.9299×) | win (0.9319×) |
| `tokens` | inconclusive (0.9666×) | win (0.9363×) |
| `expenses` | inconclusive (0.9963×) | inconclusive (0.9663×) |

## Additional measurements

[Particles](particles.json) passed all 318 checks. Over 24 rounds, Vela used 0.9914× Blood’s median thread CPU time (inconclusive) and 1.8762× Rust’s (loss). The VM returned zero for every retired instruction counter, so instruction counts are unavailable. Particles has no strict gate.

[UTF-8](utf8.json) compares two Vela validators. The new implementation used less median thread CPU time on 99 of 105 paired rows and more on 6. The 70 Rust reference rows are separate. These results are descriptive.

## Legacy Web

The notebook benchmark uses Vela’s legacy callback ABI. It measures server CPU per request over 24 rounds, with startup measured separately. Both worker counts passed their strict gates.

| Workers | vs Blood | vs Rust |
| --- | --- | --- |
| [1](web-legacy-1.json) | win (0.7677×) | win (0.7857×) |
| [4](web-legacy-4.json) | win (0.7734×) | win (0.7848×) |
