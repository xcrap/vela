# Count Vela source in a Git revision

## Vela source lines

GitHub’s [language chart](https://github.com/github-linguist/linguist/blob/main/docs/overrides.md) counts bytes in languages that Linguist recognizes. It currently leaves out `.vel` files. Most Python here runs tests and benchmarks. The [compiler](../../packages/vela/bootstrap/core/compiler.vel) is written in Vela.

At [`d3d18e7`](https://github.com/xcrap/vela/tree/d3d18e72691981ece2a3d16c0635611ddf3b3fef), the parent repository contained **36,410 lines of Vela**. These counts include only `.vel` files. The last two rows are totals.

| Scope | Files | Lines | Excluding blanks and comment-only lines |
| --- | ---: | ---: | ---: |
| Compiler and code generators | 96 | 26,520 | 23,195 |
| Runtime | 17 | 2,228 | 1,938 |
| **Compiler and runtime** | **113** | **28,748** | **25,133** |
| **Entire parent repository** | **239** | **36,410** | **31,873** |

Run the [line counter](../source-lines.sh) from the workspace root for the current commit or reproduce the snapshot. It ignores uncommitted changes and submodule contents. A line with code followed by a `//` comment still counts as code.

```sh
./tools/source-lines.sh
./tools/source-lines.sh d3d18e7
```

For syntax highlighting, use the [Vela extension for VS Code](../../editors/vscode/README.md).

## Bytes by file extension

From the Vela workspace root, run the report on the current commit.

```sh
git ls-tree -rlz HEAD | ./vela run tools/source_stats/main.vel
```

The output is tab-separated text sorted by extension. Each row gives the language, extension, file count and total uncompressed blob bytes. Use the same command with a different revision or path to compare releases or inspect just the compiler.

```sh
./vela build tools/source_stats/main.vel -o .build/source-stats
git ls-tree -rlz HEAD -- packages/vela/bootstrap | .build/source-stats
git -C packages/vela-http ls-tree -rlz HEAD | .build/source-stats
git -C packages/vela-web ls-tree -rlz HEAD > .build/web-tree
.build/source-stats .build/web-tree
```

Each report covers one Git tree. Uncommitted work, symlinks and the contents of submodules are excluded. The package commands use each local package's own HEAD, which can differ from the parent pin. The `-l` option supplies byte sizes. The `-z` option preserves raw filenames and separates entries with NUL bytes.

The [extension list](main.vel) is case-sensitive. It includes `.vel` and skips unlisted suffixes, including image, font and data formats. The report reads Git metadata only. It cannot detect binary content disguised as source or separate generated and vendored code from handwritten files. These counts are independent of GitHub Linguist and do not change GitHub's language chart.

Run the fixture checks with `python3 -B tools/source_stats/test.py`.
