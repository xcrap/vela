# Standalone applications on Apple Silicon

[apps.py](apps.py) builds the apps with the self-hosted compiler and compares them with Blood and Rust. The inputs, edge cases, answers, 30-round schedule and thresholds come from [apps/bench.py](../../apps/bench.py). [apps_cases.py](apps_cases.py) adds a Ledger oracle and more malformed inputs.

```sh
python3 -B bench/darwin/apps_test.py
python3 -B bench/darwin/apps.py --check
python3 -B bench/darwin/apps.py --strict --json .build/darwin-apps.json
```

Use a fresh report path. Run the last command alone on an idle machine. `--only ledger` selects one app. Exit 2 means that a comparison missed the strict gate. A missing runtime service or a wrong answer stops the run with exit 1.

## Coverage

| App | Standalone build | Inputs checked in every language |
| --- | --- | --- |
| Textstat | yes | 11 shared, 480 more around UTF-8 boundaries |
| Ledger | yes | 18 shared, 1,804 more |
| Manifest | yes | 14 shared |
| Tokens | yes | 14 shared |
| Balance | yes | 10 shared |
| Expenses | yes | 17 shared |

Balance scans a ledger and checks totals, including empty tables and signed overflow. Expenses imports receipts, then the harness checks the rows in SQLite against the input. All three languages use the same fixtures. To check the Vela apps alone, run `python3 -B bench/darwin/apps_test.py Native.test_sqlite_fixtures`.

On Apple Silicon, the compiler links the [assembly adapter](../../tools/darwin/sqlite.s) and system SQLite when the project imports `sqlite`. The benchmark checks the symbols and linked libraries of each executable. It requires SQLite for Balance and Expenses and only the system runtime for the other four apps.

The runner uses `apps.verify_report` to recompute the medians and CPU verdicts from the samples before writing a report. This verifier still accepts historical Mac reports with SQLite skips. A skipped app always prevents a strict pass.

## Where the instructions go

These are diagnostic counts, not timings. They come from the generated listings, debugger breakpoints with counts and the retired instruction counter. They describe the runtime before vector UTF-8 validation. Each figure is the growth between two input sizes, so startup is excluded. The counter also includes kernel work such as page faults.

| App | Instructions per byte | Main sources |
| --- | --- | --- |
| Ledger | 86 (594 per line) | 52 per digit, 56 to allocate and fill a result per line |
| Textstat | 75 | two `vc_byte_at` calls per byte |
| Manifest | 104 | 32 `skip` and 12 `stringEnd` calls per 85-byte package, no allocation |
| Tokens | 205 | 98 `digit` and 75 `skip` calls and 37 allocations per 179-byte entry |

### 1. A heap record for each parsed integer

`scan.integer` returns a two-word record. Each call allocates 48 bytes, exactly one per line. The full fixture writes 14.4 MB of arena for 2 MB of input. It stays below the first collection at 28 MiB, so collection plays no part in that result.

**Proposal.** Return records of up to two scalar words in registers and keep the fields in local slots.
**Preconditions.** The callee is known and constructs the record in each return. The caller binds it to one local, only reads its fields and never stores, passes, captures or returns it.
**Fallback.** Allocate the ordinary record. The callable ABI does not change for callbacks.

### 2. Fifty-two instructions per digit

The loop in `scanInteger` reloads the string length twice per digit, checks the index after the loop guard has proved it, builds the same 64-bit limit twice and turns each comparison into a boolean before it branches.

**Proposal.** Propagate copies, branch on conditions directly, and drop a bounds check that a dominating `i < s.len` already covers. Move constants out of the loop.
**Preconditions.** The string is immutable, and neither the index nor the string changes between the guard and the access. No call sits between a comparison and its branch.
**Fallback.** Emit the current check.

The library loop can also accept its first 18 digits without the overflow test, because 18 digits always fit. From the 19th digit on, leading zeros included, it has to use the current test.

### 3. Byte loops over strings call a helper

`for byte in data` calls `vc_byte_at` for strings. That helper checks for a tagged view and repeats the bounds check. Ordinary `data[i]` on the same string is already inline.

**Proposal.** Keep the base and length in registers and load the byte directly.
**Preconditions.** The value is a string, which is immutable and never a tagged view. The loop owns its counter. For `u8[]`, test the tag once before the loop and require that nothing in the body can replace the buffer.
**Fallback.** Call `vc_byte_at`.

### 4. Allocation slows down after the first collection

The most recent record is still live when a collection starts. It sits at the top of the arena, so the tail cannot move back. Everything below it becomes one large hole. Once the tail reaches its new limit, each small request searches 266 empty bins before it finds that hole. This costs about 1,400 instructions per allocation. With two-byte lines it starts after about 764,600 records. A debugger run saw one hole taken for 760,000 lines and 428 for 765,000. The 300,007-line fixture never gets there, but larger ledgers and other programs that allocate small values do.

**Proposal.** Keep a bitmap of occupied bins in five words, and jump to the next set bit.
**Preconditions.** `.Ainsert` sets the bit, `.Aremove` clears it when a bin empties and the sweep clears all of them.
**Fallback.** A request that finds no bit continues to the bump path or a collection, as it does now.

### 5. Reading a file touches each byte twice

`readFile` fills a static buffer, validates it in `vc_as_text`, then copies it. The scalar loop took six instructions per ASCII byte. [utf8.s](../../tools/darwin/utf8.s) now validates ranges of 19 bytes or more on macOS. The extra buffer and the copy remain.

The static buffer also limited input to 16 MiB. The reference compiler, Blood and Rust have no such limit.

**Done.** [services.s](../../tools/darwin/services.s) now reads a regular file of up to 1 GiB straight into its final storage and validates it there. See [whole files and ranges](../../docs/file.md).

**Proposal.** For a regular file, allocate its size plus one byte, read and validate in place, and return that allocation.
**Preconditions.** `fstat` reports a regular file, and the probe byte confirms that it did not grow.
**Fallback.** Use the current buffer for pipes and for files that change size.

### 6. JSON keys are copied twice

Tokens has nine keys per entry. `portableObject` slices each key and `portableUnquote` slices it again. With their results that makes 36 of the 37 allocations. Each value is also scanned twice, once with its object and once by itself.

**Proposal.** Compare the raw key bytes with the requested names, as `keyMatches` does for a single field. Keep the end of each value from the first scan.
**Preconditions.** The key contains no backslash and the scan has accepted it.
**Fallback.** Unquote the key as today.

Text formatting is not a bottleneck here. Ledger formats four numbers and makes eight writes per process, one for each line and one for each line feed.
