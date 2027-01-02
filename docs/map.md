# Mapped files

`fs.map(path)` returns the bytes of a regular file as a `Blob`. On Apple Silicon a file of 1 MiB or more is mapped into memory instead of being copied. Use the result like any other `Blob`.

```vela
import fs
import scan

fn main() {
    data = fs.map("server.log")?
    at = scan.find(data, 0, "timeout")
    if at < data.len { print("first timeout at byte " + text(at)) }
}
```

| Call | Use it for |
| --- | --- |
| `fs.map(path) -> Result<Blob>` | Reading most of a file. It loads every page before it returns. |
| `fs.mapSparse(path) -> Result<Blob>` | Looking at a small part of a large file. Pages load when the program first touches them. |
| `readBlob(path) -> Result<Blob>` | Bytes that must not depend on the file after the call, and input that is not a regular file. |

A mapped `Blob` can be indexed, stored in a record, returned, passed to `scan.find` or `hex.encode`, and lent in part with [`view`](byte-views.md). `snapshot`, `thaw` and `scan.asText` copy it. The collector unmaps the file some time after the last reference is gone. Until then a deleted file keeps its disk space.

## Errors

- A missing or unreadable file gives the same error as `readBlob`.
- A directory, pipe, socket or device gives `PATH: Not a regular file`. Opening one never waits.
- A file above 1 GiB gives `PATH: File too large`.
- Mapped files that are still in use can take up 3 GiB of address space together. The next one gives `PATH: Too much file data is mapped`.
- An empty file is an empty `Blob`.

Symbolic links are followed.

## When the file changes

**Vela assumes that the mapped bytes stay the same.** On macOS they do if the file is on a local disk. The mapping is private, and the system keeps the old pages for it when another program overwrites, truncates, extends, replaces or deletes the file. Apple does not document this behavior. We observed it on macOS 27.2 with APFS, and [the tests](../packages/vela/tests/io_map.py) fail if a release changes it.

A change during the call itself can show up in part, as it can in a copying read. A file on a server can also change without this Mac noticing.

Use `readBlob` if the program has to be right on any volume, or if the bytes guard something important.

A page can also fail to load because of a disk error, an ejected volume or a shorter file on a server. The program then stops with status 70 and a message that names the file.

```text
/Volumes/Backup/server.log: Mapped file can no longer be read
```

Passing such a page to a system call, as `writeBlob` does, returns an error instead. Vela handles only `SIGBUS` inside a mapped file. Any other fault or signal goes to the previous handler or ends the program as usual.

## Speed

Mapping avoids a copy, so it pays off for large files. Within Vela it starts to win at 1 MiB, where `fs.map` needs 74 µs of CPU and `readBlob` 116 µs. At 512 KiB a mapping and the copy that `fs.map` makes are equal, and below that the copy is cheaper. This is why `fs.map` copies files below 1 MiB.

The table gives the median CPU time to open a cached file and look at one byte in every 64.

| Size | `fs.map` | `fs.mapSparse` | Rust `fs::read` | Rust 1 MiB stream | Blood `mmap_ro` | memmap2 with `WillNeed` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 KiB | 20 µs | 20 µs | 18 µs | 20 µs | 23 µs | 23 µs |
| 64 KiB | 27 µs | 25 µs | 24 µs | 23 µs | 26 µs | 26 µs |
| 256 KiB | 49 µs | 53 µs | 38 µs | 36 µs | 39 µs | 42 µs |
| 1 MiB | 108 µs | 112 µs | 85 µs | 84 µs | 86 µs | 73 µs |
| 16 MiB | 1.1 ms | 1.6 ms | 1.7 ms | 1.2 ms | 1.3 ms | 0.8 ms |
| 256 MiB | 11 ms | 18 ms | 28 ms | 16 ms | 17 ms | 10 ms |
| 1 GiB | 44 ms | 70 ms | 110 ms | 60 ms | 64 ms | 38 ms |

The two largest rows come from the [full comparison](../bench/results/v0.9-mac-io/README.md#mapped-files) on a quiet M4 Pro and include process startup. The others are medians of 8 rounds with a load average near 100. That is enough to choose a method, but not to call a winner when two numbers are close.

- **One byte of a large file:** use `fs.mapSparse`. At 1 GiB it needs 2.5 ms, `fs.map` 23 ms and Rust `fs::read` 100 ms. Plain memmap2 needs 1.2 ms. Its shared mapping follows later writes to the file, and Vela's private mapping does not.
- **A file that is not cached:** `fs.map` starts reading the whole file at once. At 256 MiB it took 62 ms, as long as a Rust stream or `fs::read`. `fs.mapSparse` took 536 ms, because it loads pages only as the program reaches them.
- **A 1 GiB file that is not cached:** reading through a small buffer is better. In 18 paired runs on a busy Mac `fs.map` took 562 ms and a Rust stream 215 ms, for the same CPU time. Most of the difference is not the SSD. While a C program touched the mapped pages, it ran for 17 ms and waited 147 ms for a processor core, and it waited even longer when the file was cached. Filling the cache with reads before mapping was slower.
- **Memory:** dead mappings stay until a collection. A loop over 1 MiB files peaked at 108 MB, against 3 to 5 MB in Rust and Blood. These are clean pages that macOS can drop.

For the cold runs each sample read a new APFS clone. It has no cached pages of its own, although the SSD may have cached the blocks.

To repeat the tests and measurements:

```sh
python3.12 -B packages/vela/tests/io_map.py
python3.12 -B bench/io/harness.py map
python3.12 -B bench/io/map_cold.py --rounds 8
```

## Linux

On Linux both calls check that the path is a regular file and then copy it with `readBlob`, so its size limit applies and the result never changes. A symbolic link to a pipe is not recognized there, and opening one can wait.
