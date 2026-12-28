# Local token usage

Run `./vela tokens` in a terminal to open the [interactive dashboard](interactive.vel). It shows progress and partial totals as it reads your local sessions. The first scan can take a while for large histories. The dashboard works offline and needs no export or account login.

```sh
./vela tokens
./vela tokens --client claude
./vela tokens --no-cache
./vela tokens --light
./vela tokens models -c codex,claude --client gemini --json
./vela tokens --client opencode --json
./vela tokens models --offline --json --home /path/to/home
./vela tokens --prices /path/to/rates.json
```

Use `--light` or `models` for a one-shot table and `--json` for scripts. Redirected input or output also selects plain text by default. Pass `--home DIR` to use a separate home for discovery, automatic pricing and dashboard summaries. All modes work offline.

## Using the dashboard

Overview shows daily activity and ranks models by estimated USD. The share column compares each model with the known subtotal. If all rates are missing, the default ranking uses tokens. Press `t` to rank by token count and see token shares. Short histories show individual days and an hourly chart when space allows.

In Daily, Hourly and Monthly, volume bars compare token counts against the busiest row in the current selection. When the table fits, a strip beneath it breaks down input, output, cache reads and cache writes for the selected row. Use ↑ and ↓ to compare periods. Narrow terminals abbreviate Codex, Claude, Gemini and OpenCode as `CX`, `CL`, `GM` and `OC`.

Usage groups local consumption by client. It cannot show subscription limits or remaining account balances. Explore Models, Daily, Hourly, Monthly, Sessions, Projects, Stats and Agents with the keyboard. Stats includes an hourly chart and a 52-week activity calendar at 80×24 and larger.

| Key | Action |
| --- | --- |
| Tab, Shift-Tab, ←, → | Switch views. Jump directly with 1–9 or 0. |
| ↑, ↓, Page Up, Page Down, Home, End | Select a row. Press Enter for token details. |
| `s` | Select sources. Press Enter to toggle a client and Esc to return. |
| `/` | Search visible labels and model names. Press Enter to keep the filter or Esc to clear it. |
| `t`, `c`, `d`, `m` | Sort by tokens, cost, date or messages. Repeat to reverse. |
| `w`, `g` | Cycle date ranges or group identical models across clients. |
| `r`, `R` | Refresh once or toggle automatic refresh every minute. |
| `p`, `?`, `q` | Change colors, show help or quit, including during a scan. |

The dollar estimate appears first and updates during the scan. A `*` marks a subtotal that excludes models with missing rates. Press Enter on the row to see which models lack rates. A row with no known prices reads `unpriced`.

Times use the local time zone. Project labels use directory names and sessions use short pseudonyms. Missing metadata appears as unknown. OpenCode groups by model and local hour when timestamps are available. It provides no individual sessions or projects to this report. Date filters exclude undated records.

The dashboard saves completed hourly summaries for Codex, Claude and Gemini in `$HOME/.cache/vela-tokens/` with mode `0600`. These contain counts, model, project and agent labels, and session pseudonyms. They exclude prompts and transcripts. A change to the set of files or their metadata invalidates that client's summary. Refresh also reloads prices and queries OpenCode again. Use `--no-cache` to bypass summary reads and writes. The plain table and JSON modes always read the source files directly.

Once a scan finishes, moving the cursor, opening details, resizing or changing colors reuses the current totals and row order. Sorting reorders the current rows. Switching views or editing the filters rebuilds groups from the hourly data in memory. Refresh checks the files again.

The launcher builds the native executable on first use. To build it separately on Apple Silicon, run `sh apps/vela-tokens/local/build.sh` and copy `.build/vela-tokens`. Vela implements the dashboard and reporting logic. The build links small C adapters for terminal input, streaming files and private cache storage. The executable runs without Python, Tokscale or the Vela compiler. For a batch-only build, use `./vela build apps/vela-tokens/report.vel -o .build/tokens`.

## Session coverage

| Client | Paths relative to the selected home | Counting rules |
| --- | --- | --- |
| `codex` | `.codex/sessions/**/*.jsonl`, `.codex/archived_sessions/**/*.jsonl` | Count increases in cumulative usage by session ID, following model changes. When totals are absent, use last usage and deduplicate matching timestamped events. Cached input is part of input and reasoning is part of output. |
| `claude` | `.claude/projects/**/*.jsonl` | Count assistant usage once per message and request ID pair, keeping increases across streamed snapshots. Separate reads, five-minute writes and one-hour writes. |
| `gemini` | `.gemini/tmp/*/chats/session-*.json` and chat JSONL files | Count Gemini responses by message ID. Subtract cache reads from input, add tool prompt tokens to input and include thinking in output. Both [legacy conversations and append-only messages](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/services/chatRecordingService.ts) are supported. |
| `opencode` | `.local/share/opencode/opencode.db` | Read model and token counts from SQLite. Count each nonempty assistant usage row once. Include V2 compaction usage and keep cache reads and writes separate. |

