# Whole files and ranges

`readBlob`, `readFile`, `writeBlob` and `writeFile` handle whole files without an import. The `fs` module adds file sizes and reads at any position. Every failure is a `Result`, never a stopped program.

## Whole files

| Limit | Mac | Linux |
| --- | --- | --- |
| Largest read | 1 GiB | 16 MiB |
| Error above it | `PATH: File too large` | `PATH: File too large` |
| No memory for the contents | `PATH: Cannot allocate memory` | The program stops |

On a Mac, a regular file goes straight into the storage of its result. The reported size is only a hint. The reader always asks for one byte more than it expects, so a file that grew is read to its new end and a file that shrank gives the bytes that are left. Pipes, devices and `/dev/stdin` are read until they end. Reads follow symbolic links.

A read does not lock the file. If another program rewrites it at the same time, the result can mix old and new bytes.

`writeFile` and `writeBlob` empty an existing file and then fill it, so a failed write can leave a partial file. New files are private to the user. Existing files keep their permissions. A symbolic link as the last part of the path is refused. Writing to a named pipe waits for a reader.

## Sizes and ranges

```vela
import fs

// Print the size of a file and its last 16 bytes.
fn main() {
    print(fs.size(arg(1))?)
    tail = bytes(16)
    count = fs.open(arg(1), mut tail, fn[](file, size, mut buffer) {
        start = 0
        if size > buffer.len { start = size - buffer.len }
        return fs.readAt(file, start, mut buffer)
    })?
    for i in 0..count { print(tail[i]) }
}
```

- `fs.size(path: string) -> Result<u64>` returns the size of a regular file without reading it. Anything else gives `Not a regular file`. Linux needs permission to read the file, a Mac does not.
- `fs.open(path, mut buffer, use) -> Result<u64>` opens a regular file, calls `use(file, size, mut buffer)` and closes the file however `use` returns. The result of `use` becomes the result of the call, and the buffer keeps what was read. `fs.open` never waits for a pipe.
- `fs.readAt(file, offset, mut buffer) -> Result<u64>` fills the buffer from `offset` and returns the number of bytes. A smaller number means that the file ended. The rest of the buffer is unchanged. The offset can lie beyond 4 GiB.

The file number belongs to `use`. After `fs.open` returns, it can name another file or none. A wrong number or offset gives an error and never touches memory outside the buffer.

## Access hints

The module offers no read-ahead hints. On an M4 Pro, two passes of nine reads each of a 256 MiB file that was not in memory took these median times.

| Read | Elapsed | CPU |
| --- | --- | --- |
| Without a hint | 41 ms | 36 to 38 ms |
| `F_NOCACHE` | 43 to 44 ms | 37 to 38 ms |
| `F_RDADVISE` | 51 to 57 ms | 37 to 38 ms |

## Tests

Run `python3.12 packages/vela/tests/io_file.py` for the tests.
