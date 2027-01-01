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