Without a filter, the reporter scans all four clients. Repeat `-c` or `--client`, pass a comma-separated list or combine both forms. Each selected client is scanned once. The dashboard source selector is limited to clients included at launch.

Discovery only walks the listed session trees and skips symbolic links below the selected home. Codex shares usage counters across the active and archived trees, so copying a session with a stable ID between them does not double its usage. Records without a usable model identifier are grouped under `unknown`. Unreadable session files are counted. Missing directories, incomplete records and invalid counters can leave gaps. Logs without stable identifiers cannot always be deduplicated across files.

### OpenCode storage

The [OpenCode adapter](opencode.vel) checks only the [default release database](https://opencode.ai/docs/cli/providers#storage) under the selected home. It opens SQLite read-only and returns grouped model identifiers, local hours, token counts, message counts and recorded costs. It skips linked paths beneath that home and ignores custom `XDG_DATA_HOME`, `OPENCODE_DB` and alternate channel paths.

* The [legacy message table](https://github.com/anomalyco/opencode/blob/v1.2.10/packages/opencode/src/session/session.sql.ts) uses `role` and `modelID` in the message JSON. Following [V1 usage accounting](https://github.com/anomalyco/opencode/blob/v1.2.10/packages/opencode/src/session/index.ts#L643-L695), output is presumed to include reasoning unless the stored total shows it was separate.
* When the [V2 session_message table](https://github.com/anomalyco/opencode/blob/dev/packages/core/src/session/sql.ts) contains records, it takes precedence over V1 to avoid counting migrated history twice. The adapter reads [assistant and compaction messages](https://github.com/anomalyco/opencode/blob/dev/packages/schema/src/session-message.ts) and adds [separately recorded reasoning](https://github.com/anomalyco/opencode/blob/dev/packages/schema/src/token-usage.ts) to output. Incomplete migrations can omit legacy-only records. Forks with copied messages can overcount usage.

The reporter groups by model ID across providers and applies the same price rules as for other clients. When no complete rate applies, it uses recorded OpenCode costs only if every contributing record has a positive numeric USD amount. Passing `--prices` disables this fallback. Unsupported or unreadable databases increment `unreadableFiles`.

## Estimated cost

By default, the reporter looks for exact model IDs in existing local LiteLLM, models.dev and OpenRouter pricing catalogs under `.config/tokscale/cache/`. These files are optional. If a model is missing, [the bundled price table](listprices.vel) covers a small selection of models at standard short-context text API rates checked on **27 December 2026**.

- OpenAI publishes [standard prices](https://developers.openai.com/api/docs/pricing) and model details for [GPT-6.2 Astra](https://developers.openai.com/api/docs/models/gpt-6.2-astra), [GPT-6 Astra](https://developers.openai.com/api/docs/models/gpt-6-astra), [GPT-5.5](https://developers.openai.com/api/docs/models/gpt-5.5), [GPT-5.4](https://developers.openai.com/api/docs/models/gpt-5.4), [GPT-5.3 Codex](https://developers.openai.com/api/docs/models/gpt-5.3-codex), [GPT-5.2 Codex](https://developers.openai.com/api/docs/models/gpt-5.2-codex) and [GPT-5.2](https://developers.openai.com/api/docs/models/gpt-5.2).
- [Anthropic's pricing table](https://platform.claude.com/docs/en/about-claude/pricing) distinguishes cache reads and both write durations.
- [Google's Gemini API prices](https://ai.google.dev/gemini-api/docs/pricing) include thinking in the paid output rate.

These estimates apply one set of rates to all recorded dates. They exclude subscription terms, long-context surcharges, special service tiers, storage, tools and historical price changes. A local catalog may be outdated. For reproducible estimates, `--prices FILE` replaces **all** automatic pricing with your JSON object. Use exact model names and nonnegative USD per million tokens. For example, a hypothetical model could use the following rates.

```json
{
  "example-model": {
    "input": 3,
    "output": 15,
    "cacheRead": 0.30,
    "cacheWrite": 3.75,
    "cacheWrite1h": 6
  }
}
```

A missing rate for a used category leaves that model unpriced unless the OpenCode fallback applies. Other priced models still contribute to the displayed subtotal. Explicit zero is valid. Estimates use fixed-point arithmetic and round each client and model combination once per displayed group to the nearest microdollar, with ties rounded up.

## JSON and tests

`--json` returns `entries`, `totalTokens`, `messageCount`, `cost`, `pricedCost`, `unpriced`, `pricing` and `unreadableFiles`. Each row's token count is `input + output + cacheRead + cacheWrite`. The `cacheWrite1h` field is already included in `cacheWrite`. If any row is unpriced, its `cost` and the overall `cost` are null. `pricedCost` always shows the known subtotal.

Run `python3 apps/vela-tokens/local/test.py` for batch integration tests and `python3 -B apps/vela-tokens/local/tui_test.py` for interactive tests in a pseudo-terminal. They compile the app, create temporary homes with generated records and run the binary with an empty executable search path. The [export comparison](BENCH.md) uses a separate entry point and input format.
