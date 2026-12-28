# Token export comparison

The five command-line programs in this directory summarize one local Tokscale models JSON export. They take exactly one file path and read its top-level `entries` array. The benchmark uses a generated file and never reads session logs, pricing caches or account credentials.

```sh
./vela run apps/vela-tokens/main.vel -- path/to/models.json
python3 apps/vela-tokens/test_export.py
python3 apps/bench.py --check
python3 apps/bench.py --json .build/apps.json
```

A minimal example input is

```json
{"entries":[{"input":120,"output":35,"cacheRead":20,"cacheWrite":5,"messageCount":2,"cost":0.0012347}]}
```

All executables print the same four lines for this example.

```text
models 1
messages 2
tokens 180
cost_usd 0.001235
```

The model count is the number of entries. Usage is `input + output + cacheRead + cacheWrite`. The programs ignore optional metadata, top-level totals and the separate reasoning field. They accept nonnegative integer counts and costs from zero through one million USD per entry. Each entry's cost rounds to the nearest microdollar before summation. The Vela parser supports decimal exponents and rounds exact halfway cases up. The other implementations use binary64 for prices, so the common benchmark avoids ambiguous halfway inputs. The compared range also fits PHP's signed integers.

[Vela](main.vel) uses `json.numericRows` to validate the complete document, decode five checked unsigned counters per record and keep the original byte offset of the decimal cost. [Decimal helpers](decimal.vel) check overflow while accumulating digits and handle prices without converting to floating point. [Rust](main.rs) uses serde_json, [Blood](blood/main.blood) uses its standard JSON decoder, [C](main.c) uses json-c and [PHP](main.php) uses json_decode. The [runner](../bench.py) checks their output against Python Decimal calculations, including a 1,009-entry export. Timed runs include startup, file reads, decoding, aggregation and printing. They exclude generating the export or scanning local session directories.

The Vela exporter uses checked integer scans for simple decimal prices with up to seven fractional digits. Longer fractions, exponent notation, and the upper price boundary use the exact decimal conversion. The export tests check both paths with synthetic values and an independent Python decimal oracle.

## Larger synthetic exports

Run `python3 apps/bench.py --large-tokens --strict --json .build/tokens-large.json` twice, using a fresh output path each time. This separate comparison generates 30,000 rows with the same model, counter and price distributions as the standard 1,009-row case. The generator and Decimal reference run before measurement. All five programs receive identical bytes in the same 30 balanced rounds and use the standard six-application significance threshold. The larger fixture helps distinguish JSON processing costs from startup. It counts separately from the standard application scores.

## Standalone reporter comparison

[The local benchmark](local/compare.py) builds [the Vela reporter](report.vel) and compares it with the installed native Tokscale 4.27.2 executable. It expects the macOS ARM64 binary in Bun's package cache. Pass `--tokscale /absolute/path/to/tokscale` to select another installed native executable.

```sh
python3 apps/vela-tokens/local/compare.py --check
python3 apps/vela-tokens/local/compare.py --json .build/token-report.json
```

The runner stages both binaries in a temporary directory. A macOS sandbox denies networking and access to the user's real home for the entire comparison worker. Both commands receive `models --home <temporary-home> --json --offline`, a clean environment and independent copies of the same fixture.

The fixture contains eight Claude files and eight Codex files with 64 messages each. The Codex messages contain both cumulative and per-event counts. A synthetic LiteLLM cache and a Tokscale custom pricing file supply identical rates of 2, 4, 1 and 3 USD per million input, output, cache-read and cache-write tokens respectively. These are test rates. The independent totals are 1,024 messages, 846,872 tokens and USD 1.345104. Every invocation must match each model's usage categories, message counts and cost to the nearest microdollar, plus the overall totals.

A correctness run exercises each tool once with a fresh home and once with the same home. A measured run then records 12 pairs of fresh and reused runs, alternating which tool starts first. **Cold** means that the application message cache is absent. **Warm** means that the next process uses the same home, including Tokscale's generated message-cache files. The script checks that these files exist. The operating system's file cache is never flushed. Both phases include process startup, session discovery, scanning or cache access, aggregation and JSON output. Compilation, staging, fixture generation and output validation are outside the measured interval.

The report records per-process user plus system CPU time, elapsed time and peak resident memory, together with executable sizes, digests and raw samples. Tokscale supports many other clients and includes extra output fields. The comparison covers only these two synthetic client formats and the default models command. It does not measure network pricing, interactive views or compatibility with every upstream feature.
