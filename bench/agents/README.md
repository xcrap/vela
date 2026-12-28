# Agent benchmark

This benchmark measures how well a coding agent works in Vela, Rust and Blood. An agent gets the same task in each language, an isolated folder and a compiler. Hidden tests then check the program it leaves behind. The main question is how many model turns and tokens it takes until a program is correct.

Models have seen a great deal of Rust and hardly any Vela or Blood, so expect Rust to win at first. The report names the better language for every measure and lists every run, including failures.

## Run it

You need macOS on Apple Silicon, Rust, [Blood](https://github.com/anomalyco/blood) in `~/Library/Developer/Blood` and the `claude` command. Run all commands from the repository root.

First check the tasks and the harness. This calls no model and takes a few minutes.

```sh
python3 bench/agents/run.py selftest
```

Agents run with an empty configuration folder and cannot see your normal login. Create a token once with `claude setup-token` and put it in the environment. `ANTHROPIC_API_KEY` works too.

```sh
read -rs CLAUDE_CODE_OAUTH_TOKEN && export CLAUDE_CODE_OAUTH_TOKEN
```

Start with the pilot of 3 tasks. It starts **9 agent runs**.

```sh
python3 bench/agents/run.py start --model claude-sonnet-5-6 --tasks wordfreq,settings,inventory --label pilot
```

The full run repeats all 12 tasks 3 times in each language. It starts **108 agent runs**. Add `--guide both` to run every combination again without a language guide, which makes 216.

```sh
python3 bench/agents/run.py start --model claude-sonnet-5-6 --repeats 3 --label full
```

These commands spend the usage of your account. `start` prints the number of runs and asks before it launches them. Add `--dry-run` to see the plan only. Use the cost table of the pilot to estimate a full run. `--max-budget-usd 2` limits each single run, using the agent's own estimate of the price.

Ctrl-C ends the running agents too. If a batch stops, for example at a usage limit, continue it with `python3 bench/agents/run.py resume DIR`. This repeats the runs that you stopped and those that ended with an error of the agent, its service or the harness. Such errors say nothing about a language, so the report lists them but leaves them out of every number. The harness stops by itself after 3 of them in a row.

## Read the results

Each batch gets a folder in `.build/agents/`:

- `report.md` is the summary. `summary.json` holds the same numbers.
- `runs.jsonl` has one record per run, written when the run ends.
- `runs/NAME/` has the prompt, the transcript, every compiler call and the final sources.
- `manifest.json` records the model, agent version, compiler versions, settings, random order and the hashes of tasks, guides and harness.

| Term | Meaning |
| --- | --- |
| Final | The files the agent left behind build and pass every hidden test. |
| First try | The first version that the agent compiled already passes every test. Compiling the untouched starting files is not a try. A version that hangs or is stopped is a failed try. The remark on compiler runs below applies here too. |
| Turns | Responses of the model. One turn can call several tools. |
| Input tokens | All tokens sent to the model, including cached ones. Every turn sends the conversation again. `token_detail` in the record splits them. |
| Compiler runs | Commands that check the types of the program, whatever else they do, such as `vela check`, `cargo test` or `blood build`. Lookups such as `blood guide` or `cargo --help` are counted apart as `help_calls`. **Not fully equal:** `vela brief`, `vela map`, `blood map` and `blood show` describe a program and report its errors, so they count. Rust has no such command. An agent that uses them on a half-finished program spends its first try. |
| Until correct | Turns and tokens up to the first version that passes every test, for runs whose final files pass too. |

Look at **Cost of a solved run** first. It divides everything a language used, including its failed runs, by the number of solved runs. Medians of solved runs alone would favour a language that only solves the easy tasks.

Comparisons only use runs that both languages finished, matched by task and repeat. Each row has two extra columns:

- **Likely range** holds the middle 95% of results after drawing tasks and runs at random. Read it as a rough guide.
- **Chance** says how often two equal languages would show a difference this large in any row of the table. It comes from swapping the names of the languages within each task. Above 5% the row is marked inconclusive.

With fewer than 6 tasks every row is inconclusive. A pilot with 3 tasks shows whether everything works and what it costs. It is too small to rank languages. Each table is judged by itself, so a report with several tables has more than a 5% risk of one false winner.

## Compare two versions of Vela

Run the same tasks with each checkout, then compare the two folders. With 3 repeats each batch starts 36 agent runs.

```sh
python3 bench/agents/run.py start --model claude-sonnet-5-6 --lang vela --repeats 3 --label before --vela ../vela-before --out .build/agents/before
python3 bench/agents/run.py start --model claude-sonnet-5-6 --lang vela --repeats 3 --label after --out .build/agents/after
python3 bench/agents/run.py compare .build/agents/before .build/agents/after
```

The comparison warns if the model, agent, settings or tasks differ. Vela agents get `docs/primer.md` as their guide if the tested checkout has one, and otherwise the language guide in its README with the pages on results, vectors and bytes. Use `--guide-file vela=FILE` to give both versions the same guide, and `--vela-mcp` to offer Vela's MCP server.

## Tasks

| Task | Kind | Covers |
| --- | --- | --- |
| `wordfreq` | new | Text, counting, sorting |
| `expenses` | new | Records, signed sums, errors with line numbers |
| `frames` | new | Binary data, checksums, errors with offsets |
| `bookings` | new | Sorting and merging records |
| `calc` | new | Recursion, checked arithmetic |
| `manifest` | new | Folders and files |
| `wrap` | fix | Unicode text |
| `settings` | fix | Text and collections in two modules |
| `ledger` | fix | Transactions that must not leave partial changes |
| `inventory` | change | A record used in three modules |
| `pipeline` | change | Ownership of a buffer that changes size |
| `visits` | change | A second output format |

Each folder in [tasks](tasks/) has the prompt, the hidden cases, the starting files and the solutions. Prompts describe behaviour only. The same cases run against all three languages and check output, exit status and written files. In `fix` and `change` tasks the starting programs share one structure and fail exactly the same cases.

## Isolation

The macOS sandbox hides your home folder, this repository and other temporary folders from the agent. It can write only to its own folder. Its network ends at a local proxy that reaches the model provider and nothing else, so the published solutions stay out of reach too. The agent cannot stop or inspect other processes, open apps, use the clipboard or write to other terminals. The self-test tries all of this from inside. It also drives the real `claude` command against a local stand-in for its API.

When a run ends, the harness stops every process that the agent started, also detached ones. Compiler calls are recorded outside the sandbox before the compiler starts, so an agent cannot change them.

| Limit | Agent and its commands | Build for scoring | Hidden case |
| --- | --- | --- | --- |
| Time | `--timeout`, 30 minutes by default | 3 minutes | 10 seconds |
| Memory per process | 8 GB | 8 GB | 2 GB |
| Size of one file | 1 GB | 1 GB | 64 MB |

Scoring a version ends after 3 cases that had to be stopped. The other cases count as failed. The number of files is not limited, so an agent could still fill the disk.

The `claude` command keeps the token out of the commands it runs, and the harness removes it from everything it saves. The agent process itself needs the token. All this protects against accidents. It is not a barrier against a program that wants to break out.

## Known differences between the languages

- Guides differ in size, and an agent pays tokens for what it reads. The manifest records their sizes. The Vela primer has 9 KB, or 28 KB if the tested checkout has no primer. The Blood guide has 29 KB. The [Rust notes](guides/rust.md) have 2 KB, because models know Rust already.
- With `--guide without`, `vela primer` and `blood guide` refuse to print their guides. `--help` and the compilers' messages remain. The guides and examples that Rust and Blood install next to the compiler are hidden in every run, because some of them come close to solving a task.
- `cargo doc` and `cargo clippy` count as compiler runs like the Vela and Blood commands that report errors.
- Vela and Blood have JSON in their standard libraries and Rust does not. This helps them in `visits`.
- In Vela an empty argument looks like a missing one. No case depends on the difference.
- Release builds of Rust skip the `strip` step, because some installations print a long warning there.
- Elapsed time includes the model's response time and the load of your machine. Use it as a rough guide only, and only with `--jobs 1`.

## Add a task or an agent

Copy the layout of [wordfreq](tasks/wordfreq/). Write the prompt and the cases first, then a reference and at least one plausible wrong variant for each language. Check them with `python3 bench/agents/check.py NAME`. Changing a prompt, a case or a starting file changes the task's hash, so older results are no longer compared with new ones.

For another agent command, add a class to [adapters.py](harness/adapters.py) that builds the command line and reads its output into a `Usage`.
