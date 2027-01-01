# Walking directories

`files(path)` returns every regular file below a path as one text with a line per file. The `fs` module visits the same files one at a time, so a large tree needs no large string, and can hand over each file's contents.

```vela
import fs

fn main() {
    filter = fs.every()
    filter.endings = ".c/.h"
    filter.skip = ".git/target"
    totals = array(2)
    out = byteVector()
    fs.contents(arg(1), filter, mut totals, mut out, fn[](entry, data, mut totals, mut out) {
        totals[0] = totals[0] + 1
        totals[1] = totals[1] + data.len
        return success(true)
    })?
    print(text(totals[0]) + " files, " + text(totals[1]) + " bytes")
}
```

- `fs.walk(root, filter, mut state, mut out, visit)` calls `visit(entry, mut state, mut out)` for the root and everything below it that the filter keeps.
- `fs.contents(root, filter, mut state, mut out, each)` calls `each(entry, data, mut state, mut out)` with the whole contents of every file that the filter keeps.

Both return the number of entries delivered. A handler returns `success(true)` to go on, `success(false)` to stop early and a failure to end the walk with that error. `state` and `out` belong to the caller. They carry counters and output between calls, because a handler can only capture read-only values.

## Entries

| Field | Meaning |
| --- | --- |
| `path` | The root as given, a slash and the names below it |
| `kind` | `fs.Kind.File`, `Directory` or `Other` for links, pipes, sockets and devices |
| `depth` | Zero for the root |
| `size` | Bytes in a file, if `Filter.sizes` is set. `contents` always sets it |
| `error` | Empty, unless `Filter.errors` is set and this entry could not be read |

## Filters

`fs.every()` keeps every regular file, hidden ones included, and stops at the first error. Change its fields for anything else.

| Field | Effect |
| --- | --- |
| `hidden` | Visit names that start with a dot. On in `every()` |
| `folders` | Visit each directory before its contents |
| `others` | Visit links, pipes, sockets and devices |
| `sizes` | Look up the size of each file, at the cost of one system call |
| `errors` | Deliver what cannot be read as an entry with its `error` set, then go on |
| `endings` | Keep only files with one of these endings, separated by slashes |
| `skip` | Leave out files and whole directories with one of these names, separated by slashes |

`contents` ignores `folders`, `others` and `sizes`. Filters never apply to the root itself.

## Guarantees

- The order is fixed. Siblings are sorted by the bytes of their names and a directory's contents follow in its place, as in `files()`.
- Links are never followed. Each name is opened relative to its open parent directory, so a tree that changes during the walk cannot lead outside the root. A root that is itself a link is an error, but `link/` works.
- A pipe or device put in the place of a file cannot block the walk.
- A directory that contains itself through a mount is visited once.
- All descriptors are closed when the call returns, including after an early stop or an error.
- Names that are not valid UTF-8 are left out. Names can contain newlines, which `files()` leaves out.
- `data` is valid only during the call. All files share one 1 MiB buffer. A larger file gets its own buffer, and one of 1 GiB or more is a `File too large` error.

On macOS, a walk takes the type of each entry from the directory itself and looks up one name per directory to check that it may be searched. `contents` then needs three system calls per file on APFS and HFS+ volumes, to open, read and close it. Other systems need one more read to confirm the end of each file.

[bench/io/programs/grep.vel](../bench/io/programs/grep.vel) is a complete source search built on `fs.contents`.
