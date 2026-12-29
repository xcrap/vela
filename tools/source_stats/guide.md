# Count Vela source in a Git revision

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
