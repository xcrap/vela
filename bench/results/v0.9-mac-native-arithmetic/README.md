# Apple Silicon benchmark results

[GitHub Actions run 52775867206](https://github.com/xcrap/vela/actions/runs/52775867206) measured [1913e75](https://github.com/xcrap/vela/commit/1913e758cf8fef96066e32ee12a662c009185f27) on a virtual Apple M1 running macOS 26.7.3, with Vela 0.9.0-dev, Blood 0.0.24 and Rust 1.100.1. This is one run on a shared CI platform. Repeat close comparisons on a quiet machine. The seven JSON files are unchanged from the `apple-reports` artifact.

## Standalone Vela

Vela beat both rivals on 2 of 13 [kernels](kernels.json), 1 of 3 [upstream rows](upstream_rows.json) and 0 of 4 measured [apps](apps.json). All three suites missed their strict gates. Balance and Expenses were skipped because the standalone Mac runtime lacks the SQLite adapter.

Each cell gives Vela’s verdict and median CPU time divided by the rival’s. Lower ratios are faster. Wins and losses require a 3% margin and the suite’s paired sign test. Kernels and upstream rows use 24 rounds of thread CPU time. Apps use 30 rounds of child process CPU time, including startup.

| Workload | vs Blood | vs Rust |
| --- | --- | --- |
| `fib` | win (0.0901×) | win (0.0831×) |
| `lcg` | win (0.0170×) | win (0.0180×) |
| `remainder` | loss (1.2400×) | loss (1.2063×) |
| `hailstone` | loss (1.6950×) | loss (1.6551×) |
| `strings` | inconclusive (0.7409×) | win (0.2263×) |
| `structs` | inconclusive (0.8406×) | inconclusive (0.8360×) |
| `heap` | loss (1.8197×) | loss (1.8762×) |
| `modules` | loss (1.7478×) | loss (1.6719×) |
| `signed` | loss (3.2587×) | loss (3.1354×) |
| `smooth` | loss (3.8062×) | loss (3.8201×) |
| `window` | loss (2.8965×) | loss (2.7685×) |
| `counts` | inconclusive (0.9511×) | win (0.6179×) |
| `packets` | loss (3.1207×) | loss (3.2545×) |
| `vec_sum_i64` | loss (1.2689×) | loss (1.2871×) |
| `u64_to_str` | loss (3.1652×) | win (0.7379×) |
| `vec_index_write` | win (0.0032×) | win (0.0029×) |
| `textstat` | loss (4.2641×) | loss (2.8540×) |
| `ledger` | loss (1.8051×) | loss (1.6872×) |
| `manifest` | loss (1.9772×) | loss (1.8707×) |
| `tokens` | inconclusive (0.9658×) | win (0.9312×) |

## Additional measurements

[Particles](particles.json) passed all 318 checks. Over 24 rounds, Vela used 1.017× Blood’s median thread CPU time (inconclusive) and 1.753× Rust’s (loss). The VM returned zero for every retired instruction counter, so instruction counts are unavailable. Particles has no strict gate.

[UTF-8](utf8.json) compares two Vela validators. The new implementation used less median thread CPU time on 96 of 105 paired rows and more on 9. The 70 Rust reference rows are separate. These results are descriptive.

## Legacy Web

The notebook benchmark uses Vela’s legacy callback ABI. It measures server CPU per request over 24 rounds, with startup measured separately. Only the four-worker run passed its strict gate.

| Workers | vs Blood | vs Rust |
| --- | --- | --- |
| [1](web-legacy-1.json) | win (0.7816×) | inconclusive (0.9140×) |
| [4](web-legacy-4.json) | win (0.7626×) | win (0.7501×) |
