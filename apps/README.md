# Vela applications

Each application is an [independent repository](../docs/workspace.md). The shared runner and inputs stay here. Run commands from the workspace root after `git submodule update --init --recursive`. The command-line apps build as native executables on Apple Silicon and [GNU/Linux](../docs/linux.md). The examples below keep intermediate files in `.build`.

```sh
./vela run apps/vela-textstat/main.vel -- apps/vela-textstat/sample.txt
./vela run apps/vela-ledger/main.vel -- apps/vela-ledger/sample.txt
./vela run apps/vela-manifest/main.vel -- apps/vela-manifest/sample.json
sqlite3 .build/example.sqlite < apps/vela-balance/sample.sql
./vela run apps/vela-balance/main.vel -- .build/example.sqlite
```

Create the example database once, using a fresh path. Text inputs must be UTF-8 without NUL bytes.

| Application | Input and output |
| --- | --- |
| [textstat](https://github.com/xcrap/vela-textstat/blob/main/main.vel) | Count LF bytes, words separated by ASCII whitespace and total bytes, including any unterminated final word. |
| [ledger](https://github.com/xcrap/vela-ledger/blob/main/main.vel) | Read one signed amount in cents per line. Report entries, credits, debits and net cents. Each line allows an optional sign and 1–18 decimal digits. LF, CRLF and an unterminated final line work. Empty records and signed 64-bit total overflow fail. |
| [manifest](https://github.com/xcrap/vela-manifest/blob/main/main.vel) | Read a package or lockfile JSON object. Print the final top-level string values of `name` and `version` as `name@version`. |
| [balance](https://github.com/xcrap/vela-balance/blob/main/main.vel) | Open an existing SQLite file read-only. Count rows and sum the integer `cents` column in `ledger`. Print a compact JSON array. |
| [Local token reporter](https://github.com/xcrap/vela-tokens/blob/main/README.md) | Run `./vela tokens` to discover local histories, group by client and model, and estimate costs offline. |
| [Token export benchmark](https://github.com/xcrap/vela-tokens/blob/main/BENCH.md) | Read a Tokscale models JSON export. Sum token counts, message counts and per-entry costs rounded to microdollars. |
| [Expenses](https://github.com/xcrap/vela-expenses/blob/main/README.md) | Import purchase records into SQLite, return summary totals and inspect the local HTML report. |
| [HTTP inspector](https://github.com/xcrap/vela-httpbench/blob/main/README.md) | Download a UTF-8 document and count bytes and Unicode scalar values. |
| [Binary TCP](https://github.com/xcrap/vela-netbench/blob/main/README.md) | Read a binary stream to EOF and report the byte count and sum. |
| [Benchmark dashboard](https://github.com/xcrap/vela-dashboard/blob/main/README.md) | Inspect kernel results with an offline page or a local server. |

## Comparing command-line apps

### Linux x86-64

Follow the [native Linux setup](../bench/README.md#native-linux-x86-64) to prepare Vela, Blood, Rust and the locked Cargo dependencies. Use a fresh report path.

```sh
python3 -B apps/bench.py --three-way --check
python3 -B apps/bench.py --three-way --strict --json .build/linux-apps.json
python3 -B bench/replay_native.py .build/linux-apps.json
```

All six apps use the same fixtures and output checks across languages. Tokens uses synthetic data. Each app runs all six language orders five times. The comparison measures child user plus system CPU including startup. It keeps the 3% margin and the five-language correction of 0.05 divided by 24. Exit 2 means at least one comparison missed the strict gate. A missing resource reading or incorrect output stops the run. Linux peak RSS can include memory inherited from the launcher before the executable starts.

### Apple Silicon macOS

```sh
python3 apps/bench.py --check --vela-only
python3 apps/bench.py --check
python3 apps/bench.py --strict --json .build/apps-candidate.json
python3 apps/vela-netbench/bench.py --strict --json .build/tcp-candidate.json
```

The first command only needs Vela and Python 3.9+ with sqlite3. The other commands build and run each workload in Vela, Blood, Rust, C and PHP. They use the existing Blood and Rust toolchains from the [kernel suite](../bench/README.md), Cargo, Apple Clang, Homebrew `json-c` and `simdutf`, plus PHP 8.4+ CLI with JSON, SQLite3 and PDO SQLite. Cargo builds offline using committed lockfiles. If needed, populate the local cache first.

```sh
cargo fetch --locked --manifest-path apps/vela-manifest/Cargo.toml
cargo fetch --locked --manifest-path apps/vela-tokens/Cargo.toml
cargo fetch --locked --manifest-path apps/vela-expenses/Cargo.toml
```

The [runner](bench.py) creates deterministic inputs in a temporary directory, derives expected outputs independently in Python and rejects missing files, bad arguments, boundary errors and malformed data. It compares exact stdout and exit status on every valid run. Failed processes and wrong answers invalidate a run. The [HTTP](https://github.com/xcrap/vela-httpbench/blob/main/README.md), [binary TCP](https://github.com/xcrap/vela-netbench/blob/main/README.md) and [four-stream](https://github.com/xcrap/vela-fanout/blob/main/README.md) comparisons each use their own local server. The [four-stream results](../bench/results/v0.6-parser/README.md#concurrent-downloads--cpu-and-elapsed-milliseconds) separate client CPU time from elapsed time through the last download. Run each timing suite separately on an idle machine.

* **Text and ledger.** Inputs combine 100,003 repetitions of multilingual text with mixed whitespace, and 300,007 signed amounts. PHP uses native string routines and PCRE. C uses simdutf. Each implementation validates UTF-8.
* **Manifest.** A synthetic lockfile contains 12,007 package entries. Vela validates once, indexes top-level fields by byte offset and decodes the final name and version strings. Rust uses a serde_json visitor that skips unrelated fields. Blood uses its native JSON document API, C uses json-c and PHP uses json_decode. The input and result match even when parser allocation strategies differ.
* **Balance.** Every app runs the same aggregate query on a 300,007-row database. Vela, Blood, Rust and C use macOS SQLite. PHP uses its own PDO SQLite build. The output is checked against the list of original amounts. The query, rows and pages are the same, but Vela does less work around them. [`sqlite.scan`](https://github.com/xcrap/vela-sqlite/blob/main/README.md#one-pass-reads) requests a 64 KiB private cache and reads ahead, which takes 64 file reads instead of 785 on this database. The Vela package also turns off the statement statistics that macOS SQLite collects by default. The other programs keep SQLite's defaults. Vela's lead here comes from these settings, not from its generated code: a C program with the same settings used the same CPU time in a separate 200-round test.
* **Tokens.** The 1,009 synthetic entries contain positive, non-tie prices including scientific notation. Python uses decimal arithmetic as the oracle. The fixture contains no personal activity. Top-level totals and the reasoning counter are deliberately excluded.
* **Expenses.** All five apps import 2,503 purchases into a fresh SQLite database and print the summary. Each implementation materializes the input rows once in SQLite and applies updates in array order. Each program checks for binary JSON objects from `jsonb_each` before writing and falls back to `json_each` if unavailable. Vela probes an in-memory connection and runs the three shared statements on the import connection. The others probe the import connection. All probe costs are timed. For imports of at least 64 KiB it also requests 16 KiB pages for a new database. The test database grows from 176 KiB to 224 KiB on this host. Existing page sizes and default durability settings are preserved. The Vela package also turns off SQLite's statement statistics, which had no measurable effect on this import. The other programs keep both defaults. Every persisted row is verified outside the timer. The [expense comparison](https://github.com/xcrap/vela-expenses/blob/main/README.md#comparison) uses the same SQL in all languages.

### Interpreting a report

Each application has 30 rounds. The five-language suite runs a ten-order balanced schedule three times. The three-language suite runs a six-order schedule five times. Each language occupies each position equally often and immediately precedes each other language equally often. Each fresh process gets the same file after an untimed full-input check. The primary metric is median child user plus system CPU time from `wait4`. Wall time includes process startup, file I/O, output and exit. Peak resident memory is measured per child in bytes on Darwin. The raw report includes every observation, source and fixture hashes, build flags and toolchain versions.

`--strict` exits with status 2 unless Vela beats optimized Blood and Rust on every app. The five-language suite also reports C and PHP comparisons. Each win needs at least 3% less median CPU time and a two-sided paired sign test significant at 0.05 divided by the total number of comparisons. The same threshold in the opposite direction indicates a loss. Other results are inconclusive. Process CPU and the kernel suite's thread CPU cover different work.

Build wall time is one observation per native app, outside runtime samples. The Vela compiler is already built. Rust JSON apps use a fresh target directory including dependencies. Shared compiler caches and system libraries can differ between machines. Executable sizes exclude dynamic libraries. PHP runs the script under the installed CLI, so startup and script compilation are in the runtime and there is no separate build time or application executable.
